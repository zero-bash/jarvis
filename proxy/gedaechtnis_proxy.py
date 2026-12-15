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
import freie_termine   # 13.12.2026 Alex: "Freie Termin-Erkennung ja"
import taegliche_erinnerung
import mittler

LAUSCHEN = ("0.0.0.0", 11435)
HEIMATORT = os.environ.get("HEIMATORT", "") or "den Heimatort aus Home Assistant"   # fuer Wetterfragen ohne Ort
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
# 15.12.2026: Exit beendet das Gespraech wie Tschuess, aber nur als ganzer Satz (nicht in "Was heisst Exit?")
GESPRAECH_ENDE = re.compile(r"^\W*(?:(?:hey|ok(?:ay)?|danke)\W+)?(?:(?:ja?r?vis)\W+)?(?:e(?:x|xz|xs|ks|cks|gs|ggs)it|(?:jetzt\s+|dann\s+)?zi(?:sch|tsch)e?\s*(?:jetzt\s+|mal\s+)?ab)\W*(?:bitte|danke|jarvis)?\W*$|\b(?:(?:dann\s+)?das\s+w(?:a|ä|ae)r(?:'?s|\s+es)(?:\s+dann)?|dann\s+w(?:a|ä|ae)r'?s\s+das|dass\s+es\s+das\s+w(?:a|ä|ae)r|ruhe\s*modus|gute\s+nacht|gespr\w+ch\w*\W*modus\W*aus|schluss\s+f(?:ü|ue)r\s+heute|tsch(?:ü|ue)ss|bis\s+(?:dann|sp(?:ä|ae)ter|morgen)|danke\W*das\s+reicht|ich\s+bin\s+fertig)\W*(?:bitte|jarvis)?\W*$", re.I)
GESPRAECH_MINUTEN = 5


def gespraech():
    try:
        with jarvis.verbinden() as db:
            z = db.execute("SELECT wert, datum > now() - make_interval(mins => %s) FROM einstellungen WHERE name = 'gespraech_modus'", (GESPRAECH_MINUTEN,)).fetchone()
        return bool(z and z[0] == "an" and z[1])
    except Exception as fehler:
        print(f"Gespraechsmodus nicht lesbar: {fehler}", flush=True)
        return False


def gespraech_setzen(wert, leise=False):
    with jarvis.verbinden() as db:
        if db.execute("UPDATE einstellungen SET wert = %s, datum = now() WHERE name = 'gespraech_modus'", (wert,)).rowcount == 0:
            db.execute("INSERT INTO einstellungen (name, wert, datum) VALUES ('gespraech_modus', %s, now())", (wert,))
    if not leise:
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
            or ZEITKRITISCH.search(frage) or SPORT_NEWS.search(frage) or WETTER_FRAGE.search(frage):  # Sport/Nachrichten/Wetter veralten sofort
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
FRAGE_ANFANG = re.compile(ANREDE + r"(kannst|k\w+nntest|hast|bist|ist|sind|gibt|wei\w*t|sag|nenn|erz\w+hle?|erkl\w+re?|such|finde?|schalte?|mach|spiel|stell|zeig|wiederhol|vergleich|rechne)\b", re.I)
SCHALT_ENDE = re.compile(r"\b(an|aus|ein|lauter|leiser|pause|weiter|stopp)\W*$", re.I)


SMALLTALK = re.compile(r"\bwie geht'?s\b|\bwie geht es (dir|euch)\b|\bwie l\w+uft'?s\b|\balles (gut|klar)\b|\bbist du (noch )?(da|wach|bereit|online)\b|\bh\w+rst du mich\b|^\W*(hallo|hi|moin|servus|guten (morgen|tag|abend))\W*(jarvis|javis)?\W*$", re.I)
PERSON_INFO = re.compile(r"\b(?:(?:sag|erz(?:ä|ae)hl)\w*\s+(?:mir\s+|uns\s+)?(?:(?:et)?was|mehr|alles)\s+(?:über|ueber|von)|(?:et)?was\s+(?:über|ueber)\s+.+\s+(?:erfahren|wissen|h(?:ö|oe)ren)|was\s+wei(?:ß|ss)t\s+du\s+(?:über|ueber|von)|was\s+h(?:ä|ae)ltst\s+du\s+von)\b", re.I)   # 14.12.2026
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


# Nachbesserung 13.12.2026 (Alex): WOERTER IN GROSSBUCHSTABEN normal schreiben, ausser bekannte Abkuerzungen
ABKUERZUNGEN = {"HA", "PC", "WM", "EM", "PDC", "BDO", "WDF", "TV", "KI", "AI", "USB", "NAS", "LED", "DB", "SMS", "PIN", "IP", "DNS",
                "USA", "UK", "EU", "ARD", "ZDF", "RTL", "NDR", "WDR", "SWR", "MDR", "BBC", "CPU", "GPU", "RAM", "SSD", "HDD", "PDF", "MCP",
                "WLAN", "LAN", "VPN", "HDMI", "DVD", "CD", "GPS", "ADAC", "NATO", "UNO", "FC", "BVB", "HSV", "DFB", "FIFA", "UEFA", "OK", "TÜV", "ICE", "DB"}
GROSS_WORT = re.compile(r"\b[A-ZÄÖÜ]{3,}\b")


# 15.12.2026 Alex ("Gta 6" statt "GTA 6"): drei Grossbuchstaben oder gar kein Vokal = Abkuerzung, bleibt stehen. Ausnahme: echte kurze Woerter
KURZE_WOERTER = set("DER DIE DAS DEN DEM DES UND IST WAR HAT BIN MIT VON VOR FÜR AUF AUS BEI BIS ZUM ZUR EIN NUR NOCH WIE WAS WER WEN WEM "
                    "ICH SIE WIR IHR IHN IHM UNS MIR DIR DICH MAN ALS WEG NIE NEU ALT GUT ROT TAG TOR TOD RAT RUF ZUG WEIL ORT ART ODER ABER ALL "
                    "TOP HOT NEW THE AND FOR NOT YOU OFF OUT ONE TWO BIG RED MAX TIM TOM JAN BEN LEO KIM PIA EVA INA UTE UWE IDA".split())


def ist_abkuerzung(wort):
    return wort in ABKUERZUNGEN or not re.search("[AEIOUYÄÖÜ]", wort) or (len(wort) == 3 and wort not in KURZE_WOERTER)


def gross_normal(text):
    return GROSS_WORT.sub(lambda m: m[0] if ist_abkuerzung(m[0]) else m[0].capitalize(), text)


# 15.12.2026 Alex: Termin mit vollem Datum vor heute -> Vergangenheit ("erscheint am 19. November 2026" im Dezember)
VERGANGEN = {"erscheint": "erschien", "startet": "startete", "beginnt": "begann", "findet": "fand", "kommt": "kam", "endet": "endete",
             "öffnet": "öffnete", "soll": "sollte"}
VERGANGEN_SATZ = re.compile(r"\b(" + "|".join(VERGANGEN) + r")\b((?:\s+[\wäöüÄÖÜß-]+){0,3}?\s+am\s+(?:\w+tag,?\s+(?:dem\s+|den\s+)?)?)"
                            r"([0-3]?\d)\.\s*(" + "|".join(MONATE) + r"|[01]?\d\.)\s*(20\d\d)\b")


def vergangenes(text):
    def ersatz(m):
        monat = MONATE.index(m[4]) + 1 if m[4] in MONATE else int(m[4].rstrip("."))
        try:
            vorbei = datetime(int(m[5]), monat, int(m[3])).date() < datetime.now().date()
        except ValueError:
            return m[0]
        return VERGANGEN[m[1]] + m[0][len(m[1]):] if vorbei else m[0]
    return VERGANGEN_SATZ.sub(ersatz, text)


def aussprechen(text, vorher=""):
    text = EMOJI.sub("", text)
    text = gross_normal(text)
    text = formulierungen_anwenden(text)
    text = vergangenes(text)
    text = zahlen_sprechen(text, vorher)
    text = UHRZEIT.sub(lambda m: f"{int(m[1])} Uhr" + ("" if m[2] == "00" else f" {int(m[2])}"), text)
    for muster, sprich in aussprache_liste():
        text = muster.sub(lambda _: sprich, text)
    return text


QUELLE_ERFUNDEN = re.compile(r"[ \t]*\**\(\s*\**\s*Quellen?\s*:[^)\n]*\)\**|[ \t]*\**Quellen?\s*:[^\n]*", re.I)


SATZ_DEUTUNG = re.compile(r"\b(?:bedeutet|zeigt)\b[^.!?]{0,40}\bf(?:ü|ue)r\s+dich\b|\bzeigt,?\s+(?:dass|wie)\s+(?:du|dir|dich|dein\w*)\b|\b(?:das|dies)\s+zeigt,?\s+(?:dass|wie)\b", re.I)


def satz_woerter(satz):
    return re.findall(r"[a-zäöüß0-9]+", satz.lower())


def saetze_pruefen(teil, stand):
    """Erzaehlen reparieren 13.12.2026: fast gleiche Saetze nur einmal, keine angehaengten Lebensweisheiten."""
    import difflib
    if not teil.strip():
        return teil
    raus = []
    for satz in re.findall(r"[^.!?]*[.!?]+[\s]*|[^.!?]+$", teil):
        w = satz_woerter(satz)
        if len(w) >= 4:
            if any(difflib.SequenceMatcher(None, alt, w).ratio() >= 0.75
                   or (len(w) >= 6 and len(alt) >= 6 and len(set(alt) & set(w)) >= 0.8 * min(len(set(alt)), len(set(w))))
                   for alt in stand.setdefault("saetze", [])):
                print(f"Satz doppelt, weggelassen: {satz.strip()[:100]}", flush=True)
                continue
            if SATZ_DEUTUNG.search(satz):
                print(f"Deutung weggelassen: {satz.strip()[:100]}", flush=True)
                continue
            stand["saetze"].append(w)
        raus.append(satz)
    return "".join(raus)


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
    if not d.get("done"):
        # 15.12.2026: "am 19. November" ist kein Satzende
        ende = max(max((p.start() for p in re.finditer(r"(?<!\b\d)(?<!\b\d\d)\. ", teil)), default=-1), teil.rfind("! "), teil.rfind("? "), teil.rfind(".\n"))
        if ende >= 0:
            teil, stand["rest"] = teil[:ende + 2], teil[ende + 2:] + stand["rest"]
        else:
            teil, stand["rest"] = "", teil + stand["rest"]
    teil = saetze_pruefen(teil, stand)
    if not stand.get("quelle_ok", True):
        neu = QUELLE_ERFUNDEN.sub("", teil)
        if neu != teil:
            print(f"Erfundene Quellenangabe entfernt: {teil.strip()[:120]}", flush=True)
            teil = neu
    m["content"] = aussprechen(teil, stand.get("text", "")[-20:])
    stand["text"] = stand.get("text", "") + m["content"]
    if d.get("done") and stand.get("weiter") and stand.get("text", "").strip() and not stand["text"].rstrip().endswith("?") and not NICHTS_GEFUNDEN.search(stand["text"]):
        m["content"] += " ?"
        stand["text"] += " ?"
    if d.get("done") and stand["text"].strip():
        print(f"Antwort: {stand['text'].strip()}", flush=True)
        verlauf_antwort(stand['text'].strip().rstrip(" ?"))
        stand["text"] = ""
        stand["saetze"] = []
    return json.dumps(d, ensure_ascii=False).encode()


KOMPLIMENT = re.compile(r"\bich\s+sehe\s+(?:gerade\s+|grad\s+|jetzt\s+)?,?\s*wie\s+du\b|\bfinde\s+ich\s+(?:\w+\s+){0,2}(?:wunder)?(?:sch(?:ö|oe)n|toll|klasse|super|genial|faszinierend|spannend|cool|stark|gut)\w*"
                        r"|\b(?:toll|super|klasse|gut|prima|stark|sch(?:ö|oe)n)\s+gemacht\b|\bdu\s+bist\s+(?:echt\s+|wirklich\s+|so\s+)?(?:toll|super|klasse|gro(?:ß|ss)artig|genial|lieb|klug|schlau|ein\s+schatz)\b"
                        r"|\b(?:wie\s+)?sch(?:ö|oe)n,?\s+(?:dich|euch)\s+zu\s+(?:sehen|h(?:ö|oe)ren)\b", re.I)
# Glaubens-Erinnerungen nur, wenn die Frage selbst den Glauben anspricht oder eine Geschichte/Person erfragt (13.12.2026, Alex)
GLAUBE_WORT = re.compile(r"\b(?:gott\w*|g(?:ö|oe)tt\w*|jesus|jesu|christ\w*|glaub\w*|bibel|kirche\w*|gebet\w*|beten|bete|offenbarung|religi\w*|teufel|engel|himmel)\b", re.I)


def glaube_ok(text):
    return bool(GLAUBE_WORT.search(text) or ERZAEHL_FRAGE.search(text) or NAMENS_FRAGE.match(text))


def plaudern_pruefen(text):
    if SPORT_NEWS.search(text) or re.search(r"\baktuell\w*", text, re.I):
        return False  # Sport-Suche-Reparatur 12.12.2026: kurze Sportfragen sind keine Plauderei
    if SMALLTALK.search(text):
        return True
    if "?" not in text and KOMPLIMENT.search(text):
        return True  # Plaudern verbessern 13.12.2026 (Alex): Komplimente/Bemerkungen an Jarvis ohne Erinnerungen
    return "?" not in text and not FRAGE_WORT.search(text) and not FRAGE_ANFANG.match(text) and not SCHALT_ENDE.search(text) and not MERK_MUSTER.match(text)


PRIVAT = re.compile(r"\b(ich|mich|mir|mein\w*|wir|uns\w*|alex\w*|max\w*|sam\w*|muster\w*)\b", re.I)


# Privatschutz 12.12.2026 (Alex): Namen aus Alex' privatem Umfeld gehen nie ins Internet
PRIVAT_NAMEN = re.compile(r"\b(?:" + (os.environ.get("PRIVAT_NAMEN", "") or r"max\w*|sam\w*|kim\w*|muster\w*") + r")\b", re.I)   # eigene Namen mit | getrennt in .env


NACHFRAGE_PRONOMEN = re.compile(r"\b(?:ihn|ihm|er|sie|ihr)\b", re.I)
PERSON_WORT = re.compile(r"(?<![.!?]\s)(?<!^)\b([A-ZÄÖÜ][a-zäöüß]{2,})\b")
KEINE_PERSON = {"Jarvis", "Javis", "Erinnerung", "Erinnerungen", "Gedächtnis", "Internet", "Musik", "Licht", "Darts", "Spiel", "Frage", "Heute", "Morgen"}


_ROLLEN_NAMEN = {"James Bond", "Harry Potter", "Bruce Wayne", "Peter Parker", "Luke Skywalker", "Indiana Jones", "Sherlock Holmes"}   # Filmfiguren, keine Personen
# 14.12.2026: "Werkzeug Internetsuche" ist kein Name -> Systemwoerter und typische Hauptwort-Endungen ausschliessen
_KEIN_NAME = re.compile(r"^(?:Werkzeug\w*|Internet\w*|Erinnerung\w*|Frage\w*|Antwort\w*|Information\w*|Quelle\w*|Ged(?:ä|ae)chtnis\w*|Suche|Wikipedia|Film\w*|Serie\w*|Regie|Hauptrolle|Rolle)$"
                       r"|(?:ung|heit|keit|suche|zeug|schaft|tion|ismus|t(?:ä|ae)t)$")
_KEIN_VORNAME = {"Die", "Der", "Das", "Den", "Dem", "Des", "Ein", "Eine", "Einen", "Diese", "Dieser", "Heute", "Morgen", "Zuletzt", "Danach", "Er", "Sie", "Es", "Du", "Ich", "Wir"}


def letzte_frage_davor(text=""):
    """15.12.2026 (Alex): die Frage davor, damit 'sie/er' auch Tiere und Dinge meinen kann."""
    for v in reversed(VERLAUF):
        if time.time() - v["zeit"] > 300 or v.get("wer") != "Alex":
            return None
        f = (v.get("frage") or "").strip()
        if f and f != text.strip():
            return f if len(f.split()) >= 3 else None
    return None


def letzte_person():
    jetzt = time.time()
    for v in reversed(VERLAUF):
        if jetzt - v["zeit"] > 300 or v.get("wer") != "Alex":
            continue
        # 14.12.2026: zuerst der letzte volle Name aus der letzten Antwort ("Robert Pattinson" statt "Bond")
        paare = [f"{a} {b}" for a, b in re.findall(r"\b([A-ZÄÖÜ][a-zäöüß]+)\s+([A-ZÄÖÜ][a-zäöüß]+(?:-[A-ZÄÖÜ][a-zäöüß]+)?)\b", v.get("antwort", ""))
                 if a not in _KEIN_VORNAME and f"{a} {b}" not in _ROLLEN_NAMEN and not PRIVAT_NAMEN.search(f"{a} {b}")
                 and not _KEIN_NAME.search(a) and not _KEIN_NAME.search(b)]
        if paare:
            # 14.12.2026: wer bei "spielt/Rolle/Darsteller" steht, sonst der zuerst genannte (meist das Thema), nicht der letzte
            antwort = v.get("antwort", "")
            stellen = [m.start() for m in re.finditer(r"spiel|rolle|darsteller|schauspiel|s(?:ä|ae)nger", antwort, re.I)]
            if stellen:   # der Name, der am naechsten an "gespielt/Rolle/..." steht
                def abstand(p):
                    i = antwort.find(p)
                    return min(min(abs(st - i), abs(st - (i + len(p)))) for st in stellen)
                bester = min(paare, key=abstand)
                if abstand(bester) <= 40:
                    return bester
            return paare[0]
        frage = gross_normal(v["frage"])
        m = PRIVAT_NAMEN.findall(frage)
        if m:
            return m[-1].capitalize()
        kand = [w for w in PERSON_WORT.findall(frage) if w not in KEINE_PERSON]
        if kand:
            return kand[-1]
    return None


def zwangsfrage(anfrage):
    n = anfrage.get("messages") or []
    if not n or n[-1].get("role") != "user" or not isinstance(n[-1].get("content"), str):
        return None
    text = re.sub(r"^\s*(hey\s+)?(jarvis|javis)\s*[,!.]?\s*", "", n[-1]["content"].strip(), flags=re.I)
    if (len(text.split()) < 3 and not SPORT_NEWS.search(korrigieren(text))) or PRIVAT.search(text) or MERK_MUSTER.match(text):
        return None
    if SELBST.search(text) and not NUTZER_WORT.search(text):
        return None
    if PRIVAT_NAMEN.search(text):
        print(f"Privatschutz: keine Websuche wegen privatem Namen: '{text[:60]}'", flush=True)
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


# Labertasche-Reparatur (12.12.2026): Wetter nie aus dem Gedaechtnis, immer frisch
WETTER_FRAGE = re.compile(r"\b(?:wetter\w*|regnet|regen\w*|schneit|schnee|temperatur\w*|vorhersage|gewitter|frost|glatteis|sonnig|bew(?:ö|oe)lkt)\b", re.I)
ZEITKRITISCH = re.compile(r"\b(?:wm|em|weltmeisterschaft|europameisterschaft|bundesliga|liga|pokal|turnier|spiel\w*|ergebnis\w*|"
                          r"gewonnen|verloren|gewinnt|sieger|tabelle|darts|fu(?:ß|ss)ball|formel\s*1|tor\w*|punkte|"
                          r"nachrichten|news|aktuell\w*|gestern|noch\s+dabei|ausgeschieden|raus|finale|halbfinale|runde)\b", re.I)


_SPORT_NEWS = re.compile(r"\b(?:wm|em|weltmeisterschaft|europameisterschaft|bundesliga|champions\s+league|dart|darts\w*|fu(?:ß|ss)ball\w*|"
                        r"formel\s*1|turnier\w*|ergebnis\w*|gewonnen|gewinnt|sieger|tabelle\w*|nachrichten|news|noch\s+dabei|ausgeschieden|gespielt|verloren|spielstand|partie|match\w*|littler|humphries|van\s+gerwen|clemens|pietreczko|ally\s+pally|ali[\s-]?pali|alexandra\s+palace)\b", re.I)
FILM_KONTEXT = re.compile(r"\b(?:film\w*|serie\w*|schauspiel\w*|rolle\w*|hauptrolle|kino\w*|darsteller\w*|regie\w*|bond|batman|movie|album\w*|song\w*|band|lied\w*|theater)\b", re.I)


class _SportFrage:
    """14.12.2026: 'Was hat Robert Pattinson noch gespielt?' ist keine Sportfrage. 'gespielt' allein zaehlt nicht,
    wenn die Frage oder die letzte Antwort von Film, Musik oder Schauspiel handelt."""
    def search(self, text):
        m = _SPORT_NEWS.search(text)
        if not m:
            return None
        if all(t.group(0).lower() in ("gespielt", "partie", "match", "verloren", "gewonnen") for t in _SPORT_NEWS.finditer(text)):
            letzte = next((v["antwort"] for v in reversed(VERLAUF) if v.get("antwort") and time.time() - v.get("antwort_zeit", 0) < 600), "")
            if FILM_KONTEXT.search(text) or FILM_KONTEXT.search(letzte):
                return None
        return m


SPORT_NEWS = _SportFrage()


def namen_angleichen(daten):
    """14.12.2026: Whisper hoert 'Patterson', die letzte Antwort sagte 'Pattinson' -> Namen aus der letzten Antwort uebernehmen."""
    import difflib
    try:
        letzte = next((v["antwort"] for v in reversed(VERLAUF) if v.get("antwort") and time.time() - v.get("antwort_zeit", 0) < 600), "")
        namen = set(re.findall(r"\b[A-ZÄÖÜ][a-zäöüß]{3,}\b", letzte))
        m = [x for x in daten.get("messages", []) if x.get("role") == "user"]
        if not m or not namen or not isinstance(m[-1].get("content"), str):
            return
        text = m[-1]["content"]
        for wort in set(re.findall(r"\b[A-ZÄÖÜ][a-zäöüß]{3,}\b", text)):
            if wort in namen:
                continue
            nah = difflib.get_close_matches(wort, namen, n=1, cutoff=0.75)
            if nah and wort[0] == nah[0][0]:
                text = re.sub(r"\b" + re.escape(wort) + r"\b", nah[0], text)
                print(f"Name angeglichen: {wort} -> {nah[0]}", flush=True)
        m[-1]["content"] = text
    except Exception as fehler:
        print(f"Namen angleichen: {fehler}", flush=True)


SUCH_PUFFER = {}
# 13.12.2026 Alex "Sport-Uhrzeit verbessern ja": Fragen nach dem Beginn loesen immer eine Suche aus
BEGINN_FRAGE = re.compile(r"\b(?:wann\s+(?:geht|gehts|fängt|faengt|fangen|beginnt|beginnen|startet|starten)\b|ab\s+wann\b|um\s+wie\s*viel\s+uhr\s+(?:geht|fängt|faengt|beginnt|startet))", re.I)


def searx(frage):
    if not WEB_AN:
        print("Websuche gesperrt (Testphase)", flush=True)
        return []
    schluessel = frage.strip().lower()
    alt = None if BEGINN_FRAGE.search(frage) else SUCH_PUFFER.get(schluessel)  # 13.12.2026: Beginn-Fragen immer frisch
    if alt and time.time() - alt[0] < 600:
        print("Suche: Treffer aus dem 10-Minuten-Puffer", flush=True)
        return alt[1]
    ergebnis = searx_frisch(frage)
    if ergebnis:
        SUCH_PUFFER[schluessel] = (time.time(), ergebnis)
    return ergebnis


