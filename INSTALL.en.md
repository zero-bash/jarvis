# Setting up JARVIS – step by step

*Deutsche Version: [INSTALL.md](INSTALL.md)*

This guide is for people with basic knowledge of Proxmox (or another Linux machine), Home Assistant and Ollama.
It describes the setup as it runs in our home. All addresses are examples:

| Role | Example address | What runs there |
|---|---|---|
| Home Assistant | `192.168.1.10` | Voice pipeline (Assist), satellites, automations |
| AI machine (with GPU) | `192.168.1.20` | Ollama, Whisper, text-to-speech, the "ear" |
| SearXNG | `192.168.1.30` | Web search without an account and without tracking |
| Memory server | `192.168.1.40` | PostgreSQL + pgvector, memory proxy, calendar |

A single machine works too; then all addresses are the same.

> **Principle:** everything stays on your own network. No part needs a cloud account. Voice prints and memories
> never leave the house.

Note: JARVIS currently speaks German. Prompts, fixed phrases and the calendar parser are German; other languages need
adjustments in the proxy.

---

## 1. Requirements

- Home Assistant 2025.x or newer (we run HAOS as a VM on Proxmox)
- A machine with an NVIDIA GPU; 8 GB VRAM is enough (we use an RTX 3060 12 GB)
- A small Linux server or VM (Debian 12/13) for database and proxy, 2 cores, 4 GB RAM
- Python 3.12 or newer, Docker with Compose
- Optional: SearXNG for knowledge questions

## 2. Language model and embeddings (AI machine)

```bash
curl -fsSL https://ollama.com/install.sh | sh
ollama pull qwen3:4b-instruct
ollama pull bge-m3
```

Ollama must be reachable on the network (`OLLAMA_HOST=0.0.0.0` in its systemd unit). Allow port 11434 in the firewall
for the memory server only.

## 3. Database (memory server)

```bash
git clone <this repository> jarvis && cd jarvis
cp proxy/.env.example database/.env      # set POSTGRES_PASSWORD to a long random value
cd database && docker compose up -d
docker exec -i jarvis-postgres psql -U jarvis -d jarvis < schema.sql
docker exec -i jarvis-postgres psql -U jarvis -d jarvis < ergaenzung.sql
```

The database listens on `127.0.0.1` only. `termine.py` creates the calendar table itself on first start.

## 4. Memory proxy (memory server)

```bash
cd ~/jarvis/proxy
cp .env.example .env                      # fill in addresses, password and webhook values
python3 -m venv venv
venv/bin/pip install psycopg[binary] requests python-dotenv urllib3
venv/bin/python gedaechtnis_proxy.py      # foreground test; listens on port 11435
```

For permanent operation create a systemd unit (example):

```ini
[Unit]
Description=JARVIS memory proxy
After=network-online.target docker.service

[Service]
User=jarvis
WorkingDirectory=/home/jarvis/jarvis/proxy
ExecStart=/home/jarvis/jarvis/proxy/venv/bin/python gedaechtnis_proxy.py
Restart=on-failure

[Install]
WantedBy=multi-user.target
```

The proxy only accepts requests from `127.0.0.1` and from Home Assistant (`HA_IP`). If Home Assistant runs on HTTPS
with your own certificate authority, put its certificate as `heimnetz-ca.pem` next to `termine.py` or set
`HEIMNETZ_CA`. Certificate verification is never switched off.

Store and find a first memory by hand:

```bash
venv/bin/python jarvis.py merken "My favourite food is lentil soup."
venv/bin/python jarvis.py suchen "What do I like to eat?"
```

## 5. Connect Home Assistant to the proxy

1. Add the **Ollama** integration, but enter the proxy as the address: `http://192.168.1.40:11435`.
2. Choose the model `qwen3:4b-instruct` and enable "control Home Assistant".
3. Set this Ollama agent as the conversation agent of your voice pipeline (Settings → Voice assistants).

From now on every question passes through the proxy: it attaches matching memories, detects conversation mode,
calendar, music and doorbell requests, and asks SearXNG for knowledge questions.

## 6. Speech recognition, text-to-speech and wake word (AI machine)

- **Whisper**: `wyoming-faster-whisper` on the GPU (`--device cuda`), model `large-v3-turbo`, language `de`.
  Tip: `--initial-prompt "Jarvis, place names, room names"` helps Whisper with your own words.
  If the ear runs (step 7), Whisper listens locally only, e.g. `--uri tcp://127.0.0.1:10302`.
