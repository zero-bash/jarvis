# Eine zweite KI am selben Gedächtnis

*Praxisbericht, Stand 20.12.2026*

Jarvis läuft mit einem kleinen lokalen Sprachmodell. Das reicht für den Alltag, aber nicht für alles. Dieser Bericht zeigt, wie man eine große, fremde KI dazunimmt, ohne ihr das Haus zu überlassen. Bei uns ist es Claude. Das Prinzip hängt nicht am Anbieter.

**Das Wichtigste vorweg:** Eine KI aus der Cloud hat von sich aus kein verlässliches Langzeitgedächtnis. Ein kleines Programm kann ihr eines reichen. Es ist das Bindeglied zwischen der fremden KI und dem eigenen Gedächtnis zu Hause. Sie arbeitet dann mit dem, was schon besprochen, entschieden und gelernt wurde, und man muss nicht jedes Mal von vorn erklären.

- **Flüssiger arbeiten:** weniger Rückfragen, weniger Wiederholen. Das ist unsere Erfahrung aus dem Alltag, gemessen haben wir es noch nicht.
- **Die Sicherheit bleibt beim Menschen:** Das Gedächtnis liegt weiter zu Hause. Die fremde KI bekommt einzelne Einträge zu lesen, ändern kann sie auf diesem Weg nichts. Abschalten geht jederzeit.
- **Der Preis dafür:** Die mitgegebenen Einträge gehen an den Anbieter der KI. Mehr dazu unter „Der ehrliche Teil“.

**Der Kern:** Mensch und KI arbeiten mit demselben Gedächtnis. Was in der gemeinsamen Arbeit entstanden ist, steht dort als fester Eintrag mit Datum, für beide nachlesbar. Die KI ist nicht mehr allein auf die verdichtete Zusammenfassung ihres Gesprächs angewiesen, und der Mensch kann jederzeit prüfen, worauf sie sich stützt.

**Doppelt gesichert:** Erstens ist geregelt, worauf die fremde KI zugreifen darf. Zweitens kontrolliert der Mensch gegen: Er kennt die Einträge, sieht, ob die KI auf dem richtigen Weg ist, und holt sie zurück, wenn nicht. Die erste Sicherung besteht teils aus Technik, teils aus Absprache. Deshalb braucht es die zweite.

Zero, der das Projekt leitet, nennt das eine Symbiose zwischen Anwender und KI, die es in seiner Arbeit vorher nicht gab: Der Mensch bringt Erfahrung und Richtung ein, die KI Wissen und Tempo, und das gemeinsame Gedächtnis hält beides zusammen.

Der Gedanke dahinter: **Das Gedächtnis gehört dem Menschen, nicht dem Modell.** Modelle kann man austauschen oder nebeneinander betreiben. Was sie über einen wissen dürfen, liegt zu Hause in einer Datenbank.

```
                    ┌──────────────────────────────┐
                    │  Gedächtnis (PostgreSQL)     │
                    │  zu Hause, gehört dem Nutzer │
                    └───────▲──────────────▲───────┘
                            │              │ nur lesend,
                            │              │ höchstens 5 Treffer
                   ┌────────┴──────┐  ┌────┴───────────────┐
  Sprache ───────► │ Jarvis, lokal │  │ Große KI am PC     │ ◄─── Tastatur
                   └────────┬──────┘  │ (Weg 2)            │
                            │         └────────────────────┘
              nur die Frage,│
              ohne Gedächtnis
                            ▼
                   ┌───────────────┐
                   │ Große KI      │
                   │ (Weg 1)       │
                   └───────────────┘
```

## Wer ist wofür zuständig?

| Ebene | Aufgabe |
|---|---|
| Lokale KI (Jarvis) | Licht, Musik, Meldungen, Sicherheit, Sprache und das Gedächtnis. Das läuft im Haus. |
| Große KI | schwere Fragen, Fehlersuche, Vorschläge für Code |
| Mensch | gibt die Richtung vor, prüft und gibt Änderungen frei |

Ein eigenes Modell auf dem Niveau der großen ist mit einer bezahlbaren Grafikkarte nicht zu machen. Diese Aufteilung braucht es auch nicht: Das kleine Modell muss nicht alles können. Es muss zuverlässig schalten und wissen, wann Hilfe gebraucht wird. Das Sprachmodell lässt sich auf beiden Seiten austauschen, das Gedächtnis bleibt.

