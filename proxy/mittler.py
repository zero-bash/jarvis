"""Mittler Jarvis <-> grosses KI-System (Spatenstich 14.12.2026, Alex: "Wir fangen heute damit an").

Schritt 1: nur die Weiche. Sie entscheidet, ob eine Frage an das grosse System gehen soll
(Programmierung, Skripte, SSH/Systemarbeit, hoehere Mathematik) oder ob Jarvis sie selbst bzw.
ueber das Internet beantwortet (Wetter, Sport, Termine, einfaches Rechnen, Alltag).

Einstellung 'mittler' in der Tabelle einstellungen:
  aus      - Weiche schweigt (Standard, falls nichts eingetragen)
  trocken  - Weiche protokolliert nur, was sie weitergeben WUERDE; es wird nichts verschickt
  an       - spaeter (Schritt 2): wirklich weitergeben; erst mit Alex' Freigabe-Liste
Grundsaetze (Alex 14.12.2026): anbieterneutral; nur Alex' Stimme; nie Gast, nie Privatmodus;
Code wird woertlich angezeigt; jeder aendernde Befehl wird im Chat bestaetigt.
"""
import re

import jarvis

# Woerter, die klar nach Programmierung / Systemarbeit klingen
PROGRAMMIEREN = re.compile(
    r"\b(?:skript\w*|script\w*|programm(?:ier\w*|code)|quellcode|code\s+(?:f(?:ü|ue)r|schreib\w*)|"
    r"python|javascript|java|bash|powershell|batch(?:datei)?|html|css|sql|yaml|json|regex|regul(?:ä|ae)re[rn]?\s+ausdr(?:ü|ue)ck\w*|"
    r"funktion\s+(?:schreib|programmier)\w*|plugin\w*|mod\s+f(?:ü|ue)r|datapack\w*|commandblock\w*|befehlsblock\w*|"
    r"compil\w*|kompilier\w*|debug\w*|fehlermeldung\w*|traceback|stacktrace|bug\w*|"
    r"api|webhook\w*|docker\w*|container\w*|git(?:hub)?|repository|repo)\b", re.I)
SYSTEM = re.compile(
    r"\b(?:ssh|linux|ubuntu|debian|proxmox|terminal|konsole|kommandozeile|shell|sudo|root|"
    r"systemd|dienst\w*\s+(?:neu\s*starten|einrichten)|server\s+(?:einrichten|aufsetzen|installieren)|"
    r"firewall\w*|port\w*freigabe|netzwerk\w*\s+(?:einrichten|konfigurier\w*)|konfigurier\w*|"
    r"install(?:ier\w*|ation)\s+(?:von|unter|auf)|cronjob\w*|crontab)\b", re.I)
MATHE = re.compile(
    r"\b(?:integral\w*|ableitung\w*|differenzial\w*|differential\w*|gleichung(?:ssystem)?\w*|"
    r"matrix|matrizen|vektor\w*|logarithm\w*|wahrscheinlichkeit\w*|statistik\w*|regression|"
    r"beweis(?:e|en)?\s+(?:dass|mir)|formel\s+(?:f(?:ü|ue)r|herleit\w*|aufstell\w*)|herleit\w*|"
    r"umstellen\s+nach|nach\s+\w\s+aufl(?:ö|oe)sen|quadratisch\w*\s+erg(?:ä|ae)nz\w*)\b", re.I)
# Bitten, etwas zu bauen; ohne so ein Wort reicht ein Fachbegriff allein nicht bei "SYSTEM"
BITTE = re.compile(r"\b(?:schreib\w*|bau\w*|erstell\w*|mach\s+mir|brauch\w*|programmier\w*|richte?\w*\s+ein|einricht\w*|"
                   r"hilf\w*|erkl(?:ä|ae)r\w*|wie\s+(?:geht|kann|mache|richte|installiere)|was\s+(?:bedeutet|hei(?:ß|ss)t)|"
                   r"l(?:ö|oe)s\w*|rechne?\w*|berechne?\w*|pr(?:ü|ue)f\w*|warum\s+(?:geht|l(?:ä|ae)uft|startet))\b", re.I)
# Bleibt immer bei Jarvis (Alex 14.12.2026: Wetter, Sport, Termine, einfaches Rechnen, Alltag)
NIE = re.compile(r"\b(?:wetter|regen|temperatur|sport|bundesliga|dart\w*|fu(?:ß|ss)ball|termin\w*|kalender|erinner\w*|"
                 r"wecker|timer|musik|spotify|licht|lampe|steckdose|haust(?:ü|ue)r|klingel|nachrichten|einkauf\w*|"
                 r"rezept\w*|tablette\w*)\b", re.I)
BEFEHL_KONTEXT = re.compile(r"minecraft|konsole|terminal|kommandozeile|linux|server|befehlsblock", re.I)   # 14.12.2026: "Minecraft-Befehl" fehlte
BEFEHL_WORT = re.compile(r"befehl|kommando|command", re.I)
EINFACH_RECHNEN = re.compile(r"^\D*\d+(?:[.,]\d+)?\s*(?:\+|-|mal|x|\*|geteilt\s+durch|durch|/|plus|minus)\s*\d+(?:[.,]\d+)?\D*$", re.I)


def einstellung():
    try:
        with jarvis.verbinden() as db:
            z = db.execute("SELECT wert FROM einstellungen WHERE name = 'mittler'").fetchone()
        return (z[0] if z and z[0] else "aus").strip().lower()
    except Exception:
        return "aus"


# Schritt 4a: Fragen zum Zustand von Alex' Rechnern gehen im Textchat an Claude (der dann per Knopf nachsehen kann).
ZUSTAND = re.compile(r"festplatte|plattenplatz|speicherplatz|arbeitsspeicher|\bram\b|auslastung|\bcpu\b|\bdienste?\b|"
                     r"\buptime\b|laufzeit|netzwerk|ip-adresse|\bläuft\b|\blaeuft\b", re.I)
