#!/bin/sh
# Startet die Jarvis-Chatseite, falls sie nicht läuft. Beispiel für cron:
#   @reboot      /pfad/zu/jarvis/chat/starten.sh
#   */5 * * * *  /pfad/zu/jarvis/chat/starten.sh
# Erwartet die virtuelle Python-Umgebung unter ../venv ; die Einstellungen liest jarvis.py aus ../proxy/.env.
ORDNER=$(cd "$(dirname "$0")/.." && pwd) || exit 1
cd "$ORDNER" || exit 1
exec /usr/bin/flock -n /tmp/jarvis-chat.lock \
  "$ORDNER/venv/bin/python" "$ORDNER/chat/jarvis_chat.py" >> "$ORDNER/chat/protokoll.txt" 2>&1
