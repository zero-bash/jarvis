# Änderungsprotokoll – Jarvis

Kurz und mit Datum: was geändert wurde, warum, und was es gebracht hat.
Keine Adressen, Passwörter oder privaten Inhalte. Wird später als CHANGELOG ins Repository übernommen.

## 2026-12-31 – Startseite neu

- **Startseite neu:** Weg, Kurswechsel vom 30.12., Stand; alter Weg nach [docs/STAND-BIS-20261229.de.md](docs/STAND-BIS-20261229.de.md) (englisch: [docs/STAND-BIS-20261229.md](docs/STAND-BIS-20261229.md)).

## 2026-12-27 – Fallbericht

- **Neuer Fallbericht:** [Wenn eine KI nicht merkt, dass ihr Gedächtnis fehlt](docs/BERICHT-gedaechtnis-fehlt-20261227.md) – der 20.12. ohne Arbeitsnotizen, die Zahlen, was seitdem geändert ist und das freihändige Reden.

## 2026-12-23 – Weckwort-Empfehlung geändert

- **Empfohlen ist jetzt „Okay Nabu“ statt des eigenen Modells „Jarvis“** ([Erfahrungen](docs/WECKWORT.md), Deutsch und Englisch). *Warum:* Das selbst trainierte „Jarvis“ war launisch, „Hey Jarvis“ sprang wahrscheinlich auch bei bloßer Namensnennung an, und ein vergessenes zweites Weckwort brachte zusätzliche Fehlauslösungen. Wer nachbaut, soll sich die Tage der Fehlersuche sparen.

## Ausblick (Stand 14.12.2026)

### Idee für später: der Mittler als kostensparender Vorschalter
Jarvis arbeitet als **Vorschalter vor einer großen KI**. Das kleine lokale Modell beantwortet alles, was es selbst kann, kostenlos zu Hause: Licht, Termine, Erinnerungen und Allgemeinwissen über die Internetsuche. Nur schwere Technikfragen gehen an ein großes Modell, und zwar kurz gehalten. Hinaus geht nur die einzelne Frage, das Gedächtnis bleibt immer lokal.

Für Home Assistant gibt es bereits offizielle Integrationen großer Anbieter. Dort trägt man den API-Schlüssel ein, und jede Frage geht hinaus und wird bezahlt. Diese Integrationen haben keine Weiche, kein lokales Gedächtnis und keinen Ja/Nein-Knopf. Geplant ist, den Mittler später als **installierbaren Baustein** anzubieten: Schlüssel eintragen, Anbieter wählen, fertig. Gedächtnis und Regeln bleiben gleich, der Anbieter ist austauschbar. So können andere ihn nachrüsten, ohne an der Konsole zu basteln.

## 2026-12-20 – Wochenstand

Die folgenden Punkte laufen bei uns. Im Repository liegen davon bisher die drei Berichte, die Vorlage für die zweite KI und der Abspieldienst für die Bluetooth-Box. Der Code für Musiksuche, Würfel und Besuchsmodus folgt, sobald er bereinigt ist.

### Der Grundsatz auf der Startseite
- Auf der Startseite steht jetzt, wozu das Projekt da ist und wie mit einem gespeicherten Gedächtnis umgegangen werden soll. *Warum:* Die Technik erklärt nur das Wie. Wem die Erinnerungen gehören und wer sie löschen darf, muss vorher klar sein.

### Eine zweite KI am selben Gedächtnis
- **Automatisches Nachschlagen:** Arbeitet der Nutzer am PC mit einer großen KI, legt ein kleines Programm bei jeder Nachricht bis zu fünf passende Erinnerungen dazu, nur lesend. *Warum:* In langen Gesprächen wird der ältere Teil zusammengefasst, Einzelheiten gehen verloren, und die KI reimt sich den Rest zusammen. Jetzt sieht sie nach, statt zu raten ([Bericht](docs/FREMD-KI.md), [Vorlage](fremd-ki/)).
- **Liste zum Nachsehen:** Auf dem eigenen PC steht zu jeder Nachricht, welche Einträge mitgegangen sind.
- **Offen gesagt:** Diese Einträge verlassen das Haus. Die Vorlage lässt deshalb alles weg, was als privat markiert ist.

### Ausblick
- **Vom Gedächtnis zum Lebensassistenten:** Konzept, wie ein früh gefülltes Erfahrungsgedächtnis Menschen später helfen könnte, deren eigenes nachlässt. Mit Anforderungen, offenen Fragen und Grenzen, noch nicht gebaut ([Konzept](docs/LEBENSASSISTENT.md)).