ZUSTAND_RECHNER = re.compile(r"gedaechtnis-server|jarvis-ki|\bpve\b|proxmox|\bserver\b|\brechner\b|\bsystem\b", re.I)


# 14.12.2026 (Alex): Rueckblick-Fragen beantwortet Jarvis selbst aus dem Chat, die gehen nicht an Claude.
RUECKBLICK = re.compile(r"\b(?:wo\s+(?:waren|sind|stehen)\s+wir|was\s+(?:hat|hatte)\s+claude|claude\b.{0,40}\b(?:gefragt|gesagt|geantwortet|geschrieben|vorgeschlagen)"
                        r"|(?:gefragt|gesagt|geantwortet|geschrieben|vorgeschlagen)\b.{0,25}\bclaude|was\s+haben\s+wir\b.{0,30}\b(?:gefragt|besprochen|abgefragt)"
                        r"|was\s+(?:habe|hab)\s+ich\s+(?:dich|dir)?\s*(?:vorhin|eben|heute|gestern|zuletzt|gerade)?\s*(?:gefragt|gesagt|erz(?:ä|ae)hlt)|(?:wor(?:ü|ue)ber|was)\s+haben\s+wir\s+(?:vorhin|eben|heute|gestern|zuletzt)\s+(?:gesprochen|geredet|besprochen)|was\s+hast\s+du\s+(?:mir\s+)?(?:vorhin|heute|gestern|zuletzt)\s+(?:gesagt|erz(?:ä|ae)hlt)"
    r"|im\s+chat\b.{0,30}\b(?:steht|stand|besprochen|gefragt)|(?:unser|der)\s+aktuelle[nr]?\s+stand\b(?!.{0,20}\b(?:dax|b(?:ö|oe)rse|aktie|kurs|spiel|tabelle)))", re.I)


def weiche(text, haende=False):
    """Gibt (ziel, grund) zurueck: ziel 'gross' (an das grosse System) oder 'jarvis'."""
    t = (text or "").split("\n\n(")[0].strip()   # nur Alex' eigener Satz, ohne angehaengte Hinweise
    if not t:
        return "jarvis", "leer"
    if RUECKBLICK.search(t):
        return "jarvis", "Rueckblick (Chat)"
    if haende and ZUSTAND.search(t) and ZUSTAND_RECHNER.search(t):
        return "gross", "Systemzustand (" + ZUSTAND_RECHNER.search(t).group(0).lower() + ")"
    if EINFACH_RECHNEN.match(t):
        return "jarvis", "einfaches Rechnen"
    if NIE.search(t) and not PROGRAMMIEREN.search(t):
        return "jarvis", "Alltag (" + NIE.search(t).group(0).lower() + ")"
    m = PROGRAMMIEREN.search(t)
    if m:
        return "gross", "Programmierung (" + m.group(0).lower() + ")"
    if BEFEHL_WORT.search(t) and BEFEHL_KONTEXT.search(t):
        return "gross", "Befehl (" + BEFEHL_KONTEXT.search(t).group(0).lower() + ")"
    m = MATHE.search(t)
    if m:
        return "gross", "Mathematik (" + m.group(0).lower() + ")"
    m = SYSTEM.search(t)
    if m and BITTE.search(t):
        return "gross", "Systemarbeit (" + m.group(0).lower() + ")"
    return "jarvis", "sonst"


def pruefen(text, wer=None, privat=False):
    """Vom Proxy aufgerufen. Schritt 1: nur protokollieren, nie etwas verschicken. Gibt das Ziel zurueck."""
    modus = einstellung()
    if modus == "aus":
        return None
    ziel, grund = weiche(text, haende=True)   # 14.12.: Stimme oeffnet jetzt das Fenster mit Ja/Nein
    if ziel != "gross":
        return None
    if privat or wer not in ("Alex",):
        print(f"Mittler: waere 'gross' ({grund}), aber Sprecher {wer or 'unbekannt'}{' / Privatmodus' if privat else ''} -> bleibt bei Jarvis", flush=True)
        return None
    print(f"Mittler ({modus}): wuerde an das grosse System gehen - {grund}: '{text.split(chr(10))[0][:100]}'", flush=True)
    return "gross" if modus == "an" else None


# --- Schritt 2 (14.12.2026): Anbindung als reiner Ratgeber. Kein Zugriff auf Rechner, keine Werkzeuge. ---
import json
import os
import time
from datetime import datetime

SCHLUESSEL_DATEI = os.path.expanduser("~/jarvis/.claude-schluessel")
PROTOKOLL = os.path.expanduser("~/jarvis/mittler_protokoll.jsonl")   # was rausging, fuer Alex einsehbar
MODELL = "claude-opus-5-5"
ANWEISUNG = ("Du bist der Ratgeber von Jarvis, einem lokalen Sprachassistenten eines Hobby-Bastlers. "
             "Antworte auf Deutsch und so kurz wie moeglich. Erster Satz: ein einziger kurzer Satz zum Vorlesen, ohne Code. "
             "Danach nur der Code oder Befehl in einem Codeblock, vollstaendig und ohne Platzhalter. "
             "Nennt Alex eine Version oder Umgebung, gib nur die passende Loesung, keine Alternativen fuer andere Versionen. "
             "Fehlt eine Angabe, die die Loesung wirklich aendert, frag in einem Satz danach statt Varianten aufzulisten. "
             "Keine Hinweise, Erklaerungen oder Zusaetze, ausser ein Befehl veraendert oder loescht etwas: "
             "dann ein kurzer Warnsatz. Mehr nur, wenn Alex ausdruecklich nach einer Erklaerung fragt.")


