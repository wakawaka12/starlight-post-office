#!/usr/bin/env python3
"""
Japanese Galgame Voice Synthesis & Mastering Pipeline
《夏末的星轨邮局》 (Starlight Post Office at Summer's End)

Engine: Microsoft Edge Neural TTS (edge-tts) — ja-JP-NanamiNeural
Two unmistakably distinct heroine vocal profiles via neural SSML prosody
(pitch + rate + expression-aware nudges) and studio mastering EQ:
  - xiayin (林夏音): Bright, warm, energetic 18yo childhood friend
      base rate=+6%, pitch=+15Hz | presence EQ (+2.2dB @ 3.4kHz, -1.2dB @ 230Hz, HPF 115Hz)
  - ri (白川璃): Calm, serene, silky poetic 18yo astronomy illustrator
      base rate=-9%, pitch=-15Hz | warm silk EQ (+2.5dB @ 270Hz, -2.2dB @ 4.5kHz, LPF 8.8kHz, HPF 75Hz)

Outputs mono 24kHz Ogg Vorbis (-q:a 3), trimmed with breathing pads, normalized to -16 LUFS.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import edge_tts

DEFAULT_MANIFEST = Path("/home/antigravity/starlight-post-office/tools/voices_manifest.json")
DEFAULT_OUT_DIR = Path("/home/antigravity/starlight-post-office/game/assets/audio/voice")
VOICE_NAME = "ja-JP-NanamiNeural"

# Character base prosody & mastering EQ (distinct timbre, pitch, and pacing)
PROFILES: Dict[str, dict] = {
    "xiayin": {
        "voice": VOICE_NAME,
        "base_rate": 6,     # %
        "base_pitch": 15,   # Hz
        "eq": "highpass=f=115,equalizer=f=3400:t=q:w=1.1:g=2.2,equalizer=f=230:t=q:w=1.0:g=-1.2",
        "expr_deltas": {
            "happy": (2, 3),
            "surprised": (4, 5),
            "shy": (-3, 1),
            "sad": (-6, -3),
            "normal": (0, 0),
        },
    },
    "ri": {
        "voice": VOICE_NAME,
        "base_rate": -9,    # %
        "base_pitch": -15,  # Hz
        "eq": "highpass=f=75,equalizer=f=270:t=q:w=0.9:g=2.5,equalizer=f=4500:t=q:w=1.2:g=-2.2,lowpass=f=8800",
        "expr_deltas": {
            "happy": (2, 2),
            "surprised": (3, 4),
            "shy": (-3, -1),
            "sad": (-5, -3),
            "normal": (0, 0),
        },
    },
}


def format_signed(val: int, unit: str) -> str:
    return f"{val:+d}{unit}"


def get_prosody(who: str, expr: Optional[str]) -> Tuple[str, str, str, str]:
    profile = PROFILES.get(who, PROFILES["xiayin"])
    dr, dp = profile["expr_deltas"].get(expr or "normal", (0, 0))
    rate_val = profile["base_rate"] + dr
    pitch_val = profile["base_pitch"] + dp
    return (
        profile["voice"],
        format_signed(rate_val, "%"),
        format_signed(pitch_val, "Hz"),
        profile["eq"],
    )


def clean_jp_for_tts(raw: str, relax_level: int = 0) -> str:
    """Normalize Japanese scenario dialogue text for clean neural TTS reading."""
    text = raw.strip()

    # Strip outer enclosing 「...」 only when it genuinely wraps the entire line
    if text.startswith("「") and text.endswith("」"):
        inner = text[1:-1]
        if inner.count("「") == inner.count("」"):
            # Ensure no early close before another open
            depth = 0
            balanced = True
            for ch in inner:
                if ch == "「":
                    depth += 1
                elif ch == "」":
                    depth -= 1
                    if depth < 0:
                        balanced = False
                        break
            if balanced and depth == 0:
                text = inner.strip()

    # Remove inline furigana like 篩（ふる）った -> ふるった (keep kana reading)
    text = re.sub(r"篩（ふる）った", "ふるった", text)
    text = re.sub(r"[一-龥々ヶ〆]+（([ぁ-んァ-ヴー]+)）", r"\1", text)

    # Pronounce chord names & letter shapes naturally in Japanese
    text = text.replace("G、Em、C、D", "ジー、イーマイナー、シー、ディー")
    text = text.replace("『W』", "ダブリュー")
    text = text.replace("「W」", "ダブリュー")

    # Guarantee protagonist name 晴 is always read はる (Haru), never はれ/せい.
    # Preserves 晴れた / 晴れたら (weather) and 素晴らしい (wonderful).
    # Note: 晴らしい in vo_c_146 means はるらしい (Haru-like), so it IS replaced.
    text = re.sub(r"(?<!素)晴(?!れ)", "はる", text)

    # Smooth em-dashes / horizontal bars
    text = re.sub(r"[—―─]+$", "…", text)
    text = re.sub(r"[—―─]+", "、", text)

    # Normalize fullwidth spaces between clauses (avoid awkward double punctuation)
    text = re.sub(r"([！？。…、』」])[　 ]+", r"\1", text)
    text = re.sub(r"[　]+", "、", text)

    # Collapse long ellipsis runs to clean single ellipsis
    text = re.sub(r"…{2,}", "…", text)
    text = re.sub(r"\.{3,}", "…", text)

    # Clean repeated commas or leading punctuation artifacts
    text = re.sub(r"、{2,}", "、", text)
    text = re.sub(r"^[、。]+", "", text)

    # Strip decorative book/quote marks around internal words that might choke prosody
    text = text.replace("『", "").replace("』", "")

    if relax_level >= 1:
        # Fallback for tricky short lines if TTS stalled/returned empty
        text = text.replace("…", "、")
        text = re.sub(r"^[、\s]+", "", text)
        text = re.sub(r"、{2,}", "、", text)
    if relax_level >= 2:
        text = text.replace("「", "").replace("」", "")
        text = text.replace("！？", "！").replace("？！", "？")
        text = re.sub(r"[、]+", " ", text).strip()

    text = text.strip()
    return text if text else raw.strip()


def probe_duration(path: Path) -> Optional[float]:
    try:
        out = subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "csv=p=0",
                str(path),
            ],
            stderr=subprocess.DEVNULL,
            timeout=15,
        ).decode("utf-8", errors="replace").strip()
        dur = float(out)
        if dur > 0:
            return dur
    except Exception:
        return None
    return None


def master_to_ogg(src_mp3: Path, dst_ogg: Path, eq_filter: str) -> float:
    """Trim silence with breathing pads, apply character EQ, loudnorm -16 LUFS, encode mono 24kHz Ogg."""
    tmp_ogg = dst_ogg.with_suffix(".ogg.tmp")
    trim = (
        "silenceremove=start_periods=1:start_threshold=-50dB:start_silence=0.06,"
        "areverse,"
        "silenceremove=start_periods=1:start_threshold=-50dB:start_silence=0.10,"
        "areverse"
    )
    af_full = f"{trim},{eq_filter},loudnorm=I=-16:TP=-1.5:LRA=11,aresample=24000"
    af_notrim = f"{eq_filter},loudnorm=I=-16:TP=-1.5:LRA=11,aresample=24000"

    def run_ff(af: str) -> None:
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-loglevel",
                "error",
                "-i",
                str(src_mp3),
                "-ac",
                "1",
                "-ar",
                "24000",
                "-af",
                af,
                "-c:a",
                "libvorbis",
                "-q:a",
                "3",
                "-f",
                "ogg",
                str(tmp_ogg),
            ],
            check=True,
            timeout=30,
        )

    run_ff(af_full)
    dur = probe_duration(tmp_ogg) or 0.0
    if dur < 0.15:
        # Short interjection guard: re-encode without silenceremove
        run_ff(af_notrim)
        dur = probe_duration(tmp_ogg) or 0.0

    if dur <= 0.05 or tmp_ogg.stat().st_size < 1000:
        tmp_ogg.unlink(missing_ok=True)
        raise RuntimeError(f"Mastered OGG invalid (dur={dur:.3f}s)")

    os.replace(tmp_ogg, dst_ogg)
    return dur


async def synthesize_one(
    entry: dict,
    out_dir: Path,
    tmp_dir: Path,
    sem: asyncio.Semaphore,
    force: bool = False,
    max_attempts: int = 5,
) -> Tuple[str, str, float, str]:
    """Return (voice_id, status, duration, detail)."""
    vid = entry["voice"]
    who = entry["who"]
    expr = entry.get("expr")
    raw_jp = entry["jp"]
    dst_ogg = out_dir / f"{vid}.ogg"

    if not force and dst_ogg.exists() and dst_ogg.stat().st_size > 1000:
        dur = probe_duration(dst_ogg)
        if dur and dur > 0.05:
            return (vid, "skipped", dur, "")

    voice, rate, pitch, eq_filter = get_prosody(who, expr)
    src_mp3 = tmp_dir / f"{vid}.mp3"
    last_err = ""

    async with sem:
        for attempt in range(1, max_attempts + 1):
            relax = 0 if attempt <= 2 else (1 if attempt <= 4 else 2)
            tts_text = clean_jp_for_tts(raw_jp, relax_level=relax)
            use_rate = rate
            use_pitch = pitch
            if attempt >= 5:
                # Last-resort gentle prosody relaxation keeping character polarity
                use_rate = "+4%" if who == "xiayin" else "-6%"
                use_pitch = "+12Hz" if who == "xiayin" else "-12Hz"

            try:
                src_mp3.unlink(missing_ok=True)
                comm = edge_tts.Communicate(
                    text=tts_text,
                    voice=voice,
                    rate=use_rate,
                    pitch=use_pitch,
                )
                await asyncio.wait_for(comm.save(str(src_mp3)), timeout=35.0)
                if not src_mp3.exists() or src_mp3.stat().st_size < 500:
                    raise RuntimeError("Empty or tiny MP3 received from edge-tts")

                dur = await asyncio.to_thread(master_to_ogg, src_mp3, dst_ogg, eq_filter)
                src_mp3.unlink(missing_ok=True)
                return (vid, "ok", dur, f"{tts_text}" if attempt > 1 else "")
            except Exception as exc:
                last_err = f"attempt {attempt}: {type(exc).__name__}: {exc}"
                src_mp3.unlink(missing_ok=True)
                if attempt < max_attempts:
                    await asyncio.sleep(min(12.0, 1.2 * (1.8 ** (attempt - 1))))

    return (vid, "failed", 0.0, last_err)


def verify_all(entries: List[dict], out_dir: Path) -> int:
    print(f"\n=== Verifying 100% Voice Coverage ({len(entries)} clips) ===")
    missing = []
    tiny = []
    corrupt = []
    durations = []
    by_who: Dict[str, int] = {}
    by_who_dur: Dict[str, float] = {}
    total_bytes = 0

    for entry in entries:
        vid = entry["voice"]
        who = entry["who"]
        path = out_dir / f"{vid}.ogg"
        if not path.exists():
            missing.append(vid)
            continue
        sz = path.stat().st_size
        total_bytes += sz
        if sz <= 1500:
            tiny.append((vid, sz))
        dur = probe_duration(path)
        if dur is None or dur <= 0.05:
            corrupt.append((vid, sz, dur))
            continue
        durations.append((dur, vid, who))
        by_who[who] = by_who.get(who, 0) + 1
        by_who_dur[who] = by_who_dur.get(who, 0.0) + dur

    total_dur = sum(d[0] for d in durations)
    durations.sort()
    valid_count = len(durations)

    print(f"Engine:         edge-tts ({VOICE_NAME})")
    print(f"Valid clips:    {valid_count} / {len(entries)}")
    print(f"By character:   {by_who}")
    for w, d in sorted(by_who_dur.items()):
        print(f"  {w:8s} dur: {d:.1f}s ({d/60:.2f} min)")
    print(f"Total runtime:  {total_dur:.2f}s ({total_dur/60:.2f} min)")
    if durations:
        avg_dur = total_dur / valid_count
        print(f"Min duration:   {durations[0][0]:.2f}s ({durations[0][1]} / {durations[0][2]})")
        print(f"Avg duration:   {avg_dur:.2f}s")
        print(f"Max duration:   {durations[-1][0]:.2f}s ({durations[-1][1]} / {durations[-1][2]})")
    print(f"Folder size:    {total_bytes / (1024*1024):.2f} MB ({total_bytes} bytes)")
    print(f"Missing:        {len(missing)} {missing[:10]}")
    print(f"Size <= 1500B:  {len(tiny)} {tiny[:10]}")
    print(f"Corrupt/invalid:{len(corrupt)} {corrupt[:10]}")

    return 0 if (not missing and not corrupt and valid_count == len(entries)) else 1


async def async_main(args: argparse.Namespace) -> int:
    manifest_path = Path(args.manifest)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    entries: List[dict] = json.loads(manifest_path.read_text(encoding="utf-8"))
    if args.only:
        wanted = set(x.strip() for x in args.only.split(",") if x.strip())
        entries = [e for e in entries if e["voice"] in wanted]
        if not entries:
            print(f"No manifest entries matched --only={args.only}", file=sys.stderr)
            return 2

    if args.verify_only:
        return verify_all(entries, out_dir)

    print(
        f"Starting synthesis for {len(entries)} clips "
        f"(concurrency={args.concurrency}, force={args.force}, engine=edge-tts/{VOICE_NAME})"
    )
    t0 = time.monotonic()
    sem = asyncio.Semaphore(args.concurrency)
    tmp_root = Path(tempfile.mkdtemp(prefix="starlight_vo_"))
    ok_count = 0
    skip_count = 0
    failed: List[Tuple[str, str]] = []

    try:
        tasks = [
            asyncio.create_task(synthesize_one(e, out_dir, tmp_root, sem, force=args.force))
            for e in entries
        ]
        done = 0
        total = len(tasks)
        for fut in asyncio.as_completed(tasks):
            vid, status, dur, detail = await fut
            done += 1
            if status == "ok":
                ok_count += 1
                if args.only or detail:
                    print(f"  [{done:3d}/{total}] OK      {vid:18s} {dur:5.2f}s {detail}")
            elif status == "skipped":
                skip_count += 1
            else:
                failed.append((vid, detail))
                print(f"  [{done:3d}/{total}] FAILED  {vid:18s} {detail}", file=sys.stderr)

            if not args.only and (done % 40 == 0 or done == total):
                elapsed = time.monotonic() - t0
                rate = done / max(elapsed, 0.1)
                print(
                    f"Progress: {done}/{total} ({ok_count} generated, {skip_count} skipped, "
                    f"{len(failed)} failed) | {elapsed:.1f}s elapsed ({rate:.1f} clips/s)"
                )
    finally:
        if not args.keep_tmp:
            shutil.rmtree(tmp_root, ignore_errors=True)

    elapsed = time.monotonic() - t0
    print(f"Finished batch in {elapsed:.1f}s: ok={ok_count}, skipped={skip_count}, failed={len(failed)}")
    if failed:
        print("Failed clips:", failed, file=sys.stderr)
        return 1

    return verify_all(entries, out_dir)


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate Japanese Galgame voice clips.")
    parser.add_argument("--manifest", default=str(DEFAULT_MANIFEST))
    parser.add_argument("--out-dir", default=str(DEFAULT_OUT_DIR))
    parser.add_argument("--concurrency", type=int, default=6)
    parser.add_argument("--only", default="", help="Comma-separated voice IDs to process")
    parser.add_argument("--force", action="store_true", help="Overwrite existing valid .ogg files")
    parser.add_argument("--verify-only", action="store_true")
    parser.add_argument("--keep-tmp", action="store_true")
    args = parser.parse_args()
    return asyncio.run(async_main(args))


if __name__ == "__main__":
    raise SystemExit(main())
