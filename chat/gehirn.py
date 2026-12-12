"""Daten für Jarvis' Gehirn-Ansicht: Erinnerungen als Punkte im Raum (ohne Text), Verbindungen, Zustand, Profile.

Es verlässt nichts das Haus; die Ansicht bekommt nur Nummern und Koordinaten, nie Inhalte.
"""
import json
import math
import random
import time
from pathlib import Path

import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import jarvis  # noqa: E402
import requests  # noqa: E402

_CACHE = {"zeit": 0.0, "daten": None}
FARBEN_START = {"Alex": "#7fc65a", "Max": "#ff8a2a", "Sam": "#b48ce0"}   # Moosgrün, Orange, Flieder


def _richtungen(dim, anzahl=3, saat=42):
    zufall = random.Random(saat)
    return [[zufall.gauss(0, 1) for _ in range(dim)] for _ in range(anzahl)]


def punkte():
    """Erinnerungen als 3D-Punkte (Zufallsprojektion der Bedeutungsvektoren) plus je zwei nächste Nachbarn."""
    if _CACHE["daten"] and time.time() - _CACHE["zeit"] < 600:
        return _CACHE["daten"]
    with jarvis.verbinden() as db:
        zeilen = db.execute("SELECT id, bedeutung::text, kern FROM erinnerungen WHERE aktiv AND bedeutung IS NOT NULL ORDER BY id").fetchall()
        kanten = db.execute(
            "SELECT a.id, n.id FROM erinnerungen a CROSS JOIN LATERAL ("
            " SELECT b.id FROM erinnerungen b WHERE b.aktiv AND b.id <> a.id AND b.bedeutung IS NOT NULL"
            " ORDER BY b.bedeutung <=> a.bedeutung LIMIT 2) n WHERE a.aktiv AND a.bedeutung IS NOT NULL").fetchall()
    vektoren = [(nr, json.loads(v), k) for nr, v, k in zeilen]
    if not vektoren:
        return {"punkte": [], "kanten": []}
    achsen = _richtungen(len(vektoren[0][1]))
    roh = [(nr, [sum(a * b for a, b in zip(v, achse)) for achse in achsen], k) for nr, v, k in vektoren]
    # auf eine Kugel um den Mittelpunkt bringen, damit die Wolke rund wirkt
    mitte = [sum(p[1][i] for p in roh) / len(roh) for i in range(3)]
    ergebnis = []
    for nr, xyz, k in roh:
        d = [xyz[i] - mitte[i] for i in range(3)]
        laenge = math.sqrt(sum(x * x for x in d)) or 1.0
        radius = 0.55 + 0.45 * min(1.0, laenge / 0.9)
        ergebnis.append({"id": nr, "x": round(d[0] / laenge * radius, 4), "y": round(d[1] / laenge * radius, 4),
                         "z": round(d[2] / laenge * radius, 4), "kern": bool(k)})
    daten = {"punkte": ergebnis, "kanten": [[a, b] for a, b in kanten]}
    _CACHE.update(zeit=time.time(), daten=daten)
    return daten


def zustand():
    try:
        d = requests.get("http://127.0.0.1:11435/gehirn", timeout=2).json()
        d["alter"] = round(time.time() - d.get("zeit", 0), 1)
        return d
    except Exception:
        return {"person": None, "benutzt": [], "alter": None}


def _tabelle(db):
    db.execute("CREATE TABLE IF NOT EXISTS gehirn_profile (id serial PRIMARY KEY, person text NOT NULL UNIQUE, farbe text, "
               "helligkeit real NOT NULL DEFAULT 1.0, tempo real NOT NULL DEFAULT 1.0, aktiv boolean NOT NULL DEFAULT true, notiz text)")
    db.execute("ALTER TABLE gehirn_profile ADD COLUMN IF NOT EXISTS einstellungen jsonb NOT NULL DEFAULT '{}'::jsonb")


def profile():
    with jarvis.verbinden() as db:
        _tabelle(db)
        zeilen = db.execute("SELECT person, farbe, helligkeit, tempo, aktiv, einstellungen FROM gehirn_profile ORDER BY id").fetchall()
    return [{"person": p, "farbe": f or FARBEN_START.get(p, "#7fc65a"), "helligkeit": h, "tempo": t, "aktiv": a,
             "einstellungen": e or {}} for p, f, h, t, a, e in zeilen]


def profil_speichern(daten):
    person = str(daten.get("person", ""))[:40]
    farbe = str(daten.get("farbe", ""))[:9]
    if not person or (farbe and not (farbe.startswith("#") and len(farbe) in (4, 7))):
        raise ValueError("Person oder Farbe ungültig")
    einstellungen = daten.get("einstellungen") if isinstance(daten.get("einstellungen"), dict) else {}
    einstellungen = {k: v for k, v in einstellungen.items() if isinstance(v, (int, float, str, bool))}
    with jarvis.verbinden() as db:
        _tabelle(db)
        n = db.execute("UPDATE gehirn_profile SET farbe = COALESCE(NULLIF(%s, ''), farbe), helligkeit = %s, tempo = %s, "
                       "einstellungen = %s WHERE person = %s AND aktiv",
                       (farbe, float(daten.get("helligkeit", 1.0)), float(daten.get("tempo", 1.0)),
                        json.dumps(einstellungen), person)).rowcount
    if not n:
        raise ValueError("Profil nicht gefunden oder pausiert")
    return {"ok": True}