def _client():
    import anthropic
    with open(SCHLUESSEL_DATEI) as f:
        return anthropic.Anthropic(api_key=f.read().strip(), timeout=120.0)


def fragen(frage, grund="", roh=False):
    """Schickt NUR Alex' Frage (ohne Erinnerungen, ohne private Daten) an Claude. Gibt (vorlesen, volltext) zurueck."""
    frage = (frage or "").strip() if roh else (frage or "").split("\n\n(")[0].strip()   # angehaengte Hinweise/Erinnerungen nie mitschicken
    beginn = time.time()
    eintrag = {"zeit": datetime.now().isoformat(timespec="seconds"), "grund": grund, "frage": frage, "modell": MODELL}
    try:
        client = _client()
        r = client.beta.messages.create(
            model=MODELL, max_tokens=16000,
            output_config={"effort": "low"},
            betas=["server-side-fallback-2026-07-01"], fallbacks="default",
            system=ANWEISUNG,
            messages=[{"role": "user", "content": frage}],
        )
        if r.stop_reason == "refusal":
            text = "Dazu hat Claude die Antwort abgelehnt."
        else:
            text = "".join(b.text for b in r.content if getattr(b, "type", "") == "text").strip()
            if r.stop_reason == "max_tokens":
                text += "\n\n(Antwort war zu lang und wurde abgeschnitten.)"
        eintrag.update(ok=True, sekunden=round(time.time() - beginn, 1), stop=r.stop_reason, modell=r.model,
                       eingabe_tokens=r.usage.input_tokens, ausgabe_tokens=r.usage.output_tokens,
                       antwort_zeichen=len(text))
    except Exception as fehler:
        text = ""
        eintrag.update(ok=False, sekunden=round(time.time() - beginn, 1), fehler=f"{type(fehler).__name__}: {str(fehler)[:200]}")
    try:
        with open(PROTOKOLL, "a", encoding="utf-8") as f:
            f.write(json.dumps(eintrag, ensure_ascii=False) + "\n")
        os.chmod(PROTOKOLL, 0o600)
    except Exception:
        pass
    print(f"Mittler: Claude gefragt ({eintrag.get('sekunden')} s, ok={eintrag.get('ok')}, "
          f"Tokens {eintrag.get('eingabe_tokens', '-')}/{eintrag.get('ausgabe_tokens', '-')})", flush=True)
    if not text:
        return "Claude ist gerade nicht erreichbar.", ""
    vorlesen = text.split("\n")[0].strip()
    if "```" in vorlesen or len(vorlesen) > 300:
        vorlesen = "Ich habe Claudes Antwort für dich im Chat abgelegt."
    return vorlesen, text


CHAT_TITEL = "Claude (über Jarvis)"


def im_chat_ablegen(frage, antwort, projekt="Jarvis"):
    """Frage und Claudes Antwort woertlich im Chatfenster ablegen (Alex 14.12.2026: Code nie umformulieren)."""
    try:
        with jarvis.verbinden() as v:
            pid = v.execute("SELECT id FROM chat_projekte WHERE name = %s AND aktiv", (projekt,)).fetchone()[0]
            g = v.execute("SELECT id FROM chat_gespraeche WHERE projekt_id = %s AND titel = %s AND aktiv", (pid, CHAT_TITEL)).fetchone()
            gid = g[0] if g else v.execute("INSERT INTO chat_gespraeche(projekt_id, titel) VALUES (%s, %s) RETURNING id",
                                            (pid, CHAT_TITEL)).fetchone()[0]
            v.execute("INSERT INTO chat_nachrichten(gespraech_id, rolle, text) VALUES (%s, 'alex', %s)", (gid, frage))
            v.execute("INSERT INTO chat_nachrichten(gespraech_id, rolle, text) VALUES (%s, 'jarvis', %s)",
                      (gid, "Antwort von Claude:\n\n" + antwort))
            v.execute("UPDATE chat_gespraeche SET geaendert = now() WHERE id = %s", (gid,))
        return True
    except Exception as fehler:
        print(f"Mittler: Chat-Ablage fehlgeschlagen: {fehler}", flush=True)
        return False


def projekt_fuer(text):
    return "Minecraft" if re.search(r"minecraft|befehlsblock|commandblock|datapack", text, re.I) else "Jarvis"


# Rueckfragen im Textchat (14.12.2026): Antwortet Alex auf eine Claude-Antwort (z.B. "1.21"), geht das wieder an Claude.
CLAUDE_GESPRAECHE = {}   # gespraech_id -> Zeitpunkt der letzten Claude-Antwort
FOLGE_SEKUNDEN = 1800


# --- Schritt 4a (14.12.2026): Claude darf im Textchat einen LESENDEN Befehl vorschlagen; ausgefuehrt erst nach Alex' Ja-Knopf. ---
import uuid
import haende

WERKZEUG = {
    "name": "befehl_vorschlagen",
    "description": ("Schlaegt Alex genau einen Befehl fuer den Rechner 'gedaechtnis-server' vor. Alex sieht den Befehl woertlich "
                    "und entscheidet per Knopf Ja oder Nein; erst dann wird er ausgefuehrt und du bekommst die Ausgabe. "
                    + haende.ERKLAERUNG + " Nutze das Werkzeug nur, wenn du eine Information vom System wirklich brauchst."),
    "strict": True,
    "input_schema": {
        "type": "object",
        "properties": {
            "befehl": {"type": "string", "description": "Der Befehl, genau so, wie er ausgefuehrt werden soll."},
            "zweck": {"type": "string", "description": "Ein kurzer deutscher Satz fuer Alex: was der Befehl zeigt."},
        },
        "required": ["befehl", "zweck"],
        "additionalProperties": False,
    },
}
WERKZEUG_HINWEIS = (" Fragt Alex nach dem Zustand seines Rechners (Speicher, Festplatte, Dienste, Laufzeit), nutze das Werkzeug "
                    "befehl_vorschlagen, statt nur einen Befehl hinzuschreiben. Code fuer andere Zwecke (z.B. Minecraft) schreibst du weiter als Text. "
                    "Nach einem Werkzeug-Ergebnis antworte nur mit einem kurzen Satz; Alex sieht die Ausgabe schon, wiederhole sie nicht.")
