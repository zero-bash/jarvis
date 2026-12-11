# Chatseite mit Diktieren

Eine schlichte Text-Chatseite für Jarvis, gedacht für längere Sachen, die man nicht vorlesen lassen will:
Skripte, Befehle, Notizen, Rezepte.

- **Projekte** links, darin beliebig viele Gespräche (wie bei bekannten Chat-Apps). Gespräche werden abgelegt, nicht gelöscht.
- **Projekt-Querblick:** Nennst du in einer Nachricht ein anderes Projekt („im Garten-Projekt hatten wir doch …“),
  sucht Jarvis in dessen Gesprächen. Ohne Nennung schaut er nur bei sehr ähnlichen Stellen in andere Gespräche.
- Jede Nachricht bekommt einen Bedeutungsvektor (bge-m3) und dazu die passenden Erinnerungen aus dem Gedächtnis.
- **🎤 Diktieren:** Klick startet die Aufnahme im Browser, zweiter Klick stoppt. Der Server schickt das Audio
  an Whisper (Wyoming-Protokoll), wendet die Korrekturliste an und schreibt den Text ins Eingabefeld.
  Nichts wird automatisch gesendet, du kannst erst korrigieren. Bis 15 Minuten am Stück.
- **Tägliche Erinnerung:** Knopf „Erinnerung erledigt“ bestätigt die tägliche Erinnerung aus `proxy/taegliche_erinnerung.py`.
- Enter = neue Zeile, Strg+Enter = senden. Jarvis antwortet hier nur schriftlich.

## Einrichten

1. `python chat/tabellen.py` legt die Tabellen an (mehrfach ausführbar).
2. In `proxy/.env` `WHISPER_HOST`/`WHISPER_PORT` (dein Wyoming-Whisper) und optional `NUTZER_NAME` setzen.
3. `chat/starten.sh` per cron starten (siehe Kopf der Datei). Der Dienst lauscht nur auf `127.0.0.1:8096`.
4. Davor einen Reverse-Proxy mit HTTPS setzen. Browser geben das Mikrofon nur über HTTPS frei.
   Beispiel für Caddy mit eigener Heimnetz-CA, nur für bestimmte Geräte:

```
:8446 {
	tls /pfad/zertifikat.crt /pfad/schluessel.key
	@fremd not remote_ip 192.168.1.50/32 192.168.1.51/32 127.0.0.1/32
	respond @fremd 403
	reverse_proxy 127.0.0.1:8096
}
```

Die Seite hat keine eigene Anmeldung. Schütze sie also über den Reverse-Proxy (erlaubte Geräte) und gib sie nie ins Internet frei.
In Home Assistant kann man sie als Webseiten-Dashboard einbinden; zum Diktieren die Seite aber direkt öffnen,
weil der eingebettete Rahmen das Mikrofon blockieren kann.
