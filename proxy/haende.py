"""Jarvis' Haende (Mittler Schritt 4a, 14.12.2026).

Grundsatz von Alex: Sicherheit vor Effizienz. Effizienz ist der Wunsch, Sicherheit ist die Pflicht.

- Claude schlaegt einen Befehl nur vor; ausgefuehrt wird erst nach Alex' Ja-Knopf im Textchat.
- Phase 1: nur LESENDE Befehle aus einer festen Freigabeliste, nur auf der Gedaechtnis-Server.
- Ausfuehrung ohne Shell (keine Pipes, Umleitungen, Verkettung), als eingeschraenkter Benutzer jarvis-hand,
  mit Zeitlimit und begrenzter Ausgabe. Alles wird protokolliert.
- Jarvis' eigenes Sprachmodell ist nicht beteiligt: der Befehl wird Zeichen fuer Zeichen so ausgefuehrt, wie er angezeigt wurde.
"""
import json
import os
import pwd
import re
import shlex
import subprocess
from datetime import datetime

BENUTZER = "jarvis-hand"
PROTOKOLL = os.path.expanduser("~/jarvis/haende_protokoll.jsonl")
ZEITLIMIT = 20
MAX_AUSGABE = 6000

# Shell-Sonderzeichen: ohne Shell wirkungslos, aber ein Vorschlag mit ihnen ist nie ein einfacher Lesebefehl.
VERBOTENE_ZEICHEN = re.compile(r"[;&|<>`$(){}\\\n\r*?!]")

# Befehl -> Pruefung der Argumente (True = erlaubt). Nur Befehle, die nichts veraendern.
def _keine_folge(args):          # nichts, was dauerhaft laeuft oder schreibt
    return not any(a in ("-f", "--follow", "-F", "-w", "--watch", "-o", "--output") or a.startswith("--output=") for a in args)

FREIGABE = {
    "df": lambda a: True,
    "free": lambda a: True,
    "uptime": lambda a: True,
    "date": lambda a: not any(x in ("-s", "--set") or x.startswith("--set=") for x in a),
    "hostname": lambda a: all(x.startswith("-") for x in a) and not any(x in ("-F", "--file", "-b", "--boot") for x in a),
    "lsblk": lambda a: True,
    "ps": lambda a: True,
    "ls": lambda a: True,
    "du": lambda a: True,
    "wc": lambda a: True,
    "cat": lambda a: True,
    "head": lambda a: True,
    "tail": _keine_folge,
    "ip": lambda a: len(a) >= 1 and a[0] in ("a", "addr", "address", "r", "route", "link", "l") and
                    all(x in ("show", "list", "-br", "-brief", "-4", "-6") or re.fullmatch(r"[\w.:-]+", x) for x in a[1:]) and
                    not any(x in ("add", "del", "delete", "change", "replace", "set", "flush", "up", "down") for x in a),
    "systemctl": lambda a: len(a) >= 1 and a[0] in ("status", "is-active", "is-enabled", "is-failed", "list-units", "list-timers")
                           and "--now" not in a,
}

ERKLAERUNG = ("Freigegeben sind nur lesende Befehle ohne Pipes, Umleitungen oder Verkettung: "
              + ", ".join(sorted(FREIGABE)) + " (systemctl nur status/is-active/is-enabled/list-units/list-timers, "
              "ip nur anzeigen, tail ohne -f). Sie laufen als eingeschraenkter Benutzer ohne Zugriff auf Alex' Dateien "
              "auf dem Rechner 'gedaechtnis-server' (Debian, Rechner mit Gedaechtnis und Chat).")


def pruefen(befehl):
    """Gibt (erlaubt, grund, argv) zurueck."""
    befehl = (befehl or "").strip()
    if not befehl:
        return False, "leerer Befehl", []
    if len(befehl) > 300:
        return False, "Befehl zu lang", []
    if VERBOTENE_ZEICHEN.search(befehl):
        return False, "enthaelt Sonderzeichen (Pipe, Umleitung, Verkettung oder Platzhalter)", []
    try:
        argv = shlex.split(befehl)
    except ValueError:
        return False, "nicht lesbar", []
    if not argv:
        return False, "leerer Befehl", []
    if argv[0] == "sudo" or "/" in argv[0]:
        return False, "sudo und Pfade zu Programmen sind nicht freigegeben", []
    pruef = FREIGABE.get(argv[0])
    if not pruef:
        return False, f"'{argv[0]}' steht nicht auf der Freigabeliste fuer lesende Befehle", []
    if not pruef(argv[1:]):
        return False, f"diese Optionen fuer '{argv[0]}' sind nicht freigegeben", []
    return True, "lesender Befehl, freigegeben", argv


def benutzer_da():
    try:
        pwd.getpwnam(BENUTZER)
        return True
    except KeyError:
        return False


def ausfuehren(befehl, zweck="", bestaetigt_von="Alex (Knopf)"):
    """Fuehrt einen freigegebenen Befehl als jarvis-hand aus. Prueft selbst noch einmal."""
    erlaubt, grund, argv = pruefen(befehl)
    eintrag = {"zeit": datetime.now().isoformat(timespec="seconds"), "befehl": befehl, "zweck": zweck,
               "bestaetigt_von": bestaetigt_von, "erlaubt": erlaubt, "grund": grund}
    if not erlaubt:
        ergebnis = f"Nicht ausgefuehrt: {grund}."
    elif not benutzer_da():
        ergebnis = "Nicht ausgefuehrt: der eingeschraenkte Benutzer jarvis-hand fehlt noch."
        eintrag["fehler"] = "benutzer fehlt"
    else:
        try:
            p = subprocess.run(["sudo", "-n", "-u", BENUTZER, "--"] + argv, capture_output=True, text=True,
                               timeout=ZEITLIMIT, cwd="/tmp", env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LANG": "C.UTF-8"})
            ausgabe = (p.stdout or "") + (("\n[Fehlerausgabe]\n" + p.stderr) if p.stderr else "")
            if len(ausgabe) > MAX_AUSGABE:
                ausgabe = ausgabe[:MAX_AUSGABE] + f"\n[... gekuerzt, {len(ausgabe)} Zeichen insgesamt]"
            ergebnis = f"Rueckgabecode {p.returncode}\n{ausgabe}".strip()
            eintrag.update(rueckgabe=p.returncode, zeichen=len(ausgabe))
        except subprocess.TimeoutExpired:
            ergebnis = f"Abgebrochen nach {ZEITLIMIT} Sekunden."
            eintrag["fehler"] = "zeitlimit"
    try:
        with open(PROTOKOLL, "a", encoding="utf-8") as f:
            f.write(json.dumps(eintrag, ensure_ascii=False) + "\n")
        os.chmod(PROTOKOLL, 0o600)
    except Exception:
        pass
    print(f"Haende: {befehl!r} -> {eintrag.get('grund')} rc={eintrag.get('rueckgabe', '-')}", flush=True)
    return ergebnis


def abgelehnt_merken(befehl, zweck=""):
    try:
        with open(PROTOKOLL, "a", encoding="utf-8") as f:
            f.write(json.dumps({"zeit": datetime.now().isoformat(timespec="seconds"), "befehl": befehl, "zweck": zweck,
                                "bestaetigt_von": "Alex (Nein-Knopf)", "erlaubt": None, "grund": "abgelehnt"},
                               ensure_ascii=False) + "\n")
    except Exception:
        pass
