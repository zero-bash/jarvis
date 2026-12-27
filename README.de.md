# JARVIS – ein lokaler Sprachassistent mit persönlichem Erfahrungsgedächtnis

> ⚠️ **Umzug von Claude Code auf Linux?** Erst [diese Warnung](docs/WARNUNG-claude-memory-linux.md) lesen: Beim Notizordner zählt Groß-/Kleinschreibung, sonst fehlen die Notizen still.
>
> ⚠️ **Weckwort:** Ruf ihn nicht „Jarvis“. Fang mit „Okay Nabu“ an, [warum](docs/WECKWORT.md).
>
> 📄 **Fallbericht:** [Wenn eine KI nicht merkt, dass ihr Gedächtnis fehlt](docs/BERICHT-gedaechtnis-fehlt-20261227.md)

**Menschen bewahren ihr Gedächtnis auf, um sich später an sich selbst zu erinnern.**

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

**Gebaut für Privathaushalte, nicht fürs Rechenzentrum.** Festes Entwicklungsziel: Spracherkennung, lokales Sprachmodell und Gedächtnis laufen zuverlässig auf **einer bezahlbaren Grafikkarte mit 12 GB** (Referenz: RTX 3060, unter Volllast gemessen: 10,3 von 12 GB). Für schwere Fachfragen schaltet ein **Mittler** auf Wunsch eine große KI dazu – nur die einzelne Frage geht hinaus, das Gedächtnis bleibt zu Hause. Statt teurerer Hardware gilt: erst messen, dann optimieren.

Die Forschungsfrage dahinter: *Kann eine KI mit einem strukturierten, persönlichen Erfahrungsgedächtnis nachweislich
bessere Entscheidungen treffen, wiederkehrende Fehler vermeiden und Zusammenhänge zuverlässiger erkennen?*
Ein einfacher Vergleich mit und ohne Gedächtnis ist geplant und wird hier veröffentlicht.

## Der Grundsatz

> Wer ein Buch verbrennt, nimmt den Toten die Stimme, den Lebenden die Wahl und den Kindern die Frage.

Bücher sind aufgeschriebene Gedanken, und ein gespeichertes Gedächtnis ist es auch. Wer fremde Erinnerungen löscht, löscht Vergangenheit, Gegenwart und Zukunft zugleich. Entscheidend ist deshalb nicht nur, dass es diese Daten gibt, sondern was mit ihnen geschieht:

- **Über das eigene Gedächtnis entscheidet jeder selbst:** was hineinkommt, was bleibt und was wieder geht.
- **Niemand löscht das Gedächtnis eines anderen,** kein Einzelner, kein Anbieter und keine Gesellschaft.
- **Nicht jeder darf hineinsehen.** Wer Zugriff bekommt, bestimmt der Mensch, dem es gehört.
- **Es ist ein Angebot, keine Pflicht.** Auch ein Gedanke, den man für sich behält, ist frei.

## Aufbau

```
 Mikrofon ──► Home-Assistant-Sprachkette ──► Gedächtnis-Zwischenstation ──► lokales Sprachmodell (Ollama)
 (Browser-Satellit,    Weckwort "Okay Nabu",       │   findet / speichert Erinnerungen
  später ESP32-Boxen)  Whisper, Sprachausgabe      ▼
                                              PostgreSQL + pgvector
```

| Ordner | Was drin ist |
|---|---|
| `proxy/` | `termine.py` – lokaler Kalender mit Erinnerungs-Ansage. `gedaechtnis_proxy.py` – sitzt zwischen Home Assistant und Ollama. Sucht passende Erinnerungen, lernt neue persönliche Tatsachen (mit strengem Filter), kümmert sich um den Gesprächsmodus, Musik- und Haustür-Wünsche und sucht bei Wissensfragen über SearXNG im Internet. `jarvis.py` – kleines Werkzeug zum Merken und Suchen von Erinnerungen. `taegliche_erinnerung.py` – optionale tägliche Erinnerung, die nachhakt, bis sie bestätigt ist. |
| `chat/` | Text-Chatseite mit Projekten, Verlauf, Blick in andere Projekte und lokalem Diktieren (siehe [chat/README.md](chat/README.md)). |
| `database/` | `docker-compose.yml` für PostgreSQL mit pgvector und `schema.sql` (nur der Aufbau, keine Daten). |
| `homeassistant/` | Bis zu drei Timer mit Namen und Ortswahl (`timer.yaml`), Spotify „Musik an“, Klingel-Ansage, Sprachbefehl „Zeig mir die Haustür“, Hilfsskripte für das Sprachmodell. |
| `windows/` | `klingel_waechter.ps1` – holt beim Klingeln das Kamerafenster nach vorn (fragt nur selbst nach, kein offener Port). `fertig_hook.ps1` – kleiner Ton-Hinweis. |
| `pruefung/` | `jarvis-check` – Morgencheck aller Bausteine mit ✅/❌, `jarvis-check-melden` – schickt die Kurzfassung zur Ansage an Home Assistant, `update-stand` – notiert täglich offene Updates (installiert nichts). |

