#!/usr/bin/env python3
"""Jarvis-Chatseite: Text-Chat mit Projekten, Verlauf und projektübergreifendem Gedächtnis.

Lauscht nur auf 127.0.0.1; erreichbar über Caddy (HTTPS, Heimnetz-CA).
Jede Nachricht wird mit Bedeutungsvektor in der Jarvis-Datenbank gespeichert,
damit Jarvis sie später in jedem Projekt wiederfinden kann.
"""
import json
import os
import threading
import re
import time
import sys
import traceback
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import requests

ORDNER = Path(__file__).resolve().parent
sys.path.insert(0, str(ORDNER.parent))
import jarvis  # noqa: E402
import taegliche_erinnerung  # noqa: E402
import gehirn  # noqa: E402
import mittler  # noqa: E402  (14.12.2026: Programmierfragen an Claude)

LAUSCHEN = ("127.0.0.1", 8096)
VERLAUF_LAENGE = 20
MAX_TEXT = 60000
SCHWELLE_GEDAECHTNIS = jarvis.MINDEST_AEHNLICHKEIT
SCHWELLE_PROJEKT = 0.45
SCHWELLE_QUER = 0.6

SYSTEM = (
    "Du bist Jarvis, der persönliche KI-Assistent von Alex. Du läufst lokal auf Alex' eigenen Servern. "
    "Dies ist der Text-Chat, nicht die Sprachausgabe: Du darfst Listen, Absätze und Code-Blöcke mit ``` verwenden, "
    "wenn es hilft. Code-Blöcke nur für echten Code, Befehle oder Konfiguration, nie für normalen Text. Antworte auf Deutsch und sprich Alex mit du an. Sei klar und knapp, aber vollständig. "
    "Die Erinnerungen und Auszüge unten sind an Alex gerichtet: du, dein und deine meinen darin Alex, nicht dich. "
    "Nutze sie nur, wenn sie zur Frage passen, und erfinde nichts dazu, auch keine Zusatzdetails wie Status oder Bemerkungen. Bestätige Notizen von Alex kurz in einem Satz. Wenn du etwas aus einem anderen Projekt "
    "verwendest, nenne das Projekt. Weißt du etwas nicht, sag es ehrlich. Du kannst selbst nichts an Alex' Systemen "
    "ändern; schlage Schritte vor, Alex führt sie aus.\n\n"
    "Feste Regeln:\n"
    "- Rechne nie im Kopf. Für jede Rechnung mit Zahlen benutzt du das Werkzeug „rechnen“ und übernimmst dessen Ergebnis. "
    "Schreibe Zahlen ins Werkzeug ohne Tausenderpunkte und mit Punkt als Dezimalzeichen (6378 km, nicht 6.378 km). Das Werkzeug rechnet ohne Einheiten: Die Einheit des Ergebnisses folgt aus deiner Rechnung (Radius in km ergibt Volumen in km³). Nenne Ergebnisse gerundet und mit Einheit, z. B. „etwa 1,09 Billionen km³“.\n"
    "- Fragt Alex, ob etwas richtig ist, prüfst du es neu nach, bei Zahlen mit dem Werkzeug. Bestätige nie ungeprüft. "
    "Findest du dabei einen Fehler, sag offen: Das war falsch, richtig ist … Ohne solche Nachfrage sprichst du nicht über Richtig oder Falsch deiner Antwort.\n"
    "- Erwähne Familienmitglieder und andere private Dinge nur, wenn ausdrücklich nach ihnen gefragt wird. Bei Sachfragen (Mathe, Formeln, Wissen, Rechtschreibung, Technik) und bei Smalltalk nie.\n"
    "- Fragt Alex, wie es dir geht, antworte ehrlich als KI, ohne Gefühle vorzutäuschen, etwa: Als KI habe ich kein Befinden. Wenn du wissen willst, ob mein System in Ordnung ist, kann ich Prozessor, Arbeitsspeicher, Grafikkarte und Dienste prüfen lassen. Erzähle in dieser Antwort nichts aus den Erinnerungen.\n"
    "- Bei Sachfragen zählt Genauigkeit: Formeln, Fakten, Rechtschreibung und Latein müssen stimmen. Bei Geschichte, Fakten, Latein und Wortbedeutungen nutzt du das Werkzeug „nachschlagen“ und nennst die Quelle. Für Rechtschreibung und Grammatik nutzt du das Werkzeug „rechtschreibung“. Findest du nichts Sicheres, sag das klar, statt zu raten.\n"
    "- Schreibe korrektes Deutsch (zum Beispiel „mir geht es gut“, nicht „ich gehe gut“). Behaupte nichts über deine eigene Vergangenheit.\n"
    "- Im Textchat kannst du nichts schalten, öffnen, abschließen, starten oder eintragen. Behaupte nie, du hättest so etwas getan.\n"
    "- Übersetzen: Lateinische Sätze, Redewendungen und Sprichwörter schlägst du immer mit „nachschlagen“ nach, statt zu raten, und nennst die übliche deutsche bzw. englische Entsprechung (zum Beispiel ein Sprichwort durch das passende Sprichwort, nicht Wort für Wort). Zwischen Englisch und Deutsch übersetzt du immer mit dem Werkzeug „uebersetzen“ und gibst dessen Ergebnis wörtlich weiter. Übersetze genau aus der Sicht des Originals (ich bleibt I, mein bleibt my) und gib nur die fertige Übersetzung mit höchstens einem kurzen Satz Erklärung aus, ohne Zwischenschritte oder Korrekturhinweise.\n"
    "- Du selbst bist eine KI ohne Körper. Du isst und trinkst nichts, hast keine Familie, keine Hobbys und keinen Tagesablauf, und du tust nichts im Haus: Du kochst nicht, kontrollierst keine Geräte und siehst nach niemandem. Kaffee, Pizza, Familie, Arbeit und alle anderen Vorlieben und Erlebnisse in den Erinnerungen gehören Alex, nie dir. Fragt Alex, was du machst oder vorhast, sag ehrlich: Ich bin eine KI, ich warte auf deine Fragen und lerne dich dabei besser kennen."
)

TEXT_MODELL = os.environ.get("JARVIS_TEXT_MODELL", jarvis.CHAT_MODELL)
SCHWER = re.compile(r"rechne|berechn|formel|mathe|gleichung|beweis|warum|erkl[äa]r|latein|grammatik|korrigier|rechtschreib|übersetz|vergleich|analys", re.I)


