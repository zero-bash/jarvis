"""Jarvis' lokaler Terminkalender: Speicher in der Jarvis-Datenbank, Erinnerungen per HA-Ansage am PC."""
import os
import re
import time
import threading
from datetime import datetime, date, timedelta
from zoneinfo import ZoneInfo

import requests

import jarvis

ZONE = ZoneInfo("Europe/Berlin")
ANSAGE_URL = os.environ.get("ANSAGE_WEBHOOK", "https://192.168.1.10/api/webhook/CHANGE-ME-ansage")
HEIMNETZ_CA = os.environ.get("HEIMNETZ_CA", str(__import__("pathlib").Path(__file__).resolve().parent / "heimnetz-ca.pem"))  # Zertifikat der eigenen Heimnetz-CA (HTTPS zu Home Assistant)
SPAET_MINUTEN = 10
GANZTAGS_ERINNERUNG = 8  # ganztaegige Termine: Erinnerung morgens um 8 Uhr, nie nachts  # verpasste Erinnerungen werden hoechstens so lange nachgeholt

WOCHENTAGE = ["montag", "dienstag", "mittwoch", "donnerstag", "freitag", "samstag", "sonntag"]
MONATE = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September",
          "Oktober", "November", "Dezember"]


def tabelle():
    with jarvis.verbinden() as db:
        db.execute("CREATE TABLE IF NOT EXISTS termine (id serial PRIMARY KEY, titel text NOT NULL, "
                   "beginn timestamptz NOT NULL, ganztags boolean NOT NULL DEFAULT false, "
                   "erinnerung timestamptz, erinnert boolean NOT NULL DEFAULT false, "
                   "aktiv boolean NOT NULL DEFAULT true, angelegt timestamptz NOT NULL DEFAULT now())")
        db.execute("ALTER TABLE termine ADD COLUMN IF NOT EXISTS jaehrlich boolean NOT NULL DEFAULT false")


def jetzt():
    return datetime.now(ZONE)


def datum_lesen(text, heute=None):
    heute = heute or jetzt().date()
    t = (text or "").strip().lower().replace("ü", "ue").rstrip(".")
    t = {"today": "heute", "tomorrow": "morgen", "day after tomorrow": "uebermorgen"}.get(t, t)
    t = re.sub(r"^(?:am|fuer|für|den|dem)\s+", "", t)
    if not t or t == "heute":
        return heute
    if t == "morgen":
        return heute + timedelta(days=1)
    if t in ("uebermorgen", "übermorgen"):
        return heute + timedelta(days=2)
    m = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", t)
    if m:
        return date(int(m[1]), int(m[2]), int(m[3]))
    m = re.fullmatch(r"(\d{1,2})\.\s*(\d{1,2})\.?\s*(\d{2,4})?", t)
    if m:
        jahr = int(m[3]) if m[3] else heute.year
        jahr += 2000 if jahr < 100 else 0
        d = date(jahr, int(m[2]), int(m[1]))
        if not m[3] and d < heute:
            d = date(jahr + 1, d.month, d.day)
        return d
    naechste = t.startswith(("naechste", "nächste", "kommende"))
    for i, name in enumerate(WOCHENTAGE):
        if name in t:
            tage = (i - heute.weekday()) % 7
            if naechste and tage == 0:
                tage = 7
            return heute + timedelta(days=tage)
    raise ValueError(f"Datum nicht verstanden: {text}")


def zeit_lesen(text):
    t = (text or "").strip().lower().replace("uhr", " ").strip()
    if not t:
        return None
    m = re.fullmatch(r"(\d{1,2})(?:\s*[:.]\s*(\d{2}))?\s*(\d{2})?", t)
    if m:
        h, mi = int(m[1]), int(m[2] or m[3] or 0)
        if h < 24 and mi < 60:
            return h, mi
    raise ValueError(f"Uhrzeit nicht verstanden: {text}")