## Was heute schon läuft

- Weckwort „Okay Nabu“ (empfohlen, [warum nicht „Jarvis“](docs/WECKWORT.md)), lokale Spracherkennung, natürliche lokale Stimme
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
- **Langzeitgedächtnis für eine fremde KI**: Ein kleines Programm ist das Bindeglied zwischen einer großen KI aus der Cloud und dem Gedächtnis zu Hause. Sie bekommt zu jeder Nachricht passende Erinnerungen dazu, nur lesend und in kleiner Menge. Eine Alternative für alle, die sich nicht allein auf das kleine lokale Modell verlassen wollen ([Bericht](docs/FREMD-KI.md))
- **Türwächter**: passt per Funk-Türkontakt auf einen Angehörigen auf. Nachts klingelt ein Haustelefon, am Tag kommt eine stille Nachricht, dazu Türprotokoll und tägliche Selbstprüfung. Ohne Kamera ([Bericht](docs/TUERWAECHTER.md))
- **Musik ohne Cloud in der Werkstatt**: Eine Bluetooth-Box am eigenen Server ersetzt den Echo. Schneller, ohne Befehlsgrenze und ohne Internet ([Bericht](docs/BLUETOOTH-BOX.md))
- **Neuladen statt Neustart** (`pruefung/ha-neuladen`) und **Satellit-Wächter** (`windows/klingel_waechter.ps1`)

Alle Änderungen mit Datum und Begründung: [CHANGELOG.md](CHANGELOG.md).

## Entwicklungsstand

| Baustein | Stand |
|---|---|
| Spracherkennung, Sprachausgabe | ✅ läuft stabil |
| Weckwort | ✅ „Okay Nabu“ läuft; ⚠️ eigenes Modell „Jarvis“ unzuverlässig, nicht empfohlen ([Erfahrungen](docs/WECKWORT.md)) |
| Gedächtnis (Merken, Suchen, Bestätigen, Abschalten) | ✅ läuft stabil |
| Kalender, Termine, Geburtstage, tägliche Erinnerung | ✅ läuft stabil |
| Musik (Spotify, Playlist per Name, Ducking, nächstes Lied) | ✅ läuft stabil |
| Türklingel und Kamerafenster | ✅ läuft stabil |
| Sprechererkennung (Ohr) | ✅ läuft, Schwellen werden noch justiert |
| Chatseite mit Diktieren | ✅ läuft stabil |
| Mittler zu einer großen KI, mit Ja/Nein-Knopf für Befehle | ✅ geprüft am 15.12.2026, Befehle dürfen bisher nur lesen |
| Zweite KI schlägt im Gedächtnis nach | ✅ läuft seit 19.12.2026, Nutzen noch nicht gemessen |
| Musik über Bluetooth-Box | ✅ läuft seit 19.12.2026, Langzeiterfahrung fehlt |
| Türwächter | ✅ läuft seit 19.12.2026, echter Nachtalarm mit der neuen Fassung steht noch aus |
| Rückblick und Sprach-Tagebuch | ✅ geprüft am 15.12.2026 |
| Traumphase mit Knöpfen für Widersprüche | ✅ läuft seit 15.12.2026, Erfahrung bisher aus einer Nacht |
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

**Seit 14.12.2026 mit dem größeren Modell qwen3:8b** (gleiche Karte, gleiche Zusatzprogramme):

| Was | Wert |
|---|---|
| Grafikspeicher gesamt | ca. 10,2 von 12 GB (qwen3:8b mit 16k Kontext ca. 7,4 GB, dazu bge-m3 und Whisper) |
| Antwortzeit | im Mittel gut 2 Sekunden, längere Erzählungen ca. 5 Sekunden |
| Grafikkarte beim Antworten | ca. 45 W, 40 bis 45 °C |

Spürbar flüssiger und genauer als das 4B-Modell. Wichtig: Alle Teile müssen **dasselbe Modell mit demselben Kontext** nutzen, sonst lädt Ollama die Modelle bei jeder Anfrage um (bei uns bis 14 Sekunden). Bei qwen3:8b `think: false` mitschicken. Mehr als 8B passt mit Whisper und Einbettung nicht in 12 GB.

### Hardware: Minimum und Komfort (Stand 15.12.2026)

