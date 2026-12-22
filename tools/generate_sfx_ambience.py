#!/usr/bin/env python3
"""
Generate 4 seamless stereo looping ambience soundscapes and 10 crisp Foley/UI SFX
for 《夏末的星轨邮局》 (Starlight Post Office at Summer's End).

Pure Python synthesis (wave + math + random) -> ffmpeg mastering to stereo 44.1 kHz
Ogg Vorbis (or Opus fallback).
"""

from __future__ import annotations

import math
import random
import shutil
import struct
import subprocess
import sys
import wave
from pathlib import Path
from typing import List, Tuple

PROJECT_ROOT = Path("/home/antigravity/starlight-post-office")
AMB_DIR = PROJECT_ROOT / "game" / "assets" / "audio" / "ambience"
SFX_DIR = PROJECT_ROOT / "game" / "assets" / "audio" / "sfx"
WORK_DIR = Path("/home/antigravity/.gemini/jetski/brain/96b24b169de82efa2aadfee5b9c09526/scratch/sfx_build")

SR = 44100


# ---------------------------------------------------------------------------
# DSP Building Blocks (Pure Python)
# ---------------------------------------------------------------------------

class PinkNoise:
    """Paul Kellet's refined pink-noise filter."""

    def __init__(self, rng: random.Random):
        self.rng = rng
        self.b0 = self.b1 = self.b2 = self.b3 = self.b4 = self.b5 = self.b6 = 0.0

    def next(self) -> float:
        w = self.rng.uniform(-1.0, 1.0)
        self.b0 = 0.99886 * self.b0 + w * 0.0555179
        self.b1 = 0.99332 * self.b1 + w * 0.0750759
        self.b2 = 0.96900 * self.b2 + w * 0.1538520
        self.b3 = 0.86650 * self.b3 + w * 0.3104856
        self.b4 = 0.55000 * self.b4 + w * 0.5329522
        self.b5 = -0.7616 * self.b5 - w * 0.0168980
        out = self.b0 + self.b1 + self.b2 + self.b3 + self.b4 + self.b5 + self.b6 + w * 0.5362
        self.b6 = w * 0.115926
        return out * 0.11


class OnePoleLP:
    def __init__(self, cutoff_hz: float):
        self.y = 0.0
        self.set_cutoff(cutoff_hz)

    def set_cutoff(self, cutoff_hz: float) -> None:
        fc = max(10.0, min(SR * 0.45, cutoff_hz))
        x = math.exp(-2.0 * math.pi * fc / SR)
        self.a = 1.0 - x
        self.b = x

    def process(self, x: float) -> float:
        self.y = self.a * x + self.b * self.y
        return self.y


class OnePoleHP:
    def __init__(self, cutoff_hz: float):
        self.lp = OnePoleLP(cutoff_hz)

    def process(self, x: float) -> float:
        return x - self.lp.process(x)


class BiquadBP:
    """Constant-skirt bandpass filter for natural wood/paper/insect resonance."""

    def __init__(self, center_hz: float, q: float = 1.5):
        self.x1 = self.x2 = self.y1 = self.y2 = 0.0
        self.set_params(center_hz, q)

    def set_params(self, center_hz: float, q: float) -> None:
        fc = max(30.0, min(SR * 0.45, center_hz))
        w0 = 2.0 * math.pi * fc / SR
        alpha = math.sin(w0) / (2.0 * max(0.1, q))
        b0 = alpha
        b1 = 0.0
        b2 = -alpha
        a0 = 1.0 + alpha
        a1 = -2.0 * math.cos(w0)
        a2 = 1.0 - alpha
        self.b0 = b0 / a0
        self.b1 = b1 / a0
        self.b2 = b2 / a0
        self.a1 = a1 / a0
        self.a2 = a2 / a0

    def process(self, x: float) -> float:
        y = self.b0 * x + self.b1 * self.x1 + self.b2 * self.x2 - self.a1 * self.y1 - self.a2 * self.y2
        self.x2 = self.x1
        self.x1 = x
        self.y2 = self.y1
        self.y1 = y
        return y


