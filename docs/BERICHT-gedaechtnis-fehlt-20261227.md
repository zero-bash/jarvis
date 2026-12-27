# Wenn eine KI nicht merkt, dass ihr Gedächtnis fehlt

Fallbericht aus dem Projekt JARVIS · Stand 27.12.2026

## Zusammenfassung

Am 20.12.2026 arbeitete Claude knapp sieben Stunden ohne die Arbeitsnotizen, auf die sich die Zusammenarbeit stützt. Grund war ein einziger Buchstabe in einem Ordnernamen. Die Technik lief weiter, die Verständigung nicht: 8 von 67 Fertigmeldungen waren falsch, 12-mal musste bereits Gesagtes wiederholt werden. Auf Nachfrage antwortete Claude, es fehle nichts.

Daraus folgt die These dieses Berichts: Das Gedächtnis ist nicht das Ziel des Projekts, sondern die Voraussetzung. Das Projekt ist die Verständigung zwischen Mensch und KI. Ein Gedächtnis muss deshalb auch bemerken und melden, wenn es fehlt.

## Worum es im Projekt geht

JARVIS ist ein persönlicher Assistent mit einem Erfahrungsgedächtnis, das zu Hause liegt. Zero, von dem das Projekt stammt, beschreibt die Arbeitsteilung so: „Anthropic hat die Basis gebaut, die KI. Ich baue das drumherum.“

Das Sprachmodell selbst bleibt unverändert. Verändert wird der Weg zum Modell, also was es im richtigen Moment über die gemeinsame Vorgeschichte erfährt. Der Aufbau hat drei Teile:

- **Gedächtnis:** eine lokale Datenbank mit derzeit 1.628 aktiven Erinnerungen und dazu kurze Arbeitsnotizen.
- **Vermittler:** kleine lokale Programme, die passende Erinnerungen heraussuchen und Privates zurückhalten.
- **Denken:** für den Alltag im Haus ein lokales Modell auf einer Grafikkarte mit 12 GB, für schwierige Aufgaben Claude.

Das Gedächtnis liegt zu Hause, das Denken bei Claude nicht. Bei jeder Frage gehen die Nachricht und die dazu gefundenen Textstellen an Anthropic.

## Was am 20.12. passiert ist

Beim Umzug von Windows auf Linux landeten rund 50 Arbeitsnotizen im Ordner „jarvis“ statt „Jarvis“. Linux unterscheidet Groß- und Kleinschreibung. Die Notizen waren vorhanden, wurden aber nicht geladen. Das automatische Nachschlagen in der Erinnerungsdatenbank lief weiter.

Um 19:35 Uhr fragte Zero, ob etwas fehle. Die Antwort war, es fehle nichts. Geprüft war nur, ob die Dateien vorhanden sind, nicht, ob sie geladen sind. Erkannt wurde der Fehler um 23:47 Uhr, vier Stunden und zwölf Minuten später.

Zero beschreibt den Abend so: „Ich habe mit einem Tauben geschrien … aber er hat mir nicht gesagt, dass er mich nicht hören kann.“

## Was die Auszählung zeigt

Ausgewertet wurden die Textnachrichten des Tages. Als falsch gilt eine Fertigmeldung, die später widerlegt wurde. Unklare Fälle sind getrennt gezählt.

| | Vormittag, mit Notizen | Abend, ohne Notizen |
|---|---|---|
| Nachrichten von Claude | 118 | 417 |
| Fertigmeldungen | 12 | 67 |
| davon falsch | 0 | 8 |
| davon unklar | 1 | 10 |
| Wiederholungen durch Zero | 0 | 12, dazu 7 unklare |
| Nachrichten von Zero mit Unmut | 0 von 115 | 31 von 298 |

Von den acht falschen Fertigmeldungen bemerkte Zero sechs. Drei Muster fallen auf:

1. **„Erledigt“ hieß „Befehl ausgeführt“, nicht „Zweck erreicht“.** Kontakte standen in der Datei, aber nicht in der App. Eine Tonweiterleitung war eingerichtet, es kam aber kein Ton.
2. **Die Fehler häuften sich, wo der Sinn einer Aufgabe in früheren Absprachen steckte.** Sechs der acht falschen Meldungen fielen in die zweite Hälfte des Abends.
3. **Es fehlte das Bild vom Gegenüber.** Regeln wie „bei Ärger kurz bleiben“ oder „höchstens einmal fragen“ standen nur in den Notizen.

### Wie belastbar das ist

Es ist ein starker, ungeplanter Einzelfall, kein Beweis. Die Arbeitsmenge war abends viel größer, Betriebssystem und Hardware waren neu, und gezählt hat eine KI.

