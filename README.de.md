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

- **Musik per Name**: „Spiel meine Playlist Crossover“ sucht die Playlist in den eigenen Spotify-Listen; „nächstes Lied“, „weiter“, „zurück“ auch mitten im Gespräch; Musik wird beim Zuhören automatisch leiser
- **Datum, Termine, Geburtstage**: Fragen dazu gehen zuerst ins eigene Gedächtnis und in den Kalender, nie zuerst ins Internet; unbekannte Daten werden ehrlich erfragt statt erfunden
- **Sport und Nachrichten**: aktuelle Internetsuche (nur frische Treffer), mit Flunker-Sperre: „Dazu finde ich nichts Gesichertes“, wenn die Treffer es nicht belegen
- **Neuladen statt Neustart** (`pruefung/ha-neuladen`) und **Satellit-Wächter** (`windows/klingel_waechter.ps1`)

Alle Änderungen mit Datum und Begründung: [CHANGELOG.md](CHANGELOG.md).

## Entwicklungsstand

| Baustein | Stand |
|---|---|
| Wachwort, Spracherkennung, Sprachausgabe | ✅ läuft stabil |
| Gedächtnis (Merken, Suchen, Bestätigen, Abschalten) | ✅ läuft stabil |
| Kalender, Termine, Geburtstage, tägliche Erinnerung | ✅ läuft stabil |
| Musik (Spotify, Playlist per Name, Ducking, nächstes Lied) | ✅ läuft stabil |
| Türklingel und Kamerafenster | ✅ läuft stabil |
| Sprechererkennung (Ohr) | ✅ läuft, Schwellen werden noch justiert |
| Chatseite mit Diktieren | ✅ läuft stabil |
| Gehirn-Anzeige (Erinnerungen als Punktwolke) | 🛠️ in Arbeit |
| Sport-/Nachrichtensuche mit Flunker-Sperre | 🛠️ in Arbeit (das kleine Modell bringt Ergebnisse noch durcheinander) |
| Browser-Satellit (Voice Satellite) | 🛠️ läuft, springt gelegentlich auf eine andere Seite – Wächter fängt das ab |
| ESP32-Lautsprecherboxen im Haus | 📋 geplant |
| Vergleichstest mit und ohne Gedächtnis (größer) | 📋 geplant |

## Getestet auf

So läuft es **bei uns**. Kleinere oder größere Systeme haben wir nicht getestet.

| Teil | Ausstattung |
|---|---|
| Host | Proxmox VE, AMD Ryzen 7 5800X (8 Kerne / 16 Threads), 64 GB RAM, Mainboard ASUS PRIME B550-PLUS |
| Grafikkarte | NVIDIA GeForce RTX 3060, 12 GB, per Durchreichung an die KI-VM |
| Platten | 1 TB NVMe (WD Blue SN580) für die VMs, 1,8 TB HDD |
| VM Home Assistant | 2 Kerne, 6 GB RAM |
| VM KI (Ollama, Whisper, Ohr) | 4 Kerne, 32 GB RAM, RTX 3060 |
| VM Gedächtnis-Server (Proxy, PostgreSQL, Chatseite) | 2 Kerne, 4 GB RAM |
| Satellit | Windows-PC mit Browserfenster (Voice Satellite) |

**Gemessener Bedarf** (nur abgelesen, ohne zusätzliche Last, 12.12.2026):

| Was | Wert |
|---|---|
| Grafikspeicher gesamt | ca. 8 von 12 GB |
| – Sprachmodell qwen3:4b-instruct (Kontext 16k) | ca. 5,0 GB |
| – Einbettungsmodell bge-m3 | ca. 0,8 GB |
| – Whisper large-v3-turbo | ca. 2,2 GB |
| RAM KI-VM | ca. 10,5 von 32 GB belegt |
| RAM Gedächtnis-Server | ca. 2,2 von 4 GB belegt |
| CPU im Leerlauf | Host-Last ca. 0,35, VMs ca. 0,05 (Lastdurchschnitt) |
| CPU bei einer Anfrage | noch nicht gemessen (die Arbeit macht fast ganz die Grafikkarte) |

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
