"""Tagesauswertung der Zeitmessung (14.12.2026): Anzahl, Durchschnitt, Median, 95. Perzentil je Station."""
import json, os, statistics, sys
from datetime import date, timedelta

DATEI = os.path.expanduser("~/jarvis/zeitmessung.jsonl")
tag = sys.argv[1] if len(sys.argv) > 1 else date.today().isoformat()
werte = {}
for zeile in open(DATEI, encoding="utf-8"):
    try:
        e = json.loads(zeile)
    except ValueError:
        continue
    if not e.get("zeit", "").startswith(tag):
        continue
    for k, v in e.items():
        if k.endswith("_ms") and isinstance(v, int):
            werte.setdefault(e["art"] + " " + k, []).append(v)
print(f"Zeitmessung {tag}")
for k in sorted(werte):
    v = sorted(werte[k])
    p95 = v[min(len(v) - 1, int(round(0.95 * (len(v) - 1))))]
    print(f"  {k:38s} n={len(v):3d}  Schnitt {statistics.mean(v)/1000:5.2f} s  Median {statistics.median(v)/1000:5.2f} s  95% {p95/1000:5.2f} s")
