#!/usr/bin/env python3
"""
Founder Pulse — Zero-dependency Daily News & Signal Collector.
Fetches curated RSS feeds, Hacker News API, GitHub Trending API, and Hugging Face Daily Papers.
Deduplicates items and writes:
  - data/raw/YYYY-MM-DD.json          (full structured raw archive for Weekly Deep Dives)
  - data/raw/YYYY-MM-DD.compact.md    (token-efficient digest input for Daily AI synthesis)
"""

from __future__ import annotations

import concurrent.futures
import datetime as dt
import difflib
import email.utils
import hashlib
import html
import json
import re
import ssl
import sys
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCES_PATH = ROOT / "sources.json"
RAW_DIR = ROOT / "data" / "raw"

TAG_RE = re.compile(r"<[^>]+>")
WS_RE = re.compile(r"\s+")
NON_ALNUM_RE = re.compile(r"[^a-z0-9äöüß ]+")

SSL_CTX = ssl.create_default_context()


def clean_text(text: str | None, max_len: int = 260) -> str:
    if not text:
        return ""
    text = html.unescape(text)
    text = TAG_RE.sub(" ", text)
    text = WS_RE.sub(" ", text).strip()
    if len(text) > max_len:
        text = text[: max_len - 1].rsplit(" ", 1)[0] + "…"
    return text


def normalize_title(title: str) -> str:
    return WS_RE.sub(" ", NON_ALNUM_RE.sub(" ", title.lower())).strip()


def http_get(url: str, ua: str, timeout: int = 12, extra_headers: dict | None = None) -> bytes:
    headers = {
        "User-Agent": ua,
        "Accept": "application/rss+xml, application/atom+xml, application/xml, application/json, text/xml, */*",
    }
    if extra_headers:
        headers.update(extra_headers)
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout, context=SSL_CTX) as resp:
        return resp.read()


def parse_date(raw: str | None) -> dt.datetime | None:
    if not raw:
        return None
    raw = raw.strip()
    # Try RFC 2822 (RSS)
    try:
        parsed = email.utils.parsedate_to_datetime(raw)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=dt.timezone.utc)
        return parsed.astimezone(dt.timezone.utc)
    except Exception:
        pass
    # Try ISO 8601 (Atom / JSON)
    try:
        iso = raw.replace("Z", "+00:00")
        parsed = dt.datetime.fromisoformat(iso)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=dt.timezone.utc)
        return parsed.astimezone(dt.timezone.utc)
    except Exception:
        return None


def local_tag(tag: str) -> str:
    return tag.split("}", 1)[-1].lower() if "}" in tag else tag.lower()


HREF_RE = re.compile(r"""href=["']?([^"' >]+)""", re.I)


TRACKING_PARAMS = {"at_medium", "at_campaign", "at_custom1", "at_custom2", "at_custom3", "at_custom4", "ref",
                   "fbclid", "gclid", "accesstoken", "leadsource", "cmpid", "smid", "sref", "taid", "src", "guccounter",
                   "rss", "feed", "mod", "cid"}
HEADLINE_LINK_RE = re.compile(r"""<b>\s*<a\s+href=["']?([^"' >]+)""", re.I)
HEADLINE_END_RE = re.compile(r"</b>\s*</span>", re.I)
LEAD_JUNK = " —–-:·•|� "


def normalize_url(url: str) -> str:
    """Comparable form of a URL: no scheme, no www, no fragment, no trailing slash, no tracking parameters.
    Meaningful query parameters (e.g. ?id= on HN, ?v= on YouTube) are kept."""
    parts = urllib.parse.urlsplit((url or "").strip())
    host = parts.netloc.lower().removeprefix("www.")
    query = sorted((k, v) for k, v in urllib.parse.parse_qsl(parts.query, keep_blank_values=True)
                   if not k.lower().startswith("utm_") and k.lower() not in TRACKING_PARAMS)
    tail = f"?{urllib.parse.urlencode(query)}" if query else ""
    return f"{host}{parts.path.rstrip('/')}".lower() + tail


