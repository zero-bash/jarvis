# JARVIS einrichten – Schritt für Schritt

*English version: [INSTALL.en.md](INSTALL.en.md)*

Diese Anleitung richtet sich an Leute, die Proxmox (oder einen anderen Linux-Rechner), Home Assistant und Ollama
grundsätzlich kennen. Sie beschreibt den Aufbau, wie er bei uns zu Hause läuft. Alle Adressen sind Beispiele:

| Rolle | Beispieladresse | Was dort läuft |
|---|---|---|
| Home Assistant | `192.168.1.10` | Sprachkette (Assist), Satelliten, Automationen |
| KI-Rechner (mit Grafikkarte) | `192.168.1.20` | Ollama, Whisper, Sprachausgabe, „Ohr“ |
| SearXNG | `192.168.1.30` | Internetsuche ohne Konto und ohne Tracking |
| Gedächtnis-Server | `192.168.1.40` | PostgreSQL + pgvector, Gedächtnis-Proxy, Kalender |

Ein einzelner Rechner geht auch; dann sind alle Adressen gleich.

> **Grundsatz:** Alles bleibt im eigenen Netz. Kein Teil braucht ein Cloud-Konto. Die Stimmabdrücke und das Gedächtnis
> verlassen das Haus nie.

---

## 1. Voraussetzungen

- Home Assistant 2025.x oder neuer (wir nutzen HAOS als VM unter Proxmox)
- Ein Rechner mit NVIDIA-Grafikkarte, 8 GB Grafikspeicher reichen (bei uns RTX 3060 12 GB)
- Ein kleiner Linux-Server oder eine VM (Debian 12/13) für Datenbank und Proxy, 2 Kerne, 4 GB RAM
- Python 3.12 oder neuer, Docker mit Compose
- Optional: SearXNG für Wissensfragen

## 2. Sprachmodell und Einbettungen (KI-Rechner)

```bash
curl -fsSL https://ollama.com/install.sh | sh
ollama pull qwen3:4b-instruct
ollama pull bge-m3
```

Ollama muss im Netz erreichbar sein (`OLLAMA_HOST=0.0.0.0` in der systemd-Einheit). Erlaube den Port 11434 in der
Firewall nur für den Gedächtnis-Server.

## 3. Datenbank (Gedächtnis-Server)

```bash
git clone <dieses Repository> jarvis && cd jarvis
cp proxy/.env.example database/.env      # POSTGRES_PASSWORD setzen: langer Zufallswert
cd database && docker compose up -d
docker exec -i jarvis-postgres psql -U jarvis -d jarvis < schema.sql
docker exec -i jarvis-postgres psql -U jarvis -d jarvis < ergaenzung.sql
```

Die Datenbank lauscht nur auf `127.0.0.1`. Die Kalender-Tabelle legt `termine.py` beim ersten Start selbst an.

## 4. Gedächtnis-Proxy (Gedächtnis-Server)

```bash
cd ~/jarvis/proxy
cp .env.example .env                      # Adressen, Passwort und Webhook-Werte eintragen
python3 -m venv venv
venv/bin/pip install psycopg[binary] requests python-dotenv urllib3
venv/bin/python gedaechtnis_proxy.py      # Test im Vordergrund; lauscht auf Port 11435
```

Für den Dauerbetrieb eine systemd-Einheit anlegen (Beispiel):

```ini
[Unit]
Description=JARVIS Gedaechtnis-Proxy
After=network-online.target docker.service

[Service]
User=jarvis
WorkingDirectory=/home/jarvis/jarvis/proxy
ExecStart=/home/jarvis/jarvis/proxy/venv/bin/python gedaechtnis_proxy.py
Restart=on-failure

[Install]
WantedBy=multi-user.target
```