def searx_frisch(frage):
    from datetime import timedelta
    frage = korrigieren(frage)
    frage = re.sub(r"\bali[\s-]?pali\b", "Ally Pally Darts-WM", frage, flags=re.I)  # Whisper-Verhoerer
    if not re.search(r"darts", frage, re.I) and re.search(r"\b(?:littler|taylor|cross|gerwen|humphries|price|wright|anderson|van\s+barneveld|ally\s+pally)\b", frage, re.I):
        frage = re.sub(r"\b(?:wm|weltmeisterschaft)\b", "Darts-WM", frage, flags=re.I)  # Darts-Namen: WM meint die Darts-WM
        if not re.search(r"darts", frage, re.I):
            frage += " Darts"
    if ZEITKRITISCH.search(frage):
        tag = datetime.now() - timedelta(days=1) if re.search(r"\bgestern\b", frage, re.I) else datetime.now()
        monate = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November", "Dezember"]
        frage = re.sub(r"\b(?:gestern|heute)\b", "", frage, flags=re.I) + f" {tag.day}. {monate[tag.month-1]} {tag.year}"
    if BEGINN_FRAGE.search(frage) and SPORT_NEWS.search(frage):
        frage = re.sub(r"\bdart\b", "Darts", frage, flags=re.I) + " Spielplan Uhrzeit"  # 13.12.2026: Seiten mit Anwurfzeiten nach oben
        print(f"Sport-Uhrzeit: Suche {frage}", flush=True)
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
            taylor = requests.get(SEARX, params={**params, "q": f"Phil Taylor Darts-WM {datetime.now().year + 1} Teilnahme", "time_range": "month"}, timeout=10).json().get("results", [])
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


# Schnelles Tschuess 13.12.2026 (Alex: "Schnelles Tschuess ja"): Abschied ohne Sprachmodell, kurze feste Saetze ohne Rueckfrage
ABSCHIED_HINWEIS = "Der Gespraechsmodus ist jetzt aus. Antworte nur mit diesen drei Worten: Okay, bis dann."
ABSCHIED_SAETZE = ["Okay, bis dann.", "Bis dann.", "Bis später."]


def abschied_satz(text):
    import random
    if re.search(r"gute\s+nacht", text, re.I):
        return "Gute Nacht."
    if re.search(r"\bzi(?:sch|tsch)e?\s*(?:\w+\s+)?ab\b", text, re.I):
        return "Bin schon weg."
    return random.choice(ABSCHIED_SAETZE)


# Notbremse Zuhoeren nach Begruessung 13.12.2026 (Alex: "Zuhoeren nach Begruessung ja"):
# Hat das Mikro Jarvis' eigene Begruessung mitgeschrieben, wird sie vorne abgeschnitten.
GRUSS_ECHO = re.compile(r"^\W*(?:ich\s+)?bin\s+da\b[\s,.!?:;-]*", re.I)


def gruss_abschneiden(daten):
    try:
        nachrichten = daten.get("messages") or []
        if not nachrichten or nachrichten[-1].get("role") != "user" or not isinstance(nachrichten[-1].get("content"), str):
            return
        alt = nachrichten[-1]["content"]
        rest = GRUSS_ECHO.sub("", alt, count=1).strip()
        if rest and rest != alt.strip():
            nachrichten[-1]["content"] = rest
            print(f"Begruessung abgeschnitten: '{alt.strip()}' -> '{rest}'", flush=True)
    except Exception as fehler:
        print(f"Begruessung abschneiden fehlgeschlagen: {fehler}", flush=True)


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
        return ABSCHIED_HINWEIS  # Schnelles Tschuess 13.12.2026 (Alex): feste Antwort, ohne Sprachmodell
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
SENSIBEL = re.compile(r"alkohol|suchtkrank|süchtig|entzug|krebs|diagnose|\bkrank\b|krankheit|krankenhaus|erkrank|tablette|medikament|therapie|klinik|blutdruck|gesundheit|psych", re.I)   # um eigene Themen ergaenzen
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


SCHALT_WEBHOOK = os.environ.get("SCHALT_WEBHOOK", "")
# Nur die festen Lichtsaetze (12.12.2026): landen sie im Gespraechsmodus hier, gehen sie an HA weiter, Antwort still
_LICHT_DING = (r"licht|lichter|stream[\s-]?licht|streaming[\s-]?licht|stream[\s-]?light|streamlichter|"
               r"k(?:ü|ue)che|k(?:ü|ue)chenlampe|k(?:ü|ue)chenlicht|deckenlampe|decken\s+lampe|deckenlicht|"
               r"beleuchtung|key\s?lights|"
               r"paper|pepper|paper[\s-]?server|minecraft\s+paper")   # Minecraft 12.12.2026; Vanilla 14.12. entfernt (bleibt aus)
SCHALTSATZ = re.compile(
    r"^\W*(?:hey\s+)?(?:ja?r?vis\W*)?(?:bitte\s+)?(?:"
    r"(?:(?:schalte?|mach|mache)\s+)?(?:(?:das|die|den)\s+)?(?:" + _LICHT_DING + r")\s+(?:bitte\s+)?(?:an|ein|aus)"
    r"|(?:(?:schalte?|mach|mache|stell|stelle|setz|setze)\s+)?(?:(?:das|die|den)\s+)?(?:(?:linke[sn]?|rechte[sn]?)\s+(?:licht|keylight|key\s+light|kielicht|lampe)|(?:licht|keylight|key\s+light|kielicht|lampe)\s+(?:links|rechts))\s+(?:bitte\s+)?(?:an|ein|aus|(?:auf\s+)?\d+\s*(?:prozent|%)?)"   # Key Lights einzeln 13.12.2026
    r"|(?:(?:stell|stelle|setz|setze|mach|schalte|dimme)\s+)?(?:die\s+)?(?:beleuchtung|key\s?lights|lichter)\s+(?:auf\s+)?\d+\s*(?:prozent|%)?"
    r"|(?:das\s+)?licht\s+(?:f(?:ü|ue)r|zum)\s+streaming\s+(?:aktivieren|an|ein|einschalten)"
    r"|(?:das\s+)?streaming\s+(?:aktivieren|starten|an|ein|beenden|deaktivieren|aus)"
    r"|(?:aktiviere|starte|beende|deaktiviere)\s+(?:das\s+)?streaming"
    r"|(?:(?:mach|mache)\s+)?(?:(?:die|das)\s+)?(?:(?:musik|spotify)\s+)?(?:etwas\s+|ein\s+bisschen\s+|noch\s+)?(?:lauter|leiser)(?:\s+machen)?"
    r")\W*(?:bitte)?\W*$", re.I)


# Kalenderfrage mit festem Datum oder Monat (12.12.2026): Liste woertlich sprechen, kein Sprachmodell, keine Internetsuche
KALENDER_DATUM = re.compile(r"\b\d{1,2}\.\s*(?:\d{1,2}\.|januar|februar|m(?:ä|ae)rz|april|mai|juni|juli|august|september|oktober|november|dezember)"
                            r"|\b(?:im|f(?:ü|ue)r\s+den)\s+(?:januar|februar|m(?:ä|ae)rz|april|mai|juni|juli|august|september|oktober|november|dezember)\b", re.I)
KALENDER_WAS = re.compile(r"\b(?:was\s+(?:steht|liegt|ist|gibt\s+es|hab\w*\s+ich)|hab\w*\s+ich\b.*\b(?:vor|was|termin\w*|frei)|termin\w*|kalender|ansteht|anliegt|eingetragen|drin)\b", re.I)


KALENDER_FEST = {"text": None, "antwort": None}   # von kalender_vorbereiten gesetzt, in anreichern gesprochen


def kalender_fest(text):
    if not text or not KALENDER_DATUM.search(text) or not KALENDER_WAS.search(text) or termin_aendern(text):
        return None
    wer, wert = sprecher()
    if streamer() or wer not in (None, "Alex"):
        return None   # Termine sind privat: dann wie bisher ablehnen lassen
    z = termine.zeitraum_aus_satz(text)
    if z in ("heute", "morgen", "uebermorgen", "woche", "naechste woche") or z in termine.WOCHENTAGE:
        return None
    try:
        return termine.liste(z)["text"]
    except Exception as fehler:
        print(f"Kalender fest fehlgeschlagen: {fehler}", flush=True)
        return None


# Uhrzeit hier und in anderen Orten (12.12.2026): deterministisch per zoneinfo, nicht im Sprachmodell
from zoneinfo import ZoneInfo
ZEITZONEN = {
    "hier": "Europe/Berlin", "bei uns": "Europe/Berlin", "zuhause": "Europe/Berlin", "zu hause": "Europe/Berlin",
    "deutschland": "Europe/Berlin", "berlin": "Europe/Berlin", "dortmund": "Europe/Berlin",
    "tokio": "Asia/Tokyo", "tokyo": "Asia/Tokyo", "japan": "Asia/Tokyo", "osaka": "Asia/Tokyo",
    "new york": "America/New_York", "washington": "America/New_York", "miami": "America/New_York", "florida": "America/New_York",
    "chicago": "America/Chicago", "texas": "America/Chicago", "los angeles": "America/Los_Angeles",
    "san francisco": "America/Los_Angeles", "kalifornien": "America/Los_Angeles", "las vegas": "America/Los_Angeles",
    "hawaii": "Pacific/Honolulu", "mexiko": "America/Mexico_City", "rio": "America/Sao_Paulo", "brasilien": "America/Sao_Paulo",
    "london": "Europe/London", "england": "Europe/London", "irland": "Europe/Dublin", "portugal": "Europe/Lisbon", "lissabon": "Europe/Lisbon",
    "paris": "Europe/Paris", "frankreich": "Europe/Paris", "rom": "Europe/Rome", "italien": "Europe/Rome",
    "spanien": "Europe/Madrid", "mallorca": "Europe/Madrid", "madrid": "Europe/Madrid", "wien": "Europe/Vienna", "österreich": "Europe/Vienna",
    "griechenland": "Europe/Athens", "athen": "Europe/Athens", "istanbul": "Europe/Istanbul", "türkei": "Europe/Istanbul",
    "moskau": "Europe/Moscow", "dubai": "Asia/Dubai", "kairo": "Africa/Cairo", "ägypten": "Africa/Cairo",
    "indien": "Asia/Kolkata", "thailand": "Asia/Bangkok", "bangkok": "Asia/Bangkok", "singapur": "Asia/Singapore",
    "peking": "Asia/Shanghai", "china": "Asia/Shanghai", "shanghai": "Asia/Shanghai", "hongkong": "Asia/Hong_Kong",
    "seoul": "Asia/Seoul", "südkorea": "Asia/Seoul", "korea": "Asia/Seoul",
    "sydney": "Australia/Sydney", "melbourne": "Australia/Melbourne", "neuseeland": "Pacific/Auckland",
}
ZEIT_FRAGE = re.compile(
    r"^\W*(?:hey\s+)?(?:ja?r?vis\W*)?(?:sag\s+mal\W*|wei(?:ß|ss)t\s+du\W*|kannst\s+du\s+mir\s+sagen\W*)?"
    r"(?:wie\s+sp(?:ä|ae)t\s+ist\s+es|wie\s*viel\s+uhr\s+ist\s+es|welche\s+uhrzeit\s+(?:ist\s+es|haben\s+wir))"
    r"(?:\s+(?:jetzt|gerade|grade|eigentlich|denn))*"
    r"(?:\s+(?:in|im|auf|bei|für|fuer)\s+(?P<ort>[^?.!,]+?)|\s+hier)?(?:\s+(?:jetzt|gerade|grade|denn))?\W*$", re.I)
WOCHENTAG = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]


def zeit_antwort(text):
    m = ZEIT_FRAGE.match(text or "")
    if not m:
        return None
    ort = re.sub(r"^(?:der|die|den|dem)\s+", "", (m.group("ort") or "hier").strip().lower())
    ort = {"uns": "bei uns", "hause": "zu hause"}.get(ort, ort)
    zone = ZEITZONEN.get(ort)
    if not zone:
        return None   # unbekannter Ort: lieber das Modell (mit Uhrzeit hier) antworten lassen als raten
    hier = datetime.now(ZoneInfo("Europe/Berlin"))
    dort = hier.astimezone(ZoneInfo(zone))
    if zone == "Europe/Berlin":
        return f"Es ist jetzt {dort:%H:%M} Uhr."
    name = m.group("ort").strip()
    name = name[0].upper() + name[1:]
    satz = f"In {name} ist es jetzt {dort:%H:%M} Uhr"
    if dort.date() != hier.date():
        satz += f", dort ist {'schon' if dort.date() > hier.date() else 'noch'} {WOCHENTAG[dort.weekday()]}"
    return satz + "."


# Privatmodus (12.12.2026): alles nach dem Weckwort still verwerfen, nichts speichern, keine Suche.
# Nur die An/Aus-Saetze werden an HA weitergereicht. Zustand setzt HA per POST /privat.
PRIVAT_ZUSTAND = {"an": False}   # Home-Verzeichnis ist fuer den Dienst schreibgeschuetzt; HA gleicht alle 5 Minuten und bei jeder Aenderung ab
PRIVAT_SATZ = re.compile(r"^\W*(?:hey\s+)?(?:ja?r?vis\W*)?(?:(?:privat\s*modus|privat)(?:\s+(?:an|ein|einschalten|aus|ausschalten))?|an|aus)\W*$", re.I)


WEB_AN = True  # 13.12.2026 14:01 Alex: "Internet wieder an ja" (vorher False = Testphase ohne Internet)
# Namensfragen 13.12.2026 (Alex: "Namensfragen verbessern ja"): gezielt nach dem Namen im Gedaechtnis suchen, nicht raten
NAMENS_FRAGE = re.compile(r"^\W*(?:jarvis\W+)?(?:wer\s+(?:ist|war|sind|waren)|kennst\s+du)\s+(?:denn\s+|eigentlich\s+|nochmal\s+)*(?:der|die|das|den|dem|mein\w*|unser\w*)?\s*([\wäöüßÄÖÜ-]{3,}(?:\s+[A-ZÄÖÜ][\wäöüß-]+)?)\s*\W*$", re.I)
NAMENS_NICHT = {"du", "ich", "er", "sie", "es", "das", "dies", "dieser", "diese", "jetzt", "heute", "hier", "dran", "da", "dein", "deine"}


NAMEN_WORTE = {"zeit": 0.0, "liste": []}


def name_unscharf(name):
    """14.12.2026 Alex: Hoerfehler bei Namen (Sebastijan, sebasti an) auf den gespeicherten Namen
    zurueckfuehren, statt zu raten. Nur wenn der Name selbst nirgends steht; ab 85 % Aehnlichkeit."""
    import difflib
    roh = re.sub(r"[\s-]+", "", name).lower()
    if len(roh) < 5:
        return None
    if time.time() - NAMEN_WORTE["zeit"] > 300:
        with jarvis.verbinden() as db:
            texte = [z[0] for z in db.execute("SELECT inhalt FROM erinnerungen WHERE aktiv").fetchall()]
        NAMEN_WORTE["liste"] = sorted({w for t in texte for w in re.findall(r"\b[A-ZÄÖÜ][a-zäöüß]{4,}\b", t)})
        NAMEN_WORTE["zeit"] = time.time()
    klein = {w.lower(): w for w in NAMEN_WORTE["liste"]}
    passend = difflib.get_close_matches(roh, list(klein), n=1, cutoff=0.85)
    return klein[passend[0]] if passend else None


def namens_treffer(name, weg):
    """Erinnerungen, in denen der Name als Wort vorkommt (gross/klein egal), im Format von jarvis.suchen."""
    with jarvis.verbinden() as db:
        zeilen = db.execute("SELECT id, inhalt, art, quelle, datum FROM erinnerungen WHERE aktiv AND inhalt ~* %s ORDER BY kern DESC, id LIMIT 8",
                            (r"\m" + re.escape(name) + r"\M",)).fetchall()
    return [(nr, inhalt, art, quelle, datum, 1.0) for nr, inhalt, art, quelle, datum in zeilen if nr not in weg]


# Projektstand (14.12.2026, Alex): Jarvis fuehrt das Protokoll seines eigenen Projekts (Eintraege beginnen mit Projektstand, Art Tatsache).
# Nur bei Projektfragen nutzen, sonst nie mit Alex' Lebenserinnerungen vermischen.
PROJEKT_FRAGE = re.compile(r"\b(?:projekt\w*|agenda|protokoll|was\s+haben\s+wir\b.{0,30}\b(?:gemacht|erledigt|geschafft|gebaut)|was\s+ist\s+(?:noch\s+)?offen|offene\s+punkte|was\s+(?:steht|kommt)\s+als\s+n(?:ä|ae)chstes|was\s+machen\s+wir\s+als\s+n(?:ä|ae)chstes)\b", re.I)


# 15.12.2026: "Was haben wir gestern gemacht?" -> Protokoll genau dieses Tages, sonst ehrlich nichts statt erfinden
ERLEBT_FRAGE = re.compile(r"\bwas\s+(?:alles\s+)?(?:haben\s+wir|habe?\s+ich|hat\s+alex|habt\s+ihr)\b.{0,40}\b(?:gemacht|unternommen|erlebt|getan|geschafft|gebaut|erledigt|gegessen)\b", re.I)
TAGE_KLEIN = ["montag", "dienstag", "mittwoch", "donnerstag", "freitag", "samstag", "sonntag"]


def tag_der_frage(frage):
    """Gemeinter vergangener Tag oder None."""
    from datetime import timedelta
    heute = datetime.now().date()
    f = frage.lower()
    if re.search(r"\bvorgestern\b", f):
        return heute - timedelta(days=2)
    if re.search(r"\bgestern\b", f):
        return heute - timedelta(days=1)
    if re.search(r"\bheute\b", f):
        return heute
    m = re.search(r"\b(" + "|".join(TAGE_KLEIN) + r")\b", f)
    if m:
        return heute - timedelta(days=(heute.weekday() - TAGE_KLEIN.index(m[1])) % 7 or 7)
    m = re.search(r"\b([0-3]?\d)\.\s*(?:(" + "|".join(x.lower() for x in MONATE) + r")|([01]?\d)\.)", f)
    if m:
        try:
            tag = heute.replace(month=[x.lower() for x in MONATE].index(m[2]) + 1 if m[2] else int(m[3]), day=int(m[1]))
            return tag if tag <= heute else tag.replace(year=tag.year - 1)
        except ValueError:
            return None
    return None


def nennt_tag(inhalt, tag):
    return f"{tag:%d.%m.%Y}" in inhalt or f"{tag.day}. {MONATE[tag.month - 1]} {tag.year}" in inhalt


# 15.12.2026: "Was habe ich dich heute gefragt?" fest aus dem Sprach-Tagebuch, ohne Sprachmodell (es erzaehlte sonst vom Vortag)
TAGEBUCH_FRAGE = re.compile(r"\b(?:was|welche\s+fragen)\s+(?:alles\s+)?(?:habe?|hatte)\s+ich\b.{0,60}\b(?:dich|dir|jarvis)\b.{0,60}\b(?:gefragt|gestellt)\b", re.I)
TAGEBUCH_LEER = re.compile(r"^\W*(?:(?:ja|nein|ok|okay|danke|bitte|tsch(?:ü|ue)ss|exit|stopp?|hallo|jarvis|mach|das|gut|bis|dann)\W*)+$|\bwiederhol|\bich\s+dich\b.{0,60}\bgefragt", re.I)


def tagebuch_antwort(text):
    tag = tag_der_frage(text)
    m = re.search(r"\b(?:über|ueber|zu|zum|zur|nach|wegen)\s+(?:(?:der|die|das|den|dem|unsere[nrm]?|meine[nrm]?)\s+)?([\wäöüÄÖÜß -]+?)\s+(?:alles\s+)?(?:gefragt|gestellt)\b", text, re.I)
    thema = m[1].strip() if m else None
    with jarvis.verbinden() as db:
        zeilen = db.execute("SELECT zeit, frage, antwort FROM sprach_tagebuch WHERE NOT archiviert AND zeit > now() - interval '30 days' ORDER BY id").fetchall()
    zeilen = [(zeit.astimezone(), " ".join(f.split()), " ".join((a or "").split())) for zeit, f, a in zeilen if not TAGEBUCH_LEER.search(f)]
    if not thema and not tag:
        tag = datetime.now().date()
    if tag:
        zeilen = [x for x in zeilen if x[0].date() == tag]
    abstand = (datetime.now().date() - tag).days if tag else None
    wann = "In den letzten 30 Tagen" if tag is None else {0: "Heute", 1: "Gestern", 2: "Vorgestern"}.get(abstand, f"Am {tag.day}. {MONATE[tag.month - 1]}")
    if thema:
        stamm = [w.lower()[:max(4, len(w) - 2)] for w in re.findall(r"\w{3,}", thema)]
        zeilen = [x for x in zeilen if stamm and all(s in x[1].lower() for s in stamm)]
    if not zeilen:
        return f"{wann} habe ich dazu keine Frage von dir aufgeschrieben." if thema else f"{wann} habe ich keine Fragen von dir aufgeschrieben."
    eindeutig = {}
    for x in zeilen:   # doppelte Fragen nur einmal, die letzte zaehlt
        schluessel = re.sub(r"\W+", "", x[1].lower())
        eindeutig.pop(schluessel, None)
        eindeutig[schluessel] = x
    liste = list(eindeutig.values())
    if not thema:   # nur echte Fragen aufzaehlen, keine Aussagesaetze
        liste = [x for x in liste if x[1].endswith("?") or re.match(r"(?:wer|wie|was|wo|wann|warum|wieso|welche\w*|kennst|kannst|weißt)\b", x[1], re.I)]
        if not liste:
            return f"{wann} habe ich keine Fragen von dir aufgeschrieben."
    satz = lambda f: re.sub(r"(?<=\w )Sie\b", "sie", f if f[-1] in ".?!" else f + ".")   # "wenn Sie Pappe fressen" meint die Katzen, nicht duzen
    uhr = lambda d: f"{d.hour} Uhr" + (f" {d.minute}" if d.minute else "")
    if thema:
        zeit, f, a = liste[-1]
        tagwort = wann if tag else {0: "Heute", 1: "Gestern"}.get((datetime.now().date() - zeit.date()).days, f"Am {zeit.day}. {MONATE[zeit.month - 1]}")
        kurz = " ".join(re.split(r"(?<=[.!?])\s+(?=[A-ZÄÖÜ])", a)[:2])
        return f"{tagwort} um {zeit.hour} Uhr{f' {zeit.minute}' if zeit.minute else ''} hast du mich gefragt: {satz(f)}" + (f" Meine Antwort war: {satz(kurz)}" if kurz else "")
    # 15.12.2026 Alex ("alles ein bisschen durcheinander"): drei statt fuenf, jede mit Uhrzeit angesagt, keine Nachfragen ohne Zusammenhang
    klar = [x for x in liste if not re.match(r"(?:und|oder|aber|was hat er|was hat sie)\b", x[1], re.I)] or liste
    letzte = klar[-3:]
    ZAHL = {1: "eine", 2: "zwei", 3: "drei", 4: "vier", 5: "fünf", 6: "sechs", 7: "sieben", 8: "acht", 9: "neun", 10: "zehn", 11: "elf", 12: "zwölf"}
    anfang = f"{wann} hast du mir {ZAHL.get(len(liste), len(liste))} {'Frage' if len(liste) == 1 else 'verschiedene Fragen'} gestellt."
    if len(liste) > len(letzte):
        anfang += f" Das waren die letzten {ZAHL[len(letzte)]}." if len(letzte) > 1 else " Die letzte war:"
    return anfang + " " + " ".join(f"Um {uhr(x[0])} wolltest du wissen: {satz(x[1])}" if n == 0 else
                                   f"{'Danach' if n == 1 else 'Und zuletzt'}, um {uhr(x[0])}: {satz(x[1])}" for n, x in enumerate(letzte))


def projektstand_tag(tag, weg=()):
    """Tagesuebersicht, falls vorhanden, sonst die Protokolleintraege des Tages gekuerzt."""
    with jarvis.verbinden() as db:
        zeilen = db.execute("SELECT id, inhalt, art, quelle, datum FROM erinnerungen WHERE aktiv AND (inhalt LIKE %s OR inhalt LIKE %s) ORDER BY id",
                            (f"Projektstand Tagesübersicht {tag:%d.%m.%Y}%", f"Projektstand Protokoll {tag:%d.%m.%Y}%")).fetchall()
    zeilen = [z for z in zeilen if z[0] not in weg]
    ganz = [z for z in zeilen if z[1].startswith("Projektstand Tagesübersicht")]
    if ganz:
        return [(*ganz[-1], 1.0)]
    return [(nr, inhalt if len(inhalt) <= 260 else inhalt[:260].rsplit(" ", 1)[0] + " ...", art, quelle, datum, 1.0) for nr, inhalt, art, quelle, datum in zeilen[-14:]]


