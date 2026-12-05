#!/usr/bin/env python3
"""
Founder Pulse: one command for every deterministic step of the daily run.
The agent only selects stories and writes the draft; everything else happens here.

  python collector/daily.py prepare  [DATUM]            Feeds holen, kompakten Feed schreiben
  python collector/daily.py articles ID [ID ...] [--brief ID ...] [--date DATUM]
                                                         Volltexte für gewählte Meldungen holen
  python collector/daily.py check    [DATUM]            Entwurf prüfen (ohne zu veröffentlichen)
  python collector/daily.py publish  [DATUM] [--no-push] Prüfen, kompilieren, Index, git commit + push
  python collector/daily.py weekly-prepare               7-Tage-Bündel für den Weekly
  python collector/daily.py weekly-publish [WOCHE] [--no-push]

Files:
  data/raw/DATUM.json            Rohdaten (alle Meldungen mit URL)      -> wird committet
  data/raw/DATUM.compact.md      Feed für den Agenten (IDs statt URLs)  -> lokal
  data/raw/DATUM.articles.md     Volltexte für den Agenten              -> lokal (Urheberrecht!)
  data/raw/DATUM.articles.json   Volltext-Cache + fetch-Status          -> lokal
  data/drafts/DATUM.json         Entwurf des Agenten (Quellen als IDs)  -> lokal
  docs/data/daily/DATUM.json     Kompilierte Ausgabe für die Website    -> wird committet
"""

from __future__ import annotations

import datetime as dt
import json
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
for _stream in (sys.stdout, sys.stderr):  # Windows consoles default to cp1252; keep umlauts readable
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

import articles as article_mod  # noqa: E402
import fetch_daily  # noqa: E402
import update_index  # noqa: E402

ROOT = HERE.parent
RAW_DIR = ROOT / "data" / "raw"
DRAFT_DIR = ROOT / "data" / "drafts"
DAILY_DIR = ROOT / "docs" / "data" / "daily"
WEEKLY_DIR = ROOT / "docs" / "data" / "weekly"

CATEGORIES = ("us_tech", "munich_eu", "economy", "world")
WEEKDAYS_DE = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]
FACT_KEYS = ("founded", "hq", "founders", "funding", "business_model", "employees")
ARTICLE_WORDS = 900
BRIEF_ARTICLE_WORDS = 220
MAX_ARTICLES = 6
MAX_BRIEF_ARTICLES = 6

# (min_words, max_words) per text field. Below min = error, above max = error.
LIMITS = {
    "headline_of_day": (6, 30),
    "in_60_seconds.text": (10, 45),
    "explainer.headline": (5, 20),
    "explainer.gist": (20, 60),
    "explainer.what_happened": (60, 160),
    "explainer.who.description": (12, 70),
    "explainer.backstory": (45, 140),
    "explainer.why_it_matters": (45, 140),
    "explainer.takeaway": (25, 90),
    "explainer.terms.explanation": (6, 40),
    "profile.one_liner": (6, 30),
    "profile.problem": (35, 110),
    "profile.product": (35, 110),
    "profile.customers_and_money": (30, 110),
    "profile.why_now": (25, 90),
    "profile.open_questions": (15, 70),
    "brief.headline": (4, 18),
    "brief.text": (30, 90),
    "idea.problem": (20, 80),
    "idea.why_now": (15, 70),
    "idea.first_test": (15, 70),
    "radar.one_liner": (5, 30),
}


# ----------------------------------------------------------------- helpers

def today() -> str:
    return dt.datetime.now().astimezone().strftime("%Y-%m-%d")


def words(text) -> int:
    return len(str(text or "").split())


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def raw_index(date: str) -> dict[str, dict]:
    path = RAW_DIR / f"{date}.json"
    if not path.exists():
        sys.exit(f"[FEHLER] {path} fehlt. Erst `python collector/daily.py prepare {date}` ausführen.")
    payload = load_json(path)
    return {it["id"]: it for items in payload.get("by_category", {}).values() for it in items}


def raw_stats(date: str) -> dict:
    path = RAW_DIR / f"{date}.json"
    return load_json(path).get("stats", {}) if path.exists() else {}