### Der Türwächter: die Anlage passt auf
- **Tür-Überwachung per Funk:** Ein Türkontakt am Router meldet, wenn die Haustür eines Angehörigen aufgeht. Nachts klingelt ein Haustelefon, am Tag kommt eine stille Nachricht. Ohne Kamera und ohne Cloud-Dienst für die Erkennung ([Bericht](docs/TUERWAECHTER.md)).
- **Lücke gefunden und geschlossen:** Die Abfrage alle zehn Sekunden übersah kurze Öffnungen (1 von 10 erkannt). Der neue Türwächter fragt jede Sekunde: 10 von 10.
- **Türprotokoll:** Uhrzeit, Dauer und was die Anlage getan hat, als Seite in Home Assistant.
- **Tägliche Selbstprüfung:** grün „Türalarm okay“, rot „Türalarm Problem“. *Lehre:* Ein stiller Alarm kann auch ein kaputter sein.

### Eigene Musik statt Streaming
- **Musik aus dem eigenen Archiv:** „Spiele Musik von …“, „Spiele Blues“, Alben und Playlists kommen zuerst aus Jellyfin im Heimnetz. Dazu Zufall, Wiederholen und eine kleine Steuerleiste im Browser.
- **Bluetooth-Box statt Echo in der Werkstatt:** Über den Echo ging jeder Befehl durch Amazons Wolke, mit Verzögerung und Obergrenze. Jetzt spielt eine Bluetooth-Box direkt vom eigenen Server: Ton nach etwa einer Sekunde, „Stopp“ sofort, ohne Internet. *Lehre:* Das Knacken beim Liedwechsel kam vom eigenen Programm, nicht vom Funk ([Bericht](docs/BLUETOOTH-BOX.md), [Code](bluetooth-box/)).
- **Auch Gäste dürfen Musik:** Nach dem Weckwort nimmt der PC Musikwünsche von jeder Stimme an, alles Private bleibt dem Hauptnutzer vorbehalten. *Ursache:* Jarvis hielt eine zweite Person für den Fernseher und verwarf ihren Wunsch. *Stand:* offline geprüft, im Alltag noch nicht bestätigt.

### Im Alltag gelernt
- **Besuchsmodus:** „Besuch ist da“, und auch der Hauptnutzer wird wie ein Gast behandelt. So plaudert Jarvis vor anderen nichts aus.
- **Eigenes Echo:** Ein Mikrofonwürfel hörte die Antwort des Lautsprechers und antwortete sich selbst. Jarvis erkennt jetzt seine eigenen Sätze.
- **„Warum hast du das gesagt?“** Jarvis nennt die Quelle seiner letzten Antwort, statt sich eine Begründung auszudenken.
- **Keine erfundenen Timer:** „Der Timer läuft“ sagt Jarvis nur noch, wenn wirklich einer gestellt wurde.

## 2026-12-15 (2) – Schneller, ehrlicher Rückblick, Knöpfe für Widersprüche

Heute hat der Nutzer alle fertig gemeldeten Bausteine einzeln per Stimme geprüft. Dabei kamen Fehler heraus, die kein automatischer Test gezeigt hatte.

