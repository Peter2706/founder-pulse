#!/usr/bin/env python3
"""
Updates docs/data/index.json from all files in docs/data/daily/ and docs/data/weekly/.
Run this after writing a new daily or weekly briefing JSON.
"""

from __future__ import annotations

import json
import datetime as dt
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "docs" / "data"
DAILY_DIR = DATA_DIR / "daily"
WEEKLY_DIR = DATA_DIR / "weekly"


def main() -> int:
    DAILY_DIR.mkdir(parents=True, exist_ok=True)
    WEEKLY_DIR.mkdir(parents=True, exist_ok=True)

    daily_entries = []
    for p in sorted(DAILY_DIR.glob("*.json"), reverse=True):
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            if d.get("schema") == 2:
                headline = d.get("headline_of_day", "")
                count = len(d.get("explainers", [])) + len(d.get("briefs", [])) + (1 if d.get("profile") else 0)
            else:
                headline = d.get("mood_tag", "")
                count = len(d.get("stories", []))
            daily_entries.append(
                {
                    "date": d.get("date", p.stem),
                    "weekday_de": d.get("weekday_de", ""),
                    "headline": headline,
                    "reading_time_min": d.get("reading_time_min", 5),
                    "story_count": count,
                    "schema": d.get("schema", 1),
                    "path": f"data/daily/{p.name}",
                }
            )
        except Exception as exc:
            print(f"Skipping invalid daily JSON {p.name}: {exc}")

    weekly_entries = []
    for p in sorted(WEEKLY_DIR.glob("*.json"), reverse=True):
        try:
            w = json.loads(p.read_text(encoding="utf-8"))
            weekly_entries.append(
                {
                    "week_id": w.get("week_id", p.stem),
                    "date_range": w.get("date_range", ""),
                    "title": w.get("title", p.stem),
                    "reading_time_min": w.get("reading_time_min", 50),
                    "path": f"data/weekly/{p.name}",
                }
            )
        except Exception as exc:
            print(f"Skipping invalid weekly JSON {p.name}: {exc}")

    manifest = {
        "updated_at": dt.datetime.now().astimezone().isoformat(),
        "latest_daily": daily_entries[0]["date"] if daily_entries else None,
        "latest_weekly": weekly_entries[0]["week_id"] if weekly_entries else None,
        "daily": daily_entries,
        "weekly": weekly_entries,
    }
    out = DATA_DIR / "index.json"
    out.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[Founder Pulse] Updated {out} ({len(daily_entries)} daily, {len(weekly_entries)} weekly)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