VORSCHLAEGE = {}          # vorschlag_id -> {"messages", "tool_id", "befehl", "zweck", "zeit", "gid"}
VORSCHLAG_GUELTIG = 1800  # Sekunden


def _protokoll(eintrag):
    try:
        with open(PROTOKOLL, "a", encoding="utf-8") as f:
            f.write(json.dumps(eintrag, ensure_ascii=False) + "\n")
        os.chmod(PROTOKOLL, 0o600)
    except Exception:
        pass


def gespraech(messages, grund="", gid=None):
    """Ein Schritt im Gespraech mit Werkzeug. Gibt {"text", "vorschlag"} zurueck; vorschlag ist None oder ein dict."""
    beginn = time.time()
    eintrag = {"zeit": datetime.now().isoformat(timespec="seconds"), "grund": grund, "modell": MODELL,
               "frage": str(messages[-1]["content"])[:500] if isinstance(messages[-1]["content"], str) else "(Werkzeug-Ergebnis)"}
    try:
        r = _client().beta.messages.create(
            model=MODELL, max_tokens=16000,
            output_config={"effort": "low"},
            betas=["server-side-fallback-2026-07-01"], fallbacks="default",
            system=ANWEISUNG + WERKZEUG_HINWEIS,
            tools=[WERKZEUG], tool_choice={"type": "auto", "disable_parallel_tool_use": True},
            messages=messages,
        )
    except Exception as fehler:
        eintrag.update(ok=False, sekunden=round(time.time() - beginn, 1), fehler=f"{type(fehler).__name__}: {str(fehler)[:200]}")
        _protokoll(eintrag)
        return {"text": "Claude ist gerade nicht erreichbar.", "vorschlag": None}
    eintrag.update(ok=True, sekunden=round(time.time() - beginn, 1), stop=r.stop_reason, modell=r.model,
                   eingabe_tokens=r.usage.input_tokens, ausgabe_tokens=r.usage.output_tokens)
    _protokoll(eintrag)
    print(f"Mittler: Claude (Werkzeug) {eintrag['sekunden']} s, {r.stop_reason}, Tokens {r.usage.input_tokens}/{r.usage.output_tokens}", flush=True)
    if r.stop_reason == "refusal":
        return {"text": "Dazu hat Claude die Antwort abgelehnt.", "vorschlag": None}
    text = "".join(b.text for b in r.content if getattr(b, "type", "") == "text").strip()
    if r.stop_reason == "max_tokens":
        return {"text": (text + "\n\n(Antwort war zu lang und wurde abgeschnitten.)").strip(), "vorschlag": None}
    aufruf = next((b for b in r.content if getattr(b, "type", "") == "tool_use"), None)
    if r.stop_reason != "tool_use" or aufruf is None:
        return {"text": text, "vorschlag": None}
    eingabe = aufruf.input if isinstance(aufruf.input, dict) else {}
    befehl = str(eingabe.get("befehl", "")).strip()
    zweck = str(eingabe.get("zweck", "")).strip()
    erlaubt, pgrund, _ = haende.pruefen(befehl)
    vid = uuid.uuid4().hex
    VORSCHLAEGE[vid] = {"messages": messages + [{"role": "assistant", "content": r.content}], "tool_id": aufruf.id,
                        "befehl": befehl, "zweck": zweck, "zeit": time.time(), "gid": gid}
    for alt in [k for k, v in VORSCHLAEGE.items() if time.time() - v["zeit"] > VORSCHLAG_GUELTIG]:
        VORSCHLAEGE.pop(alt, None)
    return {"text": text, "vorschlag": {"id": vid, "befehl": befehl, "zweck": zweck, "erlaubt": erlaubt, "grund": pgrund}}


def weiter(vid, ja):
    """Alex hat Ja oder Nein gedrueckt. Fuehrt bei Ja aus (haende prueft selbst noch einmal) und fragt Claude weiter."""
    v = VORSCHLAEGE.pop(vid, None)
    if not v or time.time() - v["zeit"] > VORSCHLAG_GUELTIG:
        return None
    if ja:
        ergebnis = haende.ausfuehren(v["befehl"], v["zweck"])
        inhalt = "Alex hat mit Ja bestaetigt. Ausgabe:\n" + ergebnis
    else:
        haende.abgelehnt_merken(v["befehl"], v["zweck"])
        ergebnis = None
        inhalt = "Alex hat mit Nein abgelehnt; der Befehl wurde nicht ausgefuehrt. Frag nicht noch einmal nach demselben Befehl."
    messages = v["messages"] + [{"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": v["tool_id"], "content": inhalt}]}]
    antwort = gespraech(messages, "Knopf " + ("Ja" if ja else "Nein"), v["gid"])
    antwort["ausgefuehrt"] = {"befehl": v["befehl"], "ergebnis": ergebnis}
    antwort["gid"] = v["gid"]
    return antwort