def seamless_loop_crossfade(left: List[float], right: List[float],
                            xfade_sec: float = 2.0) -> Tuple[List[float], List[float]]:
    """Equal-power wrap-around crossfade so looping end->start is completely seamless."""
    xf = min(int(xfade_sec * SR), len(left) // 4)
    out_len = len(left) - xf
    ol = left[:out_len]
    or_ = right[:out_len]
    for i in range(xf):
        t = i / xf
        # Equal-power fade curves
        fade_in = math.sin(t * math.pi * 0.5)
        fade_out = math.cos(t * math.pi * 0.5)
        ol[i] = ol[i] * fade_in + left[out_len + i] * fade_out
        or_[i] = or_[i] * fade_in + right[out_len + i] * fade_out
    return ol, or_


def write_stereo_wav(path: Path, left: List[float], right: List[float], target_peak: float = 0.85) -> None:
    peak = max(1e-6, max((abs(x) for x in left), default=0.0), max((abs(x) for x in right), default=0.0))
    scale = target_peak / peak
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        buf = bytearray()
        for l_s, r_s in zip(left, right):
            li = max(-32767, min(32767, int(l_s * scale * 32767)))
            ri = max(-32767, min(32767, int(r_s * scale * 32767)))
            buf.extend(struct.pack("<hh", li, ri))
        wf.writeframes(bytes(buf))


def detect_ogg_codec() -> List[str]:
    res = subprocess.run(["ffmpeg", "-encoders"], capture_output=True, text=True, check=False)
    out = res.stdout or ""
    if "libvorbis" in out:
        return ["-c:a", "libvorbis", "-q:a", "5"]
    if "libopus" in out:
        return ["-c:a", "libopus", "-b:a", "128k"]
    return ["-c:a", "vorbis", "-strict", "-2", "-q:a", "5"]


def master_ogg(wav_path: Path, out_path: Path, af: str, codec_args: List[str]) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-i", str(wav_path),
        "-af", af,
        "-ar", str(SR),
        "-ac", "2",
        *codec_args,
        str(out_path),
    ]
    subprocess.run(cmd, check=True)
    if wav_path.exists():
        wav_path.unlink()
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(out_path)],
        capture_output=True, text=True, check=True
    )
    dur = float(probe.stdout.strip())
    kb = out_path.stat().st_size / 1024.0
    print(f"[DONE] {out_path.name:28s} {dur:5.2f}s | {kb:6.1f} KB")


# ---------------------------------------------------------------------------
# 4 Stereo Looping Ambience Soundscapes (18-24s final duration)
# ---------------------------------------------------------------------------

def gen_amb_sea_cicadas() -> Tuple[List[float], List[float]]:
    """Gentle ocean waves rolling onto shore + distant soft warm Japanese summer cicada shimmer."""
    dur = 24.0  # 22.0s after 2.0s crossfade
    n = int(dur * SR)
    rng_l = random.Random(201)
    rng_r = random.Random(202)
    pn_l, pn_r = PinkNoise(rng_l), PinkNoise(rng_r)
    pn_ci = PinkNoise(random.Random(203))
    lp_l, lp_r = OnePoleLP(420.0), OnePoleLP(420.0)
    bp_foam_l, bp_foam_r = BiquadBP(1150.0, 0.7), BiquadBP(1220.0, 0.7)
    bp_ci_l, bp_ci_r = BiquadBP(4100.0, 2.2), BiquadBP(4450.0, 2.4)
    lp_ci_l, lp_ci_r = OnePoleLP(6200.0), OnePoleLP(6000.0)

    left = [0.0] * n
    right = [0.0] * n

    for i in range(n):
        t = i / SR
        # Rolling ocean swell (~0.145 Hz = 6.9s per wave, slight stereo phase offset)
        wave_l = 0.5 + 0.5 * math.sin(2.0 * math.pi * 0.145 * t - 0.3)
        wave_r = 0.5 + 0.5 * math.sin(2.0 * math.pi * 0.145 * t + 0.25)
        swell_l = (wave_l ** 2.2)
        swell_r = (wave_r ** 2.2)
        # Subtle second swell harmonic
        swell_l = 0.72 * swell_l + 0.28 * (0.5 + 0.5 * math.sin(2.0 * math.pi * 0.085 * t + 1.1)) ** 1.6
        swell_r = 0.72 * swell_r + 0.28 * (0.5 + 0.5 * math.sin(2.0 * math.pi * 0.085 * t + 1.4)) ** 1.6

        if i % 64 == 0:
            lp_l.set_cutoff(240.0 + 520.0 * swell_l)
            lp_r.set_cutoff(240.0 + 520.0 * swell_r)

        nl = pn_l.next()
        nr = pn_r.next()
        sea_l = lp_l.process(nl) * (0.35 + 0.95 * swell_l) + bp_foam_l.process(nl) * (0.12 * swell_l ** 2)
        sea_r = lp_r.process(nr) * (0.35 + 0.95 * swell_r) + bp_foam_r.process(nr) * (0.12 * swell_r ** 2)

        # Distant pleasant Japanese aburazemi/minminzemi shimmer (warm AM-modulated band, NOT harsh!)
        ci_raw = pn_ci.next()
        ci_env_l = 0.55 + 0.45 * math.sin(2.0 * math.pi * 0.22 * t)
        ci_env_r = 0.55 + 0.45 * math.sin(2.0 * math.pi * 0.19 * t + 1.3)
        flutter_l = 0.72 + 0.28 * math.sin(2.0 * math.pi * 24.0 * t + 0.5 * math.sin(2.0 * math.pi * 3.1 * t))
        flutter_r = 0.72 + 0.28 * math.sin(2.0 * math.pi * 21.5 * t + 0.6 * math.sin(2.0 * math.pi * 2.7 * t))
        ci_l = lp_ci_l.process(bp_ci_l.process(ci_raw)) * 0.22 * ci_env_l * flutter_l
        ci_r = lp_ci_r.process(bp_ci_r.process(ci_raw)) * 0.20 * ci_env_r * flutter_r

        left[i] = sea_l * 0.95 + ci_l * 0.48
        right[i] = sea_r * 0.95 + ci_r * 0.48

    return seamless_loop_crossfade(left, right, xfade_sec=2.0)


