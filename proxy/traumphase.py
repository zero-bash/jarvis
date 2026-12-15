#!/usr/bin/env python3
"""Die Traumphase (14.12.2026).

Wie das Gehirn im Schlaf: tagsueber sammeln, in der Ruhephase sortieren.
Schritt 1 (Memory Manager): neue Erinnerungen mit aehnlichen alten vergleichen und moegliche
Widersprueche finden. Jarvis entscheidet NIE selbst: Funde landen als 'offen' in der Tabelle
widersprueche und werden Alex vorgelegt (Morgen-Check, spaeter Knoepfe im Chatfenster).

Zeitpunkt ist frei waehlbar (cron), z. B. nachts fuer Tagmenschen, tagsueber fuer Nachtarbeiter.
  traumphase.py              normaler Lauf (neue Erinnerungen seit dem letzten Lauf)
  traumphase.py --alles      ganzes Gedaechtnis
  traumphase.py --probe N    nur N Paare, nichts speichern
  traumphase.py --schluss-probe N   nur N Schlussfolgerungs-Versuche, nichts speichern

Schritt 2 (Reasoning): aus 3 bis 4 zusammenhaengenden Erinnerungen hoechstens einen neuen Schluss ziehen,
der in keiner einzelnen steht. Hoechstens 3 pro Nacht, abgelegt als Schlussfolgerung mit Quellenangabe,
INAKTIV und privat, bis Alex bestaetigt. Faeden 'abgeleitet aus' als Vermutung.
"""
import json, sys, time, requests
from datetime import datetime
import jarvis

SCHWELLE = 0.75      # nur wirklich aehnliche Paare pruefen
NACHBARN = 3

ANWEISUNG = ("Du pruefst ein persoenliches Gedaechtnis auf Widersprueche. Du bekommst zwei Eintraege A und B. "
             "Ein Widerspruch liegt nur vor, wenn A und B nicht beide gleichzeitig wahr sein koennen, zum Beispiel zwei verschiedene Werte "
             "fuer dieselbe Sache (Modell, Version, Name, Ort, Datum, Anzahl) ohne Hinweis, dass sich etwas geaendert hat. "
             "KEIN Widerspruch: Ergaenzungen, verschiedene Zeitpunkte die als solche erkennbar sind (frueher/heute, mit Datum), "
             "verschiedene Personen oder Dinge, Meinungen. Im Zweifel: kein Widerspruch. "
             'Antworte nur als JSON: {"widerspruch": true oder false, "grund": "ein kurzer deutscher Satz"}')


def tabelle(v):
    v.execute("""CREATE TABLE IF NOT EXISTS widersprueche (
        id serial PRIMARY KEY, alt_nr int NOT NULL, neu_nr int NOT NULL, grund text, aehnlichkeit real,
        status text NOT NULL DEFAULT 'offen' CHECK (status IN ('offen','neu gilt','alt gilt','beide stimmen','beide falsch','kein widerspruch')),
        gefunden timestamptz NOT NULL DEFAULT now(), entschieden timestamptz, ersatz_nr int, UNIQUE (alt_nr, neu_nr))""")
    v.execute("""CREATE TABLE IF NOT EXISTS traumphase_laeufe (
        id serial PRIMARY KEY, start timestamptz NOT NULL DEFAULT now(), ende timestamptz,
        geprueft int, gefunden int, bis_nr int)""")


def pruefen(a, b):
    r = requests.post(f"{jarvis.OLLAMA_URL}/api/chat", timeout=120, json={
        **jarvis.modell_felder(), "stream": False, "format": "json", "keep_alive": "30m",
        "options": {"temperature": 0, "num_ctx": jarvis.KONTEXT},
        "messages": [{"role": "system", "content": ANWEISUNG},
                     {"role": "user", "content": f"A: {a}\n\nB: {b}"}]})
    r.raise_for_status()
    d = json.loads(r.json()["message"]["content"])
    return bool(d.get("widerspruch")), str(d.get("grund", ""))[:300]


