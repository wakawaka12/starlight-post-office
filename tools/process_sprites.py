#!/usr/bin/env python3
"""Chroma-key, despill, align, and QA-sheet generator for Starlight Post Office sprites.

Pure Python + Pillow (no numpy required).
Processes any available raw sprites in tools/raw_art/{char}_{expr}_raw.png
and outputs aligned 900x1200 RGBA PNGs to game/assets/sprites/{char}_{expr}.png,
plus a multi-background QA contact sheet at tools/raw_art/sprites_qa_check.png.
"""

from __future__ import annotations

import colorsys
from collections import deque
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = ROOT / "tools" / "raw_art"
OUT_DIR = ROOT / "game" / "assets" / "sprites"
QA_PATH = RAW_DIR / "sprites_qa_check.png"

CHARACTERS = ["xiayin", "ri"]
EXPRESSIONS = ["normal", "happy", "shy", "surprised", "sad"]

OUT_W = 900
OUT_H = 1200


def detect_corner_bg(rgb: Image.Image) -> Tuple[int, int, int]:
    """Detect median background RGB from 5x5 patches in all four corners."""
    w, h = rgb.size
    px = rgb.load()
    rs: List[int] = []
    gs: List[int] = []
    bs: List[int] = []
    margin = 4
    patch = 5
    corners = [
        (margin, margin),
        (w - margin - patch, margin),
        (margin, h - margin - patch),
        (w - margin - patch, h - margin - patch),
    ]
    for cx, cy in corners:
        for y in range(max(0, cy), min(h, cy + patch)):
            for x in range(max(0, cx), min(w, cx + patch)):
                r, g, b = px[x, y]
                rs.append(r)
                gs.append(g)
                bs.append(b)
    rs.sort()
    gs.sort()
    bs.sort()
    mid = len(rs) // 2
    return rs[mid], gs[mid], bs[mid]


def rgb_hue_sat_deg(r: int, g: int, b: int) -> Tuple[float, float]:
    """Fast HSV hue (0..360) and saturation (0..1) from 0..255 RGB."""
    mx = max(r, g, b)
    mn = min(r, g, b)
    df = mx - mn
    if mx == 0 or df == 0:
        return 0.0, 0.0
    sat = df / mx
    if mx == r:
        h = (60.0 * ((g - b) / df)) % 360.0
    elif mx == g:
        h = 60.0 * (((b - r) / df) + 2.0)
    else:
        h = 60.0 * (((r - g) / df) + 4.0)
    return h, sat


def is_border_green(r: int, g: int, b: int, bg: Tuple[int, int, int]) -> bool:
    """Strong chroma-green predicate for border-seeded flood fill."""
    if g > 110 and (g - max(r, b)) > 35:
        hue, sat = rgb_hue_sat_deg(r, g, b)
        if 75.0 <= hue <= 165.0 and sat > 0.25:
            return True
    # Also catch pixels very close to the detected corner color
    dr = r - bg[0]
    dg = g - bg[1]
    db = b - bg[2]
    if (dr * dr + dg * dg + db * db) < 62 * 62 and g > max(r, b) + 25:
        return True
    return False


def is_interior_green(r: int, g: int, b: int) -> bool:
    """Stricter chroma-green predicate for enclosed interior gaps (arms, hair, scarf)."""
    if g > 135 and (g - max(r, b)) > 55:
        hue, sat = rgb_hue_sat_deg(r, g, b)
        if 80.0 <= hue <= 160.0 and sat > 0.38:
            return True
    return False


def is_soft_interior_green(r: int, g: int, b: int) -> bool:
    """Slightly relaxed green predicate used only when expanding from confirmed interior gaps."""
    if g > 115 and (g - max(r, b)) > 40:
        hue, sat = rgb_hue_sat_deg(r, g, b)
        if 76.0 <= hue <= 164.0 and sat > 0.28:
            return True
    return False