def gen_amb_post_office() -> Tuple[List[float], List[float]]:
    """Warm cozy wooden room tone + faint rhythmic antique wall clock tick-tock + gentle breeze."""
    dur = 22.0  # 20.0s exact integer ticks after 2.0s crossfade!
    n = int(dur * SR)
    rng_l = random.Random(204)
    rng_r = random.Random(205)
    pn_l, pn_r = PinkNoise(rng_l), PinkNoise(rng_r)
    lp_room_l, lp_room_r = OnePoleLP(260.0), OnePoleLP(250.0)
    bp_wind_l, bp_wind_r = BiquadBP(520.0, 1.3), BiquadBP(480.0, 1.3)

    left = [0.0] * n
    right = [0.0] * n

    for i in range(n):
        t = i / SR
        # Warm wooden room bed
        rl = lp_room_l.process(pn_l.next()) * 0.48
        rr = lp_room_r.process(pn_r.next()) * 0.48
        # Gentle breeze sweeping past hillside window eaves
        breeze_l = 0.35 + 0.65 * (0.5 + 0.5 * math.sin(2.0 * math.pi * 0.10 * t)) ** 2.4
        breeze_r = 0.35 + 0.65 * (0.5 + 0.5 * math.sin(2.0 * math.pi * 0.10 * t + 0.5)) ** 2.4
        wl = bp_wind_l.process(pn_l.next()) * 0.18 * breeze_l
        wr = bp_wind_r.process(pn_r.next()) * 0.18 * breeze_r
        left[i] = rl + wl
        right[i] = rr + wr

    # Soft antique wooden clock tick-tock (every 1.0s, subtle pan slightly right of center)
    rng_t = random.Random(206)
    for sec in range(22):
        is_tick = (sec % 2 == 0)
        start_i = sec * SR + int(0.15 * SR)
        click_len = int(0.065 * SR)
        f1 = 1480.0 if is_tick else 1160.0
        f2 = 3120.0 if is_tick else 2580.0
        gain = 0.19 if is_tick else 0.15
        for k in range(click_len):
            idx = start_i + k
            if idx >= n:
                break
            dt = k / SR
            env = math.exp(-dt * 95.0)
            wood = (
                0.70 * math.sin(2.0 * math.pi * f1 * dt) * math.exp(-dt * 55.0)
                + 0.30 * math.sin(2.0 * math.pi * f2 * dt) * math.exp(-dt * 140.0)
                + 0.15 * rng_t.uniform(-1.0, 1.0) * math.exp(-dt * 240.0)
            )
            val = wood * env * gain
            left[idx] += val * 0.42
            right[idx] += val * 0.68

    # Gentle distant wood creak/settle once midway
    creak_i = int(8.6 * SR)
    for k in range(int(0.45 * SR)):
        dt = k / SR
        env = math.sin(math.pi * dt / 0.45) ** 2
        val = 0.04 * env * math.sin(2.0 * math.pi * (190.0 + 35.0 * math.sin(18.0 * dt)) * dt)
        left[creak_i + k] += val * 0.7
        right[creak_i + k] += val * 0.3

    return seamless_loop_crossfade(left, right, xfade_sec=2.0)