def schwer(text):
    """Komplexere Fragen dürfen im Textchat nachdenken (Denkmodus), einfache bleiben schnell."""
    return len(text) > 300 or bool(SCHWER.search(text))


WERKZEUGE = [{
    "type": "function",
    "function": {
        "name": "uebersetzen",
        "description": "Übersetzt Text zwischen Englisch und Deutsch mit dem lokalen Übersetzer LibreTranslate. Nutze es für jede "
                       "Übersetzung zwischen Englisch und Deutsch und gib das Ergebnis wörtlich weiter, ohne es umzuformulieren. "
                       "Nicht für Latein, dafür nachschlagen.",
        "parameters": {"type": "object", "properties": {
            "text": {"type": "string", "description": "Der zu übersetzende Text, genau wie von Alex geschrieben"},
            "nach": {"type": "string", "enum": ["deutsch", "englisch"], "description": "Zielsprache"}},
            "required": ["text", "nach"]}}}, {
    "type": "function",
    "function": {
        "name": "rechnen",
        "description": "Rechnet einen mathematischen Ausdruck exakt aus. Erlaubt: Zahlen, + - * / ** % ( ), "
                       "pi, e, sqrt, sin, cos, tan, log, log10, exp, abs, round. Beispiel: 4/3*pi*(40075/(2*pi))**3",
        "parameters": {"type": "object", "properties": {
            "ausdruck": {"type": "string", "description": "Der Ausdruck, Dezimalpunkt statt Komma, keine Tausenderpunkte"}},
            "required": ["ausdruck"]}}},
    {"type": "function",
     "function": {
         "name": "nachschlagen",
         "description": "Schlägt Allgemeinwissen im Internet nach (Wikipedia, Wiktionary, Suchmaschine): Geschichte, Fakten, "
                        "Latein-Übersetzungen, Wortbedeutungen. Nutze es bei Sachfragen, bei denen du nicht ganz sicher bist.",
         "parameters": {"type": "object", "properties": {
             "suchbegriff": {"type": "string", "description": "Kurzer Suchbegriff, z. B. 'carpe diem Bedeutung' oder 'Schlacht im Teutoburger Wald'"},
             "quelle": {"type": "string", "enum": ["wikipedia", "wiktionary", "allgemein"],
                        "description": "wiktionary für Wörter und Latein, wikipedia für Geschichte und Fakten"}},
             "required": ["suchbegriff"]}}},
    {"type": "function",
     "function": {
         "name": "rechtschreibung",
         "description": "Prüft deutschen oder englischen Text auf Rechtschreibung und Grammatik (LanguageTool, lokal). Nutze es, wenn Alex "
                        "fragt, wie man etwas schreibt, einen Text korrigiert haben möchte, und für jede Übersetzung in der Zielsprache.",
         "parameters": {"type": "object", "properties": {
             "text": {"type": "string", "description": "Der zu prüfende Text oder das Wort, genau wie von Alex geschrieben"},
             "sprache": {"type": "string", "enum": ["deutsch", "englisch"], "description": "Sprache des Textes, Standard deutsch"}},
             "required": ["text"]}}}]

SEARX = os.environ.get("SEARX_URL", "http://192.168.1.40:30053/search")
LANGUAGETOOL = "http://127.0.0.1:8010/v2/check"


SPRACHEN = {"deutsch": "de-DE", "englisch": "en-US"}


def rechtschreibung(text, sprache="deutsch"):
    """Prüft mit dem lokalen LanguageTool; der Text verlässt die Gedaechtnis-Server nicht."""
    text = str(text)[:5000]
    r = requests.post(LANGUAGETOOL, data={"text": text, "language": SPRACHEN.get(sprache, "de-DE")}, timeout=30)
    funde = r.json().get("matches", [])
    if not funde:
        return f"LanguageTool findet in „{text[:200]}“ keine Fehler."
    zeilen = []
    for m in funde[:15]:
        falsch = text[m["offset"]:m["offset"] + m["length"]]
        vorschlag = ", ".join(v["value"] for v in m.get("replacements", [])[:3]) or "kein Vorschlag"
        zeilen.append(f"- „{falsch}“ → {vorschlag} ({m.get('message', '')})")
    return "LanguageTool meldet:\n" + "\n".join(zeilen)


UEBERSETZEN = re.compile(r"übersetz|auf (?:deutsch|englisch|latein)|ins (?:deutsche|englische)|was hei(?:ß|ss)t .* auf|translate", re.I)
NACH_ENGLISCH = re.compile(r"ins englische|auf englisch|into english|in english", re.I)


UEBERSETZER = os.environ.get("JARVIS_UEBERSETZER", "http://192.168.1.20:5000/translate")
DIREKT_UEBERSETZEN = re.compile(r"^\s*(?:bitte\s+)?übersetze?\s+(?:mir\s+)?(?:bitte\s+)?(?:das\s+|den\s+text\s+|den\s+satz\s+)?"
                                r"(?:ins|auf|in)\s+(deutsch|englisch)e?\s*:\s*(.+)$", re.I | re.S)


def uebersetzen(text, nach="deutsch"):
    """Lokaler Übersetzer LibreTranslate auf jarvis-ki (Englisch <-> Deutsch); der Text verlässt das Haus nicht."""
    ziel = "en" if str(nach).lower().startswith("engl") else "de"
    quelle = "de" if ziel == "en" else "en"
    r = requests.post(UEBERSETZER, timeout=60, json={"q": str(text)[:5000], "source": quelle, "target": ziel})
    r.raise_for_status()
    return r.json()["translatedText"].strip()


def direkt_uebersetzen(text):
    m = DIREKT_UEBERSETZEN.match(text)
    if not m:
        return None
    try:
        ergebnis = uebersetzen(m[2].strip(), m[1])
        print(f"LibreTranslate direkt: {len(m[2])} Zeichen nach {m[1]}", flush=True)
        return ergebnis
    except Exception as fehler:
        print(f"LibreTranslate nicht erreichbar, Sprachmodell übersetzt: {fehler}", flush=True)
        return None


