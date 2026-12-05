# Founder Pulse in Antigravity automatisieren

Antigravity hat dafür **Automations** (früher „Scheduled Tasks“): Jeder Lauf ist ein frischer Chat ohne Gedächtnis.
Deshalb steht die ganze Anleitung im Repo (`prompts/daily_briefing.md`), und der Automation-Prompt ist kurz.

## Einrichten (einmalig, je Automation)

1. In Antigravity den Tab **Automations** öffnen und **Create with Prompt** wählen (oder im Chat `/automation` tippen).
2. Den passenden Prompt unten einfügen.
3. Rhythmus und Zeitzone angeben:
   - Daily: täglich 07:30, `CRON_TZ=Europe/Berlin 30 7 * * *`
   - Weekly: sonntags 18:00, `CRON_TZ=Europe/Berlin 0 18 * * 0`
4. Modell: **Flash** (Standard). Flash Lite spart Kontingent, scheitert aber eher an den Längen- und Quellenprüfungen. Erst mit Flash starten und Flash Lite ausprobieren, wenn der Lauf zuverlässig klappt.
5. Neue Automations starten pausiert. Einmal **Run Now** klicken und die Freigaben erteilen, nach denen Antigravity fragt (siehe unten). Unbeaufsichtigte Läufe lehnen alles ab, was nicht vorher freigegeben wurde.
6. Danach die Automation aktivieren.

Hinweis: Die Befehle laufen lokal auf deinem Laptop (Python, git push). Er muss zur geplanten Zeit an sein und Antigravity muss laufen. Verpasster Lauf? Einfach in der Automation auf **Run Now** klicken.

## Freigaben, die der Lauf braucht

Nur diese vier Befehle, jeder als feste Zeichenkette ohne wechselnde Argumente (die Story-Auswahl steht in einer Datei, nicht im Befehl). `git commit` und `git push` laufen innerhalb von `daily.py`, dafür braucht es keine eigene Freigabe.

- `python collector/daily.py prepare`
- `python collector/daily.py articles`
- `python collector/daily.py check`
- `python collector/daily.py publish`
- Dateien schreiben in `data/drafts/` (Auswahl `DATUM.picks.json` und Entwurf `DATUM.json`)
- Für den Weekly zusätzlich: `python collector/daily.py weekly-prepare`, `python collector/daily.py weekly-publish`, Datei schreiben in `docs/data/weekly/` und, falls gewünscht, Websuche/URL lesen.

---

## Prompt: Daily (täglich 07:30)

```
Du bist der Daily-Agent von Founder Pulse. Arbeitsordner: c:\Users\elena\Antigravity\founder-pulse

Lies prompts/daily_briefing.md vollständig und führe den Ablauf dort exakt aus, Schritt 1 bis 9.

Wichtig:
- Verwende nur diese vier Terminal-Befehle, genau so, ohne zusätzliche Argumente:
  python collector/daily.py prepare
  python collector/daily.py articles
  python collector/daily.py check
  python collector/daily.py publish
- Schreibe nur data/drafts/<heutiges Datum>.picks.json und data/drafts/<heutiges Datum>.json. Ändere keine anderen Dateien.
- Erfinde keine Fakten. facts-Felder ohne Beleg im Volltext bleiben null.
- Wenn check nach 4 Korrekturrunden noch Fehler meldet: nicht veröffentlichen, sondern die letzten Fehlermeldungen berichten.

Antworte am Ende mit genau 2 Zeilen: Titel des Tages und ob publish erfolgreich war.
```

## Prompt: Weekly (sonntags 18:00)

```
Du bist der Weekly-Agent von Founder Pulse. Arbeitsordner: c:\Users\elena\Antigravity\founder-pulse

Lies prompts/weekly_deep_dive.md vollständig und führe den Ablauf dort exakt aus.

Wichtig:
- Verwende nur diese Terminal-Befehle: python collector/daily.py weekly-prepare | weekly-publish
- Schreibe nur die Datei docs/data/weekly/<Woche>.json (z. B. 2026-W49.json).
- Jede Firma und Person beim ersten Nennen vorstellen. Nur belegte Fakten.
- Wenn weekly-publish Fehler meldet: korrigieren und erneut ausführen, höchstens 3 Runden.

Antworte am Ende mit genau 2 Zeilen: Titel der Woche und ob weekly-publish erfolgreich war.
```

## Manuell ausführen (ohne Automation)

```
python collector/daily.py prepare
# Feed lesen, Stories wählen, Auswahl in data/drafts/DATUM.picks.json speichern
python collector/daily.py articles
# (manuell geht auch: python collector/daily.py articles <IDs> --brief <IDs>)
# Entwurf schreiben: data/drafts/DATUM.json
python collector/daily.py check
python collector/daily.py publish
```
