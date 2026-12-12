#!/usr/bin/env python3
"""
Founder Pulse: 2-Speaker German Audio Podcast Renderer.

Uses Microsoft Neural multilingual voices via `edge-tts` (0 EUR, no API key)
and `ffmpeg` for studio loudness normalization, subtle chapter chimes,
exact chapter timestamps, and compact mobile-friendly MP3 output.

Can be invoked programmatically from `collector/daily.py publish` or standalone:
  python collector/podcast.py [YYYY-MM-DD]
"""

from __future__ import annotations

import asyncio
import datetime as dt
import json
import math
import re
import shutil
import subprocess
import sys
import tempfile
import wave
import struct
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DAILY_DIR = ROOT / "docs" / "data" / "daily"
AUDIO_DIR = ROOT / "docs" / "data" / "audio"

VOICE_A = "de-DE-FlorianMultilingualNeural"     # Host A (Lukas)
VOICE_B = "de-DE-SeraphinaMultilingualNeural"   # Host B (Maya)
SPEECH_RATE = "+3%"                             # Crisp, natural podcast pace
KEEP_AUDIO_DAYS = 10                            # Rolling retention to keep git repo small

TURN_GAP_MS = 190
CHAPTER_GAP_MS = 480
SAMPLE_RATE = 44100

MD_LINK_RE = re.compile(r"\[([^\]]+)\]\([^)]+\)")
URL_RE = re.compile(r"https?://\S+")
MD_FMT_RE = re.compile(r"[*_`#>]+")
WS_RE = re.compile(r"\s+")


def clean_for_speech(text: str) -> str:
    """Make text clean and natural for TTS (no markdown artifacts or raw URLs)."""
    s = str(text or "")
    s = MD_LINK_RE.sub(r"\1", s)
    s = URL_RE.sub("", s)
    s = MD_FMT_RE.sub("", s)
    # Replace common abbreviations/symbols that German TTS sometimes reads awkwardly
    s = s.replace("Mio. €", "Millionen Euro").replace("Mrd. €", "Milliarden Euro")
    s = s.replace("Mio. $", "Millionen Dollar").replace("Mrd. $", "Milliarden Dollar")
    s = s.replace("CO2", "CO-2").replace("z. B.", "zum Beispiel").replace("u. a.", "unter anderem")
    s = s.replace("bzw.", "beziehungsweise").replace("usw.", "und so weiter").replace("ca.", "circa")
    s = s.replace("–", ", ").replace("—", ", ")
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


def _write_silence_wav(path: Path, duration_ms: int) -> None:
    n_frames = int(SAMPLE_RATE * duration_ms / 1000)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(b"\x00\x00" * n_frames)