Der Proxy nimmt Anfragen nur von `127.0.0.1` und von Home Assistant (`HA_IP`) an. Läuft Home Assistant per HTTPS mit
einer eigenen Zertifizierungsstelle, lege deren Zertifikat als `heimnetz-ca.pem` neben `termine.py` oder setze
`HEIMNETZ_CA`. Die Prüfung des Zertifikats wird nie abgeschaltet.

Erste Erinnerung von Hand anlegen und wiederfinden:

```bash
venv/bin/python jarvis.py merken "Mein Lieblingsessen ist Linsensuppe."
venv/bin/python jarvis.py suchen "Was esse ich gern?"
```

## 5. Home Assistant mit dem Proxy verbinden

1. Integration **Ollama** hinzufügen, als Adresse aber den Proxy angeben: `http://192.168.1.40:11435`.
2. Modell `qwen3:4b-instruct` wählen, „Home Assistant steuern“ einschalten.
3. Diesen Ollama-Agenten in der Sprachkette (Einstellungen → Sprachassistenten) als Gesprächsagenten setzen.

Ab jetzt läuft jede Frage durch den Proxy: Er hängt passende Erinnerungen an, erkennt Gesprächsmodus, Kalender,
Musik- und Haustür-Wünsche und fragt bei Wissensfragen SearXNG.

## 6. Spracherkennung, Sprachausgabe und Wachwort (KI-Rechner)

- **Whisper**: `wyoming-faster-whisper` mit GPU (`--device cuda`), Modell `large-v3-turbo`, Sprache `de`. Tipp: Mit `--initial-prompt "Jarvis, Ortsnamen, Raumnamen"` erkennt Whisper eigene Wörter besser.
  Läuft das Ohr (Schritt 7), lauscht Whisper nur lokal, z. B. `--uri tcp://127.0.0.1:10302`.
