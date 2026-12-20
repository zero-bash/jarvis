# Ausblick: Vom Erfahrungsgedächtnis zum Lebensassistenten

*Konzept, Stand 20.12.2026. Nichts davon ist für diesen Zweck gebaut oder erprobt.*

## Die Idee

Jarvis wurde als Hausassistent mit Gedächtnis begonnen. Im täglichen Gebrauch zeigte sich eine zweite Verwendung: Wer regelmäßig erzählt, was er erlebt, entschieden und gelernt hat, baut ein durchsuchbares autobiografisches Gedächtnis auf. Lässt das eigene Gedächtnis später nach, könnte ein Assistent daraus Auskunft geben.

Gedacht ist das als Stütze an einzelnen Stellen: „Was hatte ich gerade vor?“, „Wer war das auf dem Foto?“ Es ersetzt weder das Erinnern noch Menschen noch Pflege.

## Was es dafür schon gibt

| Baustein | Stand |
|---|---|
| Lokales Gedächtnis, unabhängig vom Sprachmodell | läuft |
| Erzählen per Sprache statt Tippen | läuft |
| Jeder Eintrag mit Datum und Quelle | läuft |
| Tatsachen, Vermutungen und Schlussfolgerungen getrennt gespeichert | läuft |
| Schlussfolgerungen der KI gelten erst nach Bestätigung | läuft |
| Tägliche Erinnerung mit Nachhaken | läuft |
| Das System meldet sich von selbst, wenn ein Sensor etwas erkennt ([Türwächter](TUERWAECHTER.md)) | läuft für diesen einen Fall |
| Bedienung für Menschen mit Gedächtnisstörungen | fehlt |
| Wissen, wo Gegenstände liegen | fehlt, nur möglich, wenn es jemand sagt oder ein Sensor es meldet |

## Anforderungen

1. **Früh anfangen.** Das Gedächtnis muss gefüllt werden, solange alles da ist. Was nie erzählt wurde, kann kein System zurückholen.
2. **Nichts erfinden.** Fehlt ein Eintrag, muss der Assistent das sagen. Eine Vermutung darf nie zur Erinnerung werden.
3. **Von selbst melden.** Wer stark vergisst, fragt oft nicht mehr. Reines Antworten auf Fragen reicht dann nicht.
4. **Wenig auf einmal.** Ein kurzer, richtiger Satz im passenden Moment ist mehr wert als viele Funktionen.
5. **Ausweg aus Gedankenschleifen.** Manche Menschen kreisen lange um denselben Gedanken. Helfen können beruhigende, wahre Sätze, die vorher hinterlegt wurden, und danach eine Ablenkung, etwa vertraute Musik.
6. **Selbst bestimmen, solange es geht.** Der Nutzer legt am besten früh fest, was der Assistent ihm später sagen soll, wer Einträge sehen darf und wer sie ändern darf.

## Offene Fragen

- **Darf ein Assistent die Wahrheit beschönigen, um jemanden zu beruhigen?** Unsere vorläufige Antwort: nein. Menschen können das im Einzelfall entscheiden, ein Programm soll es nicht. Deshalb der Weg über vorher hinterlegte, zutreffende Sätze.
- **Nehmen Menschen es an?** Ohne die Bereitschaft, regelmäßig zu erzählen, bleibt das Gedächtnis leer.
- **Hilft es wirklich?** Das wissen wir nicht. Unsere Erfahrung stammt bisher von einem einzigen gesunden Nutzer.

## Was die Forschung dazu sagt

- In Deutschland leben rund 1,8 Millionen Menschen mit Demenz. Die Häufigkeit steigt stark mit dem Alter, von gut einem Prozent bei den 65- bis 69-Jährigen auf etwa 40 Prozent bei den über 90-Jährigen ([Deutsche Alzheimer Gesellschaft](https://www.deutsche-alzheimer.de/fileadmin/alz/pdf/factsheets/infoblatt1_haeufigkeit_demenzerkrankungen_dalzg.pdf)).
- Erinnerungsarbeit mit Erkrankten, oft mit einem Lebensbuch, ist untersucht. Eine [Übersichtsarbeit von Cochrane](https://www.cochrane.org/evidence/CD001120_reminiscence-therapy-dementia) fand kleine, uneinheitliche Verbesserungen und keine Hinweise auf Schaden.
- Zu Menschen, die ihr Leben lang **vor** einer Erkrankung ein solches Gedächtnis aufbauen, haben wir in einer kurzen Suche nichts gefunden. Hinweise auf Arbeiten dazu sind willkommen.

## Grenzen

Jarvis ist kein Medizinprodukt, keine Therapie und kein Ersatz für Betreuung. Wer mit Betroffenen daran weiterarbeiten möchte, braucht Fachleute aus Medizin, Pflege und Datenschutz und die Zustimmung der Beteiligten.

Wer aus einem dieser Bereiche kommt und mitdenken möchte: Bitte ein Issue aufmachen.