def gen_amb_summer_rain() -> Tuple[List[float], List[float]]:
    """Soothing lush summer rainfall on wooden eaves: layered pink/brown wash + organic droplets."""
    dur = 23.0  # 21.0s seamless loop
    n = int(dur * SR)
    rng_l = random.Random(207)
    rng_r = random.Random(208)
    pn_l, pn_r = PinkNoise(rng_l), PinkNoise(rng_r)
    lp_heavy_l, lp_heavy_r = OnePoleLP(1850.0), OnePoleLP(1750.0)
    bp_eave_l, bp_eave_r = BiquadBP(860.0, 0.8), BiquadBP(940.0, 0.8)
    hp_air_l, hp_air_r = OnePoleHP(3600.0), OnePoleHP(3800.0)
    lp_air_l, lp_air_r = OnePoleLP(8200.0), OnePoleLP(8200.0)

    left = [0.0] * n
    right = [0.0] * n

    for i in range(n):
        t = i / SR
        # Gentle ebb-and-flow intensity breathing
        mod = 0.88 + 0.12 * math.sin(2.0 * math.pi * 0.09 * t)
        nl = pn_l.next()
        nr = pn_r.next()
        bed_l = (lp_heavy_l.process(nl) * 0.68
                 + bp_eave_l.process(nl) * 0.42
                 + lp_air_l.process(hp_air_l.process(nl)) * 0.24) * mod
        bed_r = (lp_heavy_r.process(nr) * 0.68
                 + bp_eave_r.process(nr) * 0.42
                 + lp_air_r.process(hp_air_r.process(nr)) * 0.24) * mod
        left[i] = bed_l
        right[i] = bed_r

    # Add cozy individual eaves water drops (hollow wooden plinks + splash wisps)
    rng_d = random.Random(209)
    n_drops = 140
    for _ in range(n_drops):
        start_i = rng_d.randint(0, n - int(0.15 * SR))
        pan = rng_d.uniform(0.12, 0.88)
        f0 = rng_d.uniform(620.0, 1950.0)
        amp = rng_d.uniform(0.035, 0.115)
        dlen = int(rng_d.uniform(0.025, 0.08) * SR)
        for k in range(dlen):
            dt = k / SR
            # Subtle upward chirp of a bubble/droplet
            f = f0 * (1.0 + 0.85 * dt / (dlen / SR))
            env = math.sin(min(1.0, dt * 450.0) * math.pi * 0.5) * math.exp(-dt * 65.0)
            drop = math.sin(2.0 * math.pi * f * dt) * env * amp
            left[start_i + k] += drop * math.cos(pan * math.pi * 0.5)
            right[start_i + k] += drop * math.sin(pan * math.pi * 0.5)

    return seamless_loop_crossfade(left, right, xfade_sec=2.0)


def gen_amb_night_crickets() -> Tuple[List[float], List[float]]:
    """Quiet coastal evening breeze + authentic soft rhythmic Japanese bell-cricket (suzumushi) chirps."""
    dur = 22.0  # 20.0s seamless loop
    n = int(dur * SR)
    rng_l = random.Random(210)
    rng_r = random.Random(211)
    pn_l, pn_r = PinkNoise(rng_l), PinkNoise(rng_r)
    lp_l, lp_r = OnePoleLP(340.0), OnePoleLP(340.0)
    bp_l, bp_r = BiquadBP(780.0, 1.1), BiquadBP(740.0, 1.1)

    left = [0.0] * n
    right = [0.0] * n

    for i in range(n):
        t = i / SR
        swell = 0.55 + 0.45 * math.sin(2.0 * math.pi * 0.11 * t)
        nl = pn_l.next()
        nr = pn_r.next()
        left[i] = lp_l.process(nl) * 0.36 + bp_l.process(nl) * 0.08 * swell
        right[i] = lp_r.process(nr) * 0.36 + bp_r.process(nr) * 0.08 * swell

    # Multiple distant suzumushi ("rin-rin-rin...") bell crickets panned gently in stereo
    crickets = [
        # (freq_hz, pan, period_s, offset_s, pulses, amp)
        (4320.0, 0.25, 2.75, 0.20, 9, 0.095),
        (4580.0, 0.78, 3.15, 1.40, 8, 0.082),
        (4150.0, 0.52, 4.10, 0.85, 11, 0.060),
    ]
    for freq, pan, period, offset, pulses, amp in crickets:
        gl = math.cos(pan * math.pi * 0.5)
        gr = math.sin(pan * math.pi * 0.5)
        t_start = offset
        while t_start < dur - 1.0:
            for p in range(pulses):
                pt = t_start + p * 0.046
                si = int(pt * SR)
                plen = int(0.036 * SR)
                if si + plen >= n:
                    break
                # Natural bell-like rise/fall across the "rin-rin" phrase
                phrase_env = math.sin(math.pi * (p + 0.5) / pulses) ** 0.7
                for k in range(plen):
                    dt = k / SR
                    p_env = math.sin(math.pi * dt / (plen / SR)) ** 1.4
                    sig = (
                        0.82 * math.sin(2.0 * math.pi * freq * dt)
                        + 0.18 * math.sin(2.0 * math.pi * freq * 2.0 * dt)
                    ) * p_env * phrase_env * amp
                    left[si + k] += sig * gl
                    right[si + k] += sig * gr
            t_start += period

    return seamless_loop_crossfade(left, right, xfade_sec=2.0)


