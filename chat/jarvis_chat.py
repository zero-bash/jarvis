#!/usr/bin/env python3
"""Jarvis-Chatseite: Text-Chat mit Projekten, Verlauf und projektübergreifendem Gedächtnis.

Lauscht nur auf 127.0.0.1. Von außen nur über einen Reverse-Proxy mit HTTPS erreichbar machen
(für das Mikrofon verlangen Browser HTTPS) und dort auf die eigenen Geräte beschränken, siehe chat/README.md.
Jede Nachricht wird mit Bedeutungsvektor in der Jarvis-Datenbank gespeichert,
damit Jarvis sie später in jedem Projekt wiederfinden kann.
Diktieren: Der Browser nimmt auf, der Server schickt das Audio an Whisper (Wyoming) und gibt den Text zurück.
"""
import json
import os
import re
import sys
import traceback
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import requests

ORDNER = Path(__file__).resolve().parent
sys.path.insert(0, str(ORDNER.parent / "proxy"))
import jarvis  # noqa: E402
import taegliche_erinnerung  # noqa: E402

LAUSCHEN = ("127.0.0.1", int(os.environ.get("CHAT_PORT", "8096")))
NUTZER = os.environ.get("NUTZER_NAME", "").strip()
ANREDE = NUTZER or "deinen Nutzer"
VERLAUF_LAENGE = 20
MAX_TEXT = 60000
SCHWELLE_GEDAECHTNIS = jarvis.MINDEST_AEHNLICHKEIT
SCHWELLE_PROJEKT = 0.45
SCHWELLE_QUER = 0.6

SYSTEM = (
    f"Du bist Jarvis, ein persönlicher KI-Assistent für {ANREDE}. Du läufst lokal auf eigenen Servern zu Hause. "
    "Dies ist der Text-Chat, nicht die Sprachausgabe: Du darfst Listen, Absätze und Code-Blöcke mit ``` verwenden, "
    "wenn es hilft. Code-Blöcke nur für echten Code, Befehle oder Konfiguration, nie für normalen Text. "
    "Antworte auf Deutsch und duze dein Gegenüber. Sei klar und knapp, aber vollständig. "
    "Die Erinnerungen und Auszüge unten sind an dein Gegenüber gerichtet: du, dein und deine meinen darin dein Gegenüber, nicht dich. "
    "Nutze sie nur, wenn sie zur Frage passen, und erfinde nichts dazu, auch keine Zusatzdetails wie Status oder Bemerkungen. "
    "Bestätige Notizen kurz in einem Satz. Wenn du etwas aus einem anderen Projekt "
    "verwendest, nenne das Projekt. Weißt du etwas nicht, sag es ehrlich. Du kannst selbst nichts an den Systemen "
    "ändern; schlage Schritte vor, dein Gegenüber führt sie aus."
)


def db():
    return jarvis.verbinden()


WHISPER = (os.environ.get("WHISPER_HOST", "127.0.0.1"), int(os.environ.get("WHISPER_PORT", "10300")))
ORTS_VORWORT = r"(?:in|nach|von|aus|bei|um)\s+"
MAX_AUDIO = 16000 * 2 * 60 * 15  # 15 Minuten 16 kHz mono 16 bit


def korrigieren(text):
    with db() as v:
        liste = v.execute("SELECT falsch, richtig, nur_als_ort FROM korrekturen WHERE aktiv").fetchall()
    for falsch, richtig, nur_als_ort in liste:
        vorne = ORTS_VORWORT if nur_als_ort else ""
        muster = re.compile(rf"\b({vorne}){re.escape(falsch)}\b", re.IGNORECASE)
        text = muster.sub(lambda treffer: treffer.group(1) + richtig, text)
    return text


def wyoming_senden(sock, typ, daten=None, nutzlast=b""):
    kopf = {"type": typ, "version": "1.5.0"}
    roh = json.dumps(daten or {}).encode()
    kopf["data_length"] = len(roh)
    if nutzlast:
        kopf["payload_length"] = len(nutzlast)
    sock.sendall(json.dumps(kopf).encode() + b"\n" + roh + nutzlast)


