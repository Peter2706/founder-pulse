#!/usr/bin/env python3
"""
Founder Pulse: Native 2-Speaker German Audio Podcast Renderer (Google Gemini TTS).

Uses Google's `gemini-2.5-flash-preview-tts` native multi-speaker dialogue model
via REST API (`multiSpeakerVoiceConfig`), synthesizing each podcast chapter as a
single continuous natural conversation between Lukas (Charon) and Maya (Aoede),
then masters chapters with subtle chimes and broadcast loudness via `ffmpeg`.

Setup:
  Put your free Google AI Studio key in `.env` (gitignored):
    GEMINI_API_KEY=AIza...

Usage:
  Called automatically from `collector/daily.py publish`, or standalone:
    python collector/podcast.py [YYYY-MM-DD] [--sample]
"""

from __future__ import annotations

import base64
import datetime as dt
import json
import math
import os
import re
import shutil
import ssl
import struct
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DAILY_DIR = ROOT / "docs" / "data" / "daily"
AUDIO_DIR = ROOT / "docs" / "data" / "audio"
ENV_PATH = ROOT / ".env"

DEFAULT_MODEL = "gemini-2.5-flash-preview-tts"
DEFAULT_VOICE_A = "Charon"     # Lukas — warm, informative male host
DEFAULT_VOICE_B = "Aoede"      # Maya  — lively, natural female co-host
KEEP_AUDIO_DAYS = 10

OUT_SAMPLE_RATE = 44100
CHAPTER_GAP_MS = 420
POST_CHIME_GAP_MS = 200
INTER_REQUEST_DELAY_SEC = 21.0  # Google AI Studio Free Tier is 3 RPM / 10 RPD
MAX_DAILY_CHUNKS = 7            # Stay comfortably below the 10 requests/day Free Tier cap

MD_LINK_RE = re.compile(r"\[([^\]]+)\]\([^)]+\)")
URL_RE = re.compile(r"https?://\S+")
MD_FMT_RE = re.compile(r"[*_`#>]+")
WS_RE = re.compile(r"\s+")
RATE_RE = re.compile(r"rate=(\d+)")

SSL_CTX = ssl.create_default_context()


def load_env() -> dict[str, str]:
    """Read key=value pairs from `.env` (does not override already set environment vars)."""
    env = dict(os.environ)
    if ENV_PATH.exists():
        for raw_line in ENV_PATH.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            k = k.strip()
            v = v.strip().strip('"').strip("'")
            if k and k not in env:
                env[k] = v
    return env


def clean_for_speech(text: str) -> str:
    """Clean text for natural German speech synthesis (no markdown or raw URLs)."""
    s = str(text or "")
    s = MD_LINK_RE.sub(r"\1", s)
    s = URL_RE.sub("", s)
    s = MD_FMT_RE.sub("", s)
    s = s.replace("Mio. €", "Millionen Euro").replace("Mrd. €", "Milliarden Euro")
    s = s.replace("Mio. $", "Millionen Dollar").replace("Mrd. $", "Milliarden Dollar")
    s = s.replace("CO2", "CO-2").replace("z. B.", "zum Beispiel").replace("u. a.", "unter anderem")
    s = s.replace("bzw.", "beziehungsweise").replace("usw.", "und so weiter").replace("ca.", "circa")
    s = WS_RE.sub(" ", s).strip()
    return s


def _ffprobe_duration(path: Path) -> float:
    res = subprocess.run(
        [
            "ffprobe", "-v", "error",
            "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1",
            str(path),
        ],
        capture_output=True, text=True, encoding="utf-8",
    )
    try:
        return float(res.stdout.strip())
    except ValueError:
        return 0.0


def _write_silence_wav(path: Path, duration_ms: int, rate: int = OUT_SAMPLE_RATE) -> None:
    n_frames = int(rate * duration_ms / 1000)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(b"\x00\x00" * n_frames)


