#!/usr/bin/env python3
"""
Founder Pulse: zero-dependency article text extraction.

Strategy (first hit wins):
  1. JSON-LD `articleBody` (many news sites embed the full text there)
  2. <p> paragraphs inside <article>, else <main>, else the whole page
  3. og:description / meta description as a last resort (marked as `teaser`)
"""

from __future__ import annotations

import html
import json
import re
import ssl
import urllib.request
from html.parser import HTMLParser

# Honest, identifiable client. Sites that block bots simply fail; the briefing then picks another story.
DEFAULT_UA = "FounderPulse/1.0 (+https://github.com/Peter2706/founder-pulse)"
SSL_CTX = ssl.create_default_context()
WS_RE = re.compile(r"\s+")

SKIP_TAGS = {"script", "style", "noscript", "nav", "footer", "aside", "form", "header", "figure", "svg", "button"}
BOILERPLATE = re.compile(
    r"(cookie|newsletter|abonnier|subscribe|sign up|anmelden|registrier|all rights reserved|"
    r"alle rechte|werbung|advertisement|javascript|zum inhalt springen|lesen sie auch|mehr zum thema|"
    r"follow us|folgen sie|share this|teilen)",
    re.I,
)


def _clean(text: str) -> str:
    return WS_RE.sub(" ", html.unescape(text or "")).strip()


class _ParagraphParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.skip_depth = 0
        self.in_p = False
        self.buf: list[str] = []
        self.container_stack: list[str] = []
        self.paragraphs: list[tuple[str, str]] = []  # (container, text)
        self.ld_json: list[str] = []
        self.in_ld = False
        self.meta: dict[str, str] = {}

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "script" and (a.get("type") or "").lower() == "application/ld+json":
            self.in_ld = True
            self.buf_ld: list[str] = []
            return
        if tag == "meta":
            key = (a.get("property") or a.get("name") or "").lower()
            if key in ("og:description", "description", "og:title") and a.get("content"):
                self.meta.setdefault(key, _clean(a["content"]))
            return
        if tag in SKIP_TAGS:
            self.skip_depth += 1
            return
        if tag in ("article", "main"):
            self.container_stack.append(tag)
        if tag == "p" and not self.skip_depth:
            self.in_p = True
            self.buf = []

    def handle_endtag(self, tag):
        if tag == "script" and self.in_ld:
            self.in_ld = False
            self.ld_json.append("".join(self.buf_ld))
            return
        if tag in SKIP_TAGS:
            self.skip_depth = max(0, self.skip_depth - 1)
            return
        if tag == "p" and self.in_p:
            self.in_p = False
            text = _clean("".join(self.buf))
            container = self.container_stack[-1] if self.container_stack else "body"
            if text:
                self.paragraphs.append((container, text))
        if tag in ("article", "main") and self.container_stack:
            self.container_stack.pop()

    def handle_data(self, data):
        if self.in_ld:
            self.buf_ld.append(data)
        elif self.in_p and not self.skip_depth:
            self.buf.append(data)


def _ld_article_body(blobs: list[str]) -> str:
    best = ""

    def walk(node):
        nonlocal best
        if isinstance(node, dict):
            body = node.get("articleBody")
            if isinstance(body, str) and len(body) > len(best):
                best = body
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    for blob in blobs:
        try:
            walk(json.loads(blob))
        except Exception:
            continue
    return _clean(best)


def _good_paragraphs(paragraphs: list[tuple[str, str]]) -> list[str]:
    for preferred in ("article", "main", "body"):
        chosen = [t for c, t in paragraphs if c == preferred] if preferred != "body" else [t for _, t in paragraphs]
        chosen = [t for t in chosen if len(t) >= 60 and not (len(t) < 200 and BOILERPLATE.search(t))]
        if sum(len(t) for t in chosen) >= 600:
            return chosen
    return [t for _, t in paragraphs if len(t) >= 60]


def truncate_words(text: str, max_words: int) -> tuple[str, int]:
    words = text.split()
    if len(words) <= max_words:
        return text, len(words)
    return " ".join(words[:max_words]) + " […]", len(words)


def fetch_article(url: str, timeout: int = 15, max_words: int = 900, user_agent: str = DEFAULT_UA) -> dict:
    """Returns {ok, mode, words, text, title, error}. mode: ld_json | paragraphs | teaser | none."""
    result = {"ok": False, "mode": "none", "words": 0, "text": "", "title": "", "error": None}
    try:
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": user_agent,
                "Accept": "text/html,application/xhtml+xml",
                "Accept-Language": "de-DE,de;q=0.9,en;q=0.8",
            },
        )
        with urllib.request.urlopen(req, timeout=timeout, context=SSL_CTX) as resp:
            ctype = resp.headers.get("Content-Type", "")
            if "html" not in ctype and "xml" not in ctype:
                result["error"] = f"kein HTML ({ctype or 'unbekannt'})"
                return result
            raw = resp.read(3_000_000)
            charset = resp.headers.get_content_charset() or "utf-8"
        page = raw.decode(charset, errors="replace")
    except Exception as exc:  # network, 403, paywall redirects ...
        result["error"] = str(exc)[:160]
        return result

    parser = _ParagraphParser()
    try:
        parser.feed(page)
    except Exception as exc:
        result["error"] = f"parse: {exc}"[:160]
    result["title"] = parser.meta.get("og:title", "")

    body = _ld_article_body(parser.ld_json)
    mode = "ld_json"
    if len(body) < 600:
        paras = _good_paragraphs(parser.paragraphs)
        body = "\n\n".join(paras)
        mode = "paragraphs"
    if len(body) < 400:
        teaser = parser.meta.get("og:description") or parser.meta.get("description") or ""
        if teaser:
            result.update({"mode": "teaser", "text": teaser, "words": len(teaser.split())})
            result["error"] = "nur Teaser (Paywall oder JS-Seite)"
        else:
            result["error"] = result["error"] or "kein Artikeltext gefunden"
        return result

    text, total = truncate_words(body, max_words)
    result.update({"ok": True, "mode": mode, "text": text, "words": total})
    return result


if __name__ == "__main__":
    import sys

    for u in sys.argv[1:]:
        r = fetch_article(u)
        print(f"{'OK ' if r['ok'] else 'FAIL'} {r['mode']:10s} {r['words']:5d}w  {u[:90]}  {r['error'] or ''}")
