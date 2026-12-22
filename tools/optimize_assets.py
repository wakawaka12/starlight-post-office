#!/usr/bin/env python3
"""Asset optimizer & Steam Store Capsule generator for 《夏末的星轨邮局》.

Reusable by both the Phase 1 compositor and tools/gemini_art_workflow.py:
  python3 tools/optimize_assets.py --capsules-only
"""

from __future__ import annotations

import argparse
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

ROOT = Path(__file__).resolve().parent.parent
CG_DIR = ROOT / "game" / "assets" / "cg"
KEY_VISUAL_PATH = CG_DIR / "key_visual_title.jpg"
CAPSULES_DIR = ROOT / "desktop" / "steam" / "capsules"
QA_SHEET_PATH = ROOT / "tools" / "raw_art" / "capsules_qa_sheet.png"

FONT_SERIF_BOLD = "/usr/share/fonts/opentype/noto/NotoSerifCJK-Bold.ttc"
FONT_SANS = "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"

IVORY = (248, 243, 232, 255)
GOLD = (212, 175, 106, 255)
NAVY = (10, 17, 32)


def _font(path: str, size: int) -> ImageFont.FreeTypeFont:
    is_bold = "Bold" in path or "Serif" in path
    candidates = (
        [
            path,
            "/usr/share/fonts/opentype/noto/NotoSerifCJK-Bold.ttc",
            "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
            "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
            "C:/Windows/Fonts/msyhbd.ttc",
            "C:/Windows/Fonts/simsun.ttc",
            "C:/Windows/Fonts/msyh.ttc",
            "/System/Library/Fonts/Songti.ttc",
            "/System/Library/Fonts/PingFang.ttc",
        ]
        if is_bold
        else [
            path,
            "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
            "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
            "C:/Windows/Fonts/msyh.ttc",
            "C:/Windows/Fonts/simhei.ttf",
            "/System/Library/Fonts/PingFang.ttc",
            "/System/Library/Fonts/Hiragino Sans GB.ttc",
        ]
    )
    for cand in candidates:
        p = Path(cand)
        if not p.exists():
            continue
        if p.suffix.lower() == ".ttc":
            for idx in (2, 0, 1):
                try:
                    return ImageFont.truetype(str(p), size, index=idx)
                except Exception:
                    continue
        try:
            return ImageFont.truetype(str(p), size)
        except Exception:
            continue
    return ImageFont.load_default()


def _add_scrim(im: Image.Image, direction: str = "left", strength: float = 0.72) -> Image.Image:
    w, h = im.size
    grad = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    px = grad.load()
    for y in range(h):
        for x in range(w):
            if direction == "left":
                t = max(0.0, 1.0 - x / (w * 0.68))
                a = int(255 * strength * (t ** 1.35))
            elif direction == "bottom":
                t = max(0.0, (y - h * 0.36) / (h * 0.64))
                a = int(255 * strength * (t ** 1.25))
            elif direction == "radial_left":
                dx = (x - w * 0.24) / (w * 0.60)
                dy = (y - h * 0.50) / (h * 0.85)
                t = max(0.0, 1.0 - (dx * dx + dy * dy) ** 0.5)
                a = int(255 * strength * (t ** 1.2))
            else:
                a = 0
            px[x, y] = (*NAVY, a)
    return Image.alpha_composite(im.convert("RGBA"), grad)


def _draw_shadow_text(
    base: Image.Image,
    pos: tuple[int, int],
    text: str,
    font: ImageFont.FreeTypeFont,
    fill: tuple[int, int, int, int],
    shadow_offset: tuple[int, int] = (0, 3),
    blur: int = 8,
    anchor: str = "la",
    tracking: int = 0,
) -> None:
    layer = Image.new("RGBA", base.size, (0, 0, 0, 0))
    shadow = Image.new("RGBA", base.size, (0, 0, 0, 0))
    dl = ImageDraw.Draw(layer)
    ds = ImageDraw.Draw(shadow)

    if tracking == 0:
        ds.text((pos[0] + shadow_offset[0], pos[1] + shadow_offset[1]), text, font=font, fill=(5, 10, 22, 210), anchor=anchor)
        dl.text(pos, text, font=font, fill=fill, anchor=anchor)
    else:
        widths = [dl.textlength(ch, font=font) for ch in text]
        total_w = sum(widths) + tracking * (len(text) - 1)
        x = pos[0] - total_w / 2 if anchor.startswith("m") else pos[0]
        y = pos[1]
        for ch, cw in zip(text, widths):
            ds.text((x + shadow_offset[0], y + shadow_offset[1]), ch, font=font, fill=(5, 10, 22, 210), anchor="l" + anchor[1])
            dl.text((x, y), ch, font=font, fill=fill, anchor="l" + anchor[1])
            x += cw + tracking

    shadow = shadow.filter(ImageFilter.GaussianBlur(blur))
    base.alpha_composite(shadow)
    base.alpha_composite(layer)


