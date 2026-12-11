"""Legt die Tabellen der Jarvis-Chatseite an (mehrfach ausführbar)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "proxy"))
import jarvis  # noqa: E402

STARTPROJEKTE = ["Allgemein"]

with jarvis.verbinden() as db:
    db.execute("""CREATE TABLE IF NOT EXISTS chat_projekte(
        id serial PRIMARY KEY, name text NOT NULL UNIQUE,
        aktiv boolean NOT NULL DEFAULT true, erstellt timestamptz NOT NULL DEFAULT now())""")
    db.execute("""CREATE TABLE IF NOT EXISTS chat_gespraeche(
        id serial PRIMARY KEY, projekt_id int NOT NULL REFERENCES chat_projekte(id),
        titel text NOT NULL DEFAULT 'Neues Gespräch', erstellt timestamptz NOT NULL DEFAULT now(),
        geaendert timestamptz NOT NULL DEFAULT now(), aktiv boolean NOT NULL DEFAULT true)""")
    db.execute("""CREATE TABLE IF NOT EXISTS chat_nachrichten(
        id serial PRIMARY KEY, gespraech_id int NOT NULL REFERENCES chat_gespraeche(id),
        rolle text NOT NULL CHECK (rolle IN ('nutzer', 'jarvis')), text text NOT NULL,
        zeit timestamptz NOT NULL DEFAULT now(), bedeutung vector(1024))""")
    db.execute("CREATE INDEX IF NOT EXISTS chat_nachrichten_gespraech ON chat_nachrichten(gespraech_id)")
    for name in STARTPROJEKTE:
        db.execute("INSERT INTO chat_projekte(name) VALUES (%s) ON CONFLICT DO NOTHING", (name,))
    print(db.execute("SELECT id, name FROM chat_projekte ORDER BY id").fetchall())
