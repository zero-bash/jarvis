# ⚠️ Warnung: Claude-Code-Notizen gehen beim Umzug auf Linux still verloren

**Stand 21.12.2026**

Claude Code speichert seine Arbeitsnotizen (Auto-Memory) in einem Ordner, dessen Name aus dem Pfad des Arbeitsordners gebildet wird. Aus `/home/name/Jarvis` wird zum Beispiel `~/.claude/projects/-home-name-Jarvis/memory`.

Windows unterscheidet bei Ordnernamen nicht zwischen Groß- und Kleinschreibung, **Linux schon**: `jarvis` und `Jarvis` sind dort zwei verschiedene Ordner. Liegen die Notizen nach dem Umzug unter der falschen Schreibweise, lädt Claude sie einfach nicht. Es gibt keine Fehlermeldung, und Claude antwortet trotzdem ganz normal.

**Was bei uns passiert ist:** Ein Abend Arbeit ohne Erfahrungsgedächtnis. Gleiches Modell, gleiche Fähigkeiten, aber ohne Absprachen und Regeln: ratend, oberflächlich, und Zero musste vieles mehrfach erklären. Aufgefallen ist es erst spät.

## Prüfen

```bash
ls ~/.claude/projects/
pwd
```

Der Ordnername muss exakt zum Arbeitsordner passen, Buchstabe für Buchstabe, auch Groß und Klein. In der ersten Sitzung nach dem Umzug außerdem fragen: „Welche Notizen hast du geladen?“ Kommt keine konkrete Antwort, stimmt etwas nicht.

## Absichern (so machen wir es seitdem)

1. **Ein echter Notizordner.** Andere Schreibweisen zeigen per Verweis darauf, zum Beispiel `ln -s ../-home-name-Jarvis/memory ~/.claude/projects/-home-name-jarvis/memory`.
2. **Startprüfung** in `~/.claude/CLAUDE.md`: Als erste Pflicht prüft Claude, ob die Notizen geladen sind, und meldet sonst sofort „Meine Notizen fehlen“.
3. **Warn-Haken** (UserPromptSubmit-Hook): Bei jeder Nachricht wird gezählt, ob die Notizen da sind. Fehlen sie, erscheint eine sichtbare Warnung.
4. **Tägliche Sicherung** des Notizordners, lokal und auf einem zweiten Rechner.

---

**English summary:** Claude Code stores its auto-memory under `~/.claude/projects/<working-dir-path-with-dashes>/memory`. Linux paths are case-sensitive (`jarvis` ≠ `Jarvis`), so after moving from Windows the notes may silently not load. There is no error, and Claude keeps answering normally. Check `ls ~/.claude/projects/` against your working directory, keep one real memory folder (symlink other spellings), add a start check in `~/.claude/CLAUDE.md`, a warning hook, and a daily backup.
