#!/usr/bin/env python3
"""Google AI Studio / Gemini REST API batch art workflow for 《夏末的星轨邮局》.

Authenticates strictly via `x-goog-api-key: $GEMINI_API_KEY` against
`https://generativelanguage.googleapis.com/v1beta` (compatible with Antigravity
http_secret proxy injection and standard local runs). Never prints secrets.

Usage:
  python3 tools/gemini_art_workflow.py --dry-run
  python3 tools/gemini_art_workflow.py --list-models
  python3 tools/gemini_art_workflow.py
  python3 tools/gemini_art_workflow.py --only cg
  python3 tools/gemini_art_workflow.py --only cg_xiayin_confession --force
"""

from __future__ import annotations

import argparse
import base64
import io
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from PIL import Image, ImageOps

API_BASE = "https://generativelanguage.googleapis.com/v1beta"
ROOT = Path(__file__).resolve().parent.parent
TOOLS_DIR = ROOT / "tools"
RAW_DIR = TOOLS_DIR / "raw_art"
PROMPTS_FILE = TOOLS_DIR / "art_workflow_prompts.json"
MANIFEST_FILE = RAW_DIR / "native_upgrade_manifest.json"
PROCESS_SPRITES_PY = TOOLS_DIR / "process_sprites.py"
OPTIMIZE_ASSETS_PY = TOOLS_DIR / "optimize_assets.py"

PREFERRED_MODELS = [
    "gemini-3.1-flash-image-preview",
    "gemini-3-pro-image-preview",
    "gemini-nano-banana-3",
    "gemini-2.5-flash-image",
    "gemini-2.5-flash-image-preview",
    "gemini-2.0-flash-exp-image-generation",
]