# --- 14.12.2026: Claude-Fragen per Stimme oeffnen sofort ein Chatfenster ueber der Home-Assistant-Seite (Alex' Wunsch). ---
def fenster_setzen(gid):
    """Signal fuer die HA-Anzeige: dieses Gespraech jetzt als Fenster oeffnen. Wert: 'nr|gid|zeit'."""
    with jarvis.verbinden() as v:
        alt = v.execute("SELECT wert FROM einstellungen WHERE name = 'fenster'").fetchone()
        nr = int(alt[0].split("|")[0]) + 1 if alt and alt[0].split("|")[0].isdigit() else 1
        v.execute("INSERT INTO einstellungen(name, wert, datum) VALUES ('fenster', %s, now()) "
                  "ON CONFLICT (name) DO UPDATE SET wert = EXCLUDED.wert, datum = now()", (f"{nr}|{gid}|{time.time():.0f}",))
    return nr


def fenster_lesen():
    with jarvis.verbinden() as v:
        z = v.execute("SELECT wert FROM einstellungen WHERE name = 'fenster'").fetchone()
    if not z:
        return {"nr": 0}
    nr, gid, zeit = (z[0].split("|") + ["0", "0", "0"])[:3]
    return {"nr": int(nr), "gid": int(gid), "zeit": int(zeit)}


def chat_gespraech(projekt="Jarvis"):
    """Das Gespraech 'Claude (ueber Jarvis)' im Projekt; wird bei Bedarf angelegt."""
    with jarvis.verbinden() as v:
        z = v.execute("SELECT id FROM chat_projekte WHERE name = %s AND aktiv", (projekt,)).fetchone() \
            or v.execute("SELECT id FROM chat_projekte WHERE name = 'Jarvis' AND aktiv").fetchone()
        pid = z[0]
        g = v.execute("SELECT id FROM chat_gespraeche WHERE projekt_id = %s AND titel = %s AND aktiv", (pid, CHAT_TITEL)).fetchone()
        return g[0] if g else v.execute("INSERT INTO chat_gespraeche(projekt_id, titel) VALUES (%s, %s) RETURNING id",
                                        (pid, CHAT_TITEL)).fetchone()[0]


def offener_vorschlag(gid):
    for vid, v in list(VORSCHLAEGE.items()):
        if v.get("gid") == gid and time.time() - v["zeit"] < VORSCHLAG_GUELTIG:
            erlaubt, grund, _ = haende.pruefen(v["befehl"])
            return {"id": vid, "befehl": v["befehl"], "zweck": v["zweck"], "erlaubt": erlaubt, "grund": grund}
    return None


def sprach_frage(frage):
    """Sprachfrage an Claude (14.12.2026): Fenster sofort oeffnen, Frage ueber die Chatseite stellen (dort liegen
    auch Ja/Nein-Vorschlaege), kurzen Satz zum Vorlesen zurueckgeben."""
    import requests
    gid = chat_gespraech(projekt_fuer(frage))
    fenster_setzen(gid)   # sofort: das Fenster geht auf und wartet auf Claudes Antwort
    try:
        j = requests.post("http://127.0.0.1:8096/api/nachricht", headers={"X-Jarvis": "1"},
                          json={"gespraech_id": gid, "text": frage}, timeout=150).json()
    except Exception as fehler:
        print(f"Mittler: Chatseite nicht erreichbar: {fehler}", flush=True)
        return "Ich erreiche Claude gerade nicht."
    if j.get("vorschlag"):
        return "Claude möchte dafür einen Befehl ausführen. Ich habe dir das Fenster geöffnet, bitte entscheide dort."
    text = (j.get("antwort") or "").strip()
    if not text:
        return "Claude hat nicht geantwortet."
    satz = text.split("\n")[0].strip()
    if "```" in satz or len(satz) > 300:
        return "Claudes Antwort steht im Fenster."
    return satz + (" Die ganze Antwort steht im Fenster." if satz != text else "")


# ---------------------------------------------------------------------------
# 14.12.2026 (Alex): Rueckblick aus dem Chat und Erfahrungen aus Claudes Antworten.
# Erfahrungen werden nur VORGESCHLAGEN (aktiv = false). Erst Alex' Klick "Ins Gedaechtnis" macht sie gueltig.
# Abgeleitet wird mit dem lokalen Sprachmodell auf jarvis-ki: kostet nichts, nichts geht hinaus.
# ---------------------------------------------------------------------------
ERFAHRUNG_QUELLE = "Claude über Jarvis"


def _code_kurz(text, n=260):
    t = re.sub(r"```[a-z]*\n?", "", text or "").replace("```", "")
    t = re.sub(r"\s+", " ", t).strip()
    return t if len(t) <= n else t[:n].rsplit(" ", 1)[0] + " …"


