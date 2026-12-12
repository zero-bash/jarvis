#!/bin/sh
# Startet die Jarvis-Chatseite, falls sie nicht läuft (cron: @reboot und alle 5 Minuten).
cd /home/alex/jarvis || exit 1
exec /usr/bin/flock -n /tmp/jarvis-chat.lock \
  /home/alex/jarvis/venv/bin/python /home/alex/jarvis/chat/jarvis_chat.py >> /home/alex/jarvis/chat/protokoll.txt 2>&1
