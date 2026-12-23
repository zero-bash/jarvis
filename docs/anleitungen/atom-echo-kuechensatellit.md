# Günstiger Küchen-Satellit: M5Stack Atom Echo mit eigener Firmware

Stand: 14.12.2026. Erfahrungsbericht aus dem Projekt Jarvis.

Der Atom Echo (ESP32, rund 15 €) ist ein günstiges Mikrofon, mit dem man einen Sprach-Satelliten für Home Assistant ausprobieren kann. Das offizielle „Voice Preview Edition“-Gerät ist besser, aber oft schwer zu bekommen. Diese Anleitung beschreibt, was bei uns nötig war, und welche Stolperfallen wir gefunden haben.

## Was der Atom Echo kann und was nicht

- **Gut:** Er erkennt das Weckwort auf dem Gerät selbst (microWakeWord) und schickt die Sprache an Home Assistant. Er ist klein, sparsam und läuft über USB-Strom.
- **Schwach:** Der Lautsprecher ist winzig und leise. Wir lassen deshalb einen vorhandenen Echo-Lautsprecher (Alexa) in der Küche antworten, der Atom bleibt stumm.
- **Weckwort:** „Okay Nabu“ funktioniert mit deutscher Aussprache sehr zuverlässig. Das vorgefertigte „Hey Jarvis“ ist auf amerikanische Aussprache trainiert und hat bei uns kaum ausgelöst, auch nicht mit niedrigerer Schwelle. Ein eigenes Modell steht auf unserer Liste. Wichtig: „Hey Jarvis“ auch als zweites Weckwort ausgeschaltet lassen, sonst kommen Fehlauslösungen dazu ([Weckwort-Erfahrungen](../WECKWORT.md)).

## Erstes Aufspielen

1. Unter Windows hat der Atom bei uns nicht funktioniert (USB-Fehler „Gerätebeschreibung fehlgeschlagen“). An einem Linux-Rechner (bei uns der Proxmox-Host) erschien er sofort als `/dev/ttyUSB0`.
2. Wir haben `esptool` per pip in eine eigene Python-Umgebung installiert. Das Debian-Paket `esptool` war unvollständig, der „Stub“ fehlte.
3. **Langsam flashen:** Mit 460800 Baud brach der Vorgang ab, **mit 115200 Baud lief er durch**.
4. Die WLAN-Daten kommen über das Improv-Protokoll per USB auf das Gerät. Das Captive Portal über das Handy schlug bei uns fehl.
5. Home Assistant findet das Gerät danach von selbst (ESPHome-Integration).

## Die wichtigste Stolperfalle: Home Assistant nur über HTTPS mit eigener CA

Läuft Home Assistant nur verschlüsselt, mit einem Zertifikat einer **eigenen Zertifizierungsstelle (CA)**, dann vertraut die offizielle Atom-Firmware diesem Zertifikat nicht. Die Spracherkennung klappt zwar, aber die gesprochene Antwort kommt nicht an. Der Atom hängt dann in einer Endlosschleife und blockiert, bis man ihn neu startet.

**Lösung:** Eine eigene Firmware bauen, die das offizielle YAML als Grundlage nimmt und das öffentliche CA-Zertifikat in das Zertifikatsbündel einbaut:

```yaml
packages:
  original: !include original.yaml   # lokale Kopie der offiziellen m5stack-atom-echo.yaml

esp32:
  framework:
    sdkconfig_options:
      CONFIG_MBEDTLS_CUSTOM_CERTIFICATE_BUNDLE: y
      CONFIG_MBEDTLS_CUSTOM_CERTIFICATE_BUNDLE_PATH: '"/pfad/zu/heim-ca.pem"'   # Anfuehrungszeichen IN den Hochkommas sind noetig
```

- Ohne die inneren Anführungszeichen kommt der Pfad leer an, und der Bau bricht mit einem CMake-Fehler ab.
- Für den Bau braucht ESPHome `git` auf dem Rechner.
- Danach kommen Updates per WLAN: `esphome upload <datei>.yaml --device <IP des Atom>`.
- **Nie wieder die offizielle Firmware drüberspielen**, sonst ist das Zertifikat weg.

## Antworten über einen anderen Lautsprecher

In der eigenen YAML-Datei werden Aktionen an die offiziellen angehängt:

```yaml
switch:
  - platform: template
    id: antwort_ueber_echo
    name: "Antwort über Küche Echo"
    optimistic: true
    restore_mode: RESTORE_DEFAULT_ON
    entity_category: config

voice_assistant:
  on_tts_start:            # wird an die Original-Aktionen angehaengt, nicht ersetzt
    - if:
        condition:
          switch.is_on: antwort_ueber_echo
        then:
          - homeassistant.action:
              action: notify.send_message
              data:
                entity_id: notify.kuche_echo_sprechen   # euer Lautsprecher
                message: !lambda "return x;"
```

- In Home Assistant muss bei der ESPHome-Integration des Geräts die Option **„Gerät darf Home-Assistant-Aktionen ausführen“** eingeschaltet sein.
- Die Lautstärke des Atom stellen wir auf 0, sonst sprechen beide.
- Einzelne Werte in Listen, etwa die Weckwort-Schwelle, lassen sich per `packages` nicht überschreiben (Fehler „ID redefined“). Wir ändern dafür eine lokale Kopie des Original-YAML.

## Timer

- Die eingebauten Gerätetimer von Home Assistant klingeln nur über den Atom-Lautsprecher, und der ist bei uns stumm. Wir nutzen deshalb einen eigenen Küchentimer in Home Assistant: Satz-Auslöser plus `timer`-Helfer plus Ansage-Automation.
- Kommt der Satz vom Atom (`trigger.device_id`), sagt der Küchen-Lautsprecher an. Ein genannter Raum („im Bad“) hat Vorrang.
- **Verhörer einplanen:** Whisper hörte „Still einen Timer …“ statt „Stell …“. Dann greift der Satz-Auslöser nicht, und Home Assistant stellt einen eingebauten Timer mit dem Namen „Still einen“. Wir haben die häufigsten Verhörer als Varianten in den Satz aufgenommen.

## Datenschutz: Jedes fremde Gerät ist ein Gast

Am Küchenmikrofon klingt die Stimme ganz anders als am PC-Headset. Die Stimmerkennung ordnet den Hauptnutzer dort deshalb als Gast ein. Unsere Regel daraus: Voller Zugriff gibt es nur an den eigenen Geräten (Handy und PC), **jedes andere Gerät ist Gast**. Gäste bekommen Wetter, Wissen, Rezepte, Timer und Musik, aber nichts aus dem persönlichen Gedächtnis.

Wichtig: Es reicht nicht, nur als „privat“ markierte Erinnerungen auszufiltern. Bei uns hat der Küchen-Satellit einem Gast eine Vorliebe des Nutzers verraten, die nicht als privat markiert war. Jetzt fallen für Gäste alle Erinnerungen mit Bezug auf den Nutzer weg.