def _write_chime_wav(path: Path, rate: int = OUT_SAMPLE_RATE) -> None:
    """Soft, understated 2-note editorial chapter transition chime (~0.52s)."""
    dur = 0.52
    n_frames = int(rate * dur)
    samples = bytearray()
    for i in range(n_frames):
        t = i / rate
        val = 0.0
        if t < 0.26:
            env = math.sin(math.pi * (t / 0.26)) * math.exp(-t * 7.2)
            val += 0.040 * env * math.sin(2 * math.pi * 587.33 * t)
        if t >= 0.13:
            t2 = t - 0.13
            env2 = math.sin(math.pi * min(1.0, t2 / 0.39)) * math.exp(-t2 * 6.8)
            val += 0.036 * env2 * math.sin(2 * math.pi * 880.0 * t2)
        pcm = max(-32767, min(32767, int(val * 32767)))
        samples += struct.pack("<h", pcm)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(bytes(samples))


def _format_date_spoken(iso_date: str) -> str:
    months = [
        "", "Januar", "Februar", "März", "April", "Mai", "Juni",
        "Juli", "August", "September", "Oktober", "November", "Dezember",
    ]
    weekdays = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]
    try:
        d = dt.date.fromisoformat(iso_date)
        return f"{weekdays[d.weekday()]}, den {d.day}. {months[d.month]}"
    except Exception:
        return iso_date


def build_fallback_script(issue: dict) -> list[dict]:
    """Deterministic 2-speaker German dialogue fallback if a draft omitted `podcast_script`."""
    turns: list[dict] = []

    def say(speaker: str, text: str, chapter: str | None = None) -> None:
        cleaned = clean_for_speech(text)
        if not cleaned:
            return
        entry = {"speaker": speaker, "text": cleaned}
        if chapter:
            entry["chapter"] = chapter
        turns.append(entry)

    date_spoken = _format_date_spoken(issue.get("date", ""))
    headline = issue.get("headline_of_day", "")

    say(
        "A",
        f"Willkommen bei Founder Pulse für {date_spoken}. Ich bin Lukas, und neben mir sitzt wie immer Maya. "
        f"Die große Linie heute: {headline}",
        chapter="Überblick",
    )
    say(
        "B",
        "Hi zusammen! Wir gehen entspannt durch die drei großen Themen des Tages, "
        "schauen uns das Startup im Profil an, streifen die Kurzmeldungen und enden mit der Gründungsidee und den Builder-Fundstücken.",
    )

    for idx, pt in enumerate(issue.get("in_60_seconds") or []):
        say("A" if idx % 2 == 0 else "B", pt.get("text", ""))

    for i, ex in enumerate(issue.get("explainers") or [], 1):
        chap = ex.get("kicker") or f"Thema {i}"
        lead = "A" if i % 2 == 1 else "B"
        co = "B" if lead == "A" else "A"
        say(lead, f"{ex.get('headline', '')}. {ex.get('gist', '')}", chapter=chap)
        who = ex.get("who") or {}
        if who.get("description"):
            say(co, f"Kurz zur Einordnung, wer dahintersteckt: {who['description']}")
        if ex.get("what_happened"):
            say(lead, ex["what_happened"])
        if ex.get("backstory"):
            say(co, f"Und wie kam es dazu? {ex['backstory']}")
        if ex.get("why_it_matters"):
            say(lead, f"Warum das wirklich zählt: {ex['why_it_matters']}")
        if ex.get("counterpoint"):
            say(co, f"Es gibt aber auch eine Gegenposition: {ex['counterpoint']}")
        if ex.get("takeaway"):
            say(co, f"Was nimmt man als Gründer daraus mit? {ex['takeaway']}")

    p = issue.get("profile")
    if p and p.get("name"):
        say("B", f"Jetzt unser Startup im Profil: {p['name']}. {p.get('one_liner', '')}", chapter=f"Profil: {p['name']}")
        if p.get("problem"):
            say("A", f"Welches Problem lösen sie? {p['problem']}")
        if p.get("product"):
            say("B", f"Und was bauen sie konkret? {p['product']}")
        if p.get("customers_and_money"):
            say("A", f"Wer zahlt dafür? {p['customers_and_money']}")
        if p.get("why_now"):
            say("B", f"Warum funktioniert das gerade jetzt? {p['why_now']}")
        if p.get("open_questions"):
            say("A", f"Und wo liegen die Risiken? {p['open_questions']}")

    briefs = issue.get("briefs") or []
    if briefs:
        say("A", "Gehen wir noch kurz durch die weiteren Meldungen des Tages.", chapter="Kurz notiert")
        for idx, b in enumerate(briefs):
            say("B" if idx % 2 == 0 else "A", f"{b.get('headline', '')}. {b.get('text', '')}")

    idea = issue.get("idea")
    if idea and idea.get("title"):
        say("B", f"Zum Schluss unsere Idee des Tages: {idea['title']}. {idea.get('problem', '')}", chapter="Idee & Radar")
        if idea.get("why_now"):
            say("A", f"Warum gerade jetzt? {idea['why_now']}")
        if idea.get("first_test"):
            say("B", f"Und der erste Test für diese Woche: {idea['first_test']}")

    radar = issue.get("radar") or []
    if radar:
        bits = [f"{r['title']}: {r['one_liner']}" for r in radar if r.get("title") and r.get("one_liner")]
        if bits:
            say("A", "Noch kurz die Fundstücke für Builder: " + " ".join(bits))

    say("B", "Das war Founder Pulse für heute. Alle Originalquellen und Prompts liegen direkt unten auf der Seite. Bis morgen!")
    return turns