# ---------------------------------------------------------------------------
# 10 Crisp Foley / UI SFX
# ---------------------------------------------------------------------------

def gen_sfx_ui_hover() -> Tuple[List[float], List[float]]:
    """0.08s soft delicate wooden/paper tick."""
    n = int(0.08 * SR)
    rng = random.Random(301)
    bp = BiquadBP(2400.0, 2.5)
    left = [0.0] * n
    right = [0.0] * n
    for i in range(n):
        t = i / SR
        env = math.exp(-t * 95.0)
        tone = math.sin(2.0 * math.pi * 920.0 * t) * math.exp(-t * 110.0) * 0.55
        tick = bp.process(rng.uniform(-1.0, 1.0)) * math.exp(-t * 160.0) * 0.5
        s = (tone + tick) * env
        left[i] = s * 0.96
        right[i] = s
    return left, right


def gen_sfx_ui_click() -> Tuple[List[float], List[float]]:
    """0.14s warm crisp stationery tap + subtle crystalline chime."""
    n = int(0.14 * SR)
    rng = random.Random(302)
    bp = BiquadBP(1800.0, 1.8)
    left = [0.0] * n
    right = [0.0] * n
    for i in range(n):
        t = i / SR
        tap = (
            math.sin(2.0 * math.pi * 640.0 * t) * math.exp(-t * 68.0) * 0.45
            + bp.process(rng.uniform(-1.0, 1.0)) * math.exp(-t * 140.0) * 0.55
        )
        chime = (
            math.sin(2.0 * math.pi * 1318.5 * t) * 0.35
            + math.sin(2.0 * math.pi * 1975.5 * t) * 0.15
        ) * math.exp(-t * 28.0) * min(1.0, t * 400.0)
        left[i] = tap + chime * 0.92
        right[i] = tap + chime * 1.05
    return left, right


def gen_sfx_page_turn() -> Tuple[List[float], List[float]]:
    """0.45s crisp paper rustle envelope-shaped filtered noise."""
    n = int(0.45 * SR)
    rng_l = random.Random(303)
    rng_r = random.Random(304)
    bp_l = BiquadBP(2600.0, 1.2)
    bp_r = BiquadBP(3100.0, 1.2)
    hp_l = OnePoleHP(900.0)
    hp_r = OnePoleHP(900.0)
    left = [0.0] * n
    right = [0.0] * n
    for i in range(n):
        t = i / SR
        u = t / 0.45
        # Two subtle motions: lift edge + sweep fold
        e1 = math.exp(-((u - 0.18) / 0.10) ** 2) * 0.55
        e2 = math.exp(-((u - 0.55) / 0.22) ** 2) * 0.95
        env = e1 + e2
        if i % 64 == 0:
            bp_l.set_params(1800.0 + 2600.0 * u, 1.1)
            bp_r.set_params(2100.0 + 2500.0 * u, 1.1)
        # Gentle L -> R page sweep stereo image
        pan = 0.25 + 0.55 * u
        nl = bp_l.process(hp_l.process(rng_l.uniform(-1.0, 1.0))) * env
        nr = bp_r.process(hp_r.process(rng_r.uniform(-1.0, 1.0))) * env
        left[i] = nl * math.cos(pan * math.pi * 0.5) * 1.2
        right[i] = nr * math.sin(pan * math.pi * 0.5) * 1.2
    return left, right


def gen_sfx_envelope() -> Tuple[List[float], List[float]]:
    """0.55s wax-seal crack + gentle crisp paper slip slide."""
    n = int(0.55 * SR)
    rng = random.Random(305)
    bp_crack = BiquadBP(3400.0, 2.2)
    bp_slide = BiquadBP(2200.0, 1.4)
    left = [0.0] * n
    right = [0.0] * n
    for i in range(n):
        t = i / SR
        # Sharp brittle wax crack around 0.04s and tiny secondary snap at 0.075s
        c1 = math.exp(-((t - 0.040) / 0.004) ** 2)
        c2 = math.exp(-((t - 0.072) / 0.003) ** 2) * 0.55
        crack = bp_crack.process(rng.uniform(-1.0, 1.0)) * (c1 + c2) * 1.45
        # Smooth letter slide 0.14s -> 0.50s
        if i % 64 == 0:
            bp_slide.set_params(1400.0 + 1800.0 * (t / 0.55), 1.3)
        slide_env = math.exp(-((t - 0.30) / 0.11) ** 2) * 0.72
        slide = bp_slide.process(rng.uniform(-1.0, 1.0)) * slide_env
        left[i] = crack * 0.95 + slide * 0.85
        right[i] = crack * 1.0 + slide * 1.05
    return left, right


