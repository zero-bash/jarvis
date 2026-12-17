# Wie JARVIS entsteht: Arbeitsweise zwischen Mensch und KI

Stand 17.12.2026. Erfahrungsbericht, kein wissenschaftlicher Nachweis.

## Warum dieser Abschnitt

JARVIS untersucht, ob ein lokales Sprachmodell durch ein persönliches Erfahrungsgedächtnis besser hilft. Nebenbei ist etwas Zweites entstanden: eine Arbeitsweise, in der ein Mensch und eine KI (Claude) gemeinsam ein technisches System bauen, flüssiger und mit weniger Verschwendung als bisher üblich, ohne dass der Mensch die Entscheidung abgibt.

Das ist kein Nachweis, sondern ein Erfahrungsbericht eines einzelnen Anwenders. Er soll anderen zeigen, wie man es nachbauen kann.

## Rollen

- **Mensch (Zero):** Ziel, Ideen, Erfahrung, Urteil, Verantwortung. Entscheidet jede wichtige Änderung mit Ja oder Nein.
- **KI (Claude, über Claude Code am PC):** Analyse, Programmierung, Fehlersuche, Umsetzung, Protokoll.
- **Lokale KI (Jarvis):** das eigentliche Forschungsobjekt; läuft vollständig im eigenen Netz.

## Bausteine der Arbeitsumgebung

| Hindernis vorher | Lösung |
|---|---|
| Ständiges Tippen | Spracheingabe (Diktat) statt Tastatur |
| Augen ermüden vom Lesen | Claudes Antworten werden am PC mit der Stimme der lokalen KI vorgelesen |
| KI vergisst den Projektstand zwischen Sitzungen | Externes Gedächtnis: Merkdateien für Arbeitsregeln, Projektstand in der Jarvis-Datenbank, vollständiges Änderungsprotokoll |
| Code von Hand abtippen und übertragen | Claude führt Befehle selbst per SSH auf den eigenen Servern aus |
| Angst vor unkontrollierten Eingriffen | Feste Regeln: vorher Sicherung, Änderung ins Protokoll, Rückweg notiert; wichtige Schritte nur nach ausdrücklichem Ja im Chat |
| Fehler werden vertuscht oder vergessen | Fehler werden offen benannt und mit Lehre ins Protokoll geschrieben |

## Wie es entstanden ist

Nicht geplant, sondern Schritt für Schritt aus Zeros Fragen (Zero, 17.12.2026: „Der Captain sagt, wo es langgeht, und die Mannschaft rudert.“):

- „Können wir das mit einer Kurzwahltaste machen?“ → Stream-Deck-Tasten für Haustür, Not-Stopp, Stummschalten.
- „Kann ich dir Zugriff auf gewisse Systeme geben? Arbeitest du dann schneller?“ → SSH-Zugriff auf die eigenen Server, mit Freigabe im Chat: kürzere Wege, bessere Kontrolle, weniger Tippfehler als beim Abtippen von Code.
- „Kann ich dich hören?“ → Claudes Antworten werden am PC mit der Stimme der lokalen KI vorgelesen.

- „Du darfst auf unser Gedächtnis zugreifen.“ → Claude liest morgens selbst in der Jarvis-Datenbank (Projektstand, Gesprächsarchiv) nach, was gestern war, welche Fehler behoben und welche Fragen offen sind, statt Zero fragen zu müssen. Dasselbe Gedächtnis, das Jarvis nutzt, wird so auch Claudes Langzeitgedächtnis.

Ablauf im Alltag: Zero gibt die Richtung vor, Claude prüft den Stand selbst, schlägt vor und fragt bei allem Wichtigen „Go oder No-Go?“. Die letzte Instanz ist immer der Mensch. Dieser Ablauf ist innerhalb von etwa einer Woche (ab 10.12.2026) gewachsen, ohne Plan, aus dem Wunsch nach weniger Tippen und mehr Denken.

Zeros Beobachtung (17.12.2026): Die Schnittstelle zwischen Mensch, Maschine und gemeinsamem Gedächtnis, auf die das Projekt hinarbeiten wollte, ist auf einer anderen Ebene schon entstanden: Ein Gedächtnis, das Mensch, lokale KI und Claude gemeinsam nutzen. Zeros eigentliches Ziel war nicht nur eine klügere Maschine, sondern eine arbeitsfähige: „Ich will mit dem Kram arbeiten und mich nicht immer darüber aufregen, dass er vergisst, was ich gesagt habe.“ Dieses praktische Ziel ist im Zusammenspiel von Zero, Claude und Jarvis erreicht. Ehrliche Einschränkung: Ob das Gedächtnis auch die kleine lokale KI messbar besser macht, ist die eigentliche Forschungsfrage und noch offen.

