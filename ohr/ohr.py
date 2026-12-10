#!/usr/bin/env python3
"""JARVIS-Ohr: Wyoming-Zwischenstück vor Faster Whisper.

Reicht alle Ereignisse unverändert an Whisper weiter. Nebenbei berechnet es aus dem
gesprochenen Satz einen Stimm-Fingerabdruck (WeSpeaker ResNet34, lokal auf der CPU)
und meldet ihn an die Gedächtnis-Zwischenstation, bevor die Abschrift zurückgeht.
Es speichert keine Aufnahmen und keine Fingerabdrücke selbst.
"""
import argparse
import asyncio
import json
import logging
import threading
import time
import urllib.request

import numpy as np
import sherpa_onnx
from wyoming.asr import Transcript
from wyoming.audio import AudioChunk, AudioStart, AudioStop
from wyoming.client import AsyncTcpClient
from wyoming.server import AsyncEventHandler, AsyncServer

LOG = logging.getLogger("ohr")
MINDEST_SEKUNDEN = 1.0


class Ohr:
    def __init__(self, modell, melden_an):
        cfg = sherpa_onnx.SpeakerEmbeddingExtractorConfig(model=modell, num_threads=2)
        self.extraktor = sherpa_onnx.SpeakerEmbeddingExtractor(cfg)
        self.sperre = threading.Lock()
        self.melden_an = melden_an

    def fingerabdruck(self, roh, rate, breite, kanaele):
        if breite != 2:
            return None, 0.0
        a = np.frombuffer(roh, dtype=np.int16).astype(np.float32) / 32768.0
        if kanaele > 1:
            a = a[: len(a) // kanaele * kanaele].reshape(-1, kanaele).mean(axis=1)
        dauer = len(a) / float(rate or 16000)
        if dauer < MINDEST_SEKUNDEN:
            return None, dauer
        with self.sperre:
            s = self.extraktor.create_stream()
            s.accept_waveform(rate, a)
            s.input_finished()
            v = np.array(self.extraktor.compute(s), dtype=np.float32)
        n = float(np.linalg.norm(v))
        return (v / n if n else v), dauer

    def melden(self, roh, rate, breite, kanaele):
        start = time.time()
        try:
            v, dauer = self.fingerabdruck(roh, rate, breite, kanaele)
            daten = {"kurz": True, "dauer": round(dauer, 2)} if v is None else \
                    {"vektor": [round(float(x), 5) for x in v], "dauer": round(dauer, 2)}
            anfrage = urllib.request.Request(self.melden_an, data=json.dumps(daten).encode(),
                                             headers={"Content-Type": "application/json"}, method="POST")
            urllib.request.urlopen(anfrage, timeout=2).read()
            LOG.info("Stimme gemeldet: %.1f s Ton, %s, %.0f ms", dauer, "kurz" if v is None else "Fingerabdruck",
                     (time.time() - start) * 1000)
        except Exception as fehler:
            LOG.warning("Stimme nicht gemeldet: %s", fehler)


class Vermittler(AsyncEventHandler):
    def __init__(self, ohr, whisper_host, whisper_port, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.ohr = ohr
        self.ziel = (whisper_host, whisper_port)
        self.whisper = None
        self.leser = None
        self.ton = bytearray()
        self.format = (16000, 2, 1)
        self.meldung = None

    async def verbinden(self):
        if self.whisper is None:
            self.whisper = AsyncTcpClient(*self.ziel)
            await self.whisper.connect()
            self.leser = asyncio.create_task(self.zurueck())

    async def zurueck(self):
        try:
            while True:
                ereignis = await self.whisper.read_event()
                if ereignis is None:
                    break
                if Transcript.is_type(ereignis.type) and self.meldung is not None:
                    try:
                        await asyncio.wait_for(asyncio.shield(self.meldung), timeout=3)
                    except Exception:
                        LOG.warning("Stimm-Meldung zu langsam, Abschrift geht trotzdem weiter")
                    self.meldung = None
                await self.write_event(ereignis)
        except Exception as fehler:
            LOG.warning("Verbindung zu Whisper: %s", fehler)

    async def handle_event(self, ereignis):
        await self.verbinden()
        if AudioStart.is_type(ereignis.type):
            self.ton.clear()
            s = AudioStart.from_event(ereignis)
            self.format = (s.rate, s.width, s.channels)
        elif AudioChunk.is_type(ereignis.type):
            c = AudioChunk.from_event(ereignis)
            self.format = (c.rate, c.width, c.channels)
            self.ton += c.audio
        elif AudioStop.is_type(ereignis.type):
            roh = bytes(self.ton)
            self.ton.clear()
            self.meldung = asyncio.get_running_loop().run_in_executor(None, self.ohr.melden, roh, *self.format)
        await self.whisper.write_event(ereignis)
        return True

    async def disconnect(self):
        if self.leser:
            self.leser.cancel()
        if self.whisper:
            await self.whisper.disconnect()


async def main():
    p = argparse.ArgumentParser()
    p.add_argument("--uri", default="tcp://0.0.0.0:10300")
    p.add_argument("--whisper-host", default="127.0.0.1")
    p.add_argument("--whisper-port", type=int, default=10302)
    p.add_argument("--modell", default="/opt/ohr/modell/wespeaker_en_voxceleb_resnet34.onnx")
    p.add_argument("--melden-an", default="http://192.168.1.40:11435/sprecher")
    a = p.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    ohr = Ohr(a.modell, a.melden_an)
    server = AsyncServer.from_uri(a.uri)
    LOG.info("JARVIS-Ohr lauscht auf %s, Whisper auf %s:%s", a.uri, a.whisper_host, a.whisper_port)
    await server.run(lambda *args, **kw: Vermittler(ohr, a.whisper_host, a.whisper_port, *args, **kw))


if __name__ == "__main__":
    asyncio.run(main())
