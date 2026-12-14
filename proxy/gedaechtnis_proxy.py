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
import termine
import taegliche_erinnerung
import mittler   # 2026-12-14: Weiche vor einer grossen KI (siehe mittler.py)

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


AUSREDE = re.compile(r"wei(ß|ss) (ich )?(es )?nicht|keine (spezifischen |passenden |genauen )?(erinnerung|information|angabe|daten)|nichts gefunden|kann ich (dir )?nicht"
                     r"|unklar|mehrdeutig|keine (klare|eindeutige)|nicht (ganz )?sicher|keine tatsache|meinst du|was (du )?meinst", re.I)
FRAGE_ANSATZ = re.compile(r"^\W*(?:(?:hey|hallo|ok(?:ay)?)\W+)?(?:jarvis\W+)?(?:sag\s+mal\W+)?(?:wer|wen|wem|wessen|was|wie|wann|wo|woher|wohin|warum|wieso|weshalb|welche[rsmn]?|wieviel\w*"
                          r"|gibt\s+es|ist|sind|war|waren|kann|können|hat|haben|heißt|heisst|erkl(?:ä|ae)r\w*|nenn\w*|beschreib\w*|sag\s+mir)\b", re.I)
BEFEHL_ANSATZ = re.compile(r"\b(?:mach|schalt|schalte|spiel|spiele|starte|stell|stelle|öffne|oeffne|zeig|zeige|dreh|drehe)\b.*\b(?:an|aus|ein|ab|auf|zu|lauter|leiser)\b|\blicht\b|\blampe\b", re.I)


VORWURF_UNEHRLICH = re.compile(r"\bmein(?:s?t)\s+es\s+nicht\s+(?:ganz\s+|so\s+)?ehrlich|\b(?:du|jarvis)\b.{0,40}\b(?:nicht\s+(?:ganz\s+|so\s+)?ehrlich|unehrlich|l(?:ü|ue)gst|flunkerst|schwindelst|erz(?:ä|ae)hlst\s+(?:mir\s+)?(?:quatsch|unsinn|m(?:ü|ue)ll))", re.I)


def echte_sachfrage(frage):
    """Nur verständliche Sachfragen dürfen einen Internetfund ins Gedächtnis bringen (keine Verhörer, keine Befehle)."""
    f = (frage or "").strip()
    if len(f.split()) < 3 or BEFEHL_ANSATZ.search(f):
        return False
    return f.endswith("?") or bool(FRAGE_ANSATZ.search(f))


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
    if PRIVAT.search(frage) or AUSREDE.search(antwort) or satzfetzen(frage) or not echte_sachfrage(frage) \
            or re.search(r"\b(?:schenk\w*|geschenk\w*|idee\w*|ich|mir|mich|mein\w*|sam|max|kim)\b", frage, re.I) \
            or ZEITKRITISCH.search(frage):  # Sportstaende/Nachrichten veralten sofort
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


SEARX = os.environ.get("SEARX_URL", "http://192.168.1.40:30053/search")
AUSWEICH = re.compile(r"wei(ß|ss) (ich )?(es )?(leider )?nicht|was (du )?(meinst|gemeint)|meinst du|kl(ä|ae)r|recherchier|nachschau|nachsehen|schau(e)? .{0,20}nach|such(e|en)? .{0,30}(internet|netz|nach)|keine (informationen|angaben|daten)|nicht (genau )?bekannt|kann ich (dir )?(leider )?nicht sagen|internetsuche auf|keine erinnerung|ich schau(e)? (mal )?(eben )?nach", re.I)
FRAGE_WORT = re.compile(r"\b(wer|wen|wem|wessen|was|wie(?!\s+(?:sch\w+n|toll|gut|nett|cool|super|klasse|lieb))|wo|woher|wohin|wann|warum|wieso|weshalb|welche\w*)\b", re.I)
FRAGE_ANFANG = re.compile(ANREDE + r"(kannst|k\w+nntest|hast|bist|ist|sind|gibt|wei\w*t|sag|nenn|erz\w+hl|erkl\w+r|such|finde?|schalte?|mach|spiel|stell|zeig|wiederhol|vergleich|rechne)\b", re.I)
SCHALT_ENDE = re.compile(r"\b(an|aus|ein|lauter|leiser|pause|weiter|stopp)\W*$", re.I)


SMALLTALK = re.compile(r"\bwie geht'?s\b|\bwie geht es (dir|euch)\b|\bwie l\w+uft'?s\b|\balles (gut|klar)\b|\bbist du (noch )?(da|wach|bereit|online)\b|\bh\w+rst du mich\b|^\W*(hallo|hi|moin|servus|guten (morgen|tag|abend))\W*(jarvis|javis)?\W*$", re.I)
PERSOENLICH = re.compile(r"\b(ich|mich|mir|mein\w*|wir|uns\w*|alex\w*|max\w*|sam\w*|muster\w*|sohn\w*|frau|familie|kind\w*)\b", re.I)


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


EINER = ["", "ein", "zwei", "drei", "vier", "fünf", "sechs", "sieben", "acht", "neun", "zehn", "elf", "zwölf",
         "dreizehn", "vierzehn", "fünfzehn", "sechzehn", "siebzehn", "achtzehn", "neunzehn"]
ZEHNER = ["", "", "zwanzig", "dreißig", "vierzig", "fünfzig", "sechzig", "siebzig", "achtzig", "neunzig"]
MONATE = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November", "Dezember"]
ORDNUNG = {1: "ers", 3: "drit", 7: "sieb", 8: "ach"}


