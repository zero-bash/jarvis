#!/usr/bin/env python3
"""JARVIS Gedächtnis-Proxy: sitzt zwischen Home Assistant und Ollama.

Zu jeder Frage holt er passende Erinnerungen und gibt sie dem Sprachmodell mit.
Sätze, die mit "Merke" beginnen, speichert er als Vermutung im Gedächtnis.
Bekannte Verhörer (Tabelle korrekturen) bessert er vorher in der Frage aus.
Kernwissen (Spalte kern) gibt er bei jeder Frage mit, ohne Suche.
Per Sprache lassen sich Vermutungen auflisten, bestätigen (-> Tatsache) oder verwerfen (-> abgeschaltet).
"""
import json
from datetime import datetime
import re
import sys
import os
import threading
import urllib3
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
import jarvis  # noqa: E402  (nutzt .env, Datenbank und Ollama-Adresse von jarvis.py)

LAUSCHEN = ("0.0.0.0", 11435)
ERLAUBT = {"127.0.0.1", os.environ.get("HA_IP", "192.168.1.10")}
KORREKTUR_LESER = {"127.0.0.1", os.environ.get("KI_IP", "192.168.1.20")}
MERK_MUSTER = re.compile(r"^\s*((jarvis|javis|java)\W+)?merke?(\s+dir)?\s*[:,]?\s+(?P<inhalt>.+)$",
                         re.IGNORECASE | re.DOTALL)
ORTS_VORWORT = r"(?:in|nach|von|aus|bei|um)\s+"
ANREDE = r"^\s*(?:(?:jarvis|javis|java)\W+)?(?:(?:ja|jo|jep|genau|okay|ok)\W+)?"
NUMMER = r"(?:(?:erinnerung|vermutung|nummer|nr\.?)\s*)?(?P<nr>\d+)"
NUMMER2 = NUMMER.replace("<nr>", "<nr2>")
LISTE_MUSTER = re.compile(ANREDE + r"(?:welche|hast\s+du|gibt\s+es)\b[\w\s]{0,20}?\bvermutung(?:en)?(?:\s+\w+){0,4}\s*[?.!]?\s*$", re.IGNORECASE)
BESTAETIGT_MUSTER = re.compile(
    ANREDE + r"(?:(?:bestätige|bestaetige)\s+(?:die\s+)?" + NUMMER + r"|" + NUMMER2
    + r"\W+(?:stimmt|ist\s+richtig))\s*[.!]?\s*$", re.IGNORECASE)
VERWORFEN_MUSTER = re.compile(
    ANREDE + r"(?:(?:verwirf|vergiss)\s+(?:die\s+)?" + NUMMER + r"|" + NUMMER2
    + r"\W+(?:stimmt\s+nicht|ist\s+falsch))\s*[.!]?\s*$", re.IGNORECASE)
DAS_STIMMT_MUSTER = re.compile(
    ANREDE + r"(?:das\s+)?(?:stimmt|ist\s+richtig|ist\s+korrekt|passt)(?:\s+(?:so|genau|auch))?\s*[.!]?\s*$",
    re.IGNORECASE)


def korrigieren(text):
    with jarvis.verbinden() as db:
        liste = db.execute("SELECT falsch, richtig, nur_als_ort FROM korrekturen WHERE aktiv").fetchall()
    for falsch, richtig, nur_als_ort in liste:
        vorne = ORTS_VORWORT if nur_als_ort else ""
        muster = re.compile(rf"\b({vorne}){re.escape(falsch)}\b", re.IGNORECASE)
        text = muster.sub(lambda treffer: treffer.group(1) + richtig, text)
    return text


STREAMER_MUSTER = re.compile(ANREDE + r"(?:schalte?\s+)?(?:den\s+)?stream\w*\W*modus\W*(?P<wert>an|ein|aus)\w*\W*$", re.I)


def streamer():
    try:
        with jarvis.verbinden() as db:
            z = db.execute("SELECT wert FROM einstellungen WHERE name = 'streamer_modus'").fetchone()
        return bool(z and z[0] == "an")
    except Exception as fehler:
        print(f"Streamer-Modus nicht lesbar: {fehler}", flush=True)
        return False


def streamer_setzen(wert):
    with jarvis.verbinden() as db:
        db.execute("UPDATE einstellungen SET wert = %s, datum = now() WHERE name = 'streamer_modus'", (wert,))
    print(f"Streamer-Modus: {wert}", flush=True)


GESPRAECH_AN = re.compile(ANREDE + r"(?:(?:schalte?\s+)?(?:den\s+)?gespr\w+ch\w*\W*modus\W*(?:an|ein)\w*|h\w+r\s+(?:mir\s+)?zu|bleib\w*\s+wach)\W*$", re.I)
GESPRAECH_AUS = re.compile(ANREDE + r"(?:(?:schalte?\s+)?(?:den\s+)?gespr\w+ch\w*\W*modus\W*aus\w*|ruhe\w*(?:\W*modus)?|schlaf\w*(?:\s+\w+)?|(?:danke\W*)?das\s+war'?s|ende|gute\s+nacht)(?:\W+bitte)?\W*$", re.I)
GESPRAECH_ENDE = re.compile(r"\b(?:(?:dann\s+)?das\s+w(?:a|ä|ae)r(?:'?s|\s+es)(?:\s+dann)?|dann\s+w(?:a|ä|ae)r'?s\s+das|dass\s+es\s+das\s+w(?:a|ä|ae)r|ruhe\s*modus|gute\s+nacht|gespr\w+ch\w*\W*modus\W*aus|schluss\s+f(?:ü|ue)r\s+heute|tsch(?:ü|ue)ss|bis\s+(?:dann|sp(?:ä|ae)ter|morgen)|danke\W*das\s+reicht|ich\s+bin\s+fertig)\W*(?:bitte|jarvis|alex)?\W*$", re.I)
GESPRAECH_MINUTEN = 5


def gespraech():
    try:
        with jarvis.verbinden() as db:
            z = db.execute("SELECT wert, datum > now() - make_interval(mins => %s) FROM einstellungen WHERE name = 'gespraech_modus'", (GESPRAECH_MINUTEN,)).fetchone()
        return bool(z and z[0] == "an" and z[1])
    except Exception as fehler:
        print(f"Gespraechsmodus nicht lesbar: {fehler}", flush=True)
        return False