def techmeme_original(desc_html: str, fallback: str) -> tuple[str, str]:
    """Techmeme items link to techmeme.com permalinks. The original article is the bold headline link
    (<B><A HREF=...>), with the first external link that has a path as fallback. Returns (article_url, outlet_name)."""
    desc_html = desc_html or ""
    article, outlet = "", ""
    m = HEADLINE_LINK_RE.search(desc_html)
    if m and "techmeme.com" not in urllib.parse.urlsplit(html.unescape(m.group(1))).netloc:
        article = html.unescape(m.group(1))
    for href in HREF_RE.findall(html.unescape(desc_html)):
        parsed = urllib.parse.urlsplit(href)
        if not parsed.netloc or "techmeme.com" in parsed.netloc:
            continue
        if parsed.path.strip("/"):
            article = article or href
        elif not outlet:
            om = re.search(r"""href=["']?""" + re.escape(href) + r"""["']?[^>]*>([^<]+)</a>""", desc_html, re.I)
            outlet = clean_text(om.group(1), 40) if om else ""
    return article or fallback, outlet


def techmeme_lead(desc_html: str) -> str:
    """The lead paragraph after the bold headline, independent of quote styles in the title."""
    desc_html = desc_html or ""
    parts = HEADLINE_END_RE.split(desc_html, maxsplit=1)
    text = clean_text(parts[1] if len(parts) == 2 else desc_html, 600)
    return text.lstrip(LEAD_JUNK)


def fetch_rss(source: dict, settings: dict, now_utc: dt.datetime) -> list[dict]:
    ua = settings["user_agent"]
    timeout = settings["request_timeout_sec"]
    max_age = source.get("max_age_hours", settings["max_age_hours"])
    limit = source.get("limit", settings["max_items_per_source"])

    data = http_get(source["url"], ua, timeout)
    # Strip invalid XML control chars if any
    text = data.decode("utf-8", errors="replace")
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", text)
    root = ET.fromstring(text.encode("utf-8"))

    items: list[dict] = []
    root_name = local_tag(root.tag)

    entries = []
    if root_name == "feed":  # Atom
        entries = [el for el in root if local_tag(el.tag) == "entry"]
    else:  # RSS 2.0 / RDF
        for el in root.iter():
            if local_tag(el.tag) == "item":
                entries.append(el)

    cutoff = now_utc - dt.timedelta(hours=max_age)

    for entry in entries:
        title = ""
        link = ""
        summary = ""
        pub_raw = ""

        for child in entry:
            tag = local_tag(child.tag)
            if tag == "title" and not title:
                title = (child.text or "").strip()
            elif tag == "link":
                href = child.attrib.get("href")
                rel = child.attrib.get("rel", "alternate")
                if href and (not link or rel == "alternate"):
                    link = href.strip()
                elif child.text and not link:
                    link = child.text.strip()
            elif tag in ("description", "summary", "encoded", "content") and not summary:
                summary = child.text or ""
            elif tag in ("pubdate", "published", "updated", "date") and not pub_raw:
                pub_raw = child.text or ""

        title = clean_text(title, 200)
        if not title or not link:
            continue
        outlet = ""
        if source.get("type") == "techmeme":
            link, outlet = techmeme_original(summary, link)
            summary = techmeme_lead(summary)

        pub_dt = parse_date(pub_raw)
        if pub_dt and pub_dt < cutoff:
            continue

        items.append(
            {
                "id": hashlib.md5(link.encode("utf-8")).hexdigest()[:10],
                "title": title,
                "url": link,
                "source": source["name"],
                "source_id": source["id"],
                "category": source["category"],
                "published": pub_dt.isoformat() if pub_dt else now_utc.isoformat(),
                "summary": clean_text(summary, 240),
                "score": None,
                "comments": None,
                **({"outlet": outlet} if outlet else {}),
            }
        )
        if len(items) >= limit:
            break

    return items