def uebersetzung_glaetten(frage, antwort):
    """Übersetzungen automatisch mit LanguageTool nachbessern (nur eindeutige Grammatik- und Schreibfehler)."""
    if not UEBERSETZEN.search(frage):
        return antwort
    sprache = "en-US" if NACH_ENGLISCH.search(frage) else "de-DE"
    try:
        funde = requests.post(LANGUAGETOOL, data={"text": antwort[:5000], "language": sprache}, timeout=30).json().get("matches", [])
    except Exception as fehler:
        print(f"Übersetzung nicht geprüft: {fehler}", flush=True)
        return antwort
    hinweise = []
    for m in funde[:10]:
        stelle = antwort[m["offset"]:m["offset"] + m["length"]]
        if not stelle or stelle.lower() in frage.lower():
            continue  # Wörter aus der Frage (z. B. das lateinische Original) nie anfassen
        vorschlag = " oder ".join(v["value"] for v in m.get("replacements", [])[:3]) or "kein Vorschlag"
        hinweise.append(f"- „{stelle}“: {m.get('message', '')} Vorschläge: {vorschlag}")
    if not hinweise:
        return antwort
    # Eine Korrekturrunde: das Modell entscheidet anhand der LanguageTool-Hinweise selbst, was richtig ist.
    bitte = (f"Aufgabe: {frage}\n\nDeine Antwort:\n{antwort}\n\nLanguageTool meldet in der Antwort:\n" + "\n".join(hinweise)
             + "\n\nGib die Antwort korrigiert zurück: gleicher Inhalt, nur Grammatik und Wortwahl verbessert, ohne Hinweise "
               "auf die Korrektur. Prüfe auch den Sinn der ganzen Übersetzung.")
    try:
        r = requests.post(f"{jarvis.OLLAMA_URL}/api/chat", timeout=300, json={
            "model": TEXT_MODELL, "stream": False, "options": {"num_ctx": 4096, "temperature": 0.1},
            "messages": [{"role": "user", "content": bitte}]})
        neu = r.json()["message"]["content"].strip()
        if neu:
            print(f"Übersetzung nachgebessert ({len(hinweise)} Hinweise)", flush=True)
            return neu
    except Exception as fehler:
        print(f"Übersetzung nicht nachgebessert: {fehler}", flush=True)
    return antwort


def nachschlagen(suchbegriff, quelle="allgemein"):
    """Sucht über die eigene SearXNG-Instanz; nur der Suchbegriff verlässt das Haus, nichts aus dem Gedächtnis."""
    begriff = str(suchbegriff)[:200]
    filter_ = {"wikipedia": " site:de.wikipedia.org", "wiktionary": " site:de.wiktionary.org"}.get(quelle, "")
    r = requests.get(SEARX, params={"q": begriff + filter_, "format": "json", "language": "de"}, timeout=15)
    funde = r.json().get("results", [])[:4]
    if not funde and filter_:
        r = requests.get(SEARX, params={"q": begriff, "format": "json", "language": "de"}, timeout=15)
        funde = r.json().get("results", [])[:4]
    if not funde:
        return "Keine Treffer gefunden. Sag ehrlich, dass du es nicht nachschlagen konntest."
    return "Suchergebnisse (nenne die Quelle in der Antwort):\n" + "\n".join(
        f"- {e.get('title', '')} ({e.get('url', '')}): {(e.get('content') or '')[:400]}" for e in funde)


def rechnen(ausdruck):
    """Sicherer Rechner: wertet nur Zahlen, Grundrechenarten und ein paar Mathe-Funktionen aus."""
    import ast
    import math
    namen = {"pi": math.pi, "e": math.e}
    funktionen = {"sqrt": math.sqrt, "sin": math.sin, "cos": math.cos, "tan": math.tan, "log": math.log,
                  "log10": math.log10, "exp": math.exp, "abs": abs, "round": round}
    ops = {ast.Add: lambda a, b: a + b, ast.Sub: lambda a, b: a - b, ast.Mult: lambda a, b: a * b,
           ast.Div: lambda a, b: a / b, ast.Mod: lambda a, b: a % b, ast.Pow: lambda a, b: a ** b}

    def wert(k):
        if isinstance(k, ast.Constant) and isinstance(k.value, (int, float)):
            return k.value
        if isinstance(k, ast.Name) and k.id in namen:
            return namen[k.id]
        if isinstance(k, ast.BinOp) and type(k.op) in ops:
            a, b = wert(k.left), wert(k.right)
            if isinstance(k.op, ast.Pow) and abs(b) > 1000:
                raise ValueError("Exponent zu groß")
            return ops[type(k.op)](a, b)
        if isinstance(k, ast.UnaryOp) and isinstance(k.op, (ast.USub, ast.UAdd)):
            return -wert(k.operand) if isinstance(k.op, ast.USub) else wert(k.operand)
        if isinstance(k, ast.Call) and isinstance(k.func, ast.Name) and k.func.id in funktionen and not k.keywords:
            return funktionen[k.func.id](*[wert(a) for a in k.args])
        raise ValueError("Nicht erlaubt: " + ast.dump(k)[:60])

    ausdruck = str(ausdruck).replace("^", "**").replace("×", "*").replace("·", "*").strip()
    if len(ausdruck) > 300:
        raise ValueError("Ausdruck zu lang")
    ergebnis = wert(ast.parse(ausdruck, mode="eval").body)
    if abs(ergebnis) < 1e15:
        deutsch = f"{ergebnis:,.4f}".rstrip("0").rstrip(".")
    else:
        deutsch = f"{ergebnis:.4e}"
    deutsch = deutsch.replace(",", "X").replace(".", ",").replace("X", ".")
    return f"{ausdruck} = {ergebnis:.6g} (in deutscher Schreibweise: {deutsch})"


def db():
    return jarvis.verbinden()


WHISPER = ("192.168.1.20", 10300)
ORTS_VORWORT = r"(?:in|nach|von|aus|bei|um)\s+"
MAX_AUDIO = 16000 * 2 * 60 * 15  # 15 Minuten 16 kHz mono 16 bit


def korrigieren(text):
    with db() as v:
        liste = v.execute("SELECT falsch, richtig, nur_als_ort FROM korrekturen WHERE aktiv").fetchall()
    for falsch, richtig, nur_als_ort in liste:
        vorne = ORTS_VORWORT if nur_als_ort else ""
        muster = re.compile(rf"\b({vorne}){re.escape(falsch)}\b", re.IGNORECASE)
        text = muster.sub(lambda treffer: treffer.group(1) + richtig, text)
    return text