def gen_sfx_door_chime() -> Tuple[List[float], List[float]]:
    """1.6s charming brass shop/post-office entrance bell chime (warm major triad)."""
    n = int(1.6 * SR)
    left = [0.0] * n
    right = [0.0] * n
    # Three delicate brass tubes swinging open: E5 -> G#5 -> B5 -> E6 gentle cascade
    hits = [
        (0.00, 659.25, 0.32, 0.65),
        (0.11, 830.61, 0.65, 0.58),
        (0.24, 987.77, 0.52, 0.52),
        (0.42, 1318.51, 0.45, 0.44),
    ]
    partials = [(1.0, 1.0, 1.0), (2.0, 0.36, 1.8), (2.756, 0.22, 2.7), (4.0, 0.12, 4.0)]
    for t0, f0, pan, amp in hits:
        si = int(t0 * SR)
        gl = math.cos(pan * math.pi * 0.5)
        gr = math.sin(pan * math.pi * 0.5)
        for i in range(si, n):
            dt = (i - si) / SR
            atk = min(1.0, dt * 380.0)
            sig = 0.0
            for pmul, pamp, pdec in partials:
                sig += pamp * math.sin(2.0 * math.pi * f0 * pmul * dt) * math.exp(-dt * 2.6 * pdec)
            sig *= atk * amp
            left[i] += sig * gl
            right[i] += sig * gr
    return left, right


def gen_sfx_bike_bell() -> Tuple[List[float], List[float]]:
    """1.1s crisp bright double vintage bicycle bell ('chirin-chirin!')."""
    n = int(1.1 * SR)
    left = [0.0] * n
    right = [0.0] * n
    # Two brisk metallic thumb flicks
    rings = [(0.02, 2093.0, 0.72), (0.28, 2110.0, 0.78)]
    partials = [(1.0, 1.0, 1.0), (2.01, 0.48, 1.5), (2.98, 0.24, 2.4), (4.18, 0.14, 3.5)]
    for t0, f0, amp in rings:
        si = int(t0 * SR)
        for i in range(si, n):
            dt = (i - si) / SR
            atk = min(1.0, dt * 700.0)
            # Authentic tiny metallic tremolo of a brass bicycle dome
            shimmer = 0.85 + 0.15 * math.sin(2.0 * math.pi * 19.0 * dt)
            sig = 0.0
            for pmul, pamp, pdec in partials:
                sig += pamp * math.sin(2.0 * math.pi * f0 * pmul * dt) * math.exp(-dt * 3.8 * pdec)
            val = sig * atk * shimmer * amp
            left[i] += val * 0.88
            right[i] += val * 1.0
    return left, right


def gen_sfx_fireworks() -> Tuple[List[float], List[float]]:
    """2.8s soft rising whistle -> warm blooming harbor burst -> crackling sparkle tail."""
    n = int(2.8 * SR)
    rng_l = random.Random(306)
    rng_r = random.Random(307)
    pn_l, pn_r = PinkNoise(rng_l), PinkNoise(rng_r)
    lp_boom_l, lp_boom_r = OnePoleLP(240.0), OnePoleLP(230.0)
    bp_wh = BiquadBP(1500.0, 3.0)
    left = [0.0] * n
    right = [0.0] * n

    # 1. Soft rising whistle (0.0 -> 0.82s)
    phase = 0.0
    for i in range(int(0.84 * SR)):
        t = i / SR
        u = t / 0.84
        freq = 620.0 + 1350.0 * (u ** 1.3)
        phase += 2.0 * math.pi * freq / SR
        env = math.sin(math.pi * u) ** 0.7 * 0.24
        if i % 64 == 0:
            bp_wh.set_params(freq, 2.5)
        w = (0.72 * math.sin(phase) + 0.28 * bp_wh.process(rng_l.uniform(-1.0, 1.0))) * env
        left[i] += w * 0.72
        right[i] += w * 0.82

    # 2. Warm distant blooming burst (0.85s)
    burst_i = int(0.85 * SR)
    for i in range(burst_i, n):
        dt = (i - burst_i) / SR
        env = min(1.0, dt * 65.0) * math.exp(-dt * 2.2)
        bl = lp_boom_l.process(pn_l.next()) * env * 1.9
        br = lp_boom_r.process(pn_r.next()) * env * 1.9
        sub = math.sin(2.0 * math.pi * (88.0 - 38.0 * min(1.0, dt * 2.0)) * dt) * math.exp(-dt * 4.5) * 0.52
        left[i] += bl + sub
        right[i] += br + sub

    # 3. Delicate glittering crackle tail (0.95s -> 2.55s)
    rng_c = random.Random(308)
    for _ in range(95):
        ci = rng_c.randint(int(0.95 * SR), int(2.55 * SR))
        pan = rng_c.uniform(0.15, 0.85)
        u = (ci / SR - 0.95) / 1.6
        amp = rng_c.uniform(0.06, 0.22) * (1.0 - 0.55 * u)
        clen = int(rng_c.uniform(0.008, 0.025) * SR)
        for k in range(clen):
            if ci + k >= n:
                break
            dt = k / SR
            sp = rng_c.uniform(-1.0, 1.0) * math.exp(-dt * 210.0) * amp
            left[ci + k] += sp * math.cos(pan * math.pi * 0.5)
            right[ci + k] += sp * math.sin(pan * math.pi * 0.5)

    return left, right