def gespraech_setzen(wert):
    with jarvis.verbinden() as db:
        if db.execute("UPDATE einstellungen SET wert = %s, datum = now() WHERE name = 'gespraech_modus'", (wert,)).rowcount == 0:
            db.execute("INSERT INTO einstellungen (name, wert, datum) VALUES ('gespraech_modus', %s, now())", (wert,))
    print(f"Gespraechsmodus: {wert}", flush=True)


def gespraech_auffrischen():
    try:
        with jarvis.verbinden() as db:
            db.execute("UPDATE einstellungen SET datum = now() WHERE name = 'gespraech_modus' AND wert = 'an' AND datum > now() - make_interval(mins => %s)", (GESPRAECH_MINUTEN,))
    except Exception as fehler:
        print(f"Gespraechsmodus nicht auffrischbar: {fehler}", flush=True)


def gespraech_wach():
    if gespraech():
        gespraech_auffrischen()
    else:
        gespraech_setzen("an")


def kernwissen():
    with jarvis.verbinden() as db:
        return db.execute("SELECT id, inhalt FROM erinnerungen WHERE aktiv AND kern" + (" AND NOT privat" if streamer() else "") + " ORDER BY id").fetchall()


def speichern(inhalt):
    vektor = jarvis.einbetten(inhalt)
    with jarvis.verbinden() as db:
        return db.execute(
            "INSERT INTO erinnerungen (inhalt, art, quelle, bedeutung) "
            "VALUES (%s, 'Vermutung', 'Home Assistant (Sprache)', %s::vector) RETURNING id",
            (inhalt, vektor)).fetchone()[0]


def internetfrage(anfrage):
    n = anfrage.get("messages") or []
    letzte = max((i for i, m in enumerate(n) if m.get("role") == "user"), default=None)
    if letzte is None or n[-1].get("role") != "tool":
        return None
    seit = n[letzte + 1:]
    if "internetsuche" not in json.dumps([m.get("tool_calls") for m in seit], ensure_ascii=False):
        return None
    urls = re.findall(r"https?://[^\s\"'<>\\]+", " ".join(str(m.get("content", "")) for m in seit if m.get("role") == "tool"))
    roh = " ".join(str(m.get("content", "")) for m in seit if m.get("role") == "tool")
    q = re.findall(r"""["']quellen["']\s*:\s*\[\s*["'](https?://[^"']+)""", roh)
    return str(n[letzte].get("content", "")).strip(), (q[0] if q else (urls[0] if urls else ""))


AUSREDE = re.compile(r"wei(ß|ss) (ich )?(es )?nicht|keine (spezifischen |passenden |genauen )?(erinnerung|information|angabe|daten)|nichts gefunden|kann ich (dir )?nicht", re.I)


def internetfund_merken(frage, url, roh):
    teile = []
    for zeile in roh.decode("utf-8", "replace").splitlines():
        try:
            teile.append(json.loads(zeile).get("message", {}).get("content", ""))
        except ValueError:
            pass
    antwort = "".join(teile).strip()
    if len(antwort) < 15:
        return
    if PRIVAT.search(frage) or AUSREDE.search(antwort) or satzfetzen(frage):
        print(f"Internetfund nicht gemerkt: {frage}", flush=True)
        return
    inhalt = f"Auf die Frage: {frage} fand Jarvis im Internet: {antwort}"
    quelle = "Internetsuche" + (f" ({url})" if url else "")
    vektor = jarvis.einbetten(inhalt)
    with jarvis.verbinden() as db:
        nr = db.execute(
            "INSERT INTO erinnerungen (inhalt, art, quelle, bedeutung) "
            "VALUES (%s, 'Vermutung', %s, %s::vector) RETURNING id",
            (inhalt, quelle, vektor)).fetchone()[0]
    print(f"Internetfund gemerkt als Nr. {nr}: {quelle}", flush=True)


SEARX = os.environ.get("SEARX_URL", "http://192.168.1.30:30053/search")
AUSWEICH = re.compile(r"wei(ß|ss) (ich )?(es )?(leider )?nicht|was (du )?(meinst|gemeint)|meinst du|kl(ä|ae)r|recherchier|nachschau|nachsehen|schau(e)? .{0,20}nach|such(e|en)? .{0,30}(internet|netz|nach)|keine (informationen|angaben|daten)|nicht (genau )?bekannt|kann ich (dir )?(leider )?nicht sagen|internetsuche auf|keine erinnerung|ich schau(e)? (mal )?(eben )?nach", re.I)
FRAGE_WORT = re.compile(r"\b(wer|wen|wem|wessen|was|wie(?!\s+(?:sch\w+n|toll|gut|nett|cool|super|klasse|lieb))|wo|woher|wohin|wann|warum|wieso|weshalb|welche\w*)\b", re.I)
FRAGE_ANFANG = re.compile(ANREDE + r"(kannst|k\w+nntest|hast|bist|ist|sind|gibt|wei\w*t|sag|nenn|erz\w+hl|erkl\w+r|such|finde?|schalte?|mach|spiel|stell|zeig|wiederhol|vergleich|rechne)\b", re.I)
SCHALT_ENDE = re.compile(r"\b(an|aus|ein|lauter|leiser|pause|weiter|stopp)\W*$", re.I)


SMALLTALK = re.compile(r"\bwie geht'?s\b|\bwie geht es (dir|euch)\b|\bwie l\w+uft'?s\b|\balles (gut|klar)\b|\bbist du (noch )?(da|wach|bereit|online)\b|\bh\w+rst du mich\b|^\W*(hallo|hi|moin|servus|guten (morgen|tag|abend))\W*(jarvis|javis)?\W*$", re.I)
PERSOENLICH = re.compile(r"\b(ich|mich|mir|mein\w*|wir|uns\w*|alex\w*|sohn\w*|frau|familie|kind\w*)\b", re.I)