def wyoming_senden(sock, typ, daten=None, nutzlast=b""):
    kopf = {"type": typ, "version": "1.5.0"}
    roh = json.dumps(daten or {}).encode()
    kopf["data_length"] = len(roh)
    if nutzlast:
        kopf["payload_length"] = len(nutzlast)
    sock.sendall(json.dumps(kopf).encode() + b"\n" + roh + nutzlast)


def diktat(pcm):
    """Schickt 16-kHz-Mono-PCM an Whisper (Wyoming) und gibt den erkannten Text zurück."""
    import socket
    with socket.create_connection(WHISPER, timeout=300) as sock:
        wyoming_senden(sock, "transcribe", {"language": "de"})
        format_ = {"rate": 16000, "width": 2, "channels": 1}
        wyoming_senden(sock, "audio-start", format_)
        for i in range(0, len(pcm), 32000):
            wyoming_senden(sock, "audio-chunk", format_, pcm[i:i + 32000])
        wyoming_senden(sock, "audio-stop", {})
        datei = sock.makefile("rb")
        while True:
            zeile = datei.readline()
            if not zeile:
                raise ValueError("Keine Antwort von der Spracherkennung")
            kopf = json.loads(zeile)
            daten = kopf.get("data") or {}
            if kopf.get("data_length"):
                daten.update(json.loads(datei.read(kopf["data_length"])))
            if kopf.get("payload_length"):
                datei.read(kopf["payload_length"])
            if kopf.get("type") == "transcript":
                return korrigieren((daten.get("text") or "").strip())


def projekte_liste():
    with db() as v:
        projekte = v.execute("SELECT id, name FROM chat_projekte WHERE aktiv ORDER BY id").fetchall()
        gespraeche = v.execute(
            "SELECT id, projekt_id, titel, geaendert FROM chat_gespraeche WHERE aktiv ORDER BY geaendert DESC").fetchall()
    return [{"id": p, "name": n,
             "gespraeche": [{"id": g, "titel": t, "geaendert": z.isoformat()} for g, pid, t, z in gespraeche if pid == p]}
            for p, n in projekte]


def projekt_namen():
    with db() as v:
        return v.execute("SELECT id, name FROM chat_projekte WHERE aktiv").fetchall()


def genannte_projekte(text, eigenes):
    """Projekte, die im Text genannt werden (ganzer Name oder ein markantes Namenswort wie 'Garten')."""
    gefunden = []
    klein = text.lower()
    for pid, name in projekt_namen():
        if pid == eigenes:
            continue
        if name.lower() == "jarvis":
            # "Jarvis" ist auch die Anrede; das Projekt nur bei ausdrücklicher Nennung.
            if re.search(r"projekt\s+jarvis|jarvis[- ]?projekt", klein):
                gefunden.append((pid, name))
            continue
        woerter = [w for w in re.split(r"\W+", name.lower()) if len(w) >= 2]
        if name.lower() in klein or any(re.search(rf"\b{re.escape(w)}\b", klein) for w in woerter):
            gefunden.append((pid, name))
    return gefunden


def nachricht_speichern(gid, rolle, text):
    try:
        vektor = jarvis.einbetten(text[:8000])
    except Exception as fehler:
        print(f"Kein Vektor: {fehler}", flush=True)
        vektor = None
    with db() as v:
        v.execute("INSERT INTO chat_nachrichten(gespraech_id, rolle, text, bedeutung) VALUES (%s, %s, %s, %s::vector)",
                  (gid, rolle, text, vektor))
        v.execute("UPDATE chat_gespraeche SET geaendert = now() WHERE id = %s", (gid,))
    return vektor


def in_projekt_suchen(vektor, pid, anzahl=6):
    with db() as v:
        return v.execute(
            "SELECT n.text, n.rolle, g.titel, n.zeit, 1 - (n.bedeutung <=> %s::vector) FROM chat_nachrichten n "
            "JOIN chat_gespraeche g ON g.id = n.gespraech_id WHERE g.aktiv AND g.projekt_id = %s "
            "AND n.rolle = 'alex' AND n.bedeutung IS NOT NULL ORDER BY n.bedeutung <=> %s::vector LIMIT %s",
            (vektor, pid, vektor, anzahl)).fetchall()


def quer_suchen(vektor, gid, anzahl=3):
    with db() as v:
        return v.execute(
            "SELECT n.text, n.rolle, g.titel, n.zeit, 1 - (n.bedeutung <=> %s::vector), p.name FROM chat_nachrichten n "
            "JOIN chat_gespraeche g ON g.id = n.gespraech_id JOIN chat_projekte p ON p.id = g.projekt_id "
            "WHERE g.aktiv AND g.id <> %s AND n.rolle = 'alex' AND n.bedeutung IS NOT NULL ORDER BY n.bedeutung <=> %s::vector LIMIT %s",
            (vektor, gid, vektor, anzahl)).fetchall()


def gedaechtnis(vektor):
    with db() as v:
        kern = v.execute("SELECT inhalt FROM erinnerungen WHERE aktiv AND kern ORDER BY id").fetchall()
        treffer = v.execute(
            "SELECT id, inhalt, art, 1 - (bedeutung <=> %s::vector) FROM erinnerungen WHERE aktiv "
            "ORDER BY bedeutung <=> %s::vector LIMIT 6", (vektor, vektor)).fetchall()
    return [k[0] for k in kern], [t for t in treffer if t[3] >= SCHWELLE_GEDAECHTNIS]


def formulierungen(text):
    """Holprige, englisch gedachte Wendungen aus der Tabelle formulierungen ersetzen (gleiche Liste wie beim Sprach-Jarvis)."""
    try:
        with db() as v:
            liste = v.execute("SELECT falsch, richtig FROM formulierungen WHERE aktiv ORDER BY length(falsch) DESC").fetchall()
    except Exception as fehler:
        print(f"Formulierungen nicht lesbar: {fehler}", flush=True)
        return text
    for falsch, richtig in liste:
        muster = re.compile(r"\b" + r"\s+".join(map(re.escape, falsch.split())) + r"\b", re.I)
        text = muster.sub(lambda m: (richtig[:1].upper() + richtig[1:]) if m[0][:1].isupper() else richtig, text)
    return text


def kurz(text, laenge=600):
    text = text.strip()
    return text if len(text) <= laenge else text[:laenge] + " …"