def remove_chroma_key(src: Image.Image) -> Tuple[Image.Image, Tuple[int, int, int]]:
    """Remove chroma-green background with BFS, interior gap fill, alpha feathering, and despill."""
    rgb = src.convert("RGB")
    w, h = rgb.size
    bg = detect_corner_bg(rgb)
    raw = bytearray(rgb.tobytes())
    n = w * h

    # bg_mask: 1 = removed background, 0 = foreground
    bg_mask = bytearray(n)

    def idx_rgb(i: int) -> Tuple[int, int, int]:
        o = i * 3
        return raw[o], raw[o + 1], raw[o + 2]

    # (a) Border-seeded BFS flood-fill
    q: deque[int] = deque()
    for x in range(w):
        for i in (x, (h - 1) * w + x):
            if not bg_mask[i]:
                r, g, b = idx_rgb(i)
                if is_border_green(r, g, b, bg):
                    bg_mask[i] = 1
                    q.append(i)
    for y in range(1, h - 1):
        row = y * w
        for i in (row, row + w - 1):
            if not bg_mask[i]:
                r, g, b = idx_rgb(i)
                if is_border_green(r, g, b, bg):
                    bg_mask[i] = 1
                    q.append(i)

    while q:
        cur = q.popleft()
        x = cur % w
        y = cur // w
        if x > 0:
            ni = cur - 1
            if not bg_mask[ni] and is_border_green(*idx_rgb(ni), bg):
                bg_mask[ni] = 1
                q.append(ni)
        if x + 1 < w:
            ni = cur + 1
            if not bg_mask[ni] and is_border_green(*idx_rgb(ni), bg):
                bg_mask[ni] = 1
                q.append(ni)
        if y > 0:
            ni = cur - w
            if not bg_mask[ni] and is_border_green(*idx_rgb(ni), bg):
                bg_mask[ni] = 1
                q.append(ni)
        if y + 1 < h:
            ni = cur + w
            if not bg_mask[ni] and is_border_green(*idx_rgb(ni), bg):
                bg_mask[ni] = 1
                q.append(ni)

    # (b) Interior enclosed chroma-green gap removal (seed strictly, expand slightly into soft edges)
    iq: deque[int] = deque()
    for i in range(n):
        if not bg_mask[i]:
            if is_interior_green(*idx_rgb(i)):
                bg_mask[i] = 1
                iq.append(i)

    while iq:
        cur = iq.popleft()
        x = cur % w
        y = cur // w
        if x > 0:
            ni = cur - 1
            if not bg_mask[ni] and is_soft_interior_green(*idx_rgb(ni)):
                bg_mask[ni] = 1
                iq.append(ni)
        if x + 1 < w:
            ni = cur + 1
            if not bg_mask[ni] and is_soft_interior_green(*idx_rgb(ni)):
                bg_mask[ni] = 1
                iq.append(ni)
        if y > 0:
            ni = cur - w
            if not bg_mask[ni] and is_soft_interior_green(*idx_rgb(ni)):
                bg_mask[ni] = 1
                iq.append(ni)
        if y + 1 < h:
            ni = cur + w
            if not bg_mask[ni] and is_soft_interior_green(*idx_rgb(ni)):
                bg_mask[ni] = 1
                iq.append(ni)

    # Remove tiny isolated 1-4px speckles of pure bg residual trapped right beside gaps
    for _ in range(2):
        to_remove: List[int] = []
        for y in range(1, h - 1):
            row = y * w
            for x in range(1, w - 1):
                i = row + x
                if bg_mask[i]:
                    continue
                nb_bg = (
                    bg_mask[i - 1]
                    + bg_mask[i + 1]
                    + bg_mask[i - w]
                    + bg_mask[i + w]
                )
                if nb_bg >= 2:
                    r, g, b = idx_rgb(i)
                    hue, sat = rgb_hue_sat_deg(r, g, b)
                    if 72.0 <= hue <= 168.0 and (g - max(r, b)) > 22 and sat > 0.18:
                        to_remove.append(i)
        for i in to_remove:
            bg_mask[i] = 1

    # Compute distance (1..4) from transparency for foreground pixels
    MAX_DIST = 4
    dist = bytearray([255] * n)
    dq: deque[int] = deque()
    for i in range(n):
        if bg_mask[i]:
            dist[i] = 0
            dq.append(i)

    while dq:
        cur = dq.popleft()
        cd = dist[cur]
        if cd >= MAX_DIST:
            continue
        nd = cd + 1
        x = cur % w
        y = cur // w
        if x > 0:
            ni = cur - 1
            if dist[ni] > nd:
                dist[ni] = nd
                dq.append(ni)
        if x + 1 < w:
            ni = cur + 1
            if dist[ni] > nd:
                dist[ni] = nd
                dq.append(ni)
        if y > 0:
            ni = cur - w
            if dist[ni] > nd:
                dist[ni] = nd
                dq.append(ni)
        if y + 1 < h:
            ni = cur + w
            if dist[ni] > nd:
                dist[ni] = nd
                dq.append(ni)

    # (c) Edge green-spill suppression (despill) + smooth edge alpha attenuation
    out = bytearray(n * 4)
    bg_g = max(180, bg[1])
    for i in range(n):
        o4 = i * 4
        if bg_mask[i]:
            out[o4] = 0
            out[o4 + 1] = 0
            out[o4 + 2] = 0
            out[o4 + 3] = 0
            continue

        r, g, b = idx_rgb(i)
        a = 255
        d = dist[i]

        if d <= 3:
            max_rb = max(r, b)
            excess = g - max_rb
            cap = int((r + b) * 0.54) + 6
            hue, sat = rgb_hue_sat_deg(r, g, b)
            is_greenish = 62.0 <= hue <= 178.0 and excess > 0

            # Smooth alpha feather for green-blended edge pixels (avoids bright gray halos)
            if d == 1 and is_greenish and excess > 6:
                ref_g = (r + b) * 0.5
                green_mix = (g - ref_g) / max(40.0, bg_g - ref_g)
                # Stronger reduction for visibly green fringe pixels
                frac = min(1.0, max(0.0, green_mix * 1.65))
                if excess > 28:
                    frac = max(frac, min(1.0, (excess - 14.0) / 52.0))
                a = int(round(255 * max(0.0, 1.0 - frac)))
            elif d == 2 and is_greenish and excess > 16:
                frac = min(0.75, (excess - 14.0) / 80.0)
                a = int(round(255 * (1.0 - frac)))

            # Proportional despill within 3px of transparency
            cap_local = int((r + b) * 0.52) + 2 if d == 1 else cap
            if g > cap_local and (is_greenish or excess > 4):
                weight = {1: 1.0, 2: 0.90, 3: 0.60}[d]
                g_new = int(round(g * (1.0 - weight) + cap_local * weight))
                drop = g - g_new
                if d == 1 and drop > 14 and max_rb < 170:
                    scale = max(0.45, 1.0 - drop / 240.0)
                    r = int(round(r * scale))
                    b = int(round(b * scale))
                g = g_new

            if a < 10:
                out[o4] = 0
                out[o4 + 1] = 0
                out[o4 + 2] = 0
                out[o4 + 3] = 0
                continue

        out[o4] = r
        out[o4 + 1] = g
        out[o4 + 2] = b
        out[o4 + 3] = a

    return Image.frombytes("RGBA", (w, h), bytes(out)), bg


