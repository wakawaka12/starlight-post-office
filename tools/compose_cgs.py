#!/usr/bin/env python3
"""Cinema-lit Event CG & Title Key Visual compositor for 《夏末的星轨邮局》.

Composites chroma-keyed heroine sprites over stylized Makoto Shinkai backgrounds
with shallow depth-of-field bokeh, directional rim lighting, light shafts,
rain streaks, lantern bokeh, Perseid meteors, petals, and film grading.
"""

from __future__ import annotations

import math
import random
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

from optimize_assets import build_steam_capsules

ROOT = Path(__file__).resolve().parent.parent
BG_DIR = ROOT / "game" / "assets" / "bg"
SPR_DIR = ROOT / "game" / "assets" / "sprites"
CG_DIR = ROOT / "game" / "assets" / "cg"
QA_SHEET = ROOT / "tools" / "raw_art" / "cg_qa_sheet.png"

W, H = 1920, 1080


def load_bg(name: str, blur: float = 0.0, zoom: float = 1.0, center=(0.5, 0.5)) -> np.ndarray:
    im = Image.open(BG_DIR / f"{name}.jpg").convert("RGB")
    if zoom > 1.0:
        cw, ch = int(im.width / zoom), int(im.height / zoom)
        cx, cy = int(im.width * center[0]), int(im.height * center[1])
        x0 = max(0, min(im.width - cw, cx - cw // 2))
        y0 = max(0, min(im.height - ch, cy - ch // 2))
        im = im.crop((x0, y0, x0 + cw, y0 + ch))
    im = ImageOps.fit(im, (W, H), Image.Resampling.LANCZOS, centering=center)
    if blur > 0:
        im = im.filter(ImageFilter.GaussianBlur(blur))
    return np.asarray(im, dtype=np.float32) / 255.0


def grade_bg(bg: np.ndarray, tint=(1.0, 1.0, 1.0), gamma=1.0, sat=1.0, contrast=1.0, exposure=1.0) -> np.ndarray:
    out = np.clip(bg, 0.0, 1.0)
    out = out * np.array(tint, dtype=np.float32).reshape(1, 1, 3)
    out = out * exposure
    out = (out - 0.5) * contrast + 0.5
    out = np.clip(out, 0.0, 1.0) ** gamma
    lum = (0.299 * out[..., 0] + 0.587 * out[..., 1] + 0.114 * out[..., 2])[..., None]
    out = lum + (out - lum) * sat
    return np.clip(out, 0.0, 1.0)


def tint_and_rim_sprite(
    name: str,
    target_h: int,
    ambient_tint=(1.0, 1.0, 1.0),
    ambient_mix=0.22,
    rim_color=(1.0, 0.88, 0.62),
    rim_strength=0.65,
    rim_dir="right",
    flip=False,
) -> tuple[np.ndarray, np.ndarray]:
    im = Image.open(SPR_DIR / f"{name}.png").convert("RGBA")
    if flip:
        im = ImageOps.mirror(im)
    scale = target_h / im.height
    nw, nh = int(im.width * scale), target_h
    im = im.resize((nw, nh), Image.Resampling.LANCZOS)
    arr = np.asarray(im, dtype=np.float32) / 255.0
    rgb = arr[..., :3]
    a = arr[..., 3]

    # Ambient harmony tint
    tint_arr = np.array(ambient_tint, dtype=np.float32).reshape(1, 1, 3)
    rgb = rgb * (1.0 - ambient_mix) + (rgb * tint_arr) * ambient_mix

    # Directional rim light using shifted alpha mask
    shift_px = max(6, int(target_h * 0.011))
    if rim_dir == "right":
        shifted = np.roll(a, -shift_px, axis=1)
        shifted[:, -shift_px:] = 0.0
    elif rim_dir == "left":
        shifted = np.roll(a, shift_px, axis=1)
        shifted[:, :shift_px] = 0.0
    elif rim_dir == "top":
        shifted = np.roll(a, shift_px, axis=0)
        shifted[:shift_px, :] = 0.0
    else:  # both soft aura
        s1 = np.roll(a, -shift_px, axis=1)
        s1[:, -shift_px:] = 0.0
        s2 = np.roll(a, shift_px, axis=1)
        s2[:, :shift_px] = 0.0
        shifted = np.minimum(s1, s2)

    edge = np.clip(a - shifted, 0.0, 1.0)
    edge = cv2.GaussianBlur(edge, (0, 0), sigmaX=max(2.5, target_h * 0.005)) * a
    rim_col = np.array(rim_color, dtype=np.float32).reshape(1, 1, 3)
    rgb = np.clip(rgb + rim_col * (edge[..., None] * rim_strength), 0.0, 1.0)
    return rgb, a


def paste_sprite(canvas: np.ndarray, rgb: np.ndarray, alpha: np.ndarray, cx: int, top_y: int) -> None:
    sh, sw = alpha.shape
    x0 = cx - sw // 2
    y0 = top_y
    sx0 = max(0, -x0)
    sy0 = max(0, -y0)
    dx0 = max(0, x0)
    dy0 = max(0, y0)
    dx1 = min(W, x0 + sw)
    dy1 = min(H, y0 + sh)
    if dx1 <= dx0 or dy1 <= dy0:
        return
    crop_rgb = rgb[sy0:sy0 + (dy1 - dy0), sx0:sx0 + (dx1 - dx0)]
    crop_a = alpha[sy0:sy0 + (dy1 - dy0), sx0:sx0 + (dx1 - dx0)][..., None]
    dst = canvas[dy0:dy1, dx0:dx1]
    canvas[dy0:dy1, dx0:dx1] = crop_rgb * crop_a + dst * (1.0 - crop_a)


def add_glow_orb(canvas: np.ndarray, x: float, y: float, radius: float, color=(1.0, 0.85, 0.55), intensity=0.35) -> None:
    yy, xx = np.ogrid[max(0, int(y - radius * 2.5)):min(H, int(y + radius * 2.5)),
                      max(0, int(x - radius * 2.5)):min(W, int(x + radius * 2.5))]
    dist2 = (xx - x) ** 2 + (yy - y) ** 2
    falloff = np.exp(-dist2 / (2.0 * (radius * 0.65) ** 2)) * intensity
    col = np.array(color, dtype=np.float32).reshape(1, 1, 3)
    region = canvas[yy.min():yy.max() + 1, xx.min():xx.max() + 1]
    canvas[yy.min():yy.max() + 1, xx.min():xx.max() + 1] = 1.0 - (1.0 - region) * (1.0 - np.clip(falloff[..., None] * col, 0, 0.95))


def add_light_rays(canvas: np.ndarray, origin=(0, 0), angle_deg=32, count=5, color=(1.0, 0.90, 0.68), strength=0.14) -> None:
    overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    rad = math.radians(angle_deg)
    rng = random.Random(int(angle_deg * 100 + count))
    for i in range(count):
        spread = (i - count / 2) * 210 + rng.uniform(-40, 40)
        bw = rng.uniform(90, 210)
        ox = origin[0] + spread * 0.45
        oy = origin[1] - 120
        dx = math.cos(rad) * 2600
        dy = math.sin(rad) * 2600
        px = -math.sin(rad) * bw
        py = math.cos(rad) * bw
        alpha = int(255 * strength * rng.uniform(0.55, 1.0))
        c = (int(color[0] * 255), int(color[1] * 255), int(color[2] * 255), alpha)
        d.polygon([(ox, oy), (ox + px * 0.35, oy + py * 0.35), (ox + dx + px, oy + dy + py), (ox + dx, oy + dy)], fill=c)
    overlay = overlay.filter(ImageFilter.GaussianBlur(34))
    ov = np.asarray(overlay, dtype=np.float32) / 255.0
    a = ov[..., 3:4]
    canvas[:] = np.clip(canvas + ov[..., :3] * a, 0.0, 1.0)


def add_bokeh_particles(canvas: np.ndarray, count=42, color=(1.0, 0.92, 0.72), r_range=(6, 44), alpha_range=(0.08, 0.30), seed=42) -> None:
    rng = random.Random(seed)
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    for _ in range(count):
        x = rng.uniform(0, W)
        y = rng.uniform(0, H)
        r = rng.uniform(*r_range)
        a = int(255 * rng.uniform(*alpha_range))
        cr = int(min(255, color[0] * 255 * rng.uniform(0.9, 1.05)))
        cg = int(min(255, color[1] * 255 * rng.uniform(0.9, 1.05)))
        cb = int(min(255, color[2] * 255 * rng.uniform(0.9, 1.05)))
        d.ellipse([x - r, y - r, x + r, y + r], fill=(cr, cg, cb, a))
    ov = ov.filter(ImageFilter.GaussianBlur(6))
    arr = np.asarray(ov, dtype=np.float32) / 255.0
    a = arr[..., 3:4]
    canvas[:] = 1.0 - (1.0 - canvas) * (1.0 - arr[..., :3] * a)


def add_petals_and_letters(canvas: np.ndarray, seed=11, letters=True) -> None:
    rng = random.Random(seed)
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    # Soft drifting white/blush petals
    for _ in range(30):
        x = rng.uniform(60, W - 40)
        y = rng.uniform(40, H - 80)
        ang = rng.uniform(0, math.pi * 2)
        rx = rng.uniform(7, 17)
        ry = rx * rng.uniform(0.45, 0.7)
        pts = []
        for k in range(12):
            th = 2 * math.pi * k / 12
            lx, ly = math.cos(th) * rx, math.sin(th) * ry
            pts.append((x + lx * math.cos(ang) - ly * math.sin(ang), y + lx * math.sin(ang) + ly * math.cos(ang)))
        c = (255, rng.randint(232, 248), rng.randint(228, 245), rng.randint(135, 225))
        d.polygon(pts, fill=c)
    if letters:
        for lx, ly, sz, rot in [(180, 210, 56, -18), (470, 680, 48, 14), (690, 130, 42, -10)]:
            card = Image.new("RGBA", (sz * 2, sz * 2), (0, 0, 0, 0))
            cd = ImageDraw.Draw(card)
            w, h = int(sz * 1.4), int(sz * 0.92)
            x0, y0 = sz - w // 2, sz - h // 2
            cd.rectangle([x0, y0, x0 + w, y0 + h], fill=(248, 241, 226, 225), outline=(196, 168, 128, 230), width=2)
            cd.line([(x0, y0), (sz, y0 + int(h * 0.56)), (x0 + w, y0)], fill=(196, 168, 128, 210), width=2)
            cd.ellipse([sz - 5, y0 + int(h * 0.56) - 5, sz + 5, y0 + int(h * 0.56) + 5], fill=(214, 96, 80, 240))
            rot_card = card.rotate(rot, Image.Resampling.BICUBIC, expand=True)
            ov.alpha_composite(rot_card, (lx, ly))
    ov_arr = np.asarray(ov, dtype=np.float32) / 255.0
    a = ov_arr[..., 3:4]
    canvas[:] = ov_arr[..., :3] * a + canvas * (1.0 - a)


def add_rain_streaks(canvas: np.ndarray, seed=77, count=210) -> None:
    rng = random.Random(seed)
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    for _ in range(count):
        x = rng.uniform(-120, W + 120)
        y = rng.uniform(-150, H)
        length = rng.uniform(90, 260)
        width = rng.choice([1, 1, 2])
        a = rng.randint(45, 130)
        d.line([(x, y), (x - length * 0.24, y + length)], fill=(220, 236, 255, a), width=width)
    ov = ov.filter(ImageFilter.GaussianBlur(0.8))
    arr = np.asarray(ov, dtype=np.float32) / 255.0
    canvas[:] = np.clip(canvas + arr[..., :3] * arr[..., 3:4], 0.0, 1.0)


def add_meteors(canvas: np.ndarray) -> None:
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    specs = [
        (1620, 110, 960, 420, 5, (230, 244, 255)),
        (1240, 40, 740, 270, 3, (210, 232, 255)),
        (690, 95, 220, 310, 4, (235, 245, 255)),
        (1780, 260, 1320, 470, 3, (220, 236, 255)),
        (460, 200, 150, 345, 2, (205, 225, 255)),
    ]
    for x0, y0, x1, y1, w, col in specs:
        steps = 40
        for i in range(steps):
            t0 = i / steps
            t1 = (i + 1) / steps
            sx = x0 + (x1 - x0) * t0
            sy = y0 + (y1 - y0) * t0
            ex = x0 + (x1 - x0) * t1
            ey = y0 + (y1 - y0) * t1
            alpha = int(255 * ((1.0 - t0) ** 1.7))
            lw = max(1, int(w * (1.0 - t0 * 0.75)))
            d.line([(sx, sy), (ex, ey)], fill=(*col, alpha), width=lw)
        d.ellipse([x0 - w * 2, y0 - w * 2, x0 + w * 2, y0 + w * 2], fill=(255, 255, 255, 245))
    glow = ov.filter(ImageFilter.GaussianBlur(8))
    arr = (np.asarray(glow, dtype=np.float32) * 0.75 + np.asarray(ov, dtype=np.float32)) / 255.0
    arr = np.clip(arr, 0.0, 1.0)
    canvas[:] = np.clip(canvas + arr[..., :3] * arr[..., 3:4], 0.0, 1.0)


def apply_vignette_and_bloom(canvas: np.ndarray, vig_strength=0.28, bloom=0.16) -> np.ndarray:
    if bloom > 0:
        bright = np.clip((canvas - 0.68) / 0.32, 0.0, 1.0)
        b_blur = cv2.GaussianBlur(bright, (0, 0), sigmaX=24)
        canvas = np.clip(canvas + b_blur * bloom, 0.0, 1.0)
    yy, xx = np.ogrid[0:H, 0:W]
    nx = (xx - W * 0.5) / (W * 0.5)
    ny = (yy - H * 0.5) / (H * 0.5)
    vig = 1.0 - vig_strength * np.clip((nx * nx + ny * ny) ** 1.25 - 0.25, 0.0, 1.0)
    canvas = canvas * vig[..., None]
    return np.clip(canvas, 0.0, 1.0)


def save_cg(canvas: np.ndarray, name: str) -> Path:
    CG_DIR.mkdir(parents=True, exist_ok=True)
    out = CG_DIR / f"{name}.jpg"
    im = Image.fromarray((np.clip(canvas, 0.0, 1.0) * 255.0).astype(np.uint8), mode="RGB")
    im.save(out, format="JPEG", quality=92, optimize=True)
    print(f"Saved CG {out.name}: {out.stat().st_size // 1024} KB")
    return out


def compose_all() -> list[tuple[str, Path]]:
    results: list[tuple[str, Path]] = []

    # 1. key_visual_title (open left third for editorial logo lockup, BOTH heroines right)
    c = grade_bg(load_bg("bg_post_office_ext_day", blur=1.6, zoom=1.06, center=(0.45, 0.48)),
                 tint=(1.03, 1.00, 0.96), sat=1.12, contrast=1.05, exposure=1.02)
    add_glow_orb(c, 1680, 140, 420, (1.0, 0.94, 0.78), 0.28)
    add_light_rays(c, (1760, 0), 142, 6, (1.0, 0.94, 0.80), 0.16)
    ri_rgb, ri_a = tint_and_rim_sprite("ri_normal", 1180, (0.97, 0.99, 1.06), 0.20, (1.0, 0.92, 0.72), 0.65, "right")
    xy_rgb, xy_a = tint_and_rim_sprite("xiayin_happy", 1150, (1.03, 1.00, 0.95), 0.16, (1.0, 0.92, 0.70), 0.68, "right")
    paste_sprite(c, ri_rgb, ri_a, 1495, 118)
    paste_sprite(c, xy_rgb, xy_a, 1140, 148)
    add_bokeh_particles(c, 36, (1.0, 0.95, 0.82), (8, 34), (0.08, 0.24), seed=10)
    add_petals_and_letters(c, seed=12, letters=True)
    c = apply_vignette_and_bloom(c, 0.22, 0.18)
    results.append(("key_visual_title", save_cg(c, "key_visual_title")))

    # 2. cg_xiayin_bike (golden coastal ride close-up)
    c = grade_bg(load_bg("bg_coastal_road_day", blur=5.5, zoom=1.18, center=(0.52, 0.46)),
                 tint=(1.06, 1.01, 0.92), sat=1.18, contrast=1.08, exposure=1.05)
    add_glow_orb(c, 320, 180, 460, (1.0, 0.92, 0.66), 0.40)
    add_light_rays(c, (240, 60), 28, 7, (1.0, 0.92, 0.68), 0.18)
    xy_rgb, xy_a = tint_and_rim_sprite("xiayin_happy", 1580, (1.06, 0.99, 0.90), 0.22, (1.0, 0.90, 0.56), 0.90, "left")
    paste_sprite(c, xy_rgb, xy_a, 1080, 16)
    add_bokeh_particles(c, 48, (1.0, 0.95, 0.72), (10, 46), (0.10, 0.30), seed=21)
    add_petals_and_letters(c, seed=22, letters=False)
    c = apply_vignette_and_bloom(c, 0.26, 0.22)
    results.append(("cg_xiayin_bike", save_cg(c, "cg_xiayin_bike")))

    # 3. cg_xiayin_rain (cool misty rain eaves + warm amber doorway side-light)
    c = grade_bg(load_bg("bg_post_office_ext_day", blur=6.5, zoom=1.22, center=(0.48, 0.52)),
                 tint=(0.74, 0.84, 1.02), gamma=1.12, sat=0.78, contrast=1.06, exposure=0.80)
    add_glow_orb(c, 1680, 460, 480, (1.0, 0.74, 0.40), 0.42)  # warm doorway lantern glow
    xy_rgb, xy_a = tint_and_rim_sprite("xiayin_shy", 1620, (0.86, 0.91, 1.02), 0.26, (1.0, 0.78, 0.44), 0.85, "right")
    paste_sprite(c, xy_rgb, xy_a, 980, -4)
    add_rain_streaks(c, seed=77, count=240)
    add_bokeh_particles(c, 28, (0.86, 0.93, 1.0), (14, 52), (0.06, 0.16), seed=31)
    c = apply_vignette_and_bloom(c, 0.38, 0.16)
    results.append(("cg_xiayin_rain", save_cg(c, "cg_xiayin_rain")))

    # 4. cg_xiayin_confession (blazing sunset lighthouse climax)
    c = grade_bg(load_bg("bg_seaside_sunset", blur=5.0, zoom=1.16, center=(0.50, 0.48)),
                 tint=(1.10, 0.88, 0.78), sat=1.24, contrast=1.10, exposure=1.02)
    add_glow_orb(c, 960, 420, 520, (1.0, 0.68, 0.42), 0.46)
    add_light_rays(c, (960, 260), 90, 8, (1.0, 0.78, 0.50), 0.16)
    xy_rgb, xy_a = tint_and_rim_sprite("xiayin_shy", 1680, (1.08, 0.88, 0.76), 0.26, (1.0, 0.74, 0.44), 1.0, "both")
    paste_sprite(c, xy_rgb, xy_a, 960, -18)
    add_bokeh_particles(c, 55, (1.0, 0.82, 0.54), (8, 42), (0.12, 0.34), seed=41)
    add_petals_and_letters(c, seed=42, letters=False)
    c = apply_vignette_and_bloom(c, 0.34, 0.25)
    results.append(("cg_xiayin_confession", save_cg(c, "cg_xiayin_confession")))

    # 5. cg_ri_sketch (sunlit afternoon wooden post office window beams)
    c = grade_bg(load_bg("bg_post_office_int_day", blur=4.8, zoom=1.16, center=(0.35, 0.50)),
                 tint=(1.04, 1.00, 0.92), sat=1.08, contrast=1.04, exposure=1.04)
    add_glow_orb(c, 360, 260, 460, (1.0, 0.93, 0.74), 0.36)
    add_light_rays(c, (120, 40), 34, 6, (1.0, 0.93, 0.72), 0.18)
    ri_rgb, ri_a = tint_and_rim_sprite("ri_normal", 1600, (1.04, 1.00, 0.94), 0.20, (1.0, 0.92, 0.72), 0.88, "left")
    paste_sprite(c, ri_rgb, ri_a, 1080, 12)
    add_bokeh_particles(c, 52, (1.0, 0.94, 0.76), (5, 24), (0.12, 0.35), seed=51)
    c = apply_vignette_and_bloom(c, 0.28, 0.20)
    results.append(("cg_ri_sketch", save_cg(c, "cg_ri_sketch")))

    # 6. cg_ri_fireworks (summer harbor festival lanterns & glowing fireworks)
    c = grade_bg(load_bg("bg_harbor_festival_night", blur=4.2, zoom=1.14, center=(0.50, 0.44)),
                 tint=(0.98, 0.96, 1.08), sat=1.22, contrast=1.08, exposure=1.08)
    add_glow_orb(c, 480, 260, 320, (1.0, 0.76, 0.42), 0.34)
    add_glow_orb(c, 1520, 220, 340, (1.0, 0.56, 0.46), 0.30)
    ri_rgb, ri_a = tint_and_rim_sprite("ri_happy", 1620, (0.96, 0.94, 1.06), 0.24, (1.0, 0.76, 0.48), 0.82, "both")
    paste_sprite(c, ri_rgb, ri_a, 960, -8)
    add_bokeh_particles(c, 50, (1.0, 0.78, 0.42), (10, 48), (0.12, 0.34), seed=61)
    add_bokeh_particles(c, 22, (1.0, 0.58, 0.52), (12, 36), (0.10, 0.26), seed=62)
    c = apply_vignette_and_bloom(c, 0.34, 0.22)
    results.append(("cg_ri_fireworks", save_cg(c, "cg_ri_fireworks")))

    # 7. cg_ri_meteors (ethereal Perseid meteor shower climax)
    c = grade_bg(load_bg("bg_observatory_night", blur=3.2, zoom=1.12, center=(0.52, 0.40)),
                 tint=(0.88, 0.94, 1.14), sat=1.18, contrast=1.10, exposure=1.06)
    add_meteors(c)
    add_glow_orb(c, 1460, 180, 360, (0.64, 0.78, 1.0), 0.30)
    ri_rgb, ri_a = tint_and_rim_sprite("ri_shy", 1650, (0.84, 0.90, 1.10), 0.30, (0.76, 0.88, 1.0), 0.96, "top")
    paste_sprite(c, ri_rgb, ri_a, 960, -14)
    add_bokeh_particles(c, 48, (0.80, 0.90, 1.0), (4, 18), (0.14, 0.42), seed=71)
    c = apply_vignette_and_bloom(c, 0.36, 0.22)
    results.append(("cg_ri_meteors", save_cg(c, "cg_ri_meteors")))

    # 8. cg_true_epilogue (warm twilight post office reunion with fireflies)
    c = grade_bg(load_bg("bg_post_office_int_evening", blur=3.5, zoom=1.10, center=(0.50, 0.48)),
                 tint=(1.06, 0.98, 0.88), sat=1.14, contrast=1.06, exposure=1.05)
    add_glow_orb(c, 1520, 460, 420, (1.0, 0.78, 0.42), 0.34)
    add_glow_orb(c, 340, 260, 420, (1.0, 0.70, 0.44), 0.28)
    xy_rgb, xy_a = tint_and_rim_sprite("xiayin_happy", 1280, (1.06, 0.96, 0.86), 0.22, (1.0, 0.80, 0.48), 0.78, "right")
    ri_rgb, ri_a = tint_and_rim_sprite("ri_happy", 1310, (1.04, 0.96, 0.90), 0.22, (1.0, 0.82, 0.52), 0.78, "left")
    paste_sprite(c, xy_rgb, xy_a, 670, 74)
    paste_sprite(c, ri_rgb, ri_a, 1250, 52)
    add_bokeh_particles(c, 60, (1.0, 0.86, 0.52), (5, 22), (0.16, 0.45), seed=81)
    add_petals_and_letters(c, seed=82, letters=False)
    c = apply_vignette_and_bloom(c, 0.30, 0.24)
    results.append(("cg_true_epilogue", save_cg(c, "cg_true_epilogue")))

    # Build 4x2 QA contact sheet
    tw, th = 640, 360
    sheet = Image.new("RGB", (tw * 2 + 48, th * 4 + 140), (14, 22, 38))
    d = ImageDraw.Draw(sheet)
    font = ImageFont.truetype("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", 20, index=2)
    for idx, (name, path) in enumerate(results):
        col, row = idx % 2, idx // 2
        x = 16 + col * (tw + 16)
        y = 32 + row * (th + 30)
        tile = Image.open(path).convert("RGB").resize((tw, th), Image.Resampling.LANCZOS)
        sheet.paste(tile, (x, y))
        d.text((x + 6, y - 24), f"{name}.jpg (1920x1080)", font=font, fill=(248, 243, 232))
    QA_SHEET.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(QA_SHEET, optimize=True)
    print(f"Saved CG QA sheet: {QA_SHEET}")

    return results


if __name__ == "__main__":
    compose_all()
    build_steam_capsules(CG_DIR / "key_visual_title.jpg")