def sprechen(beginn, ganztags):
    b = beginn.astimezone(ZONE)
    heute = jetzt().date()
    if b.date() == heute:
        tag = "heute"
    elif b.date() == heute + timedelta(days=1):
        tag = "morgen"
    else:
        tag = f"{WOCHENTAGE[b.weekday()].capitalize()}, {b.day}. {MONATE[b.month - 1]}"
    if ganztags:
        return tag
    return f"{tag} um {b.hour}:{b.minute:02d} Uhr"


def eintragen(titel, datum, uhrzeit=None, erinnerung_minuten=None, jaehrlich=False):
    titel = (titel or "").strip() or "Termin"
    tag = datum_lesen(datum)
    zeit = zeit_lesen(uhrzeit)
    ganztags = zeit is None
    beginn = datetime(tag.year, tag.month, tag.day, *(zeit or (0, 0)), tzinfo=ZONE)
    erinnerung = None
    if ganztags:
        morgens = datetime(tag.year, tag.month, tag.day, GANZTAGS_ERINNERUNG, 0, tzinfo=ZONE)
        erinnerung = morgens if morgens > jetzt() else None
    if not ganztags:
        vorher = max(0, int(float(erinnerung_minuten or 0)))
        erinnerung = beginn - timedelta(minutes=vorher)
        if beginn < jetzt():
            return {"ok": False, "text": f"Der Zeitpunkt {sprechen(beginn, False)} liegt in der Vergangenheit. Frag nach dem richtigen Tag."}
    with jarvis.verbinden() as db:
        nr = db.execute("INSERT INTO termine (titel, beginn, ganztags, erinnerung, erinnert, jaehrlich) VALUES (%s, %s, %s, %s, %s, %s) RETURNING id",
                        (titel, beginn, ganztags, erinnerung, erinnerung is not None and erinnerung <= jetzt(), bool(jaehrlich))).fetchone()[0]
    print(f"Termin {nr} eingetragen: {titel} {beginn.isoformat()} (Erinnerung {erinnerung})", flush=True)
    hinweis = ""
    if ganztags and erinnerung is not None:
        hinweis = f" Ich erinnere dich an dem Tag um {GANZTAGS_ERINNERUNG} Uhr."
    elif erinnerung is not None:
        hinweis = (" Ich erinnere dich zur Terminzeit." if erinnerung == beginn else
                   f" Ich erinnere dich {int((beginn - erinnerung).total_seconds() // 60)} Minuten vorher.")
    wieder = " Jedes Jahr wiederkehrend." if jaehrlich else ""
    return {"ok": True, "text": f"Eingetragen: {titel}, {sprechen(beginn, ganztags)}{', ganztägig' if ganztags else ''}.{wieder}{hinweis}"}


def zeitraum_lesen(zeitraum):
    heute = jetzt().date()
    z = (zeitraum or "heute").strip().lower()
    z = {"today": "heute", "tomorrow": "morgen", "this week": "woche", "next week": "naechste woche",
         "week": "woche", "upcoming": "demnaechst"}.get(z, z)
    if "woche" in z or "week" in z:
        if "naechste" in z.replace("ä", "ae") or "kommende" in z:
            start = heute + timedelta(days=7 - heute.weekday())
            return start, start + timedelta(days=7), "nächste Woche"
        return heute, heute + timedelta(days=7), "die nächsten sieben Tage"
    for i, monat in enumerate(MONATE):
        if monat.lower() in z or (i == 2 and "maerz" in z):
            jahr = heute.year + (1 if i + 1 < heute.month else 0)
            start = max(heute, date(jahr, i + 1, 1))
            ende = date(jahr + (i == 11), (i + 1) % 12 + 1, 1)
            return start, ende, f"den {monat}"
    if z in ("demnaechst", "demnächst", "alle", "kommende"):
        return heute, heute + timedelta(days=30), "in den nächsten 30 Tagen"
    try:
        tag = datum_lesen(z)
    except ValueError:
        print(f"Zeitraum unklar, nehme sieben Tage: {zeitraum}", flush=True)
        return heute, heute + timedelta(days=7), "die nächsten sieben Tage"
    name = "heute" if tag == heute else "morgen" if tag == heute + timedelta(days=1) else f"den {tag.day}. {MONATE[tag.month - 1]}"
    return tag, tag + timedelta(days=1), name