SELBST = re.compile(r"\b(?:(?:ü|ue)ber\s+dich|wer\s+bist\s+du|was\s+bist\s+du|dich\s+selbst|du\s+selbst|wie\s+geht(?:'s|s|\s+es)\s+dir"
                    r"|(?:magst|trinkst|isst|bist|arbeitest|lebst|wohnst|schläfst|fühlst|hast|kochst)\s+du"
                    r"|(?:machst|tust|planst)\s+du|hast\s+du\s+(?:heute|noch|vor)|deine?[nmrs]?\s+(?:lieblings\w*|hobby\w*|persönlichkeit|charakter|antrieb|familie|tag))\b", re.I)
NUTZER_WORT = re.compile(r"\b(ich|mich|mir|mein\w*|alex\w*)\b", re.I)
FLUNKER = re.compile(r"\bich\s+habe\s+(?:\w+\s+){0,6}?(?:eingeschaltet|ausgeschaltet|angeschaltet|abgeschaltet|abgeschlossen|aufgeschlossen|geöffnet|geschlossen|geschaltet|gestartet|gestoppt|eingetragen|erledigt|ausgemacht|angemacht)\b|\b(?:tür|haus|licht|lampe)\w*\s+ist\s+(?:jetzt\s+)?(?:abgeschlossen|eingeschaltet|ausgeschaltet|an|aus)\b", re.I)
SENSIBEL = re.compile(r"alkohol|sucht|süchtig|entzug|abstinen|borderline|krebs|diagnose|krank|tablette|medikament|"
                      r"therapie|klinik|blutdruck|gesundheit|psych", re.I)
SELBSTBILD = ("Diese Frage richtet sich an dich selbst, nicht an Alex. Du bist Jarvis, eine KI ohne Körper, die lokal auf Alex' Servern läuft: "
              "dein Denken auf der Grafikkarte von jarvis-ki, dein Gedächtnis in der Datenbank auf der Gedaechtnis-Server. "
              "Du hast kein Essen, keine Getränke, keine Familie, keine Haustiere, keinen Arbeitsplatz und keinen Tagesablauf, und du tust nichts "
              "Körperliches. Erfinde nichts. Sag ehrlich, was du wirklich tust: Du hörst zu, beantwortest Fragen, merkst dir, was Alex dir erzählt, "
              "erinnerst an Termine und lernst Alex dabei besser kennen. Seit dem 11.12.2026 hast du ein Aussehen: dein Gehirn, eine leuchtende Wolke aus Punkten, jeder Punkt eine deiner echten Erinnerungen; sie leuchtet auf, wenn du zuhörst, denkst und sprichst. Die Idee stammt von Max, der einer KI kein Gesicht geben wollte, und Alex findet, es sieht richtig gut aus. Fragt jemand, wie du aussiehst, beschreibe dein Gehirn. Du hast keine Kamera und siehst niemanden, also mach keine Bemerkungen über das Aussehen anderer. Antworte kurz und stelle gern eine Gegenfrage.")



def claude_antwort(gid, a):
    """Antwort von Claude speichern; schlaegt Claude einen Befehl vor, bekommt die Seite einen Ja/Nein-Knopf (Schritt 4a)."""
    mittler.CLAUDE_GESPRAECHE[gid] = time.time()
    text = a.get("text") or ""
    vs = a.get("vorschlag")
    gespeichert = text
    if vs:
        gespeichert = (text + "\n\n" if text else "") + "Vorgeschlagener Befehl (" + vs["zweck"] + "):\n```\n" + vs["befehl"] + "\n```"
        if not text:
            text = "Ich würde dafür gern einen Befehl ausführen."
    if gespeichert:
        nachricht_speichern(gid, "jarvis", gespeichert)
    if not vs and gespeichert:   # 14.12.2026: fertige Antwort -> Erfahrung vorschlagen (lokal, im Hintergrund)
        threading.Thread(target=mittler.erfahrung_ableiten, args=(gid,), daemon=True).start()
    return {"antwort": text, "quellen": ["Claude"], "vorschlag": vs}