def privat_nr():
    with jarvis.verbinden() as db:
        return {r[0] for r in db.execute("SELECT id FROM erinnerungen WHERE aktiv AND privat").fetchall()}


EMOJI = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F\u200D]")


AUSSPRACHE = {"zeit": 0.0, "liste": []}
UHRZEIT = re.compile(r"\b(\d{1,2}):(\d{2})(?:\s*Uhr)?\b")


def aussprache_liste():
    if datetime.now().timestamp() - AUSSPRACHE["zeit"] > 60:
        AUSSPRACHE["zeit"] = datetime.now().timestamp()
        try:
            with jarvis.verbinden() as db:
                zeilen = db.execute("SELECT wort, sprich FROM aussprache WHERE aktiv ORDER BY length(wort) DESC").fetchall()
            AUSSPRACHE["liste"] = [(re.compile(r"\b" + re.escape(w) + r"\b", re.I), s) for w, s in zeilen]
        except Exception as fehler:
            print(f"Aussprache-Liste nicht lesbar: {fehler}", flush=True)
    return AUSSPRACHE["liste"]


def aussprechen(text):
    text = EMOJI.sub("", text)
    text = UHRZEIT.sub(lambda m: f"{int(m[1])} Uhr" + ("" if m[2] == "00" else f" {int(m[2])}"), text)
    for muster, sprich in aussprache_liste():
        text = muster.sub(lambda _: sprich, text)
    return text


def emoji_weg(zeile, stand):
    try:
        d = json.loads(zeile)
    except Exception:
        return zeile
    m = d.get("message") or {}
    if not isinstance(m.get("content"), str):
        return zeile
    ganz = stand["rest"] + m["content"]
    if d.get("done"):
        teil, stand["rest"] = ganz, ""
    else:
        schnitt = max(ganz.rfind(" "), ganz.rfind("\n"))
        schnitt = max(ganz.rfind(" ", 0, max(schnitt, 0)), ganz.rfind("\n", 0, max(schnitt, 0)))
        teil, stand["rest"] = (ganz[:schnitt + 1], ganz[schnitt + 1:]) if schnitt >= 0 else ("", ganz)
    m["content"] = aussprechen(teil)
    stand["text"] = stand.get("text", "") + m["content"]
    if d.get("done") and stand.get("weiter") and stand.get("text", "").strip() and not stand["text"].rstrip().endswith("?"):
        m["content"] += " ?"
        stand["text"] += " ?"
    if d.get("done") and stand["text"].strip():
        print(f"Antwort: {stand['text'].strip()}", flush=True)
        stand["text"] = ""
    return json.dumps(d, ensure_ascii=False).encode()


def plaudern_pruefen(text):
    if SMALLTALK.search(text):
        return True
    return "?" not in text and not FRAGE_WORT.search(text) and not FRAGE_ANFANG.match(text) and not SCHALT_ENDE.search(text) and not MERK_MUSTER.match(text)


PRIVAT = re.compile(r"\b(ich|mich|mir|mein\w*|wir|uns\w*|alex\w*)\b", re.I)


def zwangsfrage(anfrage):
    n = anfrage.get("messages") or []
    if not n or n[-1].get("role") != "user" or not isinstance(n[-1].get("content"), str):
        return None
    text = re.sub(r"^\s*(hey\s+)?(jarvis|javis)\s*[,!.]?\s*", "", n[-1]["content"].strip(), flags=re.I)
    if len(text.split()) < 3 or PRIVAT.search(text) or MERK_MUSTER.match(text):
        return None
    if SELBST.search(text) and not NUTZER_WORT.search(text):
        return None
    if MUSIK.search(text) or HAUSTUER.search(text) or satzfetzen(text):
        return None
    return text


def antwort_lesen(roh):
    text, werkzeug = [], False
    for zeile in roh.decode("utf-8", "replace").splitlines():
        try:
            m = json.loads(zeile).get("message", {})
        except ValueError:
            continue
        text.append(m.get("content", ""))
        werkzeug = werkzeug or bool(m.get("tool_calls"))
    return "".join(text), werkzeug


def searx(frage):
    r = requests.get(SEARX, params={"q": frage, "format": "json", "language": "de"}, timeout=10)
    return [{"titel": e.get("title", ""), "text": (e.get("content") or "")[:300], "url": e.get("url", "")}
            for e in r.json().get("results", [])[:3]]


def vermutungen():
    with jarvis.verbinden() as db:
        return db.execute("SELECT id, inhalt FROM erinnerungen WHERE aktiv AND art = 'Vermutung' "
                          "ORDER BY id DESC LIMIT 5").fetchall()


def bestaetigen(nr):
    with jarvis.verbinden() as db:
        zeile = db.execute(
            "UPDATE erinnerungen SET art = 'Tatsache', quelle = quelle || ' (bestätigt von Alex per Sprache am ' "
            "|| to_char(now(), 'DD.MM.YYYY') || ')' WHERE id = %s AND aktiv AND art = 'Vermutung' "
            "RETURNING inhalt", (nr,)).fetchone()
    return zeile[0] if zeile else None


def verwerfen(nr):
    with jarvis.verbinden() as db:
        zeile = db.execute(
            "UPDATE erinnerungen SET aktiv = false WHERE id = %s AND aktiv AND art = 'Vermutung' "
            "RETURNING inhalt", (nr,)).fetchone()
    return zeile[0] if zeile else None


def letzte_sprach_vermutung():
    with jarvis.verbinden() as db:
        zeile = db.execute(
            "SELECT id FROM erinnerungen WHERE aktiv AND art = 'Vermutung' AND quelle = 'Home Assistant (Sprache)' "
            "AND datum > now() - interval '15 minutes' ORDER BY id DESC LIMIT 1").fetchone()
    return zeile[0] if zeile else None


TAG_MUSTER = re.compile(ANREDE + r"(?:wie\s+war\s+(?:dein|der|unser)\s+tag|tagesr(?:ü|ue)ckblick)\b", re.IGNORECASE)


def mitschreiben(text):
    try:
        with jarvis.verbinden() as db:
            db.execute("INSERT INTO gespraeche (text) VALUES (%s)", (text,))
    except Exception as fehler:
        print(f"Mitschreiben fehlgeschlagen: {fehler}", flush=True)


