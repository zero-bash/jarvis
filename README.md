# Giving AI a memory

*(formerly: JARVIS, a local voice assistant)*

> "I want to give AI a memory. […] All you have to do is build the interface." (Zero, 2026-12-30, translated)

**As of December 31, 2026.** This project changed direction on December 30. This page explains where we came from, why we turned, and what really works today. It is an experiment in one single household, not a finished product.

*Deutsche Fassung: [README.de.md](README.de.md)*

> ⚠️ **Moving Claude Code to Linux?** Read [this warning](docs/WARNUNG-claude-memory-linux.md) first: the memory folder name is case-sensitive, notes can silently stop loading.

## What this is about

An AI knows a lot about the world and little about the person it works with. What was explained, decided or done wrong yesterday is often gone today.

Here, that knowledge lives in our own database at home. It holds facts, assumptions, conclusions, and mistakes with the lesson learned, all linked. The AI looks things up on its own. The model on top can be replaced. The memory stays with the person: readable, correctable, under their own control.

## The path

| Date | What happened |
|---|---|
| 2026-12-07 | First memory stored. Goal: "Jarvis", our own voice assistant with its own language model and memory, all at home. |
| 12-19 | Claude, a large AI, reads from the same memory for the first time. |
| 12-20 | A move to Linux, and Claude's notes are missing for a whole evening without it noticing. The difference was obvious ([case report, German](docs/BERICHT-gedaechtnis-fehlt-20261227.md)). |
| 12-27 | Claude can be called hands-free at the PC and answers with a voice. |
| 12-30 | **Change of course.** The local language model is switched off. Claude does the talking and thinking, Jarvis only controls the house. |

**Why we turned:** The small model (qwen3:8b) was good at repeating stored facts but bad at connecting them, and sometimes it made things up. The memory was not the problem. It needed a counterpart that could do something with it. The first path was not wasted: the database, the ear and the house commands come from there and still run.

## What works today

```
 person ──► Claude (conversation, thinking) ◄──► memory at home (PostgreSQL + pgvector)
   │
   └──────► Jarvis (fixed commands, no language model) ──► Home Assistant ──► lights, timers, doorbell, music
```

- **Memory:** 1,980 entries, 1,836 of them active, 3,481 links (2026-12-31). Wrong entries are switched off, not deleted.
- **Claude and the memory:** Matching memories arrive with every message. Claude may add and link new entries, each link with a reason and its origin. Old entries are changed only by the person, or by Claude with their yes.
- **Talking:** A wake word at the PC, the answer is read aloud. Both sides of the conversation are recorded, with exceptions for private matters.
- **Jarvis in the house:** Lights, timers, music, doorbell and door alerts as fixed sentences. No language model answers freely here any more. What does not match is declined instead of guessed.
- **Hardware:** Since the change, a used GTX 1060 with 6 GB is enough for the ear (Whisper). Memory search runs on the CPU. We have no long-term experience with this yet.

## What did not work

- **Direct conversation:** A second, faster voice link to Claude ran for just under five hours on December 30. Then we closed it. Two voices answering side by side confuse more than they help.
- **Pauses to think:** Anyone who paused while speaking was cut off.
- **Live transcript:** It arrived in bursts and was distracting. Switched off again.
- **Deaf ear:** One of our own helper programs made the ear believe someone was speaking. For almost an hour it heard nothing.
- **The first word** after the wake word is still lost if you start talking right away.
- **Knowledge in the direct conversation:** In the first silent comparison, 14 of 26 answers were right, 2 were right but embellished, 2 were wrong, and in 8 cases it dodged the question. We then improved it. A properly logged repeat is still to come.

## What you should know

- **Not everything is local any more.** The database is at home. But the conversation, and the memories that match it, go to Anthropic, the company behind Claude. You need your own subscription and an internet connection.
- **Without internet** there is no conversation, and devices that depend on a vendor cloud do not switch.
- **This is not proof.** One person, one household, a few weeks. A comparison with and without memory is planned for January 2027. The result will be published here, even if it is bad.
- **The person decides.** Deleting, restarting and publishing happen only after an explicit yes.

## What is in this repository

The code is from December 27, 2026, **before** the change of course. The database, the ear and the Home Assistant parts are still in use. The new parts (commands without a language model, wake word for Claude, recording conversations) will follow once they are checked and cleared of private content.

- Description and setup of the old path, with its own language model: [docs/STAND-BIS-20261229.md](docs/STAND-BIS-20261229.md). If you want to keep everything at home, start there.
- All changes: [CHANGELOG.md](CHANGELOG.md) (German)
- How we work together: [docs/ARBEITSWEISE.md](docs/ARBEITSWEISE.md) (German)

## Who builds this

**Idea and direction: Zero. Built together with Claude, an AI by Anthropic.** Anthropic is not involved in this project.

Zero sets the direction, tests everything in daily life and decides. Claude writes code and texts, including this one, and disagrees when something is wrong.

Questions, ideas, criticism: please open an issue. License: MIT ([LICENSE](LICENSE)). Projects we build on, and thanks to their developers: [docs/STAND-BIS-20261229.md](docs/STAND-BIS-20261229.md).