def load_json(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def save_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    tmp.replace(path)


def api_request(
    method: str,
    url: str,
    api_key: str,
    payload: dict[str, Any] | None = None,
    timeout: int = 180,
) -> dict[str, Any]:
    body = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {
        "x-goog-api-key": api_key,
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def list_image_models(api_key: str) -> list[str]:
    data = api_request("GET", f"{API_BASE}/models?pageSize=200", api_key, timeout=45)
    models = data.get("models", [])
    candidates: list[str] = []
    for m in models:
        name = m.get("name", "")
        short = name.split("/", 1)[-1]
        methods = m.get("supportedGenerationMethods", [])
        if "generateContent" not in methods:
            continue
        low = short.lower()
        if any(tok in low for tok in ("image", "banana", "imagen")):
            candidates.append(short)
    return candidates


def pick_model(api_key: str, explicit_model: str | None) -> str:
    if explicit_model:
        return explicit_model
    available = list_image_models(api_key)
    for pref in PREFERRED_MODELS:
        if pref in available:
            return pref
    if available:
        return available[0]
    raise RuntimeError(
        "No generateContent image-capable Gemini models returned by /v1beta/models. "
        "Pass --model explicitly or verify your AI Studio key permissions."
    )


def encode_image_part(path: Path) -> dict[str, Any]:
    raw = path.read_bytes()
    ext = path.suffix.lower()
    mime = "image/png" if ext == ".png" else "image/jpeg"
    return {
        "inlineData": {
            "mimeType": mime,
            "data": base64.b64encode(raw).decode("ascii"),
        }
    }


def extract_image_bytes(response: dict[str, Any]) -> bytes:
    candidates = response.get("candidates") or []
    for cand in candidates:
        parts = ((cand.get("content") or {}).get("parts")) or []
        for part in parts:
            inline = part.get("inlineData") or part.get("inline_data")
            if inline and inline.get("data"):
                return base64.b64decode(inline["data"])
    # Surface concise text diagnostic without dumping huge JSON
    text_notes = []
    for cand in candidates:
        for part in ((cand.get("content") or {}).get("parts")) or []:
            if "text" in part:
                text_notes.append(str(part["text"])[:200])
    feedback = response.get("promptFeedback")
    raise RuntimeError(
        f"No inlineData image in response. text_notes={text_notes} promptFeedback={feedback}"
    )


def generate_one(
    api_key: str,
    model: str,
    prompt: str,
    ref_paths: list[Path],
    aspect_ratio: str,
    max_retries: int = 4,
) -> bytes:
    parts: list[dict[str, Any]] = [encode_image_part(p) for p in ref_paths]
    parts.append({"text": prompt})
    payload = {
        "contents": [{"role": "user", "parts": parts}],
        "generationConfig": {
            "responseModalities": ["IMAGE"],
            "imageConfig": {"aspectRatio": aspect_ratio},
        },
    }
    url = f"{API_BASE}/models/{model}:generateContent"

    for attempt in range(1, max_retries + 1):
        try:
            resp = api_request("POST", url, api_key, payload, timeout=240)
            img_bytes = extract_image_bytes(resp)
            # Validate decodable image via PIL
            with Image.open(io.BytesIO(img_bytes)) as im:
                im.load()
                buf = io.BytesIO()
                im.convert("RGB").save(buf, format="PNG")
                return buf.getvalue()
        except urllib.error.HTTPError as err:
            err_body = err.read().decode("utf-8", errors="replace")[:500]
            retryable = err.code in (429, 500, 502, 503, 504)
            if retryable and attempt < max_retries:
                wait_s = min(60, 4 * (2 ** (attempt - 1)))
                print(f"  [retry {attempt}/{max_retries}] HTTP {err.code}; sleeping {wait_s}s ({err_body[:140]})")
                time.sleep(wait_s)
                continue
            raise RuntimeError(f"HTTP {err.code} from {model}: {err_body}") from err
        except (urllib.error.URLError, TimeoutError, RuntimeError) as err:
            if attempt < max_retries:
                wait_s = min(45, 3 * (2 ** (attempt - 1)))
                print(f"  [retry {attempt}/{max_retries}] {type(err).__name__}: {str(err)[:160]}; sleeping {wait_s}s")
                time.sleep(wait_s)
                continue
            raise

    raise RuntimeError("Unreachable retry loop exit")


def export_16x9_jpeg(raw_png: Path, out_jpg: Path, quality: int = 92) -> None:
    out_jpg.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(raw_png) as im:
        fitted = ImageOps.fit(
            im.convert("RGB"),
            (1920, 1080),
            method=Image.Resampling.LANCZOS,
            centering=(0.5, 0.5),
        )
        fitted.save(out_jpg, format="JPEG", quality=quality, optimize=True)


def run_hook(cmd: list[str], label: str) -> None:
    print(f"  -> Running {label}: {' '.join(cmd)}")
    res = subprocess.run(cmd, cwd=str(ROOT), check=False)
    if res.returncode != 0:
        raise RuntimeError(f"Post-processing hook '{label}' failed with exit code {res.returncode}")


def filter_jobs(jobs: list[dict[str, Any]], only: str | None) -> list[dict[str, Any]]:
    if not only:
        return jobs
    tokens = {t.strip() for t in only.split(",") if t.strip()}
    selected = [j for j in jobs if j["id"] in tokens or j["category"] in tokens]
    if not selected:
        raise SystemExit(f"No jobs matched --only {only!r}")
    return selected


def main() -> int:
    parser = argparse.ArgumentParser(description="Google AI Studio / Gemini batch art workflow")
    parser.add_argument("--dry-run", action="store_true", help="Validate jobs & reference PNGs without calling API")
    parser.add_argument("--list-models", action="store_true", help="Query available image models from AI Studio API")
    parser.add_argument("--model", default=None, help="Explicit Gemini image model ID")
    parser.add_argument("--only", default=None, help="Comma-separated category (key_visual,cg,bg,sprites) or asset IDs")
    parser.add_argument("--force", action="store_true", help="Regenerate even if already recorded in manifest")
    parser.add_argument("--delay", type=float, default=3.0, help="Seconds to pause between sequential API calls")
    parser.add_argument("--limit", type=int, default=0, help="Optional max number of assets to generate this run")
    args = parser.parse_args()

    catalog = load_json(PROMPTS_FILE)
    style_prefix = catalog.get("style_prefix", "").strip()
    all_jobs = sorted(catalog["jobs"], key=lambda j: (j["priority"], j["id"]))
    jobs = filter_jobs(all_jobs, args.only)

    manifest = load_json(MANIFEST_FILE) if MANIFEST_FILE.exists() else {"native_generated": [], "total_target": 26}
    done_set = set(manifest.get("native_generated", []))

    if args.dry_run:
        print(f"DRY RUN — {len(jobs)} selected job(s) (total catalog: {len(all_jobs)}, already native: {len(done_set)}/{manifest.get('total_target', 26)})")
        missing_refs = 0
        for idx, job in enumerate(jobs, 1):
            refs = [RAW_DIR / r for r in job.get("refs", [])]
            ref_status = []
            for r in refs:
                if r.exists():
                    ref_status.append(f"OK:{r.name}")
                else:
                    ref_status.append(f"MISSING:{r.name}")
                    missing_refs += 1
            status = "SKIP(native)" if (job["id"] in done_set and not args.force) else "TODO"
            out_path = ROOT / job["output_rel"]
            print(
                f"  {idx:02d}. [P{job['priority']}] {job['id']:28s} {job['category']:10s} "
                f"{job['aspect_ratio']} {status:12s} refs={ref_status or ['none']} -> {out_path.relative_to(ROOT)}"
            )
        if missing_refs:
            print(f"WARNING: {missing_refs} missing reference PNG(s) under {RAW_DIR}", file=sys.stderr)
            return 1
        print("DRY RUN PASSED — all prompts, output targets, and reference PNGs verified.")
        return 0

    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        print(
            "ERROR: GEMINI_API_KEY is not set in environment. "
            "Configure it via the Antigravity credential card or export GEMINI_API_KEY in your shell.",
            file=sys.stderr,
        )
        return 2

    if args.list_models:
        models = list_image_models(api_key)
        print("Available image-capable generateContent models:")
        for m in models:
            print(" -", m)
        return 0

    model = pick_model(api_key, args.model)
    print(f"Using Google AI Studio / Gemini model: {model}")

    generated_count = 0
    sprites_updated = False
    key_visual_updated = False

    for job in jobs:
        jid = job["id"]
        if jid in done_set and not args.force:
            print(f"[SKIP] {jid} (already native)")
            continue
        if args.limit and generated_count >= args.limit:
            print(f"Reached --limit {args.limit}; stopping cleanly.")
            break

        ref_paths = [RAW_DIR / r for r in job.get("refs", [])]
        for r in ref_paths:
            if not r.exists():
                raise FileNotFoundError(f"Missing reference image for {jid}: {r}")

        full_prompt = f"{style_prefix} {job['prompt']}".strip() if job["category"] != "sprites" else job["prompt"]
        print(f"[GEN] P{job['priority']} {jid} ({job['category']}, {job['aspect_ratio']}, refs={len(ref_paths)})...")
        png_bytes = generate_one(api_key, model, full_prompt, ref_paths, job["aspect_ratio"])

        raw_out = RAW_DIR / f"{jid}_raw.png"
        RAW_DIR.mkdir(parents=True, exist_ok=True)
        raw_out.write_bytes(png_bytes)

        out_path = ROOT / job["output_rel"]
        cat = job["category"]
        if cat == "sprites":
            sprites_updated = True
        elif cat in ("bg", "cg", "key_visual"):
            export_16x9_jpeg(raw_out, out_path, quality=int(job.get("jpeg_quality", 92 if cat != "bg" else 90)))
            print(f"  -> Exported {out_path.relative_to(ROOT)} ({out_path.stat().st_size // 1024} KB)")
            if cat == "key_visual":
                key_visual_updated = True

        if jid not in done_set:
            done_set.add(jid)
            manifest.setdefault("native_generated", []).append(jid)
            save_json(MANIFEST_FILE, manifest)

        generated_count += 1
        if args.delay > 0:
            time.sleep(args.delay)

    if sprites_updated and PROCESS_SPRITES_PY.exists():
        run_hook([sys.executable, str(PROCESS_SPRITES_PY)], "process_sprites.py")
    if key_visual_updated and OPTIMIZE_ASSETS_PY.exists():
        run_hook([sys.executable, str(OPTIMIZE_ASSETS_PY), "--capsules-only"], "optimize_assets.py --capsules-only")

    print(
        f"Workflow complete: generated {generated_count} asset(s). "
        f"Native progress: {len(manifest.get('native_generated', []))}/{manifest.get('total_target', 26)}."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