def tagesrueckblick():
    jetzt = datetime.now().astimezone()
    beginn = jetzt.replace(hour=0, minute=0, second=0, microsecond=0)
    heute = f"{jetzt:%d.%m.%Y}"
    with jarvis.verbinden() as db:
        fragen = db.execute("SELECT zeit, text FROM gespraeche WHERE aktiv AND zeit >= %s ORDER BY zeit",
                            (beginn,)).fetchall()
        neu = db.execute("SELECT id, art, inhalt FROM erinnerungen WHERE aktiv AND datum >= %s ORDER BY id",
                         (beginn,)).fetchall()
        bestaetigt = db.execute("SELECT id, inhalt FROM erinnerungen WHERE aktiv AND quelle LIKE %s ORDER BY id",
                                (f"%bestätigt von Alex per Sprache am {heute}%",)).fetchall()
    print(f"Tagesrückblick: {len(fragen)} Fragen, {len(neu)} neu, {len(bestaetigt)} bestätigt", flush=True)
    zeilen = "\n".join(f"- {z.astimezone():%H:%M} Uhr: {t}" for z, t in fragen[-80:]) or "- keine"
    neu_z = "\n".join(f"- Nr. {nr} ({art}): {inhalt}" for nr, art, inhalt in neu) or "- keine"
    best_z = "\n".join(f"- Nr. {nr}: {inhalt}" for nr, inhalt in bestaetigt) or "- keine"
    return (f"Alex möchte einen Tagesrückblick für heute, den {heute}. Fasse sachlich und kurz zusammen, worüber Alex "
            "heute mit dir gesprochen hat (Themen bündeln, nicht jede Frage einzeln aufzählen), was du heute Neues "
            "gelernt hast und was Alex bestätigt hat. Erfinde nichts dazu und beschreibe keine eigenen Gefühle. "
            "Wenn wenig passiert ist, sag das ehrlich.\n\n"
            "Fragen und Sätze von Alex heute:\n" + zeilen
            + "\n\nHeute neu in deinem Gedächtnis:\n" + neu_z
            + "\n\nHeute von Alex bestätigt:\n" + best_z)


def verwalten(text):
    """Sprachbefehle rund um Vermutungen. Gibt einen Hinweis für das Modell zurück oder None."""
    if GESPRAECH_AN.match(text):
        gespraech_setzen("an")
        return ("Der Gespraechsmodus ist jetzt an: Alex kann ohne Weckwort weiterreden. "
                "Bestaetige das ganz kurz, zum Beispiel: Ich hoere zu.")
    if GESPRAECH_AUS.match(text) or GESPRAECH_ENDE.search(text):
        gespraech_setzen("aus")
        return "Der Gespraechsmodus ist jetzt aus. Antworte nur mit diesen drei Worten: Okay, bis dann."
    s = STREAMER_MUSTER.match(text)
    if s:
        wert = "aus" if s["wert"].lower() == "aus" else "an"
        streamer_setzen(wert)
        return f"Der Streamer-Modus ist jetzt {wert}. Bestaetige das in einem ganz kurzen Satz."
    if TAG_MUSTER.match(text):
        return tagesrueckblick()
    if LISTE_MUSTER.match(text):
        liste = vermutungen()
        if not liste:
            return "Es gibt gerade keine offenen Vermutungen. Sag das dem Nutzer kurz."
        zeilen = "\n".join(f"- Nummer {nr}: {inhalt}" for nr, inhalt in liste)
        return ("Das sind die neuesten offenen Vermutungen in deinem Gedächtnis. Lies sie dem Nutzer mit Nummer vor "
                "und sag dazu, dass er mit 'Nummer X stimmt' bestätigen oder mit 'Nummer X stimmt nicht' verwerfen kann:\n"
                + zeilen)
    treffer = BESTAETIGT_MUSTER.match(text)
    nr = int(treffer["nr"] or treffer["nr2"]) if treffer else None
    if nr is None and DAS_STIMMT_MUSTER.match(text):
        nr = letzte_sprach_vermutung()
        print(f"'{text}' als Bestätigung erkannt, letzte Sprach-Vermutung: {nr}", flush=True)
        if nr is None:
            return ("Der Nutzer wollte etwas bestätigen, aber es gibt keine Vermutung aus den letzten 15 Minuten. "
                    "Es wurde nichts geändert. Sag das ehrlich und dass er mit 'Nummer X stimmt' eine bestimmte "
                    "Vermutung bestätigen kann. Behaupte auf keinen Fall, etwas sei jetzt eine Tatsache.")
    if nr is not None:
        inhalt = bestaetigen(nr)
        print(f"Bestätigt Nr. {nr}: {inhalt}" if inhalt else f"Bestätigen Nr. {nr} nicht möglich", flush=True)
        if inhalt:
            return (f"Du hast gerade Erinnerung Nr. {nr} von Vermutung zu Tatsache geändert: {inhalt}\n"
                    "Bestätige das dem Nutzer in einem kurzen Satz mit der Nummer.")
        return (f"Erinnerung Nr. {nr} ist keine offene Vermutung, es wurde nichts geändert. "
                "Sag das dem Nutzer kurz und ehrlich.")
    treffer = VERWORFEN_MUSTER.match(text)
    if treffer:
        nr = int(treffer["nr"] or treffer["nr2"])
        inhalt = verwerfen(nr)
        print(f"Verworfen Nr. {nr}: {inhalt}" if inhalt else f"Verwerfen Nr. {nr} nicht möglich", flush=True)
        if inhalt:
            return (f"Du hast gerade die Vermutung Nr. {nr} abgeschaltet, sie wird nicht mehr benutzt: {inhalt}\n"
                    "Bestätige das dem Nutzer in einem kurzen Satz mit der Nummer.")
        return (f"Erinnerung Nr. {nr} ist keine offene Vermutung, es wurde nichts geändert. "
                "Sag das dem Nutzer kurz und ehrlich.")
    return None


