#!/usr/bin/env python3
"""JARVIS-Vergleichstest: dieselben Fragen mit und ohne Gedächtnis an dasselbe Sprachmodell.

Läuft auf der Sicherheitszentrale. Nutzt die echte Anreicherung der Gedächtnis-Zwischenstation,
schaltet dabei aber alles ab, was etwas speichern oder Zustände ändern würde (Merken,
Mitschreiben, Ratgeber, Gesprächsmodus, Stimmen). Keine Internetsuche, in beiden Läufen.
Ergebnis: JSON mit allen Antworten (privat, bleibt lokal).
"""
import json
import random
import sys
import time
from datetime import datetime
from pathlib import Path

import requests

sys.path.insert(0, "/opt/jarvis")
import jarvis  # noqa: E402
import gedaechtnis_proxy as g  # noqa: E402

# Alles abschalten, was schreibt oder Zustand ändert
for name in ["mitschreiben", "auto_merken", "ratgeber_merken", "internetfund_merken", "gespraech_setzen",
             "gespraech_wach", "gespraech_auffrischen", "ratgeber_setzen", "anlern_setzen", "streamer_setzen"]:
    setattr(g, name, lambda *a, **k: None)
g.speichern = lambda inhalt: 0
g.ratgeber_stand = lambda: None
g.ratgeber_pruefen = lambda text: (None, False)
g.sprecher = lambda: (None, 0.0)
g.stimm_befehl = lambda text, wer: None
g.threading.Thread = lambda *a, **k: type("Kein", (), {"start": lambda self: None})()

BASIS = ("Du bist Jarvis, der persönliche Sprachassistent von Alex. Antworte immer auf Deutsch, "
         "kurz und natürlich, wie im Gespräch.")


def frage_stellen(nachrichten):
    r = requests.post(f"{jarvis.OLLAMA_URL}/api/chat", timeout=120, json={
        "model": jarvis.CHAT_MODELL, "stream": False, "messages": nachrichten,
        "options": {"temperature": 0.3, "num_ctx": 16384, "seed": 42, "num_predict": 350}})
    r.raise_for_status()
    return r.json()["message"]["content"].strip()


def ohne_gedaechtnis(frage):
    """Gleicher Systemtext und gleiche Regeln wie mit Gedächtnis, nur ohne Kernwissen und Suchtreffer."""
    alt_kern, alt_suchen = g.kernwissen, g.jarvis.suchen
    g.kernwissen, g.jarvis.suchen = (lambda: []), (lambda *a, **k: [])
    try:
        return g.anreichern({"model": jarvis.CHAT_MODELL, "messages": [
            {"role": "system", "content": BASIS}, {"role": "user", "content": frage}]})["messages"]
    finally:
        g.kernwissen, g.jarvis.suchen = alt_kern, alt_suchen


def main():
    fragen = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    ziel = Path(sys.argv[2])
    ergebnisse = []
    for f in fragen:
        mit_anfrage = g.anreichern({"model": jarvis.CHAT_MODELL, "messages": [
            {"role": "system", "content": BASIS}, {"role": "user", "content": f["frage"]}]})
        mit = frage_stellen(mit_anfrage["messages"])
        ohne = frage_stellen(ohne_gedaechtnis(f["frage"]))
        ergebnisse.append({**f, "mit": mit, "ohne": ohne})
        print(f"{f['nr']:2d} fertig", flush=True)
        time.sleep(0.5)
    ziel.write_text(json.dumps({"datum": f"{datetime.now():%d.%m.%Y %H:%M}", "modell": jarvis.CHAT_MODELL,
                                "ergebnisse": ergebnisse}, ensure_ascii=False, indent=1), encoding="utf-8")
    print("gespeichert:", ziel)


if __name__ == "__main__":
    main()