def article_cache(date: str) -> dict[str, dict]:
    path = RAW_DIR / f"{date}.articles.json"
    return load_json(path) if path.exists() else {}


def git(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, encoding="utf-8")


# ----------------------------------------------------------------- prepare

def cmd_prepare(date: str) -> int:
    rc = fetch_daily.main(date)
    feed = RAW_DIR / f"{date}.compact.md"
    if rc == 0 and feed.exists():
        size = feed.stat().st_size
        lines = sum(1 for ln in feed.read_text(encoding="utf-8").splitlines() if " | " in ln)
        print(f"\nFeed für den Agenten: {feed.relative_to(ROOT)}  ({lines} Meldungen, {size / 1024:.0f} KB, ~{size // 4:,} Tokens)")
        print(f"Nächster Schritt: Feed lesen, 3 Erklär-Stories + 1 Profil wählen, dann\n"
              f"  python collector/daily.py articles <ID> <ID> <ID> <ID> --brief <ID> ... --date {date}")
    return rc


# ----------------------------------------------------------------- articles

def cmd_articles(ids: list[str], brief_ids: list[str], date: str) -> int:
    index = raw_index(date)
    unknown = [i for i in ids + brief_ids if i not in index]
    if unknown:
        print(f"[FEHLER] Unbekannte IDs (nicht im Feed vom {date}): {', '.join(unknown)}")
        return 1
    if len(ids) > MAX_ARTICLES or len(brief_ids) > MAX_BRIEF_ARTICLES:
        print(f"[FEHLER] Maximal {MAX_ARTICLES} Volltexte und {MAX_BRIEF_ARTICLES} --brief-Anrisse pro Lauf.")
        return 1

    cache = article_cache(date)
    ua = load_json(ROOT / "sources.json")["settings"]["user_agent"]
    jobs = [(i, ARTICLE_WORDS) for i in ids] + [(i, BRIEF_ARTICLE_WORDS) for i in brief_ids]
    for item_id, max_words in jobs:
        item = index[item_id]
        res = article_mod.fetch_article(item["url"], max_words=max_words, user_agent=ua)
        res.update({"id": item_id, "url": item["url"], "feed_title": item["title"],
                    "source": fetch_daily.display_source(item), "role": "brief" if max_words == BRIEF_ARTICLE_WORDS else "full"})
        cache[item_id] = res
        status = "OK  " if res["ok"] else "FAIL"
        print(f"  [{status}] {item_id:14s} {res['words']:5d} Wörter  {res['source']:22s} {res['error'] or ''}")

    (RAW_DIR / f"{date}.articles.json").write_text(json.dumps(cache, ensure_ascii=False, indent=1), encoding="utf-8")

    lines = [f"# Volltexte {date}", "Nur diese Texte sind Faktenbasis für Erklär-Stories und Profil.", ""]
    for item_id, res in cache.items():
        flag = "OK" if res["ok"] else f"FEHLGESCHLAGEN ({res['error']})"
        lines.append(f"## [{item_id}] {res['feed_title']}")
        lines.append(f"Quelle: {res['source']} | Status: {flag} | {res['words']} Wörter | Rolle: {res['role']}")
        lines.append("")
        lines.append(res["text"] or "(kein Text)")
        lines.append("")
    out = RAW_DIR / f"{date}.articles.md"
    out.write_text("\n".join(lines), encoding="utf-8")
    failed = [r["id"] for r in cache.values() if not r["ok"]]
    print(f"\nGeschrieben: {out.relative_to(ROOT)} ({out.stat().st_size / 1024:.0f} KB)")
    if failed:
        print(f"Ohne Volltext: {', '.join(failed)}. Für diese keine Erklär-Story/kein Profil schreiben, Ersatz wählen.")
    return 0


# ----------------------------------------------------------------- validation

class Report:
    def __init__(self) -> None:
        self.errors: list[str] = []
        self.warnings: list[str] = []

    def err(self, msg: str) -> None:
        self.errors.append(msg)

    def warn(self, msg: str) -> None:
        self.warnings.append(msg)