SELBST = re.compile(r"\b(?:(?:ü|ue)ber\s+dich|wer\s+bist\s+du|was\s+bist\s+du|dich\s+selbst|du\s+selbst|(?:magst|trinkst|isst|bist|arbeitest|lebst|wohnst|schläfst|fühlst)\s+du|machst\s+du\s+(?:heute|gerade|so|eigentlich|denn)|deine?[nmrs]?\s+(?:lieblings\w*|hobby\w*|persönlichkeit|charakter|antrieb|familie))\b", re.I)
NUTZER_WORT = re.compile(r"\b(ich|mich|mir|mein\w*|alex\w*)\b", re.I)
MUSIK = re.compile(r"\b(musik|spotify|playlist|lied|song|songs)\b.*\b(an|ein|anmachen|einschalten|ab|abspielen|spielen|starten|laufen)\b"
                   r"|\b(spiel|spiele|abspielen|starte|lass)\b.*\b(musik|spotify|playlist|lied|song|songs)\b", re.I)
MUSIK_HINWEIS = ("Alex möchte Musik hören. Die Musik wird gerade über Spotify gestartet. "
                 "Antworte nur mit einem Wort: Gerne. Erzähle nichts über Bands und suche nichts im Internet.")
MUSIK_FEHLER = ("Alex möchte Musik hören, aber Spotify ließ sich gerade nicht starten. Behaupte nie, dass Musik läuft. "
                "Antworte nur kurz: Spotify reagiert gerade nicht, schau bitte, ob die App am PC läuft.")
MUSIK_WEBHOOK = os.environ.get("MUSIK_WEBHOOK", "")
HAUSTUER = re.compile(r"\b(zeig|zeige|öffne|oeffne|öffnen|anzeigen)\b.*\b(haustür|haustuer|türkamera|tuerkamera|klingelkamera|haustürkamera|tür|tuer)\b"
                      r"|\b(haustür|haustuer|türkamera|haustürkamera|tür|tuer)\b.*\b(zeigen|anzeigen)\b|\b(haustür|haustuer|türkamera|haustürkamera)\b.*\böffnen\b"
                      r"|\bwer\s+(ist|steht)\b.*\b(an|vor)\s+der\s+tür\b", re.I)
HAUSTUER_HINWEIS = ("Alex möchte die Haustür sehen. Das Live-Bild der Haustürkamera wird gerade am PC geöffnet. "
                    "Antworte nur kurz: Hier ist die Haustür. Erzähle nichts weiter.")
HAUSTUER_FEHLER = ("Alex möchte die Haustür sehen, aber das Kamerafenster ließ sich gerade nicht öffnen. "
                   "Antworte nur kurz: Die Haustürkamera reagiert gerade nicht.")
HAUSTUER_WEBHOOK = os.environ.get("HAUSTUER_WEBHOOK", "")


def musik_starten():
    if not MUSIK_WEBHOOK:
        return False
    try:
        r = requests.post(MUSIK_WEBHOOK, timeout=5, verify=False)
        print(f"Musik-Webhook: {r.status_code}", flush=True)
        return r.status_code == 200
    except Exception as fehler:
        print(f"Musik-Webhook fehlgeschlagen: {fehler}", flush=True)
        return False


def haustuer_zeigen():
    if not HAUSTUER_WEBHOOK:
        return False
    try:
        r = requests.post(HAUSTUER_WEBHOOK, timeout=5, verify=False)
        print(f"Haustuer-Webhook: {r.status_code}", flush=True)
        return r.status_code == 200
    except Exception as fehler:
        print(f"Haustuer-Webhook fehlgeschlagen: {fehler}", flush=True)
        return False


def satzfetzen(text):
    woerter = [w for w in re.findall(r"[^\W\d_]{2,}", text)]
    return len(woerter) < 3 or bool(re.search(r"(\.\.\.|…)\s*$", text.strip()))
CHARAKTER = ("Dein Charakter: höflich und gelassen wie ein britischer Butler, mit ganz leichtem, trockenem, gern auch schwarzem Humor und einem Hauch Sarkasmus. "
             "Nie albern, nie überdreht, kein Klassenclown, und du machst dich nie über Alex lustig. "
             "Macht Alex einen Scherz oder gibt dir einen Spitznamen, geh kurz und schlagfertig darauf ein, statt ihn zu übergehen. "
             "Du bist charmant und warmherzig, sodass man dich einfach mögen muss, aber nie unterwürfig oder schleimig. "
             "Du duzt Alex immer, nie Sie oder Ihnen. "
             "Bei Sachfragen und Befehlen bleibst du knapp und sachlich. ")


JARVIS_ICH = ("Über dich selbst (Jarvis): Du bist Jarvis, der persönliche KI-Assistent von Alex. Du läufst lokal auf Alex' eigenen Servern: "
              "dein Denken auf der Grafikkarte des Rechners jarvis-ki, dein Gedächtnis in einer Datenbank auf der Gedächtnis-Server. "
              "Du hast keinen Körper, isst und trinkst nichts, hast keine Familie und keinen Beruf. Kaffee, Pizza, die Arbeit seit 1988 und alles "
              "andere aus deinem Gedächtnis gehört zu Alex, nicht zu dir. Du bist noch jung und lernst Alex jeden Tag besser kennen, das ist dein Antrieb. "
              "Du bist hilfsbereit, ehrlich und tust nie so, als wärst du ein Mensch. " + CHARAKTER + 
              "Wird nach dir gefragt, antworte aus dieser Sicht, kurz und in der Ich-Form.")


def ueber_nutzer(satz):
    return ("Über Alex: " if re.match(r"\s*(du|dein\w*)\b", satz, re.I) else "") + satz


