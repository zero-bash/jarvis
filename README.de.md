# Ein Gedächtnis für die KI

*(früher: JARVIS, ein lokaler Sprachassistent)*

> „Ich will KI ein Gedächtnis geben. […] Man muss nur die Schnittstelle herstellen.“ (Zero, 30.12.2026)

**Stand: 31. Dezember 2026.** Dieses Projekt hat am 30. Dezember die Richtung geändert. Hier steht, woher wir kommen, warum wir abgebogen sind und was heute wirklich läuft. Es ist ein Versuch in einem einzigen Haushalt, kein fertiges Produkt.

*English version: [README.md](README.md)*

**Klein anfangen:** [Stufe 0, eine KI mit Gedächtnis ohne Server und Abo](docs/STUFE-0.md) (Gedanke, noch nicht erprobt)

> ⚠️ **Umzug von Claude Code auf Linux?** Erst [diese Warnung](docs/WARNUNG-claude-memory-linux.md) lesen: Beim Notizordner zählt Groß-/Kleinschreibung, sonst fehlen die Notizen still.

## Worum es geht

Eine KI weiß viel über die Welt und wenig über den Menschen, mit dem sie arbeitet. Was gestern erklärt, entschieden oder falsch gemacht wurde, ist heute oft weg.

Bei uns liegt dieses Wissen in einer eigenen Datenbank zu Hause. Sie enthält Tatsachen, Vermutungen, Schlussfolgerungen und Fehler mit der Lehre daraus, untereinander verknüpft. Die KI schlägt darin von selbst nach. Das Modell darüber lässt sich wechseln, das Gedächtnis bleibt beim Menschen: lesbar, berichtigbar, unter eigener Kontrolle.

## Der Weg

| Datum | Was geschah |
|---|---|
| 07.12.2026 | Erste Erinnerung gespeichert. Ziel: „Jarvis“, ein eigener Sprachassistent mit eigenem Sprachmodell und Gedächtnis, alles zu Hause. |
| 19.12. | Claude, eine große KI, liest zum ersten Mal im selben Gedächtnis mit. |
| 20.12. | Ein Umzug auf Linux, und Claudes Notizen fehlen einen Abend lang, ohne dass sie es merkt. Der Unterschied war deutlich ([Fallbericht](docs/BERICHT-gedaechtnis-fehlt-20261227.md)). |
| 27.12. | Claude lässt sich am PC freihändig rufen und antwortet mit Stimme. |
| 30.12. | **Kurswechsel.** Das lokale Sprachmodell wird abgeschaltet. Reden und Denken übernimmt Claude, Jarvis steuert nur noch das Haus. |

**Warum wir abgebogen sind:** Das kleine Modell (qwen3:8b) konnte Gespeichertes gut wiedergeben, aber schlecht verknüpfen, und manchmal erfand es etwas. Das Gedächtnis war nicht das Problem. Es brauchte ein Gegenüber, das damit etwas anfangen kann. Umsonst war der erste Weg nicht: Datenbank, Ohr und Hausbefehle stammen von dort und laufen weiter.

## Was heute läuft

```
 Mensch ──► Claude (Gespräch, Denken) ◄──► Gedächtnis zu Hause (PostgreSQL + pgvector)
   │
   └──────► Jarvis (feste Befehle, kein Sprachmodell) ──► Home Assistant ──► Licht, Timer, Klingel, Musik
```

- **Gedächtnis:** 1.980 Einträge, davon 1.836 aktiv, 3.481 Verbindungen (31.12.2026). Falsches wird abgeschaltet, nicht gelöscht.
- **Claude und das Gedächtnis:** Passende Erinnerungen kommen mit jeder Nachricht mit. Claude darf Neues eintragen und verknüpfen, jede Verbindung mit Grund und Herkunft. Alte Einträge ändert nur der Mensch oder Claude mit seinem Ja.
- **Reden:** Rufwort am PC, die Antwort wird vorgelesen. Beide Seiten des Gesprächs werden festgehalten, mit Ausnahmen für Privates.
- **Jarvis im Haus:** Licht, Timer, Musik, Klingel und Türmeldung als feste Sätze. Hier antwortet kein Sprachmodell mehr frei. Was nicht passt, wird abgelehnt statt geraten.
- **Hardware:** Seit dem Kurswechsel reicht für das Ohr (Whisper) eine gebrauchte GTX 1060 mit 6 GB, die Gedächtnissuche läuft auf dem Prozessor. Langzeiterfahrung damit fehlt noch.