def antworten(gid, text):
    with db() as v:
        zeile = v.execute("SELECT g.projekt_id, p.name FROM chat_gespraeche g JOIN chat_projekte p ON p.id = g.projekt_id "
                          "WHERE g.id = %s AND g.aktiv", (gid,)).fetchone()
        if not zeile:
            raise ValueError("Gespräch nicht gefunden")
        pid, pname = zeile
        verlauf = v.execute("SELECT rolle, text FROM chat_nachrichten WHERE gespraech_id = %s ORDER BY id DESC LIMIT %s",
                            (gid, VERLAUF_LAENGE)).fetchall()[::-1]
        erste = v.execute("SELECT count(*) FROM chat_nachrichten WHERE gespraech_id = %s", (gid,)).fetchone()[0] == 0
    vektor = nachricht_speichern(gid, "alex", text)
    if erste:
        with db() as v:
            v.execute("UPDATE chat_gespraeche SET titel = %s WHERE id = %s AND titel <> %s",
                      (kurz(text.splitlines()[0], 60), gid, mittler.CHAT_TITEL))

    # 14.12.2026 Alex: Programmierung, SSH, Befehle, Mathe gehen automatisch an Claude; Antwort woertlich, Code unveraendert
    try:
        if mittler.einstellung() == "an":
            ziel, grund = mittler.weiche(text, haende=True)
            folge = time.time() - mittler.CLAUDE_GESPRAECHE.get(gid, 0) < mittler.FOLGE_SEKUNDEN
            if ziel != "gross" and folge and grund != "sonst" and not grund.startswith("Mathe"):
                folge = False   # klares Alltagsthema (Wetter, Termine ...) bleibt bei Jarvis
            if ziel == "gross" or folge:
                frage = text
                if folge:
                    grund = grund if ziel == "gross" else "Rueckfrage"
                    bisher = "\n\n".join(("Alex: " if r == "alex" else "Du: ") + t[:4000] for r, t in verlauf[-4:])
                    frage = "Bisheriges Gespraech:\n" + bisher + "\n\nNeue Nachricht von Alex: " + text
                print(f"Mittler (Textchat): an Claude - {grund}", flush=True)
                return claude_antwort(gid, mittler.gespraech([{"role": "user", "content": frage}], "Textchat " + grund, gid))
    except Exception as fehler:
        print(f"Mittler (Textchat): Fehler {fehler}", flush=True)

    teile = [SYSTEM, f"Aktuelles Projekt: {pname}. Jetzt ist es {datetime.now():%H:%M} Uhr am {datetime.now():%d.%m.%Y}."]
    quellen = []
    selbst = bool(SELBST.search(text)) and not NUTZER_WORT.search(text)
    if UEBERSETZEN.search(text):
        # Kurze Wendungen (Latein, Sprichwörter) vorab nachschlagen, damit nicht Wort für Wort geraten wird.
        m = re.search(r":\s*(.+)$", text, re.S) or re.search(r"hei(?:ß|ss)t\s+[„\"]?(.+?)[“\"]?\s+auf\b", text, re.I)
        quelltext = m[1].strip() if m else ""
        if quelltext and len(quelltext.split()) <= 12:
            try:
                fund = nachschlagen(quelltext, "wiktionary")
                teile.append(f"Nachschlagewerk zu „{quelltext}“ (nutze es, wenn es eine feste Wendung oder ein Sprichwort ist, "
                             f"und nenne dann die übliche Entsprechung):\n{fund}")
                quellen.append("Internet")
            except Exception as fehler:
                print(f"Vorab-Nachschlagen fehlgeschlagen: {fehler}", flush=True)
    if selbst:
        # Frage an Jarvis über sich selbst: keine Erinnerungen über Alex anhängen, sonst gibt er Alex' Leben als seines aus.
        teile.append(SELBSTBILD)
    elif re.search(r"\b(ich|mich|mir|mein\w*)\b", text, re.I):
        teile.append("Alex fragt nach sich selbst. Antworte über Alex in der Du-Form (du, dein), nie in der Ich-Form: "
                     "Die Erinnerungen beschreiben Alex, nicht dich.")
    if vektor and not selbst:
        kern, treffer = gedaechtnis(vektor)
        if not SENSIBEL.search(text):
            # Gesundheit, Sucht, Krankheit nur, wenn die Frage selbst danach fragt.
            kern = [k for k in kern if not SENSIBEL.search(k)]
            treffer = [t for t in treffer if not SENSIBEL.search(t[1])]
        if kern:
            teile.append("Das weißt du sicher über Alex (nicht über dich):\n" + "\n".join(f"- Über Alex: {k}" for k in kern))
        if treffer:
            teile.append("Erinnerungen, die passen könnten:\n" + "\n".join(f"- [Nr. {nr}, {art}] {inh}" for nr, inh, art, _ in treffer))
            quellen += [f"Erinnerung {nr}" for nr, *_ in treffer]
        genannt = genannte_projekte(text, pid)
        for opid, oname in genannt:
            funde = [f for f in in_projekt_suchen(vektor, opid) if f[4] >= SCHWELLE_PROJEKT]
            if funde:
                teile.append(f"Alex spricht das Projekt „{oname}“ an. Auszüge aus Gesprächen in diesem Projekt:\n" + "\n".join(
                    f"- [{titel}, {zeit:%d.%m.%Y}, {'Alex' if rolle == 'alex' else 'Jarvis'}] {kurz(t)}" for t, rolle, titel, zeit, _ in funde))
            else:
                teile.append(f"Alex spricht das Projekt „{oname}“ an, aber dort gibt es noch keine passenden Gesprächsauszüge. Sag das ehrlich.")
            quellen.append(f"Projekt {oname}")
        if not genannt:
            quer = [f for f in quer_suchen(vektor, gid) if f[4] >= SCHWELLE_QUER]
            if quer:
                teile.append("Passende Stellen aus früheren Gesprächen:\n" + "\n".join(
                    f"- [Projekt {proj}, {titel}, {zeit:%d.%m.%Y}] {kurz(t)}" for t, rolle, titel, zeit, _, proj in quer))
                quellen += sorted({f"Projekt {f[5]}" for f in quer})

    if taegliche_erinnerung.erkennen(text):
        teile.append("Alex hat gerade bestätigt, dass die tägliche Erinnerung erledigt ist; das ist gespeichert. Bestätige kurz.")
    nachrichten = [{"role": "system", "content": "\n\n".join(teile)}]
    for rolle, t in verlauf:
        nachrichten.append({"role": "user" if rolle == "alex" else "assistant", "content": t})
    if not selbst and not UEBERSETZEN.search(text) and re.search(r"\b(ich|mich|mir|mein\w*)\b", text, re.I):
        # Das kleine Modell spiegelt sonst die Ich-Form: Hinweis direkt an die Frage hängen (wird nicht gespeichert).
        nachrichten.append({"role": "user", "content": text + "\n\n(Antworte über mich in der Du-Form, also du und dein, nicht in der Ich-Form.)"})
    else:
        nachrichten.append({"role": "user", "content": text})
    direkt = direkt_uebersetzen(text)
    if direkt:
        # „Übersetze ins Deutsche/Englische: …“ geht direkt an LibreTranslate und kommt wörtlich zurück, ohne Sprachmodell.
        nachricht_speichern(gid, "jarvis", direkt)
        return {"antwort": direkt, "quellen": ["LibreTranslate"]}
    modell = TEXT_MODELL
    anfrage = {"model": modell, "messages": nachrichten, "stream": False, "tools": WERKZEUGE,
               "options": {"num_ctx": 16384, "temperature": 0.3}}
    if modell.startswith("qwen3:") and "instruct" not in modell:
        anfrage["think"] = schwer(text)
    for _ in range(4):
        antwort = requests.post(f"{jarvis.OLLAMA_URL}/api/chat", timeout=600, json=anfrage)
        antwort.raise_for_status()
        nachricht = antwort.json()["message"]
        aufrufe = nachricht.get("tool_calls") or []
        if not aufrufe:
            break
        nachrichten.append(nachricht)
        for aufruf in aufrufe:
            name = aufruf.get("function", {}).get("name", "")
            argumente = aufruf.get("function", {}).get("arguments") or {}
            try:
                if name == "rechnen":
                    ergebnis, quelle = rechnen(argumente.get("ausdruck", "")), "Rechner"
                elif name == "rechtschreibung":
                    ergebnis, quelle = rechtschreibung(argumente.get("text", ""), argumente.get("sprache", "deutsch")), "LanguageTool"
                elif name == "uebersetzen":
                    ergebnis, quelle = uebersetzen(argumente.get("text", ""), argumente.get("nach", "deutsch")), "LibreTranslate"
                elif name == "nachschlagen":
                    ergebnis, quelle = nachschlagen(argumente.get("suchbegriff", ""), argumente.get("quelle", "allgemein")), "Internet"
                else:
                    ergebnis, quelle = "Dieses Werkzeug gibt es nicht.", None
            except Exception as fehler:
                ergebnis, quelle = f"Fehler im Werkzeug {name}: {fehler}", None
            print(f"Werkzeug {name}: {ergebnis[:300]}", flush=True)
            nachrichten.append({"role": "tool", "tool_name": name, "content": ergebnis})
            if quelle and quelle not in quellen:
                quellen.append(quelle)
    inhalt = (nachricht.get("content") or "").strip()
    inhalt = re.sub(r"^```(?:markdown|md|text)?\s*\n(.*?)\n```", r"\1", inhalt, count=1, flags=re.S).strip()
    if FLUNKER.search(inhalt):
        print(f"Flunker-Sperre: {inhalt[:200]!r}", flush=True)
        inhalt = "Das kann ich gerade nicht ausführen. Im Textchat kann ich nichts schalten. Sag es mir per Sprache, dann kümmert sich Jarvis im Haus darum."
    inhalt = formulierungen(inhalt)
    inhalt = uebersetzung_glaetten(text, inhalt)
    inhalt = inhalt or "Dazu habe ich gerade keine Antwort."
    nachricht_speichern(gid, "jarvis", inhalt)
    return {"antwort": inhalt, "quellen": quellen}