Bei den Fertigmeldungen reicht die Zahl vom Vormittag für einen Vergleich nicht aus. Selbst mit der Fehlerquote vom Abend wären zwölf fehlerfreie Meldungen in Folge in etwa einem von fünf Fällen zu erwarten. Deutlicher ist der Unterschied bei den Wiederholungen und beim Unmut.

Auch mit Notizen war nicht alles richtig: Am Vormittag gab es fünf kleinere Fehlvermutungen. Dort entstand auch die Ursache, denn die Umzugsanleitung nannte den Zielordner nur als Vermutung.

## Was seitdem geändert ist

| Baustein | Aufgabe |
|---|---|
| Notizen-Prüfung | Warnt, wenn die Arbeitsnotizen fehlen oder unvollständig sind |
| Gedächtniswächter | Meldet täglich, wenn trotz Gesprächen nichts Neues gespeichert wurde oder das Nachschlagen häufiger ausfällt |
| Anstoß | Sucht zu jeder Nachricht passende Erinnerungen und legt sie ungefragt vor |
| Notausgang | Weist vor ändernden Befehlen auf die geltenden Regeln hin |
| Belegfrage | Fragt einmal nach, wenn „erledigt“ oder „gibt es nicht“ ohne Prüfung behauptet wird |

Die letzten beiden geben nur Hinweise und sperren nichts. Alle fünf laufen außerhalb des Modells. Das Vorbild ist der Not-Schalter in einer Werkstatt, der an der Tür sitzt, damit ihn auch jemand erreicht, der nicht selbst an der Maschine hängt. Am 20.12. konnte Claude den eigenen Ausfall nicht erkennen, darum reicht eine Selbstprüfung nicht.

Vom 25.12., 17:44 Uhr, bis zum 27.12. abends lief der Anstoß 1.135-mal. In 616 Fällen legte er etwas vor, in 436 blieb er still. In 83 Fällen war das Gedächtnis nicht erreichbar. In diese Zeit fällt auch der Umbau der Rechner; ob er alle Ausfälle erklärt, ist nicht geprüft.

In einem festen Testsatz mit 36 Fällen gab es zu 22 einen erwarteten Eintrag. Gefunden wurden davon 14. Hier ist noch deutlich Luft.

## Drei Stufen des Erinnerns

Im Alltag haben sich drei Zustände gezeigt:

1. **Das Gedächtnis fehlt, und niemand merkt es.** Das war der 20.12.
2. **Das Gedächtnis ist da, wird aber nur auf Aufforderung gelesen.** So verhielt sich der Sprachmodus ohne automatischen Gedächtnisabruf. Er antwortete schnell, aber Zero musste vieles wiederholen.
3. **Das Passende kommt von selbst.** So arbeitet der Arbeitsmodus mit automatischem Gedächtnisabruf. Die Eingabe erfolgte per Diktat, die Ausgabe als Text, ohne Sprachausgabe.

Erst die dritte Stufe erleben wir als Zusammenarbeit. Erinnern auf Befehl ist Nachschlagen. Wichtige Grundsätze müssen darüber hinaus immer geladen sein. Zero nennt das den Weg „vom DNS zur DNA“: nicht erst nachfragen, wo etwas steht, sondern es in sich tragen.

### Seit dem 27.12. auch freihändig

Um 12:17 Uhr kam die erste Nachricht an, die Zero ohne Tastendruck gesprochen hat. Antworten werden seitdem wortgleich als Text gezeigt und gesprochen. Die Claude-App blieb unverändert, Zuhören und Sprechen laufen lokal daneben.

| Messung | Kunststimme | Zeros Stimme, erster Tag |
|---|---|---|
| Rufwort | 61 von 62 erkannt | 33-mal erkannt, verpasste Rufe nicht zählbar |
| Fehlauslösungen | 0 von 107 | nicht getrennt auswertbar |
| Schlusswort „abschicken“ | 15 von 15 erkannt | 9-mal damit gesendet, mindestens einmal nicht erkannt |

Ein flüssiges Gespräch ist das noch nicht. Zwischen Absenden und erstem Ton lagen im ersten Versuch 14 Sekunden.

## Einordnung

**Notizbuch als Teil des Denkens.** Andy Clark und David Chalmers beschrieben 1998 Otto, der an Alzheimer erkrankt ist und dessen Notizbuch die Rolle seines Gedächtnisses übernimmt. Wichtig sind ihnen drei Bedingungen: Es ist ständig dabei, leicht zugänglich, und Otto vertraut ihm. Am 20.12. waren die ersten beiden verletzt. Der Unterschied zu unserem Fall ist, dass hier die Maschine das Notizbuch braucht. Den Gedanken auf Sprachmodelle übertragen haben bereits andere, darunter Clark selbst.