def group_into_chapters(turns: list[dict], max_words_per_chunk: int = 580, max_chunks: int = MAX_DAILY_CHUNKS) -> list[dict]:
    """
    Group turns cleanly by chapter (one request per chapter, max `max_chunks` total)
    so the whole daily episode stays safely inside Google AI Studio's 10 RPD Free Tier.
    """
    chapters: list[dict] = []
    cur_title = "Überblick"
    cur_turns: list[dict] = []
    cur_words = 0
    is_start = True

    def flush() -> None:
        nonlocal cur_turns, cur_words, is_start
        if cur_turns:
            chapters.append({
                "title": cur_title if is_start else None,
                "is_chapter_start": is_start,
                "turns": cur_turns,
            })
            cur_turns = []
            cur_words = 0
            is_start = False

    for t in turns:
        ch = (t.get("chapter") or "").strip()
        w = len(t["text"].split())
        if ch and cur_turns:
            flush()
            cur_title = ch
            is_start = True
        elif ch:
            cur_title = ch
            is_start = True
        elif cur_turns and cur_words + w > max_words_per_chunk:
            flush()
        cur_turns.append(t)
        cur_words += w

    flush()

    # If we still exceed max_chunks (e.g. >7 chapters), merge the two smallest adjacent chunks
    while len(chapters) > max_chunks:
        best_i = 0
        best_sum = 10**9
        for i in range(len(chapters) - 1):
            w_sum = sum(len(x["text"].split()) for x in chapters[i]["turns"] + chapters[i + 1]["turns"])
            if w_sum < best_sum:
                best_sum = w_sum
                best_i = i
        merged = {
            "title": chapters[best_i]["title"] or chapters[best_i + 1]["title"],
            "is_chapter_start": chapters[best_i]["is_chapter_start"],
            "turns": chapters[best_i]["turns"] + chapters[best_i + 1]["turns"],
        }
        chapters[best_i : best_i + 2] = [merged]

    return chapters


