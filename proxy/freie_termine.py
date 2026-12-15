# Freie Termin-Erkennung (13.12.2026, Alex: "Freie Termin-Erkennung ja").
# Alex soll frei sprechen koennen ("Am Freitag um 3 bin ich beim Friseur"), ohne Befehlsworte.
# 1. Nur Saetze mit Zeit-/Datumshinweis und ohne Frage kommen in Frage (spart Zeit bei allem anderen).
# 2. Das Sprachmodell entscheidet nur die ABSICHT (termin|erinnerung|schalten|frage|plaudern), kurz und streng.
# 3. Datum und Uhrzeit liest NICHT das Modell, sondern dieser eigene Rechner aus dem Satz (satz_datum/satz_uhrzeit).
# 4. Klingt der Satz unsicher ("vielleicht", "eventuell"), fragt Jarvis "Soll ich das eintragen?"; ein "Ja" traegt ein.
# Schalten wird hier nie ausgefuehrt. Abschalten: Datei ~/jarvis/freie_termine.aus anlegen (wirkt sofort).
import json
import re
import time
from datetime import date, timedelta
from pathlib import Path

import requests

import jarvis
import termine

AUS_DATEI = Path(__file__).with_name("freie_termine.aus")
RUECKFRAGE = {"text": "", "zeit": 0.0}

MONATE = ["januar", "februar", "maerz", "april", "mai", "juni", "juli", "august", "september", "oktober", "november", "dezember"]
ZAHLWORT = {"eins": 1, "ein": 1, "zwei": 2, "drei": 3, "vier": 4, "fuenf": 5, "sechs": 6, "sieben": 7, "acht": 8,
            "neun": 9, "zehn": 10, "elf": 11, "zwoelf": 12}
_ZAHL = r"(\d{1,2}|" + "|".join(ZAHLWORT) + r")"

HINWEIS = re.compile(r"\b(?:heute|morgen|(?:ue)bermorgen|montag|dienstag|mittwoch|donnerstag|freitag|samstag|sonntag|"
                     r"wochenende|naechste\w*|kommende\w*|" + "|".join(MONATE) + r"|uhr|halb|viertel|mittags?|abends?|"
                     r"nachmittags?|vormittags?)\b|\d{1,2}\s*\.\s*\d{1,2}\b|\bum\s+" + _ZAHL + r"\b|\d{1,2}[:.]\d{2}")
FRAGE = re.compile(r"\?\s*$|^\s*(?:jarvis\W*)?(?:wann|was|wie|wo|wer|welche\w*|warum|wieso|hab\w*\s+ich|habe\s+ich|"
                   r"bin\s+ich|ist|sind|gibt|kannst|kann|weisst|sag\s+mir)\b")
VERGANGEN = re.compile(r"\b(?:gestern|vorgestern|letzte[nmrs]?|war(?:en)?|hatte[n]?|bin\s+\w+\s+gewesen|habe?\s+\w+\s+ge\w+t)\b")
UNSICHER = re.compile(r"\b(?:vielleicht|eventuell|evtl|mal\s+sehen|mal\s+gucken|k(?:oe|ö)nnte|w(?:ue|ü)rde|"
                      r"wahrscheinlich|vermutlich|ungef(?:ae|ä)hr)\b", re.I)
JA = re.compile(r"^\s*(?:ja|jo|jup|jupp|genau|gerne?|mach\w*|bitte|trag\w*|ok(?:ay)?|klar|sicher)\b(?!.*\bnicht\b)", re.I)
NEIN = re.compile(r"^\s*(?:nein|nee|ne|n(?:oe|ö)|lass|nicht)\b", re.I)

PROMPT = ("Du ordnest einen gesprochenen Satz ein. Antworte NUR mit JSON {\"absicht\": \"...\"}. Moegliche Werte:\n"
          "termin = Alex nennt etwas KUENFTIGES mit Tag oder Uhrzeit, das in einen Kalender gehoert (Arzt, Friseur, Besuch, "
          "Treffen, Abholung, Lieferung, Geburtstag, Verabredung), auch ohne das Wort Termin.\n"
          "erinnerung = Alex will an etwas erinnert werden (erinner mich ...).\n"
          "schalten = Licht, Steckdose, Musik, Geraet an/aus.\n"
          "frage = Alex fragt etwas.\n"
          "plaudern = alles andere, auch Erzaehlungen ueber Vergangenes oder Gefuehle.")


