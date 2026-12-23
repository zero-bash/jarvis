# Das Weckwort: bitte erst „Okay Nabu“ nehmen, nicht „Jarvis“

*English version below.*

**Kurz gesagt:** Der Assistent darf Jarvis heißen, aber ruf ihn nicht so. Nimm am Anfang das fertige „Okay Nabu“, das bei Home Assistant schon dabei ist. Alles andere hat uns Tage gekostet.

| Weckwort | Unsere Erfahrung |
|---|---|
| „Jarvis“, selbst trainiertes openWakeWord-Modell | Launisch. Bei gutem, lautem Ton reagierte es mal sofort, mal überhaupt nicht: Erkennungswerte von 0,001 bis 0,65 bei einer Schwelle von etwa 0,6. |
| „Hey Jarvis“, fertiges Modell | Am PC reagierte es sofort. Es sprang aber wahrscheinlich auch an, als der Name nur mitten im Satz fiel. Auf dem Atom Echo löste es in unseren ersten Tests mit deutscher Aussprache kaum aus. Später lief es dort neben „Okay Nabu“ mit, und es gab Fehlauslösungen. Welches der beiden Wörter schuld war, wurde nicht mitgeschrieben. |
| „Okay Nabu“, fertiges Modell | Nach unserem Eindruck bisher das zuverlässigste, am PC und auf dem Atom Echo. Messwerte dazu haben wir noch nicht. |

## Woran man das Problem erkennt

- Der Assistent wirkt taub, obwohl Mikrofon, Lautstärke und Verbindung in Ordnung sind.
- Neu laden hilft scheinbar, aber nicht dauerhaft.
- Er antwortet ungefragt, zum Beispiel auf den Fernseher oder wenn man nur über ihn spricht.

## Was wir empfehlen

1. Mit „Okay Nabu“ anfangen, bis alles andere läuft.
2. Nur **ein** Weckwort einschalten. Ein zweites bedeutet auch zusätzliche Fehlauslösungen. Prüfe jedes Gerät einzeln: Bei uns war auf einem Satelliten noch ein vergessenes zweites Weckwort aktiv.
3. Kein Wort nehmen, das im Alltag fällt. Wer viel über seinen Assistenten redet, ruft ihn sonst ständig.
4. Bei „er hört nicht“ zuerst ein anderes Weckwort testen, bevor man an Mikrofon und Lautstärke dreht. Wir haben es andersherum gemacht.
5. Ein eigenes Modell erst später trainieren, mit dem Mikrofon und in dem Raum, in dem es laufen soll.
6. Mitschreiben, welches Weckwort mit welchem Wert ausgelöst hat, sofern das Gerät es liefert. Sonst rätselt man hinterher.

**Hinweis zum Atom Echo:** Schaltet man dort das erste Weckwort ab, rückt das zweite nach vorn. Nach jeder Änderung beide Einstellungen noch einmal ablesen.

**Was wir nicht wissen:** Das ist die Erfahrung aus einem Haushalt mit deutscher Aussprache, keine Messreihe. „Okay Nabu“ läuft am PC erst seit dem 22.12.2026. Warum unser eigenes Modell so launisch ist, haben wir nicht bewiesen. Verdächtig sind die Trainingsdaten und der größere Abstand zum Mikrofon.

---

# The wake word: start with "Okay Nabu", not "Jarvis"

**In short:** the assistant may be called Jarvis, but don't call it by that name. Start with the ready-made "Okay Nabu" that comes with Home Assistant. Everything else cost us days.

| Wake word | Our experience |
|---|---|
| "Jarvis", our own openWakeWord model | Erratic. With good, loud audio it sometimes reacted at once and sometimes not at all: scores from 0.001 to 0.65 with a threshold of about 0.6. |
| "Hey Jarvis", ready-made model | Reacted at once on the PC, but probably also woke up when the name was only mentioned in a sentence. On the Atom Echo it hardly ever triggered with a German accent in our first tests. Later it ran there alongside "Okay Nabu" and there were false triggers. Which of the two words caused them was not logged. |
| "Okay Nabu", ready-made model | Our impression so far: the most reliable one, on the PC and on the Atom Echo. We have no measurements yet. |

## How to recognise the problem

- The assistant seems deaf although microphone, level and connection are fine.
- Reloading seems to help, but not for long.
- It answers without being asked, for example to the TV or when you merely talk about it.

## What we recommend

1. Start with "Okay Nabu" until everything else works.
2. Enable only **one** wake word. A second one also adds false triggers. Check every device: one of our satellites still had a forgotten second wake word enabled.
3. Avoid a word that comes up in everyday talk. If you often talk about your assistant, you will keep calling it.
4. If "it doesn't hear me", try another wake word first, before touching microphone and levels. We did it the other way round.
5. Train your own model later, with the microphone and in the room where it will run.
6. Log which wake word triggered with which score, if the device provides it. Otherwise you are left guessing.

**Note on the Atom Echo:** if you disable the first wake word, the second one moves up. Read both settings again after every change.

**What we don't know:** this is experience from one household with a German accent, not a series of measurements. "Okay Nabu" has only been in use on the PC since 2026-12-22. We have not proven why our own model is so erratic. The training data and the larger distance to the microphone are suspects.