- **Text-to-speech**: `pocket-tts-german-wyoming` (natural voice) or Piper.
- **Wake word**: start with the ready-made "Okay Nabu" that comes with Home Assistant. Try a custom openWakeWord model "Jarvis" (trained with `openwakeword-trainer`) only later, with the microphone and in the room where it will run. Why: [wake word experience](docs/WECKWORT.md#the-wake-word-start-with-okay-nabu-not-jarvis).
- **Satellite on the PC**: the browser card `voice-satellite-card` (HACS) on a dashboard. For announcements and
  reminders Home Assistant needs the satellite as an `assist_satellite.*` entity.
  We use the card with two small changes of our own: a randomly chosen greeting after the wake word, and a microphone
  wait time based on the actual length of the reply instead of a fixed value. The modified file is deliberately not part
  of this repository: the original
  ([jxlarrea/voice-satellite-card-integration](https://github.com/jxlarrea/voice-satellite-card-integration)) is licensed
  under AGPL-3.0. To reproduce the changes, apply them to the original and follow its license.

Add all three services through the Wyoming integration in Home Assistant and select them in the voice pipeline.

## 7. The ear – speaker recognition (optional, recommended)

```bash
python3 -m venv /opt/ohr && /opt/ohr/bin/pip install sherpa-onnx numpy wyoming
mkdir -p /opt/ohr/modell
# Put the WeSpeaker model from the sherpa-onnx releases (speaker-recongition-models) into /opt/ohr/modell:
#   wespeaker_en_voxceleb_resnet34.onnx
cp ohr/ohr.py /opt/ohr/ && cp ohr/ohr.service /etc/systemd/system/
systemctl daemon-reload && systemctl enable --now ohr
```

In Home Assistant use the ear (port 10300) as speech-to-text instead of Whisper. Enrol by voice:
"Jarvis, lerne meine Stimme" ("learn my voice"). Guests never get the owner's private memories.

## 8. Home Assistant building blocks

In the folder `homeassistant/`:

| File | Where | What for |
|---|---|---|
| `jarvis_packages.yaml` | `packages/` | "Music on", doorbell announcement, "show me the front door" |
| `timer.yaml` | `packages/` | Up to three named timers, in minutes or hours, announced in the chosen room |
| `scripts.yaml` | into your `scripts.yaml` | Web search and weather as tools for the language model |
| `jarvis_kalender.yaml` | `packages/` | Calendar: forwarding to the proxy and reminder announcement on the PC |
| `kalender_scripts.yaml` | into your `scripts.yaml` | Tools "add appointment", "list appointments", "cancel appointment" |
| `zeitschaltuhr_wiederholung.yaml` | example | Timer switch for cloud plugs with an offset and up to 4 retries |

Enable packages (`homeassistant: packages: !include_dir_named packages`), adapt the entity IDs and replace every
`CHANGE-ME` with your own long random value. Then restart Home Assistant and expose the scripts under
Settings → Voice assistants → Expose, otherwise the language model cannot see the tools.

Webhooks use `local_only: true`, so they are reachable from your own network only.

## 9. Morning check (optional)

In the folder `pruefung/`:

- `jarvis-check` checks all parts (VMs, network, AI machine, memory server, Home Assistant, backup, updates) and
  prints a list with ✅ and ❌.
- `jarvis-check-melden` sends a summary to a Home Assistant webhook so Jarvis can announce it.
- `update-stand` refreshes the package lists once a day and records pending updates. It installs nothing.

The scripts are tailored to our setup; adapt addresses, VM numbers and entities at the top.
A systemd timer every 15 minutes for `jarvis-check-melden` and a daily one for `update-stand` are enough.

## 10. Windows helpers (optional)

`windows/klingel_waechter.ps1` brings the camera window to the front when the doorbell rings. It polls Home Assistant
itself; no port is opened on the PC. Adapt the addresses at the top and start it via Task Scheduler at logon.

## 11. First test

1. "Jarvis, merk dir: Mein Auto ist blau." (remember: my car is blue) → Jarvis confirms.
2. "Jarvis, welche Farbe hat mein Auto?" (what colour is my car?) → "Blau."
3. "Jarvis, trag mir morgen um 9 Uhr einen Anruf bei der Bank ein." (add a call to the bank tomorrow at 9) → entry with reminder.
4. "Jarvis, was steht diese Woche an?" (what's on this week?) → Jarvis reads out the calendar.

If something does not work: `journalctl -u jarvis-gedaechtnis -f` on the memory server shows every request, the
memories found and what happens with calendar and speaker recognition.

## Security

- Never publish `.env` or the certificate of your own CA (`.gitignore` excludes `.env`).
- Do not expose Ollama, the database or the proxy to the internet. Use a VPN such as WireGuard for remote access.
- Memories are switched off instead of deleted. If you really want to delete, do it deliberately in the database.
