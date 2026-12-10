#!/usr/bin/env python3
"""Baut aus einem Testlauf die blinde Bewertungsseite (A/B gemischt) und den getrennten Schlüssel."""
import csv
import html
import json
import random
import sys
from pathlib import Path

lauf = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
ziel = Path(sys.argv[2])
zufall = random.Random()
zeilen = []
schluessel = []
for e in lauf["ergebnisse"]:
    mit_ist_a = zufall.random() < 0.5
    a, b = (e["mit"], e["ohne"]) if mit_ist_a else (e["ohne"], e["mit"])
    schluessel.append({"nr": e["nr"], "gruppe": e["gruppe"], "A": "mit" if mit_ist_a else "ohne", "B": "ohne" if mit_ist_a else "mit"})
    def feld(buchstabe, text):
        knoepfe = "".join(
            f'<label><input type="radio" name="{e["nr"]}{buchstabe}" value="{w}"> {t}</label>'
            for w, t in [("r", "richtig"), ("t", "teilweise"), ("f", "falsch"), ("e", "erfunden")])
        return (f'<div class="antwort"><b>Antwort {buchstabe}</b><p>{html.escape(text)}</p>'
                f'<div class="knoepfe">{knoepfe}</div></div>')
    zeilen.append(f'<section><h2>{e["nr"]}. {html.escape(e["frage"])}</h2>'
                  f'<p class="erwartung">Richtig wäre etwa: {html.escape(e["erwartung"])}</p>'
                  f'<div class="paar">{feld("A", a)}{feld("B", b)}</div></section>')

seite = f"""<!DOCTYPE html>
<html lang="de"><head><meta charset="utf-8"><title>JARVIS Vergleichstest – Bewertung</title>
<style>
body{{font-family:Segoe UI,sans-serif;background:#111;color:#eee;max-width:1200px;margin:auto;padding:20px}}
h1{{font-size:1.5em}} h2{{font-size:1.1em;margin:0 0 4px}}
section{{background:#1c1c1c;border-radius:10px;padding:14px;margin:14px 0}}
.erwartung{{color:#9ab;margin:0 0 10px;font-size:.9em}}
.paar{{display:grid;grid-template-columns:1fr 1fr;gap:12px}}
.antwort{{background:#262626;border-radius:8px;padding:10px}} .antwort p{{white-space:pre-wrap}}
.knoepfe label{{margin-right:12px;cursor:pointer}}
button{{font-size:1.1em;padding:10px 18px;border-radius:8px;border:0;background:#2b7;color:#fff;cursor:pointer}}
#stand{{margin-left:12px}} textarea{{width:100%;height:80px;margin-top:10px;background:#222;color:#eee}}
</style></head><body>
<h1>JARVIS Vergleichstest vom {html.escape(lauf["datum"])} – blinde Bewertung</h1>
<p>Zu jeder Frage gibt es zwei Antworten. Eine kam <b>mit</b> Gedächtnis, eine <b>ohne</b>. Welche welche ist, steht absichtlich nicht hier.
Bewerte jede Antwort: <b>richtig</b>, <b>teilweise</b>, <b>falsch</b> oder <b>erfunden</b> (behauptet etwas Falsches über dich, als wäre es sicher).
Deine Auswahl bleibt beim Neuladen erhalten. Am Ende auf „Ergebnis kopieren“ klicken und Claude den Text schicken.</p>
{''.join(zeilen)}
<p><button onclick="kopieren()">Ergebnis kopieren</button><span id="stand"></span></p>
<textarea id="ausgabe" readonly></textarea>
<script>
const SPEICHER = "jarvis-vergleich-{html.escape(lauf["datum"])}";
const gespeichert = JSON.parse(localStorage.getItem(SPEICHER) || "{{}}");
document.querySelectorAll("input[type=radio]").forEach(r => {{
  if (gespeichert[r.name] === r.value) r.checked = true;
  r.addEventListener("change", () => {{ gespeichert[r.name] = r.value; localStorage.setItem(SPEICHER, JSON.stringify(gespeichert)); zaehlen(); }});
}});
function zaehlen() {{
  const alle = new Set([...document.querySelectorAll("input[type=radio]")].map(r => r.name)).size;
  document.getElementById("stand").textContent = Object.keys(gespeichert).length + " von " + alle + " bewertet";
}}
function kopieren() {{
  const text = "Bewertung: " + Object.keys(gespeichert).sort((a,b)=>parseInt(a)-parseInt(b)||a.localeCompare(b)).map(k => k + "=" + gespeichert[k]).join(" ");
  const feld = document.getElementById("ausgabe"); feld.value = text; feld.select();
  navigator.clipboard.writeText(text).then(() => document.getElementById("stand").textContent = "Kopiert! Jetzt einfach Claude schicken.");
}}
zaehlen();
</script></body></html>"""
ziel.write_text(seite, encoding="utf-8")
with open(ziel.with_name("schluessel.csv"), "w", newline="", encoding="utf-8") as d:
    w = csv.DictWriter(d, fieldnames=["nr", "gruppe", "A", "B"])
    w.writeheader()
    w.writerows(schluessel)
print("fertig:", ziel)