def chat_rueckblick(frage, neueste=6, passende=4):
    """Text fuer den Sprachweg: die neuesten Chat-Nachrichten plus die zur Frage passendsten (letzte 30 Tage)."""
    with jarvis.verbinden() as v:
        sql = ("SELECT n.id, n.zeit, p.name, g.titel, n.rolle, n.text FROM chat_nachrichten n "
               "JOIN chat_gespraeche g ON g.id = n.gespraech_id AND g.aktiv JOIN chat_projekte p ON p.id = g.projekt_id AND p.aktiv "
               "WHERE n.zeit > now() - interval '30 days' AND g.titel NOT LIKE 'TEST%%' ")
        zeilen = v.execute(sql + "ORDER BY n.id DESC LIMIT %s", (neueste,)).fetchall()
        try:
            vektor = jarvis.einbetten(frage)
            zeilen += v.execute(sql + "AND n.bedeutung IS NOT NULL AND 1 - (n.bedeutung <=> %s::vector) >= 0.5 "
                                "ORDER BY n.bedeutung <=> %s::vector LIMIT %s", (vektor, vektor, passende)).fetchall()
            # zu jeder passenden Frage auch die Antwort dahinter
            for nid in [z[0] for z in zeilen if z[4] == "alex"]:
                zeilen += v.execute(sql.replace("WHERE ", "WHERE n.gespraech_id = (SELECT gespraech_id FROM chat_nachrichten WHERE id = %s) AND n.id > %s AND ", 1)
                                    + "ORDER BY n.id LIMIT 2", (nid, nid)).fetchall()
        except Exception as fehler:
            print(f"Rueckblick: keine Bedeutungssuche ({fehler})", flush=True)
        # 14.12.2026: Sprach-Tagebuch dazu (die 4 neuesten von heute und die passendsten der letzten 30 Tage)
        try:
            sprache = v.execute("SELECT id, zeit, frage, antwort FROM sprach_tagebuch WHERE NOT archiviert AND zeit::date = current_date "
                                "ORDER BY id DESC LIMIT 4").fetchall()
            sprache += v.execute("SELECT id, zeit, frage, antwort FROM sprach_tagebuch WHERE NOT archiviert AND bedeutung IS NOT NULL "
                                 "AND 1 - (bedeutung <=> %s::vector) >= 0.5 ORDER BY bedeutung <=> %s::vector LIMIT 3", (vektor, vektor)).fetchall()
        except Exception:
            sprache = []
    gesehen, aus = set(), []
    for sid, zeit, f, a in sorted({z[0]: z for z in sprache}.values(), key=lambda z: z[0]):
        aus.append(f"- {zeit:%d.%m. %H:%M}, per Sprache: Alex fragte: {f[:200]} | Antwort: {a[:300]}")
    for nid, zeit, projekt, titel, rolle, text in sorted(zeilen, key=lambda z: z[0]):
        if nid in gesehen:
            continue
        gesehen.add(nid)
        wer = "Alex fragte" if rolle == "alex" else "Antwort"
        aus.append(f"- {zeit:%d.%m. %H:%M}, Projekt {projekt}: {wer}: {_code_kurz(text)}")
    return "\n".join(aus)


def unbelegt(satz, verlauf, heute):
    """15.12.2026: Merksatz enthielt ein erfundenes "Version 1.2". Zahlen, Versionen und Befehle muessen woertlich im Gespraech stehen."""
    quelle = re.sub(r"\s+", " ", f"{verlauf} {heute}").lower()
    zahlen_da = {x.replace(",", ".") for x in re.findall(r"\d+(?:[.,:]\d+)*", quelle)}
    fehlt = [x for x in re.findall(r"\d+(?:[.,:]\d+)*", satz) if x.replace(",", ".") not in zahlen_da]
    fehlt += [b for b in re.findall(r"`([^`]+)`", satz) if re.sub(r"\s+", " ", b).strip().lower() not in quelle]
    if re.search(r"\bversion\b", satz, re.I) and not re.search(r"\bversion\b|\d+\.\d+", re.sub(r"\b\d+\.\d+\.\d{4}\b", "", quelle)):
        fehlt.append("Version")
    return fehlt


def erfahrung_ableiten(gid):
    """Nach einer fertigen Claude-Antwort: hoechstens einen Erfahrungssatz vorschlagen (inaktiv, privat)."""
    try:
        with jarvis.verbinden() as v:
            proj = v.execute("SELECT p.name FROM chat_gespraeche g JOIN chat_projekte p ON p.id = g.projekt_id WHERE g.id = %s", (gid,)).fetchone()
            if not proj:
                return
            if v.execute("SELECT 1 FROM chat_gespraeche WHERE id = %s AND titel LIKE 'TEST%%'", (gid,)).fetchone():
                test = True
            else:
                test = False
            zeilen = v.execute("SELECT rolle, text FROM chat_nachrichten WHERE gespraech_id = %s ORDER BY id DESC LIMIT 6", (gid,)).fetchall()[::-1]
        verlauf = "\n".join(("Alex: " if r == "alex" else "Antwort: ") + t[:1500] for r, t in zeilen)
        heute = datetime.now().strftime("%d.%m.%Y")
        anweisung = ("Du hilfst, ein persoenliches Erfahrungsgedaechtnis zu pflegen. Lies das Gespraech zwischen Alex und seinem Technik-Berater. "
                     "Schreibe hoechstens EINEN kurzen deutschen Satz in Du-Form (du = Alex), der spaeter bei aehnlichen Fragen hilft: "
                     "zum Beispiel welche Version Alex nutzt, wie ein Befehl in dieser Version richtig geschrieben wird, oder ein Messwert mit Datum. "
                     f"Messwerte und Zustaende immer mit dem Datum {heute} versehen. Den wichtigsten Befehl woertlich uebernehmen. "
                     "Der Satz muss ohne das Gespraech verstaendlich sein: nenne das Programm oder Spiel und den Rechner. Eine Version nennst du nur, wenn sie im Gespraech woertlich steht, sonst laesst du sie weg. Jarvis ist der Assistent, kein Rechner. Keine Namen von Personen, keine Passwoerter, keine Vermutungen, nichts was nicht im Gespraech steht. "
                     "Steht nichts Dauerhaftes oder Nuetzliches drin, antworte nur mit dem Wort KEINE. Antworte nur mit dem Satz.")
        r = jarvis.requests.post(f"{jarvis.OLLAMA_URL}/api/chat", timeout=90, json={
            **jarvis.modell_felder(), "stream": False, "options": {"num_ctx": jarvis.KONTEXT, "temperature": 0.2},
            "messages": [{"role": "system", "content": anweisung}, {"role": "user", "content": f"Projekt: {proj[0]}\n\n{verlauf}"}]})
        satz = (r.json().get("message", {}).get("content") or "").strip().strip('"').strip()
        satz = re.sub(r"<think>.*?</think>", "", satz, flags=re.S).strip()
        if not satz or "KEINE" in satz.upper()[:12] or len(satz) > 400 or len(satz) < 15:
            print(f"Erfahrung: nichts Dauerhaftes in Gespraech {gid}", flush=True)
            return
        falsch = unbelegt(satz, verlauf, heute)
        if falsch:
            print(f"Erfahrung verworfen, nicht im Gespraech belegt {falsch}: {satz[:160]}", flush=True)
            return
        vektor = jarvis.einbetten(satz)
        with jarvis.verbinden() as v:
            doppelt = v.execute("SELECT id FROM erinnerungen WHERE (aktiv OR quelle LIKE %s) AND bedeutung IS NOT NULL "
                                "AND 1 - (bedeutung <=> %s::vector) >= 0.92 LIMIT 1", ("%(Vorschlag%", vektor)).fetchone()
            if doppelt:
                print(f"Erfahrung: schon vorhanden (Nr. {doppelt[0]})", flush=True)
                return
            quelle = f"{'TEST ' if test else ''}{ERFAHRUNG_QUELLE} {heute} (Vorschlag, Gespräch {gid}, Projekt {proj[0]})"
            nr = v.execute("INSERT INTO erinnerungen (inhalt, art, quelle, bedeutung, aktiv, privat) VALUES (%s, 'Tatsache', %s, %s::vector, false, true) RETURNING id",
                           (satz, quelle, vektor)).fetchone()[0]
        print(f"Erfahrung vorgeschlagen Nr. {nr}: {satz[:120]}", flush=True)
    except Exception as fehler:
        print(f"Erfahrung: Fehler {fehler}", flush=True)


