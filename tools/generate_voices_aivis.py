#!/usr/bin/env python3
"""
《夏末的星轨邮局》 AivisSpeech-Engine 本地 GPU 日语二次元配音批量合成与母带脚本

特点：
1. 调用本地 AivisSpeech-Engine (http://127.0.0.1:10101)
   使用两套声线区分鲜明的免费商用 (ACML 1.0) 多情绪二次元女声模型：
   - 林夏音 (xiayin)：まお — 阳光元气青梅（明亮活泼）
   - 白川璃 (ri)：コハク — 沉静温柔观星绘师（通透空灵）
2. 自动清洗日语台词（继承 generate_voices.py 规则，保证 晴 -> はる，不误伤 晴れた / 素晴らしい）。
3. 自动剥离 yukata_ 表情前缀，映射到 5 种专属情绪风格与自然语速/语调缩放。
4. FFmpeg 纯净母带：HPF 65Hz + 温和首尾静音修剪（保留自然呼吸气口）+ -16 LUFS 响度归一化 -> 44.1kHz Ogg Vorbis (-q:a 5)。
5. 自动将旧版 Edge TTS 配音备份到 D:\\projects\\starlight-post-office\\_backup_edge_voices\\（可回滚）。
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Dict, Optional, Tuple

DEFAULT_MANIFEST = Path(r"D:\projects\starlight-post-office\tools\voices_manifest.json")
DEFAULT_OUT_DIR = Path(r"D:\projects\starlight-post-office\game\assets\audio\voice")
DEFAULT_BACKUP_DIR = Path(r"D:\projects\starlight-post-office\_backup_edge_voices")
DEFAULT_API = "http://127.0.0.1:10101"
FFMPEG = r"D:\flow-asset-pipeline\node_modules\ffmpeg-static\ffmpeg.exe"
MARKER_FILE = ".aivis_v1_done.json"

# 角色声优与 5 种情绪风格映射（由试听定音后填入精确 speaker/style 名称，启动时从 /speakers 动态解析 id）
ROLE_CONFIG: Dict[str, dict] = {
    "xiayin": {
        "speaker_name": "まお",
        "base_speed": 1.03,
        "base_pitch": 0.0,
        "base_intonation": 1.12,
        "styles": {
            "normal":    ("ふつー",   1.03, 0.00, 1.10),
            "happy":     ("ノーマル", 1.06, 0.01, 1.18),
            "surprised": ("からかい", 1.08, 0.02, 1.24),
            "shy":       ("あまあま", 0.96, 0.00, 1.06),
            "sad":       ("せつなめ", 0.93, -0.01, 0.98),
        },
        "eq": "highpass=f=65",
    },
    "ri": {
        "speaker_name": "コハク",
        "base_speed": 0.96,
        "base_pitch": 0.0,
        "base_intonation": 1.02,
        "styles": {
            "normal":    ("ノーマル", 0.96,  0.00, 1.00),
            "happy":     ("ノーマル", 0.99,  0.01, 1.12),
            "surprised": ("ノーマル", 1.03,  0.02, 1.24),
            "shy":       ("あまあま", 0.93,  0.00, 1.04),
            "sad":       ("せつなめ", 0.91, -0.01, 0.96),
        },
        "eq": "highpass=f=65",
    },
}


def clean_jp_for_tts(raw: str) -> str:
    """规范化日语台词文本，避免奇怪断句与多音字误读。"""
    text = raw.strip()
    if text.startswith("「") and text.endswith("」"):
        inner = text[1:-1]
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

    text = re.sub(r"篩（ふる）った", "ふるった", text)
    text = re.sub(r"[一-龥々ヶ〆]+（([ぁ-んァ-ヴー]+)）", r"\1", text)
    text = text.replace("G、Em、C、D", "ジー、イーマイナー、シー、ディー")
    text = text.replace("『W』", "ダブリュー").replace("「W」", "ダブリュー")
    # 保证男主名「晴」始终读作 はる，同时保留「晴れた」「素晴らしい」
    text = re.sub(r"(?<!素)晴(?!れ)", "はる", text)

    text = re.sub(r"[—―─]+$", "…", text)
    text = re.sub(r"[—―─]+", "、", text)
    text = re.sub(r"([！？。…、』」])[　 ]+", r"\1", text)
    text = re.sub(r"[　]+", "、", text)
    text = re.sub(r"…{2,}", "…", text)
    text = re.sub(r"\.{3,}", "…", text)
    text = re.sub(r"、{2,}", "、", text)
    text = re.sub(r"^[、。]+", "", text)
    text = text.replace("『", "").replace("』", "")
    text = text.strip()
    return text if text else raw.strip()


def normalize_expr(expr: Optional[str]) -> str:
    if not expr:
        return "normal"
    e = str(expr).strip().lower()
    if e.startswith("yukata_"):
        e = e[len("yukata_"):]
    return e if e in ("normal", "happy", "surprised", "shy", "sad") else "normal"


def fetch_style_map(api_base: str) -> Dict[Tuple[str, str], int]:
    data = json.loads(urllib.request.urlopen(f"{api_base}/speakers", timeout=15).read().decode("utf-8"))
    mapping: Dict[Tuple[str, str], int] = {}
    for sp in data:
        sp_name = sp.get("name", "")
        for st in sp.get("styles", []):
            mapping[(sp_name, st.get("name", ""))] = int(st["id"])
    return mapping


def synth_wav(api_base: str, text: str, style_id: int, speed: float, pitch: float, intonation: float, out_wav: Path) -> None:
    q = urllib.parse.urlencode({"text": text, "speaker": style_id})
    req = urllib.request.Request(f"{api_base}/audio_query?{q}", method="POST", data=b"")
    with urllib.request.urlopen(req, timeout=60) as resp:
        query_json = json.loads(resp.read().decode("utf-8"))

    query_json["speedScale"] = speed
    query_json["pitchScale"] = pitch
    query_json["intonationScale"] = intonation
    query_json["volumeScale"] = 1.0
    query_json["prePhonemeLength"] = 0.08
    query_json["postPhonemeLength"] = 0.14
    query_json["outputSamplingRate"] = 44100
    query_json["outputStereo"] = False

    body = json.dumps(query_json, ensure_ascii=False).encode("utf-8")
    req2 = urllib.request.Request(
        f"{api_base}/synthesis?speaker={style_id}",
        method="POST",
        data=body,
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req2, timeout=120) as resp2:
        wav_bytes = resp2.read()
    if len(wav_bytes) < 2000:
        raise RuntimeError(f"WAV 过短 ({len(wav_bytes)}B)")
    out_wav.write_bytes(wav_bytes)


def probe_duration(path: Path) -> float:
    r = subprocess.run([FFMPEG, "-i", str(path)], capture_output=True, text=True, encoding="utf-8", errors="replace")
    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", r.stderr)
    if not m:
        return 0.0
    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))


def master_wav_to_ogg(src_wav: Path, dst_ogg: Path, eq_filter: str) -> float:
    tmp_ogg = dst_ogg.with_suffix(".ogg.tmp")
    trim = (
        "silenceremove=start_periods=1:start_threshold=-48dB:start_silence=0.06,"
        "areverse,"
        "silenceremove=start_periods=1:start_threshold=-48dB:start_silence=0.12,"
        "areverse"
    )
    af_full = f"{trim},{eq_filter},loudnorm=I=-16:TP=-1.5:LRA=11"
    af_notrim = f"{eq_filter},loudnorm=I=-16:TP=-1.5:LRA=11"

    def run_ff(af: str) -> None:
        subprocess.run(
            [
                FFMPEG, "-y", "-loglevel", "error",
                "-i", str(src_wav),
                "-ac", "1", "-ar", "44100",
                "-af", af,
                "-c:a", "libvorbis", "-q:a", "5",
                "-f", "ogg", str(tmp_ogg),
            ],
            check=True,
            timeout=45,
        )

    run_ff(af_full)
    dur = probe_duration(tmp_ogg)
    if dur < 0.18:
        run_ff(af_notrim)
        dur = probe_duration(tmp_ogg)

    if dur <= 0.05 or tmp_ogg.stat().st_size < 1500:
        tmp_ogg.unlink(missing_ok=True)
        raise RuntimeError(f"母带输出异常 (dur={dur:.3f}s)")
    os.replace(tmp_ogg, dst_ogg)
    return dur


def backup_existing_voices(out_dir: Path, backup_dir: Path) -> None:
    if backup_dir.exists() and any(backup_dir.glob("*.ogg")):
        print(f"[Backup] 已存在旧版备份目录，跳过重复备份: {backup_dir}")
        return
    backup_dir.mkdir(parents=True, exist_ok=True)
    count = 0
    for f in out_dir.glob("*.ogg"):
        shutil.copy2(f, backup_dir / f.name)
        count += 1
    print(f"[Backup] 已备份 {count} 条旧版 Edge TTS 配音 -> {backup_dir}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    ap.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    ap.add_argument("--backup-dir", type=Path, default=DEFAULT_BACKUP_DIR)
    ap.add_argument("--api", default=DEFAULT_API)
    ap.add_argument("--config-json", type=Path, help="可选：外部覆盖 ROLE_CONFIG JSON")
    ap.add_argument("--resume", action="store_true")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--only", help="仅合成指定 voice ID（逗号分隔）")
    ap.add_argument("--who", choices=["xiayin", "ri"], help="仅合成指定角色")
    args = ap.parse_args()

    role_cfg = ROLE_CONFIG
    if args.config_json and args.config_json.exists():
        role_cfg = json.loads(args.config_json.read_text(encoding="utf-8"))

    style_map = fetch_style_map(args.api)
    print("已加载引擎声优列表：", sorted({k[0] for k in style_map}))

    # 启动前预校验需要用到的声优 speaker/style 是否存在
    target_whos = [args.who] if args.who else list(role_cfg.keys())
    resolved_styles: Dict[Tuple[str, str], Tuple[int, float, float, float]] = {}
    for who in target_whos:
        cfg = role_cfg[who]
        sp_name = cfg["speaker_name"]
        for expr, (st_name, spd, pit, into) in cfg["styles"].items():
            key = (sp_name, st_name)
            if key not in style_map:
                avail = [st for (sp, st) in style_map if sp == sp_name]
                raise SystemExit(f"找不到声优风格: {key}（可用风格: {avail}）")
            resolved_styles[(who, expr)] = (style_map[key], float(spd), float(pit), float(into))

    entries = json.loads(args.manifest.read_text(encoding="utf-8"))
    if args.who:
        entries = [e for e in entries if e["who"] == args.who]
    if args.only:
        wanted = {x.strip() for x in args.only.split(",") if x.strip()}
        entries = [e for e in entries if e["voice"] in wanted]
    if args.limit > 0:
        entries = entries[:args.limit]

    args.out_dir.mkdir(parents=True, exist_ok=True)
    backup_existing_voices(args.out_dir, args.backup_dir)

    marker_path = args.out_dir / MARKER_FILE
    done_set = set()
    if args.resume and marker_path.exists():
        done_set = set(json.loads(marker_path.read_text(encoding="utf-8")).get("done", []))

    t0 = time.time()
    ok = 0
    skipped = 0
    failed = []
    total_dur = 0.0

    with tempfile.TemporaryDirectory(dir=r"D:\tools\aivisspeech") as tmp_dir:
        tmp_wav = Path(tmp_dir) / "cur.wav"
        for idx, e in enumerate(entries, 1):
            vid = e["voice"]
            who = e["who"]
            if who not in role_cfg:
                continue
            dst_ogg = args.out_dir / f"{vid}.ogg"
            if args.resume and vid in done_set and dst_ogg.exists() and dst_ogg.stat().st_size > 1500:
                skipped += 1
                continue

            expr = normalize_expr(e.get("expr"))
            style_id, spd, pit, into = resolved_styles[(who, expr)]
            clean_txt = clean_jp_for_tts(e["jp"])

            last_err = None
            for attempt in range(1, 4):
                try:
                    synth_wav(args.api, clean_txt, style_id, spd, pit, into, tmp_wav)
                    dur = master_wav_to_ogg(tmp_wav, dst_ogg, role_cfg[who]["eq"])
                    total_dur += dur
                    ok += 1
                    done_set.add(vid)
                    if idx % 20 == 0 or idx == len(entries) or idx <= 5:
                        elapsed = time.time() - t0
                        rate = ok / max(0.1, elapsed)
                        print(f"[{idx:3d}/{len(entries)}] {vid} ({who}/{expr}) {dur:.2f}s | done={ok} skip={skipped} | {rate:.2f} lines/s")
                    if ok % 25 == 0:
                        marker_path.write_text(json.dumps({"done": sorted(done_set)}, ensure_ascii=False), encoding="utf-8")
                    last_err = None
                    break
                except Exception as ex:
                    last_err = ex
                    time.sleep(0.8 * attempt)
            if last_err is not None:
                failed.append((vid, str(last_err)))
                print(f"  [FAIL] {vid}: {last_err}")

    marker_path.write_text(json.dumps({"done": sorted(done_set)}, ensure_ascii=False), encoding="utf-8")
    elapsed = time.time() - t0
    print(f"=== AivisSpeech 全量配音完成 ===")
    print(f"成功: {ok} | 跳过: {skipped} | 失败: {len(failed)} | 总时长: {total_dur/60:.1f} min | 耗时: {elapsed:.1f}s")
    if failed:
        print("失败明细:", failed[:10])
        sys.exit(1)


if __name__ == "__main__":
    main()