def gen_sfx_shooting_star() -> Tuple[List[float], List[float]]:
    """1.8s shimmering celestial descending harp/glissando sparkle."""
    n = int(1.8 * SR)
    # D major 9 pentatonic starry cascade descending across the stereo sky!
    freqs = [2349.3, 2217.5, 1975.5, 1760.0, 1480.0, 1318.5, 1174.7, 987.8, 880.0, 740.0, 587.3]
    left = [0.0] * n
    right = [0.0] * n
    for idx, f in enumerate(freqs):
        t0 = idx * 0.072
        si = int(t0 * SR)
        pan = 0.14 + 0.72 * (idx / (len(freqs) - 1))
        gl = math.cos(pan * math.pi * 0.5)
        gr = math.sin(pan * math.pi * 0.5)
        amp = 0.26 * (1.0 - 0.03 * idx)
        for i in range(si, n):
            dt = (i - si) / SR
            atk = min(1.0, dt * 320.0)
            sig = (
                0.76 * math.sin(2.0 * math.pi * f * dt)
                + 0.18 * math.sin(2.0 * math.pi * f * 2.0 * dt) * math.exp(-dt * 4.0)
                + 0.06 * math.sin(2.0 * math.pi * f * 3.0 * dt) * math.exp(-dt * 7.0)
            ) * atk * math.exp(-dt * 2.9) * amp
            left[i] += sig * gl
            right[i] += sig * gr
    # Add whispery airy comet tail
    rng = random.Random(309)
    bp = BiquadBP(4800.0, 1.5)
    for i in range(n):
        t = i / SR
        env = math.sin(math.pi * min(1.0, t / 1.4)) ** 2 * math.exp(-t * 1.4) * 0.055
        if i % 64 == 0:
            bp.set_params(6800.0 - 3800.0 * (t / 1.8), 1.6)
        w = bp.process(rng.uniform(-1.0, 1.0)) * env
        left[i] += w * (1.0 - 0.4 * (t / 1.8))
        right[i] += w * (0.6 + 0.4 * (t / 1.8))
    return left, right


def gen_sfx_heartbeat() -> Tuple[List[float], List[float]]:
    """1.2s soft warm muffled double lub-dub low pulse."""
    n = int(1.2 * SR)
    lp = OnePoleLP(160.0)
    left = [0.0] * n
    right = [0.0] * n
    pulses = [
        (0.08, 62.0, 42.0, 0.92, 0.24),  # lub
        (0.32, 56.0, 38.0, 0.72, 0.20),  # dub
    ]
    for t0, f_hi, f_lo, amp, dur in pulses:
        si = int(t0 * SR)
        plen = int(dur * SR)
        phase = 0.0
        for k in range(plen):
            if si + k >= n:
                break
            dt = k / SR
            u = dt / dur
            freq = f_hi + (f_lo - f_hi) * u
            phase += 2.0 * math.pi * freq / SR
            env = math.sin(math.pi * u) ** 1.35 * math.exp(-dt * 4.2)
            raw = (math.sin(phase) + 0.28 * math.sin(phase * 2.0)) * env * amp
            s = lp.process(raw)
            left[si + k] += s
            right[si + k] += s
    return left, right


