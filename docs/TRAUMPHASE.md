# Die Traumphase: Das Gedächtnis prüft sich nachts selbst

Stand: 15.12.2026. Erfahrungsbericht nach der ersten Nacht. Code: [`proxy/traumphase.py`](../proxy/traumphase.py), Tabellen: [`database/ergaenzung.sql`](../database/ergaenzung.sql).

Einmal pro Nacht sieht das lokale Sprachmodell das Gedächtnis durch. Es macht nur **Vorschläge** und ändert nichts selbst. Alles läuft zu Hause.

## Teil 1: Widersprüche finden

- Jede neue Erinnerung wird mit den drei ähnlichsten alten verglichen (Ähnlichkeit ab 0,75).
- Das Modell beantwortet nur eine Frage: Widersprechen sich die beiden? Im Zweifel lautet die Antwort nein.
- Das Datum muss mitgegeben werden. „Bis gestern Modell A“ und „seit heute Modell B“ ist kein Widerspruch, ohne Datum sieht es aber so aus.
- Funde erscheinen im Chatfenster mit vier Knöpfen: „Neu gilt“, „Alt gilt“, „Beide stimmen“, „Beides falsch“. Bei „Beides falsch“ schreibt der Mensch den richtigen Satz selbst. Nichts wird gelöscht, jede Entscheidung lässt sich zurücknehmen.

## Teil 2: Schlussfolgerungen

- Aus drei bis vier verwandten Erinnerungen darf das Modell höchstens einen Schluss ziehen, höchstens drei pro Nacht.
- Ein Schluss ist zuerst **abgeschaltet** und wird nicht benutzt. Er nennt seine Quellen und ist mit ihnen verknüpft („abgeleitet aus“).
- Erst nach einem Ja des Menschen wird er gültig. Verworfene Schlüsse bleiben abgeschaltet gespeichert, damit sie nicht jede Nacht neu vorgeschlagen werden.

## Was wir gelernt haben

- **Gefühle und Lebensgeschichte sind tabu.** Im ersten Probelauf deutete das Modell Gefühle („Du vermisst …, weil …“). Das ist jetzt verboten, und Erinnerungen aus der Lebensgeschichte werden ausgelassen.
- **Ein 8B-Modell schließt oft Banales.** In der ersten Nacht gab es keine Widersprüche und drei Schlüsse. Einer war brauchbar, zwei haben wir verworfen.
- **Ähnlich heißt nicht verwandt.** Von 121 automatisch vorgeschlagenen Verknüpfungen haben wir 87 bestätigt und 34 aussortiert. Meist teilten sich die Sätze nur Wörter oder die Form, nicht das Thema.
