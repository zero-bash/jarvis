# JARVIS – ein lokaler Sprachassistent mit persönlichem Erfahrungsgedächtnis

> **Stand: Werkstattbericht.** Das ist ein Hausprojekt, das jeden Tag läuft, aber es ist jung und hat noch Holpersteine.
> Wir veröffentlichen früh, um uns auszutauschen, von anderen zu lernen und Leuten zu helfen, die an denselben Stellen hängen.

*English version: [README.md](README.md)*

## Die Idee

Heutige KI-Assistenten wissen viel über die Welt, aber sehr wenig über *dich*. Was du gestern erklärt hast,
Korrekturen, Entscheidungen und ihre Folgen – alles ist beim nächsten Mal vergessen. JARVIS geht einen anderen Weg:

- ein **lokales, dauerhaftes Erfahrungsgedächtnis**, das dem Nutzer gehört (PostgreSQL + pgvector),
- Erinnerungen haben eine Art (**Tatsache, Vermutung, Schlussfolgerung, Fehler/Regel**) und sind miteinander verknüpft, Korrekturen bleiben erhalten,
- Einträge werden **abgeschaltet statt gelöscht**, damit die Geschichte nachvollziehbar bleibt,
- die KI soll den Menschen **erweitern – wie ein dritter Arm** – und keine digitale Person sein.

Die Forschungsfrage dahinter: *Kann eine KI mit einem strukturierten, persönlichen Erfahrungsgedächtnis nachweislich
bessere Entscheidungen treffen, wiederkehrende Fehler vermeiden und Zusammenhänge zuverlässiger erkennen?*
Ein einfacher Vergleich mit und ohne Gedächtnis ist geplant und wird hier veröffentlicht.

## Aufbau

```
 Mikrofon ──► Home-Assistant-Sprachkette ──► Gedächtnis-Zwischenstation ──► lokales Sprachmodell (Ollama)
 (Browser-Satellit,    Wachwort "Jarvis",          │   findet / speichert Erinnerungen
  später ESP32-Boxen)  Whisper, Sprachausgabe      ▼
                                              PostgreSQL + pgvector
```

| Ordner | Was drin ist |
|---|---|
| `proxy/` | `termine.py` – lokaler Kalender mit Erinnerungs-Ansage. `gedaechtnis_proxy.py` – sitzt zwischen Home Assistant und Ollama. Sucht passende Erinnerungen, lernt neue persönliche Tatsachen (mit strengem Filter), kümmert sich um den Gesprächsmodus, Musik- und Haustür-Wünsche und sucht bei Wissensfragen über SearXNG im Internet. `jarvis.py` – kleines Werkzeug zum Merken und Suchen von Erinnerungen. `taegliche_erinnerung.py` – optionale tägliche Erinnerung, die nachhakt, bis sie bestätigt ist. |
| `chat/` | Text-Chatseite mit Projekten, Verlauf, Blick in andere Projekte und lokalem Diktieren (siehe [chat/README.md](chat/README.md)). |
| `database/` | `docker-compose.yml` für PostgreSQL mit pgvector und `schema.sql` (nur der Aufbau, keine Daten). |
| `homeassistant/` | Küchentimer mit Ortswahl, Spotify „Musik an“, Klingel-Ansage, Sprachbefehl „Zeig mir die Haustür“, Hilfsskripte für das Sprachmodell. |
| `windows/` | `klingel_waechter.ps1` – holt beim Klingeln das Kamerafenster nach vorn (fragt nur selbst nach, kein offener Port). `fertig_hook.ps1` – kleiner Ton-Hinweis. |
| `pruefung/` | `jarvis-check` – Morgencheck aller Bausteine mit ✅/❌, `jarvis-check-melden` – schickt die Kurzfassung zur Ansage an Home Assistant, `update-stand` – notiert täglich offene Updates (installiert nichts). |

## Was heute schon läuft