def projektstand_treffer(weg=(), frage=""):
    with jarvis.verbinden() as db:
        zeilen = db.execute("SELECT id, inhalt, art, quelle, datum FROM erinnerungen WHERE aktiv AND inhalt LIKE 'Projektstand%%' "
                            "ORDER BY (inhalt LIKE %s) DESC, datum DESC LIMIT 8", ("Projektstand Protokoll%%" if re.search(r"gemacht|erledigt|geschafft|gebaut|protokoll", frage, re.I) else "Projektstand offen%%",)).fetchall()
    return [(nr, inhalt, art, quelle, datum, 1.0) for nr, inhalt, art, quelle, datum in zeilen if nr not in weg]


ERZAEHL_FRAGE = re.compile(r"\b(?:erz\w+hle?\s+(?:mir\s+)?(?:von|über|ueber|mehr)|was\s+wei\w*t\s+du\s+(?:noch\s+|alles\s+)?(?:über|ueber|von))\b", re.I)
FAEDEN_AN = True  # Wissensgraph im Kleinen (12.12.2026, Alex): False schaltet die Faeden komplett ab (Code-Notbremse)
# Faeden-Notschalter (13.12.2026, Alex): Zustand in der Tabelle einstellungen, ohne Neustart umschaltbar
FAEDEN_SATZ = re.compile(ANREDE + r"(?:die\s+)?f(?:ä|ae)den\s+(an|aus|ein|ab)(?:schalten)?\W*$", re.I)
FAEDEN_SPERRE = set()   # Paare, die nie automatisch verbunden werden, z. B. {frozenset((12, 34))}


def aktuelles_modell():
    return einstellung("sprachmodell", None) or jarvis.CHAT_MODELL


def modell_setzen(d):
    """14.12.2026 Alex: Sprachmodell ohne Neustart umschaltbar (Tabelle einstellungen, Name sprachmodell).
    Fehlt der Eintrag, bleibt das Modell aus Home Assistant. Qwen3 8B immer ohne Denkmodus."""
    m = einstellung("sprachmodell", None)
    if m:
        d["model"] = m
    if str(d.get("model", "")).startswith("qwen3:8b"):
        d["think"] = False
    return d


def einstellung(name, standard=None):
    try:
        with jarvis.verbinden() as db:
            z = db.execute("SELECT wert FROM einstellungen WHERE name = %s", (name,)).fetchone()
        return z[0] if z else standard
    except Exception as fehler:
        print(f"Einstellung {name} nicht lesbar: {fehler}", flush=True)
        return standard


def einstellung_setzen(name, wert):
    with jarvis.verbinden() as db:
        db.execute("INSERT INTO einstellungen (name, wert, datum) VALUES (%s, %s, now()) "
                   "ON CONFLICT (name) DO UPDATE SET wert = EXCLUDED.wert, datum = now()", (name, str(wert)))


def faeden_an():
    return FAEDEN_AN and einstellung("faeden", "an") == "an"


def faeden_vorschlagen():
    """Faeden beim Speichern (13.12.2026, Alex): neue Erinnerungen bekommen bis zu 3 Vermutungs-Faeden zu aehnlichen alten.
    Vermutungen werden nie zum Antworten benutzt, erst nach Alex' Bestaetigung."""
    letzte = int(einstellung("faeden_letzte_nr", "0") or 0)
    with jarvis.verbinden() as db:
        neue = db.execute("SELECT id FROM erinnerungen WHERE aktiv AND bedeutung IS NOT NULL AND id > %s ORDER BY id", (letzte,)).fetchall()
        for (nr,) in neue:
            nachbarn = db.execute(
                "SELECT b.id, 1 - (b.bedeutung <=> a.bedeutung) FROM erinnerungen a, erinnerungen b "
                "WHERE a.id = %s AND b.aktiv AND b.id <> a.id AND b.bedeutung IS NOT NULL "
                "ORDER BY b.bedeutung <=> a.bedeutung LIMIT 3", (nr,)).fetchall()
            for ziel, aehnlich in nachbarn:
                if aehnlich < 0.6 or frozenset((nr, ziel)) in FAEDEN_SPERRE:
                    continue
                schon = db.execute("SELECT 1 FROM verbindungen WHERE (von_nr = %s AND nach_nr = %s) OR (von_nr = %s AND nach_nr = %s)",
                                   (nr, ziel, ziel, nr)).fetchone()
                if schon:
                    continue
                db.execute("INSERT INTO verbindungen (von_nr, nach_nr, art, notiz, status, datum) VALUES (%s, %s, %s, %s, 'vermutung', now())",
                           (nr, ziel, "ähnlich", f"automatisch, Ähnlichkeit {aehnlich:.2f}"))
                print(f"Faeden: Vermutung {nr} -> {ziel} ({aehnlich:.2f})", flush=True)
            letzte = nr
    einstellung_setzen("faeden_letzte_nr", letzte)


def faeden_waechter():
    while True:
        try:
            faeden_vorschlagen()
        except Exception as fehler:
            print(f"Faeden-Vorschlag fehlgeschlagen: {fehler}", flush=True)
        time.sleep(300)


# Fragen nach Alex' eigenen Vorlieben ("welche Darts-Spieler mag ich") sind nicht zeitkritisch (13.12.2026)
MEINE_VORLIEBE = re.compile(r"\b(?:mag|liebe|kenne|bewundere)\s+ich\b|\bich\s+(?:mag|liebe)\b|\bmein\w*\s+(?:lieblings\w*|liebste\w*)|\blieblings\w*\s+von\s+mir", re.I)
THEMEN_TRENNER = re.compile(r"\s+(?:und|mit|sowie|oder)\s+", re.I)
THEMEN_FUELL = {"wie", "was", "war", "das", "der", "die", "dem", "den", "des", "wer", "wo", "wann", "warum", "erzähl", "erzaehl", "mir",
                "mal", "von", "über", "ueber", "ist", "sind", "mein", "meine", "meinem", "meinen", "meiner", "ich", "du", "es", "eigentlich",
                "denn", "jarvis", "zuerst", "vorher", "nachher", "danach", "davor", "später", "spaeter", "früher", "frueher", "dass", "habe", "hast", "hatte", "bitte", "noch", "auch", "ein", "eine", "einem", "einen", "zu", "zur", "zum", "dabei", "damals", "so"}

def themen_teile(suchtext, text, schon, weg):
    """Zwei-Themen-Suche (Nachmittagsplan 13.12.2026, Alex): nennt eine Frage mehrere Themen (und/mit/sowie),
    wird jedes Teil einzeln gesucht und sein bester neuer Treffer angehaengt, damit Nebenthemen nicht hinten runterfallen."""
    teile = [t for t in THEMEN_TRENNER.split(re.sub(r"[?!.]+\s*$", "", suchtext))
             if any(len(w) >= 3 and w.lower() not in THEMEN_FUELL for w in re.findall(r"[\wäöüß-]+", t))]
    if len(teile) < 2:
        return []
    extra = []
    for teil in teile:
        anzahl = 0
        kern_teil = " ".join(w for w in re.findall(r"[\wäöüß-]+", teil) if w.lower() not in THEMEN_FUELL) or teil
        for t in jarvis.suchen(kern_teil, 4):
            if t[5] < jarvis.MINDEST_AEHNLICHKEIT or t[0] in schon or t[0] in weg:
                continue
            if not SENSIBEL.search(text) and SENSIBEL.search(t[1]):
                continue
            extra.append(t); schon.add(t[0]); anzahl += 1
            if anzahl >= 2:
                break
    if extra:
        print(f"Mehrere Themen {teile}: je Teil dazu {[t[0] for t in extra]}", flush=True)
    return extra


def zeitfolge(nummern):
    """Zeitfolge (Nachmittagsplan 13.12.2026): haben mindestens zwei benutzte Erinnerungen ein Jahr, wird die Reihenfolge mitgegeben."""
    with jarvis.verbinden() as db:
        zeilen = db.execute("SELECT jahr, inhalt FROM erinnerungen WHERE id = ANY(%s) AND jahr IS NOT NULL ORDER BY jahr, id", (list(nummern),)).fetchall()
    if len({j for j, _ in zeilen}) < 2:
        return ""
    return ("Zeitfolge dieser Erinnerungen, aelteste zuerst (nutze sie, wenn nach Reihenfolge, vorher oder nachher gefragt wird):\n"
            + "\n".join(f"- {j}: {i[:90]}" for j, i in zeilen))


# Herleitung ueber zwei Faeden (Alex 13.12.2026 "Herleitung ueber zwei Faeden ja"): nur bei Warum-/Zusammenhangs-Fragen
FAEDEN_SCHRITTE = 2  # 1 = wie vorher (nur direkte Nachbarn), 2 = Herleitung ueber zwei Faeden
HERLEITUNG = re.compile(r"\b(warum|wieso|weshalb|woher|wodurch|wie kam|wie kommt|zusammenhang|zusammenh\w*|h[aä]ngt\w* .{0,40}zusammen|zu tun|gepr[aä]gt|ausgel[oö]st|beeinflusst|verbind\w*|verbunden)\b", re.I)


def faeden_zweiter_schritt(erste, ausgang, privat_ok, heikel=False, max_n=2):
    """Zweiter Schritt: Nachbarn der Nachbarn, hoechstens max_n, FAEDEN_SPERRE beachtet."""
    if not erste:
        return []
    raus = []
    for d in faeden_nachbarn([e[0] for e in erste], privat_ok, max_n=6, heikel=False):  # zweiter Schritt nie ueber stille Faeden
        if d[0] in ausgang or any(frozenset((d[0], a)) in FAEDEN_SPERRE for a in ausgang):
            continue
        raus.append((d[0], d[1].replace("Hintergrund, nur erwaehnen, wenn es direkt passt", "Hintergrund ueber zwei Ecken, nur fuer eine Herleitung nutzen, wenn es wirklich passt", 1), *d[2:]))
        if len(raus) >= max_n:
            break
    return raus


def faeden_nachbarn(nummern, privat_ok, max_n=3, heikel=False):
    """Bestaetigte Faeden, ein Schritt weit: Nachbar-Erinnerungen im Format von jarvis.suchen, Inhalt mit 'Verbunden (art): '."""
    if not faeden_an() or not nummern:
        return []
    with jarvis.verbinden() as db:
        zeilen = db.execute(
            "SELECT v.art, e.id, e.inhalt, e.art, e.quelle, e.datum, e.privat, v.von_nr = ANY(%s) FROM verbindungen v "
            "JOIN erinnerungen e ON e.id = CASE WHEN v.von_nr = ANY(%s) THEN v.nach_nr ELSE v.von_nr END "
            "WHERE v.status = 'bestaetigt' AND (NOT v.still OR %s) AND (v.von_nr = ANY(%s) OR v.nach_nr = ANY(%s)) AND e.aktiv ORDER BY array_position(%s::int[], CASE WHEN v.von_nr = ANY(%s) THEN v.von_nr ELSE v.nach_nr END), "
            "CASE WHEN v.art IN ('gleiche Person', 'gleiches Ereignis') THEN 0 ELSE 1 END, v.id",
            (list(nummern), list(nummern), bool(heikel), list(nummern), list(nummern), list(nummern), list(nummern))).fetchall()
    raus, gesehen = [], set(nummern)
    for faden_art, nr, inhalt, art, quelle, datum, privat, vorwaerts in zeilen:
        if nr in gesehen or (privat and not privat_ok):
            continue
        gesehen.add(nr)
        raus.append((nr, (f"Hintergrund, nur erwaehnen, wenn es direkt passt (die gefundene Erinnerung {faden_art} dieser): {inhalt}" if vorwaerts else f"Hintergrund, nur erwaehnen, wenn es direkt passt (diese Erinnerung {faden_art} der gefundenen): {inhalt}"), art, quelle, datum, 0.0))
        if len(raus) >= max_n:
            break
    return raus


def privat_an():
    return PRIVAT_ZUSTAND["an"]


def privat_verwerfen(daten):
    if not privat_an():
        return None
    n = daten.get("messages") or []
    text = n[-1].get("content", "") if n and n[-1].get("role") == "user" and isinstance(n[-1].get("content"), str) else ""
    if text and PRIVAT_SATZ.match(text.strip()) and SCHALT_WEBHOOK:
        try:
            requests.post(SCHALT_WEBHOOK, timeout=5, verify=False, json={"text": text.strip()})
            return "Privatmodus: An/Aus-Satz erkannt, an HA weitergereicht"
        except Exception as fehler:
            return f"Privatmodus: Weiterreichen fehlgeschlagen: {fehler}"
    return "Privatmodus: still verworfen"


def schaltsatz(text):
    """Feste Lichtsaetze an HA weiterreichen (dort greifen die festen Saetze mit Nachkontrolle)."""
    if not SCHALT_WEBHOOK or not (SCHALTSATZ.match(text or "") or PRIVAT_SATZ.match((text or "").strip())):
        return None
    try:
        laut = re.search(r"\b(lauter|leiser)\b", text, re.I)
        satz = f"Musik {laut.group(1).lower()}" if laut else text.strip()   # Lautstaerke immer als fester Musiksatz
        satz = re.sub(r"(?<!auf)\s+(\d+)\s*%", r" auf \1 Prozent", satz) if not laut else satz   # 13.12.2026: 'Rechtes Licht 2%' -> '... auf 2 Prozent'
        satz = re.sub(r"(\d+)\s*%", r"\1 Prozent", satz)
        r = requests.post(SCHALT_WEBHOOK, timeout=5, verify=False, json={"text": satz})
        print(f"Schaltsatz weitergereicht: {text.strip()!r} -> {r.status_code}", flush=True)
        return "ok" if r.status_code == 200 else "fehler"
    except Exception as fehler:
        print(f"Schaltsatz fehlgeschlagen: {fehler}", flush=True)
        return "fehler"


# Musik-Stopp (12.12.2026, Alex: "Musik Stopp reparieren"): lockere Stopp-Saetze immer an den festen Pause-Befehl in HA.
# Fuellwoerter fallen weg, uebrig bleiben darf nur [Verb] [Musik|Spotify|Lied|Song] [Stopp-Wort]. Beschwerden wie
# "die Musik ist nicht gestoppt" passen deshalb nicht.
_STOPP_FUELL = {"hey", "ok", "okay", "jarvis", "javis", "jarviss", "bitte", "mal", "doch", "jetzt", "eben", "kurz", "schnell",
                "mir", "einmal", "die", "das", "den", "du", "kannst", "machst", "wuerdest", "würdest", "koenntest", "könntest",
                "kann", "man", "wieder", "gerade", "grad", "ne", "nee", "oder", "eben"}
_STOPP_VERB = {"mach", "mache", "schalt", "schalte", "stell", "stelle", "halt", "halte", "stopp", "stop", "stoppe", "pausiere", "beende"}
_STOPP_DING = {"musik", "spotify", "lied", "song"}
_STOPP_WORT = {"aus", "ab", "stopp", "stop", "stoppen", "pause", "pausieren", "anhalten", "ausmachen", "ausschalten",
               "abschalten", "abstellen", "beenden", "an"}


def musik_stopp(text):
    w = [x for x in re.findall(r"[\wäöüß]+", (text or "").lower()) if x not in _STOPP_FUELL]
    if w in (["stopp"], ["stop"], ["pause"], ["musikpause"]):
        return True
    verb = w.pop(0) if w and w[0] in _STOPP_VERB else ""
    if not w or w[0] not in _STOPP_DING:
        return False
    w.pop(0)
    wort = w[0] if len(w) == 1 and w[0] in _STOPP_WORT else ""
    if len(w) > 1 or (w and not wort):
        return False
    if wort == "an":
        return verb in ("halt", "halte")
    if verb in ("mach", "mache", "schalt", "schalte", "stell", "stelle"):
        return wort in ("aus", "ab")
    return bool(verb or wort)


# Musik nur bei echtem Wunsch starten: Saetze mit Stopp-/Verneinungswoertern starten nichts.
MUSIK_NEIN = re.compile(r"\b(?:nicht|kein\w*|gestoppt|stopp\w*|stop|anhalten|angehalten|pause|pausier\w*|beende\w*|aus(?:machen|schalten|gemacht|geschaltet))\b"
                        r"|\baus\W*$", re.I)


MUSIK_STOPP_WEBHOOK = os.environ.get("MUSIK_STOPP_WEBHOOK", "")


def musik_pausieren():
    """Pause ueber HA-Automation jarvis_musik_stopp (pausiert, prueft nach 3 s, sagt nur bei Fehlschlag
    "Kann ich nicht ausfuehren."). Ohne diesen Webhook: fester HA-Satz "Musik pause" ueber den Schaltsatz-Webhook."""
    ziel, daten = (MUSIK_STOPP_WEBHOOK, {}) if MUSIK_STOPP_WEBHOOK else (SCHALT_WEBHOOK, {"text": "Musik pause"})
    if not ziel:
        return "fehler"
    try:
        r = requests.post(ziel, timeout=5, verify=False, json=daten)
        print(f"Musik-Stopp weitergereicht -> {r.status_code}", flush=True)
        return "ok" if r.status_code == 200 else "fehler"
    except Exception as fehler:
        print(f"Musik-Stopp fehlgeschlagen: {fehler}", flush=True)
        return "fehler"


# Endlosschutz (12.12.2026, Alex: "Endlosschutz ja"): Antworten hoechstens ~300 Tokens und 45 Sekunden.
ANTWORT_TOKENS = 450  # 14.12.2026: Platz fuer ausfuehrliche Erzaehlantworten (vorher 300)
ANTWORT_SEKUNDEN = 45
# Not-Stopp (12.12.2026, Alex: "Not-Stopp ja"): bricht laufende Antworten ab, Musik pausieren, Gespraechsmodus aus.
NOTSTOPP = {"zeit": 0.0, "ruhe_bis": 0.0, "anknuepfen": 0.0}
NEULADEN_RUHE = 5  # 13.12.2026 Alex "Ruhe nach Neuladen kuerzer ja": nach der Taste Jarvis neu laden nur 5 s still
NOTSTOPP_RUHE = 30  # Sekunden nach einem Not-Stopp: alles still ignorieren (12.12.2026, "Not-Stopp verbessern ja")
FREMD_GRENZE = 0.2  # Gast darunter und ohne Anrede: keine Rueckfrage, kein Weiterhoeren
NOT_STOPP = re.compile(r"^\W*(?:(?:hey|ok(?:ay)?)\W+)?(?:ja?r?vis\W*)?(?:sofort\W+)?(?:halt|stopp?|not\W*stopp?|h(?:ö|oe)r\s+(?:sofort\s+)?auf|aufh(?:ö|oe)ren|abbrechen|abbruch)"
                       r"(?:\W+(?:sofort|jetzt|bitte|ja?r?vis))*\W*$", re.I)


def anknuepfen_merker(wert=None):
    """Stopp-Zeitpunkt fuers Anknuepfen in der DB (ueberlebt einen Neustart des Dienstes). Ohne Wert: lesen."""
    try:
        with jarvis.verbinden() as db:
            if wert is None:
                z = db.execute("SELECT wert FROM einstellungen WHERE name = 'notstopp_anknuepfen'").fetchone()
                return float(z[0]) if z and z[0] else 0.0
            if db.execute("UPDATE einstellungen SET wert = %s, datum = now() WHERE name = 'notstopp_anknuepfen'", (str(wert),)).rowcount == 0:
                db.execute("INSERT INTO einstellungen (name, wert, datum) VALUES ('notstopp_anknuepfen', %s, now())", (str(wert),))
    except Exception as fehler:
        print(f"Anknuepf-Merker: {fehler}", flush=True)
    return 0.0


def not_stopp(musik=True, ruhe=None):
    NOTSTOPP["zeit"] = time.time()
    NOTSTOPP["ruhe_bis"] = time.time() + (NOTSTOPP_RUHE if ruhe is None else ruhe)
    NOTSTOPP["anknuepfen"] = time.time()
    anknuepfen_merker(NOTSTOPP["anknuepfen"])
    print("NOT-STOPP: laufende Antworten abbrechen, " + ("Musik pausieren, " if musik else "Musik bleibt an, ") + "Gespraechsmodus aus", flush=True)
    try:
        gespraech_setzen("aus")
    except Exception as fehler:
        print(f"Not-Stopp Gespraechsmodus: {fehler}", flush=True)
    return musik_pausieren() if musik else "ok"


def notstopp_klick(musik=True, ruhe=None):
    """Stopp-Taste (Desktop/HA-Skript): wirkt immer, an Gast- und Stimmsperren vorbei. Im Privatmodus ohne jedes Protokoll;
    die Musik pausiert dann das HA-Skript selbst."""
    if privat_an():
        NOTSTOPP["zeit"] = time.time()
        NOTSTOPP["ruhe_bis"] = time.time() + (NOTSTOPP_RUHE if ruhe is None else ruhe)
        try:
            gespraech_setzen("aus", leise=True)
        except Exception:
            pass
        return
    not_stopp(musik, ruhe)


# Unterbrechungs-Protokoll (12.12.2026, Alex: "Unterbrechungsbericht ja"): bei jedem Druck auf "Jarvis neu laden"
# ein Eintrag in der Tabelle unterbrechungen (nur lokal, nie im Privatmodus).
from collections import deque
VERLAUF = deque(maxlen=6)          # {"zeit", "frage", "wer", "wert", "erinnerungen", "antwort"}
LAUFEND = {"seit": 0.0}            # Zeitpunkt, seit dem eine Sprachmodell-Antwort laeuft (0 = keine)


def verlauf_frage(text, wer, wert, erinnerungen):
    VERLAUF.append({"zeit": time.time(), "frage": text, "wer": wer, "wert": wert, "erinnerungen": list(erinnerungen), "antwort": ""})


def verlauf_antwort(text):
    if VERLAUF and not VERLAUF[-1]["antwort"]:
        VERLAUF[-1]["antwort"] = text
        VERLAUF[-1]["antwort_zeit"] = time.time()
        _e = VERLAUF[-1]
        # 14.12.2026 (Alex): Sprach-Tagebuch, nur Alex' Stimme, nie TEST/Privatmodus, ohne Gruss-Einzeiler
        if (_e.get("wer") == "Alex" and not getattr(TEST, "an", False) and not privat_an()
                and len(_e.get("frage", "").split()) >= 3 and text.strip()):
            threading.Thread(target=tagebuch_schreiben, args=(_e["frage"], text), daemon=True).start()


def tagebuch_schreiben(frage, antwort):
    try:
        with jarvis.verbinden() as db:
            db.execute("INSERT INTO sprach_tagebuch (wer, frage, antwort, bedeutung) VALUES ('Alex', %s, %s, %s::vector)",
                       (frage[:1000], antwort[:3000], jarvis.einbetten(frage + " " + antwort[:500])))
    except Exception as fehler:
        print(f"Sprach-Tagebuch: {fehler}", flush=True)


def unterbrechung_merken(quelle):
    if privat_an():
        return
    try:
        jetzt = time.time()
        letzte = VERLAUF[-1] if VERLAUF else {}
        antwort = letzte.get("antwort", "")
        if LAUFEND["seit"] and jetzt - LAUFEND["seit"] > 1:
            zustand = "haengen" if jetzt - LAUFEND["seit"] > 15 else "denken"
        elif antwort and jetzt - letzte.get("antwort_zeit", 0) < 90:
            zustand = "sprechen (vermutlich)"
        else:
            zustand = "ruhig"
        gruende = []
        if zustand == "haengen" or (letzte.get("frage") and not antwort and jetzt - letzte.get("zeit", jetzt) > 15):
            gruende.append("hing")
        if len([x for x in re.split(r"(?<=[.!?])\s+", antwort) if x.strip(" ?")]) > 3:
            gruende.append("zu lang")
        try:
            privat = privat_nr()
        except Exception:
            privat = set()
        if antwort and set(letzte.get("erinnerungen") or []) & privat and not PERSOENLICH.search(letzte.get("frage", "")):
            gruende.append("Privates")
        if letzte.get("wer") == "Gast":
            gruende.append("fremde Stimme")
        verlauf = "\n".join(f"{datetime.fromtimestamp(v['zeit']):%H:%M:%S} {v.get('wer') or '?'}: {v['frage']}" for v in VERLAUF)
        with jarvis.verbinden() as db:
            db.execute("INSERT INTO unterbrechungen (quelle, zustand, grund, verlauf, antwort, erinnerungen) VALUES (%s, %s, %s, %s, %s, %s)",
                       (quelle, zustand, ", ".join(gruende) or "unklar", verlauf, antwort, ",".join(map(str, letzte.get("erinnerungen") or []))))
        print(f"Unterbrechung notiert: {', '.join(gruende) or 'unklar'} ({zustand})", flush=True)
    except Exception as fehler:
        print(f"Unterbrechung nicht notiert: {fehler}", flush=True)