## Was nicht geklappt hat

- **Direktgespräch:** Eine zweite, schnelle Sprechverbindung zu Claude lief am 30.12. knapp fünf Stunden. Dann haben wir sie wieder geschlossen. Zwei Stimmen antworteten nebeneinander, das verwirrt mehr, als es hilft.
- **Denkpausen:** Wer beim Reden nachdenkt, wurde abgeschnitten.
- **Mitlaufende Schrift:** Sie kam in Schüben und lenkte ab. Wieder ausgeschaltet.
- **Taubes Ohr:** Ein eigenes Hilfsprogramm ließ das Ohr glauben, es spreche gerade jemand. Eine knappe Stunde hörte es nichts.
- **Das erste Wort** nach dem Rufwort geht noch verloren, wenn man sofort losredet.
- **Wissen im Direktgespräch:** Im ersten stillen Vergleich waren 14 von 26 Antworten richtig, 2 richtig, aber ausgeschmückt, 2 falsch, und bei 8 wich sie aus. Danach haben wir nachgebessert. Eine sauber protokollierte Wiederholung steht aus.

## Was man wissen muss

- **Es ist nicht mehr alles lokal.** Die Datenbank liegt zu Hause. Das Gespräch und die dazu passenden Erinnerungen gehen aber zu Anthropic, dem Anbieter von Claude. Dafür braucht man ein eigenes Abo und Internet.
- **Ohne Internet** gibt es kein Gespräch, und Geräte, die über eine Hersteller-Cloud laufen, schalten nicht.
- **Kein Beweis.** Ein Mensch, ein Haushalt, wenige Wochen. Ein Vergleich mit und ohne Gedächtnis ist für Januar 2027 geplant. Das Ergebnis kommt hierher, auch wenn es schlecht ausfällt.
- **Der Mensch entscheidet.** Löschen, Neustarten und Veröffentlichen gehen nur mit ausdrücklichem Ja.

## Was in diesem Repo liegt

Der Code hat den Stand vom 27. Dezember 2026, also **vor** dem Kurswechsel. Datenbank, Ohr und Home-Assistant-Teile werden weiter benutzt. Die neuen Teile (Befehle ohne Sprachmodell, Rufwort für Claude, Festhalten der Gespräche) folgen, sobald sie geprüft und von Privatem bereinigt sind.

- Beschreibung und Einrichtung des alten Wegs, mit eigenem Sprachmodell: [docs/STAND-BIS-20261229.de.md](docs/STAND-BIS-20261229.de.md). Wer alles zu Hause behalten will, fängt dort an.
- Alle Änderungen: [CHANGELOG.md](CHANGELOG.md)
- Wie wir zusammenarbeiten: [docs/ARBEITSWEISE.md](docs/ARBEITSWEISE.md)

## Wer das baut

**Idee und Richtung: Zero. Umsetzung zusammen mit Claude, einer KI von Anthropic.** Anthropic ist an diesem Projekt nicht beteiligt.

Zero gibt die Richtung vor, probiert alles im Alltag aus und entscheidet. Claude schreibt Code und Texte, auch diesen, und widerspricht, wenn etwas nicht stimmt.

Fragen, Ideen, Kritik: gern als Issue. Lizenz: MIT ([LICENSE](LICENSE)). Verwendete Projekte und Dank an ihre Entwickler: [docs/STAND-BIS-20261229.de.md](docs/STAND-BIS-20261229.de.md).