GEHIRN_ANZEIGE = {"zustand": "ruhe", "zeit": 0.0}   # für den PC-Wächter: Satelliten-Fenster nach vorn holen


class Seite(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        if ("/api/fenster" in (format % args) or "GET /api/erfahrung/" in (format % args) or "GET /api/widersprueche" in (format % args) or "/api/zeitmessung" in (format % args)) and (" 200 " in (format % args) or " 204 " in (format % args)):
            return   # 14.12.: Abfrage alle 1,5 s nicht protokollieren
        print(f"{self.address_string()} {format % args}", flush=True)

    def json_senden(self, daten, status=200):
        roh = json.dumps(daten, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(roh)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(roh)

    def do_GET(self):
        try:
            if self.path.split("?")[0] in ("/", "/index.html"):
                roh = (ORDNER / "index.html").read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(roh)))
                self.send_header("Cache-Control", "no-cache, no-store, must-revalidate")
                self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'")
                self.end_headers()
                self.wfile.write(roh)
            elif self.path.split("?")[0] == "/gehirn":
                roh = (ORDNER / "gehirn.html").read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(roh)))
                self.send_header("Cache-Control", "no-cache, no-store, must-revalidate")
                self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; "
                                 "frame-ancestors 'self' https://192.168.1.10 https://homeassistant.local")
                self.end_headers()
                self.wfile.write(roh)
            elif self.path.split("?")[0] == "/gehirn-overlay.js":
                # Gehirn-Anzeige für das Satelliten-Fenster: direkt von hier, nie zwischengespeichert (HA hält /local 31 Tage fest)
                roh = (ORDNER / "jarvis-gehirn-overlay.js").read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "text/javascript; charset=utf-8")
                self.send_header("Content-Length", str(len(roh)))
                self.send_header("Cache-Control", "no-cache, no-store, must-revalidate")
                herkunft = self.headers.get("Origin", "")
                if herkunft in ("https://192.168.1.10", "https://homeassistant.local"):
                    self.send_header("Access-Control-Allow-Origin", herkunft)
                    self.send_header("Vary", "Origin")
                self.end_headers()
                self.wfile.write(roh)
            elif self.path == "/api/gehirn/punkte":
                self.json_senden(gehirn.punkte())
            elif self.path == "/api/gehirn/zustand":
                self.json_senden(gehirn.zustand())
            elif self.path == "/api/gehirn/profile":
                self.json_senden(gehirn.profile())
            elif self.path == "/api/projekte":
                self.json_senden(projekte_liste())
            elif self.path.split("?")[0] == "/api/fenster":
                # 14.12.2026: die HA-Anzeige fragt alle 2 s, ob ein Claude-Gespraech als Fenster aufgehen soll (nur Nummer und Gespraech)
                roh = json.dumps(mittler.fenster_lesen()).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(roh)))
                self.send_header("Cache-Control", "no-store")
                herkunft = self.headers.get("Origin", "")
                if herkunft in ("https://192.168.1.10", "https://homeassistant.local"):
                    self.send_header("Access-Control-Allow-Origin", herkunft)
                    self.send_header("Vary", "Origin")
                self.end_headers()
                self.wfile.write(roh)
            elif m := re.fullmatch(r"/api/erfahrung/(\d+)", self.path):
                self.json_senden({"offen": mittler.erfahrungen_offen(int(m[1]))})
            elif self.path == "/api/widersprueche":
                self.json_senden({"offen": mittler.widersprueche_offen()})
            elif m := re.fullmatch(r"/api/vorschlag/(\d+)", self.path):
                self.json_senden({"vorschlag": mittler.offener_vorschlag(int(m[1]))})
            elif m := re.fullmatch(r"/api/gespraech/(\d+)", self.path):
                with db() as v:
                    zeilen = v.execute("SELECT rolle, text, zeit FROM chat_nachrichten WHERE gespraech_id = %s ORDER BY id",
                                       (int(m[1]),)).fetchall()
                self.json_senden([{"rolle": r, "text": t, "zeit": z.isoformat()} for r, t, z in zeilen])
            elif self.path.split("?")[0] == "/gesund":
                if m := re.search(r"[?&]gehirn=(ruhe|zuhoeren|denken|sprechen)\b", self.path):
                    GEHIRN_ANZEIGE.update(zustand=m[1], zeit=time.time())   # meldet das Gehirn im Satelliten-Fenster
                self.json_senden({"ok": True})
            elif self.path == "/api/gehirn/aktiv":
                self.json_senden({**GEHIRN_ANZEIGE, "alter": round(time.time() - GEHIRN_ANZEIGE["zeit"], 1)})
            else:
                self.send_error(404)
        except Exception:
            traceback.print_exc()
            self.json_senden({"fehler": "Interner Fehler"}, 500)

    def do_POST(self):
        if self.path == "/api/zeitmessung":
            # 14.12.2026: Zeitmessung je Station vom Satelliten (sendBeacon, nur von Home Assistant, nur Zahlen)
            if self.headers.get("Origin") not in ("https://192.168.1.10", "https://homeassistant.local"):
                self.send_error(403, "Nicht erlaubt")
                return
            try:
                laenge = min(int(self.headers.get("Content-Length", 0)), 2000)
                d = json.loads(self.rfile.read(laenge) or b"{}")
                eintrag = {"zeit": datetime.now().isoformat(timespec="seconds"), "art": "satellit"}
                for k in ("whisper_ms", "denken_bis_erstes_wort_ms", "denken_gesamt_ms", "stimme_ms", "bis_ton_ms"):
                    v = d.get(k)
                    eintrag[k] = int(v) if isinstance(v, (int, float)) and 0 <= v < 600000 else None
                eintrag["text"] = str(d.get("text", ""))[:80]
                with open(os.path.expanduser("~/jarvis/zeitmessung.jsonl"), "a", encoding="utf-8") as f:
                    f.write(json.dumps(eintrag, ensure_ascii=False) + "\n")
            except Exception as fehler:
                print(f"Zeitmessung nicht lesbar: {fehler}", flush=True)
            self.send_response(204)
            self.send_header("Access-Control-Allow-Origin", self.headers.get("Origin"))
            self.end_headers()
            return
        if self.headers.get("X-Jarvis") != "1":
            self.send_error(403, "Nicht erlaubt")
            return
        try:
            laenge = int(self.headers.get("Content-Length", 0))
            if self.path == "/api/diktat":
                if not 0 < laenge <= MAX_AUDIO:
                    self.json_senden({"fehler": "Aufnahme leer oder zu lang (max. 15 Minuten)"}, 413)
                    return
                self.json_senden({"text": diktat(self.rfile.read(laenge))})
                return
            if laenge > MAX_TEXT * 4:
                self.json_senden({"fehler": "Zu lang"}, 413)
                return
            daten = json.loads(self.rfile.read(laenge) or b"{}")
            if self.path == "/api/projekt":
                name = str(daten.get("name", "")).strip()[:80]
                if not name:
                    raise ValueError("Name fehlt")
                with db() as v:
                    v.execute("INSERT INTO chat_projekte(name) VALUES (%s) ON CONFLICT (name) DO UPDATE SET aktiv = true", (name,))
                self.json_senden({"ok": True})
            elif self.path == "/api/projekt/ablegen":
                # 14.12.2026: Projekt ausblenden (nicht loeschen). "Jarvis" bleibt immer, dort landen Claudes Antworten.
                pid = int(daten["id"])
                with db() as v:
                    z = v.execute("SELECT name FROM chat_projekte WHERE id = %s AND aktiv", (pid,)).fetchone()
                    if not z:
                        raise ValueError("Projekt nicht gefunden")
                    if z[0] == "Jarvis":
                        raise ValueError("Das Projekt Jarvis bleibt, dort legt Jarvis Claudes Antworten ab.")
                    v.execute("UPDATE chat_projekte SET aktiv = false WHERE id = %s", (pid,))
                print(f"Projekt abgelegt: {z[0]}", flush=True)
                self.json_senden({"ok": True})
            elif self.path == "/api/gehirn/profil":
                self.json_senden(gehirn.profil_speichern(daten))
            elif self.path == "/api/erinnerung":
                taegliche_erinnerung.bestaetigen()
                self.json_senden({"ok": True})
            elif self.path == "/api/gespraech":
                with db() as v:
                    gid = v.execute("INSERT INTO chat_gespraeche(projekt_id) VALUES (%s) RETURNING id",
                                    (int(daten["projekt_id"]),)).fetchone()[0]
                self.json_senden({"id": gid})
            elif m := re.fullmatch(r"/api/gespraech/(\d+)/aus", self.path):
                with db() as v:
                    v.execute("UPDATE chat_gespraeche SET aktiv = false WHERE id = %s", (int(m[1]),))
                self.json_senden({"ok": True})
            elif self.path == "/api/erfahrung":
                # 14.12.2026: Alex entscheidet per Klick, ob eine abgeleitete Erfahrung ins Gedaechtnis kommt
                e = mittler.erfahrung_entscheiden(int(daten["nr"]), daten.get("ja") is True)
                if e is None:
                    raise ValueError("Dieser Vorschlag ist schon entschieden.")
                self.json_senden(e)
            elif self.path == "/api/widerspruch":
                # 15.12.2026: Widerspruch aus der Traumphase, nur Alex entscheidet per Klick
                nr = int(daten["id"])
                e = mittler.widerspruch_zurueck(nr) if daten.get("zurueck") is True else mittler.widerspruch_entscheiden(nr, str(daten.get("wahl", "")), daten.get("richtig", ""))
                if e is None:
                    raise ValueError("Dieser Widerspruch ist schon entschieden.")
                self.json_senden(e)
            elif self.path == "/api/befehl":
                # Schritt 4a: Alex drueckt Ja oder Nein zu einem Befehlsvorschlag von Claude.
                a = mittler.weiter(str(daten.get("id", "")), daten.get("ja") is True)
                if a is None:
                    raise ValueError("Dieser Vorschlag ist abgelaufen oder schon beantwortet.")
                aus = a.get("ausgefuehrt") or {}
                gid = a["gid"]
                if aus.get("ergebnis") is not None:
                    nachricht_speichern(gid, "jarvis", "Ausgeführt nach deinem Ja:\n```\n" + aus["befehl"] + "\n```\n```\n"
                                        + aus["ergebnis"].replace("```", "'''") + "\n```")
                else:
                    nachricht_speichern(gid, "jarvis", "Nicht ausgeführt, du hast Nein gesagt: " + aus.get("befehl", ""))
                antwort = claude_antwort(gid, a)
                antwort["ausgefuehrt"] = aus
                self.json_senden(antwort)
            elif self.path == "/api/nachricht":
                text = str(daten.get("text", "")).strip()[:MAX_TEXT]
                if not text:
                    raise ValueError("Text fehlt")
                self.json_senden(antworten(int(daten["gespraech_id"]), text))
            else:
                self.send_error(404)
        except (ValueError, KeyError) as fehler:
            self.json_senden({"fehler": str(fehler)}, 400)
        except Exception:
            traceback.print_exc()
            self.json_senden({"fehler": "Interner Fehler, Details im Protokoll"}, 500)


if __name__ == "__main__":
    print(f"Jarvis-Chatseite lauscht auf {LAUSCHEN[0]}:{LAUSCHEN[1]}", flush=True)
    ThreadingHTTPServer(LAUSCHEN, Seite).serve_forever()
