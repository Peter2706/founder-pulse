#!/usr/bin/env python3
"""
Founder Pulse — Weekly Raw Data Bundler & Theme Clusterer.
Combines the last 7 days of data/raw/YYYY-MM-DD.json PLUS existing daily briefings
into a structured weekly dossier input (data/weekly_inputs/YYYY-WXX.md) so the
Weekly Deep-Dive agent can spot cross-day patterns across all raw items.
"""

from __future__ import annotations

import collections
import datetime as dt
import difflib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = ROOT / "data" / "raw"
DAILY_DIR = ROOT / "docs" / "data" / "daily"
OUT_DIR = ROOT / "data" / "weekly_inputs"

STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "are", "was", "were",
    "have", "has", "will", "about", "into", "over", "after", "more", "new",
    "how", "why", "what", "when", "your", "their", "they", "you", "its", "can",
    "not", "but", "out", "all", "one", "two", "now", "how", "via", "using",
    "der", "die", "das", "und", "mit", "für", "von", "auf", "den", "des",
    "ein", "eine", "einer", "einem", "ist", "sind", "wird", "werden", "auch",
    "sich", "nicht", "nach", "bei", "aus", "über", "mehr", "neue", "neuer",
    "neues", "zum", "zur", "wie", "was", "als", "vor", "noch", "nur", "aber",
    "show", "ask", "launch", "launches", "announces", "says", "report", "news",
}

WORD_RE = re.compile(r"[a-zA-ZäöüÄÖÜß][a-zA-Z0-9äöüÄÖÜß\-\+]{2,}")


def extract_keywords(text: str) -> list[str]:
    words = [w.lower() for w in WORD_RE.findall(text)]
    return [w for w in words if w not in STOPWORDS and not w.isdigit()]


def norm_title(title: str) -> str:
    return re.sub(r"[^a-z0-9äöüß ]+", " ", title.lower()).strip()


def main(days_back: int | None = None) -> int:
    now_local = dt.datetime.now().astimezone()
    if days_back is None:
        days_back = int(sys.argv[1]) if __name__ == "__main__" and len(sys.argv) > 1 else 7
    iso_year, iso_week, _ = now_local.isocalendar()
    week_id = f"{iso_year}-W{iso_week:02d}"

    dates = [(now_local - dt.timedelta(days=i)).strftime("%Y-%m-%d") for i in range(days_back)]
    dates.reverse()

    raw_items: list[dict] = []
    loaded_raw_dates: list[str] = []

    for d in dates:
        p = RAW_DIR / f"{d}.json"
        if not p.exists():
            continue
        loaded_raw_dates.append(d)
        payload = json.loads(p.read_text(encoding="utf-8"))
        for cat, items in payload.get("by_category", {}).items():
            for it in items:
                it_copy = dict(it)
                it_copy["collected_date"] = d
                raw_items.append(it_copy)

    if not raw_items:
        print(f"No raw files found in {RAW_DIR} for the last {days_back} days.")
        return 1

    # Deduplicate across the week while tracking multi-day mentions
    unique_items: list[dict] = []
    seen_urls: dict[str, dict] = {}
    seen_titles: list[tuple[str, dict]] = []

    for it in raw_items:
        clean_url = it["url"].split("?")[0].rstrip("/").lower()
        nt = norm_title(it["title"])
        if clean_url in seen_urls:
            seen_urls[clean_url]["mentions"] += 1
            continue
        matched = None
        for prev_t, prev_it in seen_titles:
            if difflib.SequenceMatcher(None, nt, prev_t).ratio() > 0.78:
                matched = prev_it
                break
        if matched:
            matched["mentions"] += 1
            continue
        it["mentions"] = 1
        seen_urls[clean_url] = it
        seen_titles.append((nt, it))
        unique_items.append(it)

    # Keyword frequency across the entire week (emerging topic clusters)
    kw_counts: collections.Counter[str] = collections.Counter()
    for it in unique_items:
        for kw in set(extract_keywords(it["title"])):
            kw_counts[kw] += 1

    top_keywords = [(k, c) for k, c in kw_counts.most_common(35) if c >= 2]

    # Group by category and rank by mentions + score
    by_cat: dict[str, list[dict]] = collections.defaultdict(list)
    for it in unique_items:
        by_cat[it["category"]].append(it)

    for cat in by_cat:
        by_cat[cat].sort(
            key=lambda x: (x["mentions"], x.get("score") or 0, x["collected_date"]),
            reverse=True,
        )

    # Collect existing daily executive pulses if available
    daily_pulses: list[str] = []
    for d in dates:
        dp = DAILY_DIR / f"{d}.json"
        if dp.exists():
            dj = json.loads(dp.read_text(encoding="utf-8"))
            if dj.get("schema") == 2:
                pulses = [p.get("text", "") for p in dj.get("in_60_seconds", [])]
                pulses += [f"Erklärt: {e.get('headline', '')}" for e in dj.get("explainers", [])]
            else:
                pulses = [p.get("text", "") for p in dj.get("executive_pulse", [])]
            if pulses:
                daily_pulses.append(f"- **{d}**: " + " | ".join(pulses))

    # Build rich Weekly Input Markdown
    lines = [
        f"# Founder Pulse Weekly Raw Bundle — {week_id}",
        f"- **Zeitraum:** {loaded_raw_dates[0]} bis {loaded_raw_dates[-1]} ({len(loaded_raw_dates)} Tage Rohdaten)",
        f"- **Roh-Meldungen gesamt:** {len(raw_items)} -> **{len(unique_items)} einzigartige Items**",
        "",
        "## Häufigste Themen-Cluster / Keywords der Woche",
        ", ".join(f"`{k}` ({c}x)" for k, c in top_keywords) or "Noch zu wenige Daten für Cluster.",
        "",
    ]

    if daily_pulses:
        lines.append("## Bisherige Tages-Impulse dieser Woche")
        lines.extend(daily_pulses)
        lines.append("")

    cat_meta = [
        ("us_tech", "US TECH, AI & BUILDER-SZENE", 65),
        ("munich_eu", "MÜNCHEN, DACH & EU STARTUPS", 45),
        ("economy", "WIRTSCHAFT & MAKRO", 35),
        ("world", "WELT & POLITIK", 25),
    ]

    for cat_key, cat_title, cap in cat_meta:
        entries = by_cat.get(cat_key, [])[:cap]
        lines.append(f"## {cat_title} (Top {len(entries)} von {len(by_cat.get(cat_key, []))})")
        for idx, it in enumerate(entries, 1):
            badge = f"[{it['collected_date']} · {it['source']}]"
            if it["mentions"] > 1:
                badge += f" [{it['mentions']}x erwähnt]"
            if it.get("score"):
                badge += f" [Score: {it['score']}]"
            summary = f" — {it['summary']}" if it.get("summary") else ""
            lines.append(f"{idx}. {badge} **{it['title']}**{summary} | {it['url']}")
        lines.append("")

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out_path = OUT_DIR / f"{week_id}.md"
    out_path.write_text("\n".join(lines), encoding="utf-8")
    print(f"[Founder Pulse] Weekly bundle created: {out_path} ({len(unique_items)} unique items from {len(loaded_raw_dates)} days)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
