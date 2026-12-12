#!/usr/bin/env python3
"""
Founder Pulse: one command for every deterministic step of the daily run.
The agent only selects stories and writes the draft; everything else happens here.

  python collector/daily.py prepare  [DATUM]            Feeds holen, kompakten Feed schreiben
  python collector/daily.py articles [--date DATUM]     Volltexte für die Auswahl in data/drafts/DATUM.picks.json
  python collector/daily.py articles ID [ID ...] [--brief ID ...] [--date DATUM]
                                                         dasselbe mit IDs direkt (manuell)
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
import math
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
import podcast as podcast_mod  # noqa: E402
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
MAX_ARTICLES = 8  # 4 picks + spares + replacements after a failed fetch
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
    "explainer.counterpoint": (15, 70),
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
        sys.exit(f"[FEHLER] {path} fehlt. Erst `python collector/daily.py prepare` ausführen.")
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


RECENT_ISSUES = 4


def _issue_stories(issue: dict) -> list[tuple[str, str, str | None]]:
    """(id, headline, anchor_url) per story. Only the main (first) source counts as "covered":
    a side mention in another story is not a reason to block a story later."""
    def anchor(srcs, fallback=None):
        if isinstance(fallback, str) and fallback:
            return fallback
        if isinstance(srcs, list) and srcs and isinstance(srcs[0], dict) and isinstance(srcs[0].get("url"), str):
            return srcs[0]["url"]
        return None

    stories = []
    if issue.get("schema") == 2:
        groups = [issue.get("explainers"), [issue.get("profile")], issue.get("briefs")]
        for group in groups:
            for s in group if isinstance(group, list) else []:
                if not isinstance(s, dict):
                    continue
                sid = s.get("id") or ("p1" if s is issue.get("profile") else None)
                head = s.get("headline") or (f"Profil: {s.get('name')}" if s.get("name") else None)
                stories.append((sid, head, anchor(s.get("sources"))))
    else:  # schema 1: source_url is the main source
        for s in issue.get("stories") if isinstance(issue.get("stories"), list) else []:
            if isinstance(s, dict):
                stories.append((s.get("id"), s.get("headline"), anchor(s.get("sources"), s.get("source_url"))))
    return [(sid, head, url) for sid, head, url in stories if isinstance(sid, str) and isinstance(head, str)]


def recent_coverage(date: str, n: int = RECENT_ISSUES) -> dict:
    """Stories of the last `n` readable issues before `date` (never the same day, so re-running publish works).
    Returns {"lines", "urls" (normalized anchor URLs), "keys" {"DATE/ID": {date,id,headline}}, "url_keys"}.
    Broken issue files are skipped and do not use up one of the n slots."""
    out = {"lines": [], "urls": set(), "keys": {}, "url_keys": {}}
    if not DAILY_DIR.exists():
        return out
    used = 0
    for path in sorted((p for p in DAILY_DIR.glob("*.json") if p.stem < date), reverse=True):
        if used >= n:
            break
        try:
            issue = load_json(path)
            if not isinstance(issue, dict):
                continue
            stories = _issue_stories(issue)
        except Exception:
            continue
        used += 1
        day = issue.get("date") if isinstance(issue.get("date"), str) else path.stem
        for sid, headline, url in stories:
            key = f"{day}/{sid}"
            out["keys"][key] = {"date": day, "id": sid, "headline": headline}
            out["lines"].append(f"{key} | {headline}")
            if url:
                norm = fetch_daily.normalize_url(url)
                out["urls"].add(norm)
                out["url_keys"].setdefault(norm, key)
    return out


# ----------------------------------------------------------------- prepare

def cmd_prepare(date: str) -> int:
    recent = recent_coverage(date)
    rc = fetch_daily.main(date, recent)
    feed = RAW_DIR / f"{date}.compact.md"
    if rc == 0 and feed.exists():
        size = feed.stat().st_size
        lines = sum(1 for ln in feed.read_text(encoding="utf-8").splitlines()
                    if " | " in ln and not re.match(r"\d{4}-\d{2}-\d{2}/", ln))
        print(f"\nFeed für den Agenten: {feed.relative_to(ROOT)}  ({lines} Meldungen, {size / 1024:.0f} KB, ~{size // 4:,} Tokens)")
        print(f"Nächster Schritt: Feed lesen, Stories wählen, Auswahl speichern in data/drafts/{date}.picks.json\n"
              '  {"full": ["ID", ...], "brief": ["ID", ...]}\n'
              "dann: python collector/daily.py articles")
    return rc


# ----------------------------------------------------------------- articles

def load_picks(date: str) -> tuple[list[str], list[str]] | None:
    """Reads data/drafts/DATE.picks.json: {"full": [IDs], "brief": [IDs]}."""
    path = DRAFT_DIR / f"{date}.picks.json"
    if not path.exists():
        print(f"[FEHLER] {path.relative_to(ROOT)} fehlt. Erst die Auswahl als "
              '{"full": ["ID", ...], "brief": ["ID", ...]} dort speichern.')
        return None
    try:
        picks = load_json(path)
    except json.JSONDecodeError as exc:
        print(f"[FEHLER] {path.relative_to(ROOT)} ist kein gültiges JSON: {exc}")
        return None
    if not isinstance(picks, dict):
        print(f"[FEHLER] {path.relative_to(ROOT)} muss ein Objekt mit \"full\" und \"brief\" sein.")
        return None
    full, brief = picks.get("full", []), picks.get("brief", [])
    if not isinstance(full, list) or not isinstance(brief, list) or not all(isinstance(i, str) for i in full + brief):
        print(f"[FEHLER] {path.relative_to(ROOT)}: \"full\" und \"brief\" müssen Listen von IDs (Text) sein.")
        return None
    if not full and not brief:
        print(f"[FEHLER] {path.relative_to(ROOT)}: keine IDs angegeben.")
        return None
    print(f"Auswahl aus {path.relative_to(ROOT)}: {len(full)} Volltexte, {len(brief)} Anrisse")
    return full, brief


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
        role = "brief" if max_words == BRIEF_ARTICLE_WORDS else "full"
        cached = cache.get(item_id)
        if cached and cached.get("ok") and cached.get("role") == role:
            # Already fetched successfully: keep it (a re-run must never replace a good text with a failure).
            print(f"  [OK  ] {item_id:14s} {cached['words']:5d} Wörter  {cached['source']:22s} (bereits geholt)")
            continue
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


def as_dict(rep: Report, label: str, value, required: bool = True) -> dict | None:
    if value is None:
        if required:
            rep.err(f"{label}: fehlt")
        return None
    if not isinstance(value, dict):
        rep.err(f"{label}: muss ein Objekt {{...}} sein")
        return None
    return value


def as_list(rep: Report, label: str, value, required: bool = True) -> list:
    if value is None:
        if required:
            rep.err(f"{label}: fehlt")
        return []
    if not isinstance(value, list):
        rep.err(f"{label}: muss eine Liste [...] sein")
        return []
    return value


def check_label(rep: Report, label: str, value, max_words: int) -> None:
    """Short single-line strings such as names, kickers, titles."""
    if not isinstance(value, str) or not value.strip():
        rep.err(f"{label}: fehlt oder ist kein Text")
    elif words(value) > max_words:
        rep.err(f"{label}: höchstens {max_words} Wörter")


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


def check_sources(rep: Report, label: str, sources, index: dict, cache: dict, need_fulltext: bool) -> str | None:
    """Returns the anchor (first) source ID if the list is usable."""
    if not isinstance(sources, list) or not sources:
        rep.err(f"{label}.sources: Liste mit mindestens einer Quellen-ID angeben")
        return None
    ok = True
    for sid in sources:
        if not isinstance(sid, str) or sid not in index:
            rep.err(f"{label}.sources: '{sid}' ist keine ID aus dem heutigen Feed")
            ok = False
    if need_fulltext and not any(isinstance(s, str) and cache.get(s, {}).get("ok") and cache[s].get("role") == "full"
                                 for s in sources):
        rep.err(f"{label}: keine Quelle mit Volltext. ID in data/drafts/DATUM.picks.json unter \"full\" eintragen und `python collector/daily.py articles` ausführen, oder andere Story wählen.")
    return sources[0] if ok else None


def check_facts(rep: Report, label: str, facts) -> None:
    if facts is None:
        return
    if not isinstance(facts, dict):
        rep.err(f"{label}.facts: muss ein Objekt {{...}} oder null sein")
        return
    for key, val in facts.items():
        if key not in FACT_KEYS:
            rep.err(f"{label}.facts.{key}: unbekanntes Feld (erlaubt: {', '.join(FACT_KEYS)})")
        elif val is not None and (not isinstance(val, str) or len(val) > 90):
            rep.err(f"{label}.facts.{key}: kurzer Text (max. 90 Zeichen) oder null")


def validate(draft, date: str) -> Report:
    """Never raises on malformed drafts: every problem becomes an error message.
    Labels use the JSON index (0-based) plus the expected id, e.g. explainers[0] (e1)."""
    rep = Report()
    if not isinstance(draft, dict):
        rep.err("Der Entwurf muss ein JSON-Objekt {...} sein.")
        return rep
    index = raw_index(date)
    cache = article_cache(date)
    recent = recent_coverage(date)
    ids: set[str] = set()
    anchors: list[str] = []
    counterpoints = 0

    if draft.get("date") != date:
        rep.err(f"date: muss '{date}' sein")
    check_text(rep, "headline_of_day", draft.get("headline_of_day"), "headline_of_day")

    # explainers
    explainers = as_list(rep, "explainers", draft.get("explainers"))
    if len(explainers) != 3:
        rep.err(f"explainers: genau 3 erwartet, gefunden {len(explainers)}")
    cats = []
    for i, ex in enumerate(explainers):
        want = f"e{i + 1}"
        lab = f"explainers[{i}] ({want})"
        ex = as_dict(rep, lab, ex)
        if ex is None:
            continue
        if ex.get("id") != want:
            rep.err(f"{lab}.id: muss '{want}' sein")
        else:
            ids.add(want)
        if ex.get("category") not in CATEGORIES:
            rep.err(f"{lab}.category: eins von {', '.join(CATEGORIES)}")
        cats.append(ex.get("category"))
        check_label(rep, f"{lab}.kicker", ex.get("kicker"), 4)
        for field in ("headline", "gist", "what_happened", "backstory", "why_it_matters", "takeaway"):
            check_text(rep, f"{lab}.{field}", ex.get(field), f"explainer.{field}")
        who = as_dict(rep, f"{lab}.who", ex.get("who"))
        if who is not None:
            check_label(rep, f"{lab}.who.name", who.get("name"), 12)
            check_text(rep, f"{lab}.who.description", who.get("description"), "explainer.who.description")
            check_facts(rep, f"{lab}.who", who.get("facts"))
        terms = as_list(rep, f"{lab}.terms", ex.get("terms"), required=False)
        if len(terms) > 3:
            rep.err(f"{lab}.terms: höchstens 3")
        for t_i, term in enumerate(terms):
            term = as_dict(rep, f"{lab}.terms[{t_i}]", term)
            if term is None:
                continue
            check_label(rep, f"{lab}.terms[{t_i}].term", term.get("term"), 8)
            check_text(rep, f"{lab}.terms[{t_i}].explanation", term.get("explanation"), "explainer.terms.explanation")
        if ex.get("deep_dive_prompt") is not None and not isinstance(ex.get("deep_dive_prompt"), str):
            rep.err(f"{lab}.deep_dive_prompt: muss Text sein")
        follow = ex.get("follow_up")
        if follow is not None and (not isinstance(follow, str) or follow not in recent["keys"]):
            rep.err(f"{lab}.follow_up: '{follow}' ist kein Schlüssel aus 'Bereits berichtet' (Format JJJJ-MM-TT/ID) oder null")
        if ex.get("counterpoint") is not None:
            counterpoints += 1
            check_text(rep, f"{lab}.counterpoint", ex.get("counterpoint"), "explainer.counterpoint")
            srcs = ex.get("sources") if isinstance(ex.get("sources"), list) else []
            backed = {s for s in srcs if isinstance(s, str) and cache.get(s, {}).get("ok")}
            if len(backed) < 2:
                rep.err(f"{lab}.counterpoint: nur mit mindestens zwei geholten Quellen-Texten erlaubt, sonst null")
        anchor = check_sources(rep, lab, ex.get("sources"), index, cache, need_fulltext=True)
        if anchor:
            anchors.append(anchor)
    if counterpoints > 1:
        rep.err("counterpoint: höchstens eine Erklär-Story pro Ausgabe darf eine Gegenposition haben")
    if len(explainers) == 3:
        if "munich_eu" not in cats:
            rep.err("explainers: mindestens eine Erklär-Story aus munich_eu")
        if cats.count("world") > 1:
            rep.err("explainers: höchstens eine Erklär-Story aus world")

    # profile (optional but encouraged)
    prof = draft.get("profile")
    if prof is None:
        rep.warn("profile: kein Startup-Profil heute")
    else:
        prof = as_dict(rep, "profile", prof)
    if prof is not None:
        check_label(rep, "profile.name", prof.get("name"), 8)
        if prof.get("category") not in CATEGORIES:
            rep.err(f"profile.category: eins von {', '.join(CATEGORIES)}")
        for field in ("one_liner", "problem", "product", "customers_and_money", "why_now", "open_questions"):
            check_text(rep, f"profile.{field}", prof.get(field), f"profile.{field}")
        check_facts(rep, "profile", prof.get("facts"))
        for field in ("follow_up", "counterpoint"):
            if prof.get(field) is not None:
                rep.err(f"profile.{field}: gibt es nur bei Erklär-Stories, hier weglassen")
        anchor = check_sources(rep, "profile", prof.get("sources"), index, cache, need_fulltext=True)
        if anchor:
            anchors.append(anchor)
        ids.add("p1")

    # briefs
    briefs = as_list(rep, "briefs", draft.get("briefs"))
    if not 5 <= len(briefs) <= 8:
        rep.err(f"briefs: 5 bis 8 erwartet, gefunden {len(briefs)}")
    for i, br in enumerate(briefs):
        want = f"b{i + 1}"
        lab = f"briefs[{i}] ({want})"
        br = as_dict(rep, lab, br)
        if br is None:
            continue
        if br.get("id") != want:
            rep.err(f"{lab}.id: muss '{want}' sein")
        else:
            ids.add(want)
        if br.get("category") not in CATEGORIES:
            rep.err(f"{lab}.category: eins von {', '.join(CATEGORIES)}")
        check_text(rep, f"{lab}.headline", br.get("headline"), "brief.headline")
        check_text(rep, f"{lab}.text", br.get("text"), "brief.text")
        for field in ("follow_up", "counterpoint"):
            if br.get(field) is not None:
                rep.err(f"{lab}.{field}: gibt es nur bei Erklär-Stories, hier weglassen")
        anchor = check_sources(rep, lab, br.get("sources"), index, cache, need_fulltext=False)
        if anchor:
            anchors.append(anchor)

    allowed = ", ".join(sorted(ids))

    # 60 seconds
    sixty = as_list(rep, "in_60_seconds", draft.get("in_60_seconds"))
    if not 3 <= len(sixty) <= 5:
        rep.err(f"in_60_seconds: 3 bis 5 Punkte erwartet, gefunden {len(sixty)}")
    for i, pt in enumerate(sixty):
        pt = as_dict(rep, f"in_60_seconds[{i}]", pt)
        if pt is None:
            continue
        check_text(rep, f"in_60_seconds[{i}].text", pt.get("text"), "in_60_seconds.text")
        ref = pt.get("ref")
        if ref is not None and (not isinstance(ref, str) or ref not in ids):
            rep.err(f"in_60_seconds[{i}].ref: '{ref}' gibt es nicht (erlaubt: {allowed})")

    # idea
    idea = as_dict(rep, "idea", draft.get("idea"))
    if idea is not None:
        check_label(rep, "idea.title", idea.get("title"), 12)
        for field in ("problem", "why_now", "first_test"):
            check_text(rep, f"idea.{field}", idea.get(field), f"idea.{field}")
        for ref in as_list(rep, "idea.based_on", idea.get("based_on"), required=False):
            if not isinstance(ref, str) or ref not in ids:
                rep.err(f"idea.based_on: '{ref}' gibt es nicht (erlaubt: {allowed})")

    # radar
    radar = as_list(rep, "radar", draft.get("radar"))
    if not 3 <= len(radar) <= 6:
        rep.err(f"radar: 3 bis 6 Einträge erwartet, gefunden {len(radar)}")
    for i, rd in enumerate(radar):
        rd = as_dict(rep, f"radar[{i}]", rd)
        if rd is None:
            continue
        src = rd.get("source")
        if not isinstance(src, str) or src not in index:
            rep.err(f"radar[{i}].source: '{src}' ist keine ID aus dem Feed")
        check_label(rep, f"radar[{i}].title", rd.get("title"), 10)
        check_text(rep, f"radar[{i}].one_liner", rd.get("one_liner"), "radar.one_liner")

    # optional 2-speaker podcast script
    pod = draft.get("podcast_script")
    if pod is not None:
        if not isinstance(pod, list) or len(pod) < 6:
            rep.err("podcast_script: falls vorhanden, Liste mit mindestens 6 Sprecher-Einträgen [{speaker, text, chapter?}]")
        else:
            for i, turn in enumerate(pod):
                if not isinstance(turn, dict):
                    rep.err(f"podcast_script[{i}]: muss ein Objekt {{speaker, text}} sein")
                    break
                sp = str(turn.get("speaker", "")).upper()
                if sp not in ("A", "B"):
                    rep.err(f"podcast_script[{i}].speaker: muss 'A' oder 'B' sein")
                    break
                if not isinstance(turn.get("text"), str) or not turn["text"].strip():
                    rep.err(f"podcast_script[{i}].text: darf nicht leer sein")
                    break

    # one story = one event: the same anchor source must not carry two stories
    dupes = sorted({a for a in anchors if anchors.count(a) > 1})
    if dupes:
        rep.err(f"Dieselbe Hauptquelle in mehreren Stories: {', '.join(dupes)}. Eine Story = ein Ereignis.")
    # no repeats across days: an anchor that was already a source in a recent issue is a re-run, not news
    for a in sorted(set(anchors)):
        key = recent["url_keys"].get(fetch_daily.normalize_url(index[a]["url"]))
        if key:
            rep.err(f"Hauptquelle {a} wurde schon berichtet ({key}: {recent['keys'][key]['headline'][:60]}). Andere Story wählen.")
    return rep


def safe_validate(draft, date: str) -> Report:
    try:
        return validate(draft, date)
    except Exception as exc:  # last line of defence: never show a traceback to the agent
        rep = Report()
        rep.err(f"Entwurf hat eine unerwartete Struktur ({type(exc).__name__}: {exc}). Mit dem Schema in prompts/daily_briefing.md vergleichen.")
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
    recent = recent_coverage(date)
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
        if ex.get("counterpoint"):
            e["counterpoint"] = ex["counterpoint"]
        if ex.get("follow_up") in recent["keys"]:
            e["follow_up"] = recent["keys"][ex["follow_up"]]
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
    rep = safe_validate(draft, date)
    print_report(rep)
    return 1 if rep.errors else 0


def commit_and_push(paths: list[str], message: str, push: bool) -> int:
    """Commits exactly `paths` (nothing else that happens to be staged) and pushes."""
    res = git("add", "-A", "--", *paths)
    if res.returncode:
        print(f"[FEHLER] git add: {res.stderr.strip() or res.stdout.strip()}")
        return 2
    changed = git("diff", "--cached", "--quiet", "--", *paths)
    if changed.returncode not in (0, 1):
        print(f"[FEHLER] git diff: {changed.stderr.strip()}")
        return 2
    if changed.returncode == 0:
        print("Git: keine Änderungen an der Ausgabe, nichts zu committen.")
        return 0
    res = git("commit", "-m", message, "--only", "--", *paths)
    if res.returncode:
        print(f"[FEHLER] git commit: {res.stderr.strip() or res.stdout.strip()}")
        return 2
    print(f"Git: committet ({message}).")
    if not push:
        print("Git: --no-push, nichts hochgeladen.")
        return 0
    pull = git("pull", "--rebase", "--autostash")
    if pull.returncode:
        git("rebase", "--abort")  # leave the repo in a clean state for the next run
        print(f"[FEHLER] git pull --rebase (abgebrochen, lokaler Commit bleibt erhalten): {pull.stderr.strip()}")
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
    rep = safe_validate(draft, date)
    print_report(rep)
    if rep.errors:
        return 1
    compiled = compile_draft(draft, date)
    paths = [f"docs/data/daily/{date}.json", "docs/data/index.json", f"data/raw/{date}.json"]
    try:
        audio_meta = podcast_mod.render_podcast(compiled, date, custom_script=draft.get("podcast_script"))
        compiled["audio"] = audio_meta
        paths.append(f"docs/data/audio/{date}.mp3")
        paths.extend(podcast_mod.prune_old_audio())
    except Exception as exc:
        print(f"[HINWEIS] Podcast-Erzeugung übersprungen ({exc}). Textausgabe wird trotzdem veröffentlicht.")
    out = DAILY_DIR / f"{date}.json"
    DAILY_DIR.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(compiled, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Kompiliert: {out.relative_to(ROOT)}")
    update_index.main()
    return commit_and_push(paths, f"Daily briefing {date}", push)


def cmd_weekly_prepare() -> int:
    import prepare_weekly
    return prepare_weekly.main()


def validate_weekly(w) -> list[str]:
    """Structural checks so a malformed weekly can never break the site."""
    if not isinstance(w, dict):
        return ["muss ein JSON-Objekt {...} sein"]
    errs: list[str] = []
    if not isinstance(w.get("week_id"), str) or not re.fullmatch(r"\d{4}-W\d{2}", w["week_id"]):
        errs.append("week_id: Format JJJJ-Wnn, z. B. 2026-W49")
    for key in ("title", "subtitle"):
        if not isinstance(w.get(key), str) or not w[key].strip():
            errs.append(f"{key}: fehlt oder ist kein Text")
    rt = w.get("reading_time_min")
    if rt is not None and (not isinstance(rt, (int, float)) or isinstance(rt, bool) or rt <= 0):
        errs.append("reading_time_min: positive Zahl")
    synth = w.get("executive_synthesis")
    if not isinstance(synth, list) or not synth or not all(isinstance(p, str) and p.strip() for p in synth):
        errs.append("executive_synthesis: Liste mit mindestens einem Absatz (Text)")
    for key in ("macro_shifts", "teardowns", "us_vs_eu_gaps", "startup_ideas", "deep_reads", "charts"):
        val = w.get(key)
        if val is None:
            continue
        if not isinstance(val, list) or not all(isinstance(x, dict) for x in val):
            errs.append(f"{key}: muss eine Liste von Objekten sein")
    for key in ("teardowns", "startup_ideas"):
        if not w.get(key):
            errs.append(f"{key}: fehlt oder ist leer")
    for i, ch in enumerate(w.get("charts") if isinstance(w.get("charts"), list) else []):
        if not isinstance(ch, dict):
            continue
        labels = ch.get("labels")
        if not isinstance(labels, list) or not labels:
            errs.append(f"charts[{i}].labels: nicht leere Liste")
            continue
        sets = ch.get("datasets")
        if not isinstance(sets, list) or not sets:
            errs.append(f"charts[{i}].datasets: nicht leere Liste")
            continue
        for j, ds in enumerate(sets):
            data = ds.get("data") if isinstance(ds, dict) else None
            if not isinstance(data, list) or len(data) != len(labels) or not all(
                    isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in data):
                errs.append(f"charts[{i}].datasets[{j}].data: {len(labels)} Zahlen (eine pro Label)")
    for key in ("teardowns", "deep_reads"):
        for i, item in enumerate(w.get(key) if isinstance(w.get(key), list) else []):
            url = item.get("url") if isinstance(item, dict) else None
            if url is not None and not (isinstance(url, str) and url.startswith(("http://", "https://"))):
                errs.append(f"{key}[{i}].url: muss mit https:// beginnen")
    return errs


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
    errors = validate_weekly(w)
    if errors:
        for e in errors:
            print(f"  [FEHLER]  {path.name}: {e}")
        print(f"\n{len(errors)} Fehler. Datei korrigieren und erneut ausführen.")
        return 1
    print("Weekly ist gültig.")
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

    def date_arg(value: str | None) -> str | None:
        """None -> today; a malformed date is an error instead of silently meaning today."""
        if value is None:
            return today()
        try:
            dt.date.fromisoformat(value)
            if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
                return value
        except ValueError:
            pass
        print(f"[FEHLER] Ungültiges Datum '{value}', erwartet JJJJ-MM-TT (z. B. {today()}).")
        return None

    if cmd == "prepare":
        date = date_arg(rest[0] if rest else None)
        return cmd_prepare(date) if date else 1
    if cmd == "articles":
        date = date_arg(None)
        if "--date" in rest:
            i = rest.index("--date")
            if i + 1 >= len(rest):
                print("[FEHLER] Nach --date fehlt das Datum.")
                return 1
            date = date_arg(rest[i + 1])
            rest = rest[:i] + rest[i + 2:]
        if not date:
            return 1
        full, brief = rest, []
        if "--brief" in rest:
            i = rest.index("--brief")
            full, brief = rest[:i], rest[i + 1:]
        if not full and not brief:
            # Automation mode: a constant command string; the picks come from a file the agent writes.
            picks = load_picks(date)
            if picks is None:
                return 1
            full, brief = picks
        return cmd_articles(full, brief, date)
    if cmd == "check":
        date = date_arg(rest[0] if rest else None)
        return cmd_check(date) if date else 1
    if cmd == "publish":
        date = date_arg(rest[0] if rest else None)
        return cmd_publish(date, push) if date else 1
    if cmd == "weekly-prepare":
        return cmd_weekly_prepare()
    if cmd == "weekly-publish":
        return cmd_weekly_publish(rest[0] if rest else None, push)
    print(f"Unbekannter Befehl: {cmd}\n{__doc__}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
