#!/usr/bin/env python3
"""Interim high-craft 4x-supersampled anime facial expression crafter.

Reads native base sprites:
  game/assets/sprites/{xiayin,ri}_normal.png (900x1200 RGBA)
Writes 8 interim expression variants directly to:
  game/assets/sprites/{xiayin,ri}_{happy,shy,surprised,sad}.png
(Strictly NEVER writes fake *_raw.png files into tools/raw_art/.)

Also generates two QA contact sheets:
  tools/raw_art/faces_qa_check.png    (2 rows x 5 zoomed faces)
  tools/raw_art/sprites_qa_check.png  (2 rows x 5 full-body split-BG check)
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import List, Sequence, Tuple

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path("/home/antigravity/starlight-post-office")
SPRITE_DIR = ROOT / "game" / "assets" / "sprites"
RAW_DIR = ROOT / "tools" / "raw_art"
FACES_QA_PATH = RAW_DIR / "faces_qa_check.png"
SPRITES_QA_PATH = RAW_DIR / "sprites_qa_check.png"

SS = 4  # 4x supersampling for razor-smooth tapered anime curves
CHARACTERS = ["xiayin", "ri"]
EXPRESSIONS = ["normal", "happy", "shy", "surprised", "sad"]


@dataclass(frozen=True)
class EyeSpec:
    cx: float
    cy: float
    rx: float
    ry: float
    outer_x: float
    outer_y: float
    inner_x: float
    inner_y: float
    lower_y: float
    main_hl: Tuple[float, float]


@dataclass(frozen=True)
class FaceSpec:
    name: str
    tilt_deg: float  # negative = left side slightly lower than right side
    face_roi: Tuple[int, int, int, int]  # (x0, y0, x1, y1) for 4x SS overlay
    qa_crop: Tuple[int, int, int, int]  # tight face crop for faces_qa_check
    mouth_erase_box: Tuple[int, int, int, int]
    mouth_cx: float
    mouth_cy: float
    cheek_l: Tuple[float, float]
    cheek_r: Tuple[float, float]
    nose: Tuple[float, float]
    eye_l: EyeSpec
    eye_r: EyeSpec
    brow_l_pts: List[Tuple[float, float]]
    brow_r_pts: List[Tuple[float, float]]
    brow_l_box: Tuple[int, int, int, int]
    brow_r_box: Tuple[int, int, int, int]
    line_rgb: Tuple[int, int, int]
    line_soft_rgb: Tuple[int, int, int]
    blush_rgb: Tuple[int, int, int]
    hatch_rgb: Tuple[int, int, int]
    brow_rgb: Tuple[int, int, int]
    iris_glow_rgb: Tuple[int, int, int]
    mouth_top_rgb: Tuple[int, int, int]
    mouth_mid_rgb: Tuple[int, int, int]
    tongue_rgb: Tuple[int, int, int]
    happy_w: float
    happy_h: float
    shy_w: float
    surp_rx: float
    surp_ry: float
    sad_w: float
    tear_side: str  # which eye gets the poised corner teardrop bead ("left" or "right")
    skin_min_rgb: Tuple[int, int, int]
    skin_rb_gap: int


SPECS = {
    "xiayin": FaceSpec(
        name="xiayin",
        tilt_deg=-2.5,
        face_roi=(290, 155, 585, 355),
        qa_crop=(300, 140, 575, 385),
        mouth_erase_box=(410, 300, 467, 324),
        mouth_cx=437.5,
        mouth_cy=312.0,
        cheek_l=(374.0, 282.0),
        cheek_r=(492.0, 277.0),
        nose=(434.0, 282.0),
        eye_l=EyeSpec(
            cx=384.0, cy=244.0, rx=18.0, ry=19.0,
            outer_x=351.0, outer_y=240.0, inner_x=405.0, inner_y=242.0,
            lower_y=265.0, main_hl=(374.0, 239.0),
        ),
        eye_r=EyeSpec(
            cx=483.0, cy=240.0, rx=18.0, ry=19.0,
            outer_x=515.0, outer_y=236.0, inner_x=462.0, inner_y=239.0,
            lower_y=262.0, main_hl=(475.0, 235.0),
        ),
        brow_l_pts=[(354.0, 206.0), (376.0, 198.0), (398.0, 197.0)],
        brow_r_pts=[(461.0, 195.0), (482.0, 196.0), (503.0, 202.0)],
        brow_l_box=(348, 188, 405, 214),
        brow_r_box=(455, 185, 510, 212),
        line_rgb=(98, 60, 52),
        line_soft_rgb=(150, 102, 86),
        blush_rgb=(246, 118, 114),
        hatch_rgb=(220, 88, 92),
        brow_rgb=(122, 82, 60),
        iris_glow_rgb=(255, 236, 178),
        mouth_top_rgb=(194, 88, 92),
        mouth_mid_rgb=(224, 116, 118),
        tongue_rgb=(248, 166, 160),
        happy_w=34.0,
        happy_h=16.5,
        shy_w=17.0,
        surp_rx=6.8,
        surp_ry=7.6,
        sad_w=24.0,
        tear_side="left",
        skin_min_rgb=(232, 192, 162),
        skin_rb_gap=14,
    ),
    "ri": FaceSpec(
        name="ri",
        tilt_deg=-3.5,
        face_roi=(305, 160, 595, 360),
        qa_crop=(315, 145, 590, 390),
        mouth_erase_box=(427, 302, 476, 323),
        mouth_cx=451.0,
        mouth_cy=312.5,
        cheek_l=(388.0, 286.0),
        cheek_r=(505.0, 280.0),
        nose=(447.0, 284.0),
        eye_l=EyeSpec(
            cx=399.0, cy=248.0, rx=18.5, ry=18.5,
            outer_x=366.0, outer_y=246.0, inner_x=420.0, inner_y=243.0,
            lower_y=269.0, main_hl=(390.0, 243.0),
        ),
        eye_r=EyeSpec(
            cx=498.0, cy=242.0, rx=18.5, ry=18.5,
            outer_x=527.0, outer_y=235.0, inner_x=477.0, inner_y=239.0,
            lower_y=263.0, main_hl=(489.0, 237.0),
        ),
        brow_l_pts=[(365.0, 211.0), (387.0, 203.0), (409.0, 201.0)],
        brow_r_pts=[(471.0, 198.0), (492.0, 199.0), (513.0, 205.0)],
        brow_l_box=(358, 192, 415, 220),
        brow_r_box=(466, 189, 520, 214),
        line_rgb=(102, 68, 70),
        line_soft_rgb=(156, 118, 114),
        blush_rgb=(246, 128, 142),
        hatch_rgb=(218, 96, 118),
        brow_rgb=(78, 74, 102),
        iris_glow_rgb=(220, 234, 255),
        mouth_top_rgb=(196, 98, 114),
        mouth_mid_rgb=(226, 130, 142),
        tongue_rgb=(248, 178, 184),
        happy_w=27.0,
        happy_h=12.5,
        shy_w=14.5,
        surp_rx=5.4,
        surp_ry=6.2,
        sad_w=20.0,
        tear_side="right",
        skin_min_rgb=(232, 206, 182),
        skin_rb_gap=10,
    ),
}


def rot_pt(px: float, py: float, cx: float, cy: float, deg: float) -> Tuple[float, float]:
    rad = math.radians(deg)
    ca, sa = math.cos(rad), math.sin(rad)
    dx, dy = px - cx, py - cy
    return cx + dx * ca - dy * sa, cy + dx * sa + dy * ca


def eval_quad_bezier(
    p0: Tuple[float, float],
    p1: Tuple[float, float],
    p2: Tuple[float, float],
    n: int = 40,
) -> List[Tuple[float, float]]:
    pts = []
    for i in range(n + 1):
        t = i / n
        mt = 1.0 - t
        x = mt * mt * p0[0] + 2 * mt * t * p1[0] + t * t * p2[0]
        y = mt * mt * p0[1] + 2 * mt * t * p1[1] + t * t * p2[1]
        pts.append((x, y))
    return pts


def eval_cubic_bezier(
    p0: Tuple[float, float],
    p1: Tuple[float, float],
    p2: Tuple[float, float],
    p3: Tuple[float, float],
    n: int = 48,
) -> List[Tuple[float, float]]:
    pts = []
    for i in range(n + 1):
        t = i / n
        mt = 1.0 - t
        x = mt**3 * p0[0] + 3 * mt**2 * t * p1[0] + 3 * mt * t**2 * p2[0] + t**3 * p3[0]
        y = mt**3 * p0[1] + 3 * mt**2 * t * p1[1] + 3 * mt * t**2 * p2[1] + t**3 * p3[1]
        pts.append((x, y))
    return pts


def draw_tapered_stroke(
    canvas: np.ndarray,
    pts_ss: Sequence[Tuple[float, float]],
    rgb: Tuple[int, int, int],
    max_width: float,
    alpha: float = 1.0,
    min_width: float = 0.3,
    taper_pow: float = 0.65,
) -> None:
    """Draw a smooth G-pen tapered stroke onto an RGBA float32 (0..255) canvas."""
    layer = np.zeros(canvas.shape[:2], dtype=np.float32)
    n = len(pts_ss)
    if n < 2:
        return
    for i in range(n - 1):
        t = (i + 0.5) / (n - 1)
        w = min_width + (max_width - min_width) * (math.sin(math.pi * t) ** taper_pow)
        rad = max(0.5, w * 0.5)
        x0, y0 = pts_ss[i]
        x1, y1 = pts_ss[i + 1]
        steps = max(1, int(math.hypot(x1 - x0, y1 - y0) / max(0.6, rad * 0.35)))
        for s in range(steps + 1):
            u = s / steps
            px = x0 + (x1 - x0) * u
            py = y0 + (y1 - y0) * u
            cv2.circle(layer, (int(round(px)), int(round(py))), max(1, int(round(rad))), 1.0, -1, cv2.LINE_AA)
    # Soft feather slightly for silky anti-aliasing
    layer = cv2.GaussianBlur(layer, (0, 0), 0.7)
    composite_mask(canvas, layer * alpha, rgb)


def composite_mask(canvas: np.ndarray, mask: np.ndarray, rgb: Tuple[int, int, int]) -> None:
    """Alpha-composite a float32 mask (0..1) of solid RGB onto an RGBA float32 canvas (0..255)."""
    a = np.clip(mask, 0.0, 1.0)[..., None]
    src = np.array(rgb, dtype=np.float32)[None, None, :]
    dst_rgb = canvas[..., :3]
    dst_a = canvas[..., 3:4] / 255.0
    out_a = a + dst_a * (1.0 - a)
    safe_a = np.where(out_a > 1e-5, out_a, 1.0)
    out_rgb = (src * a + dst_rgb * dst_a * (1.0 - a)) / safe_a
    canvas[..., :3] = np.where(out_a > 1e-5, out_rgb, 0.0)
    canvas[..., 3:4] = np.clip(out_a * 255.0, 0.0, 255.0)


def composite_rgba_layer(canvas: np.ndarray, src_rgba: np.ndarray) -> None:
    """Standard Porter-Duff over composite of float32 RGBA (0..255) images."""
    sa = src_rgba[..., 3:4] / 255.0
    da = canvas[..., 3:4] / 255.0
    oa = sa + da * (1.0 - sa)
    safe = np.where(oa > 1e-5, oa, 1.0)
    canvas[..., :3] = np.where(oa > 1e-5, (src_rgba[..., :3] * sa + canvas[..., :3] * da * (1.0 - sa)) / safe, 0.0)
    canvas[..., 3:4] = np.clip(oa * 255.0, 0.0, 255.0)


def erase_mouth_smooth(img_rgb: np.ndarray, box: Tuple[int, int, int, int]) -> np.ndarray:
    """Erase the neutral mouth using a 2D quadratic polynomial fit to clean surrounding skin."""
    out = img_rgb.copy().astype(np.float32)
    x0, y0, x1, y1 = box
    patch = out[y0:y1, x0:x1]
    h, w = patch.shape[:2]

    luma = 0.299 * patch[..., 0] + 0.587 * patch[..., 1] + 0.114 * patch[..., 2]
    skin_ref = float(np.percentile(luma, 78))
    # Neutral mouth ink pixels + faint antialiasing halo
    ink = (luma < skin_ref - 10.0).astype(np.uint8)
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    dilated = cv2.dilate(ink, kernel, iterations=1)
    # Only fit to clean skin ring outside the dilated mouth
    clean = dilated == 0

    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    xn = (xx - w * 0.5) / max(1.0, w * 0.5)
    yn = (yy - h * 0.5) / max(1.0, h * 0.5)

    # Basis: 1, x, y, x^2, xy, y^2
    def basis(xv: np.ndarray, yv: np.ndarray) -> np.ndarray:
        return np.stack([np.ones_like(xv), xv, yv, xv * xv, xv * yv, yv * yv], axis=-1)

    A = basis(xn[clean], yn[clean])
    grid_A = basis(xn.ravel(), yn.ravel())
    fitted = np.empty_like(patch)
    for c in range(3):
        coef, *_ = np.linalg.lstsq(A, patch[..., c][clean], rcond=None)
        fitted[..., c] = np.clip(grid_A @ coef, 0.0, 255.0).reshape(h, w)

    # Feather the replacement smoothly across the dilated mouth mask
    blend = cv2.GaussianBlur(dilated.astype(np.float32), (0, 0), 1.4)[..., None]
    out[y0:y1, x0:x1] = fitted * blend + patch * (1.0 - blend)
    return out


def compute_skin_mask(rgb: np.ndarray, spec: FaceSpec) -> np.ndarray:
    """Return soft float32 mask (0..1) of visible skin pixels (keeps bangs cleanly in front!)."""
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    rmin, gmin, bmin = spec.skin_min_rgb
    is_skin = (
        (r >= rmin)
        & (g >= gmin)
        & (b >= bmin)
        & (r >= g + 2.0)
        & (r >= b + spec.skin_rb_gap)
    )
    # Include delicate peach anti-alias edge only faintly
    mask = cv2.GaussianBlur(is_skin.astype(np.float32), (0, 0), 0.7)
    return np.clip(mask, 0.0, 1.0)


def fade_visible_brow_segments(img_rgb: np.ndarray, box: Tuple[int, int, int, int], spec: FaceSpec) -> np.ndarray:
    """Gently erase ONLY thin dark brow strokes bounded vertically by pure skin (preserves bangs!)."""
    out = img_rgb.copy()
    x0, y0, x1, y1 = box
    patch = out[y0:y1, x0:x1]
    h, w = patch.shape[:2]
    skin_bin = compute_skin_mask(patch, spec) > 0.65

    # Brow candidate: pixel not skin, moderately warm/dark, WITH skin both above and below within 6px
    cand = np.zeros((h, w), dtype=np.uint8)
    for y in range(2, h - 2):
        for x in range(1, w - 1):
            if skin_bin[y, x]:
                continue
            r, g, b = patch[y, x]
            luma = 0.299 * r + 0.587 * g + 0.114 * b
            if luma < 75.0 or luma > 235.0:
                continue
            has_above = np.any(skin_bin[max(0, y - 6):y, x])
            has_below = np.any(skin_bin[y + 1:min(h, y + 7), x])
            # Also confirm not a thick vertical hair strand: bangs are usually dark + vertically continuous
            if has_above and has_below:
                cand[y, x] = 255

    if cand.sum() == 0:
        return out
    # Dilate 1px and inpaint strictly from clean skin neighborhood
    dil = cv2.dilate(cand, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)), iterations=1)
    # Replace using smooth skin-only median/Gaussian normalization
    weights = skin_bin.astype(np.float32)
    num = np.zeros_like(patch, dtype=np.float32)
    for c in range(3):
        num[..., c] = cv2.GaussianBlur(patch[..., c] * weights, (0, 0), 3.0)
    den = cv2.GaussianBlur(weights, (0, 0), 3.0)[..., None]
    fill = np.where(den > 1e-4, num / np.maximum(den, 1e-4), patch)
    alpha = cv2.GaussianBlur((dil > 0).astype(np.float32), (0, 0), 0.9)[..., None]
    out[y0:y1, x0:x1] = fill * alpha + patch * (1.0 - alpha)
    return out


def add_soft_ellipse_blush(
    canvas: np.ndarray,
    rx0: int,
    ry0: int,
    cx: float,
    cy: float,
    rad_x: float,
    rad_y: float,
    deg: float,
    rgb: Tuple[int, int, int],
    strength: float,
) -> None:
    h, w = canvas.shape[:2]
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    px = (cx - rx0) * SS
    py = (cy - ry0) * SS
    ax = rad_x * SS
    ay = rad_y * SS
    rad = math.radians(deg)
    ca, sa = math.cos(rad), math.sin(rad)
    dx = xx - px
    dy = yy - py
    u = (dx * ca + dy * sa) / max(1.0, ax)
    v = (-dx * sa + dy * ca) / max(1.0, ay)
    d2 = u * u + v * v
    mask = np.exp(-d2 * 2.15) * (d2 < 3.5)
    composite_mask(canvas, mask * strength, rgb)


def add_blush_hatches(
    canvas: np.ndarray,
    rx0: int,
    ry0: int,
    cx: float,
    cy: float,
    tilt_deg: float,
    rgb: Tuple[int, int, int],
    count: int = 5,
    spacing: float = 5.4,
    length: float = 10.5,
    alpha: float = 0.42,
) -> None:
    half = (count - 1) * 0.5
    for i in range(count):
        ox = (i - half) * spacing
        ln = length * (1.0 - 0.14 * abs(i - half))
        # Subtle anime slant /// matching head tilt
        dx_bot, dy_bot = -1.9, ln * 0.5
        dx_top, dy_top = 1.9, -ln * 0.5
        p0 = rot_pt(cx + ox + dx_top, cy + dy_top, cx, cy, tilt_deg)
        p2 = rot_pt(cx + ox + dx_bot, cy + dy_bot, cx, cy, tilt_deg)
        p1 = ((p0[0] + p2[0]) * 0.5 + 0.3, (p0[1] + p2[1]) * 0.5)
        pts = [((x - rx0) * SS, (y - ry0) * SS) for x, y in eval_quad_bezier(p0, p1, p2, 16)]
        draw_tapered_stroke(canvas, pts, rgb, max_width=1.45 * SS, alpha=alpha, min_width=0.25 * SS, taper_pow=0.9)


def draw_sparkle_star(
    canvas: np.ndarray,
    x_ss: float,
    y_ss: float,
    r_ss: float,
    rgb: Tuple[int, int, int] = (255, 255, 255),
    alpha: float = 0.95,
) -> None:
    """Draw a delicate 4-point anime glint star."""
    layer = np.zeros(canvas.shape[:2], dtype=np.float32)
    pts = []
    inner = r_ss * 0.24
    for i in range(8):
        ang = i * (math.pi / 4.0)
        rad = r_ss if i % 2 == 0 else inner
        pts.append([int(round(x_ss + math.cos(ang) * rad)), int(round(y_ss + math.sin(ang) * rad))])
    cv2.fillPoly(layer, [np.array(pts, dtype=np.int32)], 1.0, cv2.LINE_AA)
    cv2.circle(layer, (int(round(x_ss)), int(round(y_ss))), max(1, int(round(r_ss * 0.36))), 1.0, -1, cv2.LINE_AA)
    layer = cv2.GaussianBlur(layer, (0, 0), 0.9)
    composite_mask(canvas, layer * alpha, rgb)


def add_happy_eyes(canvas: np.ndarray, rx0: int, ry0: int, spec: FaceSpec) -> None:
    for eye in (spec.eye_l, spec.eye_r):
        # Soft luminous golden/starlight crescent glow at lower iris
        h, w = canvas.shape[:2]
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        cx = (eye.cx - rx0) * SS
        cy = (eye.cy + 11.5 - ry0) * SS
        dx = (xx - cx) / (11.5 * SS)
        dy = (yy - cy) / (4.4 * SS)
        glow = np.exp(-(dx * dx + dy * dy) * 2.2) * (dy > -0.6)
        composite_mask(canvas, glow * 0.40, spec.iris_glow_rgb)

        # Crisp sparkling upper-right catchlight star (spaced cleanly from native highlight)
        draw_sparkle_star(
            canvas,
            (eye.cx + 10.5 - rx0) * SS,
            (eye.cy - 4.0 - ry0) * SS,
            4.2 * SS,
            (255, 255, 255),
            0.92,
        )
        # Subtle boost on main highlight glint
        draw_sparkle_star(
            canvas,
            (eye.main_hl[0] - rx0) * SS,
            (eye.main_hl[1] - ry0) * SS,
            3.6 * SS,
            (255, 255, 255),
            0.65,
        )
        # Tiny lower-inner white sparkle dot
        dot = np.zeros(canvas.shape[:2], dtype=np.float32)
        cv2.circle(
            dot,
            (int(round((eye.cx - 8.0 - rx0) * SS)), int(round((eye.cy + 10.5 - ry0) * SS))),
            int(round(1.9 * SS)),
            1.0,
            -1,
            cv2.LINE_AA,
        )
        composite_mask(canvas, cv2.GaussianBlur(dot, (0, 0), 0.7) * 0.85, (255, 255, 255))


def add_surprised_eyes(canvas: np.ndarray, rx0: int, ry0: int, spec: FaceSpec) -> None:
    for eye in (spec.eye_l, spec.eye_r):
        # Bright crisp enlarged primary specular highlight
        hl = np.zeros(canvas.shape[:2], dtype=np.float32)
        cv2.ellipse(
            hl,
            (int(round((eye.main_hl[0] - rx0) * SS)), int(round((eye.main_hl[1] - ry0) * SS))),
            (int(round(4.0 * SS)), int(round(4.6 * SS))),
            -15,
            0,
            360,
            1.0,
            -1,
            cv2.LINE_AA,
        )
        composite_mask(canvas, cv2.GaussianBlur(hl, (0, 0), 0.75) * 0.94, (255, 255, 255))
        # Crisp spaced upper-right pinpoint sparkle
        draw_sparkle_star(
            canvas,
            (eye.cx + 10.8 - rx0) * SS,
            (eye.cy - 4.2 - ry0) * SS,
            3.9 * SS,
            (255, 255, 255),
            0.94,
        )
        # Twin crisp lower pinpoint sparkles for wide-eyed anime astonishment
        for ox, oy, r in [(-8.2, 10.2, 2.0), (5.8, 11.4, 1.6)]:
            dot = np.zeros(canvas.shape[:2], dtype=np.float32)
            cv2.circle(
                dot,
                (int(round((eye.cx + ox - rx0) * SS)), int(round((eye.cy + oy - ry0) * SS))),
                max(1, int(round(r * SS))),
                1.0,
                -1,
                cv2.LINE_AA,
            )
            composite_mask(canvas, cv2.GaussianBlur(dot, (0, 0), 0.6) * 0.90, (255, 255, 255))


def add_sad_tears(canvas: np.ndarray, rx0: int, ry0: int, spec: FaceSpec) -> None:
    for side, eye in (("left", spec.eye_l), ("right", spec.eye_r)):
        # Cool misty watery lower-iris gloss sheen
        h, w = canvas.shape[:2]
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        cx = (eye.cx - rx0) * SS
        cy = (eye.cy + 11.5 - ry0) * SS
        dx = (xx - cx) / (12.5 * SS)
        dy = (yy - cy) / (5.2 * SS)
        mist = np.exp(-(dx * dx + dy * dy) * 2.0)
        composite_mask(canvas, mist * 0.36, (226, 238, 255))

        # Glistening translucent tear meniscus curved snugly along the natural lower lashline
        y_center = eye.lower_y - 0.5
        p0 = (eye.cx - 12.8, y_center - 5.2)
        p1 = (eye.cx, y_center + 2.6)
        p2 = (eye.cx + 12.4, y_center - 5.4)
        pts = eval_quad_bezier(p0, p1, p2, 34)
        pts_ss = [((x - rx0) * SS, (y - ry0) * SS) for x, y in pts]

        # Pale sky-blue refracted tear ribbon (translucent & delicate)
        draw_tapered_stroke(canvas, pts_ss, (202, 226, 250), max_width=3.3 * SS, alpha=0.54, min_width=0.5 * SS)
        # Subtle delicate edge shadow beneath meniscus
        pts_sh = [((x - rx0) * SS, (y + 1.2 - ry0) * SS) for x, y in pts]
        draw_tapered_stroke(canvas, pts_sh, (132, 152, 186), max_width=1.1 * SS, alpha=0.30, min_width=0.15 * SS)
        # Crisp pure-white glossy top shimmer line
        pts_hi = [((x - rx0) * SS, (y - 0.6 - ry0) * SS) for x, y in pts]
        draw_tapered_stroke(canvas, pts_hi, (255, 255, 255), max_width=1.8 * SS, alpha=0.88, min_width=0.25 * SS)

        # Tiny bright specular gleam bead along the wet rim
        bx = (eye.cx + (5.2 if side == "left" else -5.2) - rx0) * SS
        by = (y_center - 1.2 - ry0) * SS
        draw_sparkle_star(canvas, bx, by, 2.7 * SS, (255, 255, 255), 0.90)

        # Poised delicate teardrop bead clinging organically at the outer-lower lid corner
        if side == spec.tear_side:
            tx = (eye.outer_x + (18.5 if side == "left" else -16.5) - rx0) * SS
            ty = (eye.lower_y + 1.6 - ry0) * SS
            drop_mask = np.zeros(canvas.shape[:2], dtype=np.float32)
            contour = []
            for i in range(40):
                t = i / 40.0 * 2.0 * math.pi
                rx = 2.6 * SS * math.sin(t) * (1.0 - 0.36 * math.cos(t))
                ry = 4.2 * SS * (-math.cos(t))
                contour.append([int(round(tx + rx)), int(round(ty + ry))])
            cv2.fillPoly(drop_mask, [np.array(contour, dtype=np.int32)], 1.0, cv2.LINE_AA)
            rim_mask = np.zeros(canvas.shape[:2], dtype=np.float32)
            cv2.polylines(rim_mask, [np.array(contour, dtype=np.int32)], True, 1.0, max(1, int(round(0.75 * SS))), cv2.LINE_AA)
            sh = np.zeros(canvas.shape[:2], dtype=np.float32)
            cv2.ellipse(sh, (int(round(tx)), int(round(ty + 4.1 * SS))), (int(round(2.3 * SS)), int(round(1.3 * SS))), 0, 0, 360, 1.0, -1, cv2.LINE_AA)
            composite_mask(canvas, cv2.GaussianBlur(sh, (0, 0), 2.2) * 0.20, (148, 134, 152))
            composite_mask(canvas, cv2.GaussianBlur(drop_mask, (0, 0), 0.8) * 0.56, (228, 242, 255))
            composite_mask(canvas, cv2.GaussianBlur(rim_mask, (0, 0), 0.8) * 0.36, (124, 150, 192))
            hi = np.zeros(canvas.shape[:2], dtype=np.float32)
            cv2.ellipse(hi, (int(round(tx - 0.9 * SS)), int(round(ty + 1.2 * SS))), (int(round(1.0 * SS)), int(round(1.5 * SS))), 18, 0, 360, 1.0, -1, cv2.LINE_AA)
            composite_mask(canvas, cv2.GaussianBlur(hi, (0, 0), 0.6) * 0.96, (255, 255, 255))


def draw_happy_mouth(canvas: np.ndarray, rx0: int, ry0: int, spec: FaceSpec) -> None:
    cx, cy = spec.mouth_cx, spec.mouth_cy
    hw = spec.happy_w * 0.5
    hh = spec.happy_h

    # Upper lip curve (gentle cheerful smile arch)
    p_l = rot_pt(cx - hw, cy - 2.6, cx, cy, spec.tilt_deg)
    p_r = rot_pt(cx + hw, cy - 2.6, cx, cy, spec.tilt_deg)
    p_um = rot_pt(cx, cy - 0.4, cx, cy, spec.tilt_deg)
    upper = eval_quad_bezier(p_l, p_um, p_r, 36)

    # Lower lip curve (deep joyful rounded 'D' arc)
    p_bl = rot_pt(cx - hw * 0.62, cy + hh * 0.94, cx, cy, spec.tilt_deg)
    p_br = rot_pt(cx + hw * 0.62, cy + hh * 0.94, cx, cy, spec.tilt_deg)
    lower = eval_cubic_bezier(p_r, p_br, p_bl, p_l, 42)

    poly = np.array([[(x - rx0) * SS, (y - ry0) * SS] for x, y in (upper + lower[1:])], dtype=np.int32)
    interior = np.zeros(canvas.shape[:2], dtype=np.float32)
    cv2.fillPoly(interior, [poly], 1.0, cv2.LINE_AA)

    # Vertical gradient inside mouth: deeper berry-rose at top, warm coral-pink below
    ys = np.arange(canvas.shape[0], dtype=np.float32)[:, None]
    y_top = (cy - 2.5 - ry0) * SS
    y_bot = (cy + hh * 0.78 - ry0) * SS
    t = np.clip((ys - y_top) / max(1.0, y_bot - y_top), 0.0, 1.0)
    layer = np.zeros_like(canvas)
    for c in range(3):
        layer[..., c] = spec.mouth_top_rgb[c] * (1.0 - t) + spec.mouth_mid_rgb[c] * t
    layer[..., 3] = interior * 255.0
    composite_rgba_layer(canvas, layer)

    # Sweet rounded pink tongue mound at bottom interior
    t_cx, t_cy = rot_pt(cx, cy + hh * 0.76, cx, cy, spec.tilt_deg)
    tongue = np.zeros(canvas.shape[:2], dtype=np.float32)
    cv2.ellipse(
        tongue,
        (int(round((t_cx - rx0) * SS)), int(round((t_cy - ry0) * SS))),
        (int(round(hw * 0.62 * SS)), int(round(hh * 0.42 * SS))),
        spec.tilt_deg,
        0,
        360,
        1.0,
        -1,
        cv2.LINE_AA,
    )
    tongue *= interior
    composite_mask(canvas, cv2.GaussianBlur(tongue, (0, 0), 0.9) * 0.92, spec.tongue_rgb)

    # Subtle cute bright upper tooth arc right inside Xiayin's energetic sunny smile
    if spec.name == "xiayin":
        teeth = np.zeros(canvas.shape[:2], dtype=np.float32)
        t_u = eval_quad_bezier(
            rot_pt(cx - hw * 0.70, cy - 1.6, cx, cy, spec.tilt_deg),
            rot_pt(cx, cy + 0.1, cx, cy, spec.tilt_deg),
            rot_pt(cx + hw * 0.70, cy - 1.6, cx, cy, spec.tilt_deg),
            24,
        )
        t_d = eval_quad_bezier(
            rot_pt(cx + hw * 0.64, cy + 1.0, cx, cy, spec.tilt_deg),
            rot_pt(cx, cy + 2.3, cx, cy, spec.tilt_deg),
            rot_pt(cx - hw * 0.64, cy + 1.0, cx, cy, spec.tilt_deg),
            24,
        )
        tpoly = np.array([[(x - rx0) * SS, (y - ry0) * SS] for x, y in (t_u + t_d)], dtype=np.int32)
        cv2.fillPoly(teeth, [tpoly], 1.0, cv2.LINE_AA)
        teeth *= interior
        composite_mask(canvas, cv2.GaussianBlur(teeth, (0, 0), 0.6) * 0.90, (255, 249, 245))

    # Crisp tapered upper smile line + delicate warm-rose lower lip outline
    upper_ss = [((x - rx0) * SS, (y - ry0) * SS) for x, y in upper]
    lower_ss = [((x - rx0) * SS, (y - ry0) * SS) for x, y in lower]
    draw_tapered_stroke(canvas, upper_ss, spec.line_rgb, max_width=2.0 * SS, alpha=0.96, min_width=0.4 * SS)
    draw_tapered_stroke(canvas, lower_ss, (152, 84, 84), max_width=1.35 * SS, alpha=0.84, min_width=0.35 * SS)

    # Subtle warm chin/lower-lip shadow tick beneath smile
    sh_pts = eval_quad_bezier(
        rot_pt(cx - hw * 0.22, cy + hh * 0.99, cx, cy, spec.tilt_deg),
        rot_pt(cx, cy + hh * 1.04, cx, cy, spec.tilt_deg),
        rot_pt(cx + hw * 0.22, cy + hh * 0.99, cx, cy, spec.tilt_deg),
        16,
    )
    draw_tapered_stroke(
        canvas,
        [((x - rx0) * SS, (y - ry0) * SS) for x, y in sh_pts],
        (228, 174, 158),
        max_width=1.5 * SS,
        alpha=0.35,
        min_width=0.2 * SS,
    )


def draw_shy_mouth(canvas: np.ndarray, rx0: int, ry0: int, spec: FaceSpec) -> None:
    cx, cy = spec.mouth_cx, spec.mouth_cy + 1.0
    hw = spec.shy_w * 0.45
    # Cute bashful small curved smile-wobble (gentle upturned corners, tiny flustered charm!)
    p0 = rot_pt(cx - hw, cy - 0.8, cx, cy, spec.tilt_deg)
    p1 = rot_pt(cx - hw * 0.35, cy + 3.2, cx, cy, spec.tilt_deg)
    p2 = rot_pt(cx + hw * 0.35, cy + 2.4, cx, cy, spec.tilt_deg)
    p3 = rot_pt(cx + hw * 1.05, cy - 1.5, cx, cy, spec.tilt_deg)
    pts_ss = [((x - rx0) * SS, (y - ry0) * SS) for x, y in eval_cubic_bezier(p0, p1, p2, p3, 36)]
    draw_tapered_stroke(canvas, pts_ss, spec.line_rgb, max_width=1.7 * SS, alpha=0.92, min_width=0.32 * SS)
    # Faint warm blush tint on lower lip
    lx, ly = rot_pt(cx, cy + 3.4, cx, cy, spec.tilt_deg)
    add_soft_ellipse_blush(canvas, rx0, ry0, lx, ly, hw * 0.72, 2.0, spec.tilt_deg, spec.blush_rgb, 0.24)


def draw_surprised_mouth(canvas: np.ndarray, rx0: int, ry0: int, spec: FaceSpec) -> None:
    cx, cy = spec.mouth_cx, spec.mouth_cy + 2.2
    rx, ry = spec.surp_rx, spec.surp_ry

    # Small soft rounded anime 'o' oval (slightly wider at top, delicate tapered curve below)
    pts = []
    for i in range(44):
        t = i / 44.0 * 2.0 * math.pi
        w_mod = 1.0 - 0.08 * math.sin(t)
        px = cx + math.cos(t) * rx * w_mod
        py = cy + math.sin(t) * ry
        pts.append(rot_pt(px, py, cx, cy, spec.tilt_deg))

    poly = np.array([[(x - rx0) * SS, (y - ry0) * SS] for x, y in pts], dtype=np.int32)
    interior = np.zeros(canvas.shape[:2], dtype=np.float32)
    cv2.fillPoly(interior, [poly], 1.0, cv2.LINE_AA)

    ys = np.arange(canvas.shape[0], dtype=np.float32)[:, None]
    y_top = (cy - ry - ry0) * SS
    y_bot = (cy + ry - ry0) * SS
    grad = np.clip((ys - y_top) / max(1.0, y_bot - y_top), 0.0, 1.0)
    layer = np.zeros_like(canvas)
    for c in range(3):
        layer[..., c] = spec.mouth_top_rgb[c] * (1.0 - grad) + spec.tongue_rgb[c] * grad
    layer[..., 3] = interior * 255.0
    composite_rgba_layer(canvas, layer)

    pts_ss = [((x - rx0) * SS, (y - ry0) * SS) for x, y in pts]
    upper_arc = pts_ss[20:] + pts_ss[:4]
    lower_arc = pts_ss[2:22]
    draw_tapered_stroke(canvas, upper_arc, spec.line_rgb, max_width=1.8 * SS, alpha=0.95, min_width=0.5 * SS, taper_pow=0.4)
    draw_tapered_stroke(canvas, lower_arc, (152, 86, 86), max_width=1.35 * SS, alpha=0.82, min_width=0.4 * SS, taper_pow=0.5)

    hx, hy = rot_pt(cx, cy + ry + 2.6, cx, cy, spec.tilt_deg)
    add_soft_ellipse_blush(canvas, rx0, ry0, hx, hy, rx * 0.50, 1.3, spec.tilt_deg, (226, 178, 166), 0.25)


def draw_sad_mouth(canvas: np.ndarray, rx0: int, ry0: int, spec: FaceSpec) -> None:
    cx, cy = spec.mouth_cx, spec.mouth_cy + 1.8
    hw = spec.sad_w * 0.5
    p_l = rot_pt(cx - hw, cy + 2.2, cx, cy, spec.tilt_deg)
    p_m = rot_pt(cx, cy - 2.3, cx, cy, spec.tilt_deg)
    p_r = rot_pt(cx + hw, cy + 2.2, cx, cy, spec.tilt_deg)
    pts_ss = [((x - rx0) * SS, (y - ry0) * SS) for x, y in eval_quad_bezier(p_l, p_m, p_r, 36)]
    draw_tapered_stroke(canvas, pts_ss, spec.line_rgb, max_width=1.75 * SS, alpha=0.92, min_width=0.35 * SS)
    sx, sy = rot_pt(cx, cy + 4.4, cx, cy, spec.tilt_deg)
    add_soft_ellipse_blush(canvas, rx0, ry0, sx, sy, hw * 0.45, 1.6, spec.tilt_deg, (206, 162, 166), 0.26)


def draw_skin_masked_brows(
    base_rgb: np.ndarray,
    canvas: np.ndarray,
    rx0: int,
    ry0: int,
    spec: FaceSpec,
    mode: str,
) -> None:
    """Draw lifted ('surprised') or furrowed ('sad') brows strictly behind hair bangs via skin mask."""
    layer = np.zeros_like(canvas)
    for is_left, pts in ((True, spec.brow_l_pts), (False, spec.brow_r_pts)):
        p0, p1, p2 = pts
        if mode == "surprised":
            q0 = (p0[0], p0[1] - 4.0)
            q1 = (p1[0], p1[1] - 6.0)
            q2 = (p2[0], p2[1] - 4.0)
        else:
            if is_left:
                q0 = (p0[0], p0[1] + 2.2)
                q1 = (p1[0], p1[1] - 1.2)
                q2 = (p2[0], p2[1] - 5.4)
            else:
                q0 = (p0[0], p0[1] - 5.4)
                q1 = (p1[0], p1[1] - 1.2)
                q2 = (p2[0], p2[1] + 2.2)
        curve = eval_quad_bezier(q0, q1, q2, 30)
        pts_ss = [((x - rx0) * SS, (y - ry0) * SS) for x, y in curve]
        draw_tapered_stroke(layer, pts_ss, spec.brow_rgb, max_width=2.15 * SS, alpha=0.90, min_width=0.4 * SS)

    roi_h = canvas.shape[0] // SS
    roi_w = canvas.shape[1] // SS
    skin = compute_skin_mask(base_rgb[ry0:ry0 + roi_h, rx0:rx0 + roi_w], spec)
    skin_ss = cv2.resize(skin, (canvas.shape[1], canvas.shape[0]), interpolation=cv2.INTER_LINEAR)
    layer[..., 3] *= skin_ss
    composite_rgba_layer(canvas, layer)


def render_expression(base_rgba: np.ndarray, spec: FaceSpec, expr: str) -> np.ndarray:
    """Apply a single expression cleanly onto a copy of the base 900x1200 RGBA sprite."""
    out = base_rgba.copy()
    rgb = out[..., :3].astype(np.float32)

    rgb = erase_mouth_smooth(rgb, spec.mouth_erase_box)

    if expr in ("surprised", "sad"):
        rgb = fade_visible_brow_segments(rgb, spec.brow_l_box, spec)
        rgb = fade_visible_brow_segments(rgb, spec.brow_r_box, spec)

    rx0, ry0, rx1, ry1 = spec.face_roi
    rw, rh = rx1 - rx0, ry1 - ry0
    canvas = np.zeros((rh * SS, rw * SS, 4), dtype=np.float32)

    if expr == "happy":
        s_cheek = 0.27 if spec.name == "xiayin" else 0.21
        add_soft_ellipse_blush(canvas, rx0, ry0, *spec.cheek_l, 29.0, 14.5, spec.tilt_deg, spec.blush_rgb, s_cheek)
        add_soft_ellipse_blush(canvas, rx0, ry0, *spec.cheek_r, 29.0, 14.5, spec.tilt_deg, spec.blush_rgb, s_cheek)
        add_happy_eyes(canvas, rx0, ry0, spec)
        draw_happy_mouth(canvas, rx0, ry0, spec)

    elif expr == "shy":
        # Dreamy rounded cheek blushes + feather-soft subtle nose-bridge warmth (no stripe!)
        s_cheek = 0.42 if spec.name == "xiayin" else 0.36
        add_soft_ellipse_blush(canvas, rx0, ry0, spec.cheek_l[0] + 1.0, spec.cheek_l[1] + 2.0, 32.0, 18.0, spec.tilt_deg, spec.blush_rgb, s_cheek)
        add_soft_ellipse_blush(canvas, rx0, ry0, spec.cheek_r[0] - 1.0, spec.cheek_r[1] + 2.0, 32.0, 18.0, spec.tilt_deg, spec.blush_rgb, s_cheek)
        add_soft_ellipse_blush(canvas, rx0, ry0, spec.nose[0] + 1.0, spec.nose[1] + 1.0, 38.0, 14.0, spec.tilt_deg, spec.blush_rgb, 0.08)
        # Delicate anime blush hatch lines /// (4 slender strokes for Ri so hair edge stays airy)
        n_hatch = 5 if spec.name == "xiayin" else 4
        add_blush_hatches(canvas, rx0, ry0, spec.cheek_l[0] + 3.0, spec.cheek_l[1] + 1.5, spec.tilt_deg, spec.hatch_rgb, count=n_hatch, spacing=5.2, length=9.6, alpha=0.38)
        add_blush_hatches(canvas, rx0, ry0, spec.cheek_r[0] - 3.0, spec.cheek_r[1] + 1.5, spec.tilt_deg, spec.hatch_rgb, count=n_hatch, spacing=5.2, length=9.6, alpha=0.38)
        draw_shy_mouth(canvas, rx0, ry0, spec)

    elif expr == "surprised":
        add_soft_ellipse_blush(canvas, rx0, ry0, *spec.cheek_l, 22.0, 11.0, spec.tilt_deg, spec.blush_rgb, 0.09)
        add_soft_ellipse_blush(canvas, rx0, ry0, *spec.cheek_r, 22.0, 11.0, spec.tilt_deg, spec.blush_rgb, 0.09)
        add_surprised_eyes(canvas, rx0, ry0, spec)
        draw_skin_masked_brows(rgb, canvas, rx0, ry0, spec, "surprised")
        draw_surprised_mouth(canvas, rx0, ry0, spec)

    elif expr == "sad":
        add_soft_ellipse_blush(canvas, rx0, ry0, spec.eye_l.cx, spec.eye_l.cy + 20.0, 34.0, 14.0, spec.tilt_deg, (148, 158, 206), 0.11)
        add_soft_ellipse_blush(canvas, rx0, ry0, spec.eye_r.cx, spec.eye_r.cy + 20.0, 34.0, 14.0, spec.tilt_deg, (148, 158, 206), 0.11)
        add_soft_ellipse_blush(canvas, rx0, ry0, spec.nose[0], spec.eye_l.cy - 44.0, 44.0, 20.0, spec.tilt_deg, (142, 152, 204), 0.09)
        draw_skin_masked_brows(rgb, canvas, rx0, ry0, spec, "sad")
        add_sad_tears(canvas, rx0, ry0, spec)
        draw_sad_mouth(canvas, rx0, ry0, spec)

    # Step 4: Downsample 4x SS overlay cleanly (premultiplied area average prevents edge darkening)
    a_ss = canvas[..., 3:4] / 255.0
    premul = np.concatenate([canvas[..., :3] * a_ss, canvas[..., 3:4]], axis=-1)
    down = cv2.resize(premul, (rw, rh), interpolation=cv2.INTER_AREA)
    da = np.clip(down[..., 3:4] / 255.0, 0.0, 1.0)
    safe = np.where(da > 1e-5, da, 1.0)
    ov_rgb = np.where(da > 1e-5, down[..., :3] / safe, 0.0)

    # Composite overlay onto RGB while strictly preserving original sprite alpha mask!
    roi_dst = rgb[ry0:ry1, rx0:rx1]
    rgb[ry0:ry1, rx0:rx1] = np.clip(ov_rgb * da + roi_dst * (1.0 - da), 0.0, 255.0)
    out[..., :3] = np.round(rgb).astype(np.uint8)
    # Keep alpha 100% identical to *_normal.png (and force RGB=0 where alpha=0)
    zero_mask = out[..., 3] == 0
    out[zero_mask, :3] = 0
    return out


def make_split_bg(w: int, h: int) -> Image.Image:
    bg = Image.new("RGBA", (w, h), (14, 22, 38, 255))
    draw = ImageDraw.Draw(bg)
    t1 = w // 3
    t2 = (2 * w) // 3
    draw.rectangle([0, 0, t1, h], fill=(14, 22, 38, 255))
    draw.rectangle([t1, 0, t2, h], fill=(248, 243, 232, 255))
    cell = 16
    for y in range(0, h, cell):
        for x in range(t2, w, cell):
            c = (212, 216, 224, 255) if ((x // cell) + (y // cell)) % 2 == 0 else (154, 160, 174, 255)
            draw.rectangle([x, y, min(w, x + cell), min(h, y + cell)], fill=c)
    return bg


def build_faces_qa_sheet() -> None:
    tw, th = 320, 290
    pad = 14
    label_h = 30
    header_h = 46
    sheet_w = pad + len(EXPRESSIONS) * (tw + pad)
    sheet_h = header_h + len(CHARACTERS) * (th + label_h + pad)
    sheet = Image.new("RGB", (sheet_w, sheet_h), (26, 30, 40))
    draw = ImageDraw.Draw(sheet)
    try:
        font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 18)
        font_sm = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 14)
    except OSError:
        font = ImageFont.load_default()
        font_sm = font

    draw.text((pad, 12), "Face Expressions QA Grid (2 x 5) — Zoomed Verification over Warm Ivory", fill=(244, 246, 250), font=font)
    for r_idx, ch in enumerate(CHARACTERS):
        spec = SPECS[ch]
        for c_idx, expr in enumerate(EXPRESSIONS):
            p = SPRITE_DIR / f"{ch}_{expr}.png"
            im = Image.open(p).convert("RGBA")
            bg = Image.new("RGBA", im.size, (248, 243, 232, 255))
            bg.alpha_composite(im)
            crop = bg.crop(spec.qa_crop).convert("RGB").resize((tw, th), Image.Resampling.LANCZOS)
            x = pad + c_idx * (tw + pad)
            y = header_h + r_idx * (th + label_h + pad)
            sheet.paste(crop, (x, y))
            draw.rectangle([x, y, x + tw, y + th], outline=(98, 108, 128), width=1)
            tag = f"{ch}_{expr}" + (" (base)" if expr == "normal" else " (interim)")
            draw.text((x + 6, y + th + 6), tag, fill=(215, 228, 245) if expr == "normal" else (210, 242, 212), font=font_sm)

    sheet.save(FACES_QA_PATH)
    print(f"Saved {FACES_QA_PATH} ({sheet.size[0]}x{sheet.size[1]})")


def build_sprites_qa_sheet() -> None:
    tw, th = 320, 427
    pad = 14
    label_h = 30
    header_h = 46
    sheet_w = pad + len(EXPRESSIONS) * (tw + pad)
    sheet_h = header_h + len(CHARACTERS) * (th + label_h + pad)
    sheet = Image.new("RGBA", (sheet_w, sheet_h), (26, 30, 40, 255))
    draw = ImageDraw.Draw(sheet)
    try:
        font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 18)
        font_sm = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 14)
    except OSError:
        font = ImageFont.load_default()
        font_sm = font

    draw.text(
        (pad, 12),
        "Full-Body Sprite QA Check (10/10) | Split BG: Dark Navy (#0E1626) / Warm Ivory (#F8F3E8) / Checkerboard",
        fill=(244, 246, 250, 255),
        font=font,
    )
    for r_idx, ch in enumerate(CHARACTERS):
        for c_idx, expr in enumerate(EXPRESSIONS):
            p = SPRITE_DIR / f"{ch}_{expr}.png"
            im = Image.open(p).convert("RGBA")
            tile = make_split_bg(tw, th)
            tile.alpha_composite(im.resize((tw, th), Image.Resampling.LANCZOS))
            x = pad + c_idx * (tw + pad)
            y = header_h + r_idx * (th + label_h + pad)
            sheet.alpha_composite(tile, (x, y))
            draw.rectangle([x, y, x + tw, y + th], outline=(92, 102, 122, 255), width=1)
            label = f"{ch}_{expr} ({im.size[0]}x{im.size[1]})"
            draw.text((x + 6, y + th + 6), label, fill=(200, 242, 206, 255), font=font_sm)

    sheet.convert("RGB").save(SPRITES_QA_PATH)
    print(f"Saved {SPRITES_QA_PATH} ({sheet.size[0]}x{sheet.size[1]})")


def main() -> None:
    for ch in CHARACTERS:
        spec = SPECS[ch]
        base_path = SPRITE_DIR / f"{ch}_normal.png"
        base_im = Image.open(base_path).convert("RGBA")
        base_rgba = np.array(base_im)
        assert base_rgba.shape == (1200, 900, 4), f"Unexpected shape {base_rgba.shape}"

        for expr in ("happy", "shy", "surprised", "sad"):
            out_rgba = render_expression(base_rgba, spec, expr)
            assert np.array_equal(out_rgba[..., 3], base_rgba[..., 3]), "Alpha mismatch!"
            out_path = SPRITE_DIR / f"{ch}_{expr}.png"
            Image.fromarray(out_rgba, mode="RGBA").save(out_path, optimize=True)
            diff_px = int(np.any(out_rgba[..., :3] != base_rgba[..., :3], axis=-1).sum())
            print(f"Saved {out_path.name} ({out_rgba.shape[1]}x{out_rgba.shape[0]} RGBA, modified_px={diff_px})")

    build_faces_qa_sheet()
    build_sprites_qa_sheet()


if __name__ == "__main__":
    main()