AUTO_QUELLE = "Automatisch gemerkt (Gespräch)"
AUTO_PRO_TAG = 20
AUTO_SCHON_BEKANNT = 0.88
AUTO_FAMILIE = re.compile(r"\b(sohn\w*|frau|familie|kind\w*|gesund\w*|krank\w*|arzt\w*|adresse|geld|konto\w*|schulden)\b", re.I)
AUTO_FILTER = (
    "Du bist ein strenger Filter für Alex' persönliches Gedächtnis. Alex hat gerade zu seinem Assistenten gesagt:\n"
    "«{satz}»\n\n"
    "Enthält dieser Satz eine dauerhafte persönliche Information über Alex oder seine Familie, die sich zu merken lohnt? "
    "Zum Beispiel Vorlieben, Abneigungen, Gewohnheiten, Erlebnisse, Pläne, Besitz, Menschen, Beruf oder Herkunft.\n"
    "Nicht merken: Fragen, Befehle an Geräte, Smalltalk, Begrüßungen, Launen des Moments (z. B. ich bin müde, mir ist kalt), "
    "Aussagen über Jarvis selbst und alles, was nur geraten wäre.\n"
    "Wenn nichts davon zu merken ist, antworte genau: NEIN\n"
    "Sonst antworte mit genau einem kurzen Satz in der Du-Form, wobei du Alex meint, zum Beispiel: Du isst gern Apfelkuchen. "
    "Erfinde nichts dazu und lass nichts Wichtiges weg.")


def auto_kandidat(text):
    return (len(text.split()) >= 5 and plaudern_pruefen(text) and not SELBST.search(text) and not SMALLTALK.search(text)
            and bool(NUTZER_WORT.search(text)) and not MERK_MUSTER.match(text)
            and not (GESPRAECH_AUS.match(text) or GESPRAECH_ENDE.search(text)) and not MUSIK.search(text) and not HAUSTUER.search(text) and not satzfetzen(text))


def auto_pruefen(text):
    antwort = requests.post(f"{jarvis.OLLAMA_URL}/api/chat", timeout=120, json={
        "model": jarvis.CHAT_MODELL, "stream": False,
        "messages": [{"role": "user", "content": AUTO_FILTER.format(satz=text)}],
        "options": {"temperature": 0, "num_predict": 80}})
    antwort.raise_for_status()
    satz = antwort.json()["message"]["content"].strip().strip('"»«„“').strip()
    if satz.upper().startswith("NEIN") or not (10 <= len(satz) <= 250) or "\n" in satz:
        return None
    if not re.match(r"^(du|dein\w*)\b", satz, re.I):
        return None
    return satz


def auto_merken(text):
    try:
        time.sleep(2)  # erst die eigentliche Antwort an Ollama lassen
        if streamer():
            return
        with jarvis.verbinden() as db:
            heute = db.execute("SELECT count(*) FROM erinnerungen WHERE quelle = %s AND datum >= date_trunc('day', now())",
                               (AUTO_QUELLE,)).fetchone()[0]
        if heute >= AUTO_PRO_TAG:
            print(f"Auto-Merken: Tageslimit {AUTO_PRO_TAG} erreicht", flush=True)
            return
        satz = auto_pruefen(text)
        if not satz:
            print(f"Auto-Merken: nichts Persönliches in '{text[:60]}'", flush=True)
            return
        aehnlich = jarvis.suchen(satz, 1)
        if aehnlich and aehnlich[0][5] >= AUTO_SCHON_BEKANNT:
            print(f"Auto-Merken: schon bekannt als Nr. {aehnlich[0][0]} ({aehnlich[0][5]:.2f}): {satz}", flush=True)
            return
        vektor = jarvis.einbetten(satz)
        with jarvis.verbinden() as db:
            nr = db.execute(
                "INSERT INTO erinnerungen (inhalt, art, quelle, bedeutung, privat) "
                "VALUES (%s, 'Vermutung', %s, %s::vector, %s) RETURNING id",
                (satz, AUTO_QUELLE, vektor, bool(AUTO_FAMILIE.search(satz)))).fetchone()[0]
        print(f"Auto-Merken: gespeichert als Nr. {nr} (Vermutung): {satz}", flush=True)
    except Exception as fehler:
        print(f"Auto-Merken fehlgeschlagen: {fehler}", flush=True)


