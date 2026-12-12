# Änderungsprotokoll – Jarvis

Kurz und mit Datum: was geändert wurde, warum, und was es gebracht hat.
Keine Adressen, Passwörter oder privaten Inhalte. Wird später als CHANGELOG ins Repository übernommen.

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