def fetch_hn(source: dict, settings: dict, now_utc: dt.datetime) -> list[dict]:
    ua = settings["user_agent"]
    timeout = settings["request_timeout_sec"]
    endpoint = source.get("endpoint", "topstories")
    limit = source.get("limit", 15)
    min_score = source.get("min_score", 40)
    max_age = source.get("max_age_hours", settings["max_age_hours"])
    cutoff = now_utc - dt.timedelta(hours=max_age)

    ids = json.loads(http_get(f"https://hacker-news.firebaseio.com/v0/{endpoint}.json", ua, timeout))[:45]

    def get_item(item_id: int) -> dict | None:
        try:
            obj = json.loads(
                http_get(f"https://hacker-news.firebaseio.com/v0/item/{item_id}.json", ua, timeout)
            )
            if not obj or obj.get("type") != "story" or not obj.get("title"):
                return None
            score = obj.get("score", 0)
            if score < min_score:
                return None
            ts = obj.get("time")
            pub_dt = dt.datetime.fromtimestamp(ts, tz=dt.timezone.utc) if ts else now_utc
            if pub_dt < cutoff:
                return None
            url = obj.get("url") or f"https://news.ycombinator.com/item?id={item_id}"
            return {
                "id": f"hn_{item_id}",
                "title": clean_text(obj["title"], 200),
                "url": url,
                "hn_url": f"https://news.ycombinator.com/item?id={item_id}",
                "source": source["name"],
                "source_id": source["id"],
                "category": source["category"],
                "published": pub_dt.isoformat(),
                "summary": clean_text(obj.get("text", ""), 220) or f"HN Diskussion: {score} Punkte, {obj.get('descendants', 0)} Kommentare.",
                "score": score,
                "comments": obj.get("descendants", 0),
            }
        except Exception:
            return None

    items = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=10) as ex:
        for res in ex.map(get_item, ids):
            if res:
                items.append(res)

    items.sort(key=lambda x: x["score"] or 0, reverse=True)
    return items[:limit]


def fetch_github_trending(source: dict, settings: dict, now_utc: dt.datetime) -> list[dict]:
    ua = settings["user_agent"]
    timeout = settings["request_timeout_sec"]
    limit = source.get("limit", 10)
    since = (now_utc - dt.timedelta(days=7)).strftime("%Y-%m-%d")
    q = urllib.parse.quote(f"created:>{since} stars:>50")
    url = f"https://api.github.com/search/repositories?q={q}&sort=stars&order=desc&per_page={limit}"
    data = json.loads(
        http_get(url, ua, timeout, extra_headers={"Accept": "application/vnd.github+json"})
    )
    items = []
    for repo in data.get("items", [])[:limit]:
        lang = repo.get("language") or "Multi"
        stars = repo.get("stargazers_count", 0)
        desc = clean_text(repo.get("description") or "", 220)
        items.append(
            {
                "id": f"gh_{repo['id']}",
                "title": f"{repo['full_name']} ({stars:,} ★ · {lang})",
                "url": repo["html_url"],
                "source": source["name"],
                "source_id": source["id"],
                "category": source["category"],
                "published": repo.get("created_at") or now_utc.isoformat(),
                "summary": desc or "Neues stark wachsendes Open-Source-Repository auf GitHub.",
                "score": stars,
                "comments": repo.get("forks_count", 0),
            }
        )
    return items


def fetch_hf_papers(source: dict, settings: dict, now_utc: dt.datetime) -> list[dict]:
    ua = settings["user_agent"]
    timeout = settings["request_timeout_sec"]
    limit = source.get("limit", 8)
    data = json.loads(http_get("https://huggingface.co/api/daily_papers", ua, timeout))
    items = []
    for entry in data[:limit]:
        paper = entry.get("paper") or {}
        pid = paper.get("id") or ""
        title = clean_text(entry.get("title") or paper.get("title") or "", 200)
        summary = clean_text(entry.get("summary") or paper.get("summary") or "", 240)
        upvotes = paper.get("upvotes", 0)
        if not title:
            continue
        items.append(
            {
                "id": f"hf_{pid or hashlib.md5(title.encode()).hexdigest()[:8]}",
                "title": title,
                "url": f"https://huggingface.co/papers/{pid}" if pid else "https://huggingface.co/papers",
                "source": source["name"],
                "source_id": source["id"],
                "category": source["category"],
                "published": entry.get("publishedAt") or now_utc.isoformat(),
                "summary": summary,
                "score": upvotes,
                "comments": entry.get("numComments", 0),
            }
        )
    items.sort(key=lambda x: x["score"] or 0, reverse=True)
    return items


