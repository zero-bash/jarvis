# Der Türwächter: wenn das Haus aufpasst, statt nur Licht zu schalten

*Praxisbericht, Stand 19.12.2026*

Viele denken bei einem Sprachassistenten an Licht, Musik und Timer. Dieser Bericht zeigt etwas anderes: Dieselbe Anlage passt auf einen Menschen auf.

## Worum es geht

Ein Angehöriger soll nachts nicht unbemerkt allein aus dem Haus gehen. Am Tag kommen und gehen dagegen Familie und Helfer, da soll niemand aufgeschreckt werden. Gesucht war eine Lösung ohne Kamera, ohne Cloud-Dienst und ohne monatliche Gebühr.

## So arbeitet er

```
Funk-Türkontakt ──DECT──► Router ──► Türwächter (kleines Programm, fragt jede Sekunde)
                                          │
              ┌───────────────────────────┼──────────────────────────┐
              ▼                           ▼                          ▼
     nachts: Haustelefon         am Tag: stille Nachricht    immer: Türprotokoll und
     klingelt, mit Namen         aufs Handy                  Hinweis am Bildschirm
     im Display
```

- **Nachts** klingelt ein Telefon im Haus. Im Display steht, worum es geht. Niemand muss dafür ein Handy am Bett haben.
- **Am Tag** kommt nur eine stille Nachricht.
- **Das Türprotokoll** zeigt, wann die Tür aufging, wie lange sie offen war und was die Anlage getan hat. Anhand der Uhrzeit erkennt die Familie meist selbst, wer es war, und muss nicht jedes Mal nachsehen.
- **Jeden Abend prüft sich die Anlage selbst:** Meldet sich der Türkontakt? Hat die Batterie genug Ladung? Ist das Telefon erreichbar? Danach steht am Bildschirm grün „Türalarm okay“ oder rot „Türalarm Problem“. Kommt gar kein Ergebnis, wird es von selbst rot.
- **Zwei Wege:** Fällt der Türwächter aus, meldet Home Assistant die Tür weiterhin auf dem alten, langsameren Weg.

## Was wir dabei gelernt haben

**Die erste Fassung hatte eine Lücke.** Home Assistant fragte den Türkontakt nur etwa alle zehn Sekunden ab. Wer schnell hindurchging, wurde nicht bemerkt. Aufgefallen ist das im Alltag, nicht im Test.

| Zehnmal die Tür auf und zu, je 3 bis 11 Sekunden | erkannt |
|---|---|
| alte Abfrage über Home Assistant | 1 von 10 |
| neuer Türwächter, Abfrage jede Sekunde | 10 von 10 |

Der Router merkt sich außerdem den Zeitpunkt der letzten Änderung. Deshalb fällt auch eine Öffnung auf, die genau zwischen zwei Abfragen liegt.

Weitere Lehren:
- **Ein Alarm, der zu oft kommt, wird abgeschaltet.** Nach jeder Öffnung gilt deshalb eine Minute Ruhe, und nachts klingelt es nur einmal, auch wenn beide Wege dieselbe Öffnung melden.
- **Stille ist kein Beweis.** Ein Alarm, der nie etwas sagt, kann in Ordnung oder kaputt sein. Deshalb die tägliche Selbstprüfung mit Grün und Rot.
- **Mit den Menschen planen, nicht nur mit der Technik.** Wann es klingelt, wo es klingelt und wer eine Meldung bekommt, hat die Familie entschieden.

## Datenschutz

Keine Kamera, kein Mikrofon, kein fremder Dienst für die Erkennung. Gespeichert wird nur, dass die Tür aufging, nicht, wer es war. Das Protokoll bleibt zu Hause. Einzig die Nachricht aufs Handy läuft über den Benachrichtigungsdienst des Handys.

Wer so etwas für einen anderen Menschen einrichtet, sollte es vorher mit ihm und der Familie besprechen.

## Grenzen

- Das ist **kein zugelassenes Notruf- oder Pflegesystem** und ersetzt keine Aufsicht.
- Bei Stromausfall oder wenn der Router ausfällt, meldet er nichts.
- Er sieht die Tür, nicht die Person.
- Das Klingeln ist nach dem Umbau vom 19.12. mit einem angekündigten Probealarm am Telefon geprüft. Einen echten nächtlichen Alarm gab es mit der neuen Fassung noch nicht.

## Was damit noch möglich ist

Der Aufbau ist immer gleich: ein Sensor, eine Regel, eine passende Meldung und eine Selbstprüfung. Nichts davon haben wir bisher gebaut, aber es ließe sich auf demselben Weg machen:

- Wassermelder im Keller, der nachts das Telefon klingeln lässt
- Gefrierschrank, der sich meldet, bevor alles auftaut
- Fenster, die beim Verlassen des Hauses noch offen stehen
- Herd oder Maschine, die ungewöhnlich lange läuft
- „War heute schon jemand da?“ als Frage an den Assistenten, beantwortet aus dem Protokoll

Die Grenze liegt weniger bei der Technik als bei der Frage, was im eigenen Haus sinnvoll ist und womit sich alle wohlfühlen.