def diktat(pcm):
    """Schickt 16-kHz-Mono-PCM an Whisper (Wyoming) und gibt den erkannten Text zurück."""
    import socket
    with socket.create_connection(WHISPER, timeout=300) as sock:
        wyoming_senden(sock, "transcribe", {"language": "de"})
        format_ = {"rate": 16000, "width": 2, "channels": 1}
        wyoming_senden(sock, "audio-start", format_)
        for i in range(0, len(pcm), 32000):
            wyoming_senden(sock, "audio-chunk", format_, pcm[i:i + 32000])
        wyoming_senden(sock, "audio-stop", {})
        datei = sock.makefile("rb")
        while True:
            zeile = datei.readline()
            if not zeile:
                raise ValueError("Keine Antwort von der Spracherkennung")
            kopf = json.loads(zeile)
            daten = kopf.get("data") or {}
            if kopf.get("data_length"):
                daten.update(json.loads(datei.read(kopf["data_length"])))
            if kopf.get("payload_length"):
                datei.read(kopf["payload_length"])
            if kopf.get("type") == "transcript":
                return korrigieren((daten.get("text") or "").strip())


def projekte_liste():
    with db() as v:
        projekte = v.execute("SELECT id, name FROM chat_projekte WHERE aktiv ORDER BY id").fetchall()
        gespraeche = v.execute(
            "SELECT id, projekt_id, titel, geaendert FROM chat_gespraeche WHERE aktiv ORDER BY geaendert DESC").fetchall()
    return [{"id": p, "name": n,
             "gespraeche": [{"id": g, "titel": t, "geaendert": z.isoformat()} for g, pid, t, z in gespraeche if pid == p]}
            for p, n in projekte]


def projekt_namen():
    with db() as v:
        return v.execute("SELECT id, name FROM chat_projekte WHERE aktiv").fetchall()


def genannte_projekte(text, eigenes):
    """Projekte, die im Text genannt werden (ganzer Name oder ein markantes Namenswort wie 'Garten')."""
    gefunden = []
    klein = text.lower()
    for pid, name in projekt_namen():
        if pid == eigenes:
            continue
        woerter = [w for w in re.split(r"\W+", name.lower()) if len(w) >= 2]
        if name.lower() in klein or any(re.search(rf"\b{re.escape(w)}\b", klein) for w in woerter):
            gefunden.append((pid, name))
    return gefunden


def nachricht_speichern(gid, rolle, text):
    try:
        vektor = jarvis.einbetten(text[:8000])
    except Exception as fehler:
        print(f"Kein Vektor: {fehler}", flush=True)
        vektor = None
    with db() as v:
        v.execute("INSERT INTO chat_nachrichten(gespraech_id, rolle, text, bedeutung) VALUES (%s, %s, %s, %s::vector)",
                  (gid, rolle, text, vektor))
        v.execute("UPDATE chat_gespraeche SET geaendert = now() WHERE id = %s", (gid,))
    return vektor


def in_projekt_suchen(vektor, pid, anzahl=6):
    with db() as v:
        return v.execute(
            "SELECT n.text, n.rolle, g.titel, n.zeit, 1 - (n.bedeutung <=> %s::vector) FROM chat_nachrichten n "
            "JOIN chat_gespraeche g ON g.id = n.gespraech_id WHERE g.aktiv AND g.projekt_id = %s "
            "AND n.bedeutung IS NOT NULL ORDER BY n.bedeutung <=> %s::vector LIMIT %s",
            (vektor, pid, vektor, anzahl)).fetchall()


def quer_suchen(vektor, gid, anzahl=3):
    with db() as v:
        return v.execute(
            "SELECT n.text, n.rolle, g.titel, n.zeit, 1 - (n.bedeutung <=> %s::vector), p.name FROM chat_nachrichten n "
            "JOIN chat_gespraeche g ON g.id = n.gespraech_id JOIN chat_projekte p ON p.id = g.projekt_id "
            "WHERE g.aktiv AND g.id <> %s AND n.bedeutung IS NOT NULL ORDER BY n.bedeutung <=> %s::vector LIMIT %s",
            (vektor, gid, vektor, anzahl)).fetchall()