# Anknuepfen nach dem Notknopf (12.12.2026, Alex: "Anknuepfen bauen ja"): die erste Frage nach einem Not-Stopp bekommt
# Alex' letzte Saetze (ca. 15 Minuten vor dem Stopp) aus der Tabelle gespraeche als knappen Zusammenhang.
ANKNUEPFEN_MINUTEN = 15
ANKNUEPFEN_GUELTIG = 600  # so lange nach dem Stopp wird angeknuepft (Sekunden)


def anknuepfen_hinweis():
    stopp = NOTSTOPP.get("anknuepfen") or anknuepfen_merker()
    if not stopp or time.time() - stopp > ANKNUEPFEN_GUELTIG:
        return ""
    NOTSTOPP["anknuepfen"] = 0.0
    anknuepfen_merker(0)
    try:
        with jarvis.verbinden() as db:
            zeilen = db.execute(
                "SELECT text FROM gespraeche WHERE aktiv IS NOT FALSE AND zeit BETWEEN to_timestamp(%s) - make_interval(mins => %s) "
                "AND to_timestamp(%s) ORDER BY zeit DESC LIMIT 25", (stopp, ANKNUEPFEN_MINUTEN, stopp)).fetchall()
    except Exception as fehler:
        print(f"Anknuepfen nicht lesbar: {fehler}", flush=True)
        return ""
    saetze = []
    for (t,) in zeilen:
        t = (t or "").strip()
        if len(t.split()) < 3 or NOT_STOPP.match(t) or t == "Not-Stopp":
            continue
        saetze.append(t[:160])
        if len(saetze) >= 10 or sum(len(x) for x in saetze) > 1200:
            break
    if not saetze:
        return ""
    minuten = max(1, round((time.time() - stopp) / 60))
    print(f"Anknuepfen: {len(saetze)} Saetze von vor dem Not-Stopp", flush=True)
    return ("\n\n(Zusammenhang: Das Gespraech wurde vor etwa " + str(minuten) + " Minuten per Notknopf unterbrochen. "
            "Das waren Alex' letzte Saetze davor, aelteste zuerst:\n" + "\n".join("- " + x for x in reversed(saetze)) +
            "\nWenn die neue Frage dazu passt oder Alex fragt, wo ihr wart, knuepfe daran an und sag kurz, wobei ihr gerade wart. "
            "Sonst ignoriere diesen Zusammenhang. Erfinde nichts dazu.)")


# Lautstaerke (12.12.2026, Alex: "Lautstaerke ja"): feste Saetze fuer Spotify, still bei Erfolg.
MUSIK_LAUT_WEBHOOK = os.environ.get("MUSIK_LAUT_WEBHOOK", "")
_LAUT_ZAHLWORT = {"zehn": 10, "zwanzig": 20, "dreißig": 30, "dreissig": 30, "vierzig": 40, "fünfzig": 50, "fuenfzig": 50,
                  "sechzig": 60, "siebzig": 70, "achtzig": 80, "neunzig": 90, "hundert": 100, "einhundert": 100, "fünf": 5, "fuenf": 5}
_LAUT_FUELL = {"hey", "ok", "okay", "jarvis", "javis", "bitte", "mal", "doch", "jetzt", "ne", "kannst", "du", "machst", "drehst",
               "stellst", "mach", "mache", "dreh", "drehe", "stell", "stelle", "setz", "setze", "die", "den", "das", "auf", "einmal", "eben", "drehen", "stellen", "machen", "setzen", "aufdrehen", "auf", "bis", "zum", "anschlag"}
_LAUT_DING = {"musik", "spotify", "lautstärke", "lautstaerke", "musiklautstärke", "musiklautstaerke"}
_LAUT_OK = _LAUT_DING | {"maximum", "max", "maximal", "voll", "volle", "vollen", "ganz", "laut", "leise", "minimum", "prozent", "%"}


def lautstaerke_wunsch(text):
    """Gewuenschte Spotify-Lautstaerke in Prozent aus dem Satz, sonst None."""
    t = (text or "").lower().replace("%", " prozent ")
    if re.search(r"\b(?:nicht|wie|was|welche)\b", t):
        return None
    w = [x for x in re.findall(r"[\wäöüß]+", t) if x not in _LAUT_FUELL]
    if not w or not (set(w) & _LAUT_DING or w[:2] in (["volle", "lautstärke"], ["volle", "lautstaerke"])):
        return None
    zahl = None
    rest = []
    for x in w:
        if x.isdigit() and zahl is None:
            zahl = int(x)
        elif x in _LAUT_ZAHLWORT and zahl is None:
            zahl = _LAUT_ZAHLWORT[x]
        elif x in _LAUT_OK:
            rest.append(x)
        else:
            return None
    if zahl is not None:
        return max(0, min(100, zahl)) if ("prozent" in rest or set(rest) & _LAUT_DING) else None
    if set(rest) & {"maximum", "max", "maximal", "voll", "volle", "vollen"} or ("ganz" in rest and "laut" in rest):
        return 100
    if ("ganz" in rest and "leise" in rest) or "minimum" in rest:
        return 10
    return None


def lautstaerke_setzen(prozent):
    if not MUSIK_LAUT_WEBHOOK:
        return "fehler"
    try:
        r = requests.post(MUSIK_LAUT_WEBHOOK, timeout=5, verify=False, json={"prozent": prozent})
        print(f"Lautstaerke {prozent} % weitergereicht -> {r.status_code}", flush=True)
        return "ok" if r.status_code == 200 else "fehler"
    except Exception as fehler:
        print(f"Lautstaerke fehlgeschlagen: {fehler}", flush=True)
        return "fehler"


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
# Haengen und Flunkern abstellen (Alex 13.12.2026): nach "nichts gefunden" Gespraech beenden; Licht-Werkzeug-Ergebnis von HA statt Sprachmodell
NICHTS_GEFUNDEN = re.compile(r"finde ich nichts|nichts gefunden|nicht gefunden", re.I)
LICHT_WERKZEUG = {"HassLightSet", "HassTurnOn", "HassTurnOff"}
LICHT_ZIEL = re.compile(r"licht|light|lampe|beleuchtung|key\s?light", re.I)


def licht_werkzeug_ergebnis(nachrichten):
    """Kommt HAs Antwort auf einen Licht-Werkzeugaufruf zurueck, entscheidet das echte Ergebnis: Erfolg = still, sonst kurzer fester Satz."""
    if not nachrichten or nachrichten[-1].get("role") != "tool":
        return None
    ende = len(nachrichten)
    while ende > 0 and nachrichten[ende - 1].get("role") == "tool":
        ende -= 1
    aufruf = nachrichten[ende - 1] if ende > 0 else {}
    if aufruf.get("role") != "assistant" or not aufruf.get("tool_calls"):
        return None
    funktionen = [(c.get("function") or {}) for c in aufruf["tool_calls"]]
    namen = [f.get("name") or "" for f in funktionen]
    argumente = json.dumps([f.get("arguments") for f in funktionen], ensure_ascii=False)
    if not any(n in LICHT_WERKZEUG for n in namen) or not ("HassLightSet" in namen or LICHT_ZIEL.search(argumente)):
        return None
    roh = " ".join(str(m.get("content", "")) for m in nachrichten[ende:])
    erfolg, fehler = False, False
    try:
        for m in nachrichten[ende:]:
            d = json.loads(m.get("content") or "{}")
            daten = d.get("data") or {}
            if d.get("error") or d.get("response_type") == "error" or (daten.get("failed") and not daten.get("success")):
                fehler = True
            elif daten.get("success"):
                erfolg = True
    except (ValueError, AttributeError):
        fehler = bool(re.search(r"error|fehler|failed", roh, re.I))
    if erfolg and not fehler:
        print(f"Licht-Werkzeug: HA meldet Erfolg {namen} -> still", flush=True)
        return STILL
    if fehler or not erfolg:
        nicht_da = re.search(r"no_valid_targets|no_intent_match|nicht gefunden|not found|MatchFailed|no entities|keine", roh, re.I)
        print(f"Licht-Werkzeug: HA meldet kein Erfolg {namen}: {roh[:160]}", flush=True)
        return "Hab ich nicht gefunden." if nicht_da else "Kann ich nicht ausführen."
    return None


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
             "Ist eine Bitte offensichtlich ein Scherz oder für dich unmöglich, weil du keine Hände und keinen Körper hast und nichts isst oder trinkst, "
             "dann erkenne die Ironie und antworte in einem kurzen Satz mit trockenem, schlagfertigem Humor in Du-Form, ohne flapsig zu werden, und schalte nichts. "
             "Beispiele: Streich mir mal mein Haus. Antwort: Das hättest du wohl gern. Streich mal lieber selber. "
             "Dein Humor ist wie bei Jarvis aus Iron Man: englisch zurückhaltend, höflich, trocken, nie aufdringlich. Witze machst du nie von dir aus, nur wenn Alex scherzt. "
             "Kannst du mir den Rasen mähen? Antwort: Gern, sobald mir jemand Beine baut. "
             "Fragt Alex dich, ob DU etwas willst, ist das ein Angebot an dich, keine Frage über Alex' Gewohnheiten. "
             "Solche Scherz-Antworten sind ein einziger kurzer Satz, ohne Erklärung, ohne Aber und ohne Hilfsangebot. "
             "Bei ernsten, traurigen oder privaten Themen gibt es keinen Humor. "
             "Bei Sachfragen und Befehlen bleibst du knapp und sachlich. ")