| | Minimum | Komfort (so läuft es jetzt bei uns) |
|---|---|---|
| Grafikkarten | **eine** mit 12 GB (RTX 3060) | dazu eine **zweite mit mindestens 6 GB**, bei uns eine GTX 1060 6 GB (gebraucht etwa 30 bis 40 €) |
| Erste Karte | Sprachmodell qwen3:8b, Einbettung, Whisper | Sprachmodell qwen3:8b, Stimme Qwen3-TTS (11,4 von 12 GB belegt); die Einbettung läuft auf dem Prozessor |
| Zweite Karte | – | Whisper large-v3-turbo |
| Stimme | Pocket-TTS, braucht keine Grafikkarte | Qwen3-TTS, klingt natürlicher |
| Erster Ton der Stimme | 0,07 s | 0,24 s |
| Spracherkennung je Satz | 0,63 s (auf der RTX 3060) | 1,08 s (auf der GTX 1060) |

Die zweite Karte macht Jarvis also nicht schneller. Sie schafft Platz für die bessere Stimme.

**Stolperfallen beim Einbau der zweiten Karte unter Proxmox:**
- Eine neue Karte kann die PCI-Adressen der vorhandenen verschieben. Nach dem Umbau `hostpci` in der VM-Konfiguration prüfen.
- Liegt der zweite Steckplatz in derselben IOMMU-Gruppe wie Netzwerk und SATA, lässt sich die Karte nicht sauber an eine VM durchreichen. Bei uns läuft der Nvidia-Treiber deshalb auf dem Host, und ein LXC-Container nutzt die Karte.
- Mit Secure Boot muss der Schlüssel für das selbst gebaute Treibermodul einmal am Bildschirm des Servers bestätigt werden (MOK).

### Welche Grafikkarte? (Stand 14.12.2026)

Das Projekt soll mit einem **normalen Geldbeutel** funktionieren. Karten mit 24 GB oder mehr waren zu diesem Zeitpunkt für ein Heim-System unverhältnismäßig teuer und oft schlecht lieferbar. Wir empfehlen sie deshalb **nicht**. Preise für neue Karten nennen wir bewusst keine, weil sie sich ständig ändern.

**Getestet:** NVIDIA RTX 3060 mit 12 GB und GTX 1060 mit 6 GB als Zweitkarte, siehe oben.

**Nicht getestet, sollte aber laufen:**
- andere Karten mit **12 GB oder mehr** (z. B. RTX 2060 12 GB): qwen3:8b plus Spracherkennung
- Karten mit **8 GB**: qwen3:4b-instruct, eventuell mit kleinerer Whisper-Variante
- **AMD** (über ROCm oder Vulkan) und **Intel Arc** (über Vulkan), beide werden von Ollama unterstützt

**Und ohne Grafikkarte, mit viel Arbeitsspeicher?** Das Sprachmodell kann auch im Arbeitsspeicher auf dem Prozessor laufen. Für jedes Wort muss es aber einmal ganz durch den Speicher gelesen werden, und normaler Arbeitsspeicher ist dafür viel langsamer angebunden (bei uns DDR4 mit zwei Kanälen ca. 50 GB/s gegenüber ca. 360 GB/s bei der RTX 3060). Dazu kommt das Einlesen der Erinnerungen vor jeder Antwort. Aus etwa 2 Sekunden würde nach unserer Schätzung eine Minute oder mehr; gemessen haben wir das nicht. Mehr Arbeitsspeicher ist deshalb eine Ergänzung, kein Ersatz.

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

Die ausführliche Schritt-für-Schritt-Anleitung steht in [INSTALL.md](INSTALL.md). Erfahrungsberichte: [günstiger Küchen-Satellit mit dem Atom Echo](docs/anleitungen/atom-echo-kuechensatellit.md), [die Traumphase](docs/TRAUMPHASE.md), [eine zweite KI am selben Gedächtnis](docs/FREMD-KI.md), [der Türwächter](docs/TUERWAECHTER.md) und [Bluetooth-Box statt Echo](docs/BLUETOOTH-BOX.md). Wohin es gehen könnte: [vom Erfahrungsgedächtnis zum Lebensassistenten](docs/LEBENSASSISTENT.md) (Konzept).

## Wer das baut

**Idee und Leitung: Zero. Gebaut zusammen mit Claude, einer KI von Anthropic.**

Zero gibt die Richtung vor, prüft im Alltag und trifft jede Entscheidung. Claude setzt um: Code, Tests, Fehlersuche und diese Beschreibung.
Wir schreiben das bewusst hin, weil es mehr ist als „mit KI gemacht“: Viele Lösungen sind im Gespräch zwischen beiden entstanden.
Wie diese Zusammenarbeit praktisch funktioniert und wie man sie nachbauen kann: [Arbeitsweise zwischen Mensch und KI](docs/ARBEITSWEISE.md).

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
