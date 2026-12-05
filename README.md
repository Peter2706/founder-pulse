# Founder Pulse

Jeden Morgen die wichtigsten Tech-, Startup- und Wirtschaftsnachrichten (USA, Europa, München), so erklärt, dass man sie wirklich versteht.
Läuft als Web-App auf GitHub Pages (Laptop, iPad, Handy): `https://peter2706.github.io/founder-pulse/`

## Konzept einer Ausgabe

- **Der Tag in 60 Sekunden**: 3 bis 5 Sätze Klartext.
- **Ausführlich erklärt**: 3 Themen mit festen Abschnitten: Was ist passiert, Wer steckt dahinter (mit Steckbrief), Wie kam es dazu, Warum ist das wichtig, Was du mitnehmen kannst, Begriffe.
- **Startup im Profil**: ein Unternehmen von Grund auf erklärt (Problem, Produkt, wer zahlt, warum jetzt, offene Fragen).
- **Kurz notiert**: 5 bis 8 Meldungen, jede mit „wer ist das“.
- **Idee des Tages** und **Fundstücke für Builder**.
- Jede Story verlinkt auf die Originalquellen.

## Pipeline

Alles Deterministische macht Python, das Modell wählt nur aus und schreibt. Das spart Tokens und verhindert erfundene Links.

```
python collector/daily.py prepare            # 21 Feeds holen, schon Berichtetes ausblenden, kompakten Feed schreiben (~9k Tokens)
python collector/daily.py articles           # Volltexte der Auswahl aus data/drafts/DATUM.picks.json
# Agent schreibt data/drafts/DATUM.json (Quellen als IDs)
python collector/daily.py check              # prüft Längen, Quellen, Volltext-Beleg, Struktur
python collector/daily.py publish            # kompiliert docs/data/daily/DATUM.json, Index, git push
```

Weekly: `daily.py weekly-prepare` und `daily.py weekly-publish`.

| Datei | Inhalt |
| --- | --- |
| `sources.json` | Feeds und APIs |
| `collector/fetch_daily.py` | Feeds holen, deduplizieren, kompakten Feed schreiben |
| `collector/articles.py` | Artikeltext extrahieren (ohne Abhängigkeiten) |
| `collector/daily.py` | Befehle, Validator, Compiler, Git |
| `prompts/daily_briefing.md` | Anleitung und Schema für den Daily-Agenten |
| `prompts/weekly_deep_dive.md` | Anleitung und Schema für den Weekly-Agenten |
| `prompts/antigravity_automations.md` | Automations einrichten, fertige Prompts |
| `docs/` | Web-App (HTML, CSS, JS ohne Framework) |

Volltexte (`data/raw/*.articles.*`) und Entwürfe (`data/drafts/`) bleiben lokal und werden nicht veröffentlicht.

## Design

Eine Lese-App, kein Zeitungskostüm: Source Serif 4 für Überschriften, IBM Plex Sans für Text, kühle Neutraltöne, ein Akzent (Smaragdgrün), Kategorien nur als Punkt neben einem Textlabel, Hell- und Dunkelmodus. Desktop: Inhaltsverzeichnis links mit Lesefortschritt. Handy: einklappbares Inhaltsverzeichnis und Tab-Leiste unten.
Optionale Spot-Illustrationen werden einmal erzeugt und in `docs/app.js` unter `SPOTS` eingetragen; ohne sie ist die Seite vollständig.