def _norm(text):
    return (text or "").lower().replace("ä", "ae").replace("ö", "oe").replace("ü", "ue").replace("ß", "ss")


def an():
    return not AUS_DATEI.exists()


def kandidat(text):
    t = _norm(text)
    return bool(t) and bool(HINWEIS.search(t)) and not FRAGE.search(t) and not VERGANGEN.search(t)


def absicht(text):
    start = time.time()
    try:
        r = requests.post(jarvis.OLLAMA_URL + "/api/chat", timeout=(5, 8), json={
            **jarvis.modell_felder(), "stream": False, "format": "json",   # 14.12.2026: gleiches Modell wie Jarvis, kein Umladen
            "options": {"temperature": 0, "num_predict": 20, "num_ctx": jarvis.KONTEXT},
            "messages": [{"role": "system", "content": PROMPT}, {"role": "user", "content": text}]}).json()
        a = str(json.loads(r["message"]["content"]).get("absicht", "")).strip().lower()
    except Exception as fehler:
        print(f"Freie Termine: Absicht nicht gelesen ({fehler})", flush=True)
        a = ""
    print(f"Freie Termine: Absicht '{a}' in {time.time() - start:.2f} s: '{text[:80]}'", flush=True)
    return a


def pruefen(text, wer, streamer_an):
    """Gibt ("termin", satz), ("rueckfrage", None) oder ("", None) zurueck."""
    if not an():
        return "", None
    jetzt = time.time()
    if RUECKFRAGE["text"] and jetzt - RUECKFRAGE["zeit"] < 90:
        alt = RUECKFRAGE["text"]
        if JA.search(text) and len(text.split()) <= 6:
            RUECKFRAGE.update(text="", zeit=0.0)
            if RUECKFRAGE.get("vorschlag"):
                v = RUECKFRAGE.pop("vorschlag")
                print(f"Freie Termine: Mitdenken mit Ja beantwortet -> {v}", flush=True)
                try:
                    termine.eintragen(v["titel"], v["datum"], v["uhrzeit"], str(v["vorher"]), False, woechentlich=True)
                    return "fest", termine.LETZTE_BESTAETIGUNG["text"] or "Erledigt."
                except Exception as fehler:
                    print(f"Freie Termine: Mitdenken-Eintrag fehlgeschlagen {fehler}", flush=True)
                    return "fest", "Hab ich nicht eintragen können."
            print(f"Freie Termine: Rueckfrage mit Ja beantwortet -> eintragen: '{alt}'", flush=True)
            return "termin", f"Trag ein: {alt}"
        if NEIN.search(text) and len(text.split()) <= 6:
            RUECKFRAGE.update(text="", zeit=0.0)
            RUECKFRAGE.pop("vorschlag", None)
            print("Freie Termine: Rueckfrage verneint", flush=True)
            return "fest", "Okay, dann nicht."
    RUECKFRAGE.update(text="", zeit=0.0)
    RUECKFRAGE.pop("vorschlag", None)
    if streamer_an or wer not in (None, "Alex"):
        return "", None          # Termine sind privat: nur fuer Alex
    if not kandidat(text):
        return mitdenken(text, jetzt)
    if absicht(text) != "termin":
        return mitdenken(text, jetzt)
    if UNSICHER.search(text):
        RUECKFRAGE.update(text=text, zeit=jetzt)
        print(f"Freie Termine: unsicher, Rueckfrage: '{text}'", flush=True)
        return "rueckfrage", None
    print(f"Freie Termine: Termin erkannt: '{text}'", flush=True)
    return "termin", text


# --- Wiederkehrend und Mitdenken (13.12.2026, Alex: "Wiederkehrende Termine und Mitdenken ja") ---
TAGE_S = {t + "s": i for i, t in enumerate(termine.WOCHENTAGE)}          # "mittwochs" -> 2
WOCHE_RE = re.compile(r"\b(?:jede[nr]?\s+(?:" + "|".join(termine.WOCHENTAGE) + r"|woche)|woechentlich|"
                      + "|".join(TAGE_S) + r"|immer\s+(?:am\s+)?(?:" + "|".join(termine.WOCHENTAGE) + r"))\b")