def fetch_source(source: dict, settings: dict, now_utc: dt.datetime) -> tuple[str, list[dict], str | None]:
    stype = source["type"]
    try:
        if stype in ("rss", "techmeme"):
            res = fetch_rss(source, settings, now_utc)
        elif stype == "hn_api":
            res = fetch_hn(source, settings, now_utc)
        elif stype == "github_trending_api":
            res = fetch_github_trending(source, settings, now_utc)
        elif stype == "hf_papers_api":
            res = fetch_hf_papers(source, settings, now_utc)
        else:
            return source["id"], [], f"Unknown type: {stype}"
        return source["id"], res, None
    except Exception as exc:
        return source["id"], [], str(exc)


def deduplicate(items: list[dict]) -> list[dict]:
    seen_urls: set[str] = set()
    seen_titles: list[str] = []
    unique: list[dict] = []

    for item in items:
        clean_url = item["url"].split("?")[0].rstrip("/").lower()
        norm_title = normalize_title(item["title"])
        if clean_url in seen_urls:
            continue
        is_dup = False
        for prev in seen_titles:
            if difflib.SequenceMatcher(None, norm_title, prev).ratio() > 0.78:
                is_dup = True
                break
        if is_dup:
            continue
        seen_urls.add(clean_url)
        seen_titles.append(norm_title)
        unique.append(item)

    return unique


CAT_LABELS = {
    "us_tech": "US-Tech, KI & Builder",
    "munich_eu": "München, DACH & EU",
    "economy": "Wirtschaft & Märkte",
    "world": "Welt & Politik",
}
# Max lines per category in the token-saving feed the agent reads.
FEED_CAPS = {"us_tech": 50, "munich_eu": 35, "economy": 25, "world": 20}
GENERIC_SUMMARY_RE = re.compile(r"^(HN Diskussion:|Neues stark wachsendes Open-Source-Repository)")
JUNK_RE = re.compile(r"(nsfw|uncensored|18\+|porn|casino|betting|crack(ed)?\b|keygen|fuck|无审查)", re.I)


def display_source(item: dict) -> str:
    """Human-readable source name. HN items show the linked site, not 'Hacker News'."""
    sid = item.get("source_id", "")
    if sid == "techmeme":
        host = urllib.parse.urlparse(item.get("url", "")).netloc.lower().removeprefix("www.")
        return item.get("outlet") or host or "Techmeme"
    if sid.startswith("hackernews"):
        host = urllib.parse.urlparse(item.get("url", "")).netloc.lower().removeprefix("www.")
        return host if host and host != "news.ycombinator.com" else "Hacker News"
    return re.sub(r"\s*\(.*?\)\s*$", "", item.get("source", "")).strip() or "Quelle"


def feed_items(by_category: dict[str, list[dict]], exclude_urls: set[str] | None = None) -> dict[str, list[dict]]:
    """Drops junk, description-less repos and stories already covered in recent issues; caps each category."""
    exclude_urls = exclude_urls or set()
    out: dict[str, list[dict]] = {}
    for cat, items in by_category.items():
        kept = []
        for it in items:
            text = f"{it.get('title', '')} {it.get('summary', '')}"
            if JUNK_RE.search(text):
                continue
            if normalize_url(it.get("url", "")) in exclude_urls:
                continue
            if it.get("source_id") == "github_trending" and GENERIC_SUMMARY_RE.match(it.get("summary") or ""):
                continue
            kept.append(it)
        out[cat] = kept[: FEED_CAPS.get(cat, 25)]
    return out