def alpha_bbox(im: Image.Image, thresh: int = 16) -> Tuple[int, int, int, int]:
    """Return bounding box of pixels with alpha >= thresh."""
    w, h = im.size
    a = im.getchannel("A").point(lambda v: 255 if v >= thresh else 0)
    bb = a.getbbox()
    if bb is None:
        return (0, 0, w, h)
    return bb


def bleed_rgb_into_transparent(rgba: Image.Image, iters: int = 4) -> Image.Image:
    """Propagate nearby foreground RGB into transparent pixels to avoid resize halo ringing."""
    w, h = rgba.size
    buf = bytearray(rgba.tobytes())
    valid = bytearray(w * h)
    for i in range(w * h):
        if buf[i * 4 + 3] > 0:
            valid[i] = 1

    for _ in range(iters):
        updates: List[Tuple[int, int, int, int]] = []
        for y in range(h):
            row = y * w
            for x in range(w):
                i = row + x
                if valid[i]:
                    continue
                rs = gs = bs = cnt = 0
                if x > 0 and valid[i - 1]:
                    o = (i - 1) * 4; rs += buf[o]; gs += buf[o + 1]; bs += buf[o + 2]; cnt += 1
                if x + 1 < w and valid[i + 1]:
                    o = (i + 1) * 4; rs += buf[o]; gs += buf[o + 1]; bs += buf[o + 2]; cnt += 1
                if y > 0 and valid[i - w]:
                    o = (i - w) * 4; rs += buf[o]; gs += buf[o + 1]; bs += buf[o + 2]; cnt += 1
                if y + 1 < h and valid[i + w]:
                    o = (i + w) * 4; rs += buf[o]; gs += buf[o + 1]; bs += buf[o + 2]; cnt += 1
                if cnt:
                    updates.append((i, rs // cnt, gs // cnt, bs // cnt))
        if not updates:
            break
        for i, r, g, b in updates:
            o = i * 4
            buf[o] = r
            buf[o + 1] = g
            buf[o + 2] = b
            valid[i] = 1

    return Image.frombytes("RGBA", (w, h), bytes(buf))


def post_resize_despill(rgba: Image.Image) -> Image.Image:
    """Suppress any greenish tint introduced on semi-transparent antialiased edge pixels."""
    w, h = rgba.size
    buf = bytearray(rgba.tobytes())
    for i in range(0, len(buf), 4):
        a = buf[i + 3]
        if a == 0:
            buf[i] = 0
            buf[i + 1] = 0
            buf[i + 2] = 0
            continue
        if a < 248:
            r, g, b = buf[i], buf[i + 1], buf[i + 2]
            if g > max(r, b):
                hue, _ = rgb_hue_sat_deg(r, g, b)
                if 62.0 <= hue <= 178.0:
                    cap = int((r + b) * 0.54) + 4
                    if g > cap:
                        buf[i + 1] = cap
    return Image.frombytes("RGBA", (w, h), bytes(buf))


def align_and_fit(
    im: Image.Image,
    union_box: Tuple[int, int, int, int],
    target_w: int = OUT_W,
    target_h: int = OUT_H,
    top_margin: int = 56,
    side_margin: int = 24,
) -> Image.Image:
    """Crop using shared character union bbox and scale bottom-center onto target canvas."""
    x0, y0, x1, y1 = union_box
    crop = im.crop((x0, y0, x1, y1)).convert("RGBA")
    cw, ch = crop.size
    avail_w = target_w - 2 * side_margin
    avail_h = target_h - top_margin
    scale = min(avail_w / max(1, cw), avail_h / max(1, ch))
    nw = max(1, int(round(cw * scale)))
    nh = max(1, int(round(ch * scale)))

    # Bleed foreground RGB outward so RGB Lanczos resampling never rings against black/green
    bled = bleed_rgb_into_transparent(crop, iters=4)
    rgb_resized = bled.convert("RGB").resize((nw, nh), Image.Resampling.LANCZOS)
    a_resized = crop.getchannel("A").resize((nw, nh), Image.Resampling.LANCZOS)
    r_ch, g_ch, b_ch = rgb_resized.split()
    resized = post_resize_despill(Image.merge("RGBA", (r_ch, g_ch, b_ch, a_resized)))

    canvas = Image.new("RGBA", (target_w, target_h), (0, 0, 0, 0))
    px = (target_w - nw) // 2
    py = target_h - nh  # bottom-center aligned
    canvas.alpha_composite(resized, (px, py))
    return canvas


def make_split_bg(w: int, h: int) -> Image.Image:
    """Create 3-band QA background: dark navy | warm ivory | checkerboard."""
    bg = Image.new("RGBA", (w, h), (14, 22, 38, 255))
    draw = ImageDraw.Draw(bg)
    t1 = w // 3
    t2 = (2 * w) // 3
    # Left third: #0E1626
    draw.rectangle([0, 0, t1, h], fill=(14, 22, 38, 255))
    # Middle third: #F8F3E8
    draw.rectangle([t1, 0, t2, h], fill=(248, 243, 232, 255))
    # Right third: subtle checkerboard
    cell = 16
    for y in range(0, h, cell):
        for x in range(t2, w, cell):
            c = (212, 216, 224, 255) if ((x // cell) + (y // cell)) % 2 == 0 else (154, 160, 174, 255)
            draw.rectangle([x, y, min(w, x + cell), min(h, y + cell)], fill=c)
    return bg


def build_qa_sheet(outputs: Dict[str, Image.Image]) -> None:
    """Build contact sheet displaying all available sprites + zoomed edge detail checks."""
    tw, th = 360, 480
    pad = 16
    label_h = 34
    cols = len(EXPRESSIONS)
    rows = len(CHARACTERS)

    zoom_h = 320
    header_h = 46
    sheet_w = pad + cols * (tw + pad)
    sheet_h = header_h + rows * (th + label_h + pad) + zoom_h + pad

    sheet = Image.new("RGBA", (sheet_w, sheet_h), (28, 32, 42, 255))
    draw = ImageDraw.Draw(sheet)
    try:
        font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 18)
        font_sm = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 14)
    except OSError:
        font = ImageFont.load_default()
        font_sm = font

    draw.text(
        (pad, 12),
        "Sprite QA Check | Split BG: Dark Navy (#0E1626) / Warm Ivory (#F8F3E8) / Checkerboard",
        fill=(242, 244, 248, 255),
        font=font,
    )

    for r_idx, ch in enumerate(CHARACTERS):
        for c_idx, expr in enumerate(EXPRESSIONS):
            key = f"{ch}_{expr}"
            x = pad + c_idx * (tw + pad)
            y = header_h + r_idx * (th + label_h + pad)
            tile = make_split_bg(tw, th)
            if key in outputs:
                thumb = outputs[key].resize((tw, th), Image.Resampling.LANCZOS)
                tile.alpha_composite(thumb)
                status = f"{key} (900x1200)"
                tcol = (195, 240, 200, 255)
            else:
                tdraw = ImageDraw.Draw(tile)
                tdraw.rectangle([0, 0, tw, th], fill=(42, 46, 58, 230))
                tdraw.text((tw // 2 - 58, th // 2 - 10), "PENDING", fill=(230, 180, 110, 255), font=font)
                status = f"{key} (MISSING)"
                tcol = (240, 170, 120, 255)
            sheet.alpha_composite(tile, (x, y))
            draw.rectangle([x, y, x + tw, y + th], outline=(90, 98, 118, 255), width=1)
            draw.text((x + 6, y + th + 6), status, fill=tcol, font=font_sm)

    # Bottom row: 1:1 zoomed edge inspection crops for available base sprites (over dark navy & ivory)
    zy = header_h + rows * (th + label_h + pad) + 4
    draw.text((pad, zy), "1:1 Edge / Gap Detail Crops (Navy #0E1626 & Ivory #F8F3E8)", fill=(220, 226, 236, 255), font=font_sm)
    cy = zy + 24
    crop_defs = [
        ("xiayin_normal", (220, 220, 680, 500), (14, 22, 38, 255), "Xiayin hair/face (navy)"),
        ("xiayin_normal", (240, 520, 700, 800), (248, 243, 232, 255), "Xiayin arm/satchel gaps (ivory)"),
        ("ri_normal", (180, 220, 720, 520), (14, 22, 38, 255), "Ri hair/scarf (navy)"),
        ("ri_normal", (140, 520, 760, 840), (248, 243, 232, 255), "Ri hair strands/scarf gaps (ivory)"),
    ]
    cw_box = (sheet_w - pad * (len(crop_defs) + 1)) // len(crop_defs)
    ch_box = zoom_h - 46
    for i, (key, box, bgcol, label) in enumerate(crop_defs):
        bx = pad + i * (cw_box + pad)
        panel = Image.new("RGBA", (cw_box, ch_box), bgcol)
        if key in outputs:
            sub = outputs[key].crop(box)
            scale = min(cw_box / sub.width, ch_box / sub.height)
            sub_r = sub.resize((int(sub.width * scale), int(sub.height * scale)), Image.Resampling.LANCZOS)
            panel.alpha_composite(sub_r, ((cw_box - sub_r.width) // 2, (ch_box - sub_r.height) // 2))
        sheet.alpha_composite(panel, (bx, cy))
        draw.rectangle([bx, cy, bx + cw_box, cy + ch_box], outline=(90, 98, 118, 255), width=1)
        draw.text((bx + 4, cy + ch_box + 4), label, fill=(210, 216, 228, 255), font=font_sm)

    sheet.convert("RGB").save(QA_PATH)
    print(f"Saved QA sheet: {QA_PATH} ({sheet.size[0]}x{sheet.size[1]})")


def audit_green_residual(im: Image.Image, label: str) -> None:
    """Count any remaining strongly greenish opaque/semi-opaque pixels."""
    w, h = im.size
    data = im.tobytes()
    strong = 0
    mild = 0
    for i in range(0, len(data), 4):
        r, g, b, a = data[i], data[i + 1], data[i + 2], data[i + 3]
        if a < 16:
            continue
        excess = g - max(r, b)
        if excess > 30:
            hue, sat = rgb_hue_sat_deg(r, g, b)
            if 75.0 <= hue <= 165.0 and sat > 0.25:
                strong += 1
        elif excess > 16:
            hue, sat = rgb_hue_sat_deg(r, g, b)
            if 75.0 <= hue <= 165.0 and sat > 0.20:
                mild += 1
    print(f"  [audit] {label}: strong_green={strong}, mild_green={mild}")


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    all_outputs: Dict[str, Image.Image] = {}

    for ch in CHARACTERS:
        keyed: Dict[str, Image.Image] = {}
        bboxes: List[Tuple[int, int, int, int]] = []
        for expr in EXPRESSIONS:
            raw_path = RAW_DIR / f"{ch}_{expr}_raw.png"
            if not raw_path.exists():
                continue
            print(f"Processing {raw_path.name}...")
            src = Image.open(raw_path)
            rgba, bg = remove_chroma_key(src)
            print(f"  detected bg={bg}, size={src.size}")
            keyed[expr] = rgba
            bboxes.append(alpha_bbox(rgba))

        if not keyed:
            continue

        # Shared union bounding box for consistent alignment across all expressions
        ux0 = min(b[0] for b in bboxes)
        uy0 = min(b[1] for b in bboxes)
        ux1 = max(b[2] for b in bboxes)
        uy1 = max(b[3] for b in bboxes)
        union_box = (ux0, uy0, ux1, uy1)
        print(f"Character '{ch}' union bbox: {union_box} ({ux1 - ux0}x{uy1 - uy0})")

        for expr, rgba in keyed.items():
            final = align_and_fit(rgba, union_box)
            out_path = OUT_DIR / f"{ch}_{expr}.png"
            final.save(out_path, optimize=True)
            all_outputs[f"{ch}_{expr}"] = final
            audit_green_residual(final, out_path.name)
            print(f"  saved {out_path} ({final.size[0]}x{final.size[1]} {final.mode})")

    build_qa_sheet(all_outputs)


if __name__ == "__main__":
    main()