def gen_sfx_achievement() -> Tuple[List[float], List[float]]:
    """1.7s uplifting pure-love music-box/glockenspiel harmonic arpeggio chord (Dmaj9)."""
    n = int(1.7 * SR)
    notes = [
        (0.00, 587.33, 0.35, 0.36),  # D5
        (0.09, 739.99, 0.45, 0.36),  # F#5
        (0.18, 880.00, 0.55, 0.38),  # A5
        (0.27, 1108.73, 0.62, 0.40), # C#6
        (0.38, 1318.51, 0.72, 0.42), # E6 (sparkling 9th!)
        (0.50, 1479.98, 0.50, 0.48), # F#6 glow!
    ]
    left = [0.0] * n
    right = [0.0] * n
    for t0, f, pan, amp in notes:
        si = int(t0 * SR)
        gl = math.cos(pan * math.pi * 0.5)
        gr = math.sin(pan * math.pi * 0.5)
        for i in range(si, n):
            dt = (i - si) / SR
            atk = min(1.0, dt * 500.0)
            sig = (
                0.78 * math.sin(2.0 * math.pi * f * dt) * math.exp(-dt * 2.5)
                + 0.16 * math.sin(2.0 * math.pi * f * 2.0 * dt) * math.exp(-dt * 4.8)
                + 0.08 * math.sin(2.0 * math.pi * f * 3.0 * dt) * math.exp(-dt * 7.2)
            ) * atk * amp
            left[i] += sig * gl
            right[i] += sig * gr
    return left, right


def main() -> int:
    if shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None:
        print("ERROR: ffmpeg/ffprobe not found!", file=sys.stderr)
        return 1

    WORK_DIR.mkdir(parents=True, exist_ok=True)
    codec_args = detect_ogg_codec()

    amb_jobs = [
        ("amb_sea_cicadas.ogg", gen_amb_sea_cicadas),
        ("amb_post_office.ogg", gen_amb_post_office),
        ("amb_summer_rain.ogg", gen_amb_summer_rain),
        ("amb_night_crickets.ogg", gen_amb_night_crickets),
    ]
    print("--- Generating 4 Stereo Looping Ambience Tracks ---")
    for fname, fn in amb_jobs:
        l_ch, r_ch = fn()
        wav = WORK_DIR / f"{Path(fname).stem}.wav"
        write_stereo_wav(wav, l_ch, r_ch, target_peak=0.80)
        af = "highpass=f=30,lowpass=f=12500,loudnorm=I=-24:TP=-2.0:LRA=9"
        master_ogg(wav, AMB_DIR / fname, af, codec_args)

    sfx_jobs = [
        ("sfx_ui_hover.ogg", gen_sfx_ui_hover, 0.01, 0.02, -20),
        ("sfx_ui_click.ogg", gen_sfx_ui_click, 0.005, 0.03, -17),
        ("sfx_page_turn.ogg", gen_sfx_page_turn, 0.01, 0.05, -18),
        ("sfx_envelope.ogg", gen_sfx_envelope, 0.005, 0.05, -17),
        ("sfx_door_chime.ogg", gen_sfx_door_chime, 0.005, 0.25, -16),
        ("sfx_bike_bell.ogg", gen_sfx_bike_bell, 0.005, 0.18, -16),
        ("sfx_fireworks.ogg", gen_sfx_fireworks, 0.01, 0.30, -16),
        ("sfx_shooting_star.ogg", gen_sfx_shooting_star, 0.01, 0.28, -16),
        ("sfx_heartbeat.ogg", gen_sfx_heartbeat, 0.01, 0.12, -16),
        ("sfx_achievement.ogg", gen_sfx_achievement, 0.005, 0.28, -16),
    ]
    print("--- Generating 10 Crisp Foley / UI SFX ---")
    for fname, fn, fin, fout, lufs in sfx_jobs:
        l_ch, r_ch = fn()
        dur = len(l_ch) / SR
        wav = WORK_DIR / f"{Path(fname).stem}.wav"
        write_stereo_wav(wav, l_ch, r_ch, target_peak=0.84)
        fade_st = max(0.01, dur - fout)
        # Note: loudnorm can mis-measure super-short (<0.4s) clips, so use safe fixed headroom + peak limiter
        if dur < 0.6:
            # Target gentle headroom for hover vs tactile clicks/foley without Vorbis overshoot
            vol_db = -1.5 if fname != "sfx_ui_hover.ogg" else 2.5
            af = (f"volume={vol_db:.1f}dB,"
                  f"afade=t=in:st=0:d={fin:.3f},"
                  f"afade=t=out:st={fade_st:.3f}:d={fout:.3f},"
                  "alimiter=limit=0.72:level=disabled")
        else:
            af = (f"afade=t=in:st=0:d={fin:.3f},"
                  f"afade=t=out:st={fade_st:.3f}:d={fout:.3f},"
                  f"loudnorm=I={lufs}:TP=-1.5:LRA=11")
        master_ogg(wav, SFX_DIR / fname, af, codec_args)

    print("All 4 ambience + 10 SFX tracks generated and mastered successfully!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