- **Rückblick ohne Erfindungen:** „Was haben wir gestern gemacht?“ beantwortete das Modell mit einer frei erfundenen Geburtstagsfeier. *Ursache:* Die richtigen Einträge waren gefunden, aber die Regel für Sport und Nachrichten reagierte auf das Wort „gestern“ und warf sie weg. *Jetzt:* Es zählen nur Einträge genau dieses Tages. Gibt es keine, sagt Jarvis das, ohne das Modell zu fragen. *Lehre:* Erfundenes landet im Verlauf und wird später als Tatsache weitererzählt, deshalb auch dort aufräumen.
- **„Was habe ich dich heute gefragt?“** kommt wörtlich aus dem Sprach-Tagebuch, auf Wunsch zu einem Thema. Gäste bekommen keine Auskunft.
- **Merksätze werden geprüft:** Das Modell hatte eine „Version 1.2“ erfunden, weil die Anweisung immer eine Version verlangte. Jetzt müssen Zahlen, Versionen und Befehle wörtlich im Gespräch stehen, sonst wird der Satz nicht vorgeschlagen.
- **Knöpfe zur Traumphase:** Das Chatfenster zeigt widersprüchliche Erinnerungen mit „Neu gilt“, „Alt gilt“, „Beide stimmen“ und „Beides falsch“ (mit Feld für den richtigen Satz). Alles lässt sich rückgängig machen, gelöscht wird nichts.
- **Vorspann umgeordnet:** Feste Regeln stehen vorn, Uhrzeit und Erinnerungen hinter der Frage. *Warum:* Ollama muss dann nur neu lesen, was sich geändert hat. *Ergebnis im Offline-Test:* Vorlauf 4,2 → 1,7 Sekunden, Antworten gleich gut.
- **Einbettung auf dem Prozessor:** bge-m3 braucht dort rund 40 ms und verdrängt das Sprachmodell nicht mehr von der Grafikkarte.
- **Grafikspeicher mit zwei Modellen auf einer 12-GB-Karte:** `OLLAMA_FLASH_ATTENTION=1`, `OLLAMA_KV_CACHE_TYPE=q8_0` und `LLAMA_ARG_FIT_TARGET=512` bringen 36 von 37 Schichten auf die Karte.
- **Lasttest mit der neuen Stimme:** sehr lange Anfrage (über 12.000 Token), Stimme und Einbettung gleichzeitig: Spitze 11,4 von 12 GB, 73 °C, kein Fehler. Diese Extremanfrage dauerte 41 Sekunden, im Alltag kommt sie so nicht vor.
- **Sprache:** Nachfragen mit „sie“ oder „er“ beziehen sich auch auf Tiere und Dinge, Abkürzungen bleiben groß, vergangene Termine stehen in der Vergangenheit, „Exit“ beendet das Gespräch, Spielpläne werden in ganzen Sätzen vorgelesen.
- **Anzeige:** Nach dem Neuladen der Satelliten-Seite blieb der Zustand auf „denken“ hängen und löste eine falsche Warnung aus. Behoben.

**Beim Aktualisieren:** `database/ergaenzung.sql` noch einmal einspielen (neue Spalte für „Beides falsch“).

## 2026-12-15 – Zweite Grafikkarte, neue Stimme, Traumphase
Der Code dazu ist enthalten: `proxy/gedaechtnis_proxy.py` (Wikipedia, Werkliste, Gastrolle), `proxy/traumphase.py`, `proxy/freie_termine.py`, `homeassistant/timer.yaml`. Neue Tabellen: `database/ergaenzung.sql` nach `schema.sql` einspielen.

- **Zweite Grafikkarte:** Whisper läuft jetzt auf einer gebrauchten GTX 1060 (6 GB) in einem eigenen Container. Auf der RTX 3060 ist dadurch Platz für die Stimme Qwen3-TTS. Minimum und Komfort stehen in der README.
- **Neue Stimme:** Qwen3-TTS klingt natürlicher, der erste Ton kommt nach 0,24 s statt 0,07 s. Die alte Stimme bleibt als Reserve.
- **Traumphase:** Nachts sucht das lokale Modell nach Widersprüchen und schlägt Schlussfolgerungen vor. Gültig wird nur, was der Mensch bestätigt ([Bericht](docs/TRAUMPHASE.md)).
- **Fäden:** 121 vorgeschlagene Verknüpfungen durchgesehen, 87 bestätigt, 34 aussortiert.
- **Wikipedia zuerst:** Sachfragen beantwortet Jarvis aus der deutschen Wikipedia, erst danach kommt die Internetsuche. *Warum:* Aus gemischten Suchtreffern hatte das Modell falsche Lebensdaten genannt.
- **Küchen-Satellit:** Atom Echo mit eigener Firmware ([Anleitung](docs/anleitungen/atom-echo-kuechensatellit.md)).
- **Gastrolle:** Fremde Stimmen dürfen Wetter, Wissen, Timer und Musik nutzen, aber weder das persönliche Gedächtnis noch den Mittler. *Lehre:* Nur „privat“ markierte Erinnerungen auszufiltern reicht nicht. Jetzt fällt für Gäste alles weg, was den Nutzer betrifft.
- **Timer:** bis zu drei gleichzeitig, mit Namen („20 Minuten für die Nudeln“) und auch in Stunden.

