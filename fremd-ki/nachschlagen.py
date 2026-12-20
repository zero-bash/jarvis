# Laeuft auf dem Gedaechtnis-Server, wird von nachschlagen.pl ueber SSH mitgeschickt (dort wird nichts installiert).
# Liest nur: sucht zur Nachricht passende Erinnerungen. Aendert nichts, protokolliert nichts.
import sys, re
sys.path.insert(0, '.')
import jarvis

# Einzelne Erinnerungen (Nummern), die nie mitgehen sollen. Als privat markierte bleiben immer zu Hause.
GESPERRT = []

text = sys.stdin.buffer.read().decode('utf-8', 'replace').strip()[:6000]
if len(text) < 12:
    sys.exit()
teile, teil = [], ''
for satz in re.split(r'(?<=[.!?])\s+', text):
    if teil and len(teil) + len(satz) > 350:
        teile.append(teil); teil = ''
    teil = (teil + ' ' + satz).strip()
if teil:
    teile.append(teil)
teile = teile[:8]
import requests
a = requests.post(jarvis.OLLAMA_URL + '/api/embed', timeout=5, json={
    'model': jarvis.EMBED_MODELL, 'input': teile, 'keep_alive': -1, 'options': {'num_gpu': 0}})
a.raise_for_status()
beste = {}
with jarvis.verbinden() as db:
    db.execute('SET TRANSACTION READ ONLY')
    for v in a.json()['embeddings']:
        s = '[' + ','.join(map(str, v)) + ']'
        for nr, inhalt, art, datum, n in db.execute(
                "SELECT id, inhalt, art, datum, 1 - (bedeutung <=> %s::vector) FROM erinnerungen "
                "WHERE aktiv AND NOT privat AND NOT (id = ANY(%s)) "
                "ORDER BY bedeutung <=> %s::vector LIMIT 4", (s, GESPERRT, s)):
            if n >= 0.55 and n > beste.get(nr, (0,))[0]:
                beste[nr] = (n, inhalt, art, datum)
    # Seltene Woerter der Nachricht (Namen, Orte) direkt suchen, falls die Bedeutungssuche sie knapp verfehlt
    for wort in list(dict.fromkeys(re.findall(r"\b[A-ZÄÖÜ][a-zäöüß]{4,}\b", text)))[:40]:
        funde = db.execute("SELECT id, inhalt, art, datum FROM erinnerungen WHERE aktiv AND NOT privat "
                           "AND NOT (id = ANY(%s)) AND inhalt ~ %s LIMIT 4", (GESPERRT, "\\m" + wort)).fetchall()
        if 0 < len(funde) <= 3:
            for nr, inhalt, art, datum in funde:
                alt = beste.get(nr, (0.5,))[0]
                beste[nr] = (alt + 0.1, inhalt, art, datum)
for nr, (n, inhalt, art, datum) in sorted(beste.items(), key=lambda x: -x[1][0])[:5]:
    kurz = ' '.join(inhalt.split())
    if len(kurz) > 400:
        kurz = kurz[:400] + ' ...'
    sys.stdout.buffer.write(f'- Nr. {nr} ({art}, {datum:%d.%m.%Y}, {n:.2f}): {kurz}\n'.encode('utf-8'))