def _draw_gold_rule(draw: ImageDraw.ImageDraw, x0: int, y: int, x1: int, width: int = 2) -> None:
    draw.line([(x0, y), (x1, y)], fill=(212, 175, 106, 220), width=width)
    cx = x0 + 6
    draw.polygon([(cx, y - 4), (cx + 4, y), (cx, y + 4), (cx - 4, y)], fill=GOLD)


def build_steam_capsules(key_visual_path: Path = KEY_VISUAL_PATH) -> list[Path]:
    if not key_visual_path.exists():
        raise FileNotFoundError(f"Key visual missing: {key_visual_path}")
    CAPSULES_DIR.mkdir(parents=True, exist_ok=True)
    src = Image.open(key_visual_path).convert("RGB")
    outputs: list[Path] = []

    # 1. Header Capsule (460x215)
    im = ImageOps.fit(src, (460, 215), Image.Resampling.LANCZOS, centering=(0.56, 0.24))
    im = _add_scrim(im, "left", 0.78)
    d = ImageDraw.Draw(im)
    _draw_shadow_text(im, (18, 76), "夏末的星轨邮局", _font(FONT_SERIF_BOLD, 25), IVORY, (0, 2), 6, "la", tracking=1)
    _draw_gold_rule(d, 18, 114, 210, 1)
    _draw_shadow_text(im, (18, 126), "STARLIGHT POST OFFICE", _font(FONT_SANS, 10), GOLD, (0, 1), 3, "la")
    _draw_shadow_text(im, (18, 146), "纯爱 · 全女主日语配音 · 多结局", _font(FONT_SANS, 10), (235, 228, 214, 230), (0, 1), 3, "la")
    out = CAPSULES_DIR / "header_460x215.png"
    im.convert("RGB").save(out, optimize=True)
    outputs.append(out)

    # 2. Main Capsule (616x353)
    im = ImageOps.fit(src, (616, 353), Image.Resampling.LANCZOS, centering=(0.58, 0.24))
    im = _add_scrim(im, "left", 0.80)
    d = ImageDraw.Draw(im)
    _draw_shadow_text(im, (26, 116), "夏末的", _font(FONT_SERIF_BOLD, 34), IVORY, (0, 3), 8, "la", tracking=3)
    _draw_shadow_text(im, (26, 160), "星轨邮局", _font(FONT_SERIF_BOLD, 46), IVORY, (0, 3), 9, "la", tracking=3)
    _draw_gold_rule(d, 26, 222, 268, 2)
    _draw_shadow_text(im, (26, 236), "STARLIGHT POST OFFICE", _font(FONT_SANS, 11), GOLD, (0, 1), 3, "la")
    _draw_shadow_text(im, (26, 256), "AT SUMMER'S END", _font(FONT_SANS, 10), GOLD, (0, 1), 3, "la")
    _draw_shadow_text(im, (26, 279), "致十年后的你  ·  十年後の君へ", _font(FONT_SERIF_BOLD, 13), (242, 234, 218, 235), (0, 2), 4, "la")
    out = CAPSULES_DIR / "main_capsule_616x353.png"
    im.convert("RGB").save(out, optimize=True)
    outputs.append(out)

    # 3. Library Capsule (600x900) — zoom out slightly and extend sky so both heroines fit completely
    sky_bg = ImageOps.fit(src, (600, 900), Image.Resampling.LANCZOS, centering=(0.24, 0.16)).filter(ImageFilter.GaussianBlur(14))
    sky_bg = sky_bg.convert("RGBA")
    scaled_h = 720
    scaled_w = int(round(src.width * scaled_h / src.height))
    scaled = src.resize((scaled_w, scaled_h), Image.Resampling.LANCZOS)
    cx = int(round(scaled_w * 0.71))
    x0 = max(0, min(scaled_w - 600, cx - 300))
    pair_crop = scaled.crop((x0, 0, x0 + 600, scaled_h)).convert("RGBA")
    # Feather top 72px into extended sky background
    mask = Image.new("L", (600, scaled_h), 255)
    mpx = mask.load()
    for y in range(72):
        val = int(255 * ((y / 72.0) ** 1.3))
        for x in range(600):
            mpx[x, y] = val
    pair_crop.putalpha(mask)
    im = sky_bg
    im.alpha_composite(pair_crop, (0, 96))
    im = _add_scrim(im, "bottom", 0.94)
    d = ImageDraw.Draw(im)
    _draw_shadow_text(im, (300, 628), "夏末的星轨邮局", _font(FONT_SERIF_BOLD, 56), IVORY, (0, 4), 10, "ma", tracking=6)
    _draw_gold_rule(d, 108, 706, 492, 2)
    _draw_shadow_text(im, (300, 728), "STARLIGHT POST OFFICE", _font(FONT_SANS, 18), GOLD, (0, 2), 5, "ma")
    _draw_shadow_text(im, (300, 756), "AT SUMMER'S END", _font(FONT_SANS, 15), GOLD, (0, 2), 5, "ma")
    _draw_shadow_text(im, (300, 800), "纯爱视觉小说  ·  十年後の君へ", _font(FONT_SERIF_BOLD, 18), (240, 232, 218, 230), (0, 2), 4, "ma")
    out = CAPSULES_DIR / "library_600x900.png"
    im.convert("RGB").save(out, optimize=True)
    outputs.append(out)

    # 4. Hero Banner (1920x620)
    im = ImageOps.fit(src, (1920, 620), Image.Resampling.LANCZOS, centering=(0.56, 0.22))
    im = _add_scrim(im, "left", 0.78)
    d = ImageDraw.Draw(im)
    _draw_shadow_text(im, (112, 186), "夏末的星轨邮局", _font(FONT_SERIF_BOLD, 92), IVORY, (0, 5), 14, "la", tracking=8)
    _draw_gold_rule(d, 112, 316, 860, 3)
    _draw_shadow_text(im, (112, 344), "STARLIGHT POST OFFICE AT SUMMER'S END", _font(FONT_SANS, 24), GOLD, (0, 2), 6, "la")
    _draw_shadow_text(im, (112, 392), "十年後の君へ  ·  纯爱 · 全女主日语配音 · 原创 9 曲 OST", _font(FONT_SERIF_BOLD, 26), (246, 239, 224, 240), (0, 2), 6, "la")
    out = CAPSULES_DIR / "hero_1920x620.png"
    im.convert("RGB").save(out, optimize=True)
    outputs.append(out)

    # Build QA contact sheet
    sheet = Image.new("RGB", (1480, 940), (14, 22, 38))
    sd = ImageDraw.Draw(sheet)
    lf = _font(FONT_SANS, 16)
    items = [
        (outputs[0], (20, 36), (460, 215), "header_460x215.png"),
        (outputs[1], (520, 36), (558, 320), "main_capsule_616x353.png"),
        (outputs[2], (1110, 36), (340, 510), "library_600x900.png"),
        (outputs[3], (20, 580), (1440, 330), "hero_1920x620.png (scaled preview)"),
    ]
    for path, (x, y), (tw, th), label in items:
        sd.text((x, y - 24), label, font=lf, fill=GOLD)
        tile = ImageOps.contain(Image.open(path).convert("RGB"), (tw, th), Image.Resampling.LANCZOS)
        sheet.paste(tile, (x, y))
        sd.rectangle([x, y, x + tile.width, y + tile.height], outline=(212, 175, 106), width=1)
    QA_SHEET_PATH.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(QA_SHEET_PATH, optimize=True)

    for p in outputs:
        print(f"Saved capsule {p.name}: {p.stat().st_size // 1024} KB")
    return outputs


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--capsules-only", action="store_true")
    parser.add_argument("--key-visual", default=str(KEY_VISUAL_PATH))
    args = parser.parse_args()
    build_steam_capsules(Path(args.key_visual))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