## 2026-12-14 – Zeitmessung und Einbindung des Mittlers
- **Mittler eingebunden:** Proxy (Weiche, Rückblick), Chatseite (Ja/Nein-Kasten, Fenster-Signal, Erfahrungs-Kasten „Ins Gedächtnis / Verwerfen“, Projekte ablegen) und Overlay (Fenster öffnet sich sofort über Home Assistant).
- **Zeitmessung je Station** (Idee aus einem Zweitgutachten): Der Satellit meldet Whisper, Denken bis zum ersten Wort, Denken gesamt, Stimme und Zeit bis zum Ton; der Proxy misst Gedächtnissuche und erstes Wort des Modells. Monotone Zeitstempel, nur Zahlen, `proxy/zeitmessung_auswerten.py` gibt jeden Abend Anzahl, Durchschnitt, Median und 95. Perzentil aus. Dafür braucht die Satelliten-Karte eine Zeile: vor ihrem Ereignis-`switch` wird `window.__jzeit(ereignis, daten)` aufgerufen.
- **Lasttest auf der RTX 3060 (12 GB):** Sprachmodell mit über 7.000 Token Eingabe, Whisper und 20 Embeddings gleichzeitig → Spitze **10,3 von 12 GB**, 100 % Last, 170 W, 68 °C. Die Reserve von rund 2 GB hält.
- **Entwicklungsziel festgelegt:** Alles muss auf einer bezahlbaren 12-GB-Karte laufen; für Fachfragen gibt es den Mittler statt teurerer Hardware.

## 2026-12-14 – Der Mittler: Jarvis fragt eine große KI, nur wenn es nötig ist

**Idee:** Das kleine lokale Modell bleibt der Chef im Haus. Nur schwere Technikfragen (Programmieren, Befehle, Mathe, Zustand der eigenen Rechner) gehen an ein großes Modell, hier Claude über die offizielle API. Alles andere bleibt zu Hause und kostet nichts.

- **Weiche** (`proxy/mittler.py`): feste Regeln entscheiden, was hinausgeht. Wetter, Sport, Termine, Alltag, einfaches Rechnen und Privates bleiben immer lokal. Nur die Stimme des Hauptnutzers darf das große Modell nutzen, Gäste nie, im Privatmodus nie.
- **Nur die Frage geht hinaus:** keine Erinnerungen, keine Namen. Jede Anfrage wird mit Zeit und Tokens protokolliert. Der Schlüssel liegt in einer Datei mit Rechten 600, ohne hinterlegte Zahlungskarte ist das Guthaben die harte Kostengrenze.
- **Kurze Antworten:** ein Satz zum Vorlesen plus ein Codeblock, nur für die genannte Version. Das kostet etwa einen halben Cent pro Frage.
- **Fenster öffnet sich sofort:** Geht eine Sprachfrage an das große Modell, öffnet sich über der Home-Assistant-Seite automatisch ein Chatfenster mit der wörtlichen Antwort, damit Code gegengelesen und per Drag and Drop übernommen werden kann.
- **Ja/Nein-Knopf** (`proxy/haende.py`): Das große Modell darf einen Befehl nur *vorschlagen*. Ausgeführt wird erst nach einem Klick auf „Ja“, nie per Stimme. Phase 1 erlaubt nur lesende Befehle aus einer festen Liste (df, free, uptime, systemctl status …), ohne Shell und als eigener eingeschränkter Benutzer mit sudo-Regel nur für diese Programme. Jeder Befehl wird protokolliert.
- **Rückblick:** „Wo waren wir?“ oder „Was hat Claude zu … gesagt?“ beantwortet Jarvis selbst aus dem Chat, ohne das große Modell.
- **Erfahrungsgedächtnis:** Nach jeder Antwort formuliert das lokale Modell höchstens einen Merksatz, zum Beispiel welche Version genutzt wird und wie der Befehl dort heißt. Der Satz ist zunächst **ungültig**. Erst ein Klick auf „Ins Gedächtnis“ macht ihn gültig und verknüpft ihn mit dem Projekt. So lernt das System nur, was der Mensch abgesegnet hat.
- Grundsatz dahinter: **Sicherheit vor Effizienz. Effizienz ist der Wunsch, Sicherheit ist die Pflicht.**

Eingebunden in Proxy, Chatseite und Overlay (siehe Eintrag „Zeitmessung und Einbindung“).

## 2026-12-14 – Größeres Sprachmodell
- **qwen3:8b statt qwen3:4b-instruct** auf derselben RTX 3060 (12 GB), merklich flüssiger und genauer. Alle Teile nutzen dasselbe Modell mit demselben Kontext, sonst lädt Ollama bei jedem Wechsel neu.

## 2026-12-13 – Gedächtnis-Fäden, Termine, Haus
- **Fäden:** Neue Erinnerungen bekommen automatisch bis zu drei *vermutete* Verknüpfungen zu ähnlichen alten. Benutzt werden sie erst nach Bestätigung durch den Menschen. Es gibt einen Notschalter, und die Fäden sind im Gehirn sichtbar.
- **Termine:** freie Erkennung („nächsten Dienstag um 10“), wiederkehrende Termine, Meldung eine Stunde vorher, feste Bestätigungssätze ohne Sprachmodell, Schutz gegen erfundene Termintitel.
- **Sprache:** schnelles Tschüss, Zuhören erst nach der Begrüßung, kürzere Ruhezeit nach dem Neuladen.
- **Sport:** Uhrzeiten richtig, bei kommenden Spielen kein erfundenes Ergebnis.
- **Haus:** Wächter für eine Steckdose, Licht-Aufgabe repariert, USB-Platte wird automatisch eingehängt, Spieleserver mit mehr Speicher.