def _write_chime_wav(path: Path) -> None:
    """Soft, understated 2-note editorial transition chime (~0.55s, low volume)."""
    dur = 0.56
    n_frames = int(SAMPLE_RATE * dur)
    samples = bytearray()
    for i in range(n_frames):
        t = i / SAMPLE_RATE
        val = 0.0
        # Warm fifth interval: D5 (587.3 Hz) -> A5 (880 Hz), very soft (-26 dBFS)
        if t < 0.28:
            env = math.sin(math.pi * (t / 0.28)) * math.exp(-t * 7.0)
            val += 0.045 * env * math.sin(2 * math.pi * 587.33 * t)
        if t >= 0.14:
            t2 = t - 0.14
            env2 = math.sin(math.pi * min(1.0, t2 / 0.42)) * math.exp(-t2 * 6.5)
            val += 0.040 * env2 * math.sin(2 * math.pi * 880.0 * t2)
        pcm = max(-32767, min(32767, int(val * 32767)))
        samples += struct.pack("<h", pcm)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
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
    """
    Build a structured, natural 2-speaker German podcast dialogue directly from
    a compiled schema-2 daily issue whenever no custom `podcast_script` was authored.
    """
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

    # Intro & 60 seconds overview
    say(
        "A",
        f"Willkommen bei Founder Pulse für {date_spoken}. Ich bin Lukas, und neben mir sitzt wie immer Maya. "
        f"Die große Linie heute in einem Satz: {headline}",
        chapter="Überblick",
    )
    say(
        "B",
        "Hi zusammen! Wir gehen wie gewohnt in Ruhe durch die drei wichtigsten Themen des Tages, "
        "schauen uns das Startup im Profil an, streifen die Kurzmeldungen und enden mit der Gründungsidee und den Builder-Fundstücken.",
    )

    sixty = issue.get("in_60_seconds") or []
    if sixty:
        say("A", "Erst mal der schnelle Überblick, was heute sonst noch auf dem Radar ist:")
        for idx, pt in enumerate(sixty):
            say("B" if idx % 2 == 0 else "A", pt.get("text", ""))

    # 3 Explainers
    cat_intros = {
        "us_tech": "Schauen wir zuerst nach Amerika und in die Tech-Welt.",
        "munich_eu": "Kommen wir nach Europa und vor unsere Haustür.",
        "economy": "Ein Blick auf die Wirtschaft und Märkte.",
        "world": "Und ein wichtiges globales Thema, das man auf dem Schirm haben sollte.",
    }
    for i, ex in enumerate(issue.get("explainers") or [], 1):
        chap_title = ex.get("kicker") or f"Thema {i}"
        lead_sp = "A" if i % 2 == 1 else "B"
        co_sp = "B" if lead_sp == "A" else "A"
        intro = cat_intros.get(ex.get("category", ""), f"Kommen wir zu Thema Nummer {i}.")
        say(lead_sp, f"{intro} {ex.get('headline', '')}. {ex.get('gist', '')}", chapter=chap_title)

        who = ex.get("who") or {}
        if who.get("name") and who.get("description"):
            say(co_sp, f"Lass uns kurz sortieren, wer da überhaupt dahintersteckt: {who['description']}")

        if ex.get("what_happened"):
            say(lead_sp, f"Was genau ist passiert? {ex['what_happened']}")

        if ex.get("backstory"):
            say(co_sp, f"Und wie kam es dazu? {ex['backstory']}")

        if ex.get("why_it_matters"):
            say(lead_sp, f"Warum das Ganze wirklich zählt: {ex['why_it_matters']}")

        if ex.get("counterpoint"):
            say(co_sp, f"Fairerweise gibt es aber auch eine Gegenposition: {ex['counterpoint']}")

        terms = ex.get("terms") or []
        if terms:
            term_bits = " ".join(f"{t['term']} bedeutet: {t['explanation']}" for t in terms if t.get("term") and t.get("explanation"))
            if term_bits:
                say(co_sp, f"Kurz für alle, denen die Fachbegriffe neu sind: {term_bits}")

        if ex.get("takeaway"):
            say(lead_sp, f"Und was nimmt man als junger Gründer in München daraus mit? {ex['takeaway']}")

    # Startup Profile
    p = issue.get("profile")
    if p and p.get("name"):
        say(
            "B",
            f"Kommen wir zu unserem Startup im Profil: {p['name']}. {p.get('one_liner', '')}",
            chapter=f"Profil: {p['name']}",
        )
        if p.get("problem"):
            say("A", f"Welches Problem gehen die an? {p['problem']}")
        if p.get("product"):
            say("B", f"Und was bauen sie konkret? {p['product']}")
        if p.get("customers_and_money"):
            say("A", f"Entscheidende Frage bei jedem Startup: Wer zahlt dafür? {p['customers_and_money']}")
        if p.get("why_now"):
            say("B", f"Warum funktioniert das gerade jetzt? {p['why_now']}")
        if p.get("open_questions"):
            say("A", f"Und wo liegen die offenen Fragen und Risiken? {p['open_questions']}")

    # Briefs
    briefs = issue.get("briefs") or []
    if briefs:
        say("A", "Gehen wir noch kurz im Schnelldurchlauf durch die weiteren Meldungen des Tages.", chapter="Kurz notiert")
        for idx, b in enumerate(briefs):
            sp = "B" if idx % 2 == 0 else "A"
            say(sp, f"{b.get('headline', '')}. {b.get('text', '')}")

    # Idea of the day
    idea = issue.get("idea")
    if idea and idea.get("title"):
        say(
            "B",
            f"Zum Abschluss unsere Idee des Tages: {idea['title']}. {idea.get('problem', '')}",
            chapter="Idee & Radar",
        )
        if idea.get("why_now"):
            say("A", f"Warum gerade jetzt der richtige Moment dafür ist: {idea['why_now']}")
        if idea.get("first_test"):
            say("B", f"Und wie könnte man das diese Woche direkt testen? {idea['first_test']}")

    # Builder Radar
    radar = issue.get("radar") or []
    if radar:
        bits = [f"{r['title']}: {r['one_liner']}" for r in radar if r.get("title") and r.get("one_liner")]
        if bits:
            say("A", "Und noch schnell unsere Fundstücke für Builder heute: " + " ".join(bits))

    say("B", "Das war Founder Pulse für heute. Alle Originalquellen und Prompts zum Weiterrecherchieren findest du direkt unten auf der Seite. Bis morgen!")
    return turns


async def _synthesize_turn(sem: asyncio.Semaphore, text: str, voice: str, out_mp3: Path) -> None:
    import edge_tts

    async with sem:
        last_err = None
        for attempt in range(3):
            try:
                comm = edge_tts.Communicate(text, voice=voice, rate=SPEECH_RATE)
                await comm.save(str(out_mp3))
                if out_mp3.exists() and out_mp3.stat().st_size > 200:
                    return
            except Exception as exc:
                last_err = exc
                await asyncio.sleep(1.2 * (attempt + 1))
        raise RuntimeError(f"edge-tts failed after 3 attempts: {last_err}")


async def _synthesize_all(turns: list[dict], tmp_dir: Path) -> list[Path]:
    sem = asyncio.Semaphore(5)
    paths: list[Path] = []
    tasks = []
    for idx, turn in enumerate(turns):
        voice = VOICE_A if str(turn.get("speaker", "A")).upper() == "A" else VOICE_B
        text = clean_for_speech(turn.get("text", ""))
        if not text:
            continue
        out_path = tmp_dir / f"turn_{idx:04d}.mp3"
        paths.append(out_path)
        tasks.append(_synthesize_turn(sem, text, voice, out_path))
    await asyncio.gather(*tasks)
    return paths


