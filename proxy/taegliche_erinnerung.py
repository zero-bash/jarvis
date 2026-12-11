"""Tägliche Erinnerung mit Nachhaken: Ansage zu einer festen Uhrzeit, wiederholt, bis sie bestätigt ist.

Beispiele: Pflanzen gießen, Müll rausstellen, Wasser trinken. Der Zustand liegt in der Jarvis-Datenbank und
übersteht Neustarts. Ansagen alle ABSTAND_MIN Minuten bis zur Minute LETZTE_MIN der Stunde, höchstens
MAX_ANSAGEN pro Tag, mindestens ABSTAND_MIN Minuten nach der letzten (auch nach einem Neustart).
Ein unbestätigter Vortag wird bei der ersten Ansage erwähnt. Im Streamer-Modus bleibt die Ansage neutral.

Bestätigen: per Sprache ("Erinnerung erledigt", während einer offenen Erinnerung auch nur "erledigt"),
über den Knopf auf der Chatseite oder bestaetigen() direkt.

Einstellungen über Umgebungsvariablen (siehe .env.example):
  ERINNERUNG_STUNDE   volle Stunde, zu der erinnert wird (leer = Erinnerung aus)
  ERINNERUNG_TEXT     erster Satz der Ansage
"""
import os
import re
import threading
import time
from datetime import datetime, timedelta

import requests

import jarvis
import termine

STUNDE = os.environ.get("ERINNERUNG_STUNDE", "").strip()
TEXT = os.environ.get("ERINNERUNG_TEXT", "Zeit für deine tägliche Erinnerung.")
ABSTAND_MIN = 5
LETZTE_MIN = 55
MAX_ANSAGEN = 12

SAETZE = [
    TEXT,
    "Ich erinnere dich noch einmal: " + TEXT,
    "Die Erinnerung ist noch nicht bestätigt. " + TEXT,
    "Das ist wichtig: " + TEXT + " Sag mir Bescheid, wenn es erledigt ist.",
]
NEUTRAL = "Deine tägliche Erinnerung."

BESTAETIGT = re.compile(r"\berinnerung\s+(?:ist\s+)?erledigt\b", re.I)
NUR_ERLEDIGT = re.compile(r"^\W*(?:jarvis\W+)?erledigt\W*$", re.I)


def aktiv():
    return STUNDE.isdigit() and 0 <= int(STUNDE) <= 23


def tabelle():
    with jarvis.verbinden() as db:
        db.execute("CREATE TABLE IF NOT EXISTS taegliche_erinnerung (tag date PRIMARY KEY, "
                   "ansagen int NOT NULL DEFAULT 0, bestaetigt timestamptz, letzte timestamptz)")


def heute():
    return termine.jetzt().date()


def offen():
    """True, solange heute erinnert wird und noch nicht bestätigt ist."""
    if not aktiv():
        return False
    t = termine.jetzt()
    if t.hour != int(STUNDE):
        return False
    with jarvis.verbinden() as db:
        z = db.execute("SELECT bestaetigt FROM taegliche_erinnerung WHERE tag = %s", (t.date(),)).fetchone()
    return not (z and z[0])


def bestaetigen():
    with jarvis.verbinden() as db:
        db.execute("INSERT INTO taegliche_erinnerung(tag, bestaetigt) VALUES (%s, now()) ON CONFLICT (tag) "
                   "DO UPDATE SET bestaetigt = COALESCE(taegliche_erinnerung.bestaetigt, now())", (heute(),))
    print("Tägliche Erinnerung bestätigt", flush=True)


def erkennen(text):
    """Bestätigt per Sprache; 'erledigt' allein nur während einer offenen Erinnerung."""
    if not aktiv():
        return False
    if BESTAETIGT.search(text) or (NUR_ERLEDIGT.match(text) and offen()):
        bestaetigen()
        return True
    return False


def schleife():
    stunde = int(STUNDE)
    while True:
        try:
            t = termine.jetzt()
            if t.hour == stunde and t.minute <= LETZTE_MIN:
                with jarvis.verbinden() as db:
                    db.execute("INSERT INTO taegliche_erinnerung(tag) VALUES (%s) ON CONFLICT DO NOTHING", (t.date(),))
                    ansagen, bestaetigt, letzte = db.execute(
                        "SELECT ansagen, bestaetigt, letzte FROM taegliche_erinnerung WHERE tag = %s", (t.date(),)).fetchone()
                    gestern = db.execute("SELECT bestaetigt IS NULL FROM taegliche_erinnerung WHERE tag = %s",
                                         (t.date() - timedelta(days=1),)).fetchone()
                faellig = datetime.combine(t.date(), datetime.min.time(), termine.ZONE) + timedelta(hours=stunde)
                if letzte:
                    faellig = max(faellig, letzte + timedelta(minutes=ABSTAND_MIN))
                if not bestaetigt and ansagen < MAX_ANSAGEN and t >= faellig:
                    if termine.streamer():
                        satz = NEUTRAL
                    else:
                        satz = SAETZE[min(ansagen, len(SAETZE) - 1)]
                        if ansagen == 0 and gestern and gestern[0]:
                            satz += " Gestern wurde sie nicht bestätigt."
                    r = requests.post(termine.ANSAGE_URL, json={"text": satz}, timeout=15, verify=termine.HEIMNETZ_CA)
                    print(f"Tägliche Erinnerung, Ansage {ansagen + 1}: HTTP {r.status_code}", flush=True)
                    if r.status_code < 300:
                        with jarvis.verbinden() as db:
                            db.execute("UPDATE taegliche_erinnerung SET ansagen = ansagen + 1, letzte = %s WHERE tag = %s",
                                       (t, t.date()))
        except Exception as fehler:
            print(f"Tägliche Erinnerung: {fehler}", flush=True)
        time.sleep(20)


def starten():
    if not aktiv():
        print("Tägliche Erinnerung aus (ERINNERUNG_STUNDE nicht gesetzt)", flush=True)
        return
    tabelle()
    threading.Thread(target=schleife, daemon=True).start()