## 2026-12-12

### Musik
- **Playlists per Name:** „Spiel meine Playlist Crossover“ sucht die Playlist in den eigenen Spotify-Playlists und startet sie.
  *Warum:* Bisher startete nur „irgendeine“ Musik. *Ergebnis:* funktioniert; Home Assistant meldet Erfolg/Nicht-gefunden an Jarvis zurück.
- **Rückmeldung statt Geplapper:** Klappt es, bleibt Jarvis still; sonst nur „Hab ich nicht gefunden.“ oder „Kann ich nicht ausführen.“
- **Namensliste im Protokoll:** Die gefundenen Playlist-Namen werden protokolliert, damit Verhörer schnell auffallen.
- **Ducking:** Beim Zuhören wird Spotify automatisch leiser und danach wieder lauter. *Ergebnis:* bestätigt.
- **Nächstes/vorheriges Lied im Gespräch:** „nächstes Lied“, „weiter“, „überspringen“, „zurück“ schalten Spotify direkt weiter, still,
  und werden nicht mehr als Playlist-Wunsch gedeutet.

### Betrieb
- **Neuladen statt Neustart:** Kleines Programm, das nur bestimmte Bereiche von Home Assistant neu lädt
  (Automationen, Skripte, Vorlagen …), vorher die Konfiguration prüft und bei Fehlern abbricht. Eigener, nur dafür genutzter Zugangsschlüssel.
  *Warum:* Jeder Home-Assistant-Neustart unterbricht das ganze Haus. *Ergebnis:* Änderungen ohne Neustart.
- **Lehre:** „Successful config (partial)“ bei der Konfigurationsprüfung ist ein Fehler, keine Erfolgsmeldung
  (ein Anführungszeichen-Fehler hatte kurz alle REST-Befehle lahmgelegt).
- **Satellit-Wächter:** Springt das Satelliten-Fenster (Voice Satellite) auf eine andere Seite (z. B. „Übersicht“), wird es nach zwei Minuten
  automatisch neu gestartet; jeder Eingriff wird protokolliert. Läuft im bestehenden Klingel-Wächter mit, einmal pro Minute, praktisch keine Last.
  *Warum:* Auf der falschen Seite hört Jarvis kein Weckwort.

### Gedächtnis und Kalender
- **Datums-/Kalender-Regel:** Fragen zu heute, morgen, Woche, Wochentag, Datum, Geburtstag, Termin, „was steht an“ gehen zuerst
  ins eigene Gedächtnis, dann in den Kalender (inkl. täglicher Erinnerungen) – nie zuerst ins Internet. Das echte Datum wird mitgegeben.
  *Ergebnis:* richtiger Wochentag, Termine und tägliche Erinnerungen werden genannt.
- **Geburtstage:** Bei Geburtstagsfragen bekommt Jarvis alle bekannten Geburtstage aus dem Gedächtnis mit (Suche per Name und Rolle).
  Unbekannte Geburtstage: ehrliches „Das weiß ich noch nicht“ statt eines erfundenen Datums.
- **Ehrlichkeit:** Jarvis behauptet nie, unehrlich gewesen zu sein; auf den Vorwurf antwortet er mit einer festen, ehrlichen Rückfrage.

### Internetsuche
- **Sport und Nachrichten:** immer Internetsuche, nur frische Treffer (letzte Woche), relative Angaben („gestern“) werden zum echten Datum.
  Solche Funde werden nicht als Erinnerung gespeichert (veralten sofort). Persönliche Interessen fließen in die Suche ein.
- **Flunker-Sperre:** Kommen die gefragten Namen in keinem Suchtreffer vor, antwortet Jarvis „Dazu finde ich nichts Gesichertes.“
  statt zu raten.
- **Namensfilter:** Private Namen werden aus Suchbegriffen entfernt, bevor eine Anfrage ins Internet geht.
- **Kein Merken persönlicher Funde:** Internetfunde zu persönlichen Fragen und Geschenkideen werden nicht als Erinnerung abgelegt.
- **Verhörer-Korrekturen** für Sportbegriffe und Spielernamen.

### Aussprache
- **KI → „Ka-I“** (bestätigt), **Atom** und Zusammensetzungen mit langem „o“ (Ohrtest steht aus).