MONAT_RE = re.compile(r"\b(?:jede[nr]?\s+monat|monatlich|jeden\s+\d{1,2}\s*\.?\s*(?:im|des)\s+monats?|\d{1,2}\s*\.?\s*(?:im|des)\s+monats?)\b")
JAHR_RE = re.compile(r"\b(?:jedes\s+jahr|jaehrlich|geburtstag)\b")
MUELL_RE = re.compile(r"\b(?:muell\w*|tonne\w*|abfall\w*|gelbe[nr]?\s+sack|papier\w*|abholung)\b")
GEFRAGT = set()


def rhythmus(text):
    t = _norm(text)
    if MONAT_RE.search(t):
        return "monat"
    if WOCHE_RE.search(t):
        return "woche"
    if JAHR_RE.search(t):
        return "jahr"
    return None


def _wochentag(t):
    for w, i in TAGE_S.items():
        if re.search(r"\b" + w + r"\b", t):
            return i
    m = re.search(r"\b(?:jede[nr]?|immer\s+(?:am\s+)?)\s*(" + "|".join(termine.WOCHENTAGE) + r")\b", t)
    return termine.WOCHENTAGE.index(m[1]) if m else None


def mitdenken(text, jetzt):
    """Alex erzaehlt eine Regelmaessigkeit ("Die Muelltonne muss mittwochs raus") -> einmal knapp anbieten."""
    if (AUS_DATEI.parent / "mitdenken.aus").exists():
        return "", None
    t = _norm(text)
    tag = _wochentag(t)
    if tag is None or FRAGE.search(t) or VERGANGEN.search(t) or rhythmus(text) != "woche":
        return "", None
    titel = satz_rest(text)
    if not titel or len(titel.split()) > 6:
        return "", None
    schluessel = (tag, frozenset(termine._woerter(titel)))
    if schluessel in GEFRAGT:
        return "", None
    GEFRAGT.add(schluessel)
    muell = bool(MUELL_RE.search(t))
    erinner_tag = (tag - 1) % 7 if muell else tag
    uhr = satz_uhrzeit(text)
    if muell:
        zeit, vorher, wann = "19:00", 0, f"am {termine.WOCHENTAGE[erinner_tag].capitalize()}abend um 19 Uhr"
    elif uhr:
        zeit, vorher, wann = uhr, 60, "eine Stunde vorher"
    else:
        zeit, vorher, wann = "08:00", 0, f"{termine.WOCHENTAGE[erinner_tag]}s um 8 Uhr"
    # schon vorhanden? (z. B. die Muelltonnen-Erinnerung vom 13.12.)
    with jarvis.verbinden() as db:
        zeilen = db.execute("SELECT titel, beginn FROM termine WHERE aktiv AND woechentlich").fetchall()
    for alt_titel, alt_beginn in zeilen:
        if alt_beginn.astimezone(termine.ZONE).weekday() == erinner_tag and termine._woerter(alt_titel) & termine._woerter(titel):
            print(f"Freie Termine: Mitdenken unnoetig, gibt es schon: {alt_titel}", flush=True)
            return "", None
    heute = termine.jetzt().date()
    datum = heute + timedelta(days=(erinner_tag - heute.weekday()) % 7 or 7)
    if muell:
        titel = f"{titel}, morgen ist {termine.WOCHENTAGE[tag].capitalize()}"
    RUECKFRAGE.update(text=text, zeit=jetzt, vorschlag={"titel": titel, "datum": datum.isoformat(), "uhrzeit": zeit, "vorher": vorher})
    print(f"Freie Termine: Mitdenken, biete an: {RUECKFRAGE['vorschlag']}", flush=True)
    return "fest", f"Soll ich dich jede Woche {wann} dran erinnern?"


_ORD = ["erst", "zweit", "dritt", "viert", "fuenft", "sechst", "siebt", "acht", "neunt", "zehnt", "elft", "zwoelft",
        "dreizehnt", "vierzehnt", "fuenfzehnt", "sechzehnt", "siebzehnt", "achtzehnt", "neunzehnt", "zwanzigst"]
