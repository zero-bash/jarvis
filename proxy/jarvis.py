#!/usr/bin/env python3
"""JARVIS Baby-Prototyp: Erinnerungen speichern, wiederfinden und damit antworten."""
import argparse
import os
from pathlib import Path

import psycopg
import requests
from dotenv import load_dotenv

ORDNER = Path(__file__).resolve().parent
load_dotenv(ORDNER / ".env")

OLLAMA_URL = os.getenv("OLLAMA_URL", "http://192.168.1.20:11434")
EMBED_MODELL = "bge-m3"
CHAT_MODELL = "qwen3:4b-instruct"
MINDEST_AEHNLICHKEIT = 0.5
ARTEN = ["Tatsache", "Vermutung", "Schlussfolgerung"]


def verbinden():
    return psycopg.connect(host="127.0.0.1", port=5432, dbname="jarvis",
                           user="jarvis", password=os.environ["POSTGRES_PASSWORD"])


def einbetten(text):
    antwort = requests.post(f"{OLLAMA_URL}/api/embed",
                            json={"model": EMBED_MODELL, "input": text}, timeout=120)
    antwort.raise_for_status()
    zahlen = antwort.json()["embeddings"][0]
    return "[" + ",".join(str(z) for z in zahlen) + "]"


def merken(inhalt, art, quelle):
    vektor = einbetten(inhalt)
    with verbinden() as db:
        nr = db.execute(
            "INSERT INTO erinnerungen (inhalt, art, quelle, bedeutung) "
            "VALUES (%s, %s, %s, %s::vector) RETURNING id",
            (inhalt, art, quelle, vektor)).fetchone()[0]
    print(f"Gemerkt als Erinnerung Nr. {nr} ({art}, Quelle: {quelle}).")


def suchen(text, anzahl=5):
    vektor = einbetten(text)
    with verbinden() as db:
        return db.execute(
            "SELECT id, inhalt, art, quelle, datum, 1 - (bedeutung <=> %s::vector) "
            "FROM erinnerungen WHERE aktiv ORDER BY bedeutung <=> %s::vector LIMIT %s",
            (vektor, vektor, anzahl)).fetchall()


def zeigen(treffer):
    if not treffer:
        print("Das Gedächtnis ist noch leer.")
    for nr, inhalt, art, quelle, datum, aehnlich in treffer:
        print(f"Nr. {nr} | Ähnlichkeit {aehnlich:.2f} | {art} | {quelle} | {datum:%d.%m.%Y %H:%M}")
        print(f"    {inhalt}")


def fragen(frage, mit_gedaechtnis=True):
    system = "Du bist JARVIS, ein persönlicher Assistent. Antworte auf Deutsch, knapp und ehrlich."
    benutzt = []
    if mit_gedaechtnis:
        benutzt = [t for t in suchen(frage) if t[5] >= MINDEST_AEHNLICHKEIT]
        zeilen = [f"- [{art}, Quelle: {quelle}, {datum:%d.%m.%Y}] {inhalt}"
                  for _, inhalt, art, quelle, datum, _ in benutzt]
        system += ("\nNutze die folgenden Erinnerungen aus deinem Gedächtnis, wenn sie zur Frage passen. "
                   "Unterscheide dabei Tatsachen, Vermutungen und Schlussfolgerungen. "
                   "Wenn die Erinnerungen die Frage nicht beantworten, sag das offen und erfinde nichts.\n\n"
                   "Erinnerungen:\n" + ("\n".join(zeilen) or "(keine passenden Erinnerungen)"))
    antwort = requests.post(f"{OLLAMA_URL}/api/chat", json={
        "model": CHAT_MODELL, "stream": False,
        "messages": [{"role": "system", "content": system},
                     {"role": "user", "content": frage}]}, timeout=300)
    antwort.raise_for_status()
    print(antwort.json()["message"]["content"].strip())
    if mit_gedaechtnis:
        nummern = ", ".join(str(t[0]) for t in benutzt) or "keine"
        print(f"\n(Benutzte Erinnerungen: {nummern})")
    else:
        print("\n(Ohne Gedächtnis beantwortet)")


def main():
    parser = argparse.ArgumentParser(description="JARVIS Baby-Prototyp")
    befehle = parser.add_subparsers(dest="befehl", required=True)
    p = befehle.add_parser("merken", help="Eine neue Erinnerung speichern")
    p.add_argument("inhalt")
    p.add_argument("--art", choices=ARTEN, required=True)
    p.add_argument("--quelle", default="Alex")
    p = befehle.add_parser("suchen", help="Passende Erinnerungen anzeigen")
    p.add_argument("text")
    p = befehle.add_parser("frage", help="JARVIS etwas fragen")
    p.add_argument("frage")
    p.add_argument("--ohne-gedaechtnis", action="store_true",
                   help="Zum Vergleich ohne Erinnerungen antworten")
    a = parser.parse_args()
    if a.befehl == "merken":
        merken(a.inhalt, a.art, a.quelle)
    elif a.befehl == "suchen":
        zeigen(suchen(a.text))
    else:
        fragen(a.frage, not a.ohne_gedaechtnis)


if __name__ == "__main__":
    main()