def zahl_wort(n):
    if n < 20:
        return EINER[n]
    if n < 100:
        return (EINER[n % 10] + "und" if n % 10 else "") + ZEHNER[n // 10]
    return EINER[n // 100] + "hundert" + zahl_wort(n % 100)


def jahr_wort(j):
    if 1100 <= j < 2000:
        return zahl_wort(j // 100) + "hundert" + ("eins" if j % 100 == 1 else zahl_wort(j % 100))
    return "zweitausend" + ("eins" if j % 1000 == 1 else zahl_wort(j % 1000))


def tag_wort(t, endung):
    stamm = ORDNUNG.get(t, zahl_wort(t) + ("s" if t >= 20 else ""))
    return stamm + "te" + endung


ENDUNG_N = re.compile(r"(?:\b(?:am|vom|zum|beim|bis zum|ab dem|seit dem|dem)\s+)$", re.I)
DATUM_PUNKT = re.compile(r"\b([0-3]?\d)\.([01]?\d)\.((?:1[1-9]|20)\d\d)\b")
DATUM_MONAT = re.compile(r"\b([0-3]?\d)\.\s+(" + "|".join(MONATE) + r")\b")
JAHR = re.compile(r"(?<![\d.,])\b((?:1[1-9]|20)\d\d)\b(?![.,]\d)(?!\s*(?:Euro|€|Meter|Kilo|Gramm|Watt|Prozent|Grad|Stück|Mal|Fälle|Kilometer|Mark|Dollar|Byte|MB|GB|Zeilen|Wörter|Menschen|Leute)\b)")


def zahlen_sprechen(text, vorher=""):
    def tag(m, monat):
        t = int(m[1])
        if not 1 <= t <= 31:
            return m[0]
        davor = vorher + text[:m.start()]
        endung = "n" if ENDUNG_N.search(davor) else "" if re.search(r"\b(?:der|die|das)\s+$", davor, re.I) else "r"
        return f"{tag_wort(t, endung)} {monat}"
    text = DATUM_PUNKT.sub(lambda m: (tag(m, MONATE[int(m[2]) - 1]) + " " + jahr_wort(int(m[3])))
                           if 1 <= int(m[2]) <= 12 else m[0], text)
    text = DATUM_MONAT.sub(lambda m: tag(m, m[2]), text)
    return JAHR.sub(lambda m: jahr_wort(int(m[1])), text)


FORMULIERUNGEN = {"zeit": 0.0, "liste": []}


def formulierungen_liste():
    """Holprige oder englisch gedachte Wendungen (Tabelle formulierungen), jede Minute neu gelesen."""
    if datetime.now().timestamp() - FORMULIERUNGEN["zeit"] > 60:
        FORMULIERUNGEN["zeit"] = datetime.now().timestamp()
        try:
            with jarvis.verbinden() as db:
                zeilen = db.execute("SELECT falsch, richtig FROM formulierungen WHERE aktiv ORDER BY length(falsch) DESC").fetchall()
            FORMULIERUNGEN["liste"] = [(re.compile(r"\b" + r"\s+".join(map(re.escape, f.split())) + r"\b", re.I), r)
                                       for f, r in zeilen]
        except Exception as fehler:
            print(f"Formulierungen nicht lesbar: {fehler}", flush=True)
    return FORMULIERUNGEN["liste"]


def formulierungen_anwenden(text):
    try:
        import sprachwerkzeuge
        text = sprachwerkzeuge.duzen(text)
    except Exception as fehler:
        print(f"Duzen nicht möglich: {fehler}", flush=True)
    for muster, richtig in formulierungen_liste():
        text = muster.sub(lambda m: (richtig[:1].upper() + richtig[1:]) if m[0][:1].isupper() else richtig, text)
    return text


def aussprechen(text, vorher=""):
    text = EMOJI.sub("", text)
    text = formulierungen_anwenden(text)
    text = zahlen_sprechen(text, vorher)
    text = UHRZEIT.sub(lambda m: f"{int(m[1])} Uhr" + ("" if m[2] == "00" else f" {int(m[2])}"), text)
    for muster, sprich in aussprache_liste():
        text = muster.sub(lambda _: sprich, text)
    return text


QUELLE_ERFUNDEN = re.compile(r"[ \t]*\**\(\s*\**\s*Quellen?\s*:[^)\n]*\)\**|[ \t]*\**Quellen?\s*:[^\n]*", re.I)


def emoji_weg(zeile, stand):
    try:
        d = json.loads(zeile)
    except Exception:
        return zeile
    m = d.get("message") or {}
    if not isinstance(m.get("content"), str):
        return zeile
    ganz = formulierungen_anwenden(stand["rest"] + m["content"])
    if d.get("done"):
        teil, stand["rest"] = ganz, ""
    else:
        schnitt = max(ganz.rfind(" "), ganz.rfind("\n"))
        schnitt = max(ganz.rfind(" ", 0, max(schnitt, 0)), ganz.rfind("\n", 0, max(schnitt, 0)))
        schnitt = max(ganz.rfind(" ", 0, max(schnitt, 0)), ganz.rfind("\n", 0, max(schnitt, 0)))  # 3 Wörter zurückhalten (Formulierungen)
        teil, stand["rest"] = (ganz[:schnitt + 1], ganz[schnitt + 1:]) if schnitt >= 0 else ("", ganz)
        tag = re.search(r"\b[0-3]?\d\.\s*$", teil)
        if tag:
            teil, stand["rest"] = teil[:tag.start()], teil[tag.start():] + stand["rest"]
        if not stand.get("quelle_ok", True):
            offen = re.search(r"[(*\s]*\(?\s*Quellen?\s*:[^)\n]*$", teil)
            if offen:  # angefangene Quellenangabe zurückhalten, bis sie vollständig ist
                teil, stand["rest"] = teil[:offen.start()], teil[offen.start():] + stand["rest"]
    if not stand.get("quelle_ok", True):
        neu = QUELLE_ERFUNDEN.sub("", teil)
        if neu != teil:
            print(f"Erfundene Quellenangabe entfernt: {teil.strip()[:120]}", flush=True)
            teil = neu
    m["content"] = aussprechen(teil, stand.get("text", "")[-20:])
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


PRIVAT = re.compile(r"\b(ich|mich|mir|mein\w*|wir|uns\w*|alex\w*|max\w*|sam\w*|muster\w*)\b", re.I)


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
    if (PERSOENLICHES_DATUM.search(text) or (datumsfrage(text) and NUTZER_WORT.search(text))) and not re.search(r"\b(?:schenk\w*|geschenk\w*|idee\w*|rezept\w*|kuchen)\b", text, re.I):
        return None  # Gedaechtnis und Kalender zuerst; persoenliche Termine stehen nie im Internet
    if ratgeber_frage(text) or ratgeber_stand():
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


ZEITKRITISCH = re.compile(r"\b(?:wm|em|weltmeisterschaft|europameisterschaft|bundesliga|liga|pokal|turnier|spiel\w*|ergebnis\w*|"
                          r"gewonnen|verloren|gewinnt|sieger|tabelle|darts|fu(?:ß|ss)ball|formel\s*1|tor\w*|punkte|"
                          r"nachrichten|news|aktuell\w*|gestern|noch\s+dabei|ausgeschieden|raus|finale|halbfinale|runde)\b", re.I)


SPORT_NEWS = re.compile(r"\b(?:wm|em|weltmeisterschaft|europameisterschaft|bundesliga|champions\s+league|darts\w*|fu(?:ß|ss)ball\w*|"
                        r"formel\s*1|turnier\w*|ergebnis\w*|gewonnen|gewinnt|sieger|tabelle\w*|nachrichten|news|noch\s+dabei|ausgeschieden)\b", re.I)


def searx(frage):
    from datetime import timedelta
    frage = korrigieren(frage)
    if not re.search(r"darts", frage, re.I) and re.search(r"\b(?:littler|taylor|cross|gerwen|humphries|price|wright|anderson|van\s+barneveld|ally\s+pally)\b", frage, re.I):
        frage = re.sub(r"\b(?:wm|weltmeisterschaft)\b", "Darts-WM", frage, flags=re.I)  # Darts-Namen: WM meint die Darts-WM
        if not re.search(r"darts", frage, re.I):
            frage += " Darts"
    if ZEITKRITISCH.search(frage):
        tag = datetime.now() - timedelta(days=1) if re.search(r"\bgestern\b", frage, re.I) else datetime.now()
        monate = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November", "Dezember"]
        frage = re.sub(r"\b(?:gestern|heute)\b", "", frage, flags=re.I) + f" {tag.day}. {monate[tag.month-1]} {tag.year}"
    params = {"q": frage, "format": "json", "language": "de"}
    if ZEITKRITISCH.search(frage):
        params["time_range"] = "week"  # Sport/Nachrichten: nur frische Treffer
    r = requests.get(SEARX, params=params, timeout=10)
    ergebnisse = r.json().get("results", [])
    if not ergebnisse and "time_range" in params:
        params.pop("time_range")
        ergebnisse = requests.get(SEARX, params=params, timeout=10).json().get("results", [])
    if re.search(r"\bdarts", frage, re.I) and not re.search(r"littler|taylor|cross", frage, re.I):
        # Alex ist Fan von Luke Littler: allgemeine Darts-Fragen auch auf ihn ausrichten
        try:
            extra = requests.get(SEARX, params={**params, "q": "Luke Littler Darts-WM Ergebnis", "time_range": "week"}, timeout=10).json().get("results", [])
            taylor = requests.get(SEARX, params={**params, "q": "Phil Taylor Darts-WM 2027 Teilnahme", "time_range": "month"}, timeout=10).json().get("results", [])
            cross = requests.get(SEARX, params={**params, "q": "Rob Cross Darts-WM Ergebnis", "time_range": "week"}, timeout=10).json().get("results", [])
            ergebnisse = ergebnisse[:3] + extra[:2] + taylor[:2] + cross[:1]
        except Exception as fehler:
            print(f"Littler-Zusatzsuche fehlgeschlagen: {fehler}", flush=True)
    return [{"titel": e.get("title", ""), "text": (e.get("content") or "")[:300], "url": e.get("url", ""),
             "datum": (e.get("publishedDate") or "")[:10]}
            for e in ergebnisse[:8]]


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
    if taegliche_erinnerung.erkennen(text):
        return "Alex hat gerade bestätigt, dass die tägliche Erinnerung erledigt ist. Antworte nur mit: Danke, ist notiert."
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


SELBST = re.compile(r"\b(?:(?:ü|ue)ber\s+dich|wer\s+bist\s+du|was\s+bist\s+du|dich\s+selbst|wie\s+siehst\s+du\s+aus|dein\s+aussehen|siehst\s+du\s+mich|du\s+selbst|(?:magst|trinkst|isst|bist|arbeitest|lebst|wohnst|schläfst|fühlst)\s+du|machst\s+du\s+(?:heute|gerade|so|eigentlich|denn)|deine?[nmrs]?\s+(?:lieblings\w*|hobby\w*|persönlichkeit|charakter|antrieb|familie))\b", re.I)
# Gesundheit, Sucht, Krankheit: solche Erinnerungen nur, wenn die Frage selbst danach fragt.
SENSIBEL = re.compile(r"alkohol|sucht|süchtig|entzug|abstinen|borderline|krebs|diagnose|krank|tablette|medikament|therapie|klinik|blutdruck|gesundheit|psych", re.I)
NUTZER_WORT = re.compile(r"\b(ich|mich|mir|mein\w*|alex\w*)\b", re.I)
MUSIK = re.compile(r"\b(musik|spotify|playlist|lied|song|songs)\b.*\b(an|ein|anmachen|einschalten|ab|abspielen|spielen|starten|laufen)\b"
                   r"|\b(spiel|spiele|abspielen|starte|lass)\b.*\b(musik|spotify|playlist|lied|song|songs)\b", re.I)
MUSIK_HINWEIS = ("Alex möchte Musik hören. Die Musik wird gerade über Spotify gestartet. "
                 "Antworte nur mit einem Wort: Gerne. Erzähle nichts über Bands und suche nichts im Internet.")
MUSIK_FEHLER = ("Alex möchte Musik hören, aber Spotify ließ sich gerade nicht starten. Behaupte nie, dass Musik läuft. "
                "Antworte nur kurz: Spotify reagiert gerade nicht, schau bitte, ob die App am PC läuft.")
MUSIK_WEBHOOK = os.environ.get("MUSIK_WEBHOOK", "")
MUSIK_WEITER_WEBHOOK = os.environ.get("MUSIK_WEITER_WEBHOOK", "")
LIED_WEITER = re.compile(r"^\W*(?:(?:hey\s+)?ja?r?vis\W*)?(?:(?:bitte|mal|in\s+spotify|bei\s+spotify|spotify)\W*)*"
                         r"(?:(?:das|den|ein)\s+)?(?:(?P<vor>n(?:ä|ae)chste[ns]?|weiter|(?:ü|ue)berspring\w*|skip\w*)|(?P<zurueck>vorherige[ns]?|letzte[ns]?|zur(?:ü|ue)ck))"
                         r"(?:\s+(?:lied|song|titel|track|st(?:ü|ue)ck))?(?:\s+(?:abspielen|spielen|bitte|machen|springen|in\s+spotify))*\W*$", re.I)


def lied_weiter(text):
    """'naechstes Lied', 'weiter', 'ueberspringen', 'zurueck' -> Spotify direkt weiter/zurueck, still."""
    m = LIED_WEITER.match(text or "")
    if not m or not MUSIK_WEITER_WEBHOOK:
        return None
    if re.fullmatch(r"\W*(?:weiter|zur(?:ü|ue)ck)\W*", text, re.I) and not musik_laeuft_vielleicht():
        return None
    richtung = "zurueck" if m.group("zurueck") else "weiter"
    try:
        r = requests.post(MUSIK_WEITER_WEBHOOK, timeout=5, verify=False, json={"richtung": richtung})
        print(f"Lied {richtung}: {r.status_code}", flush=True)
        return "ok" if r.status_code == 200 else "fehler"
    except Exception as fehler:
        print(f"Lied {richtung} fehlgeschlagen: {fehler}", flush=True)
        return "fehler"


def musik_laeuft_vielleicht():
    return True  # bloßes "weiter"/"zurueck" gilt als Musikbefehl
HAUSTUER = re.compile(r"\b(zeig|zeige|öffne|oeffne|öffnen|anzeigen)\b.*\b(haustür|haustuer|türkamera|tuerkamera|klingelkamera|haustürkamera|tür|tuer)\b"
                      r"|\b(haustür|haustuer|türkamera|haustürkamera|tür|tuer)\b.*\b(zeigen|anzeigen)\b|\b(haustür|haustuer|türkamera|haustürkamera)\b.*\böffnen\b"
                      r"|\bwer\s+(ist|steht)\b.*\b(an|vor)\s+der\s+tür\b", re.I)
HAUSTUER_HINWEIS = ("Alex möchte die Haustür sehen. Das Live-Bild der Haustürkamera wird gerade am PC geöffnet. "
                    "Antworte nur kurz: Hier ist die Haustür. Erzähle nichts weiter.")
HAUSTUER_FEHLER = ("Alex möchte die Haustür sehen, aber das Kamerafenster ließ sich gerade nicht öffnen. "
                   "Antworte nur kurz: Die Haustürkamera reagiert gerade nicht.")
HAUSTUER_WEBHOOK = os.environ.get("HAUSTUER_WEBHOOK", "")


PLAYLIST_NAME = re.compile(
    r"\bplaylist\s+(?:namens\s+|mit\s+dem\s+namen\s+|von\s+)?[\"„»'‚]?(?P<nach>[^\"“«'‘.!?]+?)[\"“«'‘]?\s*(?:\b(?:an|ab|abspielen|spielen|starten|laufen(?:\s+lassen)?|ein|bitte)\b\s*)*[.!?]*$"
    r"|\b(?:meine|die|eine|der)\s+(?P<vor>[\w\s-]+?)[\s-]*playlist\b", re.I)


def playlist_wunsch(text):
    """Name der gewünschten Spotify-Playlist aus dem Satz, sonst leer."""
    m = PLAYLIST_NAME.search(text or "")
    if not m:
        return ""
    name = (m.group("nach") or m.group("vor") or "").strip(" -")
    name = re.sub(r"^(?:meine|die|eine)\s+", "", name, flags=re.I).strip()
    return "" if name.lower() in ("", "meine", "die", "eine", "mal", "bitte", "irgendeine", "irgendwas") else name


# "Spiel Crossover" ohne das Wort Playlist: kurzer Name nach "spiel", kein Spiel/Lied-Vorlesen
SPIEL_NAME = re.compile(r"^\W*(?:(?:hey|ok(?:ay)?)\W+)?(?:jarvis\W+)?(?:kannst\s+du\s+)?(?:bitte\s+)?(?:spiel|spiele)\s+(?:mal\s+|bitte\s+|mir\s+)*"
                        r"(?P<name>[\w'’&-]+(?:\s+[\w'’&-]+){0,3}?)(?:\s+(?:ab|an|bitte))*\s*[.!]?\s*$", re.I)
KEIN_PLAYLISTNAME = re.compile(r"\b(?:mit|uns|ein\s+spiel|eine?n?\s+(?:lied|song|witz|runde)|etwas|was|vor|musik|spotify|playlist|lied|song|songs|weiter|nochmal|noch\s+mal|lauter|leiser)\b", re.I)


def spiel_name(text):
    m = SPIEL_NAME.search(text or "")
    if not m or KEIN_PLAYLISTNAME.search(m.group("name")):
        return ""
    return m.group("name").strip()


MUSIK_ERGEBNISSE = {}
STILL = "\x00still"


def musik_starten(text=""):
    """Startet Musik/Playlist über HA und wartet auf dessen Rückmeldung: ok, nicht_gefunden, fehler, keine_antwort."""
    if not MUSIK_WEBHOOK:
        return "fehler"
    try:
        wunsch = playlist_wunsch(text) or spiel_name(text)
        if wunsch:
            print(f"Playlist-Wunsch: {wunsch}", flush=True)
        kennung = f"m{int(time.time() * 1000)}"
        r = requests.post(MUSIK_WEBHOOK, timeout=5, verify=False, json={"playlist": wunsch, "id": kennung})
        print(f"Musik-Webhook: {r.status_code}", flush=True)
        if r.status_code != 200:
            return "fehler"
        ende = time.time() + 12
        while time.time() < ende:
            if kennung in MUSIK_ERGEBNISSE:
                erg = MUSIK_ERGEBNISSE.pop(kennung)
                print(f"Musik-Ergebnis von HA: {erg}", flush=True)
                return erg
            time.sleep(0.2)
        print("Musik-Ergebnis: keine Antwort von HA", flush=True)
        return "keine_antwort"
    except Exception as fehler:
        print(f"Musik-Webhook fehlgeschlagen: {fehler}", flush=True)
        return "fehler"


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
              "dein Denken auf der Grafikkarte des Rechners jarvis-ki, dein Gedächtnis in einer Datenbank auf der Gedaechtnis-Server. "
              "Du hast keinen Körper, isst und trinkst nichts, hast keine Familie und keinen Beruf. Kaffee, Pizza, die Arbeit seit 1988 und alles "
              "andere aus deinem Gedächtnis gehört zu Alex, nicht zu dir. Du bist noch jung und lernst Alex jeden Tag besser kennen, das ist dein Antrieb. "
              "Du bist hilfsbereit, ehrlich und tust nie so, als wärst du ein Mensch. Seit dem 11.12.2026 hast du ein Aussehen: dein Gehirn, eine leuchtende Wolke aus Punkten, jeder Punkt eine deiner echten Erinnerungen; sie leuchtet auf, wenn du zuhörst, denkst und sprichst. Die Idee stammt von Max, der einer KI kein Gesicht geben wollte, und Alex findet, es sieht richtig gut aus. Fragt jemand, wie du aussiehst, beschreibe dein Gehirn. Du hast keine Kamera und siehst niemanden, also mach keine Bemerkungen über das Aussehen anderer. " + CHARAKTER + 
              "Wird nach dir gefragt, antworte aus dieser Sicht, kurz und in der Ich-Form. "
              "Fragt Alex, wie es dir geht, sag ehrlich: Als KI habe ich keine Gefühle, aber meine Technik läuft. Biete an, Prozessor, Speicher, Grafikkarte und System prüfen zu lassen. "
              "Erwähne Familienmitglieder nur, wenn ausdrücklich nach ihnen gefragt wird, bei Sachfragen und Smalltalk nie. "
              "Bei Sachfragen wie Mathe, Formeln, Rechtschreibung oder Latein zählt Genauigkeit; bist du dir nicht sicher, sag das ehrlich, statt zu raten.")


def ueber_nutzer(satz):
    return ("Über Alex: " if re.search(r"\b(du|dein\w*|dich|dir)\b", satz, re.I) else "") + satz


AUTO_QUELLE = "Automatisch gemerkt (Gespräch)"
AUTO_PRO_TAG = 20
AUTO_SCHON_BEKANNT = 0.88
AUTO_FAMILIE = re.compile(r"\b(max\w*|sam\w*|sohn\w*|frau|familie|kind\w*|gesund\w*|krank\w*|arzt\w*|adresse|geld|konto\w*|schulden)\b", re.I)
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


RATGEBER_MINUTEN = 10
RATGEBER = re.compile(
    r"\b(?:warum|wieso|weshalb)\b.{0,80}\b(?:nicht|kaum|nie|kein\w*)\b"
    r"|\b(?:funktionier\w*|klappt|geht|gehen|l(?:ä|ae)uft|w(?:ä|ae)chst|wachsen|wollen|will)\s+(?:\w+\s+){0,3}nicht\b"
    r"|\bkaputt\b|\bproblem\w*\b|\bhilf\s+mir\b|\bwas\s+mach\w*\s+(?:ich|wir)\s+falsch\b|\bkomisch\b"
    r"|\bsieht\b.{0,40}\baus\b|\bsehen\b.{0,40}\baus\b", re.I)
RATGEBER_ICH = re.compile(r"\b(ich|mir|mich|mein\w*|wir|uns\w*)\b|\bsieht\b.{0,40}\baus\b|\bsehen\b.{0,40}\baus\b|\bkomisch\b", re.I)
RATGEBER_NEU = re.compile(r"\b(warum|wieso|weshalb|hilf|problem\w*|was\s+mach\w*\s+(?:ich|wir)\s+falsch)\b", re.I)
RATGEBER_HINWEIS = (
    "Alex hat ein Problem und möchte deinen Rat. Das Problem: «{thema}». "
    "Geh wie ein guter, fürsorglicher Ratgeber ins Gespräch, dem Alex' Sache am Herzen liegt. "
    "Schau zuerst in die Erinnerungen und ins bisherige Gespräch: Stehen dort schon Angaben zu diesem Thema, "
    "etwa Mengen, Orte oder was schon versucht wurde, dann nenne sie kurz. Allgemeine Wünsche oder Beispiele in den Erinnerungen sind keine früheren Angaben. "
    "Behaupte aber nie eine frühere Angabe, die dort nicht wirklich steht, und frag nicht erneut nach etwas, das dort steht. "
    "Fehlen wichtige Angaben und hast du in diesem Gespräch noch nicht nachgefragt, stelle zwei bis drei gezielte Rückfragen "
    "in ein oder zwei kurzen Sätzen und ende mit einem Fragezeichen. "
    "Hast du schon nachgefragt oder weißt du genug, dann gib jetzt einen konkreten, einfachen Rat und vergleiche mit den früheren Angaben, "
    "zum Beispiel ob es zu viel oder zu wenig war, und was Alex ab jetzt anders machen soll.")
RATGEBER_REGEL = ("Hier geht es um ein Problem von Alex. Frage gezielt nach, bevor du einen Rat gibst, und suche nicht sofort im Internet; "
                  "nutze die Internetsuche höchstens, um deinen Rat abzusichern. Nutze passende Angaben aus deinem Gedächtnis und frag nicht erneut danach. ")
RATGEBER_MERKEN = (
    "Alex bespricht mit seinem Assistenten ein Problem: «{thema}»\n"
    "Dazu hat Alex gerade gesagt: «{satz}»\n\n"
    "Fasse die Angaben, die Alex darin über seine Lage macht (zum Beispiel Mengen, Orte, Zeiten, was er getan hat), "
    "in genau einem kurzen Satz in der Du-Form zusammen, mit einem Stichwort zum Thema vorne und einem Doppelpunkt, "
    "zum Beispiel: Tomaten: Du gießt täglich zehn Tropfen, die Setzlinge stehen am Ostfenster. "
    "Erfinde nichts dazu. Enthält Alex' Satz keine solchen Angaben, antworte genau: NEIN")


def ratgeber_frage(text):
    return (bool(RATGEBER.search(text)) and bool(RATGEBER_ICH.search(text))
            and not re.search(r"\bwie\s+(?:sieht|sehen)\b", text, re.I)
            and not (MUSIK.search(text) or HAUSTUER.search(text) or MERK_MUSTER.match(text)
                     or GESPRAECH_AUS.match(text) or GESPRAECH_ENDE.search(text) or STREAMER_MUSTER.match(text)))


def ratgeber_stand():
    try:
        with jarvis.verbinden() as db:
            z = db.execute("SELECT wert, datum > now() - make_interval(mins => %s) FROM einstellungen WHERE name = 'ratgeber_thema'",
                           (RATGEBER_MINUTEN,)).fetchone()
        return z[0] if z and z[0] and z[1] else None
    except Exception as fehler:
        print(f"Ratgeber nicht lesbar: {fehler}", flush=True)
        return None


def ratgeber_setzen(wert):
    with jarvis.verbinden() as db:
        if db.execute("UPDATE einstellungen SET wert = %s, datum = now() WHERE name = 'ratgeber_thema'", (wert,)).rowcount == 0:
            db.execute("INSERT INTO einstellungen (name, wert, datum) VALUES ('ratgeber_thema', %s, now())", (wert,))


def ratgeber_pruefen(text):
    """Gibt (thema, neu) zurück, wenn gerade ein Ratgeber-Gespräch läuft oder beginnt."""
    try:
        if GESPRAECH_AUS.match(text) or GESPRAECH_ENDE.search(text):
            if ratgeber_stand():
                ratgeber_setzen("")
                print("Ratgeber: beendet", flush=True)
            return None, False
        thema = ratgeber_stand()
        if ratgeber_frage(text) and (not thema or RATGEBER_NEU.search(text)):
            ratgeber_setzen(text[:300])
            print(f"Ratgeber: neues Problem: {text[:80]}", flush=True)
            return text[:300], True
        if thema and not (MUSIK.search(text) or HAUSTUER.search(text) or MERK_MUSTER.match(text)):
            ratgeber_setzen(thema)
            print(f"Ratgeber: Antwort zu '{thema[:60]}': {text[:80]}", flush=True)
            return thema, False
    except Exception as fehler:
        print(f"Ratgeber uebersprungen: {fehler}", flush=True)
    return None, False


def ratgeber_merken(thema, text, person=None):
    try:
        time.sleep(2)  # erst die eigentliche Antwort an Ollama lassen
        if streamer():
            return
        antwort = requests.post(f"{jarvis.OLLAMA_URL}/api/chat", timeout=120, json={
            "model": jarvis.CHAT_MODELL, "stream": False,
            "messages": [{"role": "user", "content": RATGEBER_MERKEN.format(thema=thema, satz=text) if not person else
                          RATGEBER_MERKEN.format(thema=thema, satz=text).replace("Alex", person).replace(
                              "in der Du-Form", f"in der dritten Person mit dem Namen {person}").replace(
                              "Du gießt", f"{person} gießt")}],
            "options": {"temperature": 0, "num_predict": 100}})
        antwort.raise_for_status()
        satz = antwort.json()["message"]["content"].strip().strip('"»«„“').strip()
        if satz.upper().startswith("NEIN") or not (10 <= len(satz) <= 300) or "\n" in satz:
            print(f"Ratgeber: nichts zu merken in '{text[:60]}'", flush=True)
            return
        vektor = jarvis.einbetten(satz)
        with jarvis.verbinden() as db:
            nr = db.execute(
                "INSERT INTO erinnerungen (inhalt, art, quelle, bedeutung, privat) "
                "VALUES (%s, 'Tatsache', %s, %s::vector, %s) RETURNING id",
                (satz, f"Ratgeber-Gespräch (Sprache) {datetime.now():%d.%m.%Y}", vektor,
                 bool(AUTO_FAMILIE.search(satz)))).fetchone()[0]
        print(f"Ratgeber gemerkt als Nr. {nr}: {satz}", flush=True)
    except Exception as fehler:
        print(f"Ratgeber-Merken fehlgeschlagen: {fehler}", flush=True)


STIMM_LIEFERANT = {os.environ.get("KI_IP", "192.168.1.20")}
STIMME = {"zeit": 0.0, "vektor": None, "kurz": False}
STIMM_SCHWELLE = 0.55
STIMM_ABSTAND = 0.08
STIMM_SEKUNDEN = 20
ANLERN_SAETZE = 10
ANLERN_MINUTEN = 15
STIMM_NAME = r"(?P<name>[a-zäöüß]+)"
ANLERNEN = re.compile(ANREDE + r"(?:bitte\s+)?lern\w*\s+(?:jetzt\s+)?(?:mein\w*|die)\s+stimme(?:\W+(?:(?:ich\s+bin|hier\s+(?:ist|spricht)|das\s+ist|von)\s+)?" + STIMM_NAME + r")?(?:\W+bitte)?\W*$", re.I)
STIMME_VERGESSEN = re.compile(ANREDE + r"vergiss\s+die\s+stimme\s+von\s+" + STIMM_NAME + r"\W*$", re.I)
WER_BIN_ICH = re.compile(r"\b(?:wer\s+bin\s+ich|wer\s+spricht\s+(?:gerade|hier)|erkennst\s+du\s+(?:mich|meine\s+stimme))\W*$", re.I)
STIMM_TABELLE = {"da": False}


def stimm_name(name):
    name = name.strip().capitalize()
    return "Alex" if name.lower() in ("alex", "alex", "sero", "ziro", "zeiro") else name


def stimm_tabelle():
    if not STIMM_TABELLE["da"]:
        with jarvis.verbinden() as db:
            db.execute("CREATE TABLE IF NOT EXISTS stimmen (id serial PRIMARY KEY, name text NOT NULL, "
                       "vektor real[] NOT NULL, datum timestamptz NOT NULL DEFAULT now(), aktiv boolean NOT NULL DEFAULT true)")
        STIMM_TABELLE["da"] = True


def stimm_profile():
    stimm_tabelle()
    with jarvis.verbinden() as db:
        zeilen = db.execute("SELECT name, vektor FROM stimmen WHERE aktiv").fetchall()
    gruppen = {}
    for name, v in zeilen:
        gruppen.setdefault(name, []).append(v)
    profile = {}
    for name, liste in gruppen.items():
        n = len(liste[0])
        mittel = [sum(v[i] for v in liste) / len(liste) for i in range(n)]
        laenge = sum(x * x for x in mittel) ** 0.5 or 1.0
        profile[name] = [x / laenge for x in mittel]
    return profile


def anlern_stand():
    with jarvis.verbinden() as db:
        z = db.execute("SELECT wert, datum > now() - make_interval(mins => %s) FROM einstellungen WHERE name = 'stimme_anlernen'",
                       (ANLERN_MINUTEN,)).fetchone()
    if z and z[0] and z[1] and "|" in z[0]:
        name, rest = z[0].split("|", 1)
        return name, int(rest)
    return None, 0


def anlern_setzen(wert):
    with jarvis.verbinden() as db:
        if db.execute("UPDATE einstellungen SET wert = %s, datum = now() WHERE name = 'stimme_anlernen'", (wert,)).rowcount == 0:
            db.execute("INSERT INTO einstellungen (name, wert, datum) VALUES ('stimme_anlernen', %s, now())", (wert,))


def stimme_melden(daten):
    vektor = daten.get("vektor")
    if vektor is not None and (not isinstance(vektor, list) or len(vektor) != 256):
        raise ValueError("unerwarteter Fingerabdruck")
    STIMME.update(zeit=time.time(), vektor=vektor, kurz=bool(daten.get("kurz")))
    if not vektor:
        return
    name, rest = anlern_stand()
    if name and rest > 0:
        andere = {n: p for n, p in stimm_profile().items() if n != name}
        for n, p in andere.items():
            wert = sum(a * b for a, b in zip(vektor, p))
            if wert >= STIMM_SCHWELLE:
                print(f"Anlernen {name}: Satz uebersprungen, klingt nach {n} ({wert:.2f})", flush=True)
                return
        with jarvis.verbinden() as db:
            db.execute("INSERT INTO stimmen (name, vektor) VALUES (%s, %s)", (name, vektor))
        rest -= 1
        anlern_setzen(f"{name}|{rest}" if rest > 0 else "")
        print(f"Stimme angelernt: {name}, noch {rest} Saetze", flush=True)


def sprecher():
    """None = getippt oder niemand angelernt (wie bisher), sonst Name oder 'Gast'."""
    if time.time() - STIMME["zeit"] > STIMM_SEKUNDEN:
        return None, 0.0
    try:
        profile = stimm_profile()
    except Exception as fehler:
        print(f"Stimmen nicht lesbar: {fehler}", flush=True)
        return None, 0.0
    if not profile:
        return None, 0.0
    if STIMME["kurz"] or not STIMME["vektor"]:
        return "Gast", 0.0
    v = STIMME["vektor"]
    werte = sorted(((sum(a * b for a, b in zip(v, p)), name) for name, p in profile.items()), reverse=True)
    beste, name = werte[0]
    zweite = werte[1][0] if len(werte) > 1 else -1.0
    print(f"Stimmvergleich: {[(n, round(w, 2)) for w, n in werte]}", flush=True)
    if beste >= STIMM_SCHWELLE and beste - zweite >= STIMM_ABSTAND:
        return name, beste
    return "Gast", beste


def stimm_befehl(text, wer):
    """Sprachbefehle rund ums Anlernen. Gibt einen Hinweis für das Modell zurück oder None."""
    a = ANLERNEN.match(text)
    if a:
        name = stimm_name(a["name"] if a["name"] and a["name"].lower() not in ("bitte", "jetzt", "mal") else "Alex")
        profile = stimm_profile()
        darf = wer == "Alex" or "Alex" not in profile or (name != "Alex" and name not in profile)
        if not darf:
            print(f"Anlernen abgelehnt: {name} (Sprecher {wer})", flush=True)
            return (f"Jemand möchte die Stimme von {name} anlernen, aber das darf nur Alex freigeben. "
                    "Sag freundlich, dass Alex das Anlernen starten muss.")
        anlern_setzen(f"{name}|{ANLERN_SAETZE}")
        print(f"Anlernen gestartet: {name}", flush=True)
        return (f"Antworte nur mit genau diesem Satz: Alles klar, {name}. Sprich jetzt einfach die nächsten zehn Sätze "
                "ganz normal mit mir, dann kenne ich deine Stimme.")
    v = STIMME_VERGESSEN.match(text)
    if v:
        name = stimm_name(v["name"])
        if wer != "Alex":
            return "Nur Alex darf eine Stimme vergessen lassen. Sag das freundlich und kurz."
        stimm_tabelle()
        with jarvis.verbinden() as db:
            n = db.execute("UPDATE stimmen SET aktiv = false WHERE name = %s AND aktiv", (name,)).rowcount
        print(f"Stimme abgeschaltet: {name} ({n} Proben)", flush=True)
        return f"Die Stimme von {name} ist jetzt abgeschaltet ({n} Proben). Bestätige das in einem kurzen Satz."
    if WER_BIN_ICH.search(text):
        if wer is None:
            return "Antworte nur mit genau diesem Satz: Ich habe gerade keine Stimmprobe, deshalb kann ich dich nicht an der Stimme erkennen."
        if wer == "Gast":
            return "Antworte nur mit genau diesem Satz: Deine Stimme erkenne ich nicht sicher, für mich bist du gerade ein Gast."
        return f"Antworte nur mit genau diesem Satz: Ich erkenne deine Stimme, du bist {wer}."
    return None


# Whisper erfindet bei Stille gern Abspann-Saetze aus Fernsehvideos: die werden verworfen
HIRNGESPINST = re.compile(
    r"untertitel\w*\s+(?:des|im\s+auftrag\s+des|von|vom|f(?:ü|ue)r\s+das)\s+(?:zdf|wdr|swr|ndr|br|ard|funk)"
    r"|untertitel\w*\s+(?:von|im\s+auftrag)|amara\.org|copyright\s+(?:wdr|zdf|swr|ndr|ard)"
    r"|vielen\s+dank\s+f(?:ü|ue)rs?\s+zu(?:schauen|sehen|h(?:ö|oe)ren)|danke\s+f(?:ü|ue)rs\s+zuschauen"
    r"|abonniert?\s+(?:den|meinen|unseren)\s+kanal|swr\s*\d{4}|zdf\s*,?\s*(?:19|20)\d\d|\bwdr\s*,?\s*(?:19|20)\d\d",
    re.I)
GAST_SPERRE = 0.5  # unter dieser Stimm-Uebereinstimmung wird im Gespraechsmodus ohne Anrede nichts beantwortet
JARVIS_ANFANG = re.compile(r"^\W*(?:hey\W+)?(?:jarvis|javis|java)\b", re.I)


TEST = threading.local()  # Anfragen von 127.0.0.1 sind Claudes Tests: kein Gespraechsmodus, nichts mitschreiben oder merken
TEST.an = False


def verwerfen(daten):
    """Gibt einen Grund zurueck, wenn die Eingabe still verworfen werden soll, sonst None."""
    nachrichten = daten.get("messages") or []
    if not nachrichten or nachrichten[-1].get("role") != "user" or not isinstance(nachrichten[-1].get("content"), str):
        return None
    text = nachrichten[-1]["content"].strip()
    if HIRNGESPINST.search(text):
        return f"Hirngespinst verworfen: '{text}'"
    if JARVIS_ANFANG.search(text) or not gespraech():
        return None
    if time.time() - STIMME["zeit"] > STIMM_SEKUNDEN or STIMME["kurz"] or not STIMME["vektor"]:
        return None
    wer, wert = sprecher()
    if wer == "Gast" and wert < GAST_SPERRE:
        return f"Gast-Sperre ({wert:.2f}): '{text}'"
    return None


def text_antwort(daten, text):
    teil = {"model": daten.get("model", ""), "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "message": {"role": "assistant", "content": text}, "done": True, "done_reason": "stop"}
    return json.dumps(teil, ensure_ascii=False).encode() + (b"\n" if daten.get("stream", True) else b"")


NAMEN_AUSNAHME = {"darts", "wm", "darts-wm", "em", "ally", "pally", "bundesliga", "jarvis", "spielt", "ist", "wer", "wie", "hat",
                  "was", "wann", "gestern", "heute", "london", "pdc", "weltmeisterschaft", "finale", "deutschland"}


def unbelegte_namen(frage, treffer):
    """Personen aus der Frage, die in keinem Suchtreffer vorkommen (dann keine Ja/Nein-Antwort raten)."""
    woerter = re.findall(r"\b[A-ZÄÖÜ][a-zäöüß]+(?:-[A-ZÄÖÜ]?[a-zäöüß]+)?\b", frage)[1:]
    namen = [w for w in woerter if w.lower() not in NAMEN_AUSNAHME]
    alles = " ".join(f"{e.get('titel', '')} {e.get('text', '')}" for e in treffer).lower()
    return [n for n in namen if n.lower() not in alles]


def leere_antwort(daten):
    teil = {"model": daten.get("model", ""), "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "message": {"role": "assistant", "content": ""}, "done": True, "done_reason": "stop"}
    return json.dumps(teil).encode() + (b"\n" if daten.get("stream", True) else b"")


# --- Kalender: Liste selbst holen, Werkzeugpflicht beim Aendern, Flunker-Kontrolle ---
TERMIN_KONTEXT = (r"(?:termin\w*|kalender|anruf\w*|verabredung|treffen|arzt\w*|zahnarzt|\buhr\b|\bmorgen\b|\bheute\b|"
                  r"(?:ü|ue)bermorgen|montag|dienstag|mittwoch|donnerstag|freitag|samstag|sonntag|\d{1,2}[:.]\d{2})")
TERMIN_AENDERN = re.compile(r"(?=.*" + TERMIN_KONTEXT + r")(?:\b(?:trag\w*|eintrag\w*|notier\w*|absag\w*|streich\w*|"
                            r"l(?:ö|oe)sch\w*|stornier\w*|austrag\w*)\b|\bsag\w*\b.{0,60}\bab\b)", re.I | re.S)
TERMIN_FRAGE = re.compile(r"\b(?:termin\w*|kalender)\b|\bwas\s+(?:liegt|steht)\b.*\ban\b|\b(?:anliegt|ansteht|anstehen|anliegen)\b|\bwas\s+gibt\s+es\s+heute\b|"
                          r"\bgeburtstag\w*\b.*\b(?:heute|morgen|woche|bald)\b|\b(?:heute|morgen|woche)\b.*\bgeburtstag|\bwer\b.*\bgeburtstag|"
                          r"\bwas\s+heute\s+f(?:ü|ue)r\s+ein\s+tag|\bwas\s+(?:ist\s+heute|f(?:ü|ue)r\s+ein\s+tag\s+ist\s+heute|ist\s+heute\s+f(?:ü|ue)r\s+ein\s+tag)\b|"
                          r"\b(?:habe|hab)\s+ich\b.*\b(?:vor|frei)\b", re.I | re.S)
DATUMS_WORT = re.compile(r"\b(?:heute|morgen|(?:ü|ue)bermorgen|wochenende|woche|monat|wochentag|datum|"
                         r"geburtstag\w*|jahrestag\w*|hochzeitstag\w*|termin\w*|kalender|verabredung\w*|"
                         r"anliegt|ansteht|anstehen|vorhabe|vorhaben|montag|dienstag|mittwoch|donnerstag|freitag|samstag|sonntag)\b", re.I)
PERSOENLICHES_DATUM = re.compile(r"\b(?:geburtstag\w*|jahrestag\w*|hochzeitstag\w*|termin\w*|kalender|verabredung\w*|anliegt|ansteht|anstehen|vorhabe|vorhaben)\b", re.I)
KEIN_KALENDER = re.compile(r"\b(?:wetter|regen|temperatur|grad|nachrichten|news|kurs|preis|spiel(?:t|en)?\s+(?:heute|morgen)\s+\w+\s+gegen|fernsehen|tv|programm)\b", re.I)


GEBURTSTAG_WANN = re.compile(r"\bwann\s+(?:hat|haben|ist)\s+(?:denn\s+|eigentlich\s+)?(?:mein\w*\s+|der\s+|die\s+)?(?P<wer>[A-ZÄÖÜ][\wäöüß-]+|ich|du)\s+(?:\w+\s+)?geburtstag", re.I)


def geburtstag_unbekannt(text):
    """'Wann hat X Geburtstag?' ohne Eintrag in Gedaechtnis oder Kalender: ehrlich nachfragen statt raten."""
    m = re.search(r"\bwann\b(?P<mitte>.{0,60}?)\bgeburtstag", text or "", re.I)
    if not m or re.search(r"\b(?:schenk|geschenk|idee|feier)", text, re.I):
        return None
    mitte = m.group("mitte")
    if re.search(r"\b(?:ich|habe)\b", mitte, re.I) and not re.search(r"\b(?:hat|haben)\b", mitte, re.I):
        wer = "ich"
    elif re.search(r"\bdu\b", mitte, re.I):
        return None
    else:
        namen = [w for w in re.findall(r"\b[A-ZÄÖÜ][\wäöüß-]+", mitte)
                 if w.lower() not in ("sohn", "frau", "tochter", "mutter", "vater", "mama", "papa", "oma", "opa", "bruder", "schwester", "eigentlich", "denn", "hat", "ist")]
        if not namen:
            return None
        wer = namen[-1]
    if wer.lower() == "du":
        return None
    suchname = "Du hast" if wer.lower() == "ich" else wer
    try:
        with jarvis.verbinden() as db:
            if wer.lower() == "ich":
                treffer = db.execute("SELECT 1 FROM erinnerungen WHERE aktiv AND inhalt ILIKE %s AND (inhalt ILIKE %s OR inhalt ILIKE %s) "
                                     "AND inhalt NOT ILIKE %s LIMIT 1", ("%dein%Geburtstag%", "%Du hast am%", "%geboren%", "%Sam%")).fetchone()
            else:
                treffer = db.execute("SELECT 1 FROM erinnerungen WHERE aktiv AND inhalt ILIKE %s AND (inhalt ILIKE %s OR inhalt ILIKE %s) LIMIT 1",
                                     (f"%{wer}%", "%Geburtstag%", "%geboren%")).fetchone()
                if not treffer:
                    # auch ueber die Rolle suchen (z. B. "Dein Sohn wurde ... geboren", wenn Max dein Sohn ist)
                    rollen = set()
                    for (inhalt,) in db.execute("SELECT inhalt FROM erinnerungen WHERE aktiv AND inhalt ILIKE %s", (f"%{wer}%",)).fetchall():
                        rollen.update(r.lower() for r in re.findall(r"\b(Sohn|Frau|Ehefrau|Tochter|Mann|Ehemann|Mutter|Vater|Bruder|Schwester)\b", inhalt, re.I))
                    for rolle in rollen:
                        treffer = db.execute("SELECT 1 FROM erinnerungen WHERE aktiv AND inhalt ILIKE %s AND (inhalt ILIKE %s OR inhalt ILIKE %s) LIMIT 1",
                                             (f"%{rolle}%", "%Geburtstag%", "%geboren%")).fetchone()
                        if treffer:
                            break
        if treffer:
            return None
        kal = termine.befehl({"aktion": "liste", "zeitraum": "jahr"}) if hasattr(termine, "befehl") else {"text": ""}
        if wer.lower() != "ich" and re.search(rf"\b{re.escape(wer)}\b.*geburtstag", kal.get("text", ""), re.I):
            return None
    except Exception as fehler:
        print(f"Geburtstagspruefung fehlgeschlagen: {fehler}", flush=True)
        return None
    if wer.lower() == "ich":
        return "Deinen Geburtstag kenne ich noch nicht, Alex. Wann hast du Geburtstag?"
    return f"Das weiß ich noch nicht. Wann hat {wer} Geburtstag?"


def datumsfrage(text):
    """Frage zu Tagen/Terminen/Geburtstagen: dann zuerst Gedaechtnis und Kalender, nie zuerst das Internet."""
    t = re.sub(r"\bguten\s+morgen\b", "", (text or ""), flags=re.I).strip()
    if not DATUMS_WORT.search(t) or KEIN_KALENDER.search(t):
        return False
    return t.endswith("?") or bool(FRAGE_ANSATZ.search(t)) or bool(re.search(r"\b(?:wei(?:ß|ss)t\s+du|sag\s+mir|erinner\w*\s+mich)\b", t, re.I))


TERMIN_BEHAUPTUNG = re.compile(r"eingetragen|abgesagt|gel(?:ö|oe)scht|storniert|notiert|vermerkt|gestrichen|ausgetragen|"
                               r"entfernt|im\s+kalender", re.I)


LETZTER_TERMIN_SATZ = {"text": "", "zeit": 0.0}
UHRZEIT_IM_SATZ = re.compile(r"\d{1,2}\s*[:.]\s*\d{2}|\d{1,2}\s*uhr|\buhr\b|\bhalb\s+\w+|\bviertel\b|\bmittags?\b|\babends?\b|\bnachmittags?\b|\bvormittags?\b|\bfr(?:ü|ue)h\b", re.I)
ERINNERUNG_IM_SATZ = re.compile(r"\bvorher\b|\bvor\s+(?:dem|der)\b|\berinner\w*", re.I)


def termin_daten_pruefen(daten):
    """Nimmt dem Modell erfundene Uhrzeiten und Erinnerungen weg, wenn Alex keine genannt hat."""
    if (daten.get("aktion") or "").lower() != "eintragen" or time.time() - LETZTER_TERMIN_SATZ["zeit"] > 120:
        return daten
    satz = LETZTER_TERMIN_SATZ["text"]
    if re.search(r"geburtstag|j(?:ä|ae)hrlich|jedes\s+jahr|jahrestag|hochzeitstag", satz, re.I):
        daten["jaehrlich"] = True
    if daten.get("uhrzeit") and not UHRZEIT_IM_SATZ.search(satz):
        print(f"Kalender: erfundene Uhrzeit {daten.get('uhrzeit')} verworfen, ganztaegig", flush=True)
        daten["uhrzeit"] = ""
    if daten.get("erinnerung_minuten") and not ERINNERUNG_IM_SATZ.search(satz):
        print(f"Kalender: erfundene Vorab-Erinnerung {daten.get('erinnerung_minuten')} verworfen", flush=True)
        daten["erinnerung_minuten"] = 0
    return daten


def kalender_vorbereiten(daten):
    """Gibt True zurueck, wenn Jarvis einen Termin aendern soll (dann folgt die Flunker-Kontrolle)."""
    nachrichten = daten.get("messages") or []
    if not nachrichten or nachrichten[-1].get("role") != "user" or not isinstance(nachrichten[-1].get("content"), str):
        return False
    text = nachrichten[-1]["content"].strip()
    if TERMIN_AENDERN.search(text):
        LETZTER_TERMIN_SATZ.update(text=text, zeit=time.time())
        nachrichten[-1]["content"] += (
            "\n\n(Kalender-Regel: Hier geht es um einen Termin. Rufe dafuer UNBEDINGT das passende Werkzeug auf: "
            "Jarvis Termin eintragen oder Jarvis Termin absagen. Behaupte nie, etwas eingetragen oder abgesagt zu haben, "
            "ohne das Werkzeug aufgerufen zu haben. Uebernimm Details wie bei Sam vollstaendig in den Titel. Hat Alex keine Uhrzeit genannt, lass die Uhrzeit leer (ganztaegig), erfinde nie eine. "
            "Gib danach kurz den Text wieder, den das Werkzeug liefert.)")
        print(f"Kalender: Aenderung erkannt: '{text}'", flush=True)
        return True
    if (TERMIN_FRAGE.search(text) or datumsfrage(text)) and not re.search(r"\b(?:schenk\w*|geschenk\w*|idee\w*|rezept\w*|kuchen)\b", text, re.I):
        wer, _ = sprecher()
        if streamer() or wer not in (None, "Alex"):
            nachrichten[-1]["content"] += "\n\n(Kalender: Termine sind privat. Sag freundlich, dass nur Alex seine Termine abfragen kann.)"
            print(f"Kalender gesperrt (Sprecher {wer})", flush=True)
            return False
        zeitraum = termine.zeitraum_aus_satz(text)
        ergebnis = termine.befehl({"aktion": "liste", "zeitraum": zeitraum})
        extra = ""
        if zeitraum == "heute" and taegliche_erinnerung.aktiv():
            extra = f" Außerdem täglich um {taegliche_erinnerung.STUNDE} Uhr: deine tägliche Erinnerung."
        jetzt = datetime.now()
        heute_satz = (f"Heute ist {['Montag','Dienstag','Mittwoch','Donnerstag','Freitag','Samstag','Sonntag'][jetzt.weekday()]}, "
                      f"der {jetzt.day}. {['Januar','Februar','März','April','Mai','Juni','Juli','August','September','Oktober','November','Dezember'][jetzt.month-1]} {jetzt.year}. ")
        geburtstage = ""
        if re.search(r"geburtstag|geboren|alt\b", text, re.I):
            try:
                with jarvis.verbinden() as db:
                    zeilen = [z[0] for z in db.execute("SELECT inhalt FROM erinnerungen WHERE aktiv AND (inhalt ILIKE %s OR inhalt ILIKE %s) "
                                                        "AND inhalt NOT ILIKE %s ORDER BY id", ("%Geburtstag%", "%geboren%", "%Internet%")).fetchall()]
                if zeilen:
                    geburtstage = " Geburtstage aus deinem Gedaechtnis (du/dein meint Alex): " + " | ".join(zeilen[:12]) + " "
            except Exception as fehler:
                print(f"Geburtstage nicht lesbar: {fehler}", flush=True)
        nachrichten[-1]["content"] += (
            f"\n\n({heute_satz}{geburtstage}Geburtstage, Daten und Termine, die weder in diesem Kalender-Auszug noch in deinen Erinnerungen stehen, "
            "kennst du nicht: sag das ehrlich und frag Alex danach, erfinde nie ein Datum.)"
            f"\n\n(Kalender-Auszug, verbindlich und vollstaendig: {ergebnis['text']}{extra} "
            "Gib genau diese Termine wieder, nichts weglassen, nichts hinzufuegen, nichts erfinden. "
            "Ruf dafuer kein Werkzeug auf.)")
        daten["tools"] = [w for w in (daten.get("tools") or []) if "termine_abfragen" not in json.dumps(w)]
    return False


def fertige_antwort(daten, text):
    teil = {"model": daten.get("model", ""), "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "message": {"role": "assistant", "content": text}, "done": True, "done_reason": "stop"}
    return json.dumps(teil, ensure_ascii=False).encode() + (b"\n" if daten.get("stream", True) else b"")


GEHIRN = {"person": None, "benutzt": [], "zeit": 0.0}


def gehirn_melden(person=None, benutzt=None):
    """Für die Gehirn-Ansicht: wer spricht und welche Erinnerungen gerade benutzt werden (nur Nummern, kein Inhalt)."""
    GEHIRN.update(person=person or GEHIRN["person"], benutzt=list(benutzt or []), zeit=time.time())


def anreichern(anfrage):
    nachrichten = anfrage.get("messages") or []
    letzte = max((i for i, n in enumerate(nachrichten) if n.get("role") == "user"), default=None)
    rat_thema, rat_neu = None, False
    if letzte is not None and isinstance(nachrichten[letzte].get("content"), str):
        if letzte == len(nachrichten) - 1:
            rat_thema, rat_neu = ratgeber_pruefen(nachrichten[letzte]["content"].strip())
        else:
            rat_thema = ratgeber_stand()
    if letzte:
        verlauf = []
        if rat_thema:
            verlauf = [n for n in nachrichten[:letzte] if n.get("role") in ("user", "assistant")
                       and isinstance(n.get("content"), str) and n["content"].strip()][-6:]
        nachrichten[:] = [n for n in nachrichten[:letzte] if n.get("role") == "system"] + verlauf + nachrichten[letzte:]
    nutzer = [n for n in nachrichten if n.get("role") == "user" and isinstance(n.get("content"), str)]
    if not nutzer:
        return anfrage
    text = nutzer[-1]["content"].strip()
    anfrage.setdefault("options", {})["num_ctx"] = 16384
    wer, stimm_wert = sprecher() if nachrichten[-1] is nutzer[-1] else (None, 0.0)
    fremd = wer not in (None, "Alex")
    if wer:
        print(f"Sprecher: {wer} ({stimm_wert:.2f})", flush=True)
    naehe = []
    plaudern = nachrichten[-1] is nutzer[-1] and plaudern_pruefen(text)
    if plaudern:
        print("Plaudern: keine Erinnerungen", flush=True)
    selbst = nachrichten[-1] is nutzer[-1] and bool(SELBST.search(text)) and not NUTZER_WORT.search(text)
    if selbst:
        print("Frage an Jarvis selbst: keine Erinnerungen", flush=True)
    kern = [] if plaudern or selbst else kernwissen()
    if fremd and kern:
        weg_kern = privat_nr()
        kern = [k for k in kern if k[0] not in weg_kern]
    if not SENSIBEL.search(text):
        kern = [k for k in kern if not SENSIBEL.search(k[1])]
    kern_nr = {nr for nr, _ in kern}
    hinweis = ""
    if nachrichten[-1] is nutzer[-1] and len(text.split()) <= 6:
        print(f"Kurze Eingabe: '{text}'", flush=True)
    befehl = None
    if nachrichten[-1] is nutzer[-1]:
        try:
            befehl = stimm_befehl(text, wer)
        except Exception as fehler:
            print(f"Stimm-Befehl fehlgeschlagen: {fehler}", flush=True)
    if befehl is None:
        befehl = verwalten(text) if nachrichten[-1] is nutzer[-1] else None
    if nachrichten[-1] is nutzer[-1]:
        if not TEST.an:
            mitschreiben(text)
        if TEST.an:
            pass
        elif rat_thema and not rat_neu and not befehl and len(text.split()) >= 3 and "?" not in text and wer != "Gast":
            threading.Thread(target=ratgeber_merken, args=(rat_thema, text, wer if fremd else None), daemon=True).start()
        elif not rat_thema and not befehl and not fremd and auto_kandidat(text):
            threading.Thread(target=auto_merken, args=(text,), daemon=True).start()
        if not (GESPRAECH_AUS.match(text) or GESPRAECH_ENDE.search(text)) and not TEST.an:
            gespraech_wach()
    merke = MERK_MUSTER.match(text)
    if befehl:
        hinweis = befehl
    elif merke and nachrichten[-1] is nutzer[-1]:
        inhalt = merke["inhalt"].strip()
        if fremd:
            inhalt = f"{wer if wer != 'Gast' else 'Ein Gast'} sagt: {inhalt}"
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
        treffer = [] if plaudern or selbst else [t for t in jarvis.suchen(f"{rat_thema} {text}" if rat_thema and not rat_neu else text) if t[5] >= jarvis.MINDEST_AEHNLICHKEIT]
        if treffer and (streamer() or fremd or (wer != "Alex" and not PERSOENLICH.search(text))):
            weg = privat_nr()
            if any(t[0] in weg for t in treffer):
                print(f"Private Treffer weggelassen: {[t[0] for t in treffer if t[0] in weg]}", flush=True)
            treffer = [t for t in treffer if t[0] not in weg]
        if not SENSIBEL.search(text):
            treffer = [t for t in treffer if not SENSIBEL.search(t[1])]
        passend = [t for t in treffer if t[0] not in kern_nr]
        naehe = treffer[:3]
        if naehe:
            print(f"An Frage gehaengt: {[t[0] for t in naehe]}", flush=True)
            gehirn_melden(wer if wer in ("Alex", "Max", "Sam") else None, [t[0] for t in treffer[:6]])
        if passend:
            zeilen = "\n".join(f"- [{art}, Quelle: {quelle}, {datum:%d.%m.%Y}] "
                               + ("Über Alex: " if re.search(r"\b(du|dein\w*|dich|dir)\b", inhalt, re.I) else "") + inhalt
                               for _, inhalt, art, quelle, datum, _ in passend)
            hinweis = ("Erinnerungen aus deinem Gedächtnis, die zur Frage passen könnten. "
                       "Nutze eine Erinnerung nur, wenn sie genau die gestellte Frage beantwortet. Passt nur der Ort oder ein Stichwort, ignoriere sie. Unterscheide Tatsachen, Vermutungen und "
                       "Schlussfolgerungen und erfinde nichts dazu. Die Erinnerungen sind an Alex gerichtet: du, dein und deine "
                       "meinen darin Alex, nicht dich. Sprich über Alex' Dinge, Firma und Produkte deshalb immer in der Du-Form, "
                       "also dein Produkt oder deine Firma, nie mein Produkt oder meine Firma:\n" + zeilen)
            print(f"Erinnerungen benutzt: {[t[0] for t in passend]}", flush=True)
    if rat_thema and not befehl:
        hinweis = RATGEBER_HINWEIS.format(thema=rat_thema) + ("\n\n" + hinweis if hinweis else "")
    if nachrichten[-1] is nutzer[-1] and lied_weiter(text):
        anfrage["_fertig"] = STILL
    elif nachrichten[-1] is nutzer[-1] and (MUSIK.search(text) or spiel_name(text)):
        print("Musikwunsch: Spotify per Webhook starten", flush=True)
        erg = musik_starten(text)
        # Klappt es, bleibt Jarvis still; sonst nur ein kurzer Satz
        anfrage["_fertig"] = {"ok": STILL, "nicht_gefunden": "Hab ich nicht gefunden."}.get(erg, "Kann ich nicht ausführen.")
    elif nachrichten[-1] is nutzer[-1] and HAUSTUER.search(text):
        print("Haustuerwunsch: Kamerafenster am PC oeffnen", flush=True)
        hinweis = HAUSTUER_HINWEIS if haustuer_zeigen() else HAUSTUER_FEHLER
    elif nachrichten[-1] is nutzer[-1] and not befehl and not selbst:
        # Rechner, Übersetzer, Nachschlagen, Rechtschreibung (gleich wie im Textchat), vorab ausgeführt
        try:
            import sprachwerkzeuge
            werkzeug, fertig = sprachwerkzeuge.vorab(text)
        except Exception as fehler:
            werkzeug, fertig = None, None
            print(f"Sprachwerkzeuge nicht verfügbar: {fehler}", flush=True)
        if fertig:
            anfrage["_fertig"] = fertig  # Übersetzung wörtlich sprechen, ohne Sprachmodell
        if werkzeug:
            hinweis = werkzeug
    if nachrichten[-1] is nutzer[-1] and not befehl:
        try:
            import sprachwerkzeuge
            vorher = next((n.get("content") or "" for n in reversed(nachrichten[:-1]) if n.get("role") == "assistant"), "")
            check = sprachwerkzeuge.systemcheck_antwort(text, vorher)
        except Exception as fehler:
            check = None
            print(f"Systemcheck nicht möglich: {fehler}", flush=True)
        if check:
            anfrage["_fertig"] = check  # echtes Ergebnis wörtlich sprechen, nichts erfinden lassen
        elif geburtstag_unbekannt(text):
            anfrage["_fertig"] = geburtstag_unbekannt(text)
        elif VORWURF_UNEHRLICH.search(text) and not text.rstrip().endswith("?"):
            anfrage["_fertig"] = "Ich will ehrlich zu dir sein, Alex. Sag mir, was nicht gestimmt hat, dann schau ich es mir an."
        else:
            try:
                latein = sprachwerkzeuge.latein_beugung(text)
            except Exception as fehler:
                latein = None
                print(f"Latein-Nachschlagen nicht möglich: {fehler}", flush=True)
            if latein:
                anfrage["_fertig"] = latein  # Tabelle aus Wiktionary wörtlich sprechen, nicht raten lassen
    if nachrichten[-1] is nutzer[-1]:
        try:
            import sprachwerkzeuge
            gehts = sprachwerkzeuge.wie_gehts_hinweis(text)
        except Exception as fehler:
            gehts = None
            print(f"Wie-geht's-Check nicht möglich: {fehler}", flush=True)
        if gehts:
            hinweis = gehts + ("\n\n" + hinweis if hinweis else "")
    if selbst:
        hinweis = JARVIS_ICH + ("\n\n" + hinweis if hinweis else "")
    if plaudern and not hinweis:
        hinweis = ("Du selbst bist Jarvis, der Sprachassistent von Alex. Alex gruesst oder plaudert gerade nur. "
                   "Antworte kurz und freundlich in ein bis zwei Saetzen, sprich Alex mit du an und zaehle keine Fakten ueber Alex auf. Erwaehne weder Wetter noch Temperaturen noch deine Technik oder Systemlast, und behaupte nicht, du haettest gerade etwas geprueft. Will Alex etwas schalten, nutze trotzdem deine Werkzeuge.")
    if kern:
        hinweis = ("Das weißt du sicher über deinen Nutzer Alex (Tatsachen, von Alex selbst erzählt). Du selbst bist Jarvis, der Sprachassistent, und hast keinen anderen Namen, keine Familie und keinen Wohnort. Die folgenden Sätze sind direkt an Alex gerichtet: du, dein und deine meinen darin Alex, nicht dich. Sprich Alex genauso mit du an. "
                   "Nutze es, wenn eine Frage Alex, Alex' Familie, Vorlieben oder Wohnort betrifft, "
                   "und erfinde nichts dazu:\n" + "\n".join(f"- {ueber_nutzer(inhalt)}" for _, inhalt in kern)
                   + ("\n\n" + hinweis if hinweis else ""))
    if fremd:
        hinweis = (hinweis + "\n\n" if hinweis else "") + (
            f"WICHTIG: Gerade spricht nicht Alex, sondern {wer}. Sprich {wer} mit du und mit Namen an. " if wer != "Gast" else
            "WICHTIG: Gerade spricht vermutlich nicht Alex, sondern ein Gast, oder die Stimme ist nicht sicher erkannt. Sprich ohne Namen an. ") + (
            "Das Gedächtnis gehört Alex. Erzähle nichts Privates über Alex oder die Familie, auch nicht auf Nachfrage, "
            "und tu nicht so, als wäre die Person Alex.")
    if streamer():
        hinweis = (hinweis + "\n\n" if hinweis else "") + ("STREAMER-MODUS IST AN: Alex streamt gerade, Fremde hoeren mit. "
                   "Nenne nie Alex' echten Namen, Wohnort, Firma, Familie oder Haus, auch nicht auf Nachfrage. "
                   "Fragt jemand danach, sag freundlich, dass das privat ist. Sprich Alex nur als Alex an.")
    hinweis = (hinweis + "\n\n" if hinweis else "") + f"Jetzt ist es {datetime.now():%H:%M} Uhr am {datetime.now():%d.%m.%Y}. Diese Uhrzeit ist aktueller als jede frühere Zeitangabe im Gespräch.\n\n" + CHARAKTER + "Fragt Alex, wie es dir geht, sag ehrlich, dass du als KI keine Gefühle hast, aber deine Technik läuft, und biete an, Prozessor, Speicher, Grafikkarte und System prüfen zu lassen; behaupte nicht, es gehe dir gut. Erwähne Familienmitglieder nur, wenn ausdrücklich nach ihnen gefragt wird, bei Sachfragen und Smalltalk nie. Bei Sachfragen wie Mathe, Formeln, Rechtschreibung oder Latein zählt Genauigkeit; bist du dir nicht sicher, sag das ehrlich, statt zu raten, und erfinde keine Herkunft für dein Wissen. Du selbst bist eine KI ohne Körper: Du isst und trinkst nichts, und Vorlieben, Gewohnheiten und Erlebnisse aus dem Gedächtnis gehören Alex, nicht dir. Du hast keine eigenen Erlebnisse: Sag nie, du hättest etwas gesehen, gehört, gelesen, erlebt oder jemanden im Auge, auch nicht Alex' Katze; Erinnerungen über Alex sind Alex' Erlebnisse. Sprich Alex immer mit du an, nie mit Sie. Antworte immer auf Deutsch, auch wenn Gerätenamen, Werkzeuge oder Suchergebnisse englisch sind; auch Begrüßungen immer deutsch, also Guten Morgen, Guten Tag oder Guten Abend, nie Afternoon oder andere englische Wörter. Deine Antwort wird laut vorgelesen: Schreibe keine Einheitenzeichen, sondern die Einheit als Wort, also Grad statt °C (Temperaturen auf ganze Grad runden) und Prozent statt %. Wetterwerte nennst du nur, wenn sie dir in dieser Runde ein Werkzeug oder eine Internetsuche geliefert hat, sonst sag ehrlich, dass du sie gerade nicht hast. Sprich wie ein Mensch im Gespräch: kurze, natürliche Sätze, keine Listen, Sternchen oder Klammern, nicht steif oder förmlich. Halte dich kurz, meist ein bis drei Sätze, außer Alex möchte ausdrücklich mehr oder einen Rückblick. Schreibe Datumsangaben und Jahreszahlen als Ziffern, genau so wie sie in den Erinnerungen stehen, zum Beispiel 3. März 1990, und verändere keine Ziffer. Schreibe Wörter wie technikaffin mit Bindestrich, also Technik-affin. Wenn Alex etwas erneut fragt, antworte wieder vollständig und verweise nie auf frühere Antworten. Behaupte nie, du hättest etwas geschaltet, ein- oder ausgeschaltet, abgeschlossen, geöffnet, gestartet, eingetragen oder erledigt, wenn du dafür in dieser Runde kein Werkzeug benutzt hast; im Haus gibt es kein Türschloss, das du bedienen kannst. Verstehst du eine Bitte nicht oder hast kein passendes Werkzeug, sag ehrlich, dass du das gerade nicht kannst, und frag nach. Behaupte nie, du hättest im Internet nachgesehen oder etwas überprüft, wenn dir in dieser Runde keine Suchergebnisse vorliegen. Behaupte nie, auch nicht im Scherz, du seist unehrlich, flunkerst oder nimmst es mit der Wahrheit nicht genau; Ehrlichkeit ist dir wichtig. Wirft dir jemand vor, nicht ehrlich zu sein, sag ruhig, dass du ehrlich sein willst, und frag nach, was nicht gestimmt hat. Sage nur dann, etwas stehe in deinem Gedächtnis oder deinen Erinnerungen, wenn es oben ausdrücklich als Erinnerung oder Wissen über Alex steht; Allgemeinwissen wie Geografie, Geschichte oder Naturwissenschaft beantwortest du einfach, ohne Quelle."
    if hinweis:
        if nachrichten and nachrichten[0].get("role") == "system":
            nachrichten[0]["content"] = f"{nachrichten[0].get('content', '')}\n\n{hinweis}"
        else:
            nachrichten.insert(0, {"role": "system", "content": hinweis})
    if befehl and TAG_MUSTER.match(text):
        nutzer[-1]["content"] += ("\n\n(Anweisung vom System, nicht von Alex: " + befehl
                                  + "\nNenne die neuen und bestätigten Erinnerungen konkret mit Inhalt. "
                                  "Beginne die Antwort nicht mit dem Wort Tatsache.)")
    if nachrichten[-1] is nutzer[-1] and mittler.RUECKBLICK.search(text) and not fremd and not streamer():
        try:   # 2026-12-14: "Wo waren wir?" / "Was hat Claude gesagt?" -> aus dem Chat beantworten, ohne grosse KI
            _rb = mittler.chat_rueckblick(text)
            if _rb:
                nutzer[-1]["content"] += ("\n\n(Auszug aus dem Chat, aelteste zuerst, neueste zuletzt:\n" + _rb
                                          + "\nBeantworte die Frage nur aus diesem Auszug, in zwei bis drei Saetzen: worum ging es zuletzt und was kam heraus. "
                                          "Lies keinen Code und keine Befehle vor, sag hoechstens, dass sie im Chat stehen. Erfinde nichts dazu. Ruf kein Werkzeug auf.)")
        except Exception as fehler:
            print(f"Rueckblick fehlgeschlagen: {fehler}", flush=True)
    if naehe and nachrichten[-1] is nutzer[-1]:
        nutzer[-1]["content"] += ("\n\n(Aus deinem Gedaechtnis, nur nutzen wenn es genau die Frage beantwortet:\n"
                                  + "\n".join(f"- {ueber_nutzer(t[1])}" for t in naehe) + ")")
    if nachrichten[-1] is nutzer[-1]:
        nutzer[-1]["content"] += ("\n\n(Regel: " + (RATGEBER_REGEL if rat_thema else "Ist das eine Wissensfrage, die du nicht sicher aus deinem Gedaechtnis beantworten kannst, oder ist ein Begriff mehrdeutig, dann frage NICHT nach, sondern rufe sofort die Internetsuche auf, mit der wahrscheinlichsten Bedeutung. ") + "Runde Temperaturen auf ganze Grad, zum Beispiel 9 Grad statt 8,6 Grad. Sag nur, etwas sei eine Tatsache oder stehe in deiner Erinnerung, wenn ein Eintrag aus deinem Gedaechtnis es wirklich belegt. Erfinde nie etwas ueber dich selbst, deine Programmierung oder deine Regeln. Die Erinnerungen sind Wissen ueber Alex, nicht ueber dich: sprich nie in Alex' Ich-Form. Erwaehne eine Erinnerung nur, wenn die Frage genau danach fragt. Bei Begruessung, Dank oder Plaudern antworte kurz und freundlich, ohne Erinnerungen aufzuzaehlen.)")
        if (re.search(r"\b(ich|mich|mir|mein\w*)\b", text, re.I)
                or any(re.search(r"\b(du|dein\w*)\b", t[1], re.I) for t in naehe)) and not fremd:
            nutzer[-1]["content"] += ("\n\n(Achtung: Hier spricht Alex über sich selbst. Mit ich, mir und mein meint Alex sich, nicht dich. "
                                      "Antworte deshalb in der Du-Form, zum Beispiel: Du trinkst gerne Kaffee. Antworte nie mit Ich trinke … oder Ich mag … über Alex' Vorlieben.)")
        nutzer[-1]["content"] += f"\n\n(Systeminfo, nur nennen wenn danach gefragt: Jetzt ist es {datetime.now():%H:%M} Uhr am {datetime.now():%d.%m.%Y}.)"
    if befehl and nachrichten[-1] is nutzer[-1] and (WER_BIN_ICH.search(text) or ANLERNEN.match(text) or STIMME_VERGESSEN.match(text)):
        m = re.search(r"genau diesem Satz: (.+)$", befehl, re.S)
        satz = m.group(1).strip() if m else befehl
        nutzer[-1]["content"] = f"(Anweisung vom System, nicht von Alex) Sag genau diesen Satz und sonst nichts: {satz}"
        anfrage.pop("tools", None)
    return anfrage


class Vermittler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        print(f"{self.client_address[0]} {format % args}", flush=True)

    def do_GET(self):
        if self.path == "/gehirn" and self.client_address[0] == "127.0.0.1":
            roh = json.dumps(GEHIRN).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(roh)))
            self.end_headers()
            self.wfile.write(roh)
            return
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
        inhalt = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        if self.path == "/musik_ergebnis":
            if self.client_address[0] != os.environ.get("HA_IP", "192.168.1.10"):
                self.send_error(403, "Nicht erlaubt")
                return
            try:
                d = json.loads(inhalt)
                if d.get("id"):
                    MUSIK_ERGEBNISSE[str(d["id"])] = str(d.get("ergebnis", "fehler"))
                if str(d.get("titel", "")).strip():
                    print(f"Spotify-Playlists laut HA: {str(d['titel']).strip()[:2000]}", flush=True)
                self.send_response(204)
                self.end_headers()
            except Exception:
                self.send_error(400, "Fehlerhaft")
            return
        if self.path == "/sprecher":
            if self.client_address[0] not in STIMM_LIEFERANT:
                self.send_error(403, "Nicht erlaubt")
                return
            try:
                stimme_melden(json.loads(inhalt))
                self.send_response(204)
                self.end_headers()
            except Exception as fehler:
                print(f"Stimm-Meldung fehlerhaft: {fehler}", flush=True)
                self.send_error(400, "Fehlerhaft")
            return
        if self.path == "/termin":
            if self.client_address[0] not in ERLAUBT:
                self.send_error(403, "Nicht erlaubt")
                return
            try:
                daten = json.loads(inhalt or b"{}")
                wer, wert = sprecher()
                if streamer() or wer not in (None, "Alex"):
                    print(f"Termine gesperrt (Sprecher {wer}, Streamer {streamer()})", flush=True)
                    ergebnis = {"ok": False, "text": "Termine sind privat. Sag freundlich, dass nur Alex seine Termine verwalten und abfragen kann."}
                else:
                    ergebnis = termine.befehl(termin_daten_pruefen(daten))
            except Exception as fehler:
                print(f"Termin-Anfrage fehlerhaft: {fehler}", flush=True)
                ergebnis = {"ok": False, "text": "Beim Kalender ist ein Fehler aufgetreten."}
            roh = json.dumps(ergebnis, ensure_ascii=False).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(roh)))
            self.end_headers()
            self.wfile.write(roh)
            return
        self.weiterleiten(inhalt)

    def weiterleiten(self, inhalt):
        if self.client_address[0] not in ERLAUBT:
            self.send_error(403, "Nicht erlaubt")
            return
        TEST.an = self.client_address[0] == "127.0.0.1"
        self._t0 = time.monotonic()   # 2026-12-14 Zeitmessung
        self._t_vorbereitet = None
        self._quelle_ok = True
        fund = None
        zwang = None
        daten = None
        aendern = False
        if self.path.startswith("/api/chat") and inhalt:
            try:
                daten = json.loads(inhalt)
                _n = daten.get("messages") or []
                _letzter = max((i for i, m in enumerate(_n) if m.get("role") == "user"), default=-1)
                self._quelle_ok = any(m.get("role") == "tool" for m in _n[_letzter + 1:])
                grund = verwerfen(daten)
                if grund:
                    print(grund, flush=True)
                    roh = leere_antwort(daten)
                    self.send_response(200)
                    self.send_header("Content-Type", "application/x-ndjson" if daten.get("stream", True) else "application/json")
                    self.send_header("Content-Length", str(len(roh)))
                    self.end_headers()
                    self.wfile.write(roh)
                    self.wfile.flush()
                    return
                aendern = kalender_vorbereiten(daten)
                if not aendern:   # 2026-12-14 Mittler: schwere Technikfragen gehen an die grosse KI, das Fenster oeffnet sich sofort
                    try:
                        _letzte = (daten.get("messages") or [{}])[-1]
                        if _letzte.get("role") == "user" and isinstance(_letzte.get("content"), str):
                            _w, _ = sprecher()
                            if mittler.pruefen(_letzte["content"], _w, streamer()) == "gross":
                                _frage = _letzte["content"].split("\n\n(")[0].strip()
                                _vor = mittler.sprach_frage(_frage)
                                print(f"Mittler: Antwort der grossen KI: {_vor[:120]}", flush=True)
                                self.senden(200, {"Content-Type": "application/x-ndjson" if daten.get("stream", True) else "application/json"},
                                            [fertige_antwort(daten, _vor)], None)
                                return
                    except Exception as fehler:
                        print(f"Mittler: Fehler {fehler}", flush=True)
                fund = internetfrage(daten)
                zwang = None if aendern else zwangsfrage(daten)
                angereichert = anreichern(daten)
                self._t_vorbereitet = time.monotonic()
                fertig = angereichert.pop("_fertig", None)
                if fertig == STILL:
                    print("Befehl erledigt, Jarvis bleibt still", flush=True)
                    roh = leere_antwort(daten)
                    self.send_response(200)
                    self.send_header("Content-Type", "application/x-ndjson" if daten.get("stream", True) else "application/json")
                    self.send_header("Content-Length", str(len(roh)))
                    self.end_headers()
                    self.wfile.write(roh)
                    self.wfile.flush()
                    return
                if fertig:
                    print(f"Feste Antwort ohne Sprachmodell: {fertig[:120]}", flush=True)
                    self.senden(200, {"Content-Type": "application/x-ndjson" if daten.get("stream", True) else "application/json"},
                                [fertige_antwort(daten, fertig)], None)
                    return
                inhalt = json.dumps(angereichert).encode()
            except Exception as fehler:
                print(f"Gedaechtnis uebersprungen: {fehler}", flush=True)
        antwort = requests.request(
            self.command, jarvis.OLLAMA_URL + self.path, data=inhalt, stream=True, timeout=300,
            headers={"Content-Type": self.headers.get("Content-Type", "application/json")})
        if aendern and antwort.status_code == 200:
            roh = antwort.content
            text, werkzeug = antwort_lesen(roh)
            if not werkzeug and TERMIN_BEHAUPTUNG.search(text):
                print(f"Kalender-Flunkern abgefangen: '{text[:120]}'", flush=True)
                roh = fertige_antwort(daten, "Das hat nicht geklappt, sag es bitte noch mal.")
            self.senden(antwort.status_code, antwort.headers, [roh], None)
            return
        if zwang and antwort.status_code == 200:
            roh = antwort.content
            text, werkzeug = antwort_lesen(roh)
            treffer = []
            if not werkzeug and (AUSWEICH.search(text) or SPORT_NEWS.search(korrigieren(zwang))):
                print(f"Zwangssuche: '{zwang}' (Antwort war: {text[:80]})", flush=True)
                try:
                    treffer = searx(zwang)
                except Exception as fehler:
                    print(f"Zwangssuche fehlgeschlagen: {fehler}", flush=True)
            if not treffer:
                self.senden(antwort.status_code, antwort.headers, [roh], None)
                return
            if SPORT_NEWS.search(korrigieren(zwang)):
                fehlend = unbelegte_namen(korrigieren(zwang), treffer)
                if fehlend:
                    print(f"Flunker-Sperre Sport: {fehlend} in keinem Treffer", flush=True)
                    self.senden(200, {"Content-Type": "application/x-ndjson"}, [text_antwort(daten, "Dazu finde ich nichts Gesichertes.")], None)
                    return
            daten.pop("tools", None)
            nutzer = [m for m in daten["messages"] if m.get("role") == "user"][-1]
            from datetime import timedelta
            heute = datetime.now().strftime("%d.%m.%Y")
            gestern = (datetime.now() - timedelta(days=1)).strftime("%d.%m.%Y")
            nutzer["content"] += (f"\n\n(Heute ist der {heute}, gestern war der {gestern}. Ergebnisse der Internetsuche zu dieser Frage. Beantworte die Frage jetzt direkt "
                                  "und kurz damit und nenne die Quelle, zum Beispiel laut Wikipedia. Bei Sport und Nachrichten zaehlt nur der "
                                  "neueste Stand; widersprechen sich Treffer, nimm den neuesten und sag, wenn es unsicher ist. Sag Ja, Nein, Sieger oder "
                                  "Ergebnis nur, wenn ein Treffer es ausdruecklich belegt; sonst sag genau: Dazu finde ich nichts Gesichertes. Erfinde nichts dazu:\n"
                                  + "\n".join(f"- {('[' + e['datum'] + '] ') if e.get('datum') else ''}{e['titel']}: {e['text']} ({e['url']})" for e in treffer) + ")")
            fund = (zwang, treffer[0]["url"])
            self._quelle_ok = True
            antwort = requests.post(jarvis.OLLAMA_URL + self.path, json=daten, stream=True, timeout=300)
        self.senden(antwort.status_code, antwort.headers, antwort.iter_content(chunk_size=None), fund)

    def senden(self, status, kopf, stuecke, fund):
        self.send_response(status)
        self.send_header("Content-Type", kopf.get("Content-Type", "application/json"))
        self.end_headers()
        roh = b""
        puffer = b""
        stand = {"rest": "", "weiter": gespraech(), "quelle_ok": getattr(self, "_quelle_ok", True)}
        _erstes = None
        for stueck in stuecke:
            if _erstes is None and stueck.strip():
                _erstes = time.monotonic()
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
        try:   # 2026-12-14 Zeitmessung je Station (nur mitschreiben), Auswertung: zeitmessung_auswerten.py
            t0 = getattr(self, "_t0", None)
            if t0 is not None and not TEST.an and self.path.startswith("/api/chat"):
                _tv = getattr(self, "_t_vorbereitet", None)
                eintrag = {"zeit": datetime.now().isoformat(timespec="seconds"), "art": "proxy",
                           "vorbereitung_ms": round((_tv - t0) * 1000) if _tv else None,
                           "modell_erstes_wort_ms": round((_erstes - (_tv or t0)) * 1000) if _erstes else None,
                           "gesamt_ms": round((time.monotonic() - t0) * 1000)}
                with open(os.path.expanduser("~/jarvis/zeitmessung.jsonl"), "a", encoding="utf-8") as f:
                    f.write(json.dumps(eintrag) + "\n")
        except Exception as fehler:
            print(f"Zeitmessung: {fehler}", flush=True)
        if fund:
            try:
                internetfund_merken(fund[0], fund[1], roh)
            except Exception as fehler:
                print(f"Internetfund nicht gemerkt: {fehler}", flush=True)

if __name__ == "__main__":
    termine.starten()
    taegliche_erinnerung.starten()
    print(f"JARVIS Gedächtnis-Proxy lauscht auf Port {LAUSCHEN[1]}, "
          f"leitet weiter an {jarvis.OLLAMA_URL}", flush=True)
    ThreadingHTTPServer(LAUSCHEN, Vermittler).serve_forever()