def erfahrungen_offen(gid):
    with jarvis.verbinden() as v:
        return [{"nr": n, "text": t} for n, t in v.execute(
            "SELECT id, inhalt FROM erinnerungen WHERE NOT aktiv AND quelle LIKE %s ORDER BY id",
            (f"%(Vorschlag, Gespräch {int(gid)},%",)).fetchall()]


def erfahrung_entscheiden(nr, ja):
    """Alex' Klick. Ja: gueltig machen und mit dem Projekt verknuepfen. Nein: bleibt inaktiv, als verworfen markiert."""
    with jarvis.verbinden() as v:
        z = v.execute("SELECT quelle FROM erinnerungen WHERE id = %s AND NOT aktiv AND quelle LIKE %s", (nr, "%(Vorschlag, %")).fetchone()
        if not z:
            return None
        if not ja:
            v.execute("UPDATE erinnerungen SET quelle = replace(quelle, '(Vorschlag, ', '(verworfen, ') WHERE id = %s", (nr,))
            return {"ok": True, "gemerkt": False}
        v.execute("UPDATE erinnerungen SET aktiv = true, quelle = replace(quelle, '(Vorschlag, ', '(von Alex bestätigt, ') WHERE id = %s", (nr,))
        m = re.search(r"Projekt (.+)\)$", z[0])
        projekt = m.group(1) if m else "Jarvis"
        if projekt == "Jarvis":
            anker = v.execute("SELECT id FROM erinnerungen WHERE aktiv AND inhalt LIKE 'Projektstand%%' ORDER BY id DESC LIMIT 1").fetchone()
        else:
            anker = v.execute("SELECT b.id FROM erinnerungen a, erinnerungen b WHERE a.id = %s AND b.aktiv AND b.id <> a.id "
                              "AND b.inhalt ILIKE %s AND b.inhalt NOT LIKE 'Projektstand%%' AND b.quelle NOT LIKE %s ORDER BY b.bedeutung <=> a.bedeutung LIMIT 1",
                              (nr, f"%{projekt}%", f"%{ERFAHRUNG_QUELLE}%")).fetchone()
        verknuepft = []
        if anker:
            v.execute("INSERT INTO verbindungen (von_nr, nach_nr, art, notiz, status, datum, still) VALUES (%s, %s, %s, %s, 'bestaetigt', now(), false)",
                      (nr, anker[0], "gehört zu", f"Projekt {projekt}, Erfahrung aus Claude über Jarvis"))
            verknuepft.append(anker[0])
        # Aehnliche Erinnerungen nur als Vermutung (Alex sieht sie beim Faeden-Durchsehen)
        for ziel, aehnlich in v.execute("SELECT b.id, 1 - (b.bedeutung <=> a.bedeutung) FROM erinnerungen a, erinnerungen b WHERE a.id = %s "
                                        "AND b.aktiv AND b.id <> a.id AND b.bedeutung IS NOT NULL ORDER BY b.bedeutung <=> a.bedeutung LIMIT 3", (nr,)).fetchall():
            if aehnlich >= 0.6 and ziel not in verknuepft:
                v.execute("INSERT INTO verbindungen (von_nr, nach_nr, art, notiz, status, datum) VALUES (%s, %s, 'ähnlich', %s, 'vermutung', now())",
                          (nr, ziel, f"automatisch, Ähnlichkeit {aehnlich:.2f}"))
    print(f"Erfahrung Nr. {nr} von Alex bestaetigt, Projekt {projekt}, Anker {verknuepft}", flush=True)
    return {"ok": True, "gemerkt": True, "nr": nr, "projekt": projekt}


# --- 15.12.2026: Widersprueche aus Traumphase. Nur Alex entscheidet per Knopf; nichts wird geloescht, nur stillgelegt, mit Rueckgaengig. ---
WIDERSPRUCH_WAHL = ("neu gilt", "alt gilt", "beide stimmen", "beide falsch")   # 15.12.2026 Alex: "Das stimmt beides nicht"