Offen gesagt: Bei uns hat die große KI für Einrichtung und Wartung auch Zugang zu den Servern. Dort begrenzt sie eine feste Absprache, erst fragen, dann ändern, und nicht die Technik. Wer das strenger möchte, gibt diesen Zugang nicht.

## Weg 1: Jarvis fragt die große KI

Das lokale Modell bleibt zuständig. Nur schwere Technikfragen reicht der *Mittler* (`proxy/mittler.py`) weiter. Hinaus geht allein die Frage, **nichts aus dem Gedächtnis**.

| Schutz | Wie er wirkt |
|---|---|
| Schutzschalter | drei Stellungen: `aus`, `trocken` (nur protokollieren, was hinausginge), `an` |
| Wer darf | nur die erkannte Stimme des Hauptnutzers, Gäste nie, im Privatmodus niemand |
| Was darf | feste Regeln; Wetter, Termine, Alltag und Persönliches bleiben lokal |
| Kosten | Guthaben im Voraus, keine hinterlegte Zahlungskarte: Ist es leer, ist Schluss |
| Befehle | Die KI darf nur vorschlagen. Ausgeführt wird erst nach einem Klick auf „Ja“, und nur Lesendes aus einer festen Liste |
| Nachweis | Jede Anfrage steht mit Zeit und Verbrauch in einem Protokoll |

## Weg 2: Die große KI schlägt im Gedächtnis nach

Das ist neu. Wer mit einer KI am PC arbeitet, erklärt ihr vieles immer wieder, weil jedes Gespräch bei null anfängt. Bei uns schlägt ein kleines Programm bei jeder Nachricht automatisch im Gedächtnis nach und legt die passenden Einträge dazu. Die KI muss nicht daran denken, es geschieht von selbst.

### Wozu das gut ist: nachsehen statt zusammenreimen

Eine große KI kann in einem Gespräch nur eine begrenzte Menge Text vor Augen haben. Wird es zu lang, fasst das Programm den älteren Teil zusammen. Dabei gehen Einzelheiten verloren: ein Datum, ein Name, eine Regel, die der Nutzer vor drei Tagen aufgestellt hat. Die KI merkt oft nicht, dass ihr etwas fehlt. Sie füllt die Lücke mit dem, was wahrscheinlich klingt.

Das Nachschlagen setzt genau dort an. Vor jeder Antwort wird sie kurz angestoßen: „Dazu steht etwas im Gedächtnis.“ Sie bekommt den gespeicherten Eintrag mit Nummer und Datum und muss nicht aus dem verdichteten Rest raten.

**Warum automatisch?** Die KI durfte vorher schon selbst nachsehen, vergaß es aber. Sie fragte nach Dingen, die längst gespeichert waren. Wer nicht merkt, dass ihm etwas fehlt, sucht auch nicht danach. Deshalb entscheidet nicht die KI, ob nachgeschlagen wird, sondern ein festes Programm.

Die Grenze: Gefunden wird nur, was vorher im Gedächtnis gespeichert wurde. Das Nachschlagen ersetzt nicht das Merken.

### So läuft es ab

1. Die Nachricht wird in Abschnitte geteilt. Das lokale Embedding-Modell (bge-m3) berechnet deren Bedeutung zu Hause.
2. Gesucht wird nach ähnlicher Bedeutung (ab 0,55) und zusätzlich wörtlich nach seltenen Namen. Ein Name allein liegt bei der Bedeutungssuche oft knapp daneben.
3. Höchstens fünf Einträge mit je 400 Zeichen gehen mit.
4. Das dauert bei uns etwa eine Sekunde.

| Schutz | Wie er wirkt |
|---|---|
| Nur lesen | Die Datenbankverbindung ist auf Lesen gestellt, das Nachschlagen kann nichts ändern |
| Menge | höchstens fünf kurze Einträge, nie das ganze Gedächtnis |
| Sperren | Als privat markierte Einträge bleiben in der Vorlage zu Hause, ebenso einzeln gesperrte |
| Keine Befehle | Die Treffer sind ausdrücklich als Hintergrund gekennzeichnet, nicht als Anweisung |
| Ausfall | Ist der Server nicht erreichbar, geht die Nachricht nach wenigen Sekunden ohne Treffer durch |
| Nachsehen | Eine Liste auf dem eigenen PC zeigt zu jeder Nachricht, welche Einträge mitgegangen sind (`was-die-ki-bekam.txt`) |
| Abschalten | Einen Eintrag in den Einstellungen entfernen, fertig |

## Der ehrliche Teil