- Wachwort „Jarvis“ (eigenes openWakeWord-Modell), lokale Spracherkennung, natürliche lokale Stimme
- Persönliches Gedächtnis: merkt sich Tatsachen, nutzt sie nur, wenn sie passen, Tagesrückblick, Bestätigen per Sprache
- Küchentimer („Timer 10 Minuten in der Küche“) mit Ansage am PC oder im gewählten Raum
- „Musik an“ – setzt die letzte Spotify-Playlist fort
- Türklingel (Ring): Ansage am PC, Live-Kamerafenster springt nach vorn, Gegensprechen vom PC aus
- „Zeig mir die Haustür“ öffnet das Kamerafenster, auch mitten im Gespräch
- **Ratgeber-Modus**: Bei einem Problem („meine Tomaten wachsen nicht“) stellt Jarvis erst die richtigen Rückfragen, merkt sich die Antworten und rät dann
- **Chatseite mit Diktieren**: ein Text-Chat im Browser mit Projekten und Gesprächsverlauf. Nennst du ein anderes Projekt, schaut Jarvis dort nach; mit 🎤 diktierst du, dasselbe lokale Whisper schreibt den Text ins Eingabefeld (gesendet wird erst nach deiner Prüfung)
- **Tägliche Erinnerung mit Nachhaken**: eine Ansage zu einer festen Stunde, alle paar Minuten wiederholt, bis du sie per Sprache oder Knopf bestätigst (neutral im Streamer-Modus)
- **Das Ohr – Sprechererkennung**: ein kleiner lokaler Stimmabdruck (sherpa-onnx, WeSpeaker-Modell) vor Whisper. Jarvis weiß, wer spricht; Gäste und andere Hausbewohner bekommen nie die privaten Erinnerungen des Besitzers. Anlernen per Sprache („Lerne meine Stimme“), „Wer bin ich?“, „Vergiss meine Stimme“. Stimmabdrücke verlassen nie das Haus.
- Datum und Jahreszahlen wandelt die Zwischenstation nach festen Regeln in gesprochene Worte um, nicht das Sprachmodell

## Was noch holpert

- Das kleine lokale Sprachmodell versteht manchmal falsch, erfindet etwas oder antwortet zu lang
- Home Assistant überspringt im Gesprächsmodus feste Sätze – die Zwischenstation fängt das mit eigener Erkennung ab
- Die Qualität des Gedächtnisses hängt am Filter; manches Aufräumen geschieht noch von Hand
- Das kleine Modell gibt gespeicherte Tatsachen gut wieder, **kombiniert** sie aber noch schwach (seltsame Vorschläge)
- Eine erste Auswertung gibt es (siehe [evaluation/RESULTS.md](evaluation/RESULTS.md)), aber nur mit einem Nutzer und 34 Fragen

## Einrichtung (kurz)

1. `database/`: `proxy/.env.example` nach `.env` kopieren, Passwort setzen, `docker compose up -d`, `schema.sql` einspielen.
2. `proxy/`: Python 3.12+, `pip install psycopg requests python-dotenv urllib3`, `gedaechtnis_proxy.py` starten und die
   Ollama-Integration von Home Assistant auf die Zwischenstation statt direkt auf Ollama zeigen lassen.
3. `homeassistant/`: Bausteine in die eigene Konfiguration übernehmen, Entitäts-IDs anpassen und jedes `CHANGE-ME`
   durch einen eigenen langen Zufallswert ersetzen.
4. `windows/`: Adressen oben in den Skripten anpassen.

Die ausführliche Schritt-für-Schritt-Anleitung steht in [INSTALL.md](INSTALL.md).

## Mitmachen

Fragen, Ideen, Kritik: Bitte einfach ein Issue aufmachen. Besonders willkommen:
Gedächtnis-Aufbau (Verknüpfen, Vergessen, Widersprüche), Methoden zur Auswertung und bessere kleine deutsche Sprachmodelle.

## Danke

Home Assistant · Ollama · pgvector · Whisper · openWakeWord · SearXNG ·
[voice-satellite-card](https://github.com/jxlarrea/voice-satellite-card-integration) von jxlarrea · [Ring View](https://github.com/thomasgregg/ring-view) von thomasgregg ·
openwakeword-trainer von lgpearson1771 · pocket-tts-german-wyoming von marco-taylor ·
[chiabre](https://github.com/chiabre) (Luca Chiabrera) als Inspiration (ähnlicher Aufbau mit Proxmox / RTX 3060 / qwen3:4b im Home-Assistant-Forum) und für [wyoming-onnx-asr](https://github.com/chiabre/wyoming-onnx-asr) (MIT), in einer frühen Phase getestet ·
MUSAN-Korpus (CC BY 4.0) · und die Forschungsprojekte, die den Gedächtnis-Aufbau inspiriert haben: MemGPT/Letta, Mem0, Zep/Graphiti, A-MEM, HippoRAG.

## Lizenz

MIT, siehe `LICENSE`. Fremde Bausteine behalten ihre eigene Lizenz.
