#!/usr/bin/env python3
"""Painterly Makoto Shinkai / Key-inspired background pipeline for 《夏末的星轨邮局》.

Produces 7 of the 8 1920x1080 RGB JPEG backgrounds (leaves bg_post_office_int_day.jpg untouched):
  - bg_post_office_int_evening.jpg : Geometry-locked sunset relighting of bg_post_office_int_day_raw.png
  - 6 backgrounds from verified CC0 / CC-BY / CC-BY-SA Wikimedia Commons photos in
    tools/raw_art/wikimedia_src/, stylized via multi-pass edge-preserving gouache smoothing,
    delicate warm-umber/indigo ink lineart, mood-specific Shinkai color grading, and halation bloom.
Also renders a 4x2 QA contact sheet at tools/raw_art/bg_qa_sheet.png.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Tuple

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps

ROOT = Path("/home/antigravity/starlight-post-office")
RAW_DIR = ROOT / "tools" / "raw_art"
SRC_DIR = RAW_DIR / "wikimedia_src"
OUT_DIR = ROOT / "game" / "assets" / "bg"
TARGET_SIZE = (1920, 1080)


def load_rgb_f32(path: Path) -> np.ndarray:
    img = Image.open(path).convert("RGB")
    return np.asarray(img, dtype=np.float32) / 255.0


def crop_norm(rgb: np.ndarray, x0: float, y0: float, x1: float, y1: float) -> np.ndarray:
    h, w, _ = rgb.shape
    ix0, ix1 = int(round(x0 * w)), int(round(x1 * w))
    iy0, iy1 = int(round(y0 * h)), int(round(y1 * h))
    return rgb[iy0:iy1, ix0:ix1].copy()


def fit_to_target(rgb_f32: np.ndarray, size: Tuple[int, int] = TARGET_SIZE) -> Image.Image:
    u8 = np.clip(rgb_f32 * 255.0 + 0.5, 0, 255).astype(np.uint8)
    pil = Image.fromarray(u8, mode="RGB")
    if pil.size != size:
        pil = ImageOps.fit(pil, size, method=Image.Resampling.LANCZOS, centering=(0.5, 0.5))
    return pil


def save_bg_jpeg(pil_img: Image.Image, out_path: Path) -> int:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    pil_img.save(out_path, "JPEG", quality=90, optimize=True)
    return out_path.stat().st_size


def soft_screen(base: np.ndarray, layer: np.ndarray, strength: float = 1.0) -> np.ndarray:
    return 1.0 - (1.0 - np.clip(base, 0, 1)) * (1.0 - np.clip(layer * strength, 0, 1))


def add_bloom(rgb: np.ndarray, threshold: float = 0.72, sigma: float = 20.0,
              strength: float = 0.25, tint: Tuple[float, float, float] = (1.0, 0.98, 0.94)) -> np.ndarray:
    lum = 0.299 * rgb[..., 0] + 0.587 * rgb[..., 1] + 0.114 * rgb[..., 2]
    mask = np.clip((lum - threshold) / max(1e-4, 1.0 - threshold), 0, 1)
    bright = rgb * mask[..., None]
    glow = cv2.GaussianBlur(bright, (0, 0), sigma)
    tint_arr = np.array(tint, dtype=np.float32)[None, None, :]
    return np.clip(soft_screen(rgb, glow * tint_arr, strength), 0, 1)


def compute_soft_ink(rgb_smooth: np.ndarray, edge_low: float = 0.08, edge_high: float = 0.28,
                     suppress_sky_mask: np.ndarray | None = None) -> np.ndarray:
    gray = 0.299 * rgb_smooth[..., 0] + 0.587 * rgb_smooth[..., 1] + 0.114 * rgb_smooth[..., 2]
    gray_b = cv2.GaussianBlur(gray, (3, 3), 0.7)
    gx = cv2.Sobel(gray_b, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(gray_b, cv2.CV_32F, 0, 1, ksize=3)
    mag = np.sqrt(gx * gx + gy * gy)
    edges = np.clip((mag - edge_low) / max(1e-4, edge_high - edge_low), 0, 1)
    # Soft morphological smoothing so lines look hand-inked rather than noisy
    edges = cv2.GaussianBlur(edges, (3, 3), 0.65)
    edges = np.power(edges, 0.85)
    if suppress_sky_mask is not None:
        edges *= (1.0 - np.clip(suppress_sky_mask, 0, 1) * 0.88)
    return edges


def add_painterly_texture(rgb: np.ndarray, strength: float = 0.010, seed: int = 1) -> np.ndarray:
    h, w, _ = rgb.shape
    rng = np.random.default_rng(seed)
    noise = rng.standard_normal((h // 2, w // 2)).astype(np.float32)
    # Elongated gouache brush feel
    noise = cv2.GaussianBlur(noise, (13, 3), 2.8)
    noise = cv2.resize(noise, (w, h), interpolation=cv2.INTER_LINEAR)
    n_std = float(np.std(noise)) + 1e-6
    noise = (noise / n_std) * strength
    return np.clip(rgb + noise[..., None], 0, 1)


def anime_smooth(rgb: np.ndarray, sigma_s: float = 48, sigma_r: float = 0.34,
                 bilateral_d: int = 9, bilateral_sigma: float = 28,
                 detail_blend: float = 0.14, work_scale: float = 0.65) -> np.ndarray:
    """Two-pass edge-preserving gouache abstraction creating clean anime color planes."""
    h, w, _ = rgb.shape
    sw, sh = max(320, int(round(w * work_scale))), max(180, int(round(h * work_scale)))
    small = cv2.resize(rgb, (sw, sh), interpolation=cv2.INTER_AREA)
    u8 = np.clip(small * 255.0 + 0.5, 0, 255).astype(np.uint8)
    # Pass 1: Recursive edge-preserving filter removes fine photographic leaf/stone grain
    ep = cv2.edgePreservingFilter(u8, flags=cv2.RECURS_FILTER, sigma_s=sigma_s, sigma_r=sigma_r)
    # Pass 2: Iterative bilateral smooth flattens brushy gouache planes without losing silhouettes
    bi = cv2.bilateralFilter(ep, d=bilateral_d, sigmaColor=bilateral_sigma, sigmaSpace=bilateral_sigma)
    bi = cv2.bilateralFilter(bi, d=max(5, bilateral_d - 2), sigmaColor=bilateral_sigma * 0.8, sigmaSpace=bilateral_sigma * 0.7)
    sm = cv2.resize(bi.astype(np.float32) / 255.0, (w, h), interpolation=cv2.INTER_CUBIC)
    # Gentle tonal quantization (ultra-soft posterization floor via sigmoid step) for subtle cel-gouache feel
    q = np.floor(sm * 20.0 + 0.5) / 20.0
    sm = sm * 0.82 + q * 0.18
    if detail_blend > 0:
        sm = sm * (1.0 - detail_blend) + rgb * detail_blend
    return np.clip(sm, 0, 1)


def lift_saturation(rgb: np.ndarray, sat_mult: float = 1.18, vib: float = 0.15) -> np.ndarray:
    hsv = cv2.cvtColor(np.clip(rgb * 255.0, 0, 255).astype(np.uint8), cv2.COLOR_RGB2HSV).astype(np.float32)
    s = hsv[..., 1] / 255.0
    # Vibrance lifts low-sat regions more gently than already-vivid pixels
    s_new = np.clip(s * sat_mult + vib * s * (1.0 - s), 0, 1)
    hsv[..., 1] = s_new * 255.0
    out = cv2.cvtColor(np.clip(hsv, 0, 255).astype(np.uint8), cv2.COLOR_HSV2RGB).astype(np.float32) / 255.0
    return out


def adjust_shadows_highlights(rgb: np.ndarray, shadow_tint: Tuple[float, float, float],
                              high_tint: Tuple[float, float, float],
                              shadow_strength: float = 0.18, high_strength: float = 0.12,
                              gamma: float = 1.0) -> np.ndarray:
    x = np.power(np.clip(rgb, 0, 1), gamma)
    lum = (0.299 * x[..., 0] + 0.587 * x[..., 1] + 0.114 * x[..., 2])[..., None]
    sh_w = np.clip((0.55 - lum) / 0.55, 0, 1) ** 1.4
    hi_w = np.clip((lum - 0.45) / 0.55, 0, 1) ** 1.3
    st = np.array(shadow_tint, dtype=np.float32)[None, None, :]
    ht = np.array(high_tint, dtype=np.float32)[None, None, :]
    x = x * (1.0 - shadow_strength * sh_w) + (st * (0.22 + 0.78 * lum)) * (shadow_strength * sh_w)
    x = x * (1.0 - high_strength * hi_w) + (ht * np.clip(lum * 1.15, 0, 1)) * (high_strength * hi_w)
    return np.clip(x, 0, 1)


def apply_vignette(rgb: np.ndarray, strength: float = 0.14, center: Tuple[float, float] = (0.5, 0.48)) -> np.ndarray:
    h, w, _ = rgb.shape
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    dx = (xx - w * center[0]) / (w * 0.62)
    dy = (yy - h * center[1]) / (h * 0.66)
    vig = 1.0 - strength * np.clip(dx * dx + dy * dy - 0.30, 0, 1)
    return np.clip(rgb * vig[..., None], 0, 1)


def stylize_to_anime(rgb: np.ndarray, mode: str, seed: int = 10) -> np.ndarray:
    """Bespoke Makoto Shinkai / Key anime matte-painting stylizer."""
    h, w, _ = rgb.shape
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    xn, yn = xx / max(1, w - 1), yy / max(1, h - 1)
    lum_orig = 0.299 * rgb[..., 0] + 0.587 * rgb[..., 1] + 0.114 * rgb[..., 2]

    if mode == "ext_day":
        sm = anime_smooth(rgb, sigma_s=62, sigma_r=0.38, bilateral_d=11, bilateral_sigma=34, detail_blend=0.07, work_scale=0.58)
        hsv = cv2.cvtColor((sm * 255).astype(np.uint8), cv2.COLOR_RGB2HSV).astype(np.float32)
        _, S, V = hsv[..., 0], hsv[..., 1] / 255.0, hsv[..., 2] / 255.0
        sky_mask = np.clip((0.42 - yn) / 0.30, 0, 1) * np.clip((0.36 - S) / 0.22, 0, 1) * np.clip((V - 0.58) / 0.26, 0, 1)
        sky_mask = cv2.GaussianBlur(sky_mask, (17, 17), 5)
        cerulean = np.array([0.36, 0.70, 0.99], dtype=np.float32)[None, None, :]
        sm = sm * (1.0 - sky_mask[..., None] * 0.62) + cerulean * (sky_mask[..., None] * 0.62)

        out = lift_saturation(sm, sat_mult=1.28, vib=0.25)
        out = adjust_shadows_highlights(
            out,
            shadow_tint=(0.16, 0.26, 0.38),
            high_tint=(1.00, 0.94, 0.78),
            shadow_strength=0.28,
            high_strength=0.24,
            gamma=0.88,
        )
        sun_wash = np.exp(-(((xn - 0.16) / 0.56) ** 2 + ((yn - 0.08) / 0.48) ** 2))
        out = soft_screen(out, sun_wash[..., None] * np.array([1.0, 0.88, 0.62], dtype=np.float32), 0.18)

        edges = compute_soft_ink(sm, edge_low=0.065, edge_high=0.23, suppress_sky_mask=sky_mask)
        ink_col = np.array([0.21, 0.14, 0.11], dtype=np.float32)[None, None, :]
        out = out * (1.0 - 0.20 * edges[..., None]) + ink_col * (0.20 * edges[..., None])
        out = add_bloom(out, threshold=0.66, sigma=24, strength=0.26, tint=(1.0, 0.94, 0.82))
        out = add_painterly_texture(out, strength=0.009, seed=seed)
        return apply_vignette(out, 0.10)

    elif mode == "coastal_road":
        sm = anime_smooth(rgb, sigma_s=66, sigma_r=0.40, bilateral_d=11, bilateral_sigma=36, detail_blend=0.06, work_scale=0.56)
        hsv = cv2.cvtColor((sm * 255).astype(np.uint8), cv2.COLOR_RGB2HSV).astype(np.float32)
        H, S, V = hsv[..., 0], hsv[..., 1] / 255.0, hsv[..., 2] / 255.0

        above_h = np.clip((0.40 - yn) / 0.06 + 0.5, 0, 1)
        is_sky_blue = above_h * np.clip((H - 85) / 14, 0, 1) * np.clip((130 - H) / 14, 0, 1)
        is_cloud = above_h * np.clip((0.26 - S) / 0.16, 0, 1) * np.clip((V - 0.64) / 0.22, 0, 1)
        sky_mask = np.clip(is_sky_blue + is_cloud, 0, 1)
        is_sea = np.clip((yn - 0.36) / 0.06, 0, 1) * np.clip((0.68 - yn) / 0.10, 0, 1) * np.clip((0.56 - xn) / 0.16, 0, 1)

        zenith = np.array([0.14, 0.46, 0.92], dtype=np.float32)
        horizon = np.array([0.66, 0.90, 1.00], dtype=np.float32)
        t_sky = np.clip(yn / 0.39, 0, 1)[..., None]
        target_sky = zenith * (1.0 - t_sky) + horizon * t_sky
        out = sm * (1.0 - 0.50 * is_sky_blue[..., None]) + target_sky * (0.50 * is_sky_blue[..., None])
        out = soft_screen(out, is_cloud[..., None] * np.array([1.0, 0.98, 0.94], dtype=np.float32), 0.22)
        sea_tint = np.array([0.12, 0.72, 0.84], dtype=np.float32)[None, None, :]
        out = out * (1.0 - 0.34 * is_sea[..., None]) + sea_tint * (0.34 * is_sea[..., None])

        out = lift_saturation(out, sat_mult=1.34, vib=0.28)
        out = adjust_shadows_highlights(
            out,
            shadow_tint=(0.14, 0.28, 0.46),
            high_tint=(1.00, 0.98, 0.90),
            shadow_strength=0.24,
            high_strength=0.18,
            gamma=0.93,
        )
        haze = np.exp(-(((xn - 0.22) / 0.32) ** 2 + ((yn - 0.38) / 0.09) ** 2))
        out = soft_screen(out, haze[..., None] * np.array([0.85, 0.95, 1.0], dtype=np.float32), 0.22)

        edges = compute_soft_ink(sm, edge_low=0.068, edge_high=0.24, suppress_sky_mask=sky_mask)
        ink_col = np.array([0.20, 0.16, 0.14], dtype=np.float32)[None, None, :]
        out = out * (1.0 - 0.18 * edges[..., None]) + ink_col * (0.18 * edges[..., None])
        out = add_bloom(out, threshold=0.70, sigma=24, strength=0.28, tint=(0.94, 0.98, 1.0))
        out = add_painterly_texture(out, strength=0.008, seed=seed)
        return apply_vignette(out, 0.08)

    elif mode == "seaside_sunset":
        sm = anime_smooth(rgb, sigma_s=58, sigma_r=0.38, bilateral_d=11, bilateral_sigma=32, detail_blend=0.07, work_scale=0.58)
        sky_mask = np.clip((0.46 - yn) / 0.12, 0, 1)
        out = lift_saturation(sm, sat_mult=1.38, vib=0.32)
        out = adjust_shadows_highlights(
            out,
            shadow_tint=(0.26, 0.20, 0.38),
            high_tint=(1.00, 0.78, 0.46),
            shadow_strength=0.38,
            high_strength=0.26,
            gamma=0.79,
        )
        glow = np.exp(-(((xn - 0.56) / 0.40) ** 2 + ((yn - 0.35) / 0.18) ** 2))
        out = soft_screen(out, glow[..., None] * np.array([1.0, 0.56, 0.28], dtype=np.float32), 0.26)
        top_v = np.clip((0.30 - yn) / 0.30, 0, 1)
        out = out * (1.0 - 0.20 * top_v[..., None]) + np.array([0.26, 0.20, 0.50], dtype=np.float32) * (0.22 * top_v[..., None])

        edges = compute_soft_ink(sm, edge_low=0.060, edge_high=0.22, suppress_sky_mask=sky_mask)
        ink_col = np.array([0.20, 0.13, 0.15], dtype=np.float32)[None, None, :]
        out = out * (1.0 - 0.18 * edges[..., None]) + ink_col * (0.18 * edges[..., None])
        out = add_bloom(out, threshold=0.60, sigma=24, strength=0.30, tint=(1.0, 0.78, 0.50))
        out = add_painterly_texture(out, strength=0.009, seed=seed)
        return apply_vignette(out, 0.14, center=(0.50, 0.42))

    elif mode == "bakery_cafe":
        sm = anime_smooth(rgb, sigma_s=54, sigma_r=0.34, bilateral_d=11, bilateral_sigma=30, detail_blend=0.09, work_scale=0.60)
        win_zone = np.clip((xn - 0.58) / 0.10, 0, 1) * np.clip((0.76 - yn) / 0.12, 0, 1)
        is_ext_bright = win_zone * np.clip((lum_orig - 0.56) / 0.24, 0, 1)
        is_ext_bright = cv2.GaussianBlur(is_ext_bright, (9, 9), 2.5)

        out = lift_saturation(sm, sat_mult=1.24, vib=0.22)
        out = adjust_shadows_highlights(
            out,
            shadow_tint=(0.25, 0.17, 0.14),
            high_tint=(1.00, 0.91, 0.72),
            shadow_strength=0.22,
            high_strength=0.24,
            gamma=0.87,
        )
        cool_win = np.array([0.50, 0.80, 0.99], dtype=np.float32)[None, None, :]
        out = out * (1.0 - 0.34 * is_ext_bright[..., None]) + cool_win * (0.34 * is_ext_bright[..., None])

        ang = np.deg2rad(-24.0)
        u = (xn - 0.88) * np.cos(ang) + (yn - 0.30) * np.sin(ang)
        v = -(xn - 0.88) * np.sin(ang) + (yn - 0.30) * np.cos(ang)
        beam = np.exp(-((v / 0.22) ** 2)) * np.clip((0.15 - u) / 0.45, 0, 1) * np.clip((u + 0.95) / 0.35, 0, 1)
        out = soft_screen(out, beam[..., None] * np.array([1.0, 0.86, 0.58], dtype=np.float32), 0.20)

        edges = compute_soft_ink(sm, edge_low=0.068, edge_high=0.24, suppress_sky_mask=is_ext_bright)
        ink_col = np.array([0.21, 0.13, 0.10], dtype=np.float32)[None, None, :]
        out = out * (1.0 - 0.18 * edges[..., None]) + ink_col * (0.18 * edges[..., None])
        out = add_bloom(out, threshold=0.66, sigma=22, strength=0.28, tint=(1.0, 0.92, 0.78))
        out = add_painterly_texture(out, strength=0.009, seed=seed)
        return apply_vignette(out, 0.12)

    elif mode == "observatory_night":
        sm = anime_smooth(rgb, sigma_s=40, sigma_r=0.28, bilateral_d=9, bilateral_sigma=24, detail_blend=0.20, work_scale=0.68)
        star_mask = np.clip((lum_orig - 0.52) / 0.28, 0, 1) * np.clip((0.78 - yn) / 0.15, 0, 1)
        sm = np.maximum(sm, rgb * star_mask[..., None] * 0.98)

        sky_zone = np.clip((0.74 - yn) / 0.18, 0, 1)
        out = adjust_shadows_highlights(
            sm,
            shadow_tint=(0.05, 0.11, 0.32),
            high_tint=(0.82, 0.91, 1.00),
            shadow_strength=0.58,
            high_strength=0.24,
            gamma=0.88,
        )
        zenith_wash = np.clip((0.55 - yn) / 0.55, 0, 1)
        out = soft_screen(out, zenith_wash[..., None] * np.array([0.08, 0.16, 0.38], dtype=np.float32), 0.36)
        out = lift_saturation(out, sat_mult=1.38, vib=0.28)
        grass_zone = np.clip((yn - 0.72) / 0.18, 0, 1)
        out = out * (1.0 - 0.16 * grass_zone[..., None]) + np.array([0.06, 0.15, 0.24], dtype=np.float32) * (0.28 * grass_zone[..., None])

        meteors = np.zeros((h, w), dtype=np.float32)
        meteor_specs = [
            ((0.18, 0.11), (0.30, 0.20), 2.5),
            ((0.73, 0.09), (0.83, 0.17), 2.2),
            ((0.58, 0.21), (0.65, 0.26), 1.6),
        ]
        for (sx0, sy0), (sx1, sy1), thick in meteor_specs:
            steps = 90
            for i in range(steps):
                t = i / (steps - 1)
                px = int((sx0 + (sx1 - sx0) * t) * w)
                py = int((sy0 + (sy1 - sy0) * t) * h)
                val = (t ** 2.2) * 0.95
                r_px = max(1, int(round(thick * (0.35 + 0.65 * t))))
                cv2.circle(meteors, (px, py), r_px, val, -1)
        meteors_blur = cv2.GaussianBlur(meteors, (0, 0), 3.0)
        meteor_col = np.array([0.82, 0.93, 1.00], dtype=np.float32)[None, None, :]
        out = soft_screen(out, (meteors * 0.85 + meteors_blur * 0.65)[..., None] * meteor_col, 0.94)

        edges = compute_soft_ink(sm, edge_low=0.070, edge_high=0.23, suppress_sky_mask=sky_zone)
        ink_col = np.array([0.05, 0.08, 0.20], dtype=np.float32)[None, None, :]
        out = out * (1.0 - 0.16 * edges[..., None]) + ink_col * (0.16 * edges[..., None])
        out = add_bloom(out, threshold=0.56, sigma=18, strength=0.32, tint=(0.76, 0.86, 1.00))
        out = add_painterly_texture(out, strength=0.007, seed=seed)
        return apply_vignette(out, 0.16, center=(0.50, 0.44))

    elif mode == "harbor_festival":
        # Preserve sharp sparks while smoothing smoke & dark sky
        sm = anime_smooth(rgb, sigma_s=34, sigma_r=0.24, bilateral_d=7, bilateral_sigma=20, detail_blend=0.28, work_scale=0.75)
        spark_mask = np.clip((lum_orig - 0.46) / 0.34, 0, 1)
        sm = np.maximum(sm, rgb * spark_mask[..., None])

        sky_grad_top = np.array([0.05, 0.09, 0.25], dtype=np.float32)
        sky_grad_hor = np.array([0.12, 0.16, 0.32], dtype=np.float32)
        t_y = np.clip(yn / 0.95, 0, 1)[..., None]
        navy_base = sky_grad_top * (1.0 - t_y) + sky_grad_hor * t_y
        dark_mask = np.clip((0.28 - lum_orig) / 0.26, 0, 1)
        above = sm * (1.0 - 0.84 * dark_mask[..., None]) + np.maximum(sm, navy_base) * (0.84 * dark_mask[..., None])

        # Scatter delicate stars across open upper-left sky
        rng = np.random.default_rng(seed + 77)
        stars = np.zeros((h, w), dtype=np.float32)
        for _ in range(210):
            sx = int(rng.uniform(0.02, 0.56) * w)
            sy = int(rng.uniform(0.03, 0.72) * h)
            if lum_orig[sy, sx] < 0.14:
                rad = 1 if rng.random() < 0.82 else 2
                cv2.circle(stars, (sx, sy), rad, float(rng.uniform(0.42, 0.92)), -1)
        stars_soft = cv2.GaussianBlur(stars, (3, 3), 0.7)
        above = soft_screen(above, (stars * 0.7 + stars_soft * 0.5)[..., None] * np.array([0.84, 0.92, 1.0], dtype=np.float32), 0.85)
        above = lift_saturation(above, sat_mult=1.38, vib=0.30)

        # Build crowd-free luminous bay composition: top 76% = sky+fireworks+cove lights,
        # bottom 24% = physically rippled calm dark harbor bay reflecting fireworks & lantern glow!
        split_y = int(round(h * 0.76))
        ref_h = h - split_y
        canvas = np.zeros_like(above)
        # Squeeze sky slightly so cove lights + mountain sit right along horizon at split_y
        sky_scaled = cv2.resize(above, (w, split_y), interpolation=cv2.INTER_AREA)
        canvas[:split_y] = sky_scaled

        # Vertical reflection source = lower 64% of sky_scaled, flipped vertically
        src_ref = sky_scaled[int(split_y * 0.36):split_y][::-1].copy()
        src_ref = cv2.resize(src_ref, (w, ref_h), interpolation=cv2.INTER_LINEAR)
        # Horizontal water wave ripple displacement (larger amplitude further into foreground)
        ry, rx = np.mgrid[0:ref_h, 0:w].astype(np.float32)
        ryn = ry / max(1, ref_h - 1)
        amp = 2.0 + 10.0 * (ryn ** 1.35)
        disp_x = (
            np.sin(ry * 0.24 + rx * 0.012) * 0.55
            + np.sin(ry * 0.53 - rx * 0.025 + 1.2) * 0.30
            + np.cos(ry * 0.89 + rx * 0.008) * 0.15
        ) * amp
        map_x = np.clip(rx + disp_x, 0, w - 1).astype(np.float32)
        map_y = np.clip(ry, 0, ref_h - 1).astype(np.float32)
        rippled = cv2.remap(src_ref, map_x, map_y, interpolation=cv2.INTER_LINEAR)
        # Gently smear horizontally for shimmering calm-water streaks
        rippled = cv2.GaussianBlur(rippled, (17, 3), 4.5)
        # Deep midnight-bay indigo absorption fading darker toward foreground
        bay_tint = np.array([0.05, 0.11, 0.26], dtype=np.float32)[None, None, :]
        att = (0.68 - 0.32 * ryn)[..., None]
        water = rippled * att + bay_tint * (0.48 + 0.24 * ryn[..., None])
        # Subtle sparkling horizontal moonlight/lantern shimmer line along water horizon
        water_glint = np.exp(-((ryn / 0.10) ** 2)) * 0.18
        water = soft_screen(water, water_glint[..., None] * np.array([1.0, 0.82, 0.54], dtype=np.float32), 0.72)
        canvas[split_y:] = np.clip(water, 0, 1)

        # Crisp dark harbor quay / shoreline horizon seam line so water meets pier cleanly
        seam = np.exp(-(((yy - split_y) / 3.2) ** 2))
        canvas = canvas * (1.0 - 0.46 * seam[..., None])

        # Multi-radius festival halation bloom across fireworks AND their bay reflections
        out = add_bloom(canvas, threshold=0.50, sigma=14, strength=0.34, tint=(1.00, 0.84, 0.62))
        out = add_bloom(out, threshold=0.60, sigma=38, strength=0.28, tint=(1.00, 0.64, 0.50))
        out = add_painterly_texture(out, strength=0.006, seed=seed)
        return apply_vignette(out, 0.16, center=(0.56, 0.45))

    else:
        raise ValueError(f"Unknown mode: {mode}")


def transform_int_day_to_evening(src_path: Path) -> np.ndarray:
    """Geometry-locked golden-amber late-summer sunset relighting of bg_post_office_int_day_raw.png."""
    rgb = load_rgb_f32(src_path)
    h, w, _ = rgb.shape
    hsv = cv2.cvtColor((rgb * 255).astype(np.uint8), cv2.COLOR_RGB2HSV).astype(np.float32)
    _, S, V = hsv[..., 0], hsv[..., 1] / 255.0, hsv[..., 2] / 255.0
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    lum = 0.299 * r + 0.587 * g + 0.114 * b
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    yn = yy / h

    # 1. Exact window glass polygon masks (at 1344x756 native raw resolution)
    win_poly = np.zeros((h, w), dtype=np.float32)
    cv2.fillPoly(win_poly, [np.array([[0, 0], [235, 0], [230, 560], [0, 625]], dtype=np.int32)], 1.0)
    cv2.fillPoly(win_poly, [np.array([[220, 22], [462, 128], [462, 488], [220, 558]], dtype=np.int32)], 1.0)
    cv2.fillPoly(win_poly, [np.array([[460, 128], [568, 170], [568, 470], [460, 488]], dtype=np.int32)], 1.0)

    is_wood_frame = np.clip((r - b - 0.05) / 0.12, 0, 1) * np.clip((0.78 - lum) / 0.25, 0, 1)
    curtain_zone = np.zeros((h, w), dtype=np.float32)
    cv2.fillPoly(curtain_zone, [np.array([[0, 0], [118, 0], [108, 660], [0, 680]], dtype=np.int32)], 1.0)
    cv2.fillPoly(curtain_zone, [np.array([[502, 125], [625, 165], [630, 510], [510, 495]], dtype=np.int32)], 1.0)
    curtain_mask = curtain_zone * np.clip((0.26 - S) / 0.16, 0, 1) * np.clip((V - 0.42) / 0.25, 0, 1)
    curtain_mask = cv2.GaussianBlur(curtain_mask, (7, 7), 1.8)

    outdoor_mask = win_poly * (1.0 - is_wood_frame) * (1.0 - 0.85 * curtain_mask)
    outdoor_mask = cv2.GaussianBlur(outdoor_mask, (3, 3), 0.9)

    is_cloud = np.clip((0.22 - S) / 0.16, 0, 1) * np.clip((V - 0.62) / 0.22, 0, 1)
    is_foliage = np.clip((g - b + 0.01) / 0.10, 0, 1) * np.clip((g - r + 0.02) / 0.10, 0, 1) * np.clip((0.68 - yn) / 0.15 + 0.5, 0, 1)
    horizon_y = 308.0 + (xx - 300.0) * (-0.02)
    above_horizon = np.clip((horizon_y - yy) / 28.0 + 0.5, 0, 1)
    below_horizon = 1.0 - above_horizon

    # 2. Cozy mahogany twilight interior (preserves clear cream envelopes & wood grain)
    shadow_curve = np.power(np.clip(rgb, 0, 1), 1.18)
    tint_dark = np.array([0.52, 0.31, 0.33], dtype=np.float32)
    tint_mid = np.array([0.92, 0.62, 0.46], dtype=np.float32)
    w_mid = np.clip(lum * 1.35, 0, 1)[..., None]
    interior = shadow_curve * (tint_dark * (1.0 - w_mid) + tint_mid * w_mid) * 1.02

    is_env = np.clip((lum - 0.38) / 0.30, 0, 1) * np.clip((0.36 - S) / 0.20, 0, 1) * (1.0 - win_poly)
    interior += is_env[..., None] * np.array([0.095, 0.048, 0.016], dtype=np.float32)

    upper_shade = np.clip((0.40 - yn) / 0.40, 0, 1) * np.clip((xx - 540.0) / 300.0, 0, 1)
    interior = interior * (1.0 - 0.16 * upper_shade[..., None]) + np.array([0.11, 0.08, 0.18], dtype=np.float32) * (0.20 * upper_shade[..., None])

    # 3. Outdoor sky -> deep violet-rose zenith, apricot-coral mid sky, glowing gold ocean horizon
    t_sky = np.clip(yy / 315.0, 0, 1)[..., None]
    zenith = np.array([0.28, 0.20, 0.44], dtype=np.float32)
    mid_sky = np.array([0.88, 0.40, 0.36], dtype=np.float32)
    low_sky = np.array([1.00, 0.72, 0.40], dtype=np.float32)
    sky_grad = np.where(
        t_sky < 0.52,
        zenith * (1.0 - t_sky / 0.52) + mid_sky * (t_sky / 0.52),
        mid_sky * (1.0 - (t_sky - 0.52) / 0.48) + low_sky * ((t_sky - 0.52) / 0.48),
    )
    cloud_shade = np.clip((V - 0.65) / 0.30, 0, 1)[..., None]
    cloud_col = (
        np.array([0.62, 0.31, 0.39], dtype=np.float32) * (1.0 - cloud_shade)
        + np.array([1.00, 0.80, 0.52], dtype=np.float32) * cloud_shade
    )
    t_sea = np.clip((yy - 300.0) / 210.0, 0, 1)[..., None]
    sea_base = (
        np.array([0.98, 0.58, 0.38], dtype=np.float32) * (1.0 - t_sea * 0.82)
        + np.array([0.22, 0.20, 0.36], dtype=np.float32) * (t_sea * 0.82)
    )
    sparkle = np.clip((lum - 0.68) / 0.26, 0, 1) * below_horizon
    sea_out = sea_base * (0.45 + 0.85 * lum[..., None]) + sparkle[..., None] * np.array([0.95, 0.62, 0.24], dtype=np.float32)

    sky_out = sky_grad * (1.0 - 0.85 * is_cloud[..., None]) + cloud_col * (0.85 * is_cloud[..., None])
    outdoor_col = sky_out * above_horizon[..., None] + sea_out * below_horizon[..., None]

    sun_glow = np.exp(-(((xx - 275.0) / 150.0) ** 2 + ((yy - 295.0) / 95.0) ** 2))[..., None]
    outdoor_col = np.clip(outdoor_col + sun_glow * np.array([0.75, 0.44, 0.16], dtype=np.float32) * 0.55, 0, 1)

    pine_col = rgb * np.array([0.44, 0.32, 0.35], dtype=np.float32) + np.clip(lum - 0.45, 0, 1)[..., None] * np.array([0.55, 0.26, 0.08], dtype=np.float32)
    is_tree_final = np.clip(is_foliage * 1.15, 0, 1) * np.clip((yy - 245.0) / 40.0, 0, 1)
    outdoor_col = outdoor_col * (1.0 - is_tree_final[..., None] * 0.84) + pine_col * (is_tree_final[..., None] * 0.84)

    out = interior * (1.0 - outdoor_mask[..., None]) + outdoor_col * outdoor_mask[..., None]

    # 4. Warm backlit sheer linen curtains
    curtain_col = rgb * np.array([1.05, 0.72, 0.54], dtype=np.float32)
    curtain_rim = np.clip((lum - 0.65) / 0.28, 0, 1)[..., None] * np.array([0.40, 0.20, 0.08], dtype=np.float32)
    out = out * (1.0 - curtain_mask[..., None] * 0.85) + np.clip(curtain_col + curtain_rim, 0, 1) * (curtain_mask[..., None] * 0.85)

    # 5. Intensify physical sunlit floor patches (matching original window mullion shadows!)
    floor_zone = np.zeros((h, w), dtype=np.float32)
    cv2.fillPoly(floor_zone, [np.array([[470, 520], [990, 520], [1080, 756], [420, 756]], dtype=np.int32)], 1.0)
    floor_zone = cv2.GaussianBlur(floor_zone, (31, 31), 12)
    sun_patch = floor_zone * np.clip((lum - 0.42) / 0.30, 0, 1)
    out = soft_screen(out, sun_patch[..., None] * np.array([1.00, 0.56, 0.20], dtype=np.float32), 0.54)

    # 6. Long diagonal golden-amber sunset sunbeams across room
    ang = np.deg2rad(26.0)
    u = (xx - 290.0) * np.cos(ang) + (yy - 180.0) * np.sin(ang)
    v = -(xx - 290.0) * np.sin(ang) + (yy - 180.0) * np.cos(ang)
    ray_env = np.clip((u + 80.0) / 140.0, 0, 1) * np.exp(-np.clip(u, 0, None) / 680.0)
    ray_width = np.exp(-((v / 220.0) ** 2))
    ray_stripes = 0.55 + 0.45 * np.sin(v * 0.048) ** 2 + 0.25 * np.cos(v * 0.091 + 0.7) ** 2
    rays = ray_env * ray_width * np.clip(ray_stripes, 0, 1) * np.clip((1060.0 - xx) / 360.0, 0.12, 1.0)
    rays = cv2.GaussianBlur(rays, (21, 21), 7)
    out = soft_screen(out, rays[..., None] * np.array([1.00, 0.62, 0.25], dtype=np.float32), 0.28)

    # 7. Switch ON the brass banker desk lamp on the right counter (hood around 1112, 345)
    bulb_core = np.exp(-(((xx - 1110.0) / 32.0) ** 2 + ((yy - 361.0) / 10.0) ** 2) * 1.4)
    dy_lamp = yy - 358.0
    dx_lamp = xx - 1112.0
    cone_spread = 36.0 + np.clip(dy_lamp, 0, 220) * 0.92
    cone_mask = np.clip(dy_lamp / 14.0, 0, 1) * np.exp(-((dx_lamp / cone_spread) ** 2)) * np.exp(-np.clip(dy_lamp, 0, None) / 104.0)
    halo = np.exp(-(((xx - 1112.0) / 160.0) ** 2 + ((yy - 385.0) / 138.0) ** 2))
    desk_pool = np.exp(-(((xx - 1114.0) / 108.0) ** 2 + ((yy - 434.0) / 38.0) ** 2))
    out = soft_screen(out, cone_mask[..., None] * np.array([1.00, 0.72, 0.30], dtype=np.float32), 0.52)
    out = soft_screen(out, desk_pool[..., None] * np.array([1.00, 0.74, 0.34], dtype=np.float32), 0.38)
    out = soft_screen(out, halo[..., None] * np.array([1.00, 0.62, 0.24], dtype=np.float32), 0.26)
    out = np.clip(out + bulb_core[..., None] * np.array([1.05, 0.92, 0.62], dtype=np.float32), 0, 1)

    # 8. Floating golden dust motes — STRICTLY inside interior (never over distant sky clouds!)
    rng = np.random.default_rng(42)
    motes = np.zeros((h, w), dtype=np.float32)
    interior_only = np.clip(1.0 - outdoor_mask - 0.5 * curtain_mask, 0, 1)
    for _ in range(125):
        mx = int(rng.uniform(430, 1200))
        my = int(rng.uniform(130, 650))
        if interior_only[my, mx] < 0.75:
            continue
        intensity = rays[my, mx] * 1.4 + halo[my, mx] * 1.2
        if intensity > 0.20:
            rad = int(rng.choice([1, 2, 2, 3]))
            cv2.circle(motes, (mx, my), rad, float(rng.uniform(0.5, 1.0) * min(intensity, 1.0)), -1)
    motes = cv2.GaussianBlur(motes, (5, 5), 1.1) * interior_only
    out = np.clip(out + motes[..., None] * np.array([1.00, 0.80, 0.45], dtype=np.float32) * 0.72, 0, 1)

    # 9. Luminous halation bloom & gentle warm vignette
    out = add_bloom(out, threshold=0.68, sigma=18, strength=0.24, tint=(1.0, 0.88, 0.74))
    return apply_vignette(out, 0.16, center=(0.48, 0.48))


def build_qa_sheet(entries: list[Tuple[str, str, Path]], out_path: Path) -> None:
    cols, rows = 4, 2
    tw, th, bar = 640, 360, 56
    sheet = Image.new("RGB", (cols * tw, rows * (th + bar)), (18, 22, 32))
    draw = ImageDraw.Draw(sheet)
    try:
        font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 18)
        font_sub = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 14)
    except Exception:
        font = ImageFont.load_default()
        font_sub = font

    for idx, (label, note, path) in enumerate(entries):
        im = Image.open(path).convert("RGB").resize((tw, th), Image.Resampling.LANCZOS)
        cx, cy = (idx % cols) * tw, (idx // cols) * (th + bar)
        sheet.paste(im, (cx, cy))
        draw.rectangle([cx, cy + th, cx + tw, cy + th + bar], fill=(22, 27, 40))
        draw.rectangle([cx, cy + th, cx + tw, cy + th + 2], fill=(214, 173, 108))
        draw.text((cx + 12, cy + th + 8), label, fill=(248, 236, 206), font=font)
        draw.text((cx + 12, cy + th + 32), note, fill=(168, 186, 214), font=font_sub)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path, "PNG")


def main() -> None:
    jobs = [
        ("bg_post_office_ext_day", "src_post_office_ext_day.jpg", "ext_day", None, 11, "CC BY-SA 4.0 · Galvarez68"),
        ("bg_coastal_road_day", "src_coastal_road_day.jpg", "coastal_road", (0.0, 0.04, 1.0, 0.90), 22, "CC BY-SA 4.0 · Guillaume 1995"),
        ("bg_seaside_sunset", "src_seaside_sunset.jpg", "seaside_sunset", None, 33, "CC0 · HuntaWaerea"),
        ("bg_bakery_cafe", "src_bakery_cafe.jpg", "bakery_cafe", (0.0, 0.295, 0.668, 0.795), 44, "CC BY 4.0 · Hirho (cropped people-free)"),
        ("bg_observatory_night", "src_observatory_night.jpg", "observatory_night", (0.0, 0.04, 1.0, 0.95), 55, "CC BY-SA 4.0 · Astrobond"),
        ("bg_harbor_festival_night", "src_harbor_festival_night.jpg", "harbor_festival", (0.0, 0.0, 1.0, 0.815), 66, "CC BY 3.0 · Izunosuke (crowd-free bay)"),
    ]

    results = []

    # 1. Evening post office interior (geometry-locked relighting from native AI day raw)
    eve_src = RAW_DIR / "bg_post_office_int_day_raw.png"
    eve_out = OUT_DIR / "bg_post_office_int_evening.jpg"
    eve_rgb = transform_int_day_to_evening(eve_src)
    eve_bytes = save_bg_jpeg(fit_to_target(eve_rgb), eve_out)
    print(f"[OK] bg_post_office_int_evening.jpg : {TARGET_SIZE} | {eve_bytes:,} B | relit from day raw")
    results.append(("bg_post_office_int_evening", eve_bytes))

    # 2. Stylize the 6 CC0/CC-BY/CC-BY-SA Wikimedia backgrounds
    for bg_id, src_name, mode, crop_box, seed, _ in jobs:
        rgb = load_rgb_f32(SRC_DIR / src_name)
        if crop_box is not None:
            rgb = crop_norm(rgb, *crop_box)
        stylized = stylize_to_anime(rgb, mode=mode, seed=seed)
        pil_img = fit_to_target(stylized, TARGET_SIZE)
        out_path = OUT_DIR / f"{bg_id}.jpg"
        nbytes = save_bg_jpeg(pil_img, out_path)
        print(f"[OK] {bg_id}.jpg : {pil_img.size} | {nbytes:,} B | mode={mode}")
        results.append((bg_id, nbytes))

    # 3. Build 4x2 QA contact sheet containing ALL 8 backgrounds
    qa_entries = [
        ("bg_post_office_ext_day", "CC BY-SA 4.0 · stylized anime", OUT_DIR / "bg_post_office_ext_day.jpg"),
        ("bg_post_office_int_day", "Native AI (generate_image · untouched)", OUT_DIR / "bg_post_office_int_day.jpg"),
        ("bg_post_office_int_evening", "Relit from int_day_raw (lamp ON)", OUT_DIR / "bg_post_office_int_evening.jpg"),
        ("bg_coastal_road_day", "CC BY-SA 4.0 · Zamami coast road", OUT_DIR / "bg_coastal_road_day.jpg"),
        ("bg_seaside_sunset", "CC0 · lighthouse cliff sunset", OUT_DIR / "bg_seaside_sunset.jpg"),
        ("bg_bakery_cafe", "CC BY 4.0 · wood cafe (people-free crop)", OUT_DIR / "bg_bakery_cafe.jpg"),
        ("bg_observatory_night", "CC BY-SA 4.0 · Milky Way & Perseids", OUT_DIR / "bg_observatory_night.jpg"),
        ("bg_harbor_festival_night", "CC BY 3.0 · bay fireworks & stars", OUT_DIR / "bg_harbor_festival_night.jpg"),
    ]
    qa_path = RAW_DIR / "bg_qa_sheet.png"
    build_qa_sheet(qa_entries, qa_path)
    print(f"[OK] bg_qa_sheet.png : {qa_path.stat().st_size:,} B")


if __name__ == "__main__":
    main()