def _transcode_to_wav(src: Path, dst: Path) -> float:
    res = subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-i", str(src), "-ac", "1", "-ar", str(SAMPLE_RATE), "-c:a", "pcm_s16le", str(dst)],
        capture_output=True, text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"ffmpeg decode failed for {src.name}: {res.stderr.strip()}")
    return _ffprobe_duration(dst)


def render_podcast(issue: dict, date: str, custom_script: list[dict] | None = None) -> dict:
    """
    Render `docs/data/audio/{date}.mp3` from `custom_script` (or deterministic fallback).
    Returns audio metadata dict ready to attach to the compiled daily JSON.
    """
    if not shutil.which("ffmpeg"):
        raise RuntimeError("ffmpeg nicht gefunden.")
    try:
        import edge_tts  # noqa: F401
    except ImportError as exc:
        raise RuntimeError("edge-tts nicht installiert (pip install edge-tts).") from exc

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

    AUDIO_DIR.mkdir(parents=True, exist_ok=True)
    final_mp3 = AUDIO_DIR / f"{date}.mp3"

    with tempfile.TemporaryDirectory(prefix="fp_pod_") as tmp:
        tmp_dir = Path(tmp)
        print(f"[Podcast] Synthesizing {len(turns)} turns ({sum(len(t['text'].split()) for t in turns)} words)...")
        mp3_parts = asyncio.run(_synthesize_all(turns, tmp_dir))

        gap_turn = tmp_dir / "gap_turn.wav"
        gap_chap = tmp_dir / "gap_chap.wav"
        chime_wav = tmp_dir / "chime.wav"
        _write_silence_wav(gap_turn, TURN_GAP_MS)
        _write_silence_wav(gap_chap, CHAPTER_GAP_MS)
        _write_chime_wav(chime_wav)

        gap_turn_dur = TURN_GAP_MS / 1000.0
        gap_chap_dur = CHAPTER_GAP_MS / 1000.0
        chime_dur = _ffprobe_duration(chime_wav)

        concat_entries: list[Path] = []
        chapters: list[dict] = []
        cursor = 0.0

        for idx, (turn, mp3_p) in enumerate(zip(turns, mp3_parts)):
            wav_p = tmp_dir / f"turn_{idx:04d}.wav"
            dur = _transcode_to_wav(mp3_p, wav_p)

            if turn["chapter"]:
                if idx > 0:
                    concat_entries.append(gap_chap)
                    cursor += gap_chap_dur
                    concat_entries.append(chime_wav)
                    cursor += chime_dur
                    concat_entries.append(gap_turn)
                    cursor += gap_turn_dur
                chapters.append({"title": turn["chapter"], "start_sec": int(round(cursor))})
            elif idx > 0:
                concat_entries.append(gap_turn)
                cursor += gap_turn_dur

            concat_entries.append(wav_p)
            cursor += dur

        concat_list = tmp_dir / "concat.txt"
        concat_list.write_text(
            "\n".join(f"file '{p.as_posix()}'" for p in concat_entries),
            encoding="utf-8",
        )

        # Master & encode: gentle high-pass + broadcast podcast loudness normalization (-16 LUFS) -> 64k mono MP3
        res = subprocess.run(
            [
                "ffmpeg", "-y", "-v", "error",
                "-f", "concat", "-safe", "0", "-i", str(concat_list),
                "-af", "highpass=f=70,loudnorm=I=-16:TP=-1.5:LRA=11",
                "-ac", "1", "-ar", str(SAMPLE_RATE), "-b:a", "64k",
                "-metadata", f"title=Founder Pulse — {date}",
                "-metadata", "artist=Founder Pulse (Lukas & Maya)",
                "-metadata", "album=Founder Pulse Daily",
                str(final_mp3),
            ],
            capture_output=True, text=True,
        )
        if res.returncode != 0:
            raise RuntimeError(f"ffmpeg mastering failed: {res.stderr.strip()}")

    total_sec = int(round(_ffprobe_duration(final_mp3) or cursor))
    size_mb = round(final_mp3.stat().st_size / (1024 * 1024), 2)
    print(f"[Podcast] Fertig: {final_mp3.relative_to(ROOT)} ({total_sec // 60}:{total_sec % 60:02d} min, {size_mb} MB, {len(chapters)} Kapitel)")

    return {
        "path": f"data/audio/{date}.mp3",
        "duration_sec": total_sec,
        "duration_min": max(1, round(total_sec / 60)),
        "size_mb": size_mb,
        "voices": ["Lukas", "Maya"],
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
    date = sys.argv[1] if len(sys.argv) > 1 else None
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

    audio_meta = render_podcast(issue, date, custom_script=custom_script)
    issue["audio"] = audio_meta
    issue_path.write_text(json.dumps(issue, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[Podcast] Metadaten in {issue_path.relative_to(ROOT)} eingetragen.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