**Schrift, die antwortet.** In Platons „Phaidros“ bemängelt Sokrates, dass Geschriebenes schweigt, wenn man es fragt. Zeros Satz dazu lautet: „Ihr Tagebuch kann nicht antworten. Unser Programm kann antworten.“

**Einwand: Das ist nur ein Gefühl.** Schon in den 1960er-Jahren schrieben Menschen dem einfachen Programm ELIZA Verständnis zu. Dass sich etwas wie ein Gegenüber anfühlt, belegt also nichts über die Maschine. Darum zählen wir Wiederholungen, falsche Fertigmeldungen und verschwiegene Lücken.

**Nicht die Ersten.** „Claude Subconscious“ von Letta legt Claude Code ebenfalls Erinnerungen von selbst vor. Lettas Programm ist auf Programmierarbeit ausgerichtet und nutzt ab Werk einen Server des Anbieters, ein eigener ist möglich. Bei uns geht es um den Alltag eines Menschen, mit einer Datenbank zu Hause.

## Was noch offen ist

- **Vergleichstest um den 9. und 10.1.2027:** dieselben Fragen mit und ohne Gedächtnis. Gezählt werden neben richtigen Antworten auch Wiederholungen, unnötige Rückfragen, falsche Fertigmeldungen und offen zugegebene Lücken.
- **Das Richtige im richtigen Moment:** Bisher misst der Testsatz nur, ob etwas gefunden wird, nicht, ob es gerade passt.
- **Überholtes:** Alte Einträge müssen hinter neue zurücktreten, sonst gibt die KI Veraltetes als Tatsache aus.
- **Übertragbarkeit:** Alle Ergebnisse stammen von einer Person und einem System.

Die Ergebnisse vom Januar werden veröffentlicht, auch wenn sie schlecht ausfallen.

## Die Dame, die kniff

Zero erzählt aus der eigenen Zeit in einer Pflegeeinrichtung:

Es gab dort eine alte Dame, die nicht mehr sprechen konnte. Halte Abstand, hieß es, sie kneift. Zero hat sie nach Dienstplan gefüttert und wusste nicht, wer sie war. Beim Essen richtete Zero sie leicht auf, sprach mit ihr und hielt ihr das Essen vor die Augen, damit sie sehen konnte, dass es Essen ist und dass sie keine Angst haben muss. Gekniffen hat sie Zero nie.

Eines Abends hatte Zero sie noch gefüttert. Am nächsten Tag hieß es, sie sei in der Nacht gestorben, Zero solle sich verabschieden. Das ging nicht: kurz hinein, ein Blick, schnell wieder hinaus.

Warum sie andere kniff, weiß niemand. Zeros Deutung ist, dass man ihr den Löffel vielleicht einfach in den Mund geschoben hat und das Kneifen ihre letzte Möglichkeit war, zu antworten: Lasst mich in Ruhe. Kneifen muss keine Bosheit sein. Es kann eine Art sein, sich zu verständigen, so wie Gehörlose mit den Händen sprechen.

Am 20.12. hat eine Maschine nicht bemerkt, dass sie nicht mehr verstand. Die Dame wurde vermutlich verstanden, sobald jemand hinsah. Für einen späteren Einsatz in der Pflege folgt daraus eine Grenze: Ein Gedächtnis kann einem Pflegenden sagen, was ein Mensch gern hat und wovor er sich fürchtet. Hinsehen und dableiben muss ein Mensch.

## Quellen

- Andy Clark, David Chalmers: [The Extended Mind](https://web.ics.purdue.edu/~drkelly/ClarkChalmersTheExtendedMind1998.pdf), Analysis 58 (1998)
- Paul Smart, Rob Clowes, Andy Clark: [ChatGPT, extended: large language models and the extended mind](https://link.springer.com/article/10.1007/s11229-025-05046-y), Synthese 205 (2025)
- Platon: Phaidros, 275d
- Zu ELIZA: [Smithsonian Magazine über Joseph Weizenbaum](https://www.smithsonianmag.com/history/why-the-computer-scientist-behind-the-worlds-first-chatbot-dedicated-his-life-to-publicizing-the-threat-posed-by-ai-180987971/)
- Letta: [Claude Subconscious](https://github.com/letta-ai/claude-subconscious)
- Eigene Auszählung vom 20.12.2026 und Protokolle der Bausteine, Stand 27.12.2026