def check_text(rep: Report, label: str, value, limit_key: str, required: bool = True) -> None:
    if value is None or (isinstance(value, str) and not value.strip()):
        if required:
            rep.err(f"{label}: fehlt")
        return
    if not isinstance(value, str):
        rep.err(f"{label}: muss Text sein")
        return
    lo, hi = LIMITS[limit_key]
    n = words(value)
    if n < lo:
        rep.err(f"{label}: zu kurz ({n} Wörter, mindestens {lo}). Mehr erklären, nicht auffüllen.")
    elif n > hi:
        rep.err(f"{label}: zu lang ({n} Wörter, höchstens {hi}).")
    if "http://" in value or "https://" in value:
        rep.err(f"{label}: keine URLs im Fließtext, Quellen gehören in `sources`.")


def check_sources(rep: Report, label: str, sources, index: dict, cache: dict, need_fulltext: bool) -> None:
    if not isinstance(sources, list) or not sources:
        rep.err(f"{label}.sources: mindestens eine Quellen-ID angeben")
        return
    for sid in sources:
        if not isinstance(sid, str) or sid not in index:
            rep.err(f"{label}.sources: '{sid}' ist keine ID aus dem heutigen Feed")
    if need_fulltext and not any(isinstance(s, str) and cache.get(s, {}).get("ok") and cache[s].get("role") == "full"
                                 for s in sources):
        rep.err(f"{label}: keine Quelle mit Volltext. Erst `articles <ID>` holen oder andere Story wählen.")


def check_facts(rep: Report, label: str, facts) -> None:
    if facts is None:
        return
    if not isinstance(facts, dict):
        rep.err(f"{label}.facts: muss Objekt sein")
        return
    for key, val in facts.items():
        if key not in FACT_KEYS:
            rep.err(f"{label}.facts.{key}: unbekanntes Feld (erlaubt: {', '.join(FACT_KEYS)})")
        elif val is not None and (not isinstance(val, str) or len(val) > 90):
            rep.err(f"{label}.facts.{key}: kurzer Text (max. 90 Zeichen) oder null")