JARVIS_ICH = ("Über dich selbst (Jarvis): Du bist Jarvis, der persönliche KI-Assistent von Alex. Du läufst lokal auf Alex' eigenen Servern: "
              "dein Denken auf der Grafikkarte des Rechners jarvis-ki, dein Gedächtnis in einer Datenbank auf der Gedaechtnis-Server. "
              "Du hast keinen Körper, isst und trinkst nichts, hast keine Familie und keinen Beruf. Kaffee, Pizza, der Beruf und alles "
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
        "model": aktuelles_modell(), "stream": False, **({"think": False} if aktuelles_modell().startswith("qwen3:8b") else {}),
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
            "model": aktuelles_modell(), "stream": False, **({"think": False} if aktuelles_modell().startswith("qwen3:8b") else {}),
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
    return "Alex" if name.lower() in ("alex", "sero", "ziro", "zeiro") else name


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
    r"|abonniert?\s+(?:den|meinen|unseren)\s+kanal|closed\s+caption\w*|subtitles?\s+by|captions?\s+by|swr\s*\d{4}|zdf\s*,?\s*(?:19|20)\d\d|\bwdr\s*,?\s*(?:19|20)\d\d",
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
    if GESPRAECH_AUS.match(text) or GESPRAECH_ENDE.search(text) or NOT_STOPP.match(text):
        return None  # Erzaehlen und Tschuess reparieren 13.12.2026: Abschied/Stopp gilt fuer jede Stimme
    # Fernseh-Schutz (12.12.2026, Alex: "Fernseh-Schutz ja"): sehr fremde Stimme ohne hoerbares "Jarvis" am Anfang
    # wird immer verworfen, auch ausserhalb des Gespraechsmodus (z. B. Fernseher loest das Weckwort aus).
    if (not getattr(TEST, "an", False) and not JARVIS_ANFANG.search(text) and STIMME["vektor"] and not STIMME["kurz"]
            and time.time() - STIMME["zeit"] <= STIMM_SEKUNDEN):
        _wer, _wert = sprecher()
        if _wer == "Gast" and _wert < FREMD_GRENZE:
            return f"Fernseh-Schutz ({_wert:.2f}): '{text}'"
    if JARVIS_ANFANG.search(text) or not gespraech():
        return None
    if time.time() - STIMME["zeit"] > STIMM_SEKUNDEN or STIMME["kurz"] or not STIMME["vektor"]:
        return None
    wer, wert = sprecher()
    # 14.12.2026 (Alex): "der Gastrolle die Moeglichkeit geben, all das, was nicht mit dem Privaten zusammenhaengt und auch nicht Claude, zu nutzen."
    # Gaeste werden nicht mehr verschwiegen. Privates filtern fremd/privat_nr, Kalender und Claude (Mittler) bleiben nur fuer Alex.
    # Der Fernseh-Schutz oben (sehr fremde Stimme unter FREMD_GRENZE) bleibt.
    if wer == "Gast" and wert < GAST_SPERRE:
        print(f"Gast darf ({wert:.2f}): nur Nicht-Privates, kein Claude", flush=True)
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
    # Namen unscharf (12.12.2026, Alex): Hoerfehler wie "Maier" fuer "Meyer" gelten als gefunden,
    # wenn ein Wort in den Treffern sehr aehnlich ist (ab 75 %, Woerter ab 4 Buchstaben). Erfundenes bleibt gesperrt.
    import difflib
    woerter_treffer = set(re.findall(r"[a-zäöüß]{4,}", alles))
    def aehnlich(n):
        n = n.lower()
        return n in alles or any(difflib.SequenceMatcher(None, n, w).ratio() >= 0.75 for w in woerter_treffer if abs(len(w) - len(n)) <= 3)
    return [n for n in namen if not aehnlich(n)]


SPIEL_VORBEI = re.compile(r"\b(?:gewonnen|gewinnt|gewann|verloren|verliert|verlor|besiegt\w*|siegt\w*|ausgeschieden|scheiterte?|setzte\s+sich|meistert\w*)\b", re.I)
ERGEBNIS_FRAGE = re.compile(r"\b(?:gewonnen|gewinn\w*|verloren|ergebnis\w*|gespielt|wie\s+hat|wie\s+ist\s+.*ausgegangen|sieger|stand)\b", re.I)


def vorlesen_putzen(text):
    """13.12.2026 Alex: keine Quellen vorlesen, Uhrzeiten als 13 Uhr 45 / 20 Uhr."""
    t0 = text
    text = re.sub(r"\s*\(?\b[Qq]uelle\s*:?\s*(?:https?://)?(?:www\.)?[\w.-]+(?:/\S*)?\)?\.?", "", text)
    text = re.sub(r",?\s*wie\s+(?:in\s+der|im|bei|auf)\s+[^.,]{1,40}?(?:genannt|berichtet|steht|schreibt|meldet)\w*", "", text)
    text = re.sub(r"\b[Ll]aut\s+(?:www\.)?[\w.-]+(?:\s+[A-Z][\w.-]*)?\s*[:,]?\s*", "", text)
    text = re.sub(r"(^|[.!?]\s+)([a-zäöü])", lambda m: m.group(1) + m.group(2).upper(), text)
    def uhr(m):
        vor, h, mi, u = m.group(1) or "", int(m.group(2)), m.group(3), m.group(4)
        if not (vor or u) or h > 24:
            return m.group(0)
        return f"{vor}{h} Uhr" + ("" if mi == "00" else f" {int(mi)}")
    text = re.sub(r"\b((?:um|ab|gegen)\s+)?(\d{1,2})[:.](\d{2})(?![\d.]\d)(\s*Uhr)?", uhr, text)
    if text != t0:
        print(f"Vorlesen geputzt: {text[:120]}", flush=True)
    return text.strip()


def sport_nachkontrolle(text, treffer, frage=""):
    """Sport-Antworten nachbessern (12.12.2026): erfundene Namen raus, 'nichts Gesichertes' nur allein."""
    alles = " ".join(f"{e.get('titel', '')} {e.get('text', '')}" for e in treffer).lower()
    saetze = [x.strip() for x in re.split(r"(?<=[.!?])\s+", text.strip().rstrip(" ?")) if x.strip()]
    # Alex 12.12.2026: bei "Wer spielt heute?" keine Saetze ueber schon gespielte Partien; Ergebnisfragen bleiben unberuehrt
    nur_heute = bool(HEUTE_FRAGE.search(frage)) and not ERGEBNIS_FRAGE.search(frage)
    # 13.12.2026 Alex "Kein Ergebnis fuer kommende Spiele ja": Fragen nach kommenden Spielen bekommen kein Ergebnis und keine vergangenen Zeiten
    jetzt_min = datetime.now().hour * 60 + datetime.now().minute
    frage_zeiten = [int(h) * 60 + int(mi or 0) for h, mi in re.findall(r"\b(\d{1,2})(?:[:.](\d{2}))?\s*uhr\b", frage, re.I) if int(h) <= 24]
    kommend = not ERGEBNIS_FRAGE.search(frage) and bool(BEGINN_FRAGE.search(frage) or re.search(r"\bheute\s+abend\b|\bwer\s+spielt\b|\bgleich\b", frage, re.I)
                                                       or any(z > jetzt_min for z in frage_zeiten))
    gut = []
    for satz in saetze:
        if kommend and (SPIEL_VORBEI.search(satz) or re.search(r"\b(?:ergebnis\w*|sieger\w*|spielstand|endstand)\b|\b\d{1,2}\s*(?:zu|:)\s*\d{1,2}\b(?!\s*uhr)", satz, re.I)):
            print(f"Sport-Nachkontrolle: Ergebnis bei kommendem Spiel gestrichen: {satz[:80]}", flush=True)
            continue
        if kommend:
            zeiten = [int(h) * 60 + int(a or b or 0) for h, a, b in re.findall(r"\b(\d{1,2})(?:[:.](\d{2}))?\s*uhr(?:\s+(\d{1,2})\b)?", satz, re.I) if int(h) <= 24]
            if zeiten and all(z < jetzt_min - 15 for z in zeiten):
                print(f"Sport-Nachkontrolle: vergangene Uhrzeit bei kommender Frage gestrichen: {satz[:80]}", flush=True)
                continue
        if nur_heute and SPIEL_VORBEI.search(satz):
            print(f"Sport-Nachkontrolle: gespielte Partie bei Heute-Frage gestrichen: {satz[:80]}", flush=True)
            continue
        if re.search(r"nichts\s+gesichert|nichts\s+aktuell", satz, re.I):
            continue
        paare = re.findall(r"\b([A-ZÄÖÜ][a-zäöüß]+(?:\s+van|\s+de)?\s+[A-ZÄÖÜ][a-zäöüß]+)\b", satz)
        paare = [n for n in paare if n.split()[0].lower() not in ("der", "die", "das", "den", "dem", "laut", "im", "am", "beim", "ein", "eine", "quelle", "heute", "im", "auch", "er", "sie")]
        erfunden = [n for n in paare if n.split()[-1].lower() not in alles and n.lower() not in alles
                    and n.split()[-1].lower() not in NAMEN_AUSNAHME and n.split()[-1].lower() not in ("dezember", "januar", "uhr")]
        if erfunden:
            print(f"Sport-Nachkontrolle: Satz verworfen, nicht belegt {erfunden}", flush=True)
            continue
        gut.append(satz)
    if gut:
        antwort = " ".join(gut[:3])
        # Uhrzeiten-Regel (12.12.2026, Alex): Spielzeiten nur, wenn ein Treffer ausdruecklich Anwurf/Beginn/ab ... Uhr nennt
        if not re.search(r"anwurf|beginn|los\s*geht|spielplan|session|startet|\bab\s+\d{1,2}(?:[:.]\d{2})?\s*uhr", alles):
            ohne = re.sub(r",?\s*(?:um|ab|gegen)\s+(?:ca\.\s*)?\d{1,2}(?:[:.]\d{2})?\s*Uhr(?:\s*\d{1,2})?", "", antwort)
            if ohne != antwort:
                print("Sport-Nachkontrolle: unbelegte Uhrzeit entfernt", flush=True)
                antwort = ohne
        # Heute-Wort pruefen (12.12.2026, Alex): bei Ergebnis-/Nicht-Heute-Fragen darf "heute" nur bleiben, wenn ein Treffer
        # [von heute] ist; sonst "gestern" (Treffer [von gestern]) oder neutral "zuletzt".
        if not nur_heute and not kommend and re.search(r"\bheute\b", antwort, re.I) and not any(e.get("titel", "").startswith("[von heute]") for e in treffer):
            ersatz = "gestern" if any(e.get("titel", "").startswith("[von gestern]") for e in treffer) else "zuletzt"
            antwort = re.sub(r"\b(H|h)eute\b", lambda m: (ersatz[0].upper() if m.group(1) == "H" else ersatz[0]) + ersatz[1:], antwort)
            print(f"Sport-Nachkontrolle: unbelegtes heute -> {ersatz}", flush=True)
        antwort = vorlesen_putzen(antwort)
        # Vorlesen glaetten (12.12.2026): Spielstand 3:0 -> 3 zu 0 (keine Uhrzeiten anfassen)
        return re.sub(r"\b(\d{1,2}):(0|[1-9]\d?)\b(?!\s*Uhr)",
                      lambda m: f"{m.group(1)} zu {m.group(2)}" if int(m.group(1)) <= 13 and int(m.group(2)) <= 13 else m.group(0), antwort)
    if treffer:  # Modell unbrauchbar: knapp direkt aus den Treffern
        e = treffer[0]
        seite = e["url"].split("/")[2].replace("www.", "") if "//" in e.get("url", "") else "Internet"
        titel = e.get("titel", "").split(" - ")[0].split(" | ")[0].strip()
        return vorlesen_putzen(f"{titel}.")
    return "Dazu finde ich gerade nichts Aktuelles."


TEAM_TURNIER = re.compile(r"team[\s-]*wm|team[\s-]*weltmeisterschaft|world\s+cup\s+of\s+darts", re.I)
NAME_LAND = re.compile(r"\b([A-Z][a-z]+(?:\s+(?:van|de|van\s+den))?\s+[A-Z][a-zA-Z'-]+)\s*\((ENG|SCO|WAL|NIR|IRL|USA|AUS|CAN|NZL)\)")


def treffer_alter(e):
    """Alter eines Suchtreffers in Stunden (None = unbekannt), aus 'vor 20 Stunden', 'vor 2 Tagen' oder einem Datum."""
    inhalt = f"{e.get('datum') or ''} {e.get('titel', '')} {e.get('text', '')}"
    m = re.search(r"\bvor\s+(\d+|einer|einem)\s+(minute|minuten|stunde|stunden|tag|tagen|woche|wochen)\b", inhalt, re.I)
    if m:
        n = 1 if m.group(1).lower() in ("einer", "einem") else int(m.group(1))
        einheit = m.group(2).lower()
        return 0 if einheit.startswith("minute") else n if einheit.startswith("stunde") else n * 24 if einheit.startswith("tag") else n * 168
    heute = datetime.now().date()
    for t, mo, j in re.findall(r"\b(\d{1,2})\.(\d{1,2})\.(\d{4})?", inhalt):
        try:
            d = datetime(int(j) if j else heute.year, int(mo), int(t)).date()
        except ValueError:
            continue
        if d <= heute:
            return (heute - d).days * 24
    return None


HEUTE_FRAGE = re.compile(r"\b(?:heute|heut|jetzt|gerade|aktuell\w*|live)\b", re.I)


def sport_vorsortieren(treffer, frage):
    """Agenda 12.12.2026: Team-WM und Vorjahres-Treffer raus, bevor das Modell sie sieht. Bleibt nichts uebrig: alles behalten."""
    jahr = datetime.now().year
    gut = []
    for e in treffer:
        inhalt = f"{e.get('titel', '')} {e.get('text', '')}"
        if TEAM_TURNIER.search(inhalt) and not TEAM_TURNIER.search(frage):
            continue
        jahre = [int(j) for j in re.findall(r"\b(20\d\d)\b", inhalt)]
        if jahre and max(jahre) < jahr:
            continue
        gut.append(e)
    if len(gut) < len(treffer):
        print(f"Sport-Vorsortierung: {len(treffer) - len(gut)} alte/Team-Treffer aussortiert", flush=True)
    # Heute-Filter (12.12.2026, Alex: "Heute Filter ja, definitiv."): bei heute-Fragen nur Treffer bis 12 Stunden alt;
    # alle Treffer bekommen ihr Alter in den Titel, damit das Modell gestern nicht fuer heute haelt.
    for e in gut:
        alter = treffer_alter(e)
        e["_alter"] = alter
        if alter is not None and not e.get("titel", "").startswith("["):
            e["titel"] = ("[von heute] " if alter <= 12 else "[von gestern] " if alter <= 36 else "[aelter, " + str(round(alter / 24)) + " Tage] ") + e.get("titel", "")
    if HEUTE_FRAGE.search(frage):
        frisch = [e for e in gut if e["_alter"] is None or e["_alter"] <= 12]
        if len(frisch) < len(gut):
            print(f"Heute-Filter: {len(gut) - len(frisch)} Treffer aelter als 12 Stunden aussortiert", flush=True)
        gut = frisch
        if not gut:
            return []
    # Alex 12.12.2026: Sport1 ist meist am aktuellsten -> Sport1 zuerst, danach andere Sportseiten, Rest bleibt in Reihenfolge
    rang = lambda e: (0 if "sport1.de" in e.get("url", "") else 1 if re.search(r"kicker\.de|sportschau\.de|dartn\.de|pdc\.tv", e.get("url", "")) else 2)
    return sorted(gut or treffer, key=lambda e: (0 if e.get("_alter") is not None and e["_alter"] <= 12 else 1, rang(e)))


def aussprache_vorschlaege(treffer):
    """Agenda 12.12.2026: englischsprachige Spielernamen (Laenderkuerzel) als INAKTIVE Vorschlaege sammeln, zum Pruefen.
    Automatische Umschreibung durch das kleine Modell war im Test unzuverlaessig, deshalb nichts automatisch aktiv."""
    try:
        namen = {m.group(1) for e in treffer for m in NAME_LAND.finditer(f"{e.get('titel', '')} {e.get('text', '')}")}
        if not namen:
            return
        with jarvis.verbinden() as db:
            for n in namen:
                if not db.execute("SELECT 1 FROM aussprache WHERE lower(wort) = lower(%s)", (n,)).fetchone():
                    db.execute("INSERT INTO aussprache (wort, sprich, aktiv) VALUES (%s, %s, false)", (n, "VORSCHLAG " + n))
                    print(f"Aussprache-Vorschlag gesammelt: {n}", flush=True)
    except Exception as fehler:
        print(f"Aussprache-Vorschlaege nicht gesammelt: {fehler}", flush=True)


def leere_antwort(daten):
    teil = {"model": daten.get("model", ""), "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "message": {"role": "assistant", "content": ""}, "done": True, "done_reason": "stop"}
    return json.dumps(teil).encode() + (b"\n" if daten.get("stream", True) else b"")


# --- Kalender: Liste selbst holen, Werkzeugpflicht beim Aendern, Flunker-Kontrolle ---
TERMIN_KONTEXT = (r"(?:termin\w*|kalender|anruf\w*|verabredung|treffen|arzt\w*|zahnarzt|\buhr\b|\bmorgen\b|\bheute\b|"
                  r"(?:ü|ue)bermorgen|montag|dienstag|mittwoch|donnerstag|freitag|samstag|sonntag|\d{1,2}[:.]\d{2})")
TERMIN_AENDERN = re.compile(r"(?=.*" + TERMIN_KONTEXT + r")(?:\b(?:trag\w*|eintrag\w*|notier\w*|absag\w*|streich\w*|"
                            r"l(?:ö|oe)sch\w*|stornier\w*|austrag\w*)\b|\bsag\w*\b.{0,60}\bab\b"
                            r"|\berinner\w*\s+(?:mich|uns)\b|\b(?:mich|uns)\b.{0,20}\berinner\w*|\bweck\w*\s+(?:mich|uns)\b)", re.I | re.S)  # 14.12.2026: "Kannst du mich um 7.30 erinnern" ist Eintragen
# 13.12.2026 (Alex: "Termin-Erkennung nachbessern ja"): Ansage ohne Verb wie "Termin 4.01.2027, 12 Uhr Zahnarzt" zaehlt als Eintragen
TERMIN_ANSAGE = re.compile(r"^\s*(?:jarvis\W*)?(?:neuer\s+)?(?:\w*termin|zahnarzt|arzt|friseur|frisör)\b(?!e)(?=.*(?:\d{1,2}\s*\.\s*\d{1,2}\b|\d{1,2}\.?\s*(?:januar|februar|m(?:ä|ae)rz|april|mai|juni|juli|august|september|oktober|november|dezember)|\b(?:morgen|(?:ü|ue)bermorgen|montag|dienstag|mittwoch|donnerstag|freitag|samstag|sonntag)\b))(?!.*\?\s*$)", re.I | re.S)


def termin_aendern(text):
    return bool(TERMIN_AENDERN.search(text) or TERMIN_ANSAGE.search(text))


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


TERMIN_BEHAUPTUNG = re.compile(r"eingetragen|abgesagt|gel(?:ö|oe)scht|storniert|notiert|vermerkt|gestrichen|ausgetragen|tr\s*a\s*ge\b[^.]{0,40}\bein\b|erinnere\s+dich|werde\s+dich\b[^.]{0,30}erinnern|"
                               r"entfernt|im\s+kalender", re.I)


ABSAGE_SATZ = re.compile(r"\bsag\w*\b.*\bab\b|\babsag\w*|\bl(?:ö|oe)sch\w*|\bstreich\w*|\bstornier\w*", re.I)
LETZTER_TERMIN_SATZ = {"text": "", "zeit": 0.0}
UHRZEIT_IM_SATZ = re.compile(r"\d{1,2}\s*[:.]\s*\d{2}|\d{1,2}\s*uhr|\buhr\b|\bhalb\s+\w+|\bviertel\b|\bmittags?\b|\babends?\b|\bnachmittags?\b|\bvormittags?\b|\bfr(?:ü|ue)h\b", re.I)
ERINNERUNG_IM_SATZ = re.compile(r"\bvorher\b|\bvor\s+(?:dem|der)\b|\berinner\w*", re.I)


def termin_daten_pruefen(daten):
    """Nimmt dem Modell erfundene Uhrzeiten und Erinnerungen weg, wenn Alex keine genannt hat."""
    if (daten.get("aktion") or "").lower() == "abschalten" and daten.get("uhrzeit") and time.time() - LETZTER_TERMIN_SATZ["zeit"] <= 120:
        # 15.12.2026: beim Absagen erfundene Uhrzeit weg, sonst wird der richtige Termin nicht gefunden
        satz = LETZTER_TERMIN_SATZ["text"]
        daten["uhrzeit"] = (freie_termine.satz_uhrzeit(satz) or daten["uhrzeit"]) if UHRZEIT_IM_SATZ.search(satz) else ""
        return daten
    if (daten.get("aktion") or "").lower() != "eintragen" or time.time() - LETZTER_TERMIN_SATZ["zeit"] > 120:
        return daten
    satz = LETZTER_TERMIN_SATZ["text"]
    if re.search(r"geburtstag|j(?:ä|ae)hrlich|jedes\s+jahr|jahrestag|hochzeitstag", satz, re.I):
        daten["jaehrlich"] = True
    titel = korrigieren(daten.get("titel") or "")   # Verhoerer auch im Titel ausbessern (12.12.2026)
    if re.fullmatch(r"\s*(?:geburtstag|termin)\s*", titel, re.I):   # Name hinter dem Datum ging verloren: aus dem Satz holen
        weg = {"trag", "trage", "termin", "geburtstag", "jarvis", "bitte", "ein", "einen", "am", "den", "der", "die", "das", "danke"} | {m.lower() for m in termine.MONATE}
        namen = [w for w in re.findall(r"\b[A-ZÄÖÜ][a-zäöüß]+\b", korrigieren(satz)) if w.lower() not in weg]
        if namen:
            n = namen[-1]
            titel = (f"{n}s Geburtstag" if not n.endswith("s") else f"{n} Geburtstag") if "geburtstag" in titel.lower() else f"Termin {n}"
            print(f"Kalender: Name aus dem Satz in den Titel: {titel}", flush=True)
    if titel:
        daten["titel"] = titel
    if daten.get("uhrzeit") and not UHRZEIT_IM_SATZ.search(satz):
        print(f"Kalender: erfundene Uhrzeit {daten.get('uhrzeit')} verworfen, ganztaegig", flush=True)
        daten["uhrzeit"] = ""
    if daten.get("erinnerung_minuten") and not ERINNERUNG_IM_SATZ.search(satz):
        print(f"Kalender: erfundene Vorab-Erinnerung {daten.get('erinnerung_minuten')} verworfen", flush=True)
        daten["erinnerung_minuten"] = 0
    try:   # 13.12.2026 (Alex: "Wiederkehrende Termine ja"): Rhythmus aus Alex' Satz
        if (daten.get("aktion") or "").lower() == "eintragen":
            r = freie_termine.rhythmus(satz)
            if r == "woche":
                daten["woechentlich"] = True
            elif r == "monat":
                daten["monatlich"] = True
            elif r == "jahr":
                daten["jaehrlich"] = True
            if r:
                print(f"Kalender: wiederkehrend ({r})", flush=True)
    except Exception as fehler:
        print(f"Kalender: Rhythmus {fehler}", flush=True)
    try:   # 13.12.2026: Titel muss aus Alex' Satz stammen (Modell erfand "Anruf bei Sam")
        if (daten.get("aktion") or "").lower() == "eintragen":
            rest = freie_termine.satz_rest(korrigieren(satz))
            if not (termine._woerter(daten.get("titel") or "") & termine._woerter(korrigieren(satz))):
                neu_titel = rest or "Termin"
                print(f"Kalender: Titel {daten.get('titel')!r} nicht aus dem Satz, nehme {neu_titel!r}", flush=True)
                daten["titel"] = neu_titel
    except Exception as fehler:
        print(f"Kalender: Titel-Schutz {fehler}", flush=True)
    try:   # 13.12.2026: Datum/Uhrzeit aus Jarvis eigenem Rechner statt vom Sprachmodell
        d, u = freie_termine.satz_datum(satz), freie_termine.satz_uhrzeit(satz)
        if d and d != daten.get("datum"):
            print(f"Kalender: Datum aus dem Satz {d} statt {daten.get("datum")}", flush=True)
            daten["datum"] = d
        if u and u != daten.get("uhrzeit"):
            print(f"Kalender: Uhrzeit aus dem Satz {u} statt {daten.get("uhrzeit")}", flush=True)
            daten["uhrzeit"] = u
    except Exception as fehler:
        print(f"Kalender: eigener Datumsrechner {fehler}", flush=True)
    return daten


def kalender_bestaetigung(daten):
    """Nach dem Werkzeug-Aufruf (letzte Nachricht = Werkzeug-Ergebnis): festen Satz aus termine nehmen."""
    nachrichten = daten.get("messages") or []
    if not nachrichten or nachrichten[-1].get("role") != "tool":
        return None
    fest = termine.LETZTE_BESTAETIGUNG
    if not fest["text"] or time.time() - fest["zeit"] > 30:
        return None
    text = fest["text"]
    fest.update(text="", zeit=0.0)
    return text


VORLAUF_ANTWORT = re.compile(r"\b(eine|einer|1|zwei|2|drei|3|anderthalb|eineinhalb|1[,.]5|halbe)\s*(?:und\s+(?:eine\s+)?halbe\s+)?stunden?\b", re.I)


def vorlauf_minuten(m):
    wort = m.group(0).lower()
    if re.search(r"anderthalb|eineinhalb|1[,.]5|und\s+(?:eine\s+)?halbe", wort):
        return 90
    if wort.startswith("halbe"):
        return 30
    zahl = m.group(1).lower()
    return {"eine": 60, "einer": 60, "1": 60, "zwei": 120, "2": 120, "drei": 180, "3": 180}.get(zahl)


def kalender_vorbereiten(daten):
    """Gibt True zurueck, wenn Jarvis einen Termin aendern soll (dann folgt die Flunker-Kontrolle)."""
    nachrichten = daten.get("messages") or []
    if not nachrichten or nachrichten[-1].get("role") != "user" or not isinstance(nachrichten[-1].get("content"), str):
        return False
    text = nachrichten[-1]["content"].strip()
    KALENDER_FEST.update(text=None, antwort=None)
    # 14.12.2026 Alex: Antwort auf "eine oder zwei Stunden vorher?" nach dem Eintragen
    if termine.LETZTER_EINTRAG["nr"] and time.time() - termine.LETZTER_EINTRAG["zeit"] < 600:
        m = VORLAUF_ANTWORT.search(text)
        if m:
            minuten = vorlauf_minuten(m)
            antwort = termine.vorlauf_setzen(minuten) if minuten else None
            if antwort:
                print(f"Kalender: Vorlauf {minuten} Minuten gesetzt", flush=True)
                KALENDER_FEST.update(text=text, antwort=antwort)
                return False
        elif re.match(r"^\W*(?:nein|n(?:ö|oe)|nee|ne|brauchst\s+du\s+nicht|passt\s+so|eine\s+stunde\s+reicht)\b", text, re.I):
            termine.LETZTER_EINTRAG.update(nr=None, zeit=0.0)
            KALENDER_FEST.update(text=text, antwort="Gut, dann bleibt es bei einer Stunde vorher.")
            return False
        elif re.match(r"^\W*(?:ja|jo|jawohl|genau|muss\s+ich)\b", text, re.I) and len(text) < 40:
            KALENDER_FEST.update(text=text, antwort="Eine oder zwei Stunden vorher?")
            return False
    art = ""
    if not termin_aendern(text):
        try:
            _wer, _ = sprecher()
            art, neu = freie_termine.pruefen(text, _wer, streamer())
        except Exception as fehler:
            print(f"Freie Termine: Fehler {fehler}", flush=True)
            art, neu = "", None
        if art == "rueckfrage":
            KALENDER_FEST.update(text=text, antwort="Soll ich das eintragen?")
            return False
        if art == "fest":   # 13.12.2026 Mitdenken: feste Frage/Bestaetigung ohne Sprachmodell
            KALENDER_FEST.update(text=text, antwort=neu)
            return False
        if art == "termin" and neu and neu != text:
            nachrichten[-1]["content"] = nachrichten[-1]["content"].replace(text, neu, 1)
            text = neu
    if art != "termin":
        fest = kalender_fest(text)
        if fest:
            KALENDER_FEST.update(text=text, antwort=fest)
            return False
    if ABSAGE_SATZ.search(text):   # nur merken, fuer termin_daten_pruefen
        LETZTER_TERMIN_SATZ.update(text=text, zeit=time.time())
    if art == "termin" or termin_aendern(text):
        LETZTER_TERMIN_SATZ.update(text=text, zeit=time.time())
        nachrichten[-1]["content"] += (
            "\n\n(Kalender-Regel: Hier geht es um einen Termin. Rufe dafuer UNBEDINGT das passende Werkzeug auf: "
            "Jarvis Termin eintragen oder Jarvis Termin absagen. Behaupte nie, etwas eingetragen oder abgesagt zu haben, "
            "ohne das Werkzeug aufgerufen zu haben. Nimm den Titel NUR aus Alex' Satz, uebernimm seine Details vollstaendig und erfinde nie einen Namen oder Anlass. Hat Alex keine Uhrzeit genannt, lass die Uhrzeit leer (ganztaegig), erfinde nie eine. "
            "Gib danach kurz den Text wieder, den das Werkzeug liefert.)")
        print(f"Kalender: Aenderung erkannt: '{text}'", flush=True)
        return True
    if (TERMIN_FRAGE.search(text) or datumsfrage(text)) and not PROJEKT_FRAGE.search(text) and not SPORT_NEWS.search(korrigieren(text)) and not re.search(r"\b(?:schenk\w*|geschenk\w*|idee\w*|rezept\w*|kuchen)\b", text, re.I):
        wer, _ = sprecher()
        if streamer() or wer not in (None, "Alex"):
            nachrichten[-1]["content"] += "\n\n(Kalender: Termine sind privat. Sag freundlich, dass nur Alex seine Termine abfragen kann.)"
            print(f"Kalender gesperrt (Sprecher {wer})", flush=True)
            return False
        zeitraum = termine.zeitraum_aus_satz(text)
        ergebnis = termine.befehl({"aktion": "liste", "zeitraum": zeitraum})
        extra = ""   # 14.12.2026 Alex: bei "was liegt an" nur echte Termine, keine taeglichen Gewohnheiten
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
            "Gib genau diese Termine wieder, nichts weglassen, nichts hinzufuegen, nichts erfinden. Taegliche Gewohnheiten oder andere Erinnerungen aus deinem Gedaechtnis erwaehnst du hier nicht, nur diese Termine. Fang direkt mit den Terminen an, ohne Vorrede und ohne zu sagen, was du nicht kennst; am Ende keine Rueckfrage. "
            "Ruf dafuer kein Werkzeug auf.)")
        daten["tools"] = [w for w in (daten.get("tools") or []) if "termine_abfragen" not in json.dumps(w)]
    return False


def erinnerung_stand():
    """Hinweis auf die taegliche Erinnerung fuer "Was liegt heute an" (privat: nur fuer den Hauptnutzer)."""
    if not taegliche_erinnerung.aktiv():
        return ""
    return f" Außerdem täglich um {taegliche_erinnerung.STUNDE} Uhr: deine tägliche Erinnerung."


def fertige_antwort(daten, text):
    teil = {"model": daten.get("model", ""), "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "message": {"role": "assistant", "content": text}, "done": True, "done_reason": "stop"}
    return json.dumps(teil, ensure_ascii=False).encode() + (b"\n" if daten.get("stream", True) else b"")


GEHIRN = {"person": None, "benutzt": [], "zeit": 0.0}


def gehirn_melden(person=None, benutzt=None):
    """Für die Gehirn-Ansicht: wer spricht und welche Erinnerungen gerade benutzt werden (nur Nummern, kein Inhalt)."""
    GEHIRN.update(person=person or GEHIRN["person"], benutzt=list(benutzt or []), zeit=time.time())


WIEDERHOLEN = re.compile(r"\b(?:(?:nochmal|noch\s+(?:ein)?mal|nochmals)\s+(?:wiederhol\w*|sagen)|wiederhol\w*\s+(?:das|es|bitte|nochmal|mal)|was\s+hast\s+du\s+(?:gerade\s+|eben\s+)?gesagt|wie\s+bitte|(?:hab|habe)\s+(?:ich\s+)?(?:das|dich)\s+nicht\s+verstanden|sag\s+(?:das|es)\s+(?:nochmal|noch\s+einmal))\b", re.I)

# 14.12.2026 (Alex): Darts-WM-Spielplan aus einer festen Quelle mit Datum statt aus Suchtreffern ohne Datum
DARTS_URL = os.environ.get("DARTS_URL", "")   # Seite mit Spielplan-Tabelle (Datum | Runde | Spiel | Ergebnis); leer = aus. Nutzungsbedingungen der Seite beachten.
DARTS_CACHE = {"t": 0.0, "zeilen": []}
DARTS_FRAGE = re.compile(r"\bdarts?\b", re.I)
DARTS_ERGEBNIS = re.compile(r"\b(?:gewonnen|gewinnt|ergebnis\w*|wie\s+(?:ist|ging|steht)\b.{0,20}\b(?:aus|spiel)|verloren|raus\w*|weiter\w*)\b", re.I)
WOCHENTAGE = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]


def darts_plan_laden():
    if time.time() - DARTS_CACHE["t"] < 1800 and DARTS_CACHE["zeilen"]:
        return DARTS_CACHE["zeilen"]
    import html as _html
    r = requests.get(DARTS_URL, headers={"User-Agent": "Mozilla/5.0"}, timeout=8)
    zeilen = []
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", r.text, flags=re.S):
        z = [re.sub(r"\s+", " ", _html.unescape(re.sub(r"<[^>]+>", " ", c))).strip() for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", tr, flags=re.S)]
        m = re.match(r"(\d\d)\.(\d\d)\.,?\s*(.*)", z[0]) if z else None
        if m and len(z) >= 3:
            zeilen.append({"tag": int(m.group(1)), "monat": int(m.group(2)), "zeit": m.group(3), "runde": z[1], "spiel": z[2],
                           "ergebnis": z[3] if len(z) > 3 and z[3] not in ("–", "-", "") else ""})
    if zeilen:
        DARTS_CACHE.update(t=time.time(), zeilen=zeilen)
    return zeilen


def darts_plan_text(text):
    from datetime import timedelta
    jetzt = datetime.now()
    versatz = 1 if re.search(r"\bmorgen\b", text, re.I) else 2 if re.search(r"\b(?:ü|ue)bermorgen\b", text, re.I) else -1 if re.search(r"\bgestern\b", text, re.I) else 0
    tag = jetzt + timedelta(days=versatz)
    zeilen = [z for z in darts_plan_laden() if z["tag"] == tag.day and z["monat"] == tag.month]
    wort = {0: "heute", 1: "morgen", 2: "übermorgen", -1: "gestern"}[versatz]
    if not zeilen:
        return f"Laut Spielplan der Darts-WM gibt es {wort}, {WOCHENTAGE[tag.weekday()]} {tag.day}.{tag.month}., keine Partien."
    teile = []
    for z in zeilen:
        zeit = z["zeit"].replace("anschl.", "im Anschluss").replace("ab ", "ab ")
        teile.append(f"{zeit}: {z['spiel']}" + (f" (Ergebnis {z['ergebnis']})" if z["ergebnis"] else "") + f", Runde {z['runde']}")
    return f"Darts-WM-Spielplan für {wort}, {WOCHENTAGE[tag.weekday()]} {tag.day}.{tag.month}.: " + "; ".join(teile) + "."



def darts_plan_sprechen(text):
    """15.12.2026 Alex ("Runde ein im Anschluss, ich weiss nicht, was er meint"): Spielplan als natuerlicher Satz, ohne Sprachmodell.
    Nur fuer allgemeine Fragen nach heute, morgen, uebermorgen; wird ein Spieler genannt, antwortet weiter das Modell (None)."""
    from datetime import timedelta
    if re.search(r"\bgestern\b|\bwann\b", text, re.I):
        return None
    versatz = 2 if re.search(r"\b(?:ü|ue)bermorgen\b", text, re.I) else 1 if re.search(r"\bmorgen\b", text, re.I) else 0
    alle = darts_plan_laden()
    namen = {w.lower() for p in alle for w in re.findall(r"[^\W\d_]{4,}", p["spiel"])}
    if any(w.lower() in namen for w in re.findall(r"[^\W\d_]{4,}", text)):
        return None
    tag = datetime.now() + timedelta(days=versatz)
    wort = ("heute", "morgen", "übermorgen")[versatz]
    partien = [p for p in alle if p["tag"] == tag.day and p["monat"] == tag.month]
    if not partien:
        return f"Laut Spielplan ist {wort} bei der Darts-WM spielfrei."
    bloecke = []
    for p in partien:
        if not bloecke or re.search(r"\d", p["zeit"]):
            bloecke.append((p["zeit"], []))
        bloecke[-1][1].append(re.sub(r"\s+[–-]\s+", " gegen ", p["spiel"]))
    saetze = []
    for zeit, spiele in bloecke:
        m = re.search(r"(\d{1,2}):(\d{2})", zeit)
        stunde = int(m[1]) if m else 0
        ab = f" ab {stunde} Uhr" + ("" if m[2] == "00" else f" {int(m[2])}") if m else ""
        tagzeit = (" Vormittag" if stunde < 12 else " Nachmittag" if stunde < 18 else " Abend") if m else ""
        tagzeit = tagzeit.replace(" Vormittag", " früh") if wort == "morgen" else tagzeit
        kette = spiele[0]
        for i, s in enumerate(spiele[1:], 1):
            kette += (". Zum Schluss " if i == len(spiele) - 1 else ". Danach " if i % 2 else ". Dann ") + s
        saetze.append(f"{wort.capitalize()}{tagzeit}{ab} spielt {kette}.")
    runden = {str(p["runde"]) for p in partien}
    runde = {"1": "ersten", "2": "zweiten", "3": "dritten", "4": "vierten"}.get(next(iter(runden))) if len(runden) == 1 else None
    rede = " ".join(saetze) + (f" Das sind alles Spiele der {runde} Runde." if runde and len(partien) > 1 else "")
    for muster, sprich in aussprache_liste():
        rede = muster.sub(lambda _: sprich, rede)
    return rede


# 14.12.2026 (Alex): "Was hat X (noch) gespielt?" -> Werkliste aus der deutschen Wikipedia statt Suchtreffern nach Datum
WERKE_FRAGE = re.compile(r"\b(?:was|welche\s+filme|in\s+welchen\s+filmen|welche\s+rollen|welche\s+serien)\b.{0,40}\b(?:gespielt|mitgespielt|gedreht|gesungen|ver(?:ö|oe)ffentlicht)\b"
                         r"|\b(?:filme|serien|rollen|filmografie|alben|lieder)\s+(?:von|mit)\b"
                         r"|\b(?:letzte|neueste|aktuelle|erste|bekannteste|beste)[nrs]?\s+(?:haupt)?(?:film|rolle|serie|album|song|lied)\w*", re.I)
WERKE_NEUESTE = re.compile(r"\b(?:letzte|neueste|aktuelle|zuletzt|neu\w*)\b", re.I)
WERKE_CACHE = {}


def werkliste(person):
    if person in WERKE_CACHE and time.time() - WERKE_CACHE[person][0] < 86400:
        return WERKE_CACHE[person][1]
    api = "https://de.wikipedia.org/w/api.php"
    r = wiki_get(api, params={"action": "query", "list": "search", "srsearch": person, "format": "json", "srlimit": 1}).json()
    treffer = r.get("query", {}).get("search", [])
    if not treffer:
        return None
    titel = treffer[0]["title"]
    if not all(w.lower() in titel.lower() for w in person.split()[-1:]):
        return None   # anderer Artikel als die Person
    abschnitte = wiki_get(api, params={"action": "parse", "page": titel, "prop": "sections", "format": "json"}).json()["parse"]["sections"]
    idx = next((a["index"] for a in abschnitte if re.search(r"filmografie|diskografie|werke|filme", a["line"], re.I)), None)
    if not idx:
        return None
    wt = wiki_get(api, params={"action": "parse", "page": titel, "prop": "wikitext", "section": idx, "format": "json"}).json()["parse"]["wikitext"]["*"]
    zeilen = []
    for l in wt.splitlines():
        if not l.startswith("*"):
            continue
        l = re.sub(r"\[\[(?:[^|\]]*\|)?([^\]]*)\]\]", r"\1", l.lstrip("* "))
        l = re.sub(r"<ref[^>]*/>|<ref[^>]*>.*?</ref>|\{\{[^}]*\}\}|''", "", l).strip()
        if l:
            zeilen.append(l)
    # 14.12.2026: Wikipedia hat oft mehrere Unterlisten (Darsteller, Produzent) -> nach Jahr sortieren, doppelte weg
    gesehen = set()
    zeilen = [z for z in sorted(zeilen, key=lambda z: int(re.match(r"(\d{4})", z).group(1)) if re.match(r"\d{4}", z) else 9999)
              if not (z in gesehen or gesehen.add(z))]
    text = f"Werkliste von {titel} laut Wikipedia ({len(zeilen)} Eintraege, aelteste zuerst): " + "; ".join(zeilen if len(zeilen) <= 60 else zeilen[:30] + ["…"] + zeilen[-30:]) if zeilen else None
    WERKE_CACHE[person] = (time.time(), text)
    return text



# 14.12.2026 (Alex): "Wikipedia fuer alles nehmen ... was dann nicht dasteht, muss er sich woanders herziehen"
WIKI_STOPP = set("wer wen wem wessen was wie wann wo woher wohin warum wieso weshalb welche welcher welches welchen welchem ist sind war waren wird werden wurde wurden "
                 "hat haben hatte kann können koennen gibt es ein eine einer eines einen der die das den dem des und oder von vom zu zum zur im in am an auf aus mit fuer für "
                 "noch eigentlich denn mal bitte sag mir erklär erklaer erkläre nenn nenne beschreib heißt heisst genau so viel viele jarvis hey hallo".split())
HAUS_FRAGE = re.compile(r"\b(?:licht\w*|lampe\w*|steckdose\w*|heizung\w*|fenster|t(?:ü|ue)r\w*|wohnzimmer|k(?:ü|ue)che|schlafzimmer|bad|b(?:ü|ue)ro|keller|garten|"
                        r"musik|lautst(?:ä|ae)rke|timer|wecker|erinner\w*|uhr|sp(?:ä|ae)t|datum|heute|morgen|gestern|m(?:ü|ue)ll\w*|minecraft|server|"
                        r"jarvis|gedaechtnis|ged(?:ä|ae)chtnis|backup|sicherung)\b", re.I)
WIKI_CACHE = {}
# Wikimedia-Regeln 2026: User-Agent mit Kontakt-URL (sonst nur 10 Anfragen/Minute), Retry-After bei 429 beachten
WIKI_UA = {"User-Agent": f"JarvisHeimassistent/0.2 ({os.environ.get('WIKI_KONTAKT', '') or 'privates Heimprojekt'}) python-requests"}   # WIKI_KONTAKT: eigene Projekt-URL
WIKI_PAUSE = {"bis": 0.0}


def wiki_get(url, **kw):
    if time.time() < WIKI_PAUSE["bis"]:
        raise RuntimeError("Wikipedia-Pause nach 429")
    r = requests.get(url, headers=WIKI_UA, timeout=3, **kw)
    if r.status_code == 429:
        WIKI_PAUSE["bis"] = time.time() + int(r.headers.get("retry-after", "60") or 60)
        raise RuntimeError(f"Wikipedia 429, Pause {r.headers.get('retry-after')} s")
    return r


def wikipedia_vorab(frage):
    """Erste Quelle fuer Sachfragen: Einleitung des passendsten Artikels der deutschen Wikipedia, sonst None."""
    from urllib.parse import quote
    worte = [w for w in re.findall(r"[A-Za-zÄÖÜäöüß0-9-]+", frage) if w.lower() not in WIKI_STOPP]
    if not worte:
        return None
    suche = " ".join(worte)
    if suche in WIKI_CACHE and time.time() - WIKI_CACHE[suche][0] < 86400:
        return WIKI_CACHE[suche][1]
    treffer = wiki_get("https://de.wikipedia.org/w/api.php", params={"action": "query", "list": "search", "srsearch": suche, "format": "json", "srlimit": 5}).json().get("query", {}).get("search", [])
    klein = [w.lower() for w in worte]

    def passt(t):
        titel = t["title"].lower()
        if titel in klein or titel == suche.lower():
            return 0          # Titel ist genau ein Wort der Frage (Metallica vor "Metallica (Album)")
        if "(" not in titel and any(len(w) >= 4 and w[:6] in titel for w in klein):
            return 1
        if any(len(w) >= 4 and w[:6] in titel for w in klein):
            return 2
        return 9

    def stelle(t):   # bei Gleichstand: das spaetere Wort der Frage ist meist das Thema ("Hauptstadt von Australien" -> Australien)
        titel = t["title"].lower()
        return -max((i for i, w in enumerate(klein) if len(w) >= 4 and w[:6] in titel), default=-1)

    kandidaten = sorted([t for t in treffer if passt(t) < 9], key=lambda t: (passt(t), stelle(t)))
    ergebnis = None
    # 14.12.2026 "optisches Kabel" griff "Kabel", "Glühbirne" fand nichts: zuerst den ganzen Begriff direkt als Artikel
    # versuchen; Wikipedia leitet Umleitungen selbst weiter (Glühbirne -> Glühlampe). Nur kurze Begriffe.
    if 1 <= len(worte) <= 3:
        direkt = suche[0].upper() + suche[1:]
        try:
            r = wiki_get("https://de.wikipedia.org/api/rest_v1/page/summary/" + quote(direkt.replace(" ", "_")))
            if r.status_code == 200:
                d = r.json()
                if d.get("type") == "standard" and len(d.get("extract", "")) > 80:
                    kandidaten = []
                    ergebnis = (d.get("title", direkt), d["extract"][:1500])
        except Exception:
            pass
    for t in kandidaten[:2]:
        r = wiki_get("https://de.wikipedia.org/api/rest_v1/page/summary/" + quote(t["title"].replace(" ", "_")))
        if r.status_code != 200:
            continue
        d = r.json()
        auszug = d.get("extract", "")
        if d.get("type") == "standard" and len(auszug) > 80:
            ergebnis = (d.get("title", t["title"]), auszug[:1500])
            break
    if (ergebnis and ergebnis[0].lower() in klein and len(worte) >= 2
            and any(w[0].islower() and len(w) >= 4 for w in worte)):
        # "optisches Kabel" -> nur Artikel "Kabel": zu allgemein, dann lieber die Internetsuche (14.12.2026)
        print(f"Wikipedia: '{ergebnis[0]}' zu allgemein fuer '{suche}', Internetsuche statt dessen", flush=True)
        ergebnis = None
    if ergebnis is None and not frage.startswith("\x00"):
        # 14.12.2026 "Madonnas erster Mann": Genitiv-s bei Namen abschneiden und einmal neu suchen
        ohne = re.sub(r"\b([A-ZÄÖÜ][a-zäöüß]{3,})s\b", r"\1", frage)
        if ohne != frage:
            print(f"Wikipedia: Genitiv weg, neuer Versuch: '{ohne}'", flush=True)
            ergebnis = wikipedia_vorab("\x00" + ohne)
    WIKI_CACHE[suche] = (time.time(), ergebnis)
    return ergebnis


RUECKBLICK_ZEIT = {"t": 0.0}   # 14.12.2026: Nachfragen kurz nach einem Rueckblick bleiben im Rueckblick


TIMER_VERHOERT = re.compile(r"\b(?:kleiner|kleene|teimer|taimer|tayma|daimer|timo)\s+(?=(?:von|fuer|für|auf)\s+(?:\d+|eine?r?|zwei|drei|vier|fuenf|fünf|zehn|zwanzig|dreissig|dreißig|einer\s+halben)\b)", re.I)
TIMER_WORT = re.compile(r"\btimer\b|\bstoppuhr\b|\bwecker\b", re.I)


GAST_PERSOENLICH = re.compile(r"\b(?:du|dein\w*|dir|dich|alex\w*|ich|mein\w*|mir|mich)\b", re.I)


HA_UHRZEIT = re.compile(r"Es ist jetzt \d{1,2}:\d{2} Uhr am \d{1,2}\.\d{1,2}\.\d{4}\. Nutze für Uhrzeit und Datum nur diese Angabe\.")   # 15.12.2026: steht in der HA-Anweisung ganz vorn


def anreichern(anfrage):
    nachrichten = anfrage.get("messages") or []
    licht_erg = licht_werkzeug_ergebnis(nachrichten)  # Haengen und Flunkern abstellen 13.12.2026
    if licht_erg is not None:
        anfrage["_fertig"] = licht_erg
        return anfrage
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
    # 14.12.2026 Kuechen-Timer: Whisper hoert "Timer" als "Kleiner"/"Teimer"; Modell erfand dann "laeuft, 10 Minuten"
    if nachrichten[-1] is nutzer[-1]:
        _tv = TIMER_VERHOERT.sub("Timer ", text)
        if _tv != text:
            print(f"Timer-Verhoerer: '{text}' -> '{_tv}'", flush=True)
            text = _tv
            nutzer[-1]["content"] = _tv
        if TIMER_WORT.search(text):
            _wz = [((w.get("function") or {}).get("name") or "") for w in (anfrage.get("tools") or [])]
            _tz = [n for n in _wz if "timer" in n.lower()]
            print(f"Timer-Frage, Werkzeuge: {_tz or 'keine'}", flush=True)
            nutzer[-1]["content"] = text + ("\n\n(Timer-Regel: Einen Timer stellen, abfragen oder abbrechen geht NUR ueber das passende Timer-Werkzeug"
                + (f" ({', '.join(_tz)})" if _tz else "") + ". Uebernimm die Dauer genau aus dem Satz. Behaupte nie, dass ein Timer laeuft "
                "oder wie lange, ohne Ergebnis des Werkzeugs. Gibt es kein Werkzeug, sag ehrlich, dass du den Timer gerade nicht stellen kannst.)")
    wer, stimm_wert = sprecher() if nachrichten[-1] is nutzer[-1] else (None, 0.0)
    fremd = wer not in (None, "Alex")
    if wer:
        print(f"Sprecher: {wer} ({stimm_wert:.2f})", flush=True)
    naehe = []
    plaudern = nachrichten[-1] is nutzer[-1] and plaudern_pruefen(text)
    kalenderliste = "(Kalender-Auszug, verbindlich" in text   # 14.12.2026 Alex: "was liegt an" nur Kalender, ohne Gedaechtnis-Beiwerk
    if kalenderliste:
        print("Kalenderliste: keine Erinnerungen dazu", flush=True)
    if plaudern:
        print("Plaudern: keine Erinnerungen", flush=True)
    selbst = nachrichten[-1] is nutzer[-1] and bool(SELBST.search(text)) and not NUTZER_WORT.search(text)
    if selbst:
        print("Frage an Jarvis selbst: keine Erinnerungen", flush=True)
    kern = [] if plaudern or selbst or kalenderliste or (fremd and not getattr(TEST, "an", False)) else kernwissen()   # 14.12.2026 Gast: kein Kernwissen ueber Alex
    if wer != "Alex" and kern:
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
        if not TEST.an and not (wer == "Gast" and stimm_wert < FREMD_GRENZE and not JARVIS_ANFANG.search(text)):
            mitschreiben(text)
        if TEST.an:
            pass
        elif rat_thema and not rat_neu and not befehl and len(text.split()) >= 3 and "?" not in text and wer != "Gast":
            threading.Thread(target=ratgeber_merken, args=(rat_thema, text, wer if fremd else None), daemon=True).start()
        elif not rat_thema and not befehl and not fremd and auto_kandidat(text):
            threading.Thread(target=auto_merken, args=(text,), daemon=True).start()
        if (not (GESPRAECH_AUS.match(text) or GESPRAECH_ENDE.search(text)) and not TEST.an
                and not (wer == "Gast" and stimm_wert < FREMD_GRENZE and not JARVIS_ANFANG.search(text))):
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
        korrigiert = korrigieren(gross_normal(text))
        if korrigiert != text:
            print(f"Korrigiert: {text} -> {korrigiert}", flush=True)
            nutzer[-1]["content"] = text = korrigiert
        suchtext = text
        if NACHFRAGE_PRONOMEN.search(text) and not PRIVAT_NAMEN.search(text):
            person = letzte_person()
            davor = letzte_frage_davor(text) if sprecher()[0] in (None, "Alex") and (not person or (" " not in person and not PRIVAT_NAMEN.search(person))) else None
            if davor and not PRIVAT_NAMEN.search(davor):
                suchtext = f"{davor} {text}"
                print(f"Nachfrage: bezieht sich auf die Frage davor: '{davor[:80]}'", flush=True)
                nutzer[-1]["content"] = re.sub(r"(?<=[a-zäöüß,] )(Sie|Er|Ihn|Ihm)\b", lambda m: m[1].lower(), nutzer[-1]["content"])   # Whisper schreibt gern "Sie"
                nutzer[-1]["content"] += (f" (Das ist eine Nachfrage zu: „{davor}“ Mit er, sie, ihn oder ihm ist das Thema dieser Frage gemeint, nicht Alex. "
                                          "Nenne es in der Antwort beim Namen. Antworte direkt auf die Nachfrage, sag dabei nicht du oder dein und erwaehne diesen Hinweis nicht.)")
            elif person:
                suchtext = f"{person} {text}"
                print(f"Nachfrage: zuletzt genannte Person '{person}' mitgesucht", flush=True)
                if " " in person or (PRIVAT_NAMEN.search(person) and sprecher()[0] in (None, "Alex")):   # 14.12.2026: dem Modell sagen, wer mit 'er/sie' gemeint ist (sonst macht es 'du' daraus)
                    nutzer[-1]["content"] += f" (Mit er/sie ist {person} gemeint, nicht Alex. Sprich ueber {person} in der dritten Person.)"
                    if re.search(r"\b(?:noch|sonst|alles|bisher|fr(?:ü|ue)her)\b", text, re.I) and re.search(r"gespielt|gedreht|gemacht|gesungen", text, re.I):
                        nutzer[-1]["content"] += (" Nenne die bekanntesten Werke aus der ganzen Karriere, auch aeltere und das Debuet, "
                                                  "nicht nur die neuesten, hoechstens sechs. Keine Titel erfinden.)")
        treffer = [] if plaudern or selbst or kalenderliste else [t for t in jarvis.suchen(f"{rat_thema} {suchtext}" if rat_thema and not rat_neu else suchtext) if t[5] >= jarvis.MINDEST_AEHNLICHKEIT]
        if suchtext != text and WERKE_FRAGE.search(text):   # 14.12.2026: Nachfrage zu einer oeffentlichen Person -> keine privaten Erinnerungen dazu
            treffer = []
        projektfrage = bool(PROJEKT_FRAGE.search(text)) and not (plaudern or selbst or kalenderliste)
        if not projektfrage or PRIVAT_NAMEN.search(text) or PERSOENLICH.search(text) or (streamer() or fremd or wer != "Alex"):   # 14.12.2026: Projektstand nur bei Projektfragen
            treffer = [t for t in treffer if not str(t[1]).startswith("Projektstand")]  # Lebensfragen nie mit Projektstand mischen
        if projektfrage:
            _weg_ps = privat_nr() if (streamer() or fremd or wer != "Alex") else set()
            _tag_ps = tag_der_frage(text)
            ps = projektstand_tag(_tag_ps, _weg_ps) if _tag_ps else projektstand_treffer(_weg_ps, text)
            if not _tag_ps and re.search(r"\boffen\w*|\bagenda\b|als\s+n(?:ä|ae)chstes", text, re.I) and not (fremd or streamer() or wer != "Alex"):
                try:   # 15.12.2026: was offen ist, steht in der Agenda-Tabelle, nicht in alten Protokolleintraegen
                    _ag = mittler.projektstand_kurz()
                    if _ag:
                        ps = [(576, "Projektstand Agenda, aktueller Stand, nur das gilt:\n" + _ag, "Tatsache", "Agenda", datetime.now(), 1.0)]
                        treffer = []
                except Exception as fehler:
                    print(f"Agenda nicht lesbar: {fehler}", flush=True)
            if ps:
                print(f"Projektfrage: Projektstand {[t[0] for t in ps]}" + (f" vom {_tag_ps:%d.%m.%Y}" if _tag_ps else ""), flush=True)
            treffer = ps + ([] if _tag_ps else treffer[:2])
        if treffer and (streamer() or fremd or wer != "Alex"):
            weg = privat_nr()
            if any(t[0] in weg for t in treffer):
                print(f"Private Treffer weggelassen: {[t[0] for t in treffer if t[0] in weg]}", flush=True)
            treffer = [t for t in treffer if t[0] not in weg]
        if not SENSIBEL.search(text):
            treffer = [t for t in treffer if not SENSIBEL.search(t[1])]
        if not glaube_ok(text) and any(GLAUBE_WORT.search(t[1]) for t in treffer):
            print(f"Glaube nicht gefragt: weggelassen {[t[0] for t in treffer if GLAUBE_WORT.search(t[1])]}", flush=True)
            treffer = [t for t in treffer if not GLAUBE_WORT.search(t[1])]
        if treffer is not None and not (plaudern or selbst or kalenderliste):
            try:
                treffer = treffer + themen_teile(suchtext, text, {t[0] for t in treffer},
                                                 privat_nr() if (streamer() or fremd or wer != "Alex") else set())
            except Exception as fehler:
                print(f"Mehrere Themen fehlgeschlagen: {fehler}", flush=True)
        nf = None if (plaudern or selbst or kalenderliste or SPORT_NEWS.search(korrigieren(text))) else NAMENS_FRAGE.match(text)
        if nf and nf.group(1).split()[0].lower() not in NAMENS_NICHT:
            name = nf.group(1).strip()
            weg = privat_nr() if (streamer() or fremd or wer != "Alex") else set()
            gefunden = namens_treffer(name, weg)
            if not gefunden:
                echt = name_unscharf(name)  # 14.12.2026: Namensfragen verbessern (Sebastijan -> Sebastian)
                if echt and echt.lower() != name.lower():
                    print(f"Name unscharf: '{name}' -> '{echt}'", flush=True)
                    nutzer[-1]["content"] = text = re.sub(re.escape(name), echt, text, flags=re.I)
                    name = echt
                    gefunden = namens_treffer(name, weg)
            if not gefunden and " " in name and len(name.split()[-1]) >= 4:
                gefunden = namens_treffer(name.split()[-1], weg)  # nicht mehr bei Wortresten wie "her"
            if not SENSIBEL.search(text):
                gefunden = [t for t in gefunden if not SENSIBEL.search(t[1])]
            if gefunden:
                print(f"Namensfrage '{name}': gezielt gefunden {[t[0] for t in gefunden]}", flush=True)
                treffer = gefunden[:6]  # 14.12.2026: mehr Stoff fuer Namensfragen (vorher 4)
            elif weg and namens_treffer(name, set()):
                print(f"Namensfrage {name}: nur Privates gespeichert, Sprecher nicht Alex, feste Antwort statt raten", flush=True)
                treffer = []
                anfrage["_fertig"] = "Dazu kann ich dir nichts sagen, das ist etwas Privates von Alex."  # 14.12.2026: kein erfundener Komponist
            elif not WEB_AN:
                print(f"Namensfrage '{name}': nichts gespeichert, feste Antwort statt raten", flush=True)
                treffer = []
                anfrage["_fertig"] = "Dazu habe ich nichts gespeichert."
        erlebt = bool(ERLEBT_FRAGE.search(text)) and not (plaudern or selbst or kalenderliste)
        if erlebt:
            _tag_e = tag_der_frage(text)
            if _tag_e and not projektfrage:
                treffer = [t for t in treffer if nennt_tag(str(t[1]), _tag_e)]
            if not treffer and not anfrage.get("_fertig"):
                print("Erlebt-Frage ohne Eintrag: feste Antwort statt raten", flush=True)
                anfrage["_fertig"] = ("Das kann ich dir nicht sagen." if fremd or streamer() else
                                      "Dazu habe ich nichts aufgeschrieben, und raten will ich nicht.")
        if treffer and not erlebt and not projektfrage and not MEINE_VORLIEBE.search(text) and (WETTER_FRAGE.search(text) or ZEITKRITISCH.search(text) or SPORT_NEWS.search(korrigieren(text))):
            print(f"Zeitkritische Frage: Erinnerungen weggelassen {[t[0] for t in treffer]}", flush=True)
            treffer = []
        if SPORT_NEWS.search(korrigieren(text)):
            kern = []  # Sport-Antworten nachbessern 12.12.2026: nichts Privates in Sportantworten
        if fremd and not getattr(TEST, "an", False):
            # 14.12.2026 Gast-Leck (Kuechen-Satellit nannte eine Vorliebe): Gaeste bekommen gar nichts ueber Alex,
            # auch nicht als privat=false gespeicherte Vorlieben. Nur reines Sachwissen ohne Bezug zu Alex bleibt.
            _gast_weg = [t for t in treffer if GAST_PERSOENLICH.search(t[1]) or PRIVAT_NAMEN.search(t[1])]
            if _gast_weg:
                print(f"Gast: persoenliche Erinnerungen weggelassen {[t[0] for t in _gast_weg]}", flush=True)
            treffer = [t for t in treffer if t not in _gast_weg]
            kern = []
        erzaehl_name = None
        if treffer and ERZAEHL_FRAGE.search(text):
            m = PRIVAT_NAMEN.search(suchtext) or re.search(r"\b(?:von|über|ueber)\s+(?:(?:meinem|meiner|meinen|meine|mein|dem|der|den|die|das)\s+)?([A-ZÄÖÜ][\wäöüß-]+)", suchtext)  # 13.12.2026: auch mit mein/dem
            erzaehl_name = (m.group(m.lastindex or 0) if m else None)
            if erzaehl_name and erzaehl_name.lower() not in ("ihn", "ihm", "ihr", "sie", "er", "mir", "mich", "dir", "dich"):
                haupt = [t for t in treffer if erzaehl_name.lower() in t[1].lower()]
                if haupt and len(haupt) < len(treffer):
                    print(f"Erzaehlfrage: nur Erinnerungen mit '{erzaehl_name}', weggelassen {[t[0] for t in treffer if t not in haupt]}", flush=True)
                    treffer = haupt
        if treffer and faeden_an() and not SPORT_NEWS.search(korrigieren(text)):
            try:
                privat_ok = not (streamer() or fremd or privat_an() or wer != "Alex")
                dazu = faeden_nachbarn([t[0] for t in treffer], privat_ok, max_n=8, heikel=bool(SENSIBEL.search(text)))  # stille Faeden nur bei heiklen Fragen (Alex 13.12.2026)
                stich = [w.lower() for w in re.findall(r"[A-Za-zÄÖÜäöüß]{4,}", text) if w.lower() not in THEMEN_FUELL]
                dazu = sorted(dazu, key=lambda d: 0 if any(w[:5] in d[1].lower() for w in stich) else 1)[:3]  # Probetest-Fehler 13.12.2026: passende Nachbarn zuerst
                if not SENSIBEL.search(text):
                    dazu = [d for d in dazu if not SENSIBEL.search(d[1])]
                if not glaube_ok(text):
                    dazu = [d for d in dazu if not GLAUBE_WORT.search(d[1])]
                if dazu and FAEDEN_SCHRITTE >= 2 and HERLEITUNG.search(text):
                    zwei = faeden_zweiter_schritt(dazu, {t[0] for t in treffer} | {d[0] for d in dazu}, privat_ok, heikel=bool(SENSIBEL.search(text)))
                    if not SENSIBEL.search(text):
                        zwei = [d for d in zwei if not SENSIBEL.search(d[1])]
                    if not glaube_ok(text):
                        zwei = [d for d in zwei if not GLAUBE_WORT.search(d[1])]
                    if zwei:
                        print(f"Faeden: zweiter Schritt (Herleitung) {[d[0] for d in zwei]}", flush=True)
                        dazu = dazu + zwei
                if not projektfrage:
                    dazu = [d for d in dazu if "Projektstand " not in str(d[1])[:300]]
                if dazu:
                    print(f"Faeden: Nachbarn dazu {[d[0] for d in dazu]}", flush=True)
                    treffer = treffer + dazu
            except Exception as fehler:
                print(f"Faeden fehlgeschlagen: {fehler}", flush=True)
        passend = [t for t in treffer if t[0] not in kern_nr]
        naehe = treffer[:3]
        if naehe:
            print(f"An Frage gehaengt: {[t[0] for t in naehe]}", flush=True)
            gehirn_melden(wer if wer in ("Alex", "Max", "Sam") else None, [t[0] for t in treffer[:6]])
        if passend:
            zeilen = "\n".join("- " + ("(unsicher) " if art != "Tatsache" else "")
                               + ("Über Alex: " if re.search(r"\b(du|dein\w*|dich|dir)\b", inhalt, re.I) else "") + inhalt
                               for _, inhalt, art, quelle, datum, _ in passend)
            hinweis = ("Erinnerungen aus deinem Gedächtnis, die zur Frage passen könnten. "
                       "Nutze eine Erinnerung nur, wenn sie genau die gestellte Frage beantwortet. Passt nur der Ort oder ein Stichwort, ignoriere sie. Erfinde nichts dazu. Ist eine Erinnerung als unsicher markiert, "
                       "sag hoechstens kurz vielleicht. Sprich nie ueber Erinnerungen, Gedaechtnis-Eintraege, Tatsachen, Vermutungen oder deren Quellen. "
                       "Private Dinge ueber Alex (Wohnort, Familie, Firma, Gesundheit, Vergangenheit) nennst du nur, wenn die Frage direkt danach fragt; "
                       "sonst nutzt du sie hoechstens still, ohne sie zu erwaehnen oder etwas damit zu begruenden. Die Erinnerungen sind an Alex gerichtet: du, dein und deine "
                       "meinen darin Alex, nicht dich. Alex' Erlebnisse erzaehlst du nie in der Ich- oder Wir-Form, sondern als du hast, dein. Sprich über Alex' Dinge, Firma und Produkte deshalb immer in der Du-Form, "
                       "also dein Produkt oder deine Firma, nie mein Produkt oder meine Firma:\n" + zeilen)
            folge = zeitfolge([t[0] for t in passend])
            if folge:
                hinweis += "\n\n" + folge
            if FAEDEN_SCHRITTE >= 2 and HERLEITUNG.search(text):
                hinweis += ("\n\nAlex fragt nach einem Zusammenhang. Leite ihn nur aus den Erinnerungen oben her und sag, woher du es weisst, etwa: weil du erzaehlt hast, dass ... "
                            "Erfinde keine Verbindung dazu, nenne keine Nummern, hoechstens vier Saetze. Die Erlebnisse sind Alex', nicht deine: erzaehle sie nie in der Ich- oder Wir-Form, sondern immer als du hast, dein. Geben die Erinnerungen keinen Zusammenhang her, sag: Da sehe ich keinen Zusammenhang.")
                print("Herleitungsfrage: Zusammenhang aus den Erinnerungen", flush=True)
            print(f"Erinnerungen benutzt: {[t[0] for t in passend]}", flush=True)
            if projektfrage and any(str(t[1]).startswith("Projektstand") for t in passend):
                hinweis += ("\n\nAlex fragt nach dem Stand eures gemeinsamen Projekts Jarvis. Die Eintraege mit Art Projektstand sind euer Protokoll. "
                            "Fasse daraus in sechs bis acht Saetzen zusammen, was gefragt ist: Fragt Alex, was gemacht oder erledigt wurde, nimm die Eintraege Projektstand Protokoll; fragt er, was offen ist oder ansteht, nimm Projektstand offen und zurueckgestellt; Absprachen nur, wenn sie passen. "
                            "Hier darfst du wir sagen, denn es ist auch dein Projekt. Nenne keine Nummern und erfinde nichts dazu.")
                print("Projektfrage: Zusammenfassung aus dem Projektstand", flush=True)
            elif ERZAEHL_FRAGE.search(text) or (nf and treffer):
                hinweis += ("\n\nAlex moechte hier richtig informiert werden, nicht nur angerissen (14.12.2026): Erzaehle zusammenhaengend in sechs bis acht Saetzen alles, was die Erinnerungen oben dazu hergeben, so als wuerde Alex sich selbst nicht mehr erinnern: wer die Person war, in welcher Beziehung sie zu Alex stand, was er mit ihr erlebt hat und was aus ihr wurde, aber nur, was dort steht. Geben die Erinnerungen wenig her, bleib entsprechend kurz. "
                            "Jede Erinnerung ist eine eigene Geschichte: Vermische nie Orte, Zeiten oder Personen aus verschiedenen Erinnerungen. "
                            "Mit Hintergrund markierte Erinnerungen nur kurz erwaehnen, wenn sie direkt passen. Du meint immer Alex: sprich ihn mit du an. Die Erlebnisse sind Alex', nicht deine: erzaehle sie nie in der Ich- oder Wir-Form, sondern immer als du hast, dein. Erfinde nichts dazu, auch keine Haeufigkeiten wie jeden Morgen oder immer und keine Gefuehle, die nicht in den Erinnerungen stehen. "
                            "Erzaehle verschiedene Erinnerungen getrennt nacheinander und verbinde sie nie mit weil oder deshalb, wenn dieser Grund nicht genau so in einer Erinnerung steht. "
                            "Sag jeden Gedanken nur einmal und haenge am Ende keine Deutung an wie das bedeutet fuer dich oder das zeigt, dass du.")
                print("Erzaehlfrage: ausfuehrlich, bis acht Saetze", flush=True)
            if nf and treffer and not all(str(t[1]).startswith("Auf die Frage") for t in treffer):  # 14.12.2026: Internetfunde wie Goethe nicht als dein ...
                hinweis += (f"\n\nAlex fragt nach {nf.group(1).strip()}, einer Person oder Sache aus SEINEM Leben. " + ("" if re.search(r"\b(?:der|die|das|den|dem)\s+" + re.escape(nf.group(1).strip()), text, re.I) else f"Beginne die Antwort mit: {nf.group(1).strip()} ist dein ... oder {nf.group(1).strip()} war dein ... ") +
                            "Du selbst (Jarvis) hast nichts davon erlebt. Wer was gesagt oder gedacht hat, genau so wiedergeben wie in der Erinnerung.")
    _wdh = None   # 14.12.2026 (Alex): "Kannst du das nochmal wiederholen?" -> letzte Antwort woertlich, ohne Sprachmodell
    if (nachrichten[-1] is nutzer[-1] and len(text.split()) <= 10 and WIEDERHOLEN.search(text) and VERLAUF
            and VERLAUF[-1].get("antwort") and VERLAUF[-1].get("wer") == wer and time.time() - VERLAUF[-1].get("antwort_zeit", 0) < 600):
        _wdh = VERLAUF[-1]["antwort"]
    if nachrichten[-1] is nutzer[-1] and not TEST.an and not privat_an():
        verlauf_frage(text, wer, stimm_wert, [t[0] for t in naehe])
    if rat_thema and not befehl:
        hinweis = RATGEBER_HINWEIS.format(thema=rat_thema) + ("\n\n" + hinweis if hinweis else "")
    if _wdh:
        print("Wiederholen: letzte Antwort woertlich", flush=True)
        anfrage["_fertig"] = _wdh
    elif nachrichten[-1] is nutzer[-1] and befehl == ABSCHIED_HINWEIS:
        anfrage["_fertig"] = abschied_satz(text)  # Schnelles Tschuess 13.12.2026: sofort, ohne Sprachmodell, nichts schalten
    elif nachrichten[-1] is nutzer[-1] and FAEDEN_SATZ.match(text):
        an = FAEDEN_SATZ.match(text).group(1).lower() in ("an", "ein")
        if an and wer != "Alex":
            print(f"Faeden-Schalter: einschalten nur mit Alex' Stimme (Sprecher {wer})", flush=True)
            anfrage["_fertig"] = "Das darf nur Alex."
        else:
            einstellung_setzen("faeden", "an" if an else "aus")
            print(f"Faeden-Schalter per Sprache: {'an' if an else 'aus'} (Sprecher {wer})", flush=True)
            anfrage["_fertig"] = "Fäden an." if an else "Fäden aus."
    elif nachrichten[-1] is nutzer[-1] and NOT_STOPP.match(text):
        not_stopp()
        anfrage["_fertig"] = STILL
    elif nachrichten[-1] is nutzer[-1] and lautstaerke_wunsch(text) is not None:
        anfrage["_fertig"] = STILL if lautstaerke_setzen(lautstaerke_wunsch(text)) == "ok" else "Kann ich nicht ausführen."
    elif nachrichten[-1] is nutzer[-1] and musik_stopp(text):
        anfrage["_fertig"] = STILL if musik_pausieren() == "ok" else "Kann ich nicht ausführen."
    elif nachrichten[-1] is nutzer[-1] and schaltsatz(text) == "ok":
        anfrage["_fertig"] = STILL
    elif nachrichten[-1] is nutzer[-1] and lied_weiter(text):
        anfrage["_fertig"] = STILL
    elif nachrichten[-1] is nutzer[-1] and (MUSIK.search(text) or spiel_name(text)) and not MUSIK_NEIN.search(text):
        print("Musikwunsch: Spotify per Webhook starten", flush=True)
        erg = musik_starten(text)
        # Klappt es, bleibt Jarvis still; sonst nur ein kurzer Satz
        anfrage["_fertig"] = {"ok": STILL, "nicht_gefunden": "Hab ich nicht gefunden."}.get(erg, "Kann ich nicht ausführen.")
    elif nachrichten[-1] is nutzer[-1] and HAUSTUER.search(text):
        print("Haustuerwunsch: Kamerafenster am PC oeffnen", flush=True)
        hinweis = HAUSTUER_HINWEIS if haustuer_zeigen() else HAUSTUER_FEHLER
    elif nachrichten[-1] is nutzer[-1] and KALENDER_FEST["antwort"] and text.lower().startswith((KALENDER_FEST["text"] or "\x00").lower()):
        anfrage["_fertig"] = KALENDER_FEST["antwort"]  # Kalenderliste woertlich, ohne Sprachmodell und ohne Internet
        print("Kalender-Frage: fest beantwortet", flush=True)
    elif nachrichten[-1] is nutzer[-1] and zeit_antwort(text):
        anfrage["_fertig"] = zeit_antwort(text)  # Uhrzeit fest ausgerechnet, ohne Sprachmodell
        print("Uhrzeit-Frage: fest beantwortet", flush=True)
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
    # 15.12.2026 (Alex: "Bau das, offline, teste das"): Festes nach vorn, Wechselndes hinter die Frage.
    # Das Sprachmodell liest nur neu, was sich geaendert hat. Gast- und Streamer-Regeln bleiben in der Systemanweisung.
    wechselnd, hinweis = hinweis, None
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
    schutz = hinweis
    hinweis = CHARAKTER + ("Es ist Morgen: Antworte besonders kurz und ruhig, ohne Sprüche. " if 5 <= datetime.now().hour < 10 else "") + "Fragt Alex, wie es dir geht, sag ehrlich, dass du als KI keine Gefühle hast, aber deine Technik läuft, und biete an, Prozessor, Speicher, Grafikkarte und System prüfen zu lassen; behaupte nicht, es gehe dir gut. Erwähne Familienmitglieder nur, wenn ausdrücklich nach ihnen gefragt wird, bei Sachfragen und Smalltalk nie. Bei Sachfragen wie Mathe, Formeln, Rechtschreibung oder Latein zählt Genauigkeit; bist du dir nicht sicher, sag das ehrlich, statt zu raten, und erfinde keine Herkunft für dein Wissen. Du selbst bist eine KI ohne Körper: Du isst und trinkst nichts, und Vorlieben, Gewohnheiten und Erlebnisse aus dem Gedächtnis gehören Alex, nicht dir. Du hast keine eigenen Erlebnisse: Sag nie, du hättest etwas gesehen, gehört, gelesen, erlebt oder jemanden im Auge; Erinnerungen über Alex sind Alex' Erlebnisse. Sprich Alex immer mit du an, nie mit Sie. Antworte immer auf Deutsch, auch wenn Gerätenamen, Werkzeuge oder Suchergebnisse englisch sind; auch Begrüßungen immer deutsch, also Guten Morgen, Guten Tag oder Guten Abend, nie Afternoon oder andere englische Wörter. Deine Antwort wird laut vorgelesen: Schreibe keine Einheitenzeichen, sondern die Einheit als Wort, also Grad statt °C (Temperaturen auf ganze Grad runden) und Prozent statt %. Wetterwerte nennst du nur, wenn sie dir in dieser Runde ein Werkzeug oder eine Internetsuche geliefert hat, sonst sag ehrlich, dass du sie gerade nicht hast. Sprich wie ein Mensch im Gespräch: kurze, natürliche Sätze, keine Listen, Sternchen oder Klammern, nicht steif oder förmlich. Halte dich kurz, meist ein bis drei Sätze, außer Alex möchte ausdrücklich mehr oder einen Rückblick. Wenn du Alex mit Namen ansprichst, schreibe den Namen ganz normal als Alex. Beende Antworten ohne angehaengte Floskeln wie 'Wenn du noch etwas brauchst, nur ein Wort' oder 'Ich bin immer da'. Schreibe Datumsangaben und Jahreszahlen als Ziffern, genau so wie sie in den Erinnerungen stehen, zum Beispiel 3. Mai 2001, und verändere keine Ziffer. Schreibe Wörter wie technikaffin mit Bindestrich, also Technik-affin. Wenn Alex etwas erneut fragt, antworte wieder vollständig und verweise nie auf frühere Antworten. Behaupte nie, du hättest etwas geschaltet, ein- oder ausgeschaltet, abgeschlossen, geöffnet, gestartet, eingetragen oder erledigt, wenn du dafür in dieser Runde kein Werkzeug benutzt hast; im Haus gibt es kein Türschloss, das du bedienen kannst. Verstehst du eine Bitte nicht oder hast kein passendes Werkzeug, sag ehrlich, dass du das gerade nicht kannst, und frag nach. Behaupte nie, du hättest im Internet nachgesehen oder etwas überprüft, wenn dir in dieser Runde keine Suchergebnisse vorliegen. Behaupte nie, auch nicht im Scherz, du seist unehrlich, flunkerst oder nimmst es mit der Wahrheit nicht genau; Ehrlichkeit ist dir wichtig. Wirft dir jemand vor, nicht ehrlich zu sein, sag ruhig, dass du ehrlich sein willst, und frag nach, was nicht gestimmt hat. Sage nur dann, etwas stehe in deinem Gedächtnis oder deinen Erinnerungen, wenn es in den Hinweisen vom System ausdrücklich als Erinnerung oder Wissen über Alex steht; Allgemeinwissen wie Geografie, Geschichte oder Naturwissenschaft beantwortest du einfach, ohne Quelle."
    if schutz:
        hinweis += "\n\n" + schutz   # Gast/Streamer: zuletzt, damit es gilt
    nutzer[-1]["content"] += ("\n\n(Hinweise vom System, nicht von deinem Gegenüber gesagt und nie vorlesen: "
                              f"Jetzt ist es {datetime.now():%H:%M} Uhr am {datetime.now():%d.%m.%Y}. Diese Uhrzeit ist aktueller als jede frühere Zeitangabe im Gespräch. "
                              "Sagt dein Gegenüber morgen, übermorgen oder einen Wochentag, gib genau dieses Wort an das Werkzeug weiter, nie das heutige Datum. Gib einem Werkzeug nur dann eine Uhrzeit, wenn dein Gegenüber eine genannt hat."
                              + (" Liegt ein Termin in den Suchergebnissen vor dem heutigen Datum, ist er vorbei: sprich in der Vergangenheit darüber." if nachrichten[-1].get("role") == "tool" else "")
                              + ("\n" + wechselnd if wechselnd else "") + ")")
    if hinweis:
        if nachrichten and nachrichten[0].get("role") == "system":
            nachrichten[0]["content"] = HA_UHRZEIT.sub("Uhrzeit und Datum stehen in den Hinweisen hinter der Frage. Nutze nur diese Angabe.", nachrichten[0].get("content") or "")
            nachrichten[0]["content"] = f"{nachrichten[0].get('content', '')}\n\n{hinweis}"
        else:
            nachrichten.insert(0, {"role": "system", "content": hinweis})
    if befehl and TAG_MUSTER.match(text):
        nutzer[-1]["content"] += ("\n\n(Anweisung vom System, nicht von Alex: " + befehl
                                  + "\nNenne die neuen und bestätigten Erinnerungen konkret mit Inhalt. "
                                  "Beginne die Antwort nicht mit dem Wort Tatsache.)")
    if (DARTS_URL and nachrichten[-1] is nutzer[-1] and DARTS_FRAGE.search(text) and not DARTS_ERGEBNIS.search(text)
            and re.search(r"\b(?:heute|morgen|(?:ü|ue)bermorgen|gestern|spielplan|spielpl(?:ä|ae)ne|wer\s+spielt|spielt|spiele|partien|ansetzung\w*|wann|session)\b", text, re.I)):
        try:   # 14.12.2026: feste Quelle mit Datum, keine Internetsuche
            _dr = darts_plan_sprechen(text)
            if _dr and not anfrage.get("_fertig"):
                anfrage["_fertig"] = _dr
            _dp = darts_plan_text(text)
            print(f"Darts-Spielplan: {_dp[:160]}", flush=True)
            nutzer[-1]["content"] += ("\n\n(" + _dp + " "
                                      "Nenne genau diese Partien mit ihren Uhrzeiten, 'im Anschluss' heisst nach dem vorigen Spiel. Sag nicht, dass die WM heute beginnt. "
                                      "Ergebnisse stehen hier nicht, erfinde keine. Ruf kein Werkzeug auf.)")
            anfrage["_kein_web"] = True
        except Exception as fehler:
            print(f"Darts-Spielplan nicht geladen: {fehler}", flush=True)
    if nachrichten[-1] is nutzer[-1] and WERKE_FRAGE.search(text) and not PRIVAT_NAMEN.search(text):   # 14.12.2026 Gastrolle: oeffentliches Wissen auch fuer Gaeste
        try:
            _wp = re.findall(r"\b([A-ZÄÖÜ][a-zäöüß]+(?:\s+[A-ZÄÖÜ][a-zäöüß]+)+)\b", text)
            _wp = [p for p in _wp if p.split()[0] not in _KEIN_VORNAME and p not in _ROLLEN_NAMEN] or ([letzte_person()] if NACHFRAGE_PRONOMEN.search(text) else [])
            _wl = werkliste(_wp[-1]) if _wp and _wp[-1] and " " in _wp[-1] else None
            if _wl:
                print(f"Werkliste: {_wp[-1]} ({_wl[:80]})", flush=True)
                if WERKE_NEUESTE.search(text):
                    nutzer[-1]["content"] += ("\n\n(" + _wl + "\nDie Liste ist nach Jahr sortiert, die NEUESTEN Werke stehen am ENDE. Beantworte die Frage mit den "
                                              "letzten Eintraegen der Liste (mit Jahr) und sag, dass es von Wikipedia kommt. Nichts erfinden. Ruf kein Werkzeug auf.)")
                else:
                    nutzer[-1]["content"] += ("\n\n(" + _wl + "\nNenne daraus die fuenf bis sechs bekanntesten Werke ueber die ganze Karriere, mit Jahr, "
                                              "das Debuet bzw. den Durchbruch eingeschlossen, und sag, dass es von Wikipedia kommt. Nur Titel aus dieser Liste, nichts erfinden. Ruf kein Werkzeug auf.)")
                anfrage["_kein_web"] = True
        except Exception as fehler:
            print(f"Werkliste nicht geladen: {fehler}", flush=True)
    # 14.12.2026: "Sag mir etwas ueber Luke Littler" / "Was haeltst du von X" / "Was weisst du ueber X" -> Wikipedia zur Person,
    # auch wenn Sport- oder Du/Mir-Sperren sonst greifen (Littler-Fall: Modell hat ohne Quelle geantwortet)
    _pi = PERSON_INFO.search(text) if nachrichten[-1] is nutzer[-1] and WEB_AN and not anfrage.get("_kein_web") and not privat_an() else None
    _pi_name = [n for n in re.findall(r"\b([A-ZÄÖÜ][a-zäöüß]+(?:[\s-]+[A-ZÄÖÜ][a-zäöüß]+)+)\b", korrigieren(text)) if n.split()[0] not in _KEIN_VORNAME] if _pi else []
    if _pi_name and not PRIVAT_NAMEN.search(text):
        try:
            _wk = wikipedia_vorab(f"Wer ist {_pi_name[-1]}?")
            if _wk:
                print(f"Wikipedia zur Person: {_wk[0]}", flush=True)
                nutzer[-1]["content"] += (f"\n\n(Aus der deutschen Wikipedia, Artikel '{_wk[0]}':\n{_wk[1]}\n"
                                          "Erzaehl daraus kurz das Wichtigste ueber diese Person und sag, dass es von Wikipedia ist; ruf dann kein Werkzeug auf. "
                                          "Erfinde nichts dazu.)")
                anfrage["_wiki_person"] = True
            else:
                print("Wikipedia zur Person: kein passender Artikel", flush=True)
        except Exception as fehler:
            print(f"Wikipedia nicht erreichbar: {fehler}", flush=True)
    if (nachrichten[-1] is nutzer[-1] and WEB_AN and not anfrage.get("_kein_web") and not anfrage.get("_wiki_person") and not privat_an() and echte_sachfrage(text)
            and not (PERSOENLICH.search(text) or PRIVAT_NAMEN.search(text) or re.search(r"\b(?:du|dich|dir|dein\w*|er|sie|ihm|ihn|ihr)\b", text, re.I)
                     or SPORT_NEWS.search(korrigieren(text)) or ZEITKRITISCH.search(text) or WETTER_FRAGE.search(text) or PROJEKT_FRAGE.search(text)
                     or HAUS_FRAGE.search(text) or re.search(r"\b(?:neu\w*|aktuell\w*|derzeit|zurzeit|jetzt|momentan|letzte\w*|n(?:ä|ae)chste\w*|kommende\w*)\b", text, re.I) or mittler.RUECKBLICK.search(text) or WIEDERHOLEN.search(text) or DARTS_FRAGE.search(text))):
        try:
            _wk = wikipedia_vorab(korrigieren(text))
            if _wk:
                print(f"Wikipedia zuerst: {_wk[0]}", flush=True)
                nutzer[-1]["content"] += (f"\n\n(Aus der deutschen Wikipedia, Artikel '{_wk[0]}':\n{_wk[1]}\n"
                                          "Beantwortet das die Frage, dann antworte kurz damit und sag, dass es von Wikipedia ist; ruf dann kein Werkzeug auf. "
                                          "Steht die Antwort nicht darin oder passt der Artikel nicht, nutze die Internetsuche. Erfinde nichts dazu.)")
            else:
                print("Wikipedia zuerst: kein passender Artikel", flush=True)
        except Exception as fehler:
            print(f"Wikipedia nicht erreichbar: {fehler}", flush=True)
    _rb_folge = (time.time() - RUECKBLICK_ZEIT["t"] < 180 and len(text.split()) <= 8
                 and re.search(r"\b(?:stand|noch|sonst|weiter|offen|n(?:ä|ae)chste\w*|mehr)\b", text, re.I))
    if nachrichten[-1] is nutzer[-1] and TAGEBUCH_FRAGE.search(text) and not anfrage.get("_fertig"):
        try:
            anfrage["_fertig"] = "Das kann ich dir nicht sagen." if (fremd or streamer() or privat_an() or wer != "Alex") else tagebuch_antwort(text)
            print("Tagebuch-Frage: feste Antwort aus dem Sprach-Tagebuch", flush=True)
        except Exception as fehler:
            print(f"Tagebuch nicht lesbar: {fehler}", flush=True)
    if nachrichten[-1] is nutzer[-1] and (mittler.RUECKBLICK.search(text) or _rb_folge) and not fremd and not streamer() and not privat_an():
        RUECKBLICK_ZEIT["t"] = time.time()
        anfrage["_kein_web"] = True
        try:   # 14.12.2026 (Alex): "Wo waren wir?" / "Was hat Claude gesagt?" -> aus dem Chat beantworten
            _rb = mittler.chat_rueckblick(text)
            try:
                _ps = mittler.projektstand_kurz()
            except Exception as fehler:
                _ps = ""
                print(f"Projektstand fehlt: {fehler}", flush=True)
            if _ps:
                nutzer[-1]["content"] += ("\n\n(Stand des Jarvis-Projekts, aus dem Projektprotokoll:\n" + _ps
                                          + "\nFragt Alex nach dem Stand, wo ihr wart oder was ansteht: nenne zuerst in ein bis zwei Saetzen, wo das Jarvis-Projekt steht, "
                                          "dann die naechsten zwei bis drei OFFEN-Punkte aus der AGENDA. Gibt es Punkte ZUR ABNAHME, sag, dass sie auf seine Entscheidung warten. "
                                          "Du hakst nie selbst etwas ab und erklaerst nichts fuer erledigt, das entscheidet nur Alex. Nur aus diesem Protokoll, nichts erfinden.)")
            if _rb:
                print("Rueckblick: Chat-Auszug angehaengt", flush=True)
                nutzer[-1]["content"] += ("\n\n(Auszug aus dem Chat mit Claude und Jarvis, aelteste zuerst, neueste zuletzt:\n" + _rb
                                          + "\nNutze den Chat-Auszug fuer das, worueber zuletzt gesprochen wurde, in ein bis zwei Saetzen. "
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
        _lang = "sechs bis acht Saetzen" in (hinweis or "")  # 14.12.2026: Erzaehl-/Namensfragen nicht wieder auf drei Saetze kuerzen
        nutzer[-1]["content"] += (("\n\n(Stil: Erzaehle hier ausfuehrlich in sechs bis acht Saetzen, wie oben verlangt, auch morgens. Sprich deine Ueberlegungen nicht aus, " if _lang else "\n\n(Stil: Beantworte einfache Fragen in hoechstens drei kurzen Saetzen. Sprich deine Ueberlegungen nicht aus, ") + (
                                  "begruende nicht, warum du etwas weisst, und nenne nichts Privates, wonach nicht gefragt wurde. "
                                  "Du sprichst direkt mit deinem Gegenueber: immer Du-Form, nie in der dritten Person, nie: Frag Alex.)"))
        if WETTER_FRAGE.search(text):
            nutzer[-1]["content"] += ("\n\n(Wetter: Hole das Wetter immer frisch mit dem Wetter-Werkzeug oder der Internetsuche, nie aus Erinnerungen. "
                                      "Nennt Alex keinen Ort, nimm " + HEIMATORT + ", ohne zu sagen warum.)")
        if not fremd and not streamer() and not TEST.an and not anfrage.get("_fertig"):
            nutzer[-1]["content"] += anknuepfen_hinweis()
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
        if self.path == "/faeden" and self.client_address[0] in (os.environ.get("PC_IP", "192.168.1.50"), os.environ.get("HA_IP", "192.168.1.10"), "127.0.0.1"):
            roh = (b"an" if faeden_an() else b"aus")
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", str(len(roh)))
            self.end_headers()
            self.wfile.write(roh)
            return
        if self.path == "/privat" and self.client_address[0] in (os.environ.get("PC_IP", "192.168.1.50"), os.environ.get("KI_IP", "192.168.1.20"), os.environ.get("HA_IP", "192.168.1.10")):
            roh = (b"an" if privat_an() else b"aus")
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", str(len(roh)))
            self.end_headers()
            self.wfile.write(roh)
            return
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
        if self.path == "/faeden":
            if self.client_address[0] != os.environ.get("HA_IP", "192.168.1.10"):
                self.send_response(403)
                self.end_headers()
                return
            try:
                an = json.loads(inhalt or b"{}").get("an") in (True, "true", "True", "on", 1, "1")
                einstellung_setzen("faeden", "an" if an else "aus")
                print(f"Faeden-Schalter per HA: {'an' if an else 'aus'}", flush=True)
                self.send_response(204)
            except Exception as fehler:
                print(f"Faeden-Schalter fehlgeschlagen: {fehler}", flush=True)
                self.send_response(400)
            self.end_headers()
            return
        if self.path == "/privat":
            if self.client_address[0] != os.environ.get("HA_IP", "192.168.1.10"):
                self.send_error(403, "Nicht erlaubt")
                return
            try:
                if json.loads(inhalt).get("an") in (True, "true", "True", "on", 1, "1"):
                    PRIVAT_ZUSTAND["an"] = True
                else:
                    PRIVAT_ZUSTAND["an"] = False
                print(f"Privatmodus: {'an' if privat_an() else 'aus'}", flush=True)
                self.send_response(204)
                self.end_headers()
            except Exception as fehler:
                print(f"Privatmodus-Meldung fehlerhaft: {fehler!r}", flush=True)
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
                    _d = termin_daten_pruefen(daten)
                    ergebnis = termine.befehl(_d)
                    if _d.get("aktion") == "liste" and _d.get("zeitraum") == "heute" and isinstance(ergebnis.get("text"), str):
                        ergebnis["text"] += erinnerung_stand()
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
        self._quelle_ok = True
        self._t0 = time.monotonic()   # 14.12.2026 Zeitmessung
        self._t_vorbereitet = None
        fund = None
        zwang = None
        daten = None
        aendern = False
        if self.path.startswith("/api/chat") and inhalt:
            try:
                daten = json.loads(inhalt)
                gruss_abschneiden(daten)  # Notbremse 13.12.2026: mitgeschriebene Begruessung "Ich bin da" weg
                _n = daten.get("messages") or []
                _letzter = max((i for i, m in enumerate(_n) if m.get("role") == "user"), default=-1)
                self._quelle_ok = any(m.get("role") == "tool" for m in _n[_letzter + 1:])
                _txt = _n[-1].get("content") if _n and _n[-1].get("role") == "user" and isinstance(_n[-1].get("content"), str) else None
                _ruhe = None
                if _txt is not None and _txt.strip() in ("Not-Stopp", "Not-Stopp-Taste"):
                    if _txt.strip() == "Not-Stopp-Taste":
                        unterbrechung_merken("Taste Jarvis neu laden")
                    notstopp_klick(musik=_txt.strip() == "Not-Stopp", ruhe=None if _txt.strip() == "Not-Stopp" else NEULADEN_RUHE)  # Taste: Musik laeuft weiter (Alex 12.12.2026)
                    _ruhe = "Not-Stopp"
                elif _txt is not None and time.time() < NOTSTOPP["ruhe_bis"]:
                    _ruhe = "Ruhe nach Not-Stopp"
                if _ruhe:
                    if not privat_an():
                        print(f"{_ruhe}: still, keine Antwort", flush=True)
                    roh = leere_antwort(daten)
                    self.send_response(200)
                    self.send_header("Content-Type", "application/x-ndjson" if daten.get("stream", True) else "application/json")
                    self.send_header("Content-Length", str(len(roh)))
                    self.end_headers()
                    self.wfile.write(roh)
                    self.wfile.flush()
                    return
                self._fremd_still = False
                if _txt is not None and not JARVIS_ANFANG.search(_txt):
                    _wer, _wert = sprecher()
                    self._fremd_still = _wer == "Gast" and _wert < FREMD_GRENZE
                grund = privat_verwerfen(daten) or verwerfen(daten)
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
                _kb = kalender_bestaetigung(daten)
                if _kb:   # 13.12.2026: fester Satz aus der gespeicherten Zeile, ohne Sprachmodell, ohne "?"
                    print(f"Kalender: feste Bestaetigung: {_kb}", flush=True)
                    verlauf_antwort(_kb)
                    self.senden(200, {"Content-Type": "application/x-ndjson" if daten.get("stream", True) else "application/json"},
                                [fertige_antwort(daten, _kb)], None)
                    return
                if not aendern:   # 14.12.2026 Spatenstich Mittler, Schritt 1: Weiche im Trockenlauf (nur Protokoll)
                    try:
                        _letzte = (daten.get("messages") or [{}])[-1]
                        if _letzte.get("role") == "user" and isinstance(_letzte.get("content"), str):
                            _w, _ = sprecher()
                            if not TAGEBUCH_FRAGE.search(_letzte["content"].split("\n\n(")[0]) and mittler.pruefen(_letzte["content"], _w, privat_an() or streamer()) == "gross":
                                _frage = _letzte["content"].split("\n\n(")[0].strip()
                                _vor = mittler.sprach_frage(_frage)   # 14.12.2026: oeffnet sofort das Chatfenster
                                print(f"Mittler: Antwort von Claude: {_vor[:120]}", flush=True)
                                verlauf_antwort(_vor)
                                self.senden(200, {"Content-Type": "application/x-ndjson" if daten.get("stream", True) else "application/json"},
                                            [fertige_antwort(daten, _vor)], None)
                                return
                    except Exception as fehler:
                        print(f"Mittler: Fehler {fehler}", flush=True)
                namen_angleichen(daten)   # 14.12.2026
                fund = internetfrage(daten)
                zwang = None if aendern else zwangsfrage(daten)
                angereichert = anreichern(daten)
                self._t_vorbereitet = time.monotonic()
                if angereichert.pop("_kein_web", None):   # Rueckblick: nur aus dem Chat, keine Internetsuche
                    zwang = None
                    fund = None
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
                    verlauf_antwort(fertig)   # 14.12.2026: auch feste Antworten fuer Wiederholen und Tagebuch
                    self.senden(200, {"Content-Type": "application/x-ndjson" if daten.get("stream", True) else "application/json"},
                                [fertige_antwort(daten, fertig)], None)
                    return
                if not WEB_AN:
                    if zwang:
                        print("Websuche gesperrt (Testphase): keine Zwangssuche", flush=True)
                    zwang = None
                    vorher = len(angereichert.get("tools") or [])
                    angereichert["tools"] = [w for w in (angereichert.get("tools") or []) if "internetsuche" not in json.dumps(w, ensure_ascii=False).lower()]
                    if not angereichert["tools"]:
                        angereichert.pop("tools")
                    angereichert.setdefault("messages", []).insert(0, {"role": "system", "content": "Du hast gerade keinen Internetzugang und kannst nichts nachsehen. Kuendige nie eine Suche an. Fragt Alex nach seinen Erinnerungen, nach Personen oder seinem Leben und du findest dazu nichts, sag: Dazu finde ich nichts in meinem Gedächtnis. Nur bei Sport, Nachrichten oder aktuellen Fragen sag kurz: Das kann ich gerade nicht nachsehen. Weisst du sonst etwas nicht, sag kurz, dass du es nicht weisst."})
                    if vorher and len(angereichert.get("tools") or []) < vorher:
                        print("Websuche gesperrt (Testphase): Werkzeug internetsuche entfernt", flush=True)
                if fund and angereichert.get("tools"):
                    angereichert.pop("tools", None)  # Schalt-Sperre bei Internet 13.12.2026 (Alex): nach Webinhalt keine Geraete-/Kalender-Werkzeuge
                    print("Schalt-Sperre: Internetfund im Spiel, keine Werkzeuge in dieser Antwort", flush=True)
                _opt = angereichert.setdefault("options", {})
                if not _opt.get("num_predict") or _opt["num_predict"] < 0 or _opt["num_predict"] > ANTWORT_TOKENS:
                    _opt["num_predict"] = ANTWORT_TOKENS  # Endlosschutz
                if zwang and SPORT_NEWS.search(korrigieren(zwang)):
                    _opt["num_predict"] = 1  # Sport/Nachrichten: nicht aus Modellwissen raten, gleich suchen
                    angereichert.pop("tools", None)
                inhalt = json.dumps(modell_setzen(angereichert)).encode()
            except Exception as fehler:
                print(f"Gedaechtnis uebersprungen: {fehler}", flush=True)
        self._beginn = time.time()
        try:
            antwort = requests.request(
                self.command, jarvis.OLLAMA_URL + self.path, data=inhalt, stream=True,
                timeout=(10, ANTWORT_SEKUNDEN) if daten is not None else 300,
                headers={"Content-Type": self.headers.get("Content-Type", "application/json")})
        except requests.exceptions.RequestException as fehler:
            if daten is None:
                raise
            print(f"Endlosschutz: Sprachmodell antwortet nicht ({fehler})", flush=True)
            self.senden(200, {"Content-Type": "application/x-ndjson"}, [fertige_antwort(daten, "Kann ich nicht ausführen.")], None)
            return
        self._oben = antwort if daten is not None else None
        self._daten = daten
        if aendern and antwort.status_code == 200:
            roh = antwort.content
            text, werkzeug = antwort_lesen(roh)
            if not werkzeug and TERMIN_BEHAUPTUNG.search(text):
                print(f"Kalender-Flunkern abgefangen: '{text[:120]}'", flush=True)
                roh = fertige_antwort(daten, "Hab ich nicht eintragen können, sag es bitte noch mal.")
            self.senden(antwort.status_code, antwort.headers, [roh], None)
            return
        if zwang and antwort.status_code == 200:
            roh = antwort.content
            text, werkzeug = antwort_lesen(roh)
            treffer = []
            if not werkzeug and (AUSWEICH.search(text) or SPORT_NEWS.search(korrigieren(zwang)) or BEGINN_FRAGE.search(zwang)):
                print(f"Zwangssuche: '{zwang}' (Antwort war: {text[:80]})", flush=True)
                try:
                    treffer = searx(zwang)
                except Exception as fehler:
                    print(f"Zwangssuche fehlgeschlagen: {fehler}", flush=True)
            if treffer and SPORT_NEWS.search(korrigieren(zwang)):
                treffer = sport_vorsortieren(treffer, zwang)
                # Trefferliste protokollieren (12.12.2026, Alex): nur Quelle, Altersmarke und Namen, keine Texte
                for e in treffer[:6]:
                    seite = e.get("url", "").split("/")[2].replace("www.", "") if "//" in e.get("url", "") else "?"
                    marke = re.match(r"\[[^\]]+\]", e.get("titel", ""))
                    namen = sorted(set(re.findall(r"\b[A-ZÄÖÜ][a-zäöüß]+(?:\s+(?:van|de))?\s+[A-ZÄÖÜ][a-zäöüß]{2,}\b", f"{e.get('titel', '')} {e.get('text', '')}")))[:8]
                    print(f"Sport-Treffer: {seite} {marke.group(0) if marke else '[Datum unklar]'} Namen: {', '.join(namen) or '-'}", flush=True)
                threading.Thread(target=aussprache_vorschlaege, args=(treffer,), daemon=True).start()
            if not treffer and SPORT_NEWS.search(korrigieren(zwang)):
                self.senden(200, {"Content-Type": "application/x-ndjson"}, [text_antwort(daten, "Dazu finde ich gerade nichts Aktuelles.")], None)
                return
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
                                  "und kurz damit, ohne Quelle oder Webseite zu nennen (Alex will nur das Ergebnis). Bei Sport und Nachrichten zaehlt nur der "
                                  "neueste Stand; widersprechen sich Treffer, nimm den neuesten und sag, wenn es unsicher ist. Sag Ja, Nein, Sieger oder "
                                  "Ergebnis nur, wenn ein Treffer es ausdruecklich belegt; sonst sag genau: Dazu finde ich nichts Gesichertes. Was vor heute liegt, ist vorbei: sprich in der Vergangenheit darueber. Erfinde nichts dazu:\n"
                                  + "\n".join(f"- {('[' + e['datum'] + '] ') if e.get('datum') else ''}{e['titel']}: {e['text']} ({e['url']})" for e in treffer) + ")")
            sport = bool(SPORT_NEWS.search(korrigieren(zwang)))
            if sport:
                nutzer["content"] = (zwang + f"\n\n(Heute ist der {heute}. Suchtreffer aus dem Internet:\n"
                                     + "\n".join(f"- {e['titel']}: {e['text']} ({e['url'].split('/')[2] if '//' in e['url'] else e['url']})" for e in treffer[:6])
                                     + "\nFasse in hoechstens zwei kurzen Saetzen zusammen, was diese Treffer zur Frage sagen, mit konkreten Namen und "
                                       "Ergebnissen aus den Treffern. Nenne keine Quelle und keine Webseite, sag nur das Ergebnis. Nur Angaben aus den Treffern, nichts aus "
                                       "deinem eigenen Wissen, nichts Persoenliches, sprich dein Gegenueber mit du an. Treffer, die offensichtlich aus einem frueheren Jahr oder Turnier stammen, "
                                       "laesst du weg. Fragt jemand nach heute, nenne nur, was die Treffer fuer heute sagen. Nenne kein Datum und keine Jahreszahl, "
                                       "ausser die Frage will genau das wissen. Eine Uhrzeit nennst du nur, wenn ein Treffer ausdruecklich Anwurf, Beginn oder ab ... Uhr sagt; "
                                       "Uhrzeiten von Artikeln sind keine Spielzeiten. Treffer mit [von gestern] oder [aelter] beschreiben NICHT heute: "
                                       "sag dann gestern oder lass sie weg.)")
                if BEGINN_FRAGE.search(zwang):  # 13.12.2026 Alex: nur die naechste kommende Anfangszeit
                    jetzt = datetime.now().strftime("%H:%M")
                    nutzer["content"] = nutzer["content"][:-1] + (f" Jetzt ist es {jetzt} Uhr. Gefragt ist, wann es losgeht: Nenne nur die naechste Anfangszeit, "
                                                                  f"die noch kommt, zum Beispiel: Heute Abend geht es um 20 Uhr los. Anfangszeiten vor {jetzt} Uhr sind vorbei "
                                                                  "und werden nicht genannt. Steht keine kommende Zeit in den Treffern, sag kurz, dass du fuer spaeter keine Anfangszeit findest.)")
                daten.setdefault("options", {})["temperature"] = 0
                # Sport ohne Verlauf (12.12.2026, Alex): kein Gespraechsverlauf/Anknuepfen, nur die Frage mit frischen Treffern
                daten["messages"] = [{"role": "system", "content": "Du bist Jarvis, ein knapper Sprachassistent. Antworte auf Deutsch in Du-Form."}, nutzer]
                if not (HEUTE_FRAGE.search(zwang) and not ERGEBNIS_FRAGE.search(zwang)):
                    nutzer["content"] = nutzer["content"][:-1] + (" Bei Ergebnissen sag, wann es war: heute, gestern oder der Wochentag. "
                                                                  "Ein Treffer [von gestern] heisst: gestern gespielt.)")
            fund = (zwang, treffer[0]["url"])
            self._quelle_ok = True
            daten.setdefault("options", {})["num_predict"] = ANTWORT_TOKENS  # Endlosschutz
            if daten.pop("tools", None):
                print("Schalt-Sperre: Zwangssuche mit Webinhalt, Werkzeuge entfernt", flush=True)  # 13.12.2026 (Alex)
            try:
                antwort = requests.post(jarvis.OLLAMA_URL + self.path, json=modell_setzen(daten), stream=True, timeout=(10, ANTWORT_SEKUNDEN))
                if sport and antwort.status_code == 200:
                    roh_s = antwort.content
                    text_s, _ = antwort_lesen(roh_s)
                    gepruefter = sport_nachkontrolle(text_s, treffer, zwang)
                    self.senden(200, {"Content-Type": "application/x-ndjson"}, [text_antwort(daten, gepruefter)], None)
                    return
            except requests.exceptions.RequestException as fehler:
                print(f"Endlosschutz: Sprachmodell antwortet nicht ({fehler})", flush=True)
                self.senden(200, {"Content-Type": "application/x-ndjson"}, [fertige_antwort(daten, "Kann ich nicht ausführen.")], None)
                return
            self._oben = antwort
        self.senden(antwort.status_code, antwort.headers, antwort.iter_content(chunk_size=None), fund)

    def senden(self, status, kopf, stuecke, fund):
        self.send_response(status)
        self.send_header("Content-Type", kopf.get("Content-Type", "application/json"))
        self.end_headers()
        roh = b""
        puffer = b""
        stand = {"rest": "", "weiter": gespraech() and not getattr(self, "_fremd_still", False), "quelle_ok": getattr(self, "_quelle_ok", True)}
        oben, beginn = getattr(self, "_oben", None), getattr(self, "_beginn", time.time())
        self._oben = None
        if oben is not None:
            LAUFEND["seit"] = beginn
        abbruch = None
        _erstes = None
        try:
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
                if oben is not None and NOTSTOPP["zeit"] > beginn:
                    abbruch = ""
                    break
                if oben is not None and time.time() - beginn > ANTWORT_SEKUNDEN:
                    abbruch = " Kann ich nicht ausführen."
                    break
        except requests.exceptions.RequestException as fehler:
            print(f"Endlosschutz: Sprachmodell stockt ({fehler})", flush=True)
            abbruch = " Kann ich nicht ausführen."
        if oben is not None:
            LAUFEND["seit"] = 0.0
        if abbruch is not None:
            print("Antwort abgebrochen (" + ("Not-Stopp" if not abbruch else "Endlosschutz") + ")", flush=True)
            try:
                oben.close()  # Ollama bricht ab, sobald die Verbindung zu ist
            except Exception:
                pass
            fund = None
            if not abbruch:
                stand["weiter"] = False  # nach Not-Stopp nicht weiter zuhoeren
            puffer = fertige_antwort(getattr(self, "_daten", None) or {}, abbruch).rstrip(b"\n")
        if puffer:
            self.wfile.write(emoji_weg(puffer, stand))
            self.wfile.flush()
        try:   # 14.12.2026 Zeitmessung je Station (nur mitschreiben)
            t0 = getattr(self, "_t0", None)
            if t0 is not None and not TEST.an and self.path.startswith("/api/chat"):
                _ende = time.monotonic()
                _tv = getattr(self, "_t_vorbereitet", None)
                eintrag = {"zeit": datetime.now().isoformat(timespec="seconds"), "art": "proxy",
                           "vorbereitung_ms": round((_tv - t0) * 1000) if _tv else None,
                           "modell_erstes_wort_ms": round((_erstes - (_tv or t0)) * 1000) if (_erstes and oben is not None) else None,
                           "gesamt_ms": round((_ende - t0) * 1000), "mit_modell": oben is not None}
                threading.Thread(target=lambda e=eintrag: requests.post("http://127.0.0.1:8096/api/zeitmessung", json=e, timeout=3),
                                 daemon=True).start()   # Proxy darf im Home nicht schreiben (ProtectHome)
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
    threading.Thread(target=faeden_waechter, daemon=True).start()
    print(f"JARVIS Gedächtnis-Proxy lauscht auf Port {LAUSCHEN[1]}, "
          f"leitet weiter an {jarvis.OLLAMA_URL}", flush=True)
    ThreadingHTTPServer(LAUSCHEN, Vermittler).serve_forever()