def gedaechtnis(vektor):
    with db() as v:
        kern = v.execute("SELECT inhalt FROM erinnerungen WHERE aktiv AND kern ORDER BY id").fetchall()
        treffer = v.execute(
            "SELECT id, inhalt, art, 1 - (bedeutung <=> %s::vector) FROM erinnerungen WHERE aktiv "
            "ORDER BY bedeutung <=> %s::vector LIMIT 6", (vektor, vektor)).fetchall()
    return [k[0] for k in kern], [t for t in treffer if t[3] >= SCHWELLE_GEDAECHTNIS]


def kurz(text, laenge=600):
    text = text.strip()
    return text if len(text) <= laenge else text[:laenge] + " …"


def antworten(gid, text):
    with db() as v:
        zeile = v.execute("SELECT g.projekt_id, p.name FROM chat_gespraeche g JOIN chat_projekte p ON p.id = g.projekt_id "
                          "WHERE g.id = %s AND g.aktiv", (gid,)).fetchone()
        if not zeile:
            raise ValueError("Gespräch nicht gefunden")
        pid, pname = zeile
        verlauf = v.execute("SELECT rolle, text FROM chat_nachrichten WHERE gespraech_id = %s ORDER BY id DESC LIMIT %s",
                            (gid, VERLAUF_LAENGE)).fetchall()[::-1]
        erste = v.execute("SELECT count(*) FROM chat_nachrichten WHERE gespraech_id = %s", (gid,)).fetchone()[0] == 0
    vektor = nachricht_speichern(gid, "nutzer", text)
    if erste:
        with db() as v:
            v.execute("UPDATE chat_gespraeche SET titel = %s WHERE id = %s", (kurz(text.splitlines()[0], 60), gid))

    teile = [SYSTEM, f"Aktuelles Projekt: {pname}. Jetzt ist es {datetime.now():%H:%M} Uhr am {datetime.now():%d.%m.%Y}."]
    quellen = []
    if vektor:
        kern, treffer = gedaechtnis(vektor)
        if kern:
            teile.append("Das weißt du sicher über dein Gegenüber:\n" + "\n".join(f"- {k}" for k in kern))
        if treffer:
            teile.append("Erinnerungen, die passen könnten:\n" + "\n".join(f"- [Nr. {nr}, {art}] {inh}" for nr, inh, art, _ in treffer))
            quellen += [f"Erinnerung {nr}" for nr, *_ in treffer]
        genannt = genannte_projekte(text, pid)
        for opid, oname in genannt:
            funde = [f for f in in_projekt_suchen(vektor, opid) if f[4] >= SCHWELLE_PROJEKT]
            if funde:
                teile.append(f"Dein Gegenüber spricht das Projekt „{oname}“ an. Auszüge aus Gesprächen in diesem Projekt:\n" + "\n".join(
                    f"- [{titel}, {zeit:%d.%m.%Y}, {'Du' if rolle == 'nutzer' else 'Jarvis'}] {kurz(t)}" for t, rolle, titel, zeit, _ in funde))
            else:
                teile.append(f"Dein Gegenüber spricht das Projekt „{oname}“ an, aber dort gibt es noch keine passenden Gesprächsauszüge. Sag das ehrlich.")
            quellen.append(f"Projekt {oname}")
        if not genannt:
            quer = [f for f in quer_suchen(vektor, gid) if f[4] >= SCHWELLE_QUER]
            if quer:
                teile.append("Passende Stellen aus früheren Gesprächen:\n" + "\n".join(
                    f"- [Projekt {proj}, {titel}, {zeit:%d.%m.%Y}] {kurz(t)}" for t, rolle, titel, zeit, _, proj in quer))
                quellen += sorted({f"Projekt {f[5]}" for f in quer})

    if taegliche_erinnerung.erkennen(text):
        teile.append("Die tägliche Erinnerung wurde gerade als erledigt bestätigt und gespeichert. Bestätige kurz.")
    nachrichten = [{"role": "system", "content": "\n\n".join(teile)}]
    for rolle, t in verlauf:
        nachrichten.append({"role": "user" if rolle == "nutzer" else "assistant", "content": t})
    nachrichten.append({"role": "user", "content": text})
    antwort = requests.post(f"{jarvis.OLLAMA_URL}/api/chat", timeout=300, json={
        "model": jarvis.CHAT_MODELL, "messages": nachrichten, "stream": False,
        "options": {"num_ctx": 16384, "temperature": 0.3}})
    antwort.raise_for_status()
    inhalt = antwort.json()["message"]["content"].strip()
    inhalt = re.sub(r"^```(?:markdown|md|text)?\s*\n(.*?)\n```", r"\1", inhalt, count=1, flags=re.S).strip()
    inhalt = inhalt or "Dazu habe ich gerade keine Antwort."
    nachricht_speichern(gid, "jarvis", inhalt)
    return {"antwort": inhalt, "quellen": quellen}