def _call_gemini_tts(
    dialogue_lines: list[dict],
    api_key: str,
    model: str,
    voice_a: str,
    voice_b: str,
    out_wav: Path,
) -> float:
    """Call Gemini Native Multi-Speaker TTS for one chapter and save as 44.1kHz mono WAV."""
    script_lines = []
    for t in dialogue_lines:
        who = "Lukas" if t["speaker"] == "A" else "Maya"
        script_lines.append(f"{who}: {t['text']}")

    prompt = (
        "Sprich das folgende kurze Podcast-Gespräch zwischen Lukas und Maya auf "
        "natürlichem, lebendigem, modernem Deutsch — wie ein professioneller deutscher "
        "Tech- und Wirtschaftspodcast. Warm, entspannt, klar verständlich, mit echten "
        "Gesprächspausen und natürlicher Betonung. Lies nur den Dialog vor, keine Namen "
        "und keine Anweisungen:\n\n"
        + "\n".join(script_lines)
    )

    payload = {
        "contents": [
            {"role": "user", "parts": [{"text": prompt}]}
        ],
        "generationConfig": {
            "responseModalities": ["AUDIO"],
            "speechConfig": {
                "multiSpeakerVoiceConfig": {
                    "speakerVoiceConfigs": [
                        {
                            "speaker": "Lukas",
                            "voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice_a}},
                        },
                        {
                            "speaker": "Maya",
                            "voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice_b}},
                        },
                    ]
                }
            },
        },
    }

    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    body = json.dumps(payload).encode("utf-8")

    last_err = None
    for attempt in range(4):
        req = urllib.request.Request(
            url,
            data=body,
            headers={
                "Content-Type": "application/json",
                "x-goog-api-key": api_key,
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=150, context=SSL_CTX) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            break
        except urllib.error.HTTPError as exc:
            err_body = exc.read().decode("utf-8", errors="replace")[:450]
            last_err = f"HTTP {exc.code}: {err_body}"
            # Stop immediately if the daily Free Tier quota is exhausted
            if exc.code == 429 and "free_tier_requests" in err_body and "limit: 10" in err_body:
                raise RuntimeError(f"Gemini TTS Tageslimit (10 Requests/Tag im Free Tier) erreicht: {last_err}") from exc
            if exc.code in (429, 500, 502, 503, 504) and attempt < 3:
                wait = 22 * (attempt + 1) if exc.code == 429 else 5 * (attempt + 1)
                print(f"  [Gemini TTS] {exc.code} — warte {wait}s (Versuch {attempt + 2}/4)...")
                time.sleep(wait)
                continue
            raise RuntimeError(f"Gemini TTS API Fehler: {last_err}") from exc
        except Exception as exc:
            last_err = str(exc)
            if attempt < 3:
                time.sleep(4 * (attempt + 1))
                continue
            raise RuntimeError(f"Gemini TTS Verbindungsfehler: {last_err}") from exc
    else:
        raise RuntimeError(f"Gemini TTS fehlgeschlagen: {last_err}")

    # Extract raw PCM audio bytes from response
    pcm_chunks = bytearray()
    pcm_rate = 24000
    for cand in data.get("candidates") or []:
        content = cand.get("content") or {}
        for part in content.get("parts") or []:
            inline = part.get("inlineData") or part.get("inline_data")
            if inline and inline.get("data"):
                mime = inline.get("mimeType") or inline.get("mime_type") or ""
                m = RATE_RE.search(mime)
                if m:
                    pcm_rate = int(m.group(1))
                pcm_chunks.extend(base64.b64decode(inline["data"]))

    if not pcm_chunks:
        raise RuntimeError(f"Gemini TTS hat kein Audio zurückgegeben: {json.dumps(data)[:350]}")

    raw_wav = out_wav.with_suffix(".raw.wav")
    with wave.open(str(raw_wav), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(pcm_rate)
        wf.writeframes(bytes(pcm_chunks))

    # Resample cleanly to 44.1 kHz mono WAV so concat with chimes is sample-exact
    res = subprocess.run(
        [
            "ffmpeg", "-y", "-v", "error",
            "-i", str(raw_wav),
            "-ac", "1", "-ar", str(OUT_SAMPLE_RATE), "-c:a", "pcm_s16le",
            str(out_wav),
        ],
        capture_output=True, text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"ffmpeg resample failed: {res.stderr.strip()}")
    return _ffprobe_duration(out_wav)


def render_podcast(
    issue: dict,
    date: str,
    custom_script: list[dict] | None = None,
    sample_only: bool = False,
) -> dict:
    """
    Render `docs/data/audio/{date}.mp3` using Gemini Native Multi-Speaker TTS.
    Returns audio metadata dict for the compiled daily JSON.
    """
    env = load_env()
    api_key = (env.get("GEMINI_API_KEY") or env.get("GOOGLE_API_KEY") or "").strip()
    if not api_key or api_key.startswith("HIER_"):
        raise RuntimeError("GEMINI_API_KEY fehlt in .env (kostenlos auf https://aistudio.google.com/apikey).")
    if not shutil.which("ffmpeg"):
        raise RuntimeError("ffmpeg nicht gefunden.")

    model = env.get("GEMINI_TTS_MODEL", DEFAULT_MODEL).strip() or DEFAULT_MODEL
    voice_a = env.get("GEMINI_VOICE_A", DEFAULT_VOICE_A).strip() or DEFAULT_VOICE_A
    voice_b = env.get("GEMINI_VOICE_B", DEFAULT_VOICE_B).strip() or DEFAULT_VOICE_B

    raw_turns = custom_script if (isinstance(custom_script, list) and len(custom_script) >= 4) else build_fallback_script(issue)
    turns = []
    for t in raw_turns:
        if not isinstance(t, dict):
            continue
        txt = clean_for_speech(t.get("text", ""))
        if not txt:
            continue
        turns.append({
            "speaker": "B" if str(t.get("speaker", "A")).upper() == "B" else "A",
            "text": txt,
            "chapter": (t.get("chapter") or "").strip() or None,
        })

    if not turns:
        raise RuntimeError("Podcast-Skript ist leer.")

    chunks = group_into_chapters(turns)
    if sample_only:
        chunks = chunks[:2]

    AUDIO_DIR.mkdir(parents=True, exist_ok=True)
    final_mp3 = AUDIO_DIR / f"{date}.mp3"
    cache_dir = ROOT / "data" / "drafts" / ".pod_cache" / date
    cache_dir.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="fp_gemini_pod_") as tmp:
        tmp_dir = Path(tmp)
        gap_chap = tmp_dir / "gap_chap.wav"
        gap_post = tmp_dir / "gap_post.wav"
        chime_wav = tmp_dir / "chime.wav"
        _write_silence_wav(gap_chap, CHAPTER_GAP_MS)
        _write_silence_wav(gap_post, POST_CHIME_GAP_MS)
        _write_chime_wav(chime_wav)

        gap_chap_dur = CHAPTER_GAP_MS / 1000.0
        gap_post_dur = POST_CHIME_GAP_MS / 1000.0
        chime_dur = _ffprobe_duration(chime_wav)

        concat_entries: list[Path] = []
        chapters: list[dict] = []
        cursor = 0.0

        print(f"[Podcast] Gemini Native TTS ({model}, {voice_a} & {voice_b}) — {len(chunks)} Blöcke...")

        for idx, ch in enumerate(chunks):
            label = ch["title"] or f"Fortsetzung {idx + 1}"
            w_cnt = sum(len(t["text"].split()) for t in ch["turns"])
            wav_p = cache_dir / f"chunk_{idx:03d}.wav"
            if wav_p.exists() and wav_p.stat().st_size > 1000:
                dur = _ffprobe_duration(wav_p)
                print(f"  [{idx + 1}/{len(chunks)}] {label} ({w_cnt} Wörter) -> Cache ({dur:.1f}s)")
            else:
                if idx > 0:
                    time.sleep(INTER_REQUEST_DELAY_SEC)
                print(f"  [{idx + 1}/{len(chunks)}] {label} ({w_cnt} Wörter)...")
                dur = _call_gemini_tts(ch["turns"], api_key, model, voice_a, voice_b, wav_p)
                print(f"       -> {dur:.1f}s Audio")

            if ch["is_chapter_start"] and ch["title"]:
                if idx > 0:
                    concat_entries.append(gap_chap)
                    cursor += gap_chap_dur
                    concat_entries.append(chime_wav)
                    cursor += chime_dur
                    concat_entries.append(gap_post)
                    cursor += gap_post_dur
                chapters.append({"title": ch["title"], "start_sec": int(round(cursor))})
            elif idx > 0:
                concat_entries.append(gap_post)
                cursor += gap_post_dur

            concat_entries.append(wav_p)
            cursor += dur

        concat_list = tmp_dir / "concat.txt"
        concat_list.write_text(
            "\n".join(f"file '{p.as_posix()}'" for p in concat_entries),
            encoding="utf-8",
        )

        # Broadcast podcast mastering (-16 LUFS) -> crisp 96k mono MP3
        res = subprocess.run(
            [
                "ffmpeg", "-y", "-v", "error",
                "-f", "concat", "-safe", "0", "-i", str(concat_list),
                "-af", "highpass=f=70,loudnorm=I=-16:TP=-1.5:LRA=11",
                "-ac", "1", "-ar", str(OUT_SAMPLE_RATE), "-b:a", "96k",
                "-metadata", f"title=Founder Pulse — {date}",
                "-metadata", "artist=Founder Pulse (Lukas & Maya · Gemini Audio)",
                "-metadata", "album=Founder Pulse Daily",
                str(final_mp3),
            ],
            capture_output=True, text=True,
        )
        if res.returncode != 0:
            raise RuntimeError(f"ffmpeg mastering failed: {res.stderr.strip()}")

    total_sec = int(round(_ffprobe_duration(final_mp3) or cursor))
    size_mb = round(final_mp3.stat().st_size / (1024 * 1024), 2)
    shutil.rmtree(cache_dir, ignore_errors=True)
    print(f"[Podcast] Fertig: {final_mp3.relative_to(ROOT)} ({total_sec // 60}:{total_sec % 60:02d} min, {size_mb} MB, {len(chapters)} Kapitel)")

    return {
        "path": f"data/audio/{date}.mp3",
        "duration_sec": total_sec,
        "duration_min": max(1, round(total_sec / 60)),
        "size_mb": size_mb,
        "voices": ["Lukas", "Maya"],
        "engine": model,
        "mode": "dialogue" if (isinstance(custom_script, list) and len(custom_script) >= 4) else "auto",
        "chapters": chapters,
    }


def prune_old_audio(keep_days: int = KEEP_AUDIO_DAYS) -> list[str]:
    """Delete MP3 files older than the newest `keep_days` episodes, strip stale audio refs, and return touched paths."""
    if not AUDIO_DIR.exists():
        return []
    files = sorted(AUDIO_DIR.glob("*.mp3"), reverse=True)
    touched: list[str] = []
    for old in files[keep_days:]:
        old.unlink(missing_ok=True)
        touched.append(f"docs/data/audio/{old.name}")
        issue_json = DAILY_DIR / f"{old.stem}.json"
        if issue_json.exists():
            try:
                data = json.loads(issue_json.read_text(encoding="utf-8"))
                if "audio" in data:
                    del data["audio"]
                    issue_json.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
                    touched.append(f"docs/data/daily/{old.stem}.json")
            except Exception:
                pass
    return touched


def main() -> int:
    args = [a for a in sys.argv[1:] if a != "--sample"]
    sample_only = "--sample" in sys.argv[1:]

    date = args[0] if args else None
    if not date:
        files = sorted(DAILY_DIR.glob("*.json"))
        if not files:
            print("[FEHLER] Keine Daily-Ausgabe unter docs/data/daily/ gefunden.")
            return 1
        date = files[-1].stem

    issue_path = DAILY_DIR / f"{date}.json"
    if not issue_path.exists():
        print(f"[FEHLER] {issue_path} nicht gefunden.")
        return 1

    issue = json.loads(issue_path.read_text(encoding="utf-8"))
    script_path = ROOT / "data" / "drafts" / f"{date}.podcast.json"
    custom_script = None
    if script_path.exists():
        custom_script = json.loads(script_path.read_text(encoding="utf-8"))
    elif isinstance(issue.get("podcast_script"), list):
        custom_script = issue["podcast_script"]

    audio_meta = render_podcast(issue, date, custom_script=custom_script, sample_only=sample_only)
    issue["audio"] = audio_meta
    issue_path.write_text(json.dumps(issue, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[Podcast] Metadaten in {issue_path.relative_to(ROOT)} eingetragen.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