def write_compact_markdown(date_str: str, by_category: dict[str, list[dict]], stats: dict, out_path: Path,
                           recent: dict | None = None) -> None:
    """Token-saving feed: one line per item, referenced by ID (URLs are resolved later by daily.py).
    `recent` = {"lines": [...], "urls": set()} from the last issues: covered URLs are dropped from the feed."""
    recent = recent or {"lines": [], "urls": set()}
    feed = feed_items(by_category, recent["urls"])
    shown = sum(len(v) for v in feed.values())
    hidden = sum(1 for items in by_category.values() for it in items
                 if normalize_url(it.get("url", "")) in recent["urls"])
    lines = [
        f"# Feed {date_str} | {stats['sources_ok']}/{stats['sources_total']} Quellen | "
        f"{stats['after_dedup']} Meldungen, davon {shown} gezeigt"
        + (f", {hidden} schon berichtete ausgeblendet" if hidden > 0 else ""),
        "Format: ID | Quelle | Signal | Titel :: Kurzinfo",
        "",
    ]
    if recent["lines"]:
        lines.append("## Bereits berichtet (nicht wiederholen; echte Fortsetzung -> follow_up mit diesem Schlüssel)")
        lines.extend(recent["lines"])
        lines.append("")
    for cat in ("us_tech", "munich_eu", "economy", "world"):
        entries = feed.get(cat, [])
        lines.append(f"## {cat} ({CAT_LABELS[cat]}, {len(entries)})")
        for it in entries:
            signal = "-"
            if it.get("source_id", "").startswith("hackernews") and it.get("score") is not None:
                signal = f"HN {it['score']} Pkt/{it.get('comments') or 0} Komm"
            elif it.get("score"):
                signal = f"{it['score']}"
            summary = it.get("summary") or ""
            if GENERIC_SUMMARY_RE.match(summary):
                summary = ""
            summary = clean_text(summary, 180)
            tail = f" :: {summary}" if summary else ""
            lines.append(f"{it['id']} | {display_source(it)} | {signal} | {it['title']}{tail}")
        lines.append("")
    out_path.write_text("\n".join(lines), encoding="utf-8")


def main(date_arg: str | None = None, recent: dict | None = None) -> int:
    config = json.loads(SOURCES_PATH.read_text(encoding="utf-8"))
    settings = config["settings"]
    sources = config["sources"]

    now_local = dt.datetime.now().astimezone()
    now_utc = now_local.astimezone(dt.timezone.utc)
    if date_arg is None and __name__ == "__main__" and len(sys.argv) > 1:
        date_arg = sys.argv[1]
    date_str = date_arg or now_local.strftime("%Y-%m-%d")

    all_items: list[dict] = []
    source_report: list[dict] = []

    print(f"[Founder Pulse] Collecting {len(sources)} sources for {date_str}...")

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
        futs = [ex.submit(fetch_source, s, settings, now_utc) for s in sources]
        for fut in concurrent.futures.as_completed(futs):
            sid, items, err = fut.result()
            if err:
                print(f"  [FAIL] {sid:20s} -> {err}")
                source_report.append({"id": sid, "ok": False, "count": 0, "error": err})
            else:
                print(f"  [OK]   {sid:20s} -> {len(items)} items")
                source_report.append({"id": sid, "ok": True, "count": len(items), "error": None})
                all_items.extend(items)

    total_fetched = len(all_items)
    unique_items = deduplicate(all_items)

    by_category: dict[str, list[dict]] = {
        "us_tech": [],
        "munich_eu": [],
        "economy": [],
        "world": [],
    }
    for it in unique_items:
        by_category.setdefault(it["category"], []).append(it)

    # Sort each category: items with scores first (desc), then newest
    for cat in by_category:
        by_category[cat].sort(
            key=lambda x: (1 if x.get("score") else 0, x.get("score") or 0, x.get("published") or ""),
            reverse=True,
        )

    stats = {
        "sources_total": len(sources),
        "sources_ok": sum(1 for r in source_report if r["ok"]),
        "sources_failed": sum(1 for r in source_report if not r["ok"]),
        "total_fetched": total_fetched,
        "after_dedup": len(unique_items),
        "per_category": {k: len(v) for k, v in by_category.items()},
    }

    RAW_DIR.mkdir(parents=True, exist_ok=True)
    raw_json_path = RAW_DIR / f"{date_str}.json"
    compact_md_path = RAW_DIR / f"{date_str}.compact.md"

    payload = {
        "date": date_str,
        "collected_at": now_local.isoformat(),
        "stats": stats,
        "source_report": sorted(source_report, key=lambda r: r["id"]),
        "by_category": by_category,
    }
    raw_json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    write_compact_markdown(date_str, by_category, stats, compact_md_path, recent)

    print(
        f"\nDone! {stats['sources_ok']}/{stats['sources_total']} sources OK | "
        f"{total_fetched} fetched -> {len(unique_items)} unique items."
    )
    print(f"  Raw JSON:   {raw_json_path}")
    print(f"  Compact MD: {compact_md_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