_ORD += [e + "undzwanzigst" for e in ("ein", "zwei", "drei", "vier", "fuenf", "sechs", "sieben", "acht", "neun")]
_ORD += ["dreissigst", "einunddreissigst"]
_ORD_RE = r"(" + "|".join(sorted(_ORD, key=len, reverse=True)) + r")(?:e[nrsm]?)?"
_JAHRWORT = {"sechsundzwanzig": 26, "siebenundzwanzig": 27, "achtundzwanzig": 28, "neunundzwanzig": 29, "dreissig": 30}
_JAHR_RE = r"(?:zweitausend\s*)?(" + "|".join(_JAHRWORT) + r")"


def _gesprochen(t):
    """Whisper-Schreibweisen in Ziffern: "vierter erster siebenundzwanzig" -> "4.1.27", "am vierzehnten" -> "am 14."."""
    nr = lambda w: _ORD.index(w) + 1
    t = re.sub(r"\b" + _ORD_RE + r"\s+" + _ORD_RE + r"(?:\s+" + _JAHR_RE + r")?\b",
               lambda m: f"{nr(m[1])}.{nr(m[2])}." + (str(_JAHRWORT[m[3]]) if m[3] else ""), t)
    t = re.sub(r"\b" + _ORD_RE + r"\s+(" + "|".join(MONATE) + r")\b", lambda m: f"{nr(m[1])}. {m[2]}", t)
    t = re.sub(r"\b(am|den|zum|ab)\s+" + _ORD_RE + r"\b", lambda m: f"{m[1]} {nr(m[2])}.", t)
    return t


DATUM_MIT_PUNKT = re.compile(r"\b\d{1,2}\s*\.\s*\d{1,2}\s*\.\s*(?:\d{4}|\d{2})?")


def satz_datum(satz, heute=None):
    """Eigener Datumsrechner: liefert einen Text, den termine.datum_lesen versteht, oder None."""
    heute = heute or termine.jetzt().date()
    t = _gesprochen(_norm(satz))
    for m in re.finditer(r"\b(\d{1,2})\s*\.\s*(\d{1,2})(?:\s*\.\s*(\d{4}|\d{2}(?!\d))?|(?![\d.]|\s*uhr))", t):
        if 1 <= int(m[2]) <= 12 and 1 <= int(m[1]) <= 31:
            return f"{int(m[1])}.{int(m[2])}." + (m[3] or "")   # "4.1.27" -> 2027, "4.1." -> naechstes 4.1.
    m = re.search(r"\b(?:am|den|zum|ab|jeden)\s+(\d{1,2})\s*\.(?!\s*\d)", t)
    if m and 1 <= int(m[1]) <= 31:   # "am 14." -> dieser Monat, sonst naechster
        tag, monat, jahr = int(m[1]), heute.month, heute.year
        if tag < heute.day:
            monat, jahr = (1, jahr + 1) if monat == 12 else (monat + 1, jahr)
        try:
            return date(jahr, monat, tag).isoformat()
        except ValueError:
            return None
    m = re.search(r"\b(\d{1,2})\s*\.?\s*(" + "|".join(MONATE) + r")\b(?:\s+(\d{4}|\d{2})(?!\d|\s*uhr))?", t)
    if m:
        jahr = (int(m[3]) + (2000 if len(m[3]) == 2 else 0)) if m[3] else heute.year
        d = date(jahr, MONATE.index(m[2]) + 1, int(m[1]))
        if not m[3] and d < heute:
            d = date(jahr + 1, d.month, d.day)
        return d.isoformat()
    if re.search(r"\buebermorgen\b", t):
        return "uebermorgen"
    if re.search(r"\bmorgen\b(?!s)", t) and not re.search(r"\bmorgen\s+(?:frueh|vormittag)\b.*\bheute\b", t):
        return "morgen"
    m = re.search(r"\b(naechste\w*|kommende\w*|diese\w*)?\s*(" + "|".join(termine.WOCHENTAGE) + r")s?\b", t)
    if m:
        tage = (termine.WOCHENTAGE.index(m[2]) - heute.weekday()) % 7
        if tage == 0 and not re.search(r"\bheute\b", t):
            tage = 7                 # "am Sonntag" an einem Sonntag meint den naechsten
        if m[1] and m[1].startswith(("naechste", "kommende")) and re.search(r"\bnaechste\w*\s+woche\b", t):
            tage += 7 if tage < 7 else 0
        if re.search(r"\bin\s+(?:einer|1)\s+woche\b", t):
            tage += 7                # Alex 13.12.2026: "Montag in einer Woche" = der Montag danach
        return (heute + timedelta(days=tage)).isoformat()
    if re.search(r"\bheute\b", t):
        return "heute"
    return None