def validate(draft: dict, date: str) -> Report:
    rep = Report()
    index = raw_index(date)
    cache = article_cache(date)

    if draft.get("date") != date:
        rep.err(f"date: muss '{date}' sein")
    check_text(rep, "headline_of_day", draft.get("headline_of_day"), "headline_of_day")

    # explainers
    explainers = draft.get("explainers") or []
    if len(explainers) != 3:
        rep.err(f"explainers: genau 3 erwartet, gefunden {len(explainers)}")
    ids = set()
    for n, ex in enumerate(explainers, 1):
        lab = f"explainers[{n}]"
        ids.add(ex.get("id"))
        if ex.get("id") != f"e{n}":
            rep.err(f"{lab}.id: muss 'e{n}' sein")
        if ex.get("category") not in CATEGORIES:
            rep.err(f"{lab}.category: eins von {CATEGORIES}")
        if not ex.get("kicker") or words(ex.get("kicker")) > 4:
            rep.err(f"{lab}.kicker: 1-4 Wörter Thema")
        for field in ("headline", "gist", "what_happened", "backstory", "why_it_matters", "takeaway"):
            check_text(rep, f"{lab}.{field}", ex.get(field), f"explainer.{field}")
        who = ex.get("who") or {}
        if not who.get("name"):
            rep.err(f"{lab}.who.name: fehlt (Wer steckt dahinter?)")
        check_text(rep, f"{lab}.who.description", who.get("description"), "explainer.who.description")
        check_facts(rep, f"{lab}.who", who.get("facts"))
        terms = ex.get("terms") or []
        if len(terms) > 3:
            rep.err(f"{lab}.terms: höchstens 3")
        for t_i, term in enumerate(terms, 1):
            if not term.get("term"):
                rep.err(f"{lab}.terms[{t_i}].term: fehlt")
            check_text(rep, f"{lab}.terms[{t_i}].explanation", term.get("explanation"), "explainer.terms.explanation")
        check_sources(rep, lab, ex.get("sources"), index, cache, need_fulltext=True)

    # profile (optional but encouraged)
    prof = draft.get("profile")
    if prof:
        if not prof.get("name"):
            rep.err("profile.name: fehlt")
        if prof.get("category") not in CATEGORIES:
            rep.err(f"profile.category: eins von {CATEGORIES}")
        for field in ("one_liner", "problem", "product", "customers_and_money", "why_now", "open_questions"):
            check_text(rep, f"profile.{field}", prof.get(field), f"profile.{field}")
        check_facts(rep, "profile", prof.get("facts"))
        check_sources(rep, "profile", prof.get("sources"), index, cache, need_fulltext=True)
    else:
        rep.warn("profile: kein Startup-Profil heute")

    # briefs
    briefs = draft.get("briefs") or []
    if not 5 <= len(briefs) <= 8:
        rep.err(f"briefs: 5 bis 8 erwartet, gefunden {len(briefs)}")
    for n, br in enumerate(briefs, 1):
        lab = f"briefs[{n}]"
        ids.add(br.get("id"))
        if br.get("id") != f"b{n}":
            rep.err(f"{lab}.id: muss 'b{n}' sein")
        if br.get("category") not in CATEGORIES:
            rep.err(f"{lab}.category: eins von {CATEGORIES}")
        check_text(rep, f"{lab}.headline", br.get("headline"), "brief.headline")
        check_text(rep, f"{lab}.text", br.get("text"), "brief.text")
        check_sources(rep, lab, br.get("sources"), index, cache, need_fulltext=False)

    if prof:
        ids.add("p1")

    # 60 seconds
    sixty = draft.get("in_60_seconds") or []
    if not 3 <= len(sixty) <= 5:
        rep.err(f"in_60_seconds: 3 bis 5 Punkte erwartet, gefunden {len(sixty)}")
    for n, pt in enumerate(sixty, 1):
        check_text(rep, f"in_60_seconds[{n}].text", pt.get("text"), "in_60_seconds.text")
        if pt.get("ref") and pt["ref"] not in ids:
            rep.err(f"in_60_seconds[{n}].ref: '{pt['ref']}' gibt es nicht (erlaubt: {', '.join(sorted(i for i in ids if i))})")

    # idea
    idea = draft.get("idea")
    if not idea:
        rep.err("idea: fehlt")
    else:
        if not idea.get("title"):
            rep.err("idea.title: fehlt")
        for field in ("problem", "why_now", "first_test"):
            check_text(rep, f"idea.{field}", idea.get(field), f"idea.{field}")
        for ref in idea.get("based_on") or []:
            if ref not in ids:
                rep.err(f"idea.based_on: '{ref}' gibt es nicht")

    # radar
    radar = draft.get("radar") or []
    if len(radar) > 6:
        rep.err("radar: höchstens 6 Einträge")
    for n, rd in enumerate(radar, 1):
        if rd.get("source") not in index:
            rep.err(f"radar[{n}].source: '{rd.get('source')}' ist keine ID aus dem Feed")
        if not rd.get("title"):
            rep.err(f"radar[{n}].title: fehlt")
        check_text(rep, f"radar[{n}].one_liner", rd.get("one_liner"), "radar.one_liner")

    # duplicates: the same source should not anchor two stories
    anchors = [s.get("sources", [None])[0] for s in explainers + briefs if s.get("sources")]
    dupes = {a for a in anchors if anchors.count(a) > 1}
    if dupes:
        rep.err(f"Dieselbe Hauptquelle in mehreren Stories: {', '.join(dupes)}. Eine Story = ein Ereignis.")
    return rep


# ----------------------------------------------------------------- compile

def resolve_sources(ids: list[str], index: dict) -> list[dict]:
    out, seen = [], set()
    for sid in ids:
        item = index.get(sid)
        if not item or item["url"] in seen:
            continue
        seen.add(item["url"])
        entry = {"name": fetch_daily.display_source(item), "url": item["url"]}
        if item.get("hn_url"):
            entry["discussion_url"] = item["hn_url"]
        out.append(entry)
    return out