SCHLUSS_ANWEISUNG = ("Du hilfst, ein persoenliches Erfahrungsgedaechtnis von Alex zu pflegen. Du bekommst einige zusammenhaengende Eintraege mit Nummer. "
    "Pruefe, ob daraus EIN neuer, praktischer Schluss folgt, der in keinem einzelnen Eintrag steht: eine Ursache und Wirkung bei Dingen, "
    "Geraeten, Technik, Ablaeufen, Terminen oder Haushalt, oder eine Handlungsregel, die Jarvis kuenftig hilft (zum Beispiel wann er besser erinnert, "
    "welche Einstellung funktioniert). VERBOTEN sind Deutungen von Gefuehlen, Beduerfnissen, Motiven, Charakter, Beziehungen, Kindheit oder Lebensgeschichte, "
    "Bewertungen von Menschen und Ratschlaege zu Gesundheit oder Geld. Geht es in den Eintraegen vor allem um Erlebtes oder Gefuehle, dann gibt es keinen Schluss. "
    "Der Schluss muss sich zwingend aus den Eintraegen ergeben, nichts dazuerfinden. Schreibe ihn als einen deutschen Satz in Du-Form (du = Alex). "
    "Gibt es keinen solchen Schluss, sag das. Im Zweifel: kein Schluss. "
    'Antworte nur als JSON: {"schluss": true oder false, "satz": "...", "quellen": [Nummern der benutzten Eintraege]}')
MAX_SCHLUESSE = 3


def schliessen(eintraege):
    text = "\n\n".join(f"Nr. {nr}: {t[:900]}" for nr, t in eintraege)
    r = requests.post(f"{jarvis.OLLAMA_URL}/api/chat", timeout=180, json={
        **jarvis.modell_felder(), "stream": False, "format": "json", "keep_alive": "30m",
        "options": {"temperature": 0, "num_ctx": jarvis.KONTEXT},
        "messages": [{"role": "system", "content": SCHLUSS_ANWEISUNG}, {"role": "user", "content": text}]})
    r.raise_for_status()
    d = json.loads(r.json()["message"]["content"])
    gueltig = {nr for nr, _ in eintraege}
    quellen = [int(q) for q in d.get("quellen", []) if str(q).isdigit() and int(q) in gueltig]
    return bool(d.get("schluss")) and len(quellen) >= 2 and len(str(d.get("satz", ""))) > 15, str(d.get("satz", ""))[:400], quellen


def schlussfolgerungen(ab, probe=0):
    with jarvis.verbinden() as v:
        saat = [r[0] for r in v.execute(
            "SELECT id FROM erinnerungen WHERE aktiv AND bedeutung IS NOT NULL AND id > %s AND inhalt NOT LIKE 'Projektstand%%' "
            "AND art = 'Tatsache' AND lebensabschnitt IS NULL ORDER BY id DESC LIMIT 40", (ab if ab else 0,)).fetchall()]
        if not ab:   # erster Lauf: die 25 neuesten
            saat = saat[:40]
    gefunden, versuche = [], 0
    for nr in saat:
        if len(gefunden) >= (probe or MAX_SCHLUESSE) or versuche >= (probe or 25):
            break
        with jarvis.verbinden() as v:
            gruppe = v.execute(
                "SELECT b.id, b.inhalt FROM erinnerungen a, erinnerungen b WHERE a.id = %s AND b.aktiv AND b.bedeutung IS NOT NULL "
                "AND b.inhalt NOT LIKE 'Projektstand%%' AND (b.id = a.id OR 1 - (a.bedeutung <=> b.bedeutung) BETWEEN 0.6 AND 0.9) "
                "ORDER BY a.bedeutung <=> b.bedeutung LIMIT 4", (nr,)).fetchall()
        if len(gruppe) < 3:
            continue
        with jarvis.verbinden() as v:   # Lebensgeschichte nicht deuten
            if v.execute("SELECT 1 FROM erinnerungen WHERE id = ANY(%s) AND lebensabschnitt IS NOT NULL LIMIT 1", ([g[0] for g in gruppe],)).fetchone():
                continue
        versuche += 1
        try:
            ok, satz, quellen = schliessen(gruppe)
        except Exception as fehler:
            print(f"Schluss {nr}: Fehler {fehler}", flush=True)
            continue
        if probe:
            print(f"{'SCHLUSS' if ok else 'kein Schluss'} aus {[g[0] for g in gruppe]}: {satz} (Quellen {quellen})", flush=True)
            if ok:
                gefunden.append(satz)
            continue
        if not ok:
            continue
        vektor = jarvis.einbetten(satz)
        with jarvis.verbinden() as v:
            if v.execute("SELECT 1 FROM erinnerungen WHERE bedeutung IS NOT NULL AND 1 - (bedeutung <=> %s::vector) >= 0.9 LIMIT 1", (vektor,)).fetchone():
                continue
            neu = v.execute("INSERT INTO erinnerungen (inhalt, art, quelle, bedeutung, privat, aktiv) VALUES (%s,'Schlussfolgerung',%s,%s::vector,true,false) RETURNING id",
                            (satz, f"Traumphase {datetime.now():%d.%m.%Y} (Vorschlag, aus Nr. {', '.join(map(str, quellen))})", vektor)).fetchone()[0]
            for q in quellen:
                v.execute("INSERT INTO verbindungen (von_nr, nach_nr, art, notiz, status) VALUES (%s,%s,'abgeleitet aus','Traumphase','vermutung')", (neu, q))
        gefunden.append(neu)
    return versuche, len(gefunden)