FUELL = re.compile(r"\b(?:jarvis|termin\w*|trag\w*|ein|eintragen|bitte|am|um|den|der|die|das|fuer|morgen|uebermorgen|heute|"
                   r"naechste\w*|kommende\w*|in|einer|woche|uhr|halb|viertel|nach|vor|mittags?|abends?|nachmittags?|"
                   r"vormittags?|frueh|morgens|ich|hab\w*|bin|muss|zum|zur|beim|bei|ist|soll|noch|kommt|kommen|geht|gehe|fahre|faehrt|hat|habe|mal|so|gegen|jede[nrs]?|immer|woechentlich|monatlich|jaehrlich|jahr|monats?|im|des|"
                   + "|".join(MONATE + termine.WOCHENTAGE + [w + "s" for w in termine.WOCHENTAGE] + list(ZAHLWORT)) + r")\b", re.I)


def satz_rest(satz):
    """Was vom Satz nach Datum/Uhrzeit/Fuellwoertern bleibt: "14.12. 9 Uhr, Termin, Reifenwechsel" -> "Reifenwechsel"."""
    t = re.sub(r"\d+[\d.:]*", " ", satz or "")
    worte = [w for w in re.findall(r"[A-Za-zÄÖÜäöüß-]+", t) if not FUELL.fullmatch(_norm(w)) and len(w) > 1]
    return " ".join(worte).strip()


def _zahl(w):
    return int(w) if w.isdigit() else ZAHLWORT.get(w)


def satz_uhrzeit(satz):
    """Eigene Uhrzeit: "um 3" -> 15:00, "halb vier" -> 15:30, "viertel nach 10" -> 10:15. None, wenn keine genannt."""
    t = DATUM_MIT_PUNKT.sub(" ", _gesprochen(_norm(satz)))          # Datum raus, sonst wird "4.1.27" zu 1:27
    t = re.sub(r"\b(?:am|den|zum|ab)\s+\d{1,2}\s*\.(?!\s*\d)", " ", t)  # "am 14." ist kein "14 Uhr"
    h = mi = None
    m = re.search(r"\b(\d{1,2})\s*[:.]\s*(\d{2})\b(?!\s*\.)", t)
    if m:
        h, mi = int(m[1]), int(m[2])
    if h is None:
        m = re.search(r"\bhalb\s+" + _ZAHL + r"\b", t)
        if m:
            h, mi = (_zahl(m[1]) - 1) % 12 or 12, 30
    if h is None:
        m = re.search(r"\bviertel\s+(nach|vor)\s+" + _ZAHL + r"\b", t)
        if m:
            h, mi = (_zahl(m[2]), 15) if m[1] == "nach" else ((_zahl(m[2]) - 1) % 12 or 12, 45)
    if h is None:
        m = re.search(r"\b" + _ZAHL + r"\s*uhr(?:\s*(\d{1,2})\b)?", t) or re.search(r"\bum\s+" + _ZAHL + r"\b(?!\s*\.)", t)
        if m:
            h, mi = _zahl(m[1]), int(m.group(2)) if m.lastindex and m.lastindex >= 2 and m.group(2) else 0
    if h is None and re.search(r"\bmittags?\b", t):
        h, mi = 12, 0
    if h is None or h > 23 or mi > 59:
        return None
    if h < 12 and re.search(r"\b(?:abends?|nachmittags?|nachts?)\b", t) and not (h <= 4 and re.search(r"\bnachts?\b", t)):
        h += 12
    elif 1 <= h <= 7 and not re.search(r"\b(?:morgens|frueh|vormittags?|nachts?)\b", t):
        h += 12                  # "um 3" beim Termin meint fast immer 15 Uhr
    return f"{h:02d}:{mi:02d}"