def clean_facts(facts) -> dict:
    return {k: v.strip() for k, v in (facts or {}).items() if k in FACT_KEYS and isinstance(v, str) and v.strip()}


def compile_draft(draft: dict, date: str) -> dict:
    index = raw_index(date)
    stats = raw_stats(date)
    day = dt.date.fromisoformat(date)

    explainers = []
    for ex in draft["explainers"]:
        e = {k: ex[k] for k in ("id", "category", "kicker", "headline", "gist", "what_happened",
                               "backstory", "why_it_matters", "takeaway")}
        e["who"] = {"name": ex["who"]["name"], "description": ex["who"]["description"],
                    "facts": clean_facts(ex["who"].get("facts"))}
        e["terms"] = ex.get("terms") or []
        e["sources"] = resolve_sources(ex["sources"], index)
        e["deep_dive_prompt"] = ex.get("deep_dive_prompt") or ""
        explainers.append(e)

    profile = None
    if draft.get("profile"):
        p = draft["profile"]
        profile = {k: p[k] for k in ("name", "one_liner", "category", "problem", "product",
                                     "customers_and_money", "why_now", "open_questions")}
        profile["id"] = "p1"
        profile["facts"] = clean_facts(p.get("facts"))
        profile["sources"] = resolve_sources(p["sources"], index)

    briefs = [{**{k: b[k] for k in ("id", "category", "headline", "text")},
               "sources": resolve_sources(b["sources"], index)} for b in draft["briefs"]]

    radar = []
    for r in draft.get("radar") or []:
        item = index[r["source"]]
        radar.append({"title": r["title"], "one_liner": r["one_liner"], "url": item["url"],
                      "via": fetch_daily.display_source(item) if not item["source_id"].startswith("hackernews") else "Show HN"})

    total_words = words(draft.get("headline_of_day"))
    total_words += sum(words(p.get("text")) for p in draft.get("in_60_seconds", []))
    for ex in draft["explainers"]:
        total_words += sum(words(ex.get(f)) for f in ("gist", "what_happened", "backstory", "why_it_matters", "takeaway"))
        total_words += words(ex["who"].get("description")) + sum(words(t.get("explanation")) for t in ex.get("terms") or [])
    if draft.get("profile"):
        total_words += sum(words(draft["profile"].get(f)) for f in ("problem", "product", "customers_and_money", "why_now", "open_questions"))
    total_words += sum(words(b.get("text")) for b in draft["briefs"])

    return {
        "schema": 2,
        "date": date,
        "weekday_de": WEEKDAYS_DE[day.weekday()],
        "generated_at": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "reading_time_min": max(3, round(total_words / 200)),
        "word_count": total_words,
        "stats": {"sources_ok": stats.get("sources_ok"), "sources_total": stats.get("sources_total"),
                  "items": stats.get("after_dedup")},
        "headline_of_day": draft["headline_of_day"],
        "in_60_seconds": draft["in_60_seconds"],
        "explainers": explainers,
        "profile": profile,
        "briefs": briefs,
        "idea": draft["idea"],
        "radar": radar,
    }


# ----------------------------------------------------------------- check / publish

def load_draft(date: str) -> dict | None:
    path = DRAFT_DIR / f"{date}.json"
    if not path.exists():
        print(f"[FEHLER] Entwurf fehlt: {path.relative_to(ROOT)}")
        return None
    try:
        return load_json(path)
    except json.JSONDecodeError as exc:
        print(f"[FEHLER] {path.relative_to(ROOT)} ist kein gültiges JSON: {exc}")
        return None


def print_report(rep: Report) -> None:
    for w in rep.warnings:
        print(f"  [HINWEIS] {w}")
    for e in rep.errors:
        print(f"  [FEHLER]  {e}")
    if rep.errors:
        print(f"\n{len(rep.errors)} Fehler. Entwurf korrigieren und erneut ausführen.")
    else:
        print("Entwurf ist gültig.")


def cmd_check(date: str) -> int:
    draft = load_draft(date)
    if draft is None:
        return 1
    rep = validate(draft, date)
    print_report(rep)
    return 1 if rep.errors else 0