Die Richtung kommt vom Menschen, die Umsetzung von der KI. Zur Mannschaft gehört auch, zu widersprechen, wenn der Kurs auf ein Riff zeigt.

## Grundregeln

1. Sicherheit vor Effizienz. Effizienz ist der Wunsch, Sicherheit die Pflicht.
2. Der Mensch entscheidet. Die KI schlägt vor, prüft und setzt um.
3. Jede Änderung: Sicherung, Protokolleintrag, Rückweg.
4. Ehrlich bleiben, auch bei schlechten Ergebnissen.
5. Nicht verzetteln: erst die Hauptfrage, dann Nebenwege.

## Was davon messbar ist (später)

Aus dem Änderungsprotokoll lassen sich ohne Zusatzaufwand ablesen: Entwicklungszeiten, Zahl der manuellen Eingriffe, Fehler und Korrekturaufwand. Eine Auswertung ist erst nach dem Gedächtnis-Vergleichstest (9.1.2027) geplant.

## Zum Nachbauen

Fertige Dateien zum Übernehmen:

- [windows/sag.ps1](../windows/sag.ps1): Vorlesen am PC über einen Wyoming-Sprachserver. Oben Adressen anpassen.
- [vorlagen/MEMORY-beispiel.md](vorlagen/MEMORY-beispiel.md): Inhaltsverzeichnis der Merkdateien (Claude Code liest es zu Beginn jeder Sitzung). Die Regel „nach jeder Antwort sag.ps1 starten“ steht dort, so kommt das Vorlesen zustande.
- [vorlagen/merkdatei-beispiel.md](vorlagen/merkdatei-beispiel.md): eine Merkdatei mit Regel, Grund und Anwendung.
- [vorlagen/aenderungsprotokoll-beispiel.md](vorlagen/aenderungsprotokoll-beispiel.md): so sieht ein Protokolleintrag aus, auch mit Fehler und Lehre.

Was wir benutzen (alles mit normaler Hardware, ohne Spezialwissen über KI):

1. **KI mit Werkzeugzugriff:** Claude Code (Desktop-App) auf dem eigenen PC. Sie darf Dateien lesen und schreiben und Befehle ausführen, aber nur innerhalb klarer Grenzen (siehe 5).
2. **Sprechen statt tippen:** Windows-Diktat (Win+H) oder die Diktierfunktion der App. Man denkt laut, die KI liest mit.
3. **Hören statt lesen:** Ein kleines PowerShell-Skript schickt jede Antwort an den eigenen Sprachserver (Wyoming-Protokoll, hier Qwen3-TTS auf der Grafikkarte) und spielt sie am PC ab. Nachts und im Privatmodus bleibt es stumm.
4. **Gedächtnis für die KI:**
   - Merkdateien mit Arbeitsregeln und Vorlieben (eine Datei pro Thema, ein Inhaltsverzeichnis), die die KI zu Beginn jeder Sitzung liest.
   - Ein Änderungsprotokoll (eine Textdatei): jede Änderung mit Uhrzeit, Grund, Sicherung und Rückweg.
   - Der Projektstand als Einträge in derselben Datenbank, die auch die lokale KI als Gedächtnis nutzt. Morgens liest die KI dort nach, statt zu fragen.
5. **Zugriff mit Leitplanken:**
   - SSH-Schlüssel nur für die eigenen Server, die der Mensch ausdrücklich freigibt.
   - Lesen darf die KI frei; wichtige Änderungen nur nach „Go“ im Chat.
   - Vor jeder Änderung eine Sicherung, danach ein Protokolleintrag mit Rückweg.
   - Passwörter tippt immer der Mensch selbst; Geheimnisse erscheinen nie im Chat.
6. **Kurzwege:** Stream-Deck-Tasten (oder Tastenkürzel) für häufige Dinge: Not-Stopp der Sprach-KI, Stummschalten, Haustür anzeigen.

So fängt man an (in dieser Reihenfolge, jeder Schritt bringt schon allein etwas):

1. KI-Werkzeug installieren und eine Merkdatei mit den eigenen Grundregeln anlegen.
2. Änderungsprotokoll einführen und von der KI konsequent führen lassen.
3. Diktat nutzen.
4. Vorlesen einrichten, wenn ein Sprachserver vorhanden ist.
5. Erst dann Server-Zugriff freigeben, mit den Leitplanken aus Punkt 5.

Wichtigste Lehre: Die Regeln sind wichtiger als die Technik. Ohne „Sicherheit vor Effizienz“, Sicherung, Protokoll und das letzte Wort beim Menschen wäre der schnelle Zugriff gefährlich statt hilfreich.