def widersprueche_offen():
    """Offene Paare. TEST-Paare bleiben inaktiv (Jarvis nutzt sie nie), werden aber angezeigt."""
    with jarvis.verbinden() as v:
        zeilen = v.execute("SELECT w.id, w.grund, a.id, a.inhalt, a.datum, a.quelle, b.id, b.inhalt, b.datum, b.quelle FROM widersprueche w "
                           "JOIN erinnerungen a ON a.id = w.alt_nr JOIN erinnerungen b ON b.id = w.neu_nr WHERE w.status = 'offen' "
                           "AND ((a.aktiv AND b.aktiv) OR (a.quelle LIKE 'TEST%' AND b.quelle LIKE 'TEST%')) ORDER BY w.id").fetchall()
    tag = lambda d: f"{d:%d.%m.%Y}" if d else ""
    return [{"id": i, "grund": g or "", "test": str(aq or "").startswith("TEST"),
             "alt": {"nr": an, "text": at, "datum": tag(ad)}, "neu": {"nr": bn, "text": bt, "datum": tag(bd)}}
            for i, g, an, at, ad, aq, bn, bt, bd, bq in zeilen]


def widerspruch_entscheiden(nr, wahl, richtig=""):
    """Alex' Klick: Ueberholtes wird stillgelegt; bei 'beide falsch' kommt Alex' eigener Satz neu dazu. None, wenn schon entschieden."""
    if wahl not in WIDERSPRUCH_WAHL:
        raise ValueError("Unbekannte Auswahl.")
    richtig = " ".join(str(richtig or "").split())[:1000] if wahl == "beide falsch" else ""
    vektor = jarvis.einbetten(richtig) if richtig else None
    with jarvis.verbinden() as v:
        z = v.execute("UPDATE widersprueche SET status = %s, entschieden = now() WHERE id = %s AND status = 'offen' RETURNING alt_nr, neu_nr", (wahl, nr)).fetchone()
        if not z:
            return None
        weg = {"neu gilt": [z[0]], "alt gilt": [z[1]], "beide falsch": [z[0], z[1]]}.get(wahl, [])
        if weg:
            v.execute("UPDATE erinnerungen SET aktiv = false WHERE id = ANY(%s)", (weg,))
        ersatz = None
        if richtig:
            test = v.execute("SELECT 1 FROM erinnerungen WHERE id = %s AND quelle LIKE 'TEST%%'", (z[0],)).fetchone() is not None
            ersatz = v.execute("INSERT INTO erinnerungen (inhalt, art, quelle, bedeutung, aktiv, privat) VALUES (%s, 'Tatsache', %s, %s::vector, %s, true) RETURNING id",
                               (richtig, f"{'TEST ' if test else ''}Alex im Chat {datetime.now():%d.%m.%Y} (berichtigt Nr. {z[0]} und {z[1]})", vektor, not test)).fetchone()[0]
            v.execute("UPDATE widersprueche SET ersatz_nr = %s WHERE id = %s", (ersatz, nr))
    print(f"Widerspruch {nr}: Alex entscheidet '{wahl}', stillgelegt: {weg or 'nichts'}, neu: {ersatz or 'nichts'}", flush=True)
    return {"ok": True, "stillgelegt": weg, "ersatz": ersatz}


def widerspruch_zurueck(nr):
    with jarvis.verbinden() as v:
        z = v.execute("SELECT alt_nr, neu_nr, status, ersatz_nr FROM widersprueche WHERE id = %s AND status = ANY(%s) FOR UPDATE", (nr, list(WIDERSPRUCH_WAHL))).fetchone()
        if not z:
            return None
        wieder = {"neu gilt": [z[0]], "alt gilt": [z[1]], "beide falsch": [z[0], z[1]]}.get(z[2], [])
        if wieder:
            v.execute("UPDATE erinnerungen SET aktiv = true WHERE id = ANY(%s) AND quelle NOT LIKE 'TEST%%'", (wieder,))
        if z[3]:
            v.execute("UPDATE erinnerungen SET aktiv = false WHERE id = %s", (z[3],))
        v.execute("UPDATE widersprueche SET status = 'offen', entschieden = NULL, ersatz_nr = NULL WHERE id = %s", (nr,))
    print(f"Widerspruch {nr}: Entscheidung von Alex zurueckgenommen", flush=True)
    return {"ok": True}


def projektstand_kurz(anzahl=3):
    """14.12.2026 (Alex): beim Rueckblick auch den Stand des Jarvis-Projekts und die Agenda nennen."""
    with jarvis.verbinden() as v:
        agenda = v.execute("SELECT datum, inhalt FROM erinnerungen WHERE aktiv AND inhalt LIKE 'Projektstand Agenda%%' ORDER BY id DESC LIMIT 1").fetchall()
        stand = v.execute("SELECT datum, inhalt FROM erinnerungen WHERE aktiv AND inhalt LIKE 'Projektstand Protokoll%%' ORDER BY id DESC LIMIT %s", (anzahl,)).fetchall()
        punkte = v.execute("SELECT status, punkt, erledigt_am FROM agenda WHERE projekt = 'Jarvis' AND status <> 'verworfen' "
                           "ORDER BY status = 'offen', status = 'zur Abnahme', reihenfolge, id").fetchall()
    aus = [f"- {d:%d.%m.}: {t[:450]}" for d, t in stand[::-1]]
    if punkte:   # 14.12.2026: eine gemeinsame Liste (Tabelle agenda), wird live gelesen
        aus.append("- AGENDA (aktuell; ERLEDIGT hat nur Alex abgehakt, ZUR ABNAHME ist von Claude fertig gemeldet und wartet auf Alex' Entscheidung): " + " ".join(
            (f"ERLEDIGT ({e:%d.%m.}): {p}." if st == "erledigt" and e else f"{st.upper()}: {p}.") for st, p, e in punkte))
    if agenda:
        aus.append("- " + agenda[0][1][agenda[0][1].find("Rollen:"):][:600])
    return "\n".join(aus)
