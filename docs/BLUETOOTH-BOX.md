# Musik in der Werkstatt: Bluetooth-Box statt Echo

*Praxisbericht, Stand 20.12.2026*

In der Werkstatt stand ein Echo Dot. Jarvis sollte ihn nur als Lautsprecher benutzen: Ein kleines Mikrofon (Atom Echo) hört zu, Jarvis sucht das Lied im eigenen Archiv, der Echo spielt es ab. Das ging, aber nicht zuverlässig. Jetzt spielt eine gewöhnliche Bluetooth-Box, und kein Befehl verlässt mehr das Haus.

## Woran es mit dem Echo hakte

Jeder Befehl an den Echo macht einen Umweg über Amazon: „Stopp“ geht aus der Werkstatt ins Internet und wieder zurück. Dafür gibt es eine Obergrenze. Bei uns lehnte Amazon etwa ab acht Befehlen in zwei Minuten ab („Too Many Requests“).

Das ist schnell erreicht. Damit Jarvis einen versteht, muss die Musik beim Zuhören kurz anhalten und danach weiterlaufen. Das sind schon zwei Befehle pro Satz, dazu kommt der eigentliche Wunsch.

| | Echo über Amazon | Bluetooth-Box |
|---|---|---|
| Ton nach dem Musikwunsch | etwa 3 Sekunden | etwa 1 Sekunde |
| „Stopp“ | einmal 9 Sekunden, später bis zu 25 oder abgelehnt | sofort |
| Grenze für Befehle | etwa 8 in 2 Minuten | keine |
| Internet nötig | ja | nein |
| Konto, Skill, Anmeldung | ja | nein |

*Das sind einzelne Messungen aus einem Nachmittag an unserer Anlage, kein Labortest.*

## So ist es aufgebaut

```
Mikrofonwürfel ──WLAN──► Jarvis ──► kleine virtuelle Maschine ──Bluetooth──► Box
                                     mit USB-Bluetooth-Stick
```

- **Bluetooth-Stick:** ein einfacher CSR8510 (Bluetooth 4.0), am Server eingesteckt.
- **Virtuelle Maschine:** Debian 13 mit `bluez`, `bluez-alsa-utils` und `ffmpeg`. Sie bekommt nur den Stick durchgereicht. Geht dort etwas schief, bleibt der Rest des Servers unberührt.
- **Abspieldienst:** [`bluetooth-box/boom.py`](../bluetooth-box/boom.py), ein einzelnes Python-Programm ohne Zusatzpakete. Befehle nimmt er nur vom Gedächtnis-Server an und nur mit Schlüssel.

Auch Jarvis' Stimme kommt über die Box: Die Musik wartet, bis er ausgeredet hat, und läuft dann weiter.

## Was wir dabei gelernt haben

**Erst messen, dann kaufen.** Wir haben zuerst nur die Empfangsstärke geprüft. An der Rückseite des Servers waren es etwa −78 dB, mit einer USB-Verlängerung rund fünf Meter näher an der Werkstatt −75 dB. Ein zweiter Stick mit zwei Antennen war nicht besser (−80 dB).

**Knacken kam nicht vom Funk.** Bei jedem Liedwechsel knackte es. Ursache war unser Programm: Es schloss den Tonstrom und öffnete ihn neu. Jetzt läuft ein durchgehender Strom, zwischen den Liedern wird Stille gesendet. Das Knacken ist weg.

**Ein kleiner Puffer macht „Stopp“ schnell.** Was schon im Puffer liegt, spielt die Box noch ab. Deshalb ist er knapp gehalten, und die Musik wird kurz ausgeblendet.

**Die Box darf verschwinden.** In einer Werkstatt wird der Strom abgeschaltet. Der Dienst verbindet sich von selbst neu. War die Box länger als 20 Sekunden weg, fängt die Musik nicht von allein wieder an.

**Das Mikrofon bleibt die schwache Stelle.** Die Box hat das Abspielen gelöst, nicht das Zuhören. Ein Mikrofonwürfel für 20 Euro versteht in einer Werkstatt nicht alles.

## Grenzen

- Die Anlage läuft erst seit dem 19.12.2026. Langzeiterfahrung fehlt.
- Bluetooth reicht nicht überall hin. Bei uns liegt die Werkstatt in der Nähe des Servers, für andere Stockwerke taugt der Weg nicht.
- Die Box ist an den Stick gebunden. Koppelt sich ein Handy dazwischen, kann sie besetzt sein.
- Eine Box, ein Raum. Gleichzeitige Musik in mehreren Räumen kann der Dienst nicht.

## Nachbauen

1. Stick einstecken und an die virtuelle Maschine (oder einen Raspberry Pi) durchreichen.
2. `apt install bluez bluez-alsa-utils ffmpeg`. Den mitgelieferten Dienst `bluealsa-aplay` abschalten, sonst streiten sich zwei Programme um den Ton.
3. Box in den Kopplungsmodus setzen, dann mit `bluetoothctl`: `scan on`, `pair <Adresse>`, `trust <Adresse>`, `connect <Adresse>`.
4. `bluetooth-box/boom.py` nach `~/boom/` legen und `einstellungen.beispiel.json` als `einstellungen.json` daneben. Adressen und einen eigenen langen Schlüssel eintragen, Rechte auf 600 setzen.
5. `boom.service` einrichten und starten.

**Was noch fehlt:** Der Dienst holt die Lieder bei einer Adresse `quelle/lied/<Kennung>` ab. Unsere Gegenstelle dafür ist eng mit dem Musikarchiv (Jellyfin) verbunden und noch nicht bereinigt. Wer nicht warten möchte, kann dort jeden kleinen Webserver einsetzen, der zu einer Kennung aus 32 Zeichen (0–9, a–f) eine Musikdatei liefert.

Eine Liste startet so:

`POST /spielen` mit `{"nr": 1, "titel": [{"id": "<Kennung>", "name": "Titel"}]}` und dem Kopf `X-Schluessel`. Weitere Befehle über `POST /befehl`, zum Beispiel `{"befehl": "stopp"}`, `weiter`, `zurueck`, `mischen`.