def liste(zeitraum="heute"):
    von, bis, name = zeitraum_lesen(zeitraum)
    a = datetime(von.year, von.month, von.day, tzinfo=ZONE)
    b = datetime(bis.year, bis.month, bis.day, tzinfo=ZONE)
    with jarvis.verbinden() as db:
        zeilen = db.execute("SELECT titel, beginn, ganztags FROM termine WHERE aktiv AND beginn >= %s AND beginn < %s ORDER BY beginn",
                            (a, b)).fetchall()
    if not zeilen:
        return {"ok": True, "anzahl": 0, "text": f"Für {name} ist nichts eingetragen."}
    teile = [f"{t}: {sprechen(s, g)}" for t, s, g in zeilen]
    kopf = ("im " + name[4:] if name[4:] in MONATE else "am " + name[4:]) if name.startswith("den ") else ("für " + name if name.startswith("die ") else name)
    return {"ok": True, "anzahl": len(zeilen), "text": f"Termine {kopf}: " + "; ".join(teile) + "."}


def abschalten(titel=None, datum=None, uhrzeit=None):
    bedingung, werte = ["aktiv", "beginn >= %s"], [datetime.combine(jetzt().date(), datetime.min.time(), ZONE)]
    if datum:
        tag = datum_lesen(datum)
        bedingung.append("beginn >= %s AND beginn < %s")
        werte += [datetime(tag.year, tag.month, tag.day, tzinfo=ZONE), datetime(tag.year, tag.month, tag.day, tzinfo=ZONE) + timedelta(days=1)]
        zeit = zeit_lesen(uhrzeit)
        if zeit:
            bedingung.append("beginn = %s")
            werte.append(datetime(tag.year, tag.month, tag.day, *zeit, tzinfo=ZONE))
    if titel:
        bedingung.append("titel ILIKE %s")
        werte.append(f"%{titel.strip()}%")
    with jarvis.verbinden() as db:
        zeilen = db.execute("SELECT id, titel, beginn, ganztags FROM termine WHERE " + " AND ".join(bedingung) + " ORDER BY beginn",
                            werte).fetchall()
        if len(zeilen) == 1:
            db.execute("UPDATE termine SET aktiv = false WHERE id = %s", (zeilen[0][0],))
    if not zeilen:
        return {"ok": False, "text": "Dazu habe ich keinen Termin gefunden."}
    if len(zeilen) > 1:
        return {"ok": False, "text": "Das passt auf mehrere Termine: " + "; ".join(f"{t}, {sprechen(s, g)}" for _, t, s, g in zeilen[:5])
                + ". Frag nach, welcher gemeint ist."}
    nr, t, s, g = zeilen[0]
    print(f"Termin {nr} abgeschaltet: {t}", flush=True)
    return {"ok": True, "text": f"Abgesagt: {t}, {sprechen(s, g)}."}


def befehl(daten):
    ergebnis = _befehl(daten)
    print(f"Kalender: {daten} -> {ergebnis.get('text')}", flush=True)
    return ergebnis


def _befehl(daten):
    aktion = (daten.get("aktion") or "").strip().lower()
    try:
        if aktion == "eintragen":
            return eintragen(daten.get("titel"), daten.get("datum"), daten.get("uhrzeit"), daten.get("erinnerung_minuten"),
                             daten.get("jaehrlich") or "geburtstag" in (daten.get("titel") or "").lower())
        if aktion == "liste":
            return liste(daten.get("zeitraum"))
        if aktion == "abschalten":
            return abschalten(daten.get("titel"), daten.get("datum"), daten.get("uhrzeit"))
        return {"ok": False, "text": f"Unbekannte Aktion: {aktion}"}
    except ValueError as fehler:
        return {"ok": False, "text": f"{fehler}. Frag kurz nach."}