def main():
    if "--schluss-probe" in sys.argv:
        schlussfolgerungen(0, int(sys.argv[sys.argv.index("--schluss-probe") + 1]))
        return
    alles = "--alles" in sys.argv
    probe = int(sys.argv[sys.argv.index("--probe") + 1]) if "--probe" in sys.argv else 0
    with jarvis.verbinden() as v:
        tabelle(v)
        letzte = v.execute("SELECT coalesce(max(bis_nr), 0) FROM traumphase_laeufe WHERE ende IS NOT NULL").fetchone()[0]
        ab = 0 if (alles or probe) else letzte
        neue = v.execute("SELECT id FROM erinnerungen WHERE aktiv AND bedeutung IS NOT NULL AND id > %s ORDER BY id", (ab,)).fetchall()
        lauf = None if probe else v.execute("INSERT INTO traumphase_laeufe DEFAULT VALUES RETURNING id").fetchone()[0]
        paare = {}
        for (nr,) in neue:
            for other, sim in v.execute(
                    "SELECT b.id, 1 - (a.bedeutung <=> b.bedeutung) FROM erinnerungen a, erinnerungen b "
                    "WHERE a.id = %s AND b.id <> a.id AND b.aktiv AND b.bedeutung IS NOT NULL "
                    "ORDER BY a.bedeutung <=> b.bedeutung LIMIT %s", (nr, NACHBARN)).fetchall():
                if sim >= SCHWELLE:
                    paare[(min(nr, other), max(nr, other))] = sim
        schon = {(a, b) for a, b in v.execute("SELECT alt_nr, neu_nr FROM widersprueche").fetchall()}
        paare = {k: s for k, s in paare.items() if k not in schon}
        texte = dict(v.execute("SELECT id, inhalt FROM erinnerungen WHERE id = ANY(%s)",
                               ([x for k in paare for x in k],)).fetchall()) if paare else {}
    liste = sorted(paare.items(), key=lambda kv: -kv[1])[: probe or None]
    gefunden = 0
    for (alt, neu), sim in liste:
        try:
            w, grund = pruefen(texte[alt][:1500], texte[neu][:1500])
        except Exception as fehler:
            print(f"Paar {alt}/{neu}: Fehler {fehler}", flush=True)
            continue
        if probe:
            print(f"{'WIDERSPRUCH' if w else 'ok'} {alt}/{neu} ({sim:.2f}): {grund}", flush=True)
        if w:
            gefunden += 1
            if not probe:
                with jarvis.verbinden() as v:
                    v.execute("INSERT INTO widersprueche (alt_nr, neu_nr, grund, aehnlichkeit) VALUES (%s,%s,%s,%s) ON CONFLICT DO NOTHING",
                              (alt, neu, grund, sim))
    s_versuche = s_neu = 0
    if not probe:
        try:   # Schritt 2: Schlussfolgerungen
            s_versuche, s_neu = schlussfolgerungen(ab)
        except Exception as fehler:
            print(f"Schlussfolgerungen: Fehler {fehler}", flush=True)
    if not probe:
        with jarvis.verbinden() as v:
            bis = v.execute("SELECT coalesce(max(id),0) FROM erinnerungen").fetchone()[0]
            v.execute("UPDATE traumphase_laeufe SET ende=now(), geprueft=%s, gefunden=%s, bis_nr=%s WHERE id=%s",
                      (len(liste), gefunden, bis, lauf))
    print(f"{datetime.now():%d.%m.%Y %H:%M} Traumphase: {len(neue)} Erinnerungen, {len(liste)} Paare geprueft, {gefunden} moegliche Widersprueche, {s_versuche} Schluss-Versuche, {s_neu} neue Schlussfolgerungen (Vorschlag)", flush=True)


if __name__ == "__main__":
    main()