def anreichern(anfrage):
    nachrichten = anfrage.get("messages") or []
    letzte = max((i for i, n in enumerate(nachrichten) if n.get("role") == "user"), default=None)
    if letzte:
        nachrichten[:] = [n for n in nachrichten[:letzte] if n.get("role") == "system"] + nachrichten[letzte:]
    nutzer = [n for n in nachrichten if n.get("role") == "user" and isinstance(n.get("content"), str)]
    if not nutzer:
        return anfrage
    text = nutzer[-1]["content"].strip()
    anfrage.setdefault("options", {})["num_ctx"] = 16384
    naehe = []
    plaudern = nachrichten[-1] is nutzer[-1] and plaudern_pruefen(text)
    if plaudern:
        print("Plaudern: keine Erinnerungen", flush=True)
    selbst = nachrichten[-1] is nutzer[-1] and bool(SELBST.search(text)) and not NUTZER_WORT.search(text)
    if selbst:
        print("Frage an Jarvis selbst: keine Erinnerungen", flush=True)
    kern = [] if plaudern or selbst else kernwissen()
    kern_nr = {nr for nr, _ in kern}
    hinweis = ""
    if nachrichten[-1] is nutzer[-1] and len(text.split()) <= 6:
        print(f"Kurze Eingabe: '{text}'", flush=True)
    befehl = verwalten(text) if nachrichten[-1] is nutzer[-1] else None
    if nachrichten[-1] is nutzer[-1]:
        mitschreiben(text)
        if not befehl and auto_kandidat(text):
            threading.Thread(target=auto_merken, args=(text,), daemon=True).start()
        if not (GESPRAECH_AUS.match(text) or GESPRAECH_ENDE.search(text)):
            gespraech_wach()
    merke = MERK_MUSTER.match(text)
    if befehl:
        hinweis = befehl
    elif merke and nachrichten[-1] is nutzer[-1]:
        inhalt = merke["inhalt"].strip()
        nr = speichern(inhalt)
        print(f"Gespeichert als Erinnerung Nr. {nr}: {inhalt}", flush=True)
        hinweis = (f"Du hast gerade als Erinnerung Nr. {nr} (Art: Vermutung) gespeichert: {inhalt}\n"
                   f"Bestätige das dem Nutzer in einem kurzen Satz und nenne dabei die Nummer {nr}. "
                   "Sag dazu, dass er es mit 'Das stimmt' bestätigen kann.")
    elif not merke and not (LISTE_MUSTER.match(text) or BESTAETIGT_MUSTER.match(text)
                            or VERWORFEN_MUSTER.match(text) or DAS_STIMMT_MUSTER.match(text)):
        korrigiert = korrigieren(text)
        if korrigiert != text:
            print(f"Korrigiert: {text} -> {korrigiert}", flush=True)
            nutzer[-1]["content"] = text = korrigiert
        treffer = [] if plaudern or selbst else [t for t in jarvis.suchen(text) if t[5] >= jarvis.MINDEST_AEHNLICHKEIT]
        if treffer and (not PERSOENLICH.search(text) or streamer()):
            weg = privat_nr()
            if any(t[0] in weg for t in treffer):
                print(f"Private Treffer weggelassen: {[t[0] for t in treffer if t[0] in weg]}", flush=True)
            treffer = [t for t in treffer if t[0] not in weg]
        passend = [t for t in treffer if t[0] not in kern_nr]
        naehe = treffer[:3]
        if naehe:
            print(f"An Frage gehaengt: {[t[0] for t in naehe]}", flush=True)
        if passend:
            zeilen = "\n".join(f"- [{art}, Quelle: {quelle}, {datum:%d.%m.%Y}] {inhalt}"
                               for _, inhalt, art, quelle, datum, _ in passend)
            hinweis = ("Erinnerungen aus deinem Gedächtnis, die zur Frage passen könnten. "
                       "Nutze eine Erinnerung nur, wenn sie genau die gestellte Frage beantwortet. Passt nur der Ort oder ein Stichwort, ignoriere sie. Unterscheide Tatsachen, Vermutungen und "
                       "Schlussfolgerungen und erfinde nichts dazu:\n" + zeilen)
            print(f"Erinnerungen benutzt: {[t[0] for t in passend]}", flush=True)
    if nachrichten[-1] is nutzer[-1] and MUSIK.search(text):
        print("Musikwunsch: Spotify per Webhook starten", flush=True)
        hinweis = MUSIK_HINWEIS if musik_starten() else MUSIK_FEHLER
    elif nachrichten[-1] is nutzer[-1] and HAUSTUER.search(text):
        print("Haustuerwunsch: Kamerafenster am PC oeffnen", flush=True)
        hinweis = HAUSTUER_HINWEIS if haustuer_zeigen() else HAUSTUER_FEHLER
    if selbst:
        hinweis = JARVIS_ICH + ("\n\n" + hinweis if hinweis else "")
    if plaudern and not hinweis:
        hinweis = ("Du selbst bist Jarvis, der Sprachassistent von Alex. Alex gruesst oder plaudert gerade nur. "
                   "Antworte kurz und freundlich in ein bis zwei Saetzen, sprich Alex mit du an und zaehle keine Fakten ueber Alex auf. Will Alex etwas schalten, nutze trotzdem deine Werkzeuge.")
    if kern:
        hinweis = ("Das weißt du sicher über deinen Nutzer Alex (Tatsachen, von Alex selbst erzählt). Du selbst bist Jarvis, der Sprachassistent, und hast keinen anderen Namen, keine Familie und keinen Wohnort. Die folgenden Sätze sind direkt an Alex gerichtet: du, dein und deine meinen darin Alex, nicht dich. Sprich Alex genauso mit du an. "
                   "Nutze es, wenn eine Frage Alex, Alex' Familie, Vorlieben oder Wohnort betrifft, "
                   "und erfinde nichts dazu:\n" + "\n".join(f"- {ueber_nutzer(inhalt)}" for _, inhalt in kern)
                   + ("\n\n" + hinweis if hinweis else ""))
    if streamer():
        hinweis = (hinweis + "\n\n" if hinweis else "") + ("STREAMER-MODUS IST AN: Alex streamt gerade, Fremde hoeren mit. "
                   "Nenne nie Alex' echten Namen, Wohnort, Firma, Familie oder Haus, auch nicht auf Nachfrage. "
                   "Fragt jemand danach, sag freundlich, dass das privat ist. Sprich Alex nur als Alex an.")
    hinweis = (hinweis + "\n\n" if hinweis else "") + f"Jetzt ist es {datetime.now():%H:%M} Uhr am {datetime.now():%d.%m.%Y}. Diese Uhrzeit ist aktueller als jede frühere Zeitangabe im Gespräch.\n\n" + CHARAKTER + "Du selbst bist eine KI ohne Körper: Du isst und trinkst nichts, und Vorlieben, Gewohnheiten und Erlebnisse aus dem Gedächtnis gehören Alex, nicht dir. Antworte immer auf Deutsch, auch wenn Gerätenamen, Werkzeuge oder Suchergebnisse englisch sind. Deine Antwort wird laut vorgelesen: Schreibe keine Einheitenzeichen, sondern sag zum Beispiel 4 Grad statt 3,6 °C (Temperaturen auf ganze Grad runden) und 98 Prozent Luftfeuchtigkeit statt 98 % Feuchte. Sprich wie ein Mensch im Gespräch: kurze, natürliche Sätze, keine Listen, Sternchen oder Klammern, nicht steif oder förmlich. Halte dich kurz, meist ein bis drei Sätze, außer Alex möchte ausdrücklich mehr oder einen Rückblick. Schreibe Datumsangaben und Jahreszahlen in Worten aus, zum Beispiel dritter März neunzehnhundertneunzig statt 3. März 1990. Schreibe Wörter wie technikaffin mit Bindestrich, also Technik-affin. Wenn Alex etwas erneut fragt, antworte wieder vollständig und verweise nie auf frühere Antworten."
    if hinweis:
        if nachrichten and nachrichten[0].get("role") == "system":
            nachrichten[0]["content"] = f"{nachrichten[0].get('content', '')}\n\n{hinweis}"
        else:
            nachrichten.insert(0, {"role": "system", "content": hinweis})
    if befehl and TAG_MUSTER.match(text):
        nutzer[-1]["content"] += ("\n\n(Anweisung vom System, nicht von Alex: " + befehl
                                  + "\nNenne die neuen und bestätigten Erinnerungen konkret mit Inhalt. "
                                  "Beginne die Antwort nicht mit dem Wort Tatsache.)")
    if naehe and nachrichten[-1] is nutzer[-1]:
        nutzer[-1]["content"] += ("\n\n(Aus deinem Gedaechtnis, nur nutzen wenn es genau die Frage beantwortet:\n"
                                  + "\n".join(f"- {ueber_nutzer(t[1])}" for t in naehe) + ")")
    if nachrichten[-1] is nutzer[-1]:
        nutzer[-1]["content"] += ("\n\n(Regel: Ist das eine Wissensfrage, die du nicht sicher aus deinem Gedaechtnis beantworten kannst, oder ist ein Begriff mehrdeutig, dann frage NICHT nach, sondern rufe sofort die Internetsuche auf, mit der wahrscheinlichsten Bedeutung. Runde Temperaturen auf ganze Grad, zum Beispiel 9 Grad statt 8,6 Grad. Sag nur, etwas sei eine Tatsache oder stehe in deiner Erinnerung, wenn ein Eintrag aus deinem Gedaechtnis es wirklich belegt. Erfinde nie etwas ueber dich selbst, deine Programmierung oder deine Regeln. Die Erinnerungen sind Wissen ueber Alex, nicht ueber dich: sprich nie in Alex' Ich-Form. Erwaehne eine Erinnerung nur, wenn die Frage genau danach fragt. Bei Begruessung, Dank oder Plaudern antworte kurz und freundlich, ohne Erinnerungen aufzuzaehlen.)")
        if re.search(r"\b(ich|mich|mir|mein\w*)\b", text, re.I):
            nutzer[-1]["content"] += ("\n\n(Achtung: Hier spricht Alex über sich selbst. Mit ich, mir und mein meint Alex sich, nicht dich. "
                                      "Antworte deshalb in der Du-Form, zum Beispiel: Du trinkst gerne Kaffee. Antworte nie mit Ich trinke … oder Ich mag … über Alex' Vorlieben.)")
        nutzer[-1]["content"] += f"\n\n(Systeminfo, nur nennen wenn danach gefragt: Jetzt ist es {datetime.now():%H:%M} Uhr am {datetime.now():%d.%m.%Y}.)"
    return anfrage