def weiterschieben():
    heute = datetime.combine(jetzt().date(), datetime.min.time(), ZONE)
    with jarvis.verbinden() as db:
        for nr, titel, beginn, erinnerung in db.execute("SELECT id, titel, beginn, erinnerung FROM termine WHERE aktiv AND jaehrlich AND beginn < %s", (heute,)).fetchall():
            b = beginn.astimezone(ZONE)
            while b < heute:
                b = b.replace(year=b.year + 1) if not (b.month == 2 and b.day == 29) else b.replace(year=b.year + 1, day=28)
            e = None if erinnerung is None else b + (erinnerung - beginn)
            db.execute("UPDATE termine SET beginn = %s, erinnerung = %s, erinnert = false WHERE id = %s", (b, e, nr))
            print(f"Jaehrlicher Termin {nr} weitergeschoben: {titel} -> {b.date()}", flush=True)


def erinnern_schleife():
    while True:
        try:
            weiterschieben()
            with jarvis.verbinden() as db:
                faellig = db.execute("SELECT id, titel, beginn, erinnerung, ganztags FROM termine WHERE aktiv AND NOT erinnert "
                                     "AND erinnerung <= now() ORDER BY erinnerung").fetchall()
            for nr, titel, beginn, erinnerung, ganztags in faellig:
                if jetzt() - erinnerung > timedelta(minutes=SPAET_MINUTEN):
                    print(f"Erinnerung {nr} verpasst (zu spaet): {titel}", flush=True)
                else:
                    rest = int((beginn - jetzt()).total_seconds() // 60) + 1
                    satz = (f"Erinnerung: Heute ist {titel}." if ganztags else f"Erinnerung: {titel}, jetzt um {beginn.astimezone(ZONE).hour}:{beginn.astimezone(ZONE).minute:02d} Uhr."
                            if rest <= 1 else f"Erinnerung: In {rest} Minuten, {titel}.")
                    r = requests.post(ANSAGE_URL, json={"text": satz}, timeout=15, verify=HEIMNETZ_CA)
                    if r.status_code >= 300:
                        print(f"Erinnerung {nr} nicht angesagt: HTTP {r.status_code}", flush=True)
                        continue
                    print(f"Erinnerung {nr} angesagt: {satz}", flush=True)
                with jarvis.verbinden() as db:
                    db.execute("UPDATE termine SET erinnert = true WHERE id = %s", (nr,))
        except Exception as fehler:
            print(f"Erinnerungs-Schleife: {fehler}", flush=True)
        time.sleep(20)


def starten():
    tabelle()
    threading.Thread(target=erinnern_schleife, daemon=True).start()


def zeitraum_aus_satz(text):
    s = text.lower()
    if re.search(r"\bn(?:ä|ae)chste[nr]?\s+woche\b", s):
        return "naechste woche"
    if re.search(r"(?:ü|ue)bermorgen", s):
        return "uebermorgen"
    if re.search(r"\bmorgen\b", s) and not re.search(r"\bguten\s+morgen\b", s):
        return "morgen"
    for name in WOCHENTAGE:
        if re.search(rf"\b{name}\b", s):
            return name
    for monat in MONATE:
        if re.search(rf"\b{monat.lower()}\b", s):
            return monat.lower()
    m = re.search(r"\b(\d{1,2}\.\s*\d{1,2}\.(?:\d{2,4})?)", s)
    if m:
        return m[1]
    if re.search(r"\bheute\b", s) and not re.search(r"\bwoche\b", s):
        return "heute"
    return "woche"
