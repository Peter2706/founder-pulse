# Founder Pulse

Persönlicher **High-Signal Daily & Weekly Intelligence Hub** für Tech, Startups, München/EU DeepTech, Wirtschaft & Weltgeschehen — konzipiert als schnelle PWA für Laptop, iPad und Handy auf GitHub Pages.

## Architektur
- `sources.json` — 20 kuratierte RSS- & API-Quellen (Hacker News, Product Hunt, GitHub Trending, Hugging Face Papers, TechCrunch, MIT Tech Review, Munich Startup, TUM News, Sifted, EU-Startups, Handelsblatt, CNBC, Tagesschau u. a.).
- `collector/fetch_daily.py` — Zero-Dependency Python-Vorsammler (holt ~180 Items in <10 Sek., dedupliziert und speichert `data/raw/YYYY-MM-DD.json` + kompaktes `.compact.md`).
- `collector/prepare_weekly.py` — Bündelt und clustert alle Rohdaten der letzten 7 Tage für den großen Sonntags-Deep-Dive (~45–60 Min. Lesezeit).
- `collector/update_index.py` — Aktualisiert `docs/data/index.json` für das Archiv im Frontend.
- `prompts/daily_briefing.md` & `prompts/weekly_deep_dive.md` — Strukturierte Agent-Prompts für die tägliche und wöchentliche Synthese.
- `docs/` — Interaktive PWA-Web-App (Dark/Light Mode, Chart.js-Visualisierungen, Filter, Techmeme-Kompaktmodus, Weekly-Magazin-Modus, Ideen-Scratchpad & Deep-Dive-Prompt-Export).

## Schnellstart (Manuell ausführen)
```bash
python collector/fetch_daily.py
python collector/update_index.py
```

## Live-URL (GitHub Pages)
`https://peter2706.github.io/founder-pulse/`
