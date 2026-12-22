#!/usr/bin/env python3
"""Ingest natively generated AI artwork and rebuild QA sheets / Steam capsules.

Subcommands:
  python3 tools/ingest_native_art.py ingest <asset_id> <src_image_path>
  python3 tools/ingest_native_art.py rebuild-qa
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont, ImageOps

ROOT = Path(__file__).resolve().parent.parent
TOOLS_DIR = ROOT / "tools"
RAW_DIR = TOOLS_DIR / "raw_art"
PROMPTS_FILE = TOOLS_DIR / "art_workflow_prompts.json"
MANIFEST_FILE = RAW_DIR / "native_upgrade_manifest.json"
CG_DIR = ROOT / "game" / "assets" / "cg"
BG_DIR = ROOT / "game" / "assets" / "bg"
SPRITE_DIR = ROOT / "game" / "assets" / "sprites"
OPTIMIZE_PY = TOOLS_DIR / "optimize_assets.py"

sys.path.insert(0, str(TOOLS_DIR))
import process_sprites  # noqa: E402

CG_ORDER = [
    "key_visual_title",
    "cg_xiayin_confession",
    "cg_ri_meteors",
    "cg_xiayin_bike",
    "cg_ri_fireworks",
    "cg_xiayin_rain",
    "cg_ri_sketch",
    "cg_true_epilogue",
]

BG_ORDER = [
    "bg_post_office_ext_day",
    "bg_post_office_int_day",
    "bg_post_office_int_evening",
    "bg_seaside_sunset",
    "bg_observatory_night",
    "bg_harbor_festival_night",
    "bg_coastal_road_day",
    "bg_bakery_cafe",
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


def load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    candidates = (
        ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"]
        if bold
        else ["/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"]
    )
    for c in candidates:
        if Path(c).exists():
            try:
                return ImageFont.truetype(c, size)
            except OSError:
                continue
    return ImageFont.load_default()


def cmd_ingest(asset_id: str, src_image_path: str) -> int:
    src_path = Path(src_image_path)
    if not src_path.exists():
        print(f"[ERROR] Source image not found: {src_path}", file=sys.stderr)
        return 1

    catalog = load_json(PROMPTS_FILE)
    jobs = {j["id"]: j for j in catalog.get("jobs", [])}
    if asset_id not in jobs:
        print(f"[ERROR] Unknown asset_id in catalog: {asset_id}", file=sys.stderr)
        return 1

    job = jobs[asset_id]
    category = job["category"]
    output_rel = job["output_rel"]
    out_path = ROOT / output_rel
    raw_path = RAW_DIR / f"{asset_id}_raw.png"
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    with Image.open(src_path) as im:
        im_rgb = im.convert("RGB")

    if category in ("key_visual", "cg", "bg"):
        im_rgb.save(raw_path, format="PNG")
        fitted = ImageOps.fit(
            im_rgb,
            (1920, 1080),
            method=Image.Resampling.LANCZOS,
            centering=(0.5, 0.5),
        )
        default_q = 90 if category == "bg" else 92
        quality = int(job.get("jpeg_quality", default_q))
        fitted.save(out_path, format="JPEG", quality=quality, optimize=True)
        print(f"  saved raw={raw_path.name} ({im_rgb.size[0]}x{im_rgb.size[1]})")
        print(f"  saved out={output_rel} (1920x1080 q={quality}, {out_path.stat().st_size // 1024} KB)")

    elif category == "sprites":
        if asset_id.startswith("xiayin_"):
            char = "xiayin"
        elif asset_id.startswith("ri_"):
            char = "ri"
        else:
            print(f"[ERROR] Cannot infer character from sprite id: {asset_id}", file=sys.stderr)
            return 1

        ref_raw = RAW_DIR / f"{char}_normal_raw.png"
        if ref_raw.exists():
            with Image.open(ref_raw) as rim:
                target_raw_size = rim.size
        else:
            target_raw_size = (864, 1152)

        if im_rgb.size != target_raw_size:
            print(f"  resizing sprite raw {im_rgb.size} -> {target_raw_size} before chroma-key")
            im_rgb = ImageOps.fit(
                im_rgb,
                target_raw_size,
                method=Image.Resampling.LANCZOS,
                centering=(0.5, 0.5),
            )

        rgba, bg = process_sprites.remove_chroma_key(im_rgb)
        if not (bg[1] >= 150 and (bg[1] - max(bg[0], bg[2])) >= 50):
            print(f"[WARN] NON-GREEN BG DETECTED: {bg} (existing sprite left untouched)")
            return 2

        im_rgb.save(raw_path, format="PNG")
        box = process_sprites.alpha_bbox(rgba)
        final = process_sprites.align_and_fit(
            rgba,
            box,
            target_w=900,
            target_h=1200,
            top_margin=56,
            side_margin=24,
        )
        final.save(out_path, optimize=True)
        process_sprites.audit_green_residual(final, out_path.name)
        print(f"  detected bg={bg}, bbox={box}")
        print(f"  saved raw={raw_path.name} ({im_rgb.size[0]}x{im_rgb.size[1]})")
        print(f"  saved out={output_rel} (900x1200 RGBA, {out_path.stat().st_size // 1024} KB)")
    else:
        print(f"[ERROR] Unsupported category: {category}", file=sys.stderr)
        return 1

    manifest = (
        load_json(MANIFEST_FILE)
        if MANIFEST_FILE.exists()
        else {"native_generated": [], "total_target": 26, "notes": ""}
    )
    native_list: list[str] = list(manifest.get("native_generated", []))
    if asset_id not in native_list:
        native_list.append(asset_id)
    manifest["native_generated"] = native_list
    total_target = int(manifest.get("total_target", 26))
    save_json(MANIFEST_FILE, manifest)
    print(f"[INGEST OK] {asset_id} -> {output_rel} (native: {len(native_list)}/{total_target})")
    return 0


def build_grid_qa(
    title: str,
    ids: list[str],
    src_dir: Path,
    ext: str,
    native_set: set[str],
    out_path: Path,
) -> None:
    cols, rows = 4, 2
    tw, th = 480, 270
    pad = 16
    header_h = 52
    label_h = 34
    sheet_w = pad + cols * (tw + pad)
    sheet_h = header_h + rows * (th + label_h + pad) + pad

    sheet = Image.new("RGB", (sheet_w, sheet_h), (14, 22, 38))
    draw = ImageDraw.Draw(sheet)
    font_hdr = load_font(20, bold=True)
    font_lbl = load_font(14, bold=False)
    font_tag = load_font(13, bold=True)

    native_count = sum(1 for aid in ids if aid in native_set)
    draw.text(
        (pad, 14),
        f"{title}  ({native_count}/{len(ids)} NATIVE)",
        fill=(212, 175, 106),
        font=font_hdr,
    )

    for idx, aid in enumerate(ids):
        r = idx // cols
        c = idx % cols
        x = pad + c * (tw + pad)
        y = header_h + r * (th + label_h + pad)
        p = src_dir / f"{aid}{ext}"
        if p.exists():
            tile = ImageOps.fit(
                Image.open(p).convert("RGB"),
                (tw, th),
                method=Image.Resampling.LANCZOS,
            )
            sheet.paste(tile, (x, y))
        else:
            draw.rectangle([x, y, x + tw, y + th], fill=(32, 38, 52))
            draw.text((x + tw // 2 - 42, y + th // 2 - 8), "MISSING", fill=(240, 120, 120), font=font_tag)

        is_native = aid in native_set
        tag = "[NATIVE]" if is_native else "[INTERIM]"
        tag_color = (120, 226, 150) if is_native else (244, 190, 96)
        border_color = (110, 200, 140) if is_native else (180, 146, 86)

        draw.rectangle([x, y, x + tw, y + th], outline=border_color, width=2)
        draw.rectangle([x + 6, y + 6, x + 90, y + 28], fill=(10, 16, 28))
        draw.text((x + 12, y + 9), tag, fill=tag_color, font=font_tag)
        draw.text((x + 4, y + th + 8), f"{aid}{ext}  {tag}", fill=tag_color, font=font_lbl)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path, optimize=True)
    print(f"Saved QA sheet: {out_path} ({sheet.size[0]}x{sheet.size[1]}, {out_path.stat().st_size // 1024} KB)")


def cmd_rebuild_qa() -> int:
    manifest = load_json(MANIFEST_FILE) if MANIFEST_FILE.exists() else {"native_generated": []}
    native_set = set(manifest.get("native_generated", []))

    build_grid_qa(
        "CG & Key Visual QA Sheet — Starlight Post Office",
        CG_ORDER,
        CG_DIR,
        ".jpg",
        native_set,
        RAW_DIR / "cg_qa_sheet.png",
    )
    build_grid_qa(
        "Background QA Sheet — Starlight Post Office",
        BG_ORDER,
        BG_DIR,
        ".jpg",
        native_set,
        RAW_DIR / "bg_qa_sheet.png",
    )

    all_outputs: dict[str, Image.Image] = {}
    for ch in process_sprites.CHARACTERS:
        for expr in process_sprites.EXPRESSIONS:
            key = f"{ch}_{expr}"
            sp_path = SPRITE_DIR / f"{key}.png"
            if sp_path.exists():
                all_outputs[key] = Image.open(sp_path).convert("RGBA")
    process_sprites.build_qa_sheet(all_outputs)

    res = subprocess.run([sys.executable, str(OPTIMIZE_PY), "--capsules-only"], cwd=str(ROOT), check=False)
    if res.returncode != 0:
        print(f"[ERROR] optimize_assets.py failed with exit {res.returncode}", file=sys.stderr)
        return res.returncode
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Ingest native AI art & rebuild QA/Steam capsules")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_ing = sub.add_parser("ingest", help="Ingest one generated image into game/assets and manifest")
    p_ing.add_argument("asset_id")
    p_ing.add_argument("src_image_path")

    sub.add_parser("rebuild-qa", help="Rebuild CG/BG/Sprite QA sheets and Steam capsules")

    args = parser.parse_args()
    if args.cmd == "ingest":
        return cmd_ingest(args.asset_id, args.src_image_path)
    if args.cmd == "rebuild-qa":
        return cmd_rebuild_qa()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
