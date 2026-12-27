# JARVIS – a local voice assistant with a personal experience memory

> ⚠️ **Moving Claude Code to Linux?** Read [this warning](docs/WARNUNG-claude-memory-linux.md) first: the memory folder name is case-sensitive, notes can silently stop loading.
>
> ⚠️ **Wake word:** don't call it "Jarvis". Start with "Okay Nabu", [here's why](docs/WECKWORT.md#the-wake-word-start-with-okay-nabu-not-jarvis).
>
> 📄 **Case report (German):** [when an AI does not notice that its memory is missing](docs/BERICHT-gedaechtnis-fehlt-20261227.md)

**People preserve their memory so that they can later remember themselves.**

> **Status: work in progress.** This is a home project that runs every day, but it is young and still has rough edges.
> We publish it early to exchange ideas, learn from others and help people who are stuck at the same places.

*Deutsche Fassung: [README.de.md](README.de.md)*

## The idea

Today's AI assistants know a lot about the world, but very little about *you*. Things you explained yesterday,
corrections you made, decisions and their outcomes are forgotten. JARVIS tries a different approach:

- a **local, persistent experience memory** that belongs to the user (PostgreSQL + pgvector),
- memories are typed (**fact, assumption, conclusion, mistake/rule**) and linked, corrections are kept,
- entries are **switched off, not deleted**, so the history stays traceable,
- the assistant is meant as an **extension of the human – a "third arm"**, not a digital person.

**Built for households, not data centres.** A fixed design goal: speech recognition, the local language model and the memory run reliably on **one affordable 12 GB graphics card** (reference: RTX 3060, measured under full load: 10.3 of 12 GB). For hard technical questions an optional **mediator** can call a large AI – only the single question leaves the house, the memory stays at home. Instead of buying bigger hardware: measure first, then optimise.

The research question behind it: *Does a structured, personal experience memory measurably help an AI make better
decisions, avoid repeated mistakes and recognise connections more reliably?* A simple with/without-memory comparison
is planned and will be published here.

## The principle

> Whoever burns a book takes the voice from the dead, the choice from the living and the question from the children.

Books are thoughts written down, and so is a stored memory. Whoever deletes another person's memories erases past, present and future at once. So what matters is not only that this data exists, but what is done with it:

- **Everyone decides about their own memory:** what goes in, what stays and what is removed.
- **Nobody deletes another person's memory,** no individual, no provider and no society.
- **Not everyone may look inside.** Access is decided by the person it belongs to.
- **It is an offer, not a duty.** A thought you keep to yourself is free, too.

## Architecture

```
 microphone ──► Home Assistant voice pipeline ──► memory proxy ──► local LLM (Ollama)
 (browser satellite,        wake word "Okay Nabu",     │   finds / stores memories
  later ESP32 boxes)        Whisper, TTS               ▼
                                                  PostgreSQL + pgvector
```

| Folder | What it is |
|---|---|
| `proxy/` | `termine.py` – local calendar with spoken reminders. `gedaechtnis_proxy.py` – sits between Home Assistant and Ollama. Retrieves fitting memories, learns new personal facts (with a strict filter), handles conversation mode, music and front-door requests, internet search fallback via SearXNG. `jarvis.py` – small CLI to add/search memories. `taegliche_erinnerung.py` – optional daily reminder that keeps nudging until confirmed. |
| `chat/` | Text chat page with projects, history, cross-project lookup and local dictation (see [chat/README.md](chat/README.md), German). |
| `database/` | `docker-compose.yml` for PostgreSQL with pgvector and `schema.sql` (structure only, no data). |
| `homeassistant/` | Up to three named timers with room choice (`timer.yaml`), Spotify "music on", doorbell announcement, "show me the front door" voice command, helper scripts for the LLM. |
| `ohr/` | The "ear": `ohr.py` sits in front of Whisper (Wyoming protocol), computes a voice fingerprint per utterance and reports it to the proxy. `ohr.service` is an example unit. |
| `evaluation/` | With/without-memory comparison test: `vergleichstest.py` asks the same questions twice (same model, same rules, only the memories differ), `bewertungsseite.py` builds a blind A/B rating page. Your own questions stay private; `fragen.beispiel.json` shows the format. |
| `windows/` | `klingel_waechter.ps1` – opens the doorbell camera window in the foreground when someone rings (outbound polling only, no open port). `fertig_hook.ps1` – small sound hook. |
| `pruefung/` | `jarvis-check` – morning check of all parts with ✅/❌, `jarvis-check-melden` – sends the summary to Home Assistant for an announcement, `update-stand` – records pending updates daily (installs nothing). |

Language of code comments and prompts: German (it is a German-speaking household). Contributions in English are welcome.

## What works today

- Wake word "Okay Nabu" (recommended, [why not "Jarvis"](docs/WECKWORT.md#the-wake-word-start-with-okay-nabu-not-jarvis)), local speech recognition, natural local voice
- Personal memory: remembers facts, uses them only when relevant, daily review, voice confirmation of facts
- Kitchen timer ("Timer 10 Minuten in der Küche") with announcement on the PC or a chosen room speaker
- "Musik an" – resumes the last Spotify playlist
- Doorbell (Ring): spoken announcement on the PC, live camera window pops up, two-way talk from the PC
- "Zeig mir die Haustür" opens the camera window, also in the middle of a conversation
- **Chat page with dictation**: a text chat in the browser with projects and conversation history. Mention another project and Jarvis looks into it; click 🎤 to dictate, the same local Whisper writes the text into the input box (nothing is sent before you check it)
- **Daily reminder with nudging**: a spoken reminder at a fixed hour, repeated every few minutes until you confirm it by voice or button (neutral in streamer mode)
- **Advisor mode**: for a problem ("my tomatoes don't grow") Jarvis first asks the right follow-up questions, remembers the answers and only then gives advice
- **The ear – speaker recognition**: a small local voice fingerprint (sherpa-onnx, WeSpeaker model) in front of Whisper. Jarvis knows who is speaking; guests and other household members never get the owner's private memories. Training by voice ("Lerne meine Stimme"), "Wer bin ich?", "Vergiss meine Stimme". Voice fingerprints never leave the house.
- Dates and years are converted to spoken words by fixed rules (not by the LLM), so the voice reads them correctly

- **Music by name**: "Spiel meine Playlist Crossover" finds the playlist among your own Spotify lists; "nächstes Lied", "weiter", "zurück" also mid-conversation; music ducks automatically while Jarvis listens
- **Dates, appointments, birthdays**: such questions go to the personal memory and the calendar first, never to the internet first; unknown dates are asked for honestly instead of invented
- **Sports and news**: fresh web search (recent hits only) with a no-fabrication guard: "Dazu finde ich nichts Gesichertes" when the hits don't back an answer
- **Long-term memory for an external AI**: a small program links a large cloud AI to the memory at home. It automatically gets matching memories with every message, read-only and in small portions. An alternative for anyone who does not want to rely on the small local model alone ([report, German](docs/FREMD-KI.md))
- **Door guard**: watches over a relative with a wireless door contact. At night a house phone rings, during the day a silent message is sent, plus a door log and a daily self-check. No camera ([report, German](docs/TUERWAECHTER.md))
- **Cloud-free music in the workshop**: a Bluetooth speaker driven by the home server replaces the Echo. Faster, no command limit, no internet needed ([report, German](docs/BLUETOOTH-BOX.md))
- **Reload instead of restart** (`pruefung/ha-neuladen`) and a **satellite watchdog** (`windows/klingel_waechter.ps1`)

All changes with date and reason: [CHANGELOG.md](CHANGELOG.md) (German).

## Development status

| Part | Status |
|---|---|
| Speech recognition, voice | ✅ stable |
| Wake word | ✅ "Okay Nabu" works; ⚠️ own model "Jarvis" unreliable, not recommended ([experience](docs/WECKWORT.md#the-wake-word-start-with-okay-nabu-not-jarvis)) |
| Memory (remember, search, confirm, deactivate) | ✅ stable |
| Calendar, appointments, birthdays, daily reminder | ✅ stable |
| Music (Spotify, playlist by name, ducking, next track) | ✅ stable |
| Doorbell and camera window | ✅ stable |
| Speaker recognition (the ear) | ✅ running, thresholds still being tuned |
| Chat page with dictation | ✅ stable |
| Broker to a large AI, with a yes/no button for commands | ✅ checked on 2026-12-15, commands are read-only so far |
| Second AI looks things up in the memory | ✅ running since 2026-12-19, benefit not yet measured |
| Music via Bluetooth speaker | ✅ running since 2026-12-19, no long-term experience yet |
| Door guard | ✅ running since 2026-12-19, no real night alarm with the new version yet |
| Look-back and voice diary | ✅ checked on 2026-12-15 |
| Dream phase with buttons for contradictions | ✅ running since 2026-12-15, only one night of experience so far |
| Brain view (memories as a point cloud) | 🛠️ in progress |
| Sports/news search with no-fabrication guard | 🛠️ in progress (the small model still mixes up results) |
| Browser satellite (Voice Satellite) | 🛠️ running, occasionally jumps to another page – the watchdog catches it |
| ESP32 speaker boxes around the house | 📋 planned |
| Larger comparison test with and without memory | 📋 planned |

## Tested on

This is how it runs **for us**. Smaller or larger systems have not been tested.

| Part | Hardware |
|---|---|
| Host | Proxmox VE, AMD Ryzen 7 5800X (8 cores / 16 threads), 64 GB RAM, ASUS PRIME B550-PLUS |
| GPU | NVIDIA GeForce RTX 3060 12 GB, passed through to the AI VM |
| Disks | 1 TB NVMe (WD Blue SN580) for the VMs, 1.8 TB HDD |
| VM Home Assistant | 2 cores, 6 GB RAM |
| VM AI (Ollama, Whisper, ear) | 4 cores, 32 GB RAM, RTX 3060 |
| VM memory server (proxy, PostgreSQL, chat page) | 2 cores, 4 GB RAM |
| Satellite | Windows PC with a browser window (Voice Satellite) |

**Measured usage** (read only, no extra load, 2026-12-12):

| What | Value |
|---|---|
| GPU memory total | about 8 of 12 GB |
| – LLM qwen3:4b-instruct (16k context) | about 5.0 GB |
| – embedding model bge-m3 | about 0.8 GB |
| – Whisper large-v3-turbo | about 2.2 GB |
| RAM AI VM | about 10.5 of 32 GB used |
| RAM memory server | about 2.2 of 4 GB used |
| CPU idle | host load about 0.35, VMs about 0.05 (load average) |
| CPU per request | not measured yet (the GPU does almost all the work) |

**Since 2026-12-14 with the larger model qwen3:8b** (same card, same extra programs):

| What | Value |
|---|---|
| GPU memory total | about 10.2 of 12 GB (qwen3:8b with 16k context about 7.4 GB, plus bge-m3 and Whisper) |
| Response time | a little over 2 seconds on average, longer stories about 5 seconds |
| GPU while answering | about 45 W, 40 to 45 °C |

Noticeably more fluent and accurate than the 4B model. Important: every part must use **the same model with the same context**, otherwise Ollama reloads models on every request (up to 14 seconds for us). Send `think: false` with qwen3:8b. Anything larger than 8B does not fit into 12 GB next to Whisper and the embedding model.

### Hardware: minimum and comfort (as of 2026-12-15)

| | Minimum | Comfort (how it runs for us now) |
|---|---|---|
| GPUs | **one** with 12 GB (RTX 3060) | plus a **second one with at least 6 GB**, for us a GTX 1060 6 GB (about 30 to 40 € used) |
| First card | LLM qwen3:8b, embeddings, Whisper | LLM qwen3:8b, Qwen3-TTS voice (11.4 of 12 GB used); embeddings run on the CPU |
| Second card | – | Whisper large-v3-turbo |
| Voice | Pocket TTS, needs no GPU | Qwen3-TTS, sounds more natural |
| First sound of the voice | 0.07 s | 0.24 s |
| Speech recognition per sentence | 0.63 s (on the RTX 3060) | 1.08 s (on the GTX 1060) |

So the second card does not make Jarvis faster. It makes room for the better voice.

**Pitfalls when adding the second card under Proxmox:**
- A new card can shift the PCI addresses of the existing one. Check `hostpci` in the VM configuration afterwards.
- If the second slot shares an IOMMU group with network and SATA, the card cannot be passed to a VM cleanly. For us the Nvidia driver therefore runs on the host and an LXC container uses the card.
- With Secure Boot, the key for the self-built driver module has to be confirmed once at the server's own screen (MOK).

### Which GPU? (as of 2026-12-14)

The project is meant to work on a **normal budget**. At this point, cards with 24 GB or more were out of proportion for a home system and often hard to get, so we do **not** recommend them. We deliberately give no prices for new cards because they change constantly.

**Tested:** NVIDIA RTX 3060 with 12 GB, and a GTX 1060 with 6 GB as second card, see above.

**Not tested, but should work:**
- other cards with **12 GB or more** (e.g. RTX 2060 12 GB): qwen3:8b plus speech recognition
- cards with **8 GB**: qwen3:4b-instruct, possibly with a smaller Whisper variant
- **AMD** (via ROCm or Vulkan) and **Intel Arc** (via Vulkan), both supported by Ollama

**What about no GPU and lots of RAM?** The language model can also run in system RAM on the CPU. But for every word it has to be read once through memory, and normal RAM is much slower for that (for us DDR4 dual channel about 50 GB/s versus about 360 GB/s on the RTX 3060). On top of that comes reading in the memories before each answer. By our estimate, about 2 seconds would turn into a minute or more; we have not measured it. More RAM is therefore an addition, not a replacement.

## What still stumbles

- The small local model sometimes misunderstands, invents things or answers too long
- Home Assistant skips fixed sentence triggers in conversation mode – the proxy works around that with its own detection
- Memory quality depends on the filter; some clean-up is still manual
- The small model repeats stored facts well but is weak at **combining** them (odd suggestions)
- First evaluation exists (see [evaluation/RESULTS.md](evaluation/RESULTS.md)), but with one user and 34 questions only

## Setup (short)

1. `database/`: copy `proxy/.env.example` to `.env`, set a password, `docker compose up -d`, load `schema.sql`.
2. `proxy/`: Python 3.12+, `pip install psycopg requests python-dotenv urllib3`, run `gedaechtnis_proxy.py` and point
   Home Assistant's Ollama integration to the proxy instead of Ollama.
3. `homeassistant/`: merge the blocks into your configuration, replace entity IDs and every `CHANGE-ME` webhook ID
   with your own long random value.
4. `windows/`: adjust addresses at the top of the scripts.
5. `ohr/` (optional): on the machine running Whisper, `pip install sherpa-onnx numpy wyoming`, download `wespeaker_en_voxceleb_resnet34.onnx` from the sherpa-onnx speaker-recognition release, move Whisper to `127.0.0.1:10302`, start `ohr.py` on port 10300. The proxy creates its `stimmen` table itself.

The detailed step-by-step guide is in [INSTALL.en.md](INSTALL.en.md). Field reports (German): [low-cost kitchen satellite with the Atom Echo](docs/anleitungen/atom-echo-kuechensatellit.md), [the nightly "dream phase"](docs/TRAUMPHASE.md), [a second AI on the same memory](docs/FREMD-KI.md), [the door guard](docs/TUERWAECHTER.md) and [a Bluetooth speaker instead of an Echo](docs/BLUETOOTH-BOX.md). Where this could lead: [from experience memory to life assistant](docs/LEBENSASSISTENT.md) (concept, German).

## Who builds this

**Idea and direction: Zero. Built together with Claude, an AI by Anthropic.**

Zero sets the direction, tests everything in daily life and makes every decision. Claude does the implementation: code, tests, debugging and this description.
We say so on purpose, because it is more than "made with AI": many of the solutions came out of the conversation between the two.
How this collaboration works in practice and how to set it up yourself (German): [How human and AI work together](docs/ARBEITSWEISE.md).

## Join in

Questions, ideas, criticism: please open an issue. Especially welcome:
memory design (linking, forgetting, contradictions), evaluation methods, and better German small models.

## Thanks

Home Assistant · Ollama · pgvector · Whisper · openWakeWord · SearXNG ·
[voice-satellite-card](https://github.com/jxlarrea/voice-satellite-card-integration) by jxlarrea · [Ring View](https://github.com/thomasgregg/ring-view) by thomasgregg ·
openwakeword-trainer by lgpearson1771 · pocket-tts-german-wyoming by marco-taylor ·
[chiabre](https://github.com/chiabre) (Luca Chiabrera) for inspiration (a similar Proxmox / RTX 3060 / qwen3:4b setup in the Home Assistant forum) and [wyoming-onnx-asr](https://github.com/chiabre/wyoming-onnx-asr) (MIT), tested in an early phase ·
MUSAN corpus (CC BY 4.0) · and the research projects that inspired the memory design: MemGPT/Letta, Mem0, Zep/Graphiti, A-MEM, HippoRAG.

## License

MIT, see `LICENSE`. Third-party components keep their own licenses.

---

## Deutsche Kurzfassung

JARVIS ist ein lokaler Sprachassistent mit einem persönlichen Erfahrungsgedächtnis. Das Gedächtnis gehört dem Nutzer,
liegt lokal in PostgreSQL und speichert Tatsachen, Vermutungen, Schlussfolgerungen sowie Fehler und daraus abgeleitete
Regeln, miteinander verknüpft. Einträge werden abgeschaltet statt gelöscht. Die KI soll den Menschen erweitern – wie ein
dritter Arm – und kein eigenes Bewusstsein vortäuschen.

Das Projekt ist ein **Werkstattbericht**: Es läuft im Alltag (Wachwort, Timer, Musik, Türklingel mit Gegensprechen am PC),
hat aber noch Holpersteine. Wir veröffentlichen früh, um uns auszutauschen: Wer an derselben Stelle hängt, soll hier Hilfe
finden – und wir freuen uns über Ideen und Kritik. Einfach ein Issue aufmachen.