def commit_and_push(paths: list[str], message: str, push: bool) -> int:
    git("add", *paths)
    if not git("diff", "--cached", "--quiet").returncode:
        print("Git: keine Änderungen zu committen.")
        return 0
    res = git("commit", "-m", message)
    if res.returncode:
        print(f"[FEHLER] git commit: {res.stderr.strip() or res.stdout.strip()}")
        return 2
    print(f"Git: committet ({message}).")
    if not push:
        print("Git: --no-push, nichts hochgeladen.")
        return 0
    pull = git("pull", "--rebase", "--autostash")
    if pull.returncode:
        print(f"[FEHLER] git pull --rebase: {pull.stderr.strip()}")
        return 2
    res = git("push")
    if res.returncode:
        print(f"[FEHLER] git push: {res.stderr.strip()}")
        return 2
    print("Git: gepusht. GitHub Pages ist in ca. 1 Minute aktualisiert.")
    return 0


def cmd_publish(date: str, push: bool) -> int:
    draft = load_draft(date)
    if draft is None:
        return 1
    rep = validate(draft, date)
    print_report(rep)
    if rep.errors:
        return 1
    out = DAILY_DIR / f"{date}.json"
    DAILY_DIR.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(compile_draft(draft, date), ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Kompiliert: {out.relative_to(ROOT)}")
    update_index.main()
    return commit_and_push(
        [f"docs/data/daily/{date}.json", "docs/data/index.json", f"data/raw/{date}.json"],
        f"Daily briefing {date}", push)


def cmd_weekly_prepare() -> int:
    import prepare_weekly
    return prepare_weekly.main()


def cmd_weekly_publish(week: str | None, push: bool) -> int:
    files = sorted(WEEKLY_DIR.glob("*.json"))
    path = WEEKLY_DIR / f"{week}.json" if week else (files[-1] if files else None)
    if not path or not path.exists():
        print("[FEHLER] Keine Weekly-Datei unter docs/data/weekly/ gefunden.")
        return 1
    try:
        w = load_json(path)
    except json.JSONDecodeError as exc:
        print(f"[FEHLER] {path.name} ist kein gültiges JSON: {exc}")
        return 1
    missing = [k for k in ("week_id", "title", "subtitle", "executive_synthesis", "teardowns", "startup_ideas") if not w.get(k)]
    if missing:
        print(f"[FEHLER] {path.name}: Pflichtfelder fehlen: {', '.join(missing)}")
        return 1
    update_index.main()
    return commit_and_push([f"docs/data/weekly/{path.name}", "docs/data/index.json"], f"Weekly deep dive {w['week_id']}", push)


# ----------------------------------------------------------------- CLI

def main(argv: list[str]) -> int:
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(__doc__)
        return 0
    cmd, rest = argv[0], argv[1:]
    push = "--no-push" not in rest
    rest = [a for a in rest if a != "--no-push"]
    date_re = re.compile(r"^\d{4}-\d{2}-\d{2}$")

    if cmd == "prepare":
        return cmd_prepare(rest[0] if rest else today())
    if cmd == "articles":
        date = today()
        if "--date" in rest:
            i = rest.index("--date")
            date = rest[i + 1]
            rest = rest[:i] + rest[i + 2:]
        full, brief = rest, []
        if "--brief" in rest:
            i = rest.index("--brief")
            full, brief = rest[:i], rest[i + 1:]
        if not full and not brief:
            print("[FEHLER] Mindestens eine ID angeben.")
            return 1
        return cmd_articles(full, brief, date)
    if cmd == "check":
        return cmd_check(rest[0] if rest and date_re.match(rest[0]) else today())
    if cmd == "publish":
        return cmd_publish(rest[0] if rest and date_re.match(rest[0]) else today(), push)
    if cmd == "weekly-prepare":
        return cmd_weekly_prepare()
    if cmd == "weekly-publish":
        return cmd_weekly_publish(rest[0] if rest else None, push)
    print(f"Unbekannter Befehl: {cmd}\n{__doc__}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