**Weg 2 schickt Inhalte aus dem Gedächtnis an einen fremden Anbieter.** Das ist der Unterschied zu Weg 1. Was nachgeschlagen wird, verlässt mit der Nachricht das Haus. Wer das nicht möchte, nimmt nur Weg 1 oder bleibt ganz lokal. Jarvis funktioniert auch ohne beides.

Bei uns sind auch private Einträge freigegeben. Das war eine bewusste Entscheidung des Nutzers für seine eigenen Daten. Die Vorlage hier ist deshalb strenger eingestellt als unsere eigene Anlage.

Weitere Grenzen:
- Treffer knapp über der Schwelle passen manchmal nicht. Die KI muss sie übergehen dürfen.
- Umschreibungen werden schlecht gefunden. Eine Frage wie „Was hat sie dazu gesagt?“ findet oft nur Unpassendes.
- Ein falscher Eintrag wird auch der zweiten KI falsch weitergegeben. Deshalb bestätigt der Mensch, was gilt.
- Ob die Antworten dadurch messbar besser werden, haben wir noch nicht untersucht. Bisher ist es eine Beobachtung aus dem Alltag.

## Wie viel gibt man frei?

Was zu Hause passiert, kann der Nutzer selbst regeln und nachprüfen. Was beim Anbieter der KI mit den Daten geschieht, kann er nicht nachprüfen. Er kann nur dessen Zusagen lesen und vertrauen. **Das ist die Schwachstelle dieses Weges.**

Wer sie ganz schließen will, sperrt den Zugang. Dann ist aber auch der flüssige Ablauf weg. Dazwischen gibt es Stufen:

| Stufe | Was hinausgeht |
|---|---|
| gesperrt | nichts, nur das lokale Modell |
| Weg 1 | einzelne Fragen ohne Gedächtnis |
| Weg 2, Vorlage | passende Einträge, die nicht als privat markiert sind |
| Weg 2, alles offen | passende Einträge, auch private |

Diese Abwägung muss jeder für sich treffen. Zero hat sich für die offene Stufe entschieden. Seine Begründung: Die Arbeit mit KI war ihm zu zäh, weil er ständig ausgebremst wurde. Jetzt passt sie sich seinem Tempo an. Das Risiko kennt er und nimmt es in Kauf. Viele Menschen geben in sozialen Netzwerken ohnehin weit mehr von sich preis, und zwar vor aller Augen.

Zwei Dinge sollte man vorher bedenken:

- **Im Gedächtnis stehen auch andere.** Familie und Freunde haben diese Entscheidung nicht getroffen. Für ihre Angelegenheiten gibt es die Markierung `privat` und die Sperrliste.
- **Die Einstellungen beim Anbieter ansehen:** Wie lange werden Gespräche aufbewahrt, und werden sie zum Training verwendet?

## Lokal, gemischt oder beides?

| | Nur lokal | Mit Weg 1 | Mit Weg 2 |
|---|---|---|---|
| Daten verlassen das Haus | nein | nur die einzelne Frage | Nachricht und bis zu fünf Einträge |
| laufende Kosten | Strom | Cent-Beträge je Frage | Abo oder Verbrauch beim Anbieter |
| schwere Technikfragen | schwach | gut | gut |
| kennt den Nutzer | ja | nein | ja |

## Nachbauen

Die Vorlage liegt in [`fremd-ki/`](../fremd-ki/) und ist für Claude Code geschrieben, weil es dort einen Haken gibt, der vor jeder Nachricht läuft. Bei anderen Programmen braucht man eine ähnliche Stelle.

1. `fremd-ki/nachschlagen.pl` und `fremd-ki/nachschlagen.py` in einen Ordner auf dem PC legen.
2. SSH-Zugang mit Schlüssel zum Gedächtnis-Server einrichten. Dort muss `~/jarvis` mit `jarvis.py` und der `venv` liegen.
3. Die Adresse über die Umgebungsvariable `NACHSCHLAGEN_ZIEL` setzen oder oben im Programm eintragen.
4. Den Abschnitt aus `fremd-ki/settings.beispiel.json` in die `settings.json` von Claude Code übernehmen. **Vorher eine Kopie der Datei anlegen.**
5. Von Hand probieren, bevor die KI es benutzt: `echo '{"prompt":"Was weißt du über mein Auto?"}' | perl nachschlagen.pl`. So sieht man genau, was hinausginge.

**Empfehlung:** Zuerst alles Vertrauliche als `privat` markieren, dann einschalten. Nicht umgekehrt.