- **Sprachausgabe**: `pocket-tts-german-wyoming` (natürliche Stimme) oder Piper.
- **Weckwort**: mit dem fertigen „Okay Nabu“ anfangen, das bei Home Assistant dabei ist. Ein eigenes openWakeWord-Modell „Jarvis“ (trainiert mit `openwakeword-trainer`) erst später als Versuch, mit dem Mikrofon und in dem Raum, in dem es laufen soll. Warum: [Weckwort-Erfahrungen](docs/WECKWORT.md).
- **Satellit am PC**: die Browser-Karte `voice-satellite-card` (HACS) auf einem Dashboard. Für Ansagen und Erinnerungen
  braucht Home Assistant den Satelliten als `assist_satellite.*`-Entität.
  Wir nutzen die Karte mit zwei kleinen eigenen Änderungen: eine zufällig gewählte Begrüßung nach dem Wachwort und eine
  Mikrofon-Wartezeit, die sich nach der tatsächlichen Länge der Antwort richtet statt nach einem festen Wert. Die geänderte
  Datei liegt bewusst nicht in diesem Repository: Das Original
  ([jxlarrea/voice-satellite-card-integration](https://github.com/jxlarrea/voice-satellite-card-integration)) steht unter
  AGPL-3.0. Wer die Änderungen nachbauen will, setzt sie im Original um und beachtet dessen Lizenz.

Alle drei Dienste über die Wyoming-Integration in Home Assistant einbinden und in der Sprachkette auswählen.

## 7. Das Ohr – Sprechererkennung (optional, empfohlen)

```bash
python3 -m venv /opt/ohr && /opt/ohr/bin/pip install sherpa-onnx numpy wyoming
mkdir -p /opt/ohr/modell
# WeSpeaker-Modell aus den sherpa-onnx-Releases (speaker-recongition-models) nach /opt/ohr/modell legen:
#   wespeaker_en_voxceleb_resnet34.onnx
cp ohr/ohr.py /opt/ohr/ && cp ohr/ohr.service /etc/systemd/system/
systemctl daemon-reload && systemctl enable --now ohr
```

In Home Assistant als Spracherkennung dann das Ohr (Port 10300) statt Whisper eintragen. Anlernen per Sprache:
„Jarvis, lerne meine Stimme“. Gäste bekommen nie die privaten Erinnerungen des Besitzers.

## 8. Home-Assistant-Bausteine

Im Ordner `homeassistant/`:

| Datei | Wohin | Wofür |
|---|---|---|
| `jarvis_packages.yaml` | `packages/` | „Musik an“, Klingel-Ansage, „Zeig mir die Haustür“ |
| `timer.yaml` | `packages/` | Bis zu drei Timer mit Namen, in Minuten oder Stunden, Ansage im gewählten Raum |
| `scripts.yaml` | in die eigene `scripts.yaml` | Internetsuche und Wetter als Werkzeuge fürs Sprachmodell |
| `jarvis_kalender.yaml` | `packages/` | Kalender: Weiterleitung an den Proxy und Erinnerungs-Ansage am PC |
| `kalender_scripts.yaml` | in die eigene `scripts.yaml` | Werkzeuge „Termin eintragen“, „Termine abfragen“, „Termin absagen“ |
| `zeitschaltuhr_wiederholung.yaml` | Beispiel | Zeitschaltuhr für Cloud-Steckdosen mit Versatz und bis zu 4 Versuchen |

Pakete einschalten (`homeassistant: packages: !include_dir_named packages`), Entitäts-IDs anpassen und jedes
`CHANGE-ME` durch einen eigenen langen Zufallswert ersetzen. Danach Home Assistant neu starten und die Skripte unter
Einstellungen → Sprachassistenten → Freigeben für Assist freigeben, sonst sieht das Sprachmodell die Werkzeuge nicht.

Webhooks stehen auf `local_only: true` und sind damit nur aus dem eigenen Netz erreichbar.

## 9. Morgencheck (optional)

Im Ordner `pruefung/`:

- `jarvis-check` prüft alle Bausteine (VMs, Netz, KI-Rechner, Gedächtnis-Server, Home Assistant, Sicherung, Updates)
  und gibt eine Liste mit ✅ und ❌ aus.
- `jarvis-check-melden` schickt eine Kurzfassung an einen Home-Assistant-Webhook, damit Jarvis sie ansagen kann.
- `update-stand` holt einmal täglich die Paketlisten und notiert offene Updates. Installiert wird nichts.

Die Skripte sind auf unseren Aufbau zugeschnitten; Adressen, VM-Nummern und Entitäten oben anpassen.
Ein systemd-Timer alle 15 Minuten für `jarvis-check-melden` und einer täglich für `update-stand` genügen.

## 10. Windows-Helfer (optional)

`windows/klingel_waechter.ps1` holt beim Klingeln das Kamerafenster nach vorn. Er fragt selbst bei Home Assistant nach;
am PC wird kein Port geöffnet. Adressen oben im Skript anpassen und per Aufgabenplanung bei der Anmeldung starten.

## 11. Erster Test

1. „Jarvis, merk dir: Mein Auto ist blau.“ → Jarvis bestätigt.
2. „Jarvis, welche Farbe hat mein Auto?“ → „Blau.“
3. „Jarvis, trag mir morgen um 9 Uhr einen Anruf bei der Bank ein.“ → Eintrag mit Erinnerung.
4. „Jarvis, was steht diese Woche an?“ → Jarvis liest den Kalender vor.

Läuft etwas nicht: `journalctl -u jarvis-gedaechtnis -f` auf dem Gedächtnis-Server zeigt jede Anfrage, die gefundenen
Erinnerungen und was mit Kalender und Sprechererkennung passiert.

## Sicherheit

- `.env` und das Zertifikat der eigenen CA nie veröffentlichen (`.gitignore` schließt `.env` aus).
- Ollama, Datenbank und Proxy nicht ins Internet stellen. Für Zugriff von unterwegs ein VPN wie WireGuard nutzen.
- Erinnerungen werden abgeschaltet statt gelöscht. Wer wirklich löschen will, macht das bewusst in der Datenbank.
