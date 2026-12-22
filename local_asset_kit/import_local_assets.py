#!/usr/bin/env python3
"""Cross-platform local asset status checker & one-command importer for 《夏末的星轨邮局》.

Works on Windows, macOS, and Linux (all paths derived from __file__).

Commands:
  python3 local_asset_kit/import_local_assets.py status
  python3 local_asset_kit/import_local_assets.py import --dry-run --normalize
  python3 local_asset_kit/import_local_assets.py import --normalize
  python3 local_asset_kit/import_local_assets.py import --full-reset --normalize --clean-inbox
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

from PIL import Image, ImageOps

KIT_DIR = Path(__file__).resolve().parent
ROOT = KIT_DIR.parent
TOOLS_DIR = ROOT / "tools"
RAW_DIR = TOOLS_DIR / "raw_art"
MANIFESTS_DIR = KIT_DIR / "manifests"
INBOX_DIR = KIT_DIR / "inbox"
ARCHIVE_DIR = KIT_DIR / "archive"
STATE_FILE = KIT_DIR / "import_state.json"
NATIVE_MANIFEST = RAW_DIR / "native_upgrade_manifest.json"
CREDITS_FILE = ROOT / "CREDITS_ASSETS.md"
INGEST_QA_PY = TOOLS_DIR / "ingest_native_art.py"
VALIDATOR_MJS = TOOLS_DIR / "validate_game.mjs"

sys.path.insert(0, str(TOOLS_DIR))
import process_sprites  # noqa: E402

IMG_EXTS = {".png", ".jpg", ".jpeg", ".webp"}
AUDIO_EXTS = {".wav", ".mp3", ".flac", ".ogg", ".m4a", ".aac", ".opus"}

WIKIMEDIA_BG_CREDITS: dict[str, dict[str, str]] = {
    "bg_post_office_ext_day": {
        "file": "game/assets/bg/bg_post_office_ext_day.jpg",
        "wiki_title": "File:Japan79.jpg",
        "author": "Galvarez68",
        "license": "[CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0)",
        "url": "https://commons.wikimedia.org/wiki/File:Japan79.jpg",
        "mods": "Edge-preserving anime gouache smoothing, cerulean sky lift, ink lineart, sunlit bloom, cover-fit 1920x1080.",
    },
    "bg_coastal_road_day": {
        "file": "game/assets/bg/bg_coastal_road_day.jpg",
        "wiki_title": "File:Coastal road, Zamami.jpg",
        "author": "Guillaume 1995",
        "license": "[CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0)",
        "url": "https://commons.wikimedia.org/wiki/File:Coastal_road,_Zamami.jpg",
        "mods": "Cropped, edge-preserving gouache smoothing, emerald bay grading, ink lineart, bloom, cover-fit 1920x1080.",
    },
    "bg_seaside_sunset": {
        "file": "game/assets/bg/bg_seaside_sunset.jpg",
        "wiki_title": "File:Castel point light house at sunset.jpg",
        "author": "HuntaWaerea",
        "license": "[CC0 1.0](http://creativecommons.org/publicdomain/zero/1.0/deed.en)",
        "url": "https://commons.wikimedia.org/wiki/File:Castel_point_light_house_at_sunset.jpg",
        "mods": "Edge-preserving gouache smoothing, coral-amber sunset glow, ink lineart, bloom, cover-fit 1920x1080.",
    },
    "bg_bakery_cafe": {
        "file": "game/assets/bg/bg_bakery_cafe.jpg",
        "wiki_title": "File:Boathouse Ōhori Park The interior of the café Ōhorikōen Chūō-ku Fukuoka 20260609 173802.jpg",
        "author": "Hirho",
        "license": "[CC BY 4.0](https://creativecommons.org/licenses/by/4.0)",
        "url": "https://commons.wikimedia.org/wiki/File:Boathouse_%C5%8Chori_Park_The_interior_of_the_caf%C3%A9_%C5%8Chorik%C5%8Den_Ch%C5%AB%C5%8D-ku_Fukuoka_20260609_173802.jpg",
        "mods": "Cropped people-free, two-pass gouache smoothing, honey-cedar warm grade, sunbeam, ink lineart, bloom, 1920x1080.",
    },
    "bg_observatory_night": {
        "file": "game/assets/bg/bg_observatory_night.jpg",
        "wiki_title": "File:Assy-Turgen Observatory against the backdrop of the center of the Milky Way and the star-forming region around Antares.jpg",
        "author": "Astrobond",
        "license": "[CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0)",
        "url": "https://commons.wikimedia.org/wiki/File:Assy-Turgen_Observatory_against_the_backdrop_of_the_center_of_the_Milky_Way_and_the_star-forming_region_around_Antares.jpg",
        "mods": "Cropped, star-preserving gouache smoothing, indigo Milky Way grade, painted meteors, bloom, cover-fit 1920x1080.",
    },
    "bg_harbor_festival_night": {
        "file": "game/assets/bg/bg_harbor_festival_night.jpg",
        "wiki_title": "File:Atami Nagahama 20090816.jpg",
        "author": "Izunosuke",
        "license": "[CC BY 3.0](https://creativecommons.org/licenses/by/3.0)",
        "url": "https://commons.wikimedia.org/wiki/File:Atami_Nagahama_20090816.jpg",
        "mods": "Cropped crowd-free, spark-preserving smoothing, rippled bay water reflection, fireworks bloom, 1920x1080.",
    },
}

ALL_BG_IDS = [
    "bg_post_office_ext_day",
    "bg_post_office_int_day",
    "bg_post_office_int_evening",
    "bg_coastal_road_day",
    "bg_seaside_sunset",
    "bg_bakery_cafe",
    "bg_observatory_night",
    "bg_harbor_festival_night",
]


def load_json(path: Path, default: Any = None) -> Any:
    if not path.exists():
        return default
    with path.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def save_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    tmp.replace(path)


def load_manifests() -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, list[dict[str, Any]]]]:
    art_doc = load_json(MANIFESTS_DIR / "art_assets_master.json")
    voice_doc = load_json(MANIFESTS_DIR / "voice_lines_master.json")
    audio_doc = load_json(MANIFESTS_DIR / "bgm_audio_master.json")
    if not art_doc or not voice_doc or not audio_doc:
        raise FileNotFoundError(
            "Manifests missing under local_asset_kit/manifests/. Run tools/build_local_asset_kit.py first."
        )
    return art_doc["assets"], voice_doc["lines"], {
        "bgm": audio_doc["bgm"],
        "ambience": audio_doc["ambience"],
        "sfx": audio_doc["sfx"],
    }


def load_state() -> dict[str, Any]:
    return load_json(STATE_FILE, {
        "updated_at": None,
        "imported": {
            "key_visual": [],
            "cg": [],
            "bg": [],
            "sprites": [],
            "bgm": [],
            "ambience": [],
            "sfx": [],
            "voice": [],
        },
    })


def scan_inbox_files(cat: str, exts: set[str]) -> dict[str, Path]:
    """Return mapping stem_lower -> Path for files inside inbox/<cat>/."""
    folder = INBOX_DIR / cat
    found: dict[str, Path] = {}
    if not folder.exists():
        return found
    for p in sorted(folder.iterdir()):
        if not p.is_file() or p.name.startswith("."):
            continue
        if p.suffix.lower() not in exts:
            continue
        found[p.stem.lower()] = p
    return found


def has_transparent_alpha(im: Image.Image) -> bool:
    """Return True if image carries a real transparent background around its border."""
    has_mode = im.mode in ("RGBA", "LA", "PA") or (im.mode == "P" and "transparency" in im.info)
    if not has_mode:
        return False
    rgba = im.convert("RGBA")
    w, h = rgba.size
    a = rgba.getchannel("A")
    apx = a.load()
    border_total = 0
    border_trans = 0
    step_x = max(1, w // 64)
    step_y = max(1, h // 64)
    for x in range(0, w, step_x):
        for y in (0, 1, h - 2, h - 1):
            if 0 <= y < h:
                border_total += 1
                if apx[x, y] < 20:
                    border_trans += 1
    for y in range(0, h, step_y):
        for x in (0, 1, w - 2, w - 1):
            if 0 <= x < w:
                border_total += 1
                if apx[x, y] < 20:
                    border_trans += 1
    if border_total == 0 or (border_trans / border_total) < 0.20:
        return False
    # Ensure meaningful opaque foreground exists
    hist = a.histogram()
    opaque = sum(hist[200:])
    return (opaque / max(1, w * h)) >= 0.05


def detect_sprite_mode(im: Image.Image, bg_mode: str) -> tuple[str, tuple[int, int, int] | None]:
    """Determine 'transparent-alpha' vs 'green-screen' vs 'invalid'."""
    is_alpha = has_transparent_alpha(im)
    if bg_mode == "alpha":
        return ("transparent-alpha", None) if is_alpha else ("invalid-not-alpha", None)
    if bg_mode == "auto" and is_alpha:
        return "transparent-alpha", None

    rgb = im.convert("RGB")
    bg = process_sprites.detect_corner_bg(rgb)
    if bg[1] >= 150 and (bg[1] - max(bg[0], bg[2])) >= 50:
        return "green-screen", bg
    return "invalid-not-green", bg


def is_ogg_file(path: Path) -> bool:
    if path.suffix.lower() != ".ogg":
        return False
    try:
        with path.open("rb") as fh:
            return fh.read(4) == b"OggS"
    except OSError:
        return False


def update_credits_md(native_set: set[str]) -> None:
    native_bgs = [bid for bid in ALL_BG_IDS if bid in native_set]
    remaining_wiki = [bid for bid in ALL_BG_IDS if bid not in native_set and bid in WIKIMEDIA_BG_CREDITS]

    lines: list[str] = [
        "# Background Asset Credits — 《夏末的星轨邮局》 (*Starlight Post Office at Summer's End*)",
        "",
        "All background images in `game/assets/bg/` are `1920x1080` RGB JPEGs prepared for commercial distribution.",
        "",
        "---",
        "",
        "## 1. Native Project Artwork",
        "",
        "| Game Asset | Source | Modifications | License / Provenance |",
        "|---|---|---|---|",
    ]

    for bid in native_bgs:
        lines.append(
            f"| `game/assets/bg/{bid}.jpg` | `tools/raw_art/{bid}_raw.png` | Cover-fit Lanczos resize to `1920x1080` RGB JPEG (q=90). | Native original illustration for 《夏末的星轨邮局》. |"
        )

    if "bg_post_office_int_evening" not in native_set:
        lines.append(
            "| `game/assets/bg/bg_post_office_int_evening.jpg` | `tools/raw_art/bg_post_office_int_day_raw.png` | Geometry-locked sunset relighting via `tools/stylize_backgrounds.py` (`1920x1080` q=90). | Derivative of native project illustration (`bg_post_office_int_day_raw.png`). |"
        )

    if not remaining_wiki:
        lines.extend([
            "",
            "---",
            "",
            "## 2. Third-Party Licenses",
            "",
            "All 8 shipped backgrounds in `game/assets/bg/` are **100% native project artwork**. No third-party Wikimedia Commons CC-BY / CC-BY-SA photographs remain in the shipped game build.",
            "",
        ])
    else:
        lines.extend([
            "",
            "---",
            "",
            "## 2. Interim Stylized Wikimedia Commons Source Photographs",
            "",
            "The backgrounds below have not yet been replaced by local native artwork and retain verified commercial-safe licenses (`CC0`, `CC BY`, or `CC BY-SA`).",
            "",
            "| Game Asset | Wikimedia File Title | Author | License | Source Page | Modifications |",
            "|---|---|---|---|---|---|",
        ])
        for bid in remaining_wiki:
            w = WIKIMEDIA_BG_CREDITS[bid]
            lines.append(
                f"| `{w['file']}` | `{w['wiki_title']}` | {w['author']} | {w['license']} | {w['url']} | {w['mods']} |"
            )
        lines.extend([
            "",
            "### Attribution & ShareAlike Notice",
            "- Assets based on `CC BY 3.0` / `CC BY 4.0` works must retain author credit, source page link, license link, and indication of modifications above.",
            "- Stylized derivative images based on `CC BY-SA 4.0` works remain under **CC BY-SA 4.0** until replaced by native artwork via `local_asset_kit/import_local_assets.py`.",
            "",
        ])

    CREDITS_FILE.write_text("\n".join(lines), encoding="utf-8")


def match_art_file(files: dict[str, Path], asset_id: str) -> Path | None:
    low = asset_id.lower()
    return files.get(low) or files.get(f"{low}_raw")


def match_audio_file(files: dict[str, Path], item: dict[str, Any]) -> Path | None:
    candidates = [item.get("stem", ""), item.get("id", "")]
    for alias in item.get("accepted_aliases", []):
        candidates.append(alias)
    for c in candidates:
        if c and c.lower() in files:
            return files[c.lower()]
    return None


def parse_only_filter(only: str | None) -> set[str] | None:
    if not only:
        return None
    return {tok.strip().lower() for tok in only.split(",") if tok.strip()}


def should_include(category: str, item_id: str, stem: str, only_set: set[str] | None) -> bool:
    if not only_set:
        return True
    if category in only_set:
        return True
    if category in ("key_visual", "cg", "bg", "sprites") and "art" in only_set:
        return True
    if category in ("bgm", "ambience", "sfx", "voice") and "audio" in only_set:
        return True
    if item_id.lower() in only_set or stem.lower() in only_set:
        return True
    return False


def cmd_status() -> int:
    art_assets, voice_lines, audio_groups = load_manifests()
    state = load_state()
    imported_map = state.get("imported", {})
    native_manifest = load_json(NATIVE_MANIFEST, {"native_generated": []})
    native_set = set(native_manifest.get("native_generated", []))

    print("=== 《夏末的星轨邮局》本地资产生产进度 (local_asset_kit) ===")
    print(f"{'Category':<12} {'Total':>6} {'Inbox':>6} {'Imported':>9} {'Native':>7} {'Remain':>7}")
    print("-" * 55)

    art_by_cat: dict[str, list[dict[str, Any]]] = {"key_visual": [], "cg": [], "bg": [], "sprites": []}
    for a in art_assets:
        art_by_cat[a["category"]].append(a)

    grand_total = grand_inbox = grand_imported = 0
    unrecognized: list[tuple[str, str]] = []

    for cat in ("key_visual", "cg", "bg", "sprites"):
        items = art_by_cat[cat]
        files = scan_inbox_files(cat, IMG_EXTS)
        expected_stems: set[str] = set()
        staged = 0
        for it in items:
            expected_stems.add(it["id"].lower())
            expected_stems.add(f"{it['id'].lower()}_raw")
            if match_art_file(files, it["id"]):
                staged += 1
        for stem, p in files.items():
            if stem not in expected_stems:
                unrecognized.append((cat, p.name))
        imp = len(set(imported_map.get(cat, [])))
        nat = sum(1 for it in items if it["id"] in native_set)
        rem = len(items) - nat
        grand_total += len(items)
        grand_inbox += staged
        grand_imported += imp
        print(f"{cat:<12} {len(items):>6} {staged:>6} {imp:>9} {nat:>7} {rem:>7}")

    for cat in ("bgm", "ambience", "sfx"):
        items = audio_groups[cat]
        files = scan_inbox_files(cat, AUDIO_EXTS)
        expected_stems = set()
        staged = 0
        for it in items:
            for c in [it.get("stem", ""), it.get("id", ""), *it.get("accepted_aliases", [])]:
                if c:
                    expected_stems.add(c.lower())
            if match_audio_file(files, it):
                staged += 1
        for stem, p in files.items():
            if stem not in expected_stems:
                unrecognized.append((cat, p.name))
        imp = len(set(imported_map.get(cat, [])))
        rem = len(items) - imp
        grand_total += len(items)
        grand_inbox += staged
        grand_imported += imp
        print(f"{cat:<12} {len(items):>6} {staged:>6} {imp:>9} {'-':>7} {rem:>7}")

    # Voice
    v_files = scan_inbox_files("voice", AUDIO_EXTS)
    v_expected = {v["voice_id"].lower() for v in voice_lines}
    v_staged = sum(1 for v in voice_lines if v["voice_id"].lower() in v_files)
    for stem, p in v_files.items():
        if stem not in v_expected:
            unrecognized.append(("voice", p.name))
    v_imp = len(set(imported_map.get("voice", [])))
    grand_total += len(voice_lines)
    grand_inbox += v_staged
    grand_imported += v_imp
    print(f"{'voice':<12} {len(voice_lines):>6} {v_staged:>6} {v_imp:>9} {'-':>7} {len(voice_lines) - v_imp:>7}")
    print("-" * 55)
    print(f"{'TOTAL':<12} {grand_total:>6} {grand_inbox:>6} {grand_imported:>9} {len(native_set):>7} {'':>7}")

    if unrecognized:
        print("\n[WARN] Unrecognized files in inbox/ (check spelling vs manifest IDs):")
        for cat, fname in unrecognized[:30]:
            print(f"  - inbox/{cat}/{fname}")
    print(f"\nFFmpeg available: {'YES' if shutil.which('ffmpeg') else 'NO (copy-only for valid .ogg)'}")
    return 0


def transcode_audio(
    src: Path,
    dst: Path,
    channels: int,
    quality: int,
    lufs: int | None,
    normalize: bool,
    ffmpeg_bin: str | None,
) -> tuple[bool, str]:
    dst.parent.mkdir(parents=True, exist_ok=True)
    if is_ogg_file(src) and (not normalize or not ffmpeg_bin):
        shutil.copy2(src, dst)
        return True, "copied-ogg"

    if not ffmpeg_bin:
        return False, "ffmpeg not found on PATH (needed to transcode non-.ogg or normalize)"

    cmd = [ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error", "-i", str(src), "-vn", "-ar", "44100", "-ac", str(channels)]
    if normalize and lufs is not None:
        cmd.extend(["-af", f"loudnorm=I={lufs}:TP=-1.5:LRA=11"])
    cmd.extend(["-c:a", "libvorbis", "-q:a", str(quality), str(dst)])
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if res.returncode != 0:
        return False, f"ffmpeg failed: {res.stderr.strip()[:200]}"
    return True, ("normalized-ogg" if (normalize and lufs is not None) else "transcoded-ogg")


def archive_file(src: Path, cat: str, run_stamp: str) -> None:
    target_dir = ARCHIVE_DIR / run_stamp / cat
    target_dir.mkdir(parents=True, exist_ok=True)
    shutil.move(str(src), str(target_dir / src.name))


def cmd_import(args: argparse.Namespace) -> int:
    art_assets, voice_lines, audio_groups = load_manifests()
    only_set = parse_only_filter(args.only)
    ffmpeg_bin = shutil.which("ffmpeg")
    run_stamp = datetime.now().strftime("%Y%m%d_%H%M%S")

    state = load_state()
    native_manifest = load_json(NATIVE_MANIFEST, {
        "native_generated": [],
        "total_target": 26,
        "notes": "Tracks natively generated artwork imported into game/assets/.",
    })

    if args.full_reset and not args.dry_run:
        print("[RESET] Clearing import_state.json and native_upgrade_manifest.json tracking...")
        state = {
            "updated_at": None,
            "imported": {k: [] for k in ("key_visual", "cg", "bg", "sprites", "bgm", "ambience", "sfx", "voice")},
        }
        native_manifest["native_generated"] = []
        save_json(STATE_FILE, state)
        save_json(NATIVE_MANIFEST, native_manifest)

    imported_map = state.setdefault("imported", {})
    for k in ("key_visual", "cg", "bg", "sprites", "bgm", "ambience", "sfx", "voice"):
        imported_map.setdefault(k, [])
    native_list: list[str] = list(native_manifest.get("native_generated", []))

    art_ok = art_fail = audio_ok = audio_fail = 0
    bg_changed = False
    to_archive: list[tuple[Path, str]] = []

    print(f"=== Import Mode: {'DRY RUN' if args.dry_run else 'LIVE'} | bg-mode={args.bg_mode} | normalize={args.normalize} | ffmpeg={'YES' if ffmpeg_bin else 'NO'} ===")

    # ---- ART ----
    for cat in ("key_visual", "cg", "bg", "sprites"):
        files = scan_inbox_files(cat, IMG_EXTS)
        for asset in art_assets:
            if asset["category"] != cat:
                continue
            aid = asset["id"]
            if not should_include(cat, aid, aid, only_set):
                continue
            src = match_art_file(files, aid)
            if not src:
                continue

            try:
                with Image.open(src) as im:
                    im.load()
                    if cat in ("key_visual", "cg", "bg"):
                        size_str = f"{im.size[0]}x{im.size[1]} {im.mode}"
                        if args.dry_run:
                            print(f"  [DRY-OK][{cat}] {aid} <- {src.name} ({size_str}) -> {asset['game_path']} (1920x1080 JPEG)")
                            art_ok += 1
                            continue
                        RAW_DIR.mkdir(parents=True, exist_ok=True)
                        im_rgb = im.convert("RGB")
                        im_rgb.save(RAW_DIR / f"{aid}_raw.png", format="PNG")
                        fitted = ImageOps.fit(im_rgb, (1920, 1080), Image.Resampling.LANCZOS, centering=(0.5, 0.5))
                        out_path = ROOT / asset["game_path"]
                        out_path.parent.mkdir(parents=True, exist_ok=True)
                        q = int(asset.get("jpeg_quality") or (90 if cat == "bg" else 92))
                        fitted.save(out_path, format="JPEG", quality=q, optimize=True)
                        print(f"  [OK][{cat}] {aid} <- {src.name} -> {asset['game_path']} ({out_path.stat().st_size // 1024} KB)")
                        if cat == "bg":
                            bg_changed = True
                    else:
                        mode, bg_col = detect_sprite_mode(im, args.bg_mode)
                        if mode.startswith("invalid"):
                            print(f"  [FAIL][sprites] {aid} <- {src.name}: {mode} (detected corner={bg_col}); existing sprite untouched")
                            art_fail += 1
                            continue
                        if args.dry_run:
                            extra = f"corner={bg_col}" if bg_col else "RGBA alpha border"
                            print(f"  [DRY-OK][sprites] {aid} <- {src.name} ({im.size[0]}x{im.size[1]} {im.mode}) mode={mode} ({extra})")
                            art_ok += 1
                            continue

                        char = "xiayin" if aid.startswith("xiayin_") else "ri"
                        ref_raw = RAW_DIR / f"{char}_normal_raw.png"
                        target_raw_size = (864, 1152)
                        if ref_raw.exists() and aid != f"{char}_normal":
                            with Image.open(ref_raw) as rim:
                                target_raw_size = rim.size

                        RAW_DIR.mkdir(parents=True, exist_ok=True)
                        if mode == "transparent-alpha":
                            rgba = im.convert("RGBA")
                            if rgba.size != target_raw_size:
                                rgba = ImageOps.fit(rgba, target_raw_size, Image.Resampling.LANCZOS, centering=(0.5, 0.5))
                            rgba.save(RAW_DIR / f"{aid}_raw.png", format="PNG")
                        else:
                            im_rgb = im.convert("RGB")
                            if im_rgb.size != target_raw_size:
                                im_rgb = ImageOps.fit(im_rgb, target_raw_size, Image.Resampling.LANCZOS, centering=(0.5, 0.5))
                            rgba, _ = process_sprites.remove_chroma_key(im_rgb)
                            im_rgb.save(RAW_DIR / f"{aid}_raw.png", format="PNG")

                        box = process_sprites.alpha_bbox(rgba)
                        final = process_sprites.align_and_fit(
                            rgba, box, target_w=900, target_h=1200, top_margin=56, side_margin=24
                        )
                        out_path = ROOT / asset["game_path"]
                        out_path.parent.mkdir(parents=True, exist_ok=True)
                        final.save(out_path, optimize=True)
                        process_sprites.audit_green_residual(final, out_path.name)
                        print(f"  [OK][sprites] {aid} <- {src.name} mode={mode} -> {asset['game_path']} ({out_path.stat().st_size // 1024} KB)")

                if aid not in native_list:
                    native_list.append(aid)
                if aid not in imported_map[cat]:
                    imported_map[cat].append(aid)
                to_archive.append((src, cat))
                art_ok += 1
            except Exception as exc:
                print(f"  [FAIL][{cat}] {aid} <- {src.name}: {exc}")
                art_fail += 1

    # ---- AUDIO (BGM / Ambience / SFX / Voice) ----
    for cat, ch, q, default_lufs in (
        ("bgm", 2, 6, -16),
        ("ambience", 2, 6, -20),
        ("sfx", 2, 5, -16),
    ):
        files = scan_inbox_files(cat, AUDIO_EXTS)
        for item in audio_groups[cat]:
            iid = item["id"]
            stem = item.get("stem", iid)
            if not should_include(cat, iid, stem, only_set):
                continue
            src = match_audio_file(files, item)
            if not src:
                continue
            dst = ROOT / item["game_path"]
            lufs = item.get("loudness_target_lufs", default_lufs)
            if args.dry_run:
                action = "copy-ogg" if (is_ogg_file(src) and (not args.normalize or not ffmpeg_bin)) else (
                    f"ffmpeg-ogg(norm={lufs}LUFS)" if (args.normalize and ffmpeg_bin) else (
                        "ffmpeg-ogg" if ffmpeg_bin else "FAIL(no-ffmpeg)"
                    )
                )
                print(f"  [DRY-OK][{cat}] {iid} <- {src.name} -> {item['game_path']} ({action})")
                if action.startswith("FAIL"):
                    audio_fail += 1
                else:
                    audio_ok += 1
                continue
            ok, note = transcode_audio(src, dst, ch, q, lufs, args.normalize, ffmpeg_bin)
            if ok:
                print(f"  [OK][{cat}] {iid} <- {src.name} -> {item['game_path']} ({note}, {dst.stat().st_size // 1024} KB)")
                if iid not in imported_map[cat]:
                    imported_map[cat].append(iid)
                to_archive.append((src, cat))
                audio_ok += 1
            else:
                print(f"  [FAIL][{cat}] {iid} <- {src.name}: {note}")
                audio_fail += 1

    v_files = scan_inbox_files("voice", AUDIO_EXTS)
    for v in voice_lines:
        vid = v["voice_id"]
        if not should_include("voice", vid, vid, only_set):
            continue
        src = v_files.get(vid.lower())
        if not src:
            continue
        dst = ROOT / v["game_path"]
        if args.dry_run:
            action = "copy-ogg" if (is_ogg_file(src) and (not args.normalize or not ffmpeg_bin)) else (
                "ffmpeg-ogg(norm=-14LUFS)" if (args.normalize and ffmpeg_bin) else (
                    "ffmpeg-ogg" if ffmpeg_bin else "FAIL(no-ffmpeg)"
                )
            )
            print(f"  [DRY-OK][voice] {vid} <- {src.name} -> {v['game_path']} ({action})")
            if action.startswith("FAIL"):
                audio_fail += 1
            else:
                audio_ok += 1
            continue
        ok, note = transcode_audio(src, dst, 1, 5, -14, args.normalize, ffmpeg_bin)
        if ok:
            print(f"  [OK][voice] {vid} <- {src.name} -> {v['game_path']} ({note})")
            if vid not in imported_map["voice"]:
                imported_map["voice"].append(vid)
            to_archive.append((src, "voice"))
            audio_ok += 1
        else:
            print(f"  [FAIL][voice] {vid} <- {src.name}: {note}")
            audio_fail += 1

    print(f"\nSummary: art_ok={art_ok}, art_fail={art_fail}, audio_ok={audio_ok}, audio_fail={audio_fail}")

    if args.dry_run:
        return 1 if (art_fail or audio_fail) else 0

    # Persist state & manifests
    state["updated_at"] = datetime.now().isoformat(timespec="seconds")
    save_json(STATE_FILE, state)
    native_manifest["native_generated"] = native_list
    save_json(NATIVE_MANIFEST, native_manifest)

    if bg_changed:
        update_credits_md(set(native_list))
        print("[OK] Updated CREDITS_ASSETS.md based on native background coverage.")

    if args.clean_inbox and to_archive:
        for src, cat in to_archive:
            if src.exists():
                archive_file(src, cat, run_stamp)
        print(f"[OK] Archived {len(to_archive)} imported file(s) to local_asset_kit/archive/{run_stamp}/")

    if art_ok > 0 and not args.no_qa:
        print("\n-> Rebuilding QA sheets and Steam capsules...")
        qres = subprocess.run([sys.executable, str(INGEST_QA_PY), "rebuild-qa"], cwd=str(ROOT), check=False)
        if qres.returncode != 0:
            print(f"[ERROR] rebuild-qa failed with exit {qres.returncode}")
            return qres.returncode

    if not args.no_validate:
        print("\n-> Running node tools/validate_game.mjs...")
        vres = subprocess.run(["node", str(VALIDATOR_MJS)], cwd=str(ROOT), check=False)
        if vres.returncode != 0:
            return vres.returncode

    return 1 if (art_fail or audio_fail) else 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Local asset status & import pipeline for 《夏末的星轨邮局》")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("status", help="Show asset coverage across all 569 slots and inbox/")

    p_imp = sub.add_parser("import", help="Import staged files from local_asset_kit/inbox/ into game/")
    p_imp.add_argument("--only", default=None, help="Filter: art, audio, category, or asset IDs (comma-separated)")
    p_imp.add_argument("--dry-run", action="store_true", help="Validate staged files without modifying game/")
    p_imp.add_argument("--bg-mode", choices=["auto", "green", "alpha"], default="auto", help="Sprite background mode")
    p_imp.add_argument("--normalize", action="store_true", help="Normalize audio loudness with FFmpeg loudnorm")
    p_imp.add_argument("--clean-inbox", action="store_true", help="Archive imported inbox files after success")
    p_imp.add_argument("--full-reset", action="store_true", help="Reset import_state & native manifest before import")
    p_imp.add_argument("--no-qa", action="store_true", help="Skip rebuilding QA sheets and Steam capsules")
    p_imp.add_argument("--no-validate", action="store_true", help="Skip running tools/validate_game.mjs")

    args = parser.parse_args()
    if args.cmd == "status":
        return cmd_status()
    if args.cmd == "import":
        return cmd_import(args)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