class Seite(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        print(f"{self.address_string()} {format % args}", flush=True)

    def json_senden(self, daten, status=200):
        roh = json.dumps(daten, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(roh)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(roh)

    def do_GET(self):
        try:
            if self.path in ("/", "/index.html"):
                roh = (ORDNER / "index.html").read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(roh)))
                self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'")
                self.end_headers()
                self.wfile.write(roh)
            elif self.path == "/api/projekte":
                self.json_senden(projekte_liste())
            elif m := re.fullmatch(r"/api/gespraech/(\d+)", self.path):
                with db() as v:
                    zeilen = v.execute("SELECT rolle, text, zeit FROM chat_nachrichten WHERE gespraech_id = %s ORDER BY id",
                                       (int(m[1]),)).fetchall()
                self.json_senden([{"rolle": r, "text": t, "zeit": z.isoformat()} for r, t, z in zeilen])
            elif self.path == "/gesund":
                self.json_senden({"ok": True})
            else:
                self.send_error(404)
        except Exception:
            traceback.print_exc()
            self.json_senden({"fehler": "Interner Fehler"}, 500)

    def do_POST(self):
        if self.headers.get("X-Jarvis") != "1":
            self.send_error(403, "Nicht erlaubt")
            return
        try:
            laenge = int(self.headers.get("Content-Length", 0))
            if self.path == "/api/diktat":
                if not 0 < laenge <= MAX_AUDIO:
                    self.json_senden({"fehler": "Aufnahme leer oder zu lang (max. 15 Minuten)"}, 413)
                    return
                self.json_senden({"text": diktat(self.rfile.read(laenge))})
                return
            if laenge > MAX_TEXT * 4:
                self.json_senden({"fehler": "Zu lang"}, 413)
                return
            daten = json.loads(self.rfile.read(laenge) or b"{}")
            if self.path == "/api/projekt":
                name = str(daten.get("name", "")).strip()[:80]
                if not name:
                    raise ValueError("Name fehlt")
                with db() as v:
                    v.execute("INSERT INTO chat_projekte(name) VALUES (%s) ON CONFLICT (name) DO UPDATE SET aktiv = true", (name,))
                self.json_senden({"ok": True})
            elif self.path == "/api/erinnerung":
                taegliche_erinnerung.bestaetigen()
                self.json_senden({"ok": True})
            elif self.path == "/api/gespraech":
                with db() as v:
                    gid = v.execute("INSERT INTO chat_gespraeche(projekt_id) VALUES (%s) RETURNING id",
                                    (int(daten["projekt_id"]),)).fetchone()[0]
                self.json_senden({"id": gid})
            elif m := re.fullmatch(r"/api/gespraech/(\d+)/aus", self.path):
                with db() as v:
                    v.execute("UPDATE chat_gespraeche SET aktiv = false WHERE id = %s", (int(m[1]),))
                self.json_senden({"ok": True})
            elif self.path == "/api/nachricht":
                text = str(daten.get("text", "")).strip()[:MAX_TEXT]
                if not text:
                    raise ValueError("Text fehlt")
                self.json_senden(antworten(int(daten["gespraech_id"]), text))
            else:
                self.send_error(404)
        except (ValueError, KeyError) as fehler:
            self.json_senden({"fehler": str(fehler)}, 400)
        except Exception:
            traceback.print_exc()
            self.json_senden({"fehler": "Interner Fehler, Details im Protokoll"}, 500)


if __name__ == "__main__":
    print(f"Jarvis-Chatseite lauscht auf {LAUSCHEN[0]}:{LAUSCHEN[1]}", flush=True)
    ThreadingHTTPServer(LAUSCHEN, Seite).serve_forever()