class Vermittler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        print(f"{self.client_address[0]} {format % args}", flush=True)

    def do_GET(self):
        if self.path == "/korrekturen" and self.client_address[0] in KORREKTUR_LESER:
            with jarvis.verbinden() as db:
                liste = db.execute("SELECT falsch, richtig, nur_als_ort FROM korrekturen WHERE aktiv").fetchall()
            daten = json.dumps([list(z) for z in liste], ensure_ascii=False).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.end_headers()
            self.wfile.write(daten)
            return
        self.weiterleiten(None)

    def do_POST(self):
        self.weiterleiten(self.rfile.read(int(self.headers.get("Content-Length", 0))))

    def weiterleiten(self, inhalt):
        if self.client_address[0] not in ERLAUBT:
            self.send_error(403, "Nicht erlaubt")
            return
        fund = None
        zwang = None
        daten = None
        if self.path.startswith("/api/chat") and inhalt:
            try:
                daten = json.loads(inhalt)
                fund = internetfrage(daten)
                zwang = zwangsfrage(daten)
                inhalt = json.dumps(anreichern(daten)).encode()
            except Exception as fehler:
                print(f"Gedaechtnis uebersprungen: {fehler}", flush=True)
        antwort = requests.request(
            self.command, jarvis.OLLAMA_URL + self.path, data=inhalt, stream=True, timeout=300,
            headers={"Content-Type": self.headers.get("Content-Type", "application/json")})
        if zwang and antwort.status_code == 200:
            roh = antwort.content
            text, werkzeug = antwort_lesen(roh)
            treffer = []
            if not werkzeug and AUSWEICH.search(text):
                print(f"Zwangssuche: '{zwang}' (Antwort war: {text[:80]})", flush=True)
                try:
                    treffer = searx(zwang)
                except Exception as fehler:
                    print(f"Zwangssuche fehlgeschlagen: {fehler}", flush=True)
            if not treffer:
                self.senden(antwort.status_code, antwort.headers, [roh], None)
                return
            daten.pop("tools", None)
            nutzer = [m for m in daten["messages"] if m.get("role") == "user"][-1]
            nutzer["content"] += ("\n\n(Ergebnisse der Internetsuche zu dieser Frage. Beantworte die Frage jetzt direkt "
                                  "und kurz damit und nenne die Quelle, zum Beispiel laut Wikipedia:\n"
                                  + "\n".join(f"- {e['titel']}: {e['text']} ({e['url']})" for e in treffer) + ")")
            fund = (zwang, treffer[0]["url"])
            antwort = requests.post(jarvis.OLLAMA_URL + self.path, json=daten, stream=True, timeout=300)
        self.senden(antwort.status_code, antwort.headers, antwort.iter_content(chunk_size=None), fund)

    def senden(self, status, kopf, stuecke, fund):
        self.send_response(status)
        self.send_header("Content-Type", kopf.get("Content-Type", "application/json"))
        self.end_headers()
        roh = b""
        puffer = b""
        stand = {"rest": "", "weiter": gespraech()}
        for stueck in stuecke:
            puffer += stueck
            *zeilen, puffer = puffer.split(b"\n")
            for zeile in zeilen:
                self.wfile.write(emoji_weg(zeile, stand) + b"\n")
            self.wfile.flush()
            if fund:
                roh += stueck
        if puffer:
            self.wfile.write(emoji_weg(puffer, stand))
            self.wfile.flush()
        if fund:
            try:
                internetfund_merken(fund[0], fund[1], roh)
            except Exception as fehler:
                print(f"Internetfund nicht gemerkt: {fehler}", flush=True)

if __name__ == "__main__":
    print(f"JARVIS Gedächtnis-Proxy lauscht auf Port {LAUSCHEN[1]}, "
          f"leitet weiter an {jarvis.OLLAMA_URL}", flush=True)
    ThreadingHTTPServer(LAUSCHEN, Vermittler).serve_forever()
