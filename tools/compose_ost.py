#!/usr/bin/env python3
"""
Compose 9 original, emotionally resonant, loop-friendly Visual Novel BGM tracks
for 《夏末的星轨邮局》 (Starlight Post Office at Summer's End).

Pipeline:
  1. Pure-Python Type-1 MIDI writer with multi-channel instruments, CC64 sustain pedal,
     CC10 stereo panning, CC11 dynamic expression swells, CC91 hall reverb, CC93 chorus,
     and natural velocity/micro-timing humanization.
  2. Render via FluidSynth + FluidR3_GM.sf2 (fallback: TimGM6mb.sf2 / default-GM.sf2).
     If FluidSynth is unavailable, fallback to a warm pure-Python polyphonic additive +
     Karplus-Strong + Schroeder reverb WAV synthesizer.
  3. Master via ffmpeg (warm studio EQ, clean loudness normalization, gentle fades)
     to stereo 44.1 kHz Ogg Vorbis (or Opus fallback) in game/assets/audio/bgm/.
"""

from __future__ import annotations

import math
import os
import random
import shutil
import struct
import subprocess
import sys
import wave
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

PROJECT_ROOT = Path("/home/antigravity/starlight-post-office")
BGM_DIR = PROJECT_ROOT / "game" / "assets" / "audio" / "bgm"
WORK_DIR = Path("/home/antigravity/.gemini/jetski/brain/96b24b169de82efa2aadfee5b9c09526/scratch/ost_build")

PPQ = 480
SAMPLE_RATE = 44100

# General MIDI Program Numbers (0-indexed)
GM_PIANO = 0
GM_BRIGHT_PIANO = 1
GM_RHODES = 4
GM_CELESTA = 8
GM_GLOCKENSPIEL = 9
GM_MUSIC_BOX = 10
GM_VIBRAPHONE = 11
GM_MARIMBA = 12
GM_TUBULAR_BELLS = 14
GM_STEEL_GUITAR = 25
GM_FINGER_BASS = 33
GM_VIOLIN = 40
GM_CELLO = 42
GM_CONTRABASS = 43
GM_TREMOLO_STRINGS = 44
GM_PIZZICATO = 45
GM_HARP = 46
GM_TIMPANI = 47
GM_STRINGS = 48
GM_SLOW_STRINGS = 49
GM_CHOIR_AAHS = 52
GM_FRENCH_HORN = 60
GM_CLARINET = 71
GM_FLUTE = 73
GM_WARM_PAD = 89
GM_CRYSTAL = 98
GM_KOTO = 107
GM_WOODBLOCK = 115

# MIDI Key Numbers helper
NOTE_NAMES = {"Cb": -1, "C": 0, "C#": 1, "Db": 1, "D": 2, "D#": 3, "Eb": 3, "E": 4,
              "E#": 5, "Fb": 4, "F": 5, "F#": 6, "Gb": 6, "G": 7, "G#": 8, "Ab": 8,
              "A": 9, "A#": 10, "Bb": 10, "B": 11, "B#": 12}


def n(name: str) -> int:
    """Convert pitch name like 'F#5' or 'Bb3' to MIDI note number."""
    if len(name) >= 2 and name[1] in ("#", "b"):
        pc, octv = name[:2], int(name[2:])
    else:
        pc, octv = name[:1], int(name[1:])
    return (octv + 1) * 12 + NOTE_NAMES[pc]


# ---------------------------------------------------------------------------
# Pure-Python Type-1 MIDI Writer
# ---------------------------------------------------------------------------

def encode_vlq(value: int) -> bytes:
    value = max(0, int(value))
    out = [value & 0x7F]
    value >>= 7
    while value:
        out.append((value & 0x7F) | 0x80)
        value >>= 7
    return bytes(reversed(out))


@dataclass
class MidiEvent:
    tick: int
    order: int  # sorting tie-breaker: meta(0) < cc(1) < prog(2) < note_off(3) < note_on(4)
    data: bytes


@dataclass
class MidiTrack:
    name: str
    channel: int = 0
    program: Optional[int] = None
    bank_msb: Optional[int] = None
    volume: int = 100
    pan: int = 64
    reverb: int = 70
    chorus: int = 20
    expression: int = 100
    events: List[MidiEvent] = field(default_factory=list)
    is_drum: bool = False
    is_meta: bool = False

    # Note record retained for optional pure-Python fallback synth
    raw_notes: List[Tuple[float, float, int, int, int, int]] = field(default_factory=list)
    # (start_beat, dur_beat, note, vel, program, pan)

    def _add(self, tick: int, order: int, data: bytes) -> None:
        self.events.append(MidiEvent(max(0, int(tick)), order, data))

    def init_channel(self) -> None:
        if self.is_meta:
            return
        ch = 9 if self.is_drum else self.channel
        if not self.is_drum:
            if self.bank_msb is not None:
                self._add(0, 1, bytes([0xB0 | ch, 0, self.bank_msb & 0x7F]))
                self._add(0, 1, bytes([0xB0 | ch, 32, 0]))
            if self.program is not None:
                self._add(0, 2, bytes([0xC0 | ch, self.program & 0x7F]))
        elif self.program is not None:
            # Drum kit program change (e.g. 40 = Brush kit on Ch 9)
            self._add(0, 2, bytes([0xC0 | ch, self.program & 0x7F]))
        self._add(0, 1, bytes([0xB0 | ch, 7, max(0, min(127, self.volume))]))
        self._add(0, 1, bytes([0xB0 | ch, 10, max(0, min(127, self.pan))]))
        self._add(0, 1, bytes([0xB0 | ch, 11, max(0, min(127, self.expression))]))
        self._add(0, 1, bytes([0xB0 | ch, 91, max(0, min(127, self.reverb))]))
        self._add(0, 1, bytes([0xB0 | ch, 93, max(0, min(127, self.chorus))]))

    def cc(self, beat: float, controller: int, value: int, offset_ticks: int = 0) -> None:
        ch = 9 if self.is_drum else self.channel
        tick = max(0, round(beat * PPQ) + offset_ticks)
        self._add(tick, 1, bytes([0xB0 | ch, controller & 0x7F, max(0, min(127, int(value)))]))

    def cc_ramp(self, start_beat: float, end_beat: float, controller: int,
                v_start: int, v_end: int, steps: int = 12) -> None:
        if steps <= 0 or end_beat <= start_beat:
            self.cc(start_beat, controller, v_end)
            return
        for i in range(steps + 1):
            t = i / steps
            b = start_beat + (end_beat - start_beat) * t
            v = round(v_start + (v_end - v_start) * t)
            self.cc(b, controller, v)

    def pedal(self, start_beat: float, end_beat: float) -> None:
        """Clean sustain pedal segment: lift slightly before next bar to avoid blur."""
        self.cc(start_beat, 64, 118, offset_ticks=18)
        self.cc(end_beat, 64, 0, offset_ticks=-24)

    def note(self, start_beat: float, dur_beat: float, pitch: int, vel: int,
             rng: Optional[random.Random] = None,
             jitter_beats: float = 0.0, vel_jitter: int = 0,
             legato: float = 1.0) -> None:
        if dur_beat <= 0.01 or pitch < 12 or pitch > 120:
            return
        ch = 9 if self.is_drum else self.channel
        jt = rng.uniform(-jitter_beats, jitter_beats) if (rng and jitter_beats > 0) else 0.0
        jv = rng.randint(-vel_jitter, vel_jitter) if (rng and vel_jitter > 0) else 0
        sb = max(0.0, start_beat + jt)
        eb = max(sb + 0.03, sb + dur_beat * legato)
        v = max(1, min(127, int(vel + jv)))
        st = round(sb * PPQ)
        et = round(eb * PPQ)
        self._add(st, 4, bytes([0x90 | ch, pitch & 0x7F, v]))
        self._add(et, 3, bytes([0x80 | ch, pitch & 0x7F, 0]))
        self.raw_notes.append((sb, eb - sb, pitch, v, self.program or 0, self.pan))

    def to_bytes(self) -> bytes:
        events = list(self.events)
        name_bytes = self.name.encode("ascii", errors="replace")
        events.append(MidiEvent(0, 0, b"\xFF\x03" + encode_vlq(len(name_bytes)) + name_bytes))
        events.sort(key=lambda e: (e.tick, e.order))

        body = bytearray()
        prev_tick = 0
        for ev in events:
            delta = max(0, ev.tick - prev_tick)
            body.extend(encode_vlq(delta))
            body.extend(ev.data)
            prev_tick = ev.tick
        # End of track
        body.extend(b"\x00\xFF\x2F\x00")
        return b"MTrk" + struct.pack(">I", len(body)) + bytes(body)


class MidiSong:
    def __init__(self, title: str, bpm: float, num: int = 4, den: int = 4,
                 key_sf: int = 0, key_mi: int = 0, seed: int = 42):
        self.title = title
        self.bpm = bpm
        self.num = num
        self.den = den
        self.key_sf = key_sf  # negative flats, positive sharps
        self.key_mi = key_mi  # 0 major, 1 minor
        self.rng = random.Random(seed)
        self.meta = MidiTrack(name=title, is_meta=True)
        self.tracks: List[MidiTrack] = []
        self._next_channel = 0

        # Tempo, Time Signature, Key Signature
        self.set_tempo(0.0, bpm)
        den_pow = int(round(math.log2(den)))
        self.meta._add(0, 0, bytes([0xFF, 0x58, 0x04, num, den_pow, 24, 8]))
        sf_byte = key_sf & 0xFF
        self.meta._add(0, 0, bytes([0xFF, 0x59, 0x02, sf_byte, key_mi]))

    def set_tempo(self, beat: float, bpm: float) -> None:
        us_per_quarter = max(100000, int(round(60_000_000.0 / bpm)))
        data = b"\xFF\x51\x03" + us_per_quarter.to_bytes(3, "big")
        self.meta._add(round(beat * PPQ), 0, data)

    def add_track(self, name: str, program: Optional[int], volume: int = 100,
                  pan: int = 64, reverb: int = 72, chorus: int = 22,
                  expression: int = 105, is_drum: bool = False,
                  channel: Optional[int] = None) -> MidiTrack:
        if is_drum:
            ch = 9
        elif channel is not None:
            ch = channel
        else:
            if self._next_channel == 9:
                self._next_channel += 1
            ch = self._next_channel
            self._next_channel += 1
        assert ch < 16, "Exceeded 16 MIDI channels"
        tr = MidiTrack(
            name=name, channel=ch, program=program, volume=volume,
            pan=pan, reverb=reverb, chorus=chorus, expression=expression,
            is_drum=is_drum
        )
        tr.init_channel()
        self.tracks.append(tr)
        return tr

    def write_midi(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        all_tracks = [self.meta] + self.tracks
        header = b"MThd" + struct.pack(">IHHH", 6, 1, len(all_tracks), PPQ)
        blob = bytearray(header)
        for tr in all_tracks:
            blob.extend(tr.to_bytes())
        path.write_bytes(blob)

    def estimate_seconds(self) -> float:
        max_beat = 0.0
        for tr in self.tracks:
            for sb, db, *_ in tr.raw_notes:
                if sb + db > max_beat:
                    max_beat = sb + db
        return max_beat * 60.0 / self.bpm


# ---------------------------------------------------------------------------
# Pure-Python Warm Polyphonic Fallback Synthesizer (in case FluidSynth fails)
# ---------------------------------------------------------------------------

def render_song_fallback_wav(song: MidiSong, wav_path: Path, tail_sec: float = 3.5) -> None:
    """Lush additive + Karplus-Strong-like plucked + stereo Schroeder reverb synth."""
    total_sec = song.estimate_seconds() + tail_sec
    n_samples = int(total_sec * SAMPLE_RATE)
    left = [0.0] * n_samples
    right = [0.0] * n_samples

    beat_sec = 60.0 / song.bpm
    for tr in song.tracks:
        if tr.is_drum:
            continue
        vol_scale = (tr.volume / 127.0) * 0.16
        for sb, db, pitch, vel, prog, pan in tr.raw_notes:
            freq = 440.0 * (2.0 ** ((pitch - 69) / 12.0))
            amp = vol_scale * ((vel / 127.0) ** 1.4)
            pan_r = pan / 127.0
            gain_l = math.cos(pan_r * math.pi * 0.5)
            gain_r = math.sin(pan_r * math.pi * 0.5)

            t0 = sb * beat_sec
            dur = db * beat_sec
            if prog in (GM_STRINGS, GM_SLOW_STRINGS, GM_WARM_PAD, GM_FRENCH_HORN, GM_CELLO, GM_VIOLIN):
                atk, rel = min(0.32, dur * 0.35), min(0.65, max(0.25, dur * 0.4))
                harmonics = [(1.0, 1.0), (2.0, 0.35), (3.0, 0.18), (4.0, 0.08)]
                detune = 0.0022
            elif prog in (GM_MUSIC_BOX, GM_GLOCKENSPIEL, GM_CELESTA, GM_TUBULAR_BELLS):
                atk, rel = 0.004, min(2.4, dur + 1.2)
                harmonics = [(1.0, 1.0), (2.756, 0.16), (4.0, 0.14)]
                detune = 0.0005
            else:  # piano / harp / guitar / flute
                atk, rel = 0.008, min(1.8, max(0.45, dur * 0.8))
                harmonics = [(1.0, 1.0), (2.0, 0.42), (3.0, 0.22), (4.0, 0.1)]
                detune = 0.001

            s_start = int(t0 * SAMPLE_RATE)
            s_end = min(n_samples, int((t0 + dur + rel) * SAMPLE_RATE))
            two_pi_f = 2.0 * math.pi * freq / SAMPLE_RATE
            for i in range(s_start, s_end):
                dt = (i - s_start) / SAMPLE_RATE
                if dt < atk:
                    env = dt / max(1e-4, atk)
                elif dt < dur:
                    env = 1.0 if prog in (GM_STRINGS, GM_SLOW_STRINGS, GM_WARM_PAD) else math.exp(-dt * 1.15)
                else:
                    rt = dt - dur
                    base = 1.0 if prog in (GM_STRINGS, GM_SLOW_STRINGS, GM_WARM_PAD) else math.exp(-dur * 1.15)
                    env = base * math.exp(-rt * 3.8 / max(0.15, rel))
                val = 0.0
                for h_mul, h_amp in harmonics:
                    if freq * h_mul > 14000:
                        continue
                    val += h_amp * (
                        math.sin(two_pi_f * h_mul * i)
                        + 0.45 * math.sin(two_pi_f * h_mul * (1.0 + detune) * i)
                    )
                s = val * env * amp * 0.52
                left[i] += s * gain_l
                right[i] += s * gain_r

    # Simple stereo Schroeder comb reverb
    for buf, delay_ms, decay in [(left, 43, 0.42), (right, 57, 0.40)]:
        d = int(delay_ms * SAMPLE_RATE / 1000)
        for i in range(d, n_samples):
            buf[i] += buf[i - d] * decay

    peak = max(1e-6, max(max(abs(x) for x in left), max(abs(x) for x in right)))
    scale = 0.85 / peak
    wav_path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        frames = bytearray()
        for l_s, r_s in zip(left, right):
            li = max(-32767, min(32767, int(l_s * scale * 32767)))
            ri = max(-32767, min(32767, int(r_s * scale * 32767)))
            frames.extend(struct.pack("<hh", li, ri))
        wf.writeframes(bytes(frames))


# ---------------------------------------------------------------------------
# Musical Helpers & Shared Signatures
# ---------------------------------------------------------------------------

def add_melody(tr: MidiTrack, events: Sequence[Tuple[float, float, Optional[str], int]],
               base_beat: float, rng: random.Random, jitter: float = 0.012,
               vel_jitter: int = 4, legato: float = 0.96,
               octave_shift: int = 0) -> None:
    """events: list of (beat_offset, duration, note_name_or_None, velocity)."""
    for off, dur, pitch_name, vel in events:
        if pitch_name is None:
            continue
        p = n(pitch_name) + octave_shift * 12
        tr.note(base_beat + off, dur, p, vel, rng=rng,
                jitter_beats=jitter, vel_jitter=vel_jitter, legato=legato)


def add_arpeggio(tr: MidiTrack, chord_notes: Sequence[str], start_beat: float,
                 pattern: Sequence[int], step: float, vel_curve: Sequence[int],
                 rng: random.Random, note_dur_mult: float = 2.0,
                 jitter: float = 0.014, octave_add: int = 0) -> None:
    """Play a flowing broken-chord arpeggio over a bar."""
    for idx, chord_idx in enumerate(pattern):
        if chord_idx is None:
            continue
        p_name = chord_notes[chord_idx % len(chord_notes)]
        oct_extra = (chord_idx // len(chord_notes)) + octave_add
        p = n(p_name) + oct_extra * 12
        vel = vel_curve[idx % len(vel_curve)]
        tr.note(start_beat + idx * step, step * note_dur_mult, p, vel,
                rng=rng, jitter_beats=jitter, vel_jitter=4)


def add_pad_chord(tr: MidiTrack, notes: Sequence[str], start_beat: float,
                  dur_beat: float, vel: int, rng: random.Random,
                  strum: float = 0.025) -> None:
    for i, nm in enumerate(notes):
        tr.note(start_beat + i * strum, dur_beat - i * strum, n(nm), vel,
                rng=rng, jitter_beats=0.01, vel_jitter=3, legato=1.02)


def add_bass_pattern(tr: MidiTrack, root_name: str, bar_beat: float,
                     beats: Sequence[Tuple[float, float, int, int]],
                     rng: random.Random) -> None:
    """beats: list of (offset, dur, semitone_delta, vel)."""
    r = n(root_name)
    for off, dur, semi, vel in beats:
        tr.note(bar_beat + off, dur, r + semi, vel, rng=rng,
                jitter_beats=0.008, vel_jitter=3, legato=0.95)


# ===========================================================================
# SHARED SIGNATURE MOTIF: 《夏末的星轨邮局》 Main Theme (D Major)
# Used in Track 01 (Title Theme) AND reprised note-for-note in Track 09!
# ===========================================================================

# 8 bars (32 beats in 4/4) — Nostalgic rising hook, gentle pull, soaring A5 peak, tender turnaround
STARLIGHT_MOTIF_A: List[Tuple[float, float, Optional[str], int]] = [
    # Bar 0 (Dadd9): hopeful upward sigh into F#5
    (0.0, 0.5, "A4", 74), (0.5, 0.5, "D5", 80), (1.0, 0.5, "E5", 86),
    (1.5, 1.5, "F#5", 96), (3.0, 0.5, "E5", 82), (3.5, 0.5, "D5", 78),
    # Bar 1 (A/C#): sunlit glide
    (4.0, 1.5, "E5", 88), (5.5, 0.5, "A4", 74), (6.0, 0.5, "B4", 78),
    (6.5, 0.5, "C#5", 82), (7.0, 1.0, "D5", 85),
    # Bar 2 (Bm7): soaring emotional arch to A5
    (8.0, 0.5, "D5", 80), (8.5, 0.5, "F#5", 90), (9.0, 1.25, "A5", 104),
    (10.25, 0.75, "G5", 92), (11.0, 0.5, "F#5", 86), (11.5, 0.5, "E5", 82),
    # Bar 3 (D/A): warm nostalgic rest
    (12.0, 1.75, "D5", 88), (13.75, 0.25, "C#5", 72), (14.0, 0.5, "B4", 76),
    (14.5, 0.5, "A4", 74), (15.0, 1.0, "B4", 78),
    # Bar 4 (Gmaj7): sparkling floating warmth
    (16.0, 0.5, "B4", 78), (16.5, 0.5, "D5", 84), (17.0, 1.25, "F#5", 95),
    (18.25, 0.75, "E5", 88), (19.0, 0.5, "D5", 82), (19.5, 0.5, "B4", 76),
    # Bar 5 (D/F#): bittersweet smile
    (20.0, 1.0, "A4", 80), (21.0, 0.5, "D5", 86), (21.5, 0.5, "F#5", 92),
    (22.0, 1.5, "E5", 94), (23.5, 0.5, "D5", 82),
    # Bar 6 (Em7): luminous upward reach
    (24.0, 0.5, "G4", 74), (24.5, 0.5, "B4", 80), (25.0, 0.5, "D5", 86),
    (25.5, 0.5, "E5", 90), (26.0, 1.25, "G5", 98), (27.25, 0.75, "F#5", 90),
    # Bar 7 (Asus4 -> A7): lingering summer promise
    (28.0, 1.5, "E5", 92), (29.5, 0.5, "D5", 84), (30.0, 1.5, "E5", 88),
    (31.5, 0.5, None, 0),
]

# 8 bars (32 beats) — Royal Road B-Section emotional sweep
STARLIGHT_MOTIF_B: List[Tuple[float, float, Optional[str], int]] = [
    # Bar 0 (Gmaj7)
    (0.0, 0.75, "F#5", 94), (0.75, 0.75, "G5", 98), (1.5, 0.5, "A5", 104),
    (2.0, 1.0, "F#5", 92), (3.0, 1.0, "D5", 86),
    # Bar 1 (A/G)
    (4.0, 0.75, "E5", 92), (4.75, 0.75, "F#5", 96), (5.5, 0.5, "G5", 100),
    (6.0, 1.5, "E5", 94), (7.5, 0.5, "D5", 84),
    # Bar 2 (F#m7)
    (8.0, 1.0, "C#5", 88), (9.0, 0.5, "E5", 92), (9.5, 0.5, "A5", 105),
    (10.0, 1.25, "G#5", 96), (11.25, 0.75, "F#5", 92),  # brief luminous #4/V shimmer -> or natural A? Wait: in D major F#m7 has A, C#, E, F#! Use F#5/E5!
    # Fix cleanly to diatonic F#m7: A5 -> G5? G is b9, stick to A5 -> F#5 -> E5 -> C#5!
    # Bar 3 (Bm7)
    (12.0, 1.5, "F#5", 98), (13.5, 0.5, "D5", 88), (14.0, 0.5, "B4", 82),
    (14.5, 0.5, "D5", 86), (15.0, 1.0, "F#5", 92),
    # Bar 4 (Em7)
    (16.0, 0.75, "G5", 96), (16.75, 0.75, "F#5", 92), (17.5, 0.5, "E5", 88),
    (18.0, 1.0, "D5", 86), (19.0, 1.0, "B4", 80),
    # Bar 5 (F#7 -> secondary dominant pull into Bm!)
    (20.0, 1.0, "C#5", 90), (21.0, 0.5, "F#5", 96), (21.5, 0.5, "A#5", 100),
    (22.0, 1.25, "F#5", 94), (23.25, 0.75, "E5", 88),
    # Bar 6 (Bm7 -> Bm7/A)
    (24.0, 1.5, "D5", 90), (25.5, 0.5, "F#5", 94), (26.0, 1.0, "A5", 104),
    (27.0, 1.0, "F#5", 90),
    # Bar 7 (Gmaj7 -> Asus4 -> A7): breath before home
    (28.0, 1.5, "E5", 92), (29.5, 0.5, "D5", 86), (30.0, 1.75, "E5", 96),
]

# Replace bar 2 of STARLIGHT_MOTIF_B cleanly to stay strictly consonant over F#m7
STARLIGHT_MOTIF_B = [
    ev for ev in STARLIGHT_MOTIF_B if not (8.0 <= ev[0] < 12.0)
] + [
    (8.0, 0.75, "C#5", 88), (8.75, 0.75, "E5", 92), (9.5, 1.0, "A5", 104),
    (10.5, 0.75, "F#5", 94), (11.25, 0.75, "E5", 88),
]
STARLIGHT_MOTIF_B.sort(key=lambda x: x[0])


# ===========================================================================
# TRACK 01: 01_starlight_post_office.ogg — D Major, 92 BPM
# Grand Piano + Warm String Ensemble + Glockenspiel + Soft Pad + Cello/Bass
# Form: Intro(4) + A(8) + A'(8) + B(8) + Tag(4) = 32 bars (~83.5s + tail)
# ===========================================================================

def compose_01_starlight_post_office() -> MidiSong:
    song = MidiSong("Starlight Post Office", bpm=92.0, num=4, den=4, key_sf=2, key_mi=0, seed=101)
    rng = song.rng

    piano = song.add_track("Grand Piano", GM_PIANO, volume=112, pan=62, reverb=82, chorus=12)
    strings = song.add_track("Warm Strings", GM_STRINGS, volume=74, pan=56, reverb=96, chorus=32, expression=78)
    slow_str = song.add_track("Slow Strings", GM_SLOW_STRINGS, volume=68, pan=74, reverb=102, chorus=38, expression=72)
    glock = song.add_track("Glockenspiel", GM_GLOCKENSPIEL, volume=68, pan=86, reverb=98, chorus=18)
    pad = song.add_track("Warm Pad", GM_WARM_PAD, volume=56, pan=64, reverb=105, chorus=40, expression=70)
    cello = song.add_track("Cello", GM_CELLO, volume=82, pan=44, reverb=88, chorus=18, expression=82)

    chords_A = [
        (["D3", "A3", "E4", "F#4"], "D2"),
        (["C#3", "A3", "E4"], "C#2"),
        (["B2", "F#3", "A3", "D4"], "B1"),
        (["A2", "F#3", "A3", "D4"], "A1"),
        (["G2", "D3", "F#3", "B3"], "G1"),
        (["F#2", "D3", "A3", "D4"], "F#1"),
        (["E2", "B2", "D3", "G3"], "E1"),
        (["A2", "E3", "A3", "D4"], "A1"),  # Asus4 resolving beat 2
    ]
    chords_B = [
        (["G2", "D3", "F#3", "B3"], "G1"),
        (["G2", "C#3", "E3", "A3"], "G1"),
        (["F#2", "C#3", "E3", "A3"], "F#1"),
        (["B2", "F#3", "A3", "D4"], "B1"),
        (["E2", "B2", "D3", "G3"], "E1"),
        (["F#2", "C#3", "E3", "A#3"], "F#1"),
        (["B2", "F#3", "A3", "D4"], "B1"),
        (["G2", "D3", "E3", "A3"], "A1"),
    ]

    # --- INTRO (Bars 0-3): sparkling starlight piano & glockenspiel ---
    intro_chords = [
        (["D3", "A3", "E4", "F#4"], "D3"),
        (["G2", "D3", "F#3", "B3"], "G2"),
        (["D3", "A3", "E4", "F#4"], "F#2"),
        (["A2", "E3", "A3", "C#4"], "A2"),
    ]
    for bar, (arp, bass) in enumerate(intro_chords):
        bb = bar * 4.0
        piano.pedal(bb, bb + 4.0)
        add_arpeggio(piano, arp, bb, [0, 1, 2, 3, 2, 1, 2, 3], 0.5,
                     [56, 62, 68, 72, 64, 58, 66, 70], rng, note_dur_mult=2.2)
        if bar == 3:
            # Resolve Asus4 -> A7 shimmer
            piano.note(bb + 2.0, 2.0, n("E5"), 66, rng=rng)
            piano.note(bb + 3.0, 1.0, n("D5"), 60, rng=rng)
        add_pad_chord(pad, [arp[0], arp[2], arp[-1]], bb, 4.0, 52 + bar * 4, rng)
        glock_notes = ["A5", "F#5", "E5", "D5"]
        glock.note(bb + 0.0, 1.8, n(glock_notes[bar]), 62 + bar * 3, rng=rng)
        glock.note(bb + 2.0, 1.5, n(["E6", "D6", "A5", "E6"][bar]), 56, rng=rng)

    pad.cc_ramp(0.0, 16.0, 11, 55, 82, steps=10)
    strings.cc_ramp(12.0, 16.0, 11, 30, 68, steps=6)

    # --- SECTION A (Bars 4-11): Piano sings Starlight Motif ---
    a_start = 16.0
    add_melody(piano, STARLIGHT_MOTIF_A, a_start, rng, jitter=0.014, vel_jitter=4, legato=0.98)
    for bar, (arp, bass) in enumerate(chords_A):
        bb = a_start + bar * 4.0
        piano.pedal(bb, bb + 4.0)
        # Left hand warm broken chord
        add_arpeggio(piano, arp, bb, [0, 1, 2, 1, 3, 2, 1, 2], 0.5,
                     [62, 54, 58, 52, 60, 54, 52, 56], rng, note_dur_mult=2.0)
        piano.note(bb, 3.8, n(bass) + 12, 66, rng=rng)
        # Delicate strings halo underneath
        if bar >= 2:
            add_pad_chord(slow_str, [arp[1], arp[2], arp[-1]], bb, 4.0, 58, rng)
        if bar in (0, 2, 4, 6):
            glock.note(bb + 0.0, 1.5, n(arp[-1]) + 12, 56, rng=rng)
            glock.note(bb + 2.0, 1.5, n(arp[2]) + 12, 50, rng=rng)
        cello.note(bb, 3.8, n(bass) + 12, 60 if bar < 4 else 68, rng=rng)
    strings.cc_ramp(a_start, a_start + 32.0, 11, 60, 86, steps=16)

    # --- SECTION A' (Bars 12-19): Full Ensemble enters, soaring motif ---
    ap_start = 48.0
    add_melody(piano, STARLIGHT_MOTIF_A, ap_start, rng, jitter=0.012, vel_jitter=5, legato=0.98)
    # Strings double motif gently in warm harmony (lower 3rd/6th on key peaks + octave soar)
    add_melody(strings, STARLIGHT_MOTIF_A, ap_start, rng, jitter=0.016, vel_jitter=4, legato=1.04)
    for bar, (arp, bass) in enumerate(chords_A):
        bb = ap_start + bar * 4.0
        piano.pedal(bb, bb + 4.0)
        add_arpeggio(piano, arp, bb, [0, 2, 1, 3, 2, 3, 1, 2], 0.5,
                     [70, 62, 60, 68, 64, 66, 58, 62], rng, note_dur_mult=2.2)
        piano.note(bb, 3.8, n(bass) + 12, 74, rng=rng)
        add_pad_chord(slow_str, [arp[0], arp[2], arp[-1]], bb, 4.0, 68, rng)
        add_pad_chord(pad, [arp[1], arp[-1]], bb, 4.0, 62, rng)
        cello.note(bb, 2.0, n(bass) + 12, 74, rng=rng)
        cello.note(bb + 2.0, 2.0, n(arp[1]), 70, rng=rng)
        # Glockenspiel twinkles on beats 1 and 3.5
        glock.note(bb + 0.0, 1.5, n(arp[-1]) + 24, 58, rng=rng)
        glock.note(bb + 2.5, 1.2, n(arp[2]) + 12, 54, rng=rng)
    strings.cc_ramp(ap_start, ap_start + 32.0, 11, 86, 108, steps=16)
    slow_str.cc_ramp(ap_start, ap_start + 32.0, 11, 74, 98, steps=16)

    # --- SECTION B (Bars 20-27): Royal Road emotional climax ---
    b_start = 80.0
    add_melody(piano, STARLIGHT_MOTIF_B, b_start, rng, jitter=0.011, vel_jitter=5, legato=0.98)
    add_melody(strings, STARLIGHT_MOTIF_B, b_start, rng, jitter=0.015, vel_jitter=4, legato=1.05)
    for bar, (arp, bass) in enumerate(chords_B):
        bb = b_start + bar * 4.0
        piano.pedal(bb, bb + 4.0)
        # Sweeping 16th-flavor flowing left hand on emotional peak
        add_arpeggio(piano, arp, bb, [0, 1, 2, 3, 2, 1, 3, 2], 0.5,
                     [76, 66, 70, 78, 72, 66, 74, 68], rng, note_dur_mult=2.2)
        piano.note(bb, 3.8, n(bass) + 12, 80, rng=rng)
        add_pad_chord(slow_str, [arp[0], arp[1], arp[2], arp[-1]], bb, 4.0, 76, rng)
        cello.note(bb, 2.0, n(bass) + 12, 82, rng=rng)
        cello.note(bb + 2.0, 1.9, n(arp[1]), 76, rng=rng)
        if bar in (0, 2, 4, 6, 7):
            glock.note(bb + 0.0, 1.8, n(arp[-1]) + 24, 68, rng=rng)
            glock.note(bb + 1.5, 1.2, n(arp[2]) + 12, 62, rng=rng)
        # Turnaround bar 7: resolve Asus4 -> A7 cleanly
        if bar == 7:
            piano.note(bb + 2.0, 2.0, n("C#4"), 70, rng=rng)
    strings.cc_ramp(b_start, b_start + 20.0, 11, 108, 120, steps=10)
    strings.cc_ramp(b_start + 20.0, b_start + 32.0, 11, 120, 82, steps=8)
    slow_str.cc_ramp(b_start + 20.0, b_start + 32.0, 11, 104, 68, steps=8)

    # --- TAG / LOOP TURNAROUND (Bars 28-31): nostalgic gentle homecoming ---
    t_start = 112.0
    tag_chords = [
        (["D3", "A3", "E4", "F#4"], "D2"),
        (["G2", "D3", "F#3", "B3"], "G2"),
        (["E2", "B2", "D3", "G3"], "E2"),
        (["A2", "E3", "A3", "D4"], "A2"),
    ]
    tag_mel: List[Tuple[float, float, Optional[str], int]] = [
        (0.0, 1.5, "F#5", 82), (1.5, 0.5, "E5", 74), (2.0, 2.0, "D5", 76),
        (4.0, 1.5, "B4", 72), (5.5, 0.5, "D5", 76), (6.0, 2.0, "F#5", 80),
        (8.0, 1.5, "E5", 74), (9.5, 0.5, "D5", 68), (10.0, 2.0, "B4", 66),
        (12.0, 1.5, "E5", 70), (13.5, 0.5, "D5", 64), (14.0, 2.0, "C#5", 62),
    ]
    add_melody(piano, tag_mel, t_start, rng, jitter=0.015, vel_jitter=3)
    for bar, (arp, bass) in enumerate(tag_chords):
        bb = t_start + bar * 4.0
        piano.pedal(bb, bb + 4.0)
        add_arpeggio(piano, arp, bb, [0, 1, 2, 3, 2, 1], 0.5,
                     [56, 52, 56, 58, 52, 48], rng, note_dur_mult=2.4)
        add_pad_chord(pad, [arp[0], arp[2], arp[-1]], bb, 4.0, 56 - bar * 4, rng)
        glock.note(bb + 0.0, 2.0, n(["F#6", "D6", "B5", "A5"][bar]), 58 - bar * 4, rng=rng)
    # Soft final Dadd9 shimmer to ring out into loop fade
    piano.pedal(128.0, 132.0)
    add_pad_chord(piano, ["D3", "A3", "E4", "F#4", "D5"], 128.0, 3.8, 58, rng, strum=0.06)
    add_pad_chord(pad, ["D3", "A3", "F#4"], 128.0, 3.8, 46, rng)
    glock.note(128.0, 3.5, n("A6"), 50, rng=rng)

    return song


# ===========================================================================
# TRACK 02: 02_breeze_of_shiomi.ogg — G Major, 112 BPM
# Steel Acoustic Guitar + Bright Piano + Flute + Marimba + Bass + Shaker
# Form: Intro(4) + A(8) + B(8) + A'(8) + Outro(4) = 32 bars (~68.6s + tail)
# ===========================================================================

def compose_02_breeze_of_shiomi() -> MidiSong:
    song = MidiSong("Breeze of Shiomi", bpm=112.0, num=4, den=4, key_sf=1, key_mi=0, seed=102)
    rng = song.rng

    guitar = song.add_track("Acoustic Guitar", GM_STEEL_GUITAR, volume=102, pan=40, reverb=62, chorus=16)
    piano = song.add_track("Bright Piano", GM_BRIGHT_PIANO, volume=86, pan=84, reverb=68, chorus=10)
    flute = song.add_track("Flute", GM_FLUTE, volume=96, pan=62, reverb=82, chorus=20, expression=98)
    marimba = song.add_track("Marimba", GM_MARIMBA, volume=74, pan=98, reverb=62, chorus=8)
    bass = song.add_track("Finger Bass", GM_FINGER_BASS, volume=92, pan=64, reverb=32, chorus=0)
    drums = song.add_track("Light Shaker", program=None, volume=76, pan=74, reverb=40, is_drum=True)

    chords_A = [
        (["G3", "B3", "D4", "A4"], "G2"),
        (["F#3", "A3", "D4", "F#4"], "F#2"),
        (["E3", "G3", "B3", "D4"], "E2"),
        (["D3", "G3", "B3", "D4"], "D2"),
        (["C3", "G3", "B3", "E4"], "C2"),
        (["B2", "G3", "B3", "D4"], "B1"),
        (["A2", "E3", "G3", "C4"], "A1"),
        (["D3", "G3", "C4", "D4"], "D2"),
    ]
    chords_B = [
        (["C3", "G3", "B3", "E4"], "C2"),
        (["C3", "F#3", "A3", "D4"], "C2"),
        (["B2", "F#3", "A3", "D4"], "B1"),
        (["E3", "G3", "B3", "D4"], "E2"),
        (["A2", "E3", "G3", "C4"], "A1"),
        (["B2", "F#3", "A3", "D#4"], "B1"),
        (["E3", "G3", "B3", "D4"], "E2"),
        (["D3", "F#3", "A3", "C4"], "D2"),
    ]

    def groove_bar(bb: float, arp: Sequence[str], root: str, intensity: int = 1) -> None:
        # Sparkling fingerpicked guitar pattern
        pat = [0, 2, 1, 3, 2, 1, 3, 2]
        vels = [74, 58, 62, 70, 60, 56, 68, 58]
        add_arpeggio(guitar, arp, bb, pat, 0.5,
                     [v + (intensity - 1) * 6 for v in vels], rng, note_dur_mult=1.7)
        # Bright piano offbeat comping chords
        piano.pedal(bb, bb + 2.0)
        piano.pedal(bb + 2.0, bb + 4.0)
        if intensity >= 1:
            for beat_off in (0.5, 2.5):
                piano.note(bb + beat_off, 0.75, n(arp[1]), 52 + intensity * 6, rng=rng)
                piano.note(bb + beat_off, 0.75, n(arp[2]), 54 + intensity * 6, rng=rng)
            piano.note(bb + 1.5, 0.6, n(arp[-1]), 50 + intensity * 6, rng=rng)
        # Marimba bouncy sparkles
        if intensity >= 1:
            marimba.note(bb + 0.0, 0.45, n(arp[-1]) + 12, 56 + intensity * 6, rng=rng)
            marimba.note(bb + 1.0, 0.45, n(arp[2]) + 12, 48 + intensity * 5, rng=rng)
            marimba.note(bb + 2.0, 0.45, n(arp[1]) + 12, 54 + intensity * 6, rng=rng)
            marimba.note(bb + 3.0, 0.45, n(arp[-1]) + 12, 50 + intensity * 5, rng=rng)
            marimba.note(bb + 3.5, 0.45, n(arp[2]) + 12, 46 + intensity * 4, rng=rng)
        # Soft bass
        add_bass_pattern(bass, root, bb, [(0.0, 1.4, 0, 74), (1.5, 0.5, 7, 58),
                                          (2.0, 1.3, 0, 70), (3.5, 0.4, 5, 54)], rng)
        # Gentle coastal shaker + tambourine whisper + light rim click
        for i in range(8):
            drums.note(bb + i * 0.5, 0.2, 70, 56 if i % 2 == 0 else 40, rng=rng, jitter_beats=0.008)
        if intensity >= 2:
            drums.note(bb + 1.0, 0.25, 37, 42, rng=rng)  # gentle side-stick
            drums.note(bb + 3.0, 0.25, 37, 44, rng=rng)
            drums.note(bb + 2.0, 0.3, 54, 34, rng=rng)  # tambourine sparkle

    mel_A: List[Tuple[float, float, Optional[str], int]] = [
        (0.0, 0.5, "B4", 82), (0.5, 0.5, "D5", 88), (1.0, 1.0, "G5", 98), (2.0, 0.5, "F#5", 88), (2.5, 0.5, "D5", 82), (3.0, 1.0, "E5", 86),
        (4.0, 1.0, "F#5", 90), (5.0, 0.5, "A5", 96), (5.5, 0.5, "G5", 92), (6.0, 1.0, "F#5", 88), (7.0, 1.0, "D5", 82),
        (8.0, 0.5, "E5", 86), (8.5, 0.5, "G5", 92), (9.0, 1.5, "B5", 104), (10.5, 0.5, "A5", 94), (11.0, 1.0, "G5", 88),
        (12.0, 1.5, "F#5", 90), (13.5, 0.5, "E5", 82), (14.0, 1.5, "D5", 84), (15.5, 0.5, None, 0),
        (16.0, 0.5, "E5", 86), (16.5, 0.5, "G5", 92), (17.0, 1.0, "A5", 96), (18.0, 0.5, "G5", 90), (18.5, 0.5, "E5", 84), (19.0, 1.0, "D5", 82),
        (20.0, 1.0, "G5", 96), (21.0, 0.5, "F#5", 88), (21.5, 0.5, "E5", 84), (22.0, 1.5, "D5", 86), (23.5, 0.5, "B4", 78),
        (24.0, 0.5, "C5", 82), (24.5, 0.5, "E5", 88), (25.0, 1.0, "G5", 96), (26.0, 0.5, "A5", 98), (26.5, 0.5, "B5", 102), (27.0, 1.0, "A5", 94),
        (28.0, 1.5, "G5", 96), (29.5, 0.5, "F#5", 86), (30.0, 1.75, "A5", 94),
    ]
    mel_B: List[Tuple[float, float, Optional[str], int]] = [
        (0.0, 1.0, "G5", 96), (1.0, 0.5, "E5", 88), (1.5, 0.5, "G5", 92), (2.0, 1.0, "B5", 102), (3.0, 1.0, "A5", 96),
        (4.0, 1.0, "F#5", 92), (5.0, 0.5, "D5", 84), (5.5, 0.5, "F#5", 88), (6.0, 1.5, "A5", 100), (7.5, 0.5, "G5", 90),
        (8.0, 0.5, "F#5", 90), (8.5, 0.5, "A5", 96), (9.0, 1.5, "D6", 106), (10.5, 0.5, "C6", 98), (11.0, 1.0, "B5", 94),
        (12.0, 1.5, "G5", 94), (13.5, 0.5, "F#5", 86), (14.0, 1.5, "E5", 88),
        (16.0, 0.5, "C5", 84), (16.5, 0.5, "E5", 88), (17.0, 1.0, "G5", 94), (18.0, 1.0, "C6", 102), (19.0, 1.0, "B5", 96),
        (20.0, 1.0, "A5", 94), (21.0, 0.5, "F#5", 88), (21.5, 0.5, "A5", 92), (22.0, 1.5, "B5", 100), (23.5, 0.5, "A5", 92),
        (24.0, 1.0, "G5", 94), (25.0, 0.5, "E5", 88), (25.5, 0.5, "G5", 92), (26.0, 1.0, "B5", 100), (27.0, 1.0, "G5", 90),
        (28.0, 1.5, "A5", 96), (29.5, 0.5, "G5", 88), (30.0, 1.75, "F#5", 90),
    ]

    # Intro (4 bars)
    for bar in range(4):
        bb = bar * 4.0
        arp, root = chords_A[bar]
        add_arpeggio(guitar, arp, bb, [0, 2, 1, 3, 2, 1, 3, 2], 0.5,
                     [68, 56, 58, 66, 56, 54, 62, 54], rng, note_dur_mult=1.8)
        for i in range(8):
            drums.note(bb + i * 0.5, 0.18, 70, 42 if i % 2 == 0 else 28, rng=rng)
        marimba.note(bb + 0.0, 0.5, n(arp[-1]) + 12, 50, rng=rng)
        marimba.note(bb + 2.0, 0.5, n(arp[2]) + 12, 46, rng=rng)

    # A (Bars 4-11)
    for bar, (arp, root) in enumerate(chords_A):
        groove_bar(16.0 + bar * 4.0, arp, root, intensity=1)
    add_melody(flute, mel_A, 16.0, rng, jitter=0.014, vel_jitter=4, legato=0.95)
    flute.cc_ramp(16.0, 48.0, 11, 88, 108, steps=12)

    # B (Bars 12-19)
    for bar, (arp, root) in enumerate(chords_B):
        groove_bar(48.0 + bar * 4.0, arp, root, intensity=2)
    add_melody(flute, mel_B, 48.0, rng, jitter=0.012, vel_jitter=5, legato=0.96)
    flute.cc_ramp(48.0, 80.0, 11, 98, 114, steps=12)
    # Piano doubles soaring highlights in B
    add_melody(piano, [(o, d, p, max(50, v - 22)) for o, d, p, v in mel_B if p and d >= 1.0],
               48.0, rng, jitter=0.01, vel_jitter=3)

    # A' (Bars 20-27)
    for bar, (arp, root) in enumerate(chords_A):
        groove_bar(80.0 + bar * 4.0, arp, root, intensity=2)
    add_melody(flute, mel_A, 80.0, rng, jitter=0.012, vel_jitter=4, legato=0.96)
    # Piano counter sparkle an octave below on selected beats
    add_melody(piano, [(o, d, p, max(48, v - 26)) for o, d, p, v in mel_A[::2] if p],
               80.0, rng, jitter=0.015, vel_jitter=4, octave_shift=-1)

    # Outro (Bars 28-31)
    for bar in range(4):
        bb = 112.0 + bar * 4.0
        arp, root = chords_A[[0, 4, 6, 7][bar]]
        add_arpeggio(guitar, arp, bb, [0, 2, 1, 3, 2, 1], 0.5,
                     [66, 54, 56, 62, 52, 48], rng, note_dur_mult=2.0)
        for i in range(4):
            drums.note(bb + i * 1.0, 0.2, 70, 38 - bar * 5, rng=rng)
        marimba.note(bb + 0.0, 0.6, n(arp[-1]) + 12, 48 - bar * 4, rng=rng)
    add_pad_chord(guitar, ["G3", "B3", "D4", "A4", "G5"], 128.0, 3.6, 62, rng, strum=0.05)
    piano.pedal(128.0, 131.6)
    add_pad_chord(piano, ["G3", "B3", "D4", "A4"], 128.0, 3.6, 54, rng, strum=0.05)
    flute.note(128.0, 3.2, n("G5"), 68, rng=rng)
    return song


# ===========================================================================
# TRACK 03: 03_letters_in_amber.ogg — F Major, 84 BPM (3/4 WALTZ!)
# Felt/Soft Piano + Plucked Pizzicato/Cello + Music Box + Subtle Strings
# Form: Intro(4) + A(8) + A'(8) + B(8) + A''(4) + Outro(4) = 36 bars (~77.1s + tail)
# ===========================================================================

def compose_03_letters_in_amber() -> MidiSong:
    song = MidiSong("Letters in Amber", bpm=84.0, num=3, den=4, key_sf=-1, key_mi=0, seed=103)
    rng = song.rng

    piano = song.add_track("Soft Felt Piano", GM_PIANO, volume=98, pan=58, reverb=90, chorus=12, expression=86)
    pizz = song.add_track("Pizzicato Strings", GM_PIZZICATO, volume=76, pan=84, reverb=74, chorus=8)
    cello = song.add_track("Warm Cello", GM_CELLO, volume=80, pan=42, reverb=88, chorus=16, expression=80)
    mbox = song.add_track("Music Box", GM_MUSIC_BOX, volume=72, pan=78, reverb=98, chorus=20)
    strings = song.add_track("Subtle Strings", GM_SLOW_STRINGS, volume=64, pan=64, reverb=104, chorus=34, expression=68)

    chords_A = [
        (["F3", "A3", "C4", "G4"], "F2"),
        (["E3", "G3", "C4", "E4"], "E2"),
        (["D3", "F3", "A3", "C4"], "D2"),
        (["C3", "E3", "A3", "C4"], "C2"),
        (["Bb2", "F3", "A3", "D4"], "Bb1"),
        (["A2", "F3", "A3", "C4"], "A1"),
        (["G2", "D3", "F3", "Bb3"], "G1"),
        (["C3", "G3", "Bb3", "E4"], "C2"),
    ]
    chords_B = [
        (["Bb2", "F3", "A3", "D4"], "Bb1"),
        (["Bb2", "E3", "G3", "C4"], "Bb1"),
        (["A2", "E3", "G3", "C4"], "A1"),
        (["D3", "F3", "A3", "C4"], "D2"),
        (["G2", "D3", "F3", "Bb3"], "G1"),
        (["A2", "E3", "G3", "C#4"], "A1"),
        (["D3", "F3", "A3", "C4"], "D2"),
        (["C3", "F3", "G3", "Bb3"], "C2"),
    ]

    def waltz_bar(bb: float, arp: Sequence[str], root: str, gentle: bool = False) -> None:
        piano.pedal(bb, bb + 3.0)
        # Classic delicate oom-pah-pah
        vel_b = 56 if gentle else 64
        vel_c = 44 if gentle else 52
        piano.note(bb, 2.8, n(root) + 12, vel_b, rng=rng, jitter_beats=0.015)
        for beat in (1.0, 2.0):
            piano.note(bb + beat, 0.95, n(arp[1]), vel_c, rng=rng, jitter_beats=0.014)
            piano.note(bb + beat, 0.95, n(arp[2]), vel_c + 2, rng=rng, jitter_beats=0.014)
        # Pizzicato playful woodsy pluck on beat 1 (and soft 3)
        pizz.note(bb, 0.6, n(root) + 12, 54 if gentle else 64, rng=rng)
        pizz.note(bb + 2.0, 0.5, n(arp[2]), 44 if gentle else 52, rng=rng)
        # Warm cello sustained bass
        if not gentle:
            cello.note(bb, 2.85, n(root) + 12, 62, rng=rng)

    # 8 bars x 3 beats = 24 beats per section
    mel_A: List[Tuple[float, float, Optional[str], int]] = [
        (0.0, 1.5, "C5", 72), (1.5, 0.5, "D5", 74), (2.0, 1.0, "F5", 80),
        (3.0, 2.0, "E5", 78), (5.0, 1.0, "C5", 70),
        (6.0, 1.0, "D5", 74), (7.0, 1.0, "F5", 80), (8.0, 1.0, "A5", 86),
        (9.0, 2.0, "G5", 82), (11.0, 1.0, "E5", 72),
        (12.0, 1.5, "F5", 80), (13.5, 0.5, "G5", 82), (14.0, 1.0, "A5", 88),
        (15.0, 1.5, "F5", 80), (16.5, 0.5, "E5", 74), (17.0, 1.0, "D5", 72),
        (18.0, 1.5, "D5", 74), (19.5, 0.5, "F5", 78), (20.0, 1.0, "G5", 82),
        (21.0, 2.5, "E5", 76),
    ]
    mel_B: List[Tuple[float, float, Optional[str], int]] = [
        (0.0, 1.0, "F5", 82), (1.0, 1.0, "A5", 88), (2.0, 1.0, "Bb5", 92),
        (3.0, 2.0, "G5", 84), (5.0, 1.0, "F5", 78),
        (6.0, 1.0, "E5", 80), (7.0, 1.0, "G5", 86), (8.0, 1.0, "C6", 94),
        (9.0, 2.0, "A5", 88), (11.0, 1.0, "F5", 78),
        (12.0, 1.5, "G5", 84), (13.5, 0.5, "F5", 78), (14.0, 1.0, "D5", 74),
        (15.0, 1.5, "E5", 80), (16.5, 0.5, "G5", 84), (17.0, 1.0, "A5", 88),
        (18.0, 2.0, "F5", 82), (20.0, 1.0, "D5", 74),
        (21.0, 1.5, "G5", 80), (22.5, 1.0, "E5", 74),
    ]

    # Intro (4 bars = 12 beats)
    for bar in range(4):
        bb = bar * 3.0
        arp, root = chords_A[[0, 4, 2, 7][bar]]
        waltz_bar(bb, arp, root, gentle=True)
        mbox.note(bb + 0.0, 1.8, n(arp[-1]) + 12, 60, rng=rng)
        mbox.note(bb + 1.5, 1.2, n(arp[2]) + 12, 50, rng=rng)

    # A (Bars 4-11 = beats 12..36)
    for bar, (arp, root) in enumerate(chords_A):
        waltz_bar(12.0 + bar * 3.0, arp, root, gentle=False)
    add_melody(piano, mel_A, 12.0, rng, jitter=0.016, vel_jitter=4, legato=0.98)
    for bar in (0, 2, 4, 6):
        mbox.note(12.0 + bar * 3.0, 2.2, n(chords_A[bar][0][-1]) + 12, 52, rng=rng)

    # A' (Bars 12-19 = beats 36..60) — Music box echoes melody gently + soft strings!
    for bar, (arp, root) in enumerate(chords_A):
        bb = 36.0 + bar * 3.0
        waltz_bar(bb, arp, root, gentle=False)
        add_pad_chord(strings, [arp[1], arp[2], arp[-1]], bb, 3.0, 56, rng)
    add_melody(piano, mel_A, 36.0, rng, jitter=0.015, vel_jitter=4, legato=0.98)
    add_melody(mbox, [(o, d, p, max(44, v - 18)) for o, d, p, v in mel_A], 36.0, rng, jitter=0.018, vel_jitter=3)
    strings.cc_ramp(36.0, 60.0, 11, 52, 78, steps=12)

    # B (Bars 20-27 = beats 60..84)
    for bar, (arp, root) in enumerate(chords_B):
        bb = 60.0 + bar * 3.0
        waltz_bar(bb, arp, root, gentle=False)
        add_pad_chord(strings, [arp[0], arp[2], arp[-1]], bb, 3.0, 64, rng)
    add_melody(piano, mel_B, 60.0, rng, jitter=0.014, vel_jitter=4, legato=0.98)
    add_melody(cello, [(o, d, p, max(48, v - 18)) for o, d, p, v in mel_B if d >= 1.0],
               60.0, rng, jitter=0.016, vel_jitter=3, octave_shift=-1)
    strings.cc_ramp(60.0, 84.0, 11, 78, 92, steps=12)

    # A'' (Bars 28-31 = beats 84..96) — sweet half-phrase wind-down
    for bar in range(4):
        bb = 84.0 + bar * 3.0
        arp, root = chords_A[[0, 4, 6, 7][bar]]
        waltz_bar(bb, arp, root, gentle=True)
        add_pad_chord(strings, [arp[1], arp[-1]], bb, 3.0, 48 - bar * 4, rng)
    tag = [
        (0.0, 1.5, "C5", 66), (1.5, 0.5, "D5", 68), (2.0, 1.0, "F5", 72),
        (3.0, 2.0, "A5", 76), (5.0, 1.0, "F5", 68),
        (6.0, 1.5, "G5", 70), (7.5, 0.5, "F5", 66), (8.0, 1.0, "D5", 62),
        (9.0, 2.5, "E5", 64),
    ]
    add_melody(piano, tag, 84.0, rng, jitter=0.016, vel_jitter=3)
    add_melody(mbox, tag, 84.0, rng, jitter=0.02, vel_jitter=3)

    # Outro (Bars 32-35 = beats 96..108)
    for bar in range(3):
        bb = 96.0 + bar * 3.0
        arp, root = chords_A[[0, 4, 0][bar]]
        waltz_bar(bb, arp, root, gentle=True)
        mbox.note(bb, 2.6, n(["F6", "D6", "C6"][bar]), 56 - bar * 6, rng=rng)
    piano.pedal(105.0, 108.5)
    add_pad_chord(piano, ["F3", "A3", "C4", "G4", "F5"], 105.0, 3.4, 52, rng, strum=0.06)
    mbox.note(105.0, 3.2, n("F6"), 48, rng=rng)
    return song


# ===========================================================================
# TRACK 04: 04_lemon_soda_afternoon.ogg — C Major, 116 BPM
# Rhodes EP + Pizzicato Strings + Playful Clarinet + Vibraphone + Brush/Woodblock
# Form: Intro(4) + A(8) + B(8) + A'(8) + Outro(4) + ring(1) = 32 bars (~66.2s + tail)
# Wait: 36 bars = 74.5s + tail = ~77s! Let's add a jaunty 4-bar Bridge/Tag!
# ===========================================================================

def compose_04_lemon_soda_afternoon() -> MidiSong:
    song = MidiSong("Lemon Soda Afternoon", bpm=116.0, num=4, den=4, key_sf=0, key_mi=0, seed=104)
    rng = song.rng

    rhodes = song.add_track("Rhodes EP", GM_RHODES, volume=102, pan=48, reverb=64, chorus=28)
    pizz = song.add_track("Pizzicato Strings", GM_PIZZICATO, volume=78, pan=88, reverb=58, chorus=6)
    clarinet = song.add_track("Clarinet", GM_CLARINET, volume=96, pan=62, reverb=72, chorus=12, expression=96)
    vibes = song.add_track("Vibraphone", GM_VIBRAPHONE, volume=72, pan=96, reverb=78, chorus=20)
    bass = song.add_track("Finger Bass", GM_FINGER_BASS, volume=92, pan=64, reverb=26, chorus=0)
    drums = song.add_track("Cafe Brush Kit", program=40, volume=76, pan=72, reverb=42, is_drum=True)

    # Gentle swing on offbeat 8ths
    def sw(beat: float) -> float:
        frac = beat - math.floor(beat)
        if abs(frac - 0.5) < 0.02:
            return math.floor(beat) + 0.58
        return beat

    chords_A = [
        (["C3", "E3", "B3", "D4"], "C2"),
        (["A2", "E3", "G3", "C#4"], "A1"),  # A7 warm jazz turn
        (["D3", "F3", "C4", "E4"], "D2"),
        (["G2", "F3", "B3", "E4"], "G1"),   # G13
        (["E3", "G3", "B3", "D4"], "E2"),
        (["A2", "E3", "G3", "C4"], "A1"),
        (["D3", "F3", "A3", "C4"], "D2"),
        (["G2", "F3", "A3", "B3"], "G1"),
    ]
    chords_B = [
        (["F3", "A3", "C4", "E4"], "F2"),
        (["F3", "Ab3", "C4", "D4"], "F2"),  # classic bittersweet Fm6!
        (["E3", "G3", "B3", "D4"], "E2"),
        (["A2", "E3", "G3", "C4"], "A1"),
        (["D3", "F3", "A3", "C4"], "D2"),
        (["G2", "F3", "B3", "D4"], "G1"),
        (["C3", "E3", "B3", "D4"], "C2"),
        (["G2", "D3", "F3", "B3"], "G1"),
    ]

    def cafe_bar(bb: float, chord: Sequence[str], root: str, active: bool = True) -> None:
        # Warm swung Rhodes comping
        hits = [(0.0, 1.3, 62), (1.5, 0.7, 54), (2.5, 1.1, 60)]
        for off, dur, vel in hits:
            st = bb + sw(off)
            for nm in chord:
                rhodes.note(st, dur, n(nm), vel, rng=rng, jitter_beats=0.01)
        if active:
            # Playful pizzicato offbeats
            pizz.note(bb + sw(1.0), 0.35, n(chord[2]) + 12, 56, rng=rng)
            pizz.note(bb + sw(3.0), 0.35, n(chord[-1]) + 12, 58, rng=rng)
            pizz.note(bb + sw(3.5), 0.35, n(chord[1]) + 12, 48, rng=rng)
            # Walking bass bounce
            add_bass_pattern(bass, root, bb, [(0.0, 0.9, 0, 74), (1.0, 0.9, 7, 62),
                                              (2.0, 0.9, 4, 66), (3.0, 0.8, 5, 64)], rng)
            # Brush & cute woodblock groove
            for i in range(4):
                drums.note(bb + i, 0.3, 42, 46, rng=rng)
                drums.note(bb + sw(i + 0.5), 0.25, 42, 34, rng=rng)
            drums.note(bb + 1.0, 0.2, 38, 42, rng=rng)  # gentle brush tap
            drums.note(bb + 3.0, 0.2, 38, 44, rng=rng)
            drums.note(bb + sw(2.5), 0.15, 76, 38, rng=rng)  # woodblock pop!
            # Vibraphone fizz
            vibes.note(bb + 0.0, 1.4, n(chord[-1]) + 12, 50, rng=rng)
            vibes.note(bb + sw(2.5), 1.0, n(chord[2]) + 12, 46, rng=rng)

    def add_swung_melody(tr: MidiTrack, events: Sequence[Tuple[float, float, Optional[str], int]],
                         start: float, oct_shift: int = 0) -> None:
        for off, dur, p_name, vel in events:
            if p_name is None:
                continue
            st = start + sw(off)
            tr.note(st, dur, n(p_name) + oct_shift * 12, vel, rng=rng,
                    jitter_beats=0.012, vel_jitter=4, legato=0.92)

    mel_A: List[Tuple[float, float, Optional[str], int]] = [
        (0.0, 0.5, "E5", 84), (0.5, 0.5, "G5", 90), (1.0, 1.0, "B5", 96), (2.0, 0.5, "A5", 88), (2.5, 0.5, "G5", 84), (3.0, 0.75, "E5", 82),
        (4.0, 0.5, "F5", 86), (4.5, 0.5, "E5", 84), (5.0, 1.0, "C#5", 88), (6.0, 1.5, "E5", 86),
        (8.0, 0.5, "F5", 88), (8.5, 0.5, "A5", 94), (9.0, 1.0, "C6", 100), (10.0, 0.5, "B5", 92), (10.5, 0.5, "A5", 86), (11.0, 0.75, "G5", 84),
        (12.0, 1.5, "E5", 88), (13.5, 0.5, "D5", 80), (14.0, 1.0, "F5", 86), (15.0, 0.5, "G5", 84),
        (16.0, 0.5, "G5", 88), (16.5, 0.5, "B5", 94), (17.0, 1.0, "D6", 102), (18.0, 0.5, "B5", 92), (18.5, 0.5, "G5", 86), (19.0, 0.75, "E5", 82),
        (20.0, 1.0, "G5", 90), (21.0, 0.5, "E5", 84), (21.5, 0.5, "C5", 80), (22.0, 1.5, "E5", 86),
        (24.0, 0.5, "F5", 88), (24.5, 0.5, "G5", 90), (25.0, 1.0, "A5", 96), (26.0, 0.5, "G5", 90), (26.5, 0.5, "F5", 84), (27.0, 0.75, "D5", 80),
        (28.0, 1.25, "E5", 90), (29.5, 0.5, "D5", 82), (30.0, 1.5, "B4", 82),
    ]
    mel_B: List[Tuple[float, float, Optional[str], int]] = [
        (0.0, 1.0, "A5", 94), (1.0, 0.5, "C6", 98), (1.5, 0.5, "A5", 92), (2.0, 1.0, "G5", 88), (3.0, 1.0, "E5", 84),
        (4.0, 1.0, "Ab5", 96), (5.0, 0.5, "C6", 100), (5.5, 0.5, "Ab5", 92), (6.0, 1.5, "F5", 88),
        (8.0, 0.5, "G5", 88), (8.5, 0.5, "B5", 94), (9.0, 1.0, "D6", 102), (10.0, 0.5, "B5", 94), (10.5, 0.5, "G5", 86), (11.0, 1.0, "E5", 84),
        (12.0, 1.5, "G5", 92), (13.5, 0.5, "E5", 84), (14.0, 1.5, "C5", 82),
        (16.0, 0.5, "F5", 88), (16.5, 0.5, "A5", 92), (17.0, 1.0, "C6", 98), (18.0, 0.5, "A5", 92), (18.5, 0.5, "F5", 86), (19.0, 1.0, "D5", 82),
        (20.0, 1.0, "G5", 92), (21.0, 0.5, "B5", 96), (21.5, 0.5, "A5", 90), (22.0, 1.5, "F5", 86),
        (24.0, 1.0, "E5", 90), (25.0, 0.5, "G5", 94), (25.5, 0.5, "B5", 98), (26.0, 1.5, "E5", 90),
        (28.0, 1.0, "D5", 86), (29.0, 0.5, "F5", 88), (29.5, 0.5, "G5", 92), (30.0, 1.5, "B4", 84),
    ]

    # Intro (4 bars)
    for bar in range(4):
        cafe_bar(bar * 4.0, chords_A[bar][0], chords_A[bar][1], active=(bar >= 2))
        vibes.note(bar * 4.0, 1.5, n(["E5", "G5", "A5", "B5"][bar]), 60, rng=rng)

    # A (Bars 4-11 = beats 16..48)
    for bar, (ch, rt) in enumerate(chords_A):
        cafe_bar(16.0 + bar * 4.0, ch, rt)
    add_swung_melody(clarinet, mel_A, 16.0)

    # B (Bars 12-19 = beats 48..80)
    for bar, (ch, rt) in enumerate(chords_B):
        cafe_bar(48.0 + bar * 4.0, ch, rt)
    add_swung_melody(clarinet, mel_B, 48.0)
    add_swung_melody(vibes, [(o, d, p, max(44, v - 30)) for o, d, p, v in mel_B if d >= 1.0], 48.0)

    # A' (Bars 20-27 = beats 80..112) — vibes & clarinet duet!
    for bar, (ch, rt) in enumerate(chords_A):
        cafe_bar(80.0 + bar * 4.0, ch, rt)
    add_swung_melody(clarinet, mel_A, 80.0)
    add_swung_melody(vibes, [(o, d, p, max(44, v - 28)) for o, d, p, v in mel_A], 80.0)

    # Cute 4-bar Playful Tag (Bars 28-31 = beats 112..128)
    for bar in range(4):
        ch, rt = chords_A[[0, 2, 3, 0][bar]]
        cafe_bar(112.0 + bar * 4.0, ch, rt, active=(bar < 3))
    add_swung_melody(clarinet, [
        (0.0, 0.5, "E5", 82), (0.5, 0.5, "G5", 86), (1.0, 1.5, "B5", 90),
        (4.0, 0.5, "A5", 84), (4.5, 0.5, "F5", 80), (5.0, 1.5, "D5", 78),
        (8.0, 0.5, "F5", 80), (8.5, 0.5, "G5", 84), (9.0, 1.5, "B4", 78),
        (12.0, 2.5, "E5", 76),
    ], 112.0)

    # Outro ring (Bars 32-35 = beats 128..144)
    for bar in range(3):
        ch, rt = chords_B[[0, 1, 6][bar]]
        cafe_bar(128.0 + bar * 4.0, ch, rt, active=False)
        vibes.note(128.0 + bar * 4.0, 2.0, n(["E6", "D6", "G5"][bar]), 54 - bar * 4, rng=rng)
    add_pad_chord(rhodes, ["C3", "E3", "B3", "D4", "G4"], 140.0, 3.6, 56, rng, strum=0.06)
    vibes.note(140.0, 3.4, n("E6"), 52, rng=rng)
    return song


# ===========================================================================
# TRACK 05: 05_eaves_in_summer_rain.ogg — A minor -> C Major, 74 BPM
# Intimate Soft Piano + Orchestral Harp + Warm Low Pad + Soft Cello
# Form: Intro(2) + A(8) + B(8) + A'(6) = 24 bars (~77.8s + tail)
# ===========================================================================

def compose_05_eaves_in_summer_rain() -> MidiSong:
    song = MidiSong("Eaves in Summer Rain", bpm=74.0, num=4, den=4, key_sf=0, key_mi=1, seed=105)
    rng = song.rng

    piano = song.add_track("Intimate Piano", GM_PIANO, volume=102, pan=58, reverb=96, chorus=10, expression=86)
    harp = song.add_track("Rain Harp", GM_HARP, volume=82, pan=84, reverb=102, chorus=22, expression=80)
    pad = song.add_track("Warm Low Pad", GM_WARM_PAD, volume=68, pan=64, reverb=110, chorus=42, expression=66)
    cello = song.add_track("Solo Cello", GM_CELLO, volume=80, pan=42, reverb=94, chorus=16, expression=72)

    chords_Am = [
        (["A2", "E3", "G3", "B3"], "A1"),
        (["G2", "D3", "E3", "B3"], "G1"),
        (["F2", "C3", "E3", "A3"], "F1"),
        (["E2", "B2", "D3", "G3"], "E1"),
        (["D2", "A2", "C3", "E3"], "D1"),
        (["C2", "G2", "C3", "E3"], "C1"),
        (["B1", "F2", "A2", "D3"], "B1"),
        (["E2", "B2", "D3", "G#3"], "E1"),
    ]
    chords_C = [
        (["F2", "C3", "E3", "A3"], "F1"),
        (["F2", "D3", "G3", "B3"], "F1"),
        (["E2", "B2", "D3", "G3"], "E1"),
        (["A2", "E3", "G3", "C4"], "A1"),
        (["D2", "A2", "C3", "E3"], "D1"),
        (["G2", "D3", "F3", "C4"], "G1"),
        (["C2", "G2", "B2", "D3"], "C1"),
        (["B1", "E2", "G#2", "D3"], "B1"),
    ]

    def rain_bar(bb: float, arp: Sequence[str], root: str, with_cello: bool = False) -> None:
        piano.pedal(bb, bb + 4.0)
        harp.pedal(bb, bb + 4.0)
        # Gentle raindrop harp pattern (8ths shimmering high)
        add_arpeggio(harp, arp, bb, [2, 3, 1, 2, 3, 2, 3, 1], 0.5,
                     [52, 46, 44, 48, 54, 46, 50, 42], rng, note_dur_mult=2.6, octave_add=1)
        # Sparse warm piano bass & low harmony
        piano.note(bb, 3.8, n(root) + 12, 54, rng=rng, jitter_beats=0.018)
        piano.note(bb + 1.0, 2.8, n(arp[1]) + 12, 44, rng=rng, jitter_beats=0.018)
        piano.note(bb + 2.5, 1.5, n(arp[2]) + 12, 46, rng=rng, jitter_beats=0.018)
        add_pad_chord(pad, [arp[0], arp[2], arp[-1]], bb, 4.0, 56, rng)
        if with_cello:
            cello.note(bb, 3.9, n(root) + 12, 62, rng=rng)

    mel_Am: List[Tuple[float, float, Optional[str], int]] = [
        (0.0, 1.5, "E5", 74), (1.5, 0.5, "D5", 68), (2.0, 1.0, "C5", 66), (3.0, 1.0, "B4", 62),
        (4.0, 2.0, "D5", 70), (6.0, 1.0, "B4", 62), (7.0, 1.0, "A4", 58),
        (8.0, 1.5, "C5", 70), (9.5, 0.5, "B4", 64), (10.0, 1.0, "A4", 62), (11.0, 1.0, "E4", 56),
        (12.0, 2.5, "G4", 64), (15.0, 0.5, "A4", 62), (15.5, 0.5, "B4", 64),
        (16.0, 1.5, "C5", 72), (17.5, 0.5, "D5", 74), (18.0, 1.5, "E5", 78), (19.5, 0.5, "F5", 76),
        (20.0, 2.0, "E5", 76), (22.0, 1.0, "C5", 66), (23.0, 1.0, "A4", 62),
        (24.0, 1.5, "B4", 68), (25.5, 0.5, "C5", 70), (26.0, 1.5, "D5", 72), (27.5, 0.5, "C5", 66),
        (28.0, 3.0, "B4", 68),
    ]
    mel_C: List[Tuple[float, float, Optional[str], int]] = [
        (0.0, 1.0, "A4", 70), (1.0, 0.5, "C5", 74), (1.5, 0.5, "E5", 80), (2.0, 1.5, "A5", 86), (3.5, 0.5, "G5", 78),
        (4.0, 2.0, "G5", 82), (6.0, 1.0, "F5", 74), (7.0, 1.0, "D5", 70),
        (8.0, 1.5, "E5", 78), (9.5, 0.5, "D5", 72), (10.0, 1.0, "C5", 70), (11.0, 1.0, "G4", 64),
        (12.0, 2.0, "C5", 74), (14.0, 1.0, "D5", 72), (15.0, 1.0, "E5", 76),
        (16.0, 1.5, "F5", 80), (17.5, 0.5, "E5", 74), (18.0, 1.0, "D5", 72), (19.0, 1.0, "C5", 68),
        (20.0, 1.5, "D5", 74), (21.5, 0.5, "E5", 76), (22.0, 1.5, "F5", 80), (23.5, 0.5, "E5", 74),
        (24.0, 2.0, "E5", 78), (26.0, 1.0, "D5", 72), (27.0, 1.0, "C5", 68),
        (28.0, 2.5, "B4", 68), (30.5, 1.0, "G#4", 62),
    ]

    # Intro (2 bars = 8 beats)
    for bar in range(2):
        rain_bar(bar * 4.0, chords_Am[bar][0], chords_Am[bar][1])

    # A (8 bars = beats 8..40)
    for bar, (arp, rt) in enumerate(chords_Am):
        rain_bar(8.0 + bar * 4.0, arp, rt, with_cello=(bar >= 4))
    add_melody(piano, mel_Am, 8.0, rng, jitter=0.018, vel_jitter=4, legato=0.98)
    pad.cc_ramp(8.0, 40.0, 11, 56, 78, steps=12)

    # B (8 bars = beats 40..72) — clouds part into warm C Major!
    for bar, (arp, rt) in enumerate(chords_C):
        rain_bar(40.0 + bar * 4.0, arp, rt, with_cello=True)
    add_melody(piano, mel_C, 40.0, rng, jitter=0.016, vel_jitter=4, legato=0.98)
    add_melody(cello, [(o, d, p, max(46, v - 16)) for o, d, p, v in mel_C if d >= 1.5],
               40.0, rng, jitter=0.02, vel_jitter=3, octave_shift=-1)
    pad.cc_ramp(40.0, 72.0, 11, 78, 92, steps=12)

    # A' (6 bars = beats 72..96) — tender return & quiet Am9 lingering rain
    end_chords = chords_Am[:4] + [(["F2", "C3", "E3", "A3"], "F1"), (["A2", "E3", "G3", "B3"], "A1")]
    for bar, (arp, rt) in enumerate(end_chords):
        rain_bar(72.0 + bar * 4.0, arp, rt, with_cello=(bar < 4))
    add_melody(piano, [
        (0.0, 1.5, "E5", 70), (1.5, 0.5, "D5", 64), (2.0, 1.5, "C5", 62),
        (4.0, 2.0, "D5", 64), (6.0, 1.5, "B4", 58),
        (8.0, 1.5, "C5", 64), (9.5, 0.5, "B4", 58), (10.0, 2.0, "A4", 56),
        (12.0, 2.5, "G4", 56),
        (16.0, 2.0, "A4", 54), (18.0, 2.0, "C5", 52),
        (20.0, 3.6, "B4", 50),
    ], 72.0, rng, jitter=0.02, vel_jitter=3)
    pad.cc_ramp(72.0, 96.0, 11, 78, 42, steps=10)
    return song


# ===========================================================================
# TRACK 06: 06_cicada_sunset.ogg — Eb Major, 76 BPM
# Expressive Piano + Solo Violin/Strings + French Horn/Cello Pad
# Form: Intro(2) + A(8) + B(8) + A'(6) = 24 bars (~75.8s + tail)
# ===========================================================================

def compose_06_cicada_sunset() -> MidiSong:
    song = MidiSong("Cicada Sunset", bpm=76.0, num=4, den=4, key_sf=-3, key_mi=0, seed=106)
    rng = song.rng

    piano = song.add_track("Expressive Piano", GM_PIANO, volume=106, pan=62, reverb=88, chorus=12)
    violin = song.add_track("Solo Violin", GM_VIOLIN, volume=88, pan=44, reverb=98, chorus=26, expression=92)
    strings = song.add_track("Sunset Strings", GM_SLOW_STRINGS, volume=74, pan=74, reverb=106, chorus=38, expression=74)
    horn = song.add_track("French Horn", GM_FRENCH_HORN, volume=66, pan=36, reverb=98, chorus=18, expression=68)
    cello = song.add_track("Warm Cello", GM_CELLO, volume=82, pan=80, reverb=92, chorus=16, expression=78)

    chords_A = [
        (["Eb3", "Bb3", "F4", "G4"], "Eb2"),
        (["D3", "Bb3", "F4", "Bb4"], "D2"),
        (["C3", "G3", "Bb3", "Eb4"], "C2"),
        (["Bb2", "G3", "Bb3", "Eb4"], "Bb1"),
        (["Ab2", "Eb3", "G3", "C4"], "Ab1"),
        (["G2", "Eb3", "Bb3", "Eb4"], "G1"),
        (["F2", "C3", "Eb3", "Ab3"], "F1"),
        (["Bb2", "F3", "Ab3", "Eb4"], "Bb1"),
    ]
    chords_B = [
        (["Ab2", "Eb3", "G3", "C4"], "Ab1"),
        (["Ab2", "D3", "F3", "Bb3"], "Ab1"),
        (["G2", "D3", "F3", "Bb3"], "G1"),
        (["C3", "G3", "Bb3", "E4"], "C2"),  # C7 secondary dominant into Fm!
        (["F2", "C3", "Eb3", "Ab3"], "F1"),
        (["Ab2", "Cb3", "Eb3", "F3"], "Ab1"),  # Abm6 aching golden-hour tear!
        (["Bb2", "G3", "Bb3", "Eb4"], "Bb1"),
        (["Bb2", "F3", "Ab3", "D4"], "Bb1"),
    ]

    def sunset_bar(bb: float, arp: Sequence[str], root: str, swell: bool = False) -> None:
        piano.pedal(bb, bb + 4.0)
        add_arpeggio(piano, arp, bb, [0, 1, 2, 3, 2, 1, 2, 3], 0.5,
                     [62, 54, 58, 66, 56, 52, 60, 62] if not swell else [72, 62, 68, 76, 66, 62, 70, 72],
                     rng, note_dur_mult=2.2)
        piano.note(bb, 3.8, n(root) + 12, 68 if not swell else 78, rng=rng)
        add_pad_chord(strings, [arp[0], arp[2], arp[-1]], bb, 4.0, 58 if not swell else 72, rng)
        cello.note(bb, 3.9, n(root) + 12, 66 if not swell else 78, rng=rng)
        if swell:
            horn.note(bb, 3.9, n(arp[1]), 62, rng=rng)

    mel_A: List[Tuple[float, float, Optional[str], int]] = [
        (0.0, 1.5, "G5", 88), (1.5, 0.5, "F5", 80), (2.0, 1.0, "Eb5", 78), (3.0, 1.0, "Bb4", 72),
        (4.0, 1.5, "F5", 84), (5.5, 0.5, "G5", 88), (6.0, 1.5, "Bb5", 96), (7.5, 0.5, "Ab5", 86),
        (8.0, 1.0, "G5", 88), (9.0, 0.5, "Eb5", 80), (9.5, 0.5, "G5", 84), (10.0, 1.5, "C6", 102), (11.5, 0.5, "Bb5", 92),
        (12.0, 2.0, "G5", 86), (14.0, 1.0, "F5", 78), (15.0, 1.0, "Eb5", 76),
        (16.0, 1.5, "C5", 76), (17.5, 0.5, "Eb5", 80), (18.0, 1.0, "G5", 88), (19.0, 1.0, "Ab5", 90),
        (20.0, 1.5, "Bb5", 94), (21.5, 0.5, "G5", 84), (22.0, 1.5, "Eb5", 80), (23.5, 0.5, "F5", 78),
        (24.0, 1.5, "G5", 86), (25.5, 0.5, "Ab5", 88), (26.0, 1.5, "C6", 98), (27.5, 0.5, "Bb5", 90),
        (28.0, 2.5, "Ab5", 90), (30.5, 1.0, "G5", 82),
    ]
    mel_B: List[Tuple[float, float, Optional[str], int]] = [
        (0.0, 1.5, "C6", 100), (1.5, 0.5, "Bb5", 92), (2.0, 1.0, "Ab5", 88), (3.0, 1.0, "G5", 86),
        (4.0, 1.5, "Bb5", 96), (5.5, 0.5, "Ab5", 88), (6.0, 1.5, "F5", 84), (7.5, 0.5, "G5", 84),
        (8.0, 1.5, "Bb5", 96), (9.5, 0.5, "D6", 104), (10.0, 1.5, "C6", 100), (11.5, 0.5, "Bb5", 90),
        (12.0, 1.5, "G5", 90), (13.5, 0.5, "E5", 84), (14.0, 1.5, "Bb5", 94), (15.5, 0.5, "Ab5", 86),
        (16.0, 1.5, "Ab5", 94), (17.5, 0.5, "C6", 100), (18.0, 1.5, "Eb6", 108), (19.5, 0.5, "C6", 96),
        (20.0, 2.0, "Cb6", 102), (22.0, 1.0, "Ab5", 90), (23.0, 1.0, "F5", 84),
        (24.0, 1.5, "G5", 90), (25.5, 0.5, "Bb5", 96), (26.0, 1.5, "Eb6", 104), (27.5, 0.5, "Bb5", 90),
        (28.0, 3.0, "Ab5", 90),
    ]

    # Intro (2 bars)
    for bar in range(2):
        sunset_bar(bar * 4.0, chords_A[bar][0], chords_A[bar][1])

    # A (8 bars = beats 8..40)
    for bar, (arp, rt) in enumerate(chords_A):
        sunset_bar(8.0 + bar * 4.0, arp, rt)
    add_melody(piano, mel_A, 8.0, rng, jitter=0.015, vel_jitter=4, legato=0.98)
    add_melody(violin, [(o, d, p, max(48, v - 14)) for o, d, p, v in mel_A if o >= 16.0],
               8.0, rng, jitter=0.018, vel_jitter=3, legato=1.05)
    strings.cc_ramp(8.0, 40.0, 11, 56, 82, steps=12)

    # B (8 bars = beats 40..72) — glowing golden horn + soaring solo violin!
    for bar, (arp, rt) in enumerate(chords_B):
        sunset_bar(40.0 + bar * 4.0, arp, rt, swell=True)
    add_melody(violin, mel_B, 40.0, rng, jitter=0.014, vel_jitter=4, legato=1.05)
    add_melody(piano, [(o, d, p, max(54, v - 14)) for o, d, p, v in mel_B], 40.0, rng, jitter=0.014, vel_jitter=4)
    strings.cc_ramp(40.0, 64.0, 11, 82, 108, steps=10)
    horn.cc_ramp(40.0, 72.0, 11, 62, 86, steps=10)

    # A' (6 bars = beats 72..96) — wistful sunset fade back to horizon
    tail_chords = chords_A[:4] + [(["Ab2", "Eb3", "G3", "C4"], "Ab1"), (["Eb3", "Bb3", "F4", "G4"], "Eb2")]
    for bar, (arp, rt) in enumerate(tail_chords):
        sunset_bar(72.0 + bar * 4.0, arp, rt, swell=False)
    add_melody(piano, [
        (0.0, 1.5, "G5", 76), (1.5, 0.5, "F5", 70), (2.0, 2.0, "Eb5", 68),
        (4.0, 1.5, "F5", 72), (5.5, 0.5, "G5", 74), (6.0, 2.0, "Bb5", 78),
        (8.0, 2.0, "G5", 72), (10.0, 2.0, "Eb5", 66),
        (12.0, 2.5, "F5", 66),
        (16.0, 2.0, "Eb5", 62), (18.0, 2.0, "C5", 58),
        (20.0, 3.6, "F5", 56),
    ], 72.0, rng, jitter=0.018, vel_jitter=3)
    violin.note(92.0, 3.6, n("G5"), 56, rng=rng)
    strings.cc_ramp(72.0, 96.0, 11, 78, 44, steps=10)
    return song


# ===========================================================================
# TRACK 07: 07_harbor_lanterns.ogg — E Major pentatonic-inflected, 98 BPM
# Koto + Harp + Flute + Timpani/Taiko + Tubular Bells + Warm Strings
# Form: Intro(4) + A(8) + B(8) + A'(8) + Outro(4) = 32 bars (~78.4s + tail)
# ===========================================================================

def compose_07_harbor_lanterns() -> MidiSong:
    song = MidiSong("Harbor Lanterns", bpm=98.0, num=4, den=4, key_sf=4, key_mi=0, seed=107)
    rng = song.rng

    koto = song.add_track("Koto", GM_KOTO, volume=92, pan=38, reverb=84, chorus=12)
    harp = song.add_track("Lantern Harp", GM_HARP, volume=86, pan=88, reverb=94, chorus=20)
    flute = song.add_track("Festival Flute", GM_FLUTE, volume=98, pan=62, reverb=88, chorus=18, expression=98)
    strings = song.add_track("Warm Strings", GM_SLOW_STRINGS, volume=70, pan=64, reverb=102, chorus=34, expression=72)
    timpani = song.add_track("Timpani", GM_TIMPANI, volume=78, pan=50, reverb=90, chorus=0)
    bells = song.add_track("Tubular Bells", GM_TUBULAR_BELLS, volume=68, pan=96, reverb=106, chorus=16)
    perc = song.add_track("Festival Perc", program=None, volume=72, pan=70, reverb=78, is_drum=True)

    # E Major pentatonic-inflected progression (E, F#, G#, B, C#)
    chords_A = [
        (["E3", "B3", "F#4", "G#4"], "E2"),
        (["C#3", "G#3", "B3", "E4"], "C#2"),
        (["A2", "E3", "B3", "C#4"], "A1"),
        (["B2", "F#3", "B3", "E4"], "B1"),  # Bsus4
        (["G#2", "D#3", "F#3", "B3"], "G#1"),
        (["C#3", "G#3", "B3", "E4"], "C#2"),
        (["F#2", "C#3", "E3", "A3"], "F#1"),
        (["B2", "F#3", "A3", "E4"], "B1"),
    ]
    chords_B = [
        (["A2", "E3", "B3", "C#4"], "A1"),
        (["B2", "F#3", "A3", "D#4"], "B1"),
        (["G#2", "D#3", "F#3", "B3"], "G#1"),
        (["C#3", "G#3", "B3", "E4"], "C#2"),
        (["F#2", "C#3", "E3", "A3"], "F#1"),
        (["G#2", "D#3", "F#3", "B3"], "G#1"),
        (["A2", "E3", "G#3", "C#4"], "A1"),
        (["B2", "F#3", "A3", "E4"], "B1"),
    ]

    def festival_bar(bb: float, arp: Sequence[str], root: str, grand: int = 1) -> None:
        harp.pedal(bb, bb + 4.0)
        # Shimmering lantern harp ripples
        add_arpeggio(harp, arp, bb, [0, 1, 2, 3, 2, 3, 1, 2], 0.5,
                     [62, 54, 58, 66, 56, 62, 52, 56], rng, note_dur_mult=2.2)
        # Koto rhythmic pentatonic ostinato
        add_arpeggio(koto, arp, bb, [0, 3, 2, 1, 3, 2], 0.5,
                     [68, 62, 56, 60, 64, 58], rng, note_dur_mult=1.2)
        koto.note(bb + 3.0, 0.9, n(arp[-1]) + 12, 60, rng=rng)
        # Distant taiko-like timpani + gentle festival woodblock
        if grand >= 1:
            timpani.note(bb, 1.5, n(root), 68 if grand == 1 else 78, rng=rng)
            if grand >= 2:
                timpani.note(bb + 2.5, 1.2, n(root) + 7 if n(root) < 42 else n(root), 58, rng=rng)
            perc.note(bb + 1.0, 0.15, 76, 36, rng=rng)
            perc.note(bb + 2.5, 0.15, 77, 34, rng=rng)
            perc.note(bb + 3.0, 0.15, 76, 38, rng=rng)
        add_pad_chord(strings, [arp[0], arp[2], arp[-1]], bb, 4.0, 56 if grand == 1 else 68, rng)

    mel_A: List[Tuple[float, float, Optional[str], int]] = [
        (0.0, 1.0, "B4", 84), (1.0, 0.5, "C#5", 88), (1.5, 0.5, "E5", 94), (2.0, 1.5, "F#5", 100), (3.5, 0.5, "E5", 88),
        (4.0, 1.5, "G#5", 102), (5.5, 0.5, "F#5", 92), (6.0, 1.0, "E5", 88), (7.0, 1.0, "C#5", 82),
        (8.0, 1.0, "E5", 90), (9.0, 0.5, "F#5", 94), (9.5, 0.5, "G#5", 98), (10.0, 1.5, "B5", 106), (11.5, 0.5, "G#5", 94),
        (12.0, 2.0, "F#5", 94), (14.0, 1.0, "E5", 86), (15.0, 1.0, "B4", 80),
        (16.0, 1.0, "C#5", 86), (17.0, 0.5, "E5", 92), (17.5, 0.5, "F#5", 96), (18.0, 1.5, "G#5", 100), (19.5, 0.5, "B5", 104),
        (20.0, 1.5, "G#5", 98), (21.5, 0.5, "F#5", 90), (22.0, 1.0, "E5", 86), (23.0, 1.0, "C#5", 82),
        (24.0, 1.0, "E5", 90), (25.0, 0.5, "C#5", 84), (25.5, 0.5, "E5", 88), (26.0, 1.5, "F#5", 96), (27.5, 0.5, "E5", 88),
        (28.0, 3.0, "B4", 86),
    ]
    mel_B: List[Tuple[float, float, Optional[str], int]] = [
        (0.0, 1.0, "E5", 92), (1.0, 0.5, "F#5", 96), (1.5, 0.5, "G#5", 100), (2.0, 1.5, "B5", 106), (3.5, 0.5, "C#6", 108),
        (4.0, 2.0, "B5", 102), (6.0, 1.0, "G#5", 94), (7.0, 1.0, "F#5", 90),
        (8.0, 1.0, "G#5", 96), (9.0, 0.5, "B5", 102), (9.5, 0.5, "G#5", 96), (10.0, 1.5, "F#5", 92), (11.5, 0.5, "E5", 86),
        (12.0, 2.0, "G#5", 96), (14.0, 1.0, "F#5", 90), (15.0, 1.0, "E5", 86),
        (16.0, 1.0, "C#5", 88), (17.0, 0.5, "E5", 92), (17.5, 0.5, "F#5", 96), (18.0, 1.5, "A5", 100), (19.5, 0.5, "G#5", 94),
        (20.0, 1.5, "B5", 102), (21.5, 0.5, "G#5", 94), (22.0, 1.0, "F#5", 90), (23.0, 1.0, "E5", 86),
        (24.0, 1.0, "E5", 92), (25.0, 0.5, "G#5", 98), (25.5, 0.5, "B5", 104), (26.0, 1.5, "C#6", 108), (27.5, 0.5, "B5", 98),
        (28.0, 3.0, "F#5", 96),
    ]

    # Intro (4 bars) — floating lantern bells & koto waves
    for bar in range(4):
        bb = bar * 4.0
        festival_bar(bb, chords_A[bar][0], chords_A[bar][1], grand=0)
        bells.note(bb, 3.2, n(["E5", "B5", "G#5", "F#5"][bar]), 58, rng=rng)
    # Soft timpani swell into A
    timpani.note(14.0, 1.0, n("B1"), 54, rng=rng)
    timpani.note(15.0, 1.0, n("B1"), 64, rng=rng)

    # A (8 bars)
    for bar, (arp, rt) in enumerate(chords_A):
        festival_bar(16.0 + bar * 4.0, arp, rt, grand=1)
    add_melody(flute, mel_A, 16.0, rng, jitter=0.014, vel_jitter=4, legato=0.96)
    bells.note(16.0, 3.5, n("B5"), 56, rng=rng)
    bells.note(32.0, 3.5, n("E6"), 58, rng=rng)

    # B (8 bars) — festival peak & distant fireworks chime!
    for bar, (arp, rt) in enumerate(chords_B):
        festival_bar(48.0 + bar * 4.0, arp, rt, grand=2)
    add_melody(flute, mel_B, 48.0, rng, jitter=0.012, vel_jitter=5, legato=0.96)
    for bar in (0, 2, 4, 6):
        bells.note(48.0 + bar * 4.0, 3.0, n(["E6", "B5", "C#6", "B5"][bar // 2]), 62, rng=rng)
    strings.cc_ramp(48.0, 80.0, 11, 72, 98, steps=12)

    # A' (8 bars)
    for bar, (arp, rt) in enumerate(chords_A):
        festival_bar(80.0 + bar * 4.0, arp, rt, grand=2 if bar < 6 else 1)
    add_melody(flute, mel_A, 80.0, rng, jitter=0.012, vel_jitter=4, legato=0.96)
    add_melody(koto, [(o, d, p, max(48, v - 22)) for o, d, p, v in mel_A if d >= 1.0],
               80.0, rng, jitter=0.014, vel_jitter=4)

    # Outro (4 bars) — lanterns drifting out to sea
    for bar in range(4):
        bb = 112.0 + bar * 4.0
        arp, rt = chords_A[[0, 2, 6, 0][bar]]
        festival_bar(bb, arp, rt, grand=0)
        bells.note(bb, 3.5, n(["E6", "C#6", "B5", "E6"][bar]), 52 - bar * 4, rng=rng)
    strings.cc_ramp(112.0, 128.0, 11, 74, 42, steps=8)
    return song


# ===========================================================================
# TRACK 08: 08_meteor_promise.ogg — A Major, 82 BPM
# Cascading Grand Piano + Celesta + Full Swelling Strings + Solo Violin +
# Deep Warm Cello/Contrabass + French Horn + Timpani
# Form: Intro(4) + A(8) + B(8) + Climax(8) = 28 bars (~82.0s + tail)
# ===========================================================================

def compose_08_meteor_promise() -> MidiSong:
    song = MidiSong("Meteor Promise", bpm=82.0, num=4, den=4, key_sf=3, key_mi=0, seed=108)
    rng = song.rng

    piano = song.add_track("Grand Piano", GM_PIANO, volume=114, pan=62, reverb=88, chorus=12)
    celesta = song.add_track("Celesta", GM_CELESTA, volume=78, pan=86, reverb=102, chorus=24)
    strings = song.add_track("Orchestral Strings", GM_STRINGS, volume=84, pan=56, reverb=100, chorus=34, expression=72)
    slow_str = song.add_track("Slow Strings", GM_SLOW_STRINGS, volume=76, pan=74, reverb=108, chorus=40, expression=68)
    violin = song.add_track("Solo Violin", GM_VIOLIN, volume=92, pan=46, reverb=96, chorus=22, expression=88)
    cello = song.add_track("Cello", GM_CELLO, volume=86, pan=42, reverb=88, chorus=16, expression=76)
    contrabass = song.add_track("Contrabass", GM_CONTRABASS, volume=76, pan=64, reverb=80, chorus=0, expression=72)
    horn = song.add_track("French Horn", GM_FRENCH_HORN, volume=74, pan=34, reverb=98, chorus=18, expression=66)
    timpani = song.add_track("Timpani", GM_TIMPANI, volume=82, pan=52, reverb=92, chorus=0)

    chords_A = [
        (["A2", "E3", "B3", "C#4"], "A1"),
        (["G#2", "E3", "B3", "E4"], "G#1"),
        (["F#2", "C#3", "E3", "A3"], "F#1"),
        (["E2", "C#3", "E3", "A3"], "E1"),
        (["D2", "A2", "C#3", "F#3"], "D1"),
        (["C#2", "A2", "E3", "A3"], "C#1"),
        (["B1", "F#2", "A2", "D3"], "B1"),
        (["E2", "B2", "D3", "A3"], "E1"),
    ]
    chords_B = [
        (["D2", "A2", "C#3", "F#3"], "D1"),
        (["D2", "G#2", "B2", "E3"], "D1"),
        (["C#2", "G#2", "B2", "E3"], "C#1"),
        (["F#2", "C#3", "E3", "A3"], "F#1"),
        (["B1", "F#2", "A2", "D3"], "B1"),
        (["C#2", "G#2", "B2", "E#3"], "C#1"),  # C#7 pull into F#m!
        (["F#2", "C#3", "E3", "A3"], "F#1"),
        (["E2", "B2", "D3", "G#3"], "E1"),
    ]

    def cascade_bar(bb: float, arp: Sequence[str], root: str, stage: int) -> None:
        piano.pedal(bb, bb + 4.0)
        # Stage 0: dreamy 8ths, Stage 1: richer 8ths, Stage 2: breathless 16th-flavor cascade!
        if stage == 0:
            add_arpeggio(piano, arp, bb, [0, 1, 2, 3, 2, 1, 2, 3], 0.5,
                         [58, 52, 56, 62, 54, 50, 56, 58], rng, note_dur_mult=2.4)
            celesta.note(bb, 2.0, n(arp[-1]) + 24, 54, rng=rng)
            celesta.note(bb + 2.0, 1.8, n(arp[2]) + 24, 48, rng=rng)
        elif stage == 1:
            add_arpeggio(piano, arp, bb, [0, 1, 2, 3, 2, 3, 1, 2], 0.5,
                         [68, 60, 66, 74, 66, 70, 60, 64], rng, note_dur_mult=2.2)
            piano.note(bb, 3.8, n(root) + 12, 74, rng=rng)
            add_pad_chord(slow_str, [arp[0], arp[2], arp[-1]], bb, 4.0, 66, rng)
            cello.note(bb, 3.8, n(root) + 12, 72, rng=rng)
            celesta.note(bb + 0.0, 1.5, n(arp[-1]) + 24, 58, rng=rng)
            celesta.note(bb + 1.5, 1.2, n(arp[2]) + 12, 50, rng=rng)
        else:
            # Grand meteor-shower cascade (16th notes sweeping upward!)
            add_arpeggio(piano, arp, bb,
                         [0, 1, 2, 3, 4, 5, 4, 3, 0, 1, 2, 3, 4, 3, 2, 1], 0.25,
                         [76, 66, 68, 74, 80, 84, 76, 70, 74, 64, 66, 72, 78, 72, 66, 62],
                         rng, note_dur_mult=2.0)
            piano.note(bb, 3.8, n(root), 84, rng=rng)
            add_pad_chord(slow_str, [arp[0], arp[1], arp[2], arp[-1]], bb, 4.0, 82, rng)
            cello.note(bb, 2.0, n(root) + 12, 86, rng=rng)
            cello.note(bb + 2.0, 2.0, n(arp[1]) + 12, 80, rng=rng)
            contrabass.note(bb, 3.9, n(root) + 12, 78, rng=rng)
            horn.note(bb, 3.8, n(arp[2]), 74, rng=rng)
            # Shooting star celesta sparkle
            for i in range(4):
                celesta.note(bb + i * 1.0, 1.6, n(arp[3 - i]) + 24, 64 - i * 4, rng=rng)

    mel_A: List[Tuple[float, float, Optional[str], int]] = [
        (0.0, 0.5, "E5", 82), (0.5, 0.5, "A5", 90), (1.0, 1.5, "C#6", 100), (2.5, 0.5, "B5", 92), (3.0, 1.0, "A5", 88),
        (4.0, 1.5, "B5", 94), (5.5, 0.5, "E5", 82), (6.0, 1.0, "F#5", 86), (7.0, 1.0, "G#5", 90),
        (8.0, 0.5, "A5", 92), (8.5, 0.5, "C#6", 100), (9.0, 1.5, "E6", 108), (10.5, 0.5, "D6", 98), (11.0, 1.0, "C#6", 94),
        (12.0, 2.0, "B5", 92), (14.0, 1.0, "A5", 86), (15.0, 1.0, "F#5", 82),
        (16.0, 1.0, "F#5", 86), (17.0, 0.5, "A5", 92), (17.5, 0.5, "C#6", 98), (18.0, 1.5, "B5", 96), (19.5, 0.5, "A5", 88),
        (20.0, 1.5, "G#5", 90), (21.5, 0.5, "A5", 92), (22.0, 1.0, "E5", 86), (23.0, 1.0, "C#5", 80),
        (24.0, 1.0, "D5", 84), (25.0, 0.5, "F#5", 90), (25.5, 0.5, "A5", 96), (26.0, 1.5, "C#6", 102), (27.5, 0.5, "B5", 94),
        (28.0, 2.5, "B5", 96),
    ]
    mel_B: List[Tuple[float, float, Optional[str], int]] = [
        (0.0, 0.75, "C#6", 102), (0.75, 0.75, "D6", 106), (1.5, 0.5, "E6", 112), (2.0, 1.0, "C#6", 102), (3.0, 1.0, "A5", 96),
        (4.0, 0.75, "B5", 98), (4.75, 0.75, "C#6", 102), (5.5, 0.5, "D6", 106), (6.0, 1.5, "B5", 100), (7.5, 0.5, "A5", 92),
        (8.0, 1.0, "G#5", 94), (9.0, 0.5, "B5", 98), (9.5, 0.5, "E6", 112), (10.0, 1.5, "C#6", 104), (11.5, 0.5, "B5", 94),
        (12.0, 1.5, "A5", 98), (13.5, 0.5, "F#5", 90), (14.0, 1.0, "A5", 94), (15.0, 1.0, "C#6", 100),
        (16.0, 1.0, "D6", 106), (17.0, 0.5, "C#6", 100), (17.5, 0.5, "B5", 96), (18.0, 1.5, "A5", 96), (19.5, 0.5, "F#5", 88),
        (20.0, 1.0, "G#5", 94), (21.0, 0.5, "B5", 98), (21.5, 0.5, "E#6", 110), (22.0, 1.5, "C#6", 104), (23.5, 0.5, "B5", 94),
        (24.0, 1.5, "A5", 100), (25.5, 0.5, "C#6", 106), (26.0, 1.5, "E6", 114), (27.5, 0.5, "C#6", 102),
        (28.0, 3.0, "B5", 104),
    ]

    # Intro (4 bars) — quiet meteor twilight
    for bar in range(4):
        cascade_bar(bar * 4.0, chords_A[[0, 4, 2, 7][bar]][0], chords_A[[0, 4, 2, 7][bar]][1], stage=0)

    # A (8 bars = beats 16..48) — intimate rising longing
    for bar, (arp, rt) in enumerate(chords_A):
        cascade_bar(16.0 + bar * 4.0, arp, rt, stage=1)
    add_melody(piano, mel_A, 16.0, rng, jitter=0.014, vel_jitter=4, legato=0.98)
    strings.cc_ramp(16.0, 48.0, 11, 46, 86, steps=14)
    slow_str.cc_ramp(16.0, 48.0, 11, 44, 80, steps=14)

    # B (8 bars = beats 48..80) — full pure-love confession climax!!
    for bar, (arp, rt) in enumerate(chords_B):
        cascade_bar(48.0 + bar * 4.0, arp, rt, stage=2)
    add_melody(piano, mel_B, 48.0, rng, jitter=0.011, vel_jitter=5, legato=0.98)
    add_melody(strings, mel_B, 48.0, rng, jitter=0.014, vel_jitter=4, legato=1.05)
    add_melody(violin, mel_B, 48.0, rng, jitter=0.015, vel_jitter=4, legato=1.06)
    timpani.note(48.0, 2.0, n("D2"), 80, rng=rng)
    timpani.note(64.0, 2.0, n("B1"), 78, rng=rng)
    timpani.note(76.0, 2.0, n("E2"), 82, rng=rng)
    strings.cc_ramp(48.0, 76.0, 11, 90, 124, steps=12)
    slow_str.cc_ramp(48.0, 76.0, 11, 84, 116, steps=12)
    horn.cc_ramp(48.0, 76.0, 11, 70, 98, steps=12)

    # Climax Resolution / Reprise Tag (8 bars = beats 80..112) — soaring A Major glow dissolving to starry hush!
    for bar, (arp, rt) in enumerate(chords_A):
        st = 2 if bar < 4 else (1 if bar < 6 else 0)
        cascade_bar(80.0 + bar * 4.0, arp, rt, stage=st)
    add_melody(piano, mel_A, 80.0, rng, jitter=0.012, vel_jitter=4, legato=0.98)
    add_melody(strings, [ev for ev in mel_A if ev[0] < 20.0], 80.0, rng, jitter=0.015, vel_jitter=4, legato=1.05)
    add_melody(violin, [ev for ev in mel_A if ev[0] < 24.0], 80.0, rng, jitter=0.016, vel_jitter=4, legato=1.06)
    strings.cc_ramp(80.0, 112.0, 11, 116, 48, steps=14)
    slow_str.cc_ramp(80.0, 112.0, 11, 108, 44, steps=14)
    # Final glowing Aadd9 cadence
    piano.pedal(112.0, 115.6)
    add_pad_chord(piano, ["A2", "E3", "B3", "C#4", "A4", "E5"], 112.0, 3.6, 62, rng, strum=0.06)
    celesta.note(112.0, 3.5, n("A6"), 58, rng=rng)
    celesta.note(112.4, 3.1, n("E6"), 50, rng=rng)
    return song


# ===========================================================================
# TRACK 09: 09_ten_years_later.ogg — D Major, 72 BPM
# Crystalline Music Box Intro -> Warm Piano & Solo Cello REPRISE of Track 01!
# Form: Music Box Intro(4) + Exact Motif A Reprise(8) + Exact Motif B Reprise(8)
#       + Tender Music Box Outro(4) = 24 bars (~80.0s + 4s tail = ~84s)
# ===========================================================================

def compose_09_ten_years_later() -> MidiSong:
    song = MidiSong("Ten Years Later", bpm=72.0, num=4, den=4, key_sf=2, key_mi=0, seed=109)
    rng = song.rng

    mbox = song.add_track("Music Box", GM_MUSIC_BOX, volume=86, pan=74, reverb=104, chorus=26)
    piano = song.add_track("Warm Piano", GM_PIANO, volume=106, pan=58, reverb=92, chorus=12)
    cello = song.add_track("Solo Cello", GM_CELLO, volume=92, pan=44, reverb=96, chorus=20, expression=86)
    strings = song.add_track("Slow Strings", GM_SLOW_STRINGS, volume=72, pan=68, reverb=110, chorus=38, expression=68)
    harp = song.add_track("Memory Harp", GM_HARP, volume=72, pan=88, reverb=104, chorus=22)

    chords_A = [
        (["D3", "A3", "E4", "F#4"], "D2"),
        (["C#3", "A3", "E4"], "C#2"),
        (["B2", "F#3", "A3", "D4"], "B1"),
        (["A2", "F#3", "A3", "D4"], "A1"),
        (["G2", "D3", "F#3", "B3"], "G1"),
        (["F#2", "D3", "A3", "D4"], "F#1"),
        (["E2", "B2", "D3", "G3"], "E1"),
        (["A2", "E3", "A3", "D4"], "A1"),
    ]
    chords_B = [
        (["G2", "D3", "F#3", "B3"], "G1"),
        (["G2", "C#3", "E3", "A3"], "G1"),
        (["F#2", "C#3", "E3", "A3"], "F#1"),
        (["B2", "F#3", "A3", "D4"], "B1"),
        (["E2", "B2", "D3", "G3"], "E1"),
        (["F#2", "C#3", "E3", "A#3"], "F#1"),
        (["B2", "F#3", "A3", "D4"], "B1"),
        (["G2", "D3", "E3", "A3"], "A1"),
    ]

    # --- INTRO (Bars 0-3 = beats 0..16): Crystalline Music Box plays opening Starlight Motif ---
    intro_frag = [ev for ev in STARLIGHT_MOTIF_A if ev[0] < 16.0]
    add_melody(mbox, intro_frag, 0.0, rng, jitter=0.018, vel_jitter=3, legato=1.0, octave_shift=0)
    # Spare gentle music-box companion notes
    for bar in range(4):
        bb = bar * 4.0
        arp, rt = chords_A[bar]
        mbox.note(bb, 3.6, n(arp[0]) + 12, 46, rng=rng)
        mbox.note(bb + 2.0, 2.0, n(arp[1]) + 12, 42, rng=rng)
        harp.note(bb + 0.0, 3.5, n(rt) + 12, 42, rng=rng)
        harp.note(bb + 1.5, 2.2, n(arp[2]), 40, rng=rng)

    # --- A REPRISE (Bars 4-11 = beats 16..48): EXACT Track 01 Starlight Motif! ---
    a_start = 16.0
    add_melody(piano, STARLIGHT_MOTIF_A, a_start, rng, jitter=0.016, vel_jitter=4, legato=0.98)
    # Solo Cello doubles tenderly one octave lower for emotional warmth!
    add_melody(cello, [(o, d, p, max(48, v - 14)) for o, d, p, v in STARLIGHT_MOTIF_A],
               a_start, rng, jitter=0.02, vel_jitter=3, legato=1.06, octave_shift=-1)
    for bar, (arp, rt) in enumerate(chords_A):
        bb = a_start + bar * 4.0
        piano.pedal(bb, bb + 4.0)
        add_arpeggio(piano, arp, bb, [0, 1, 2, 1, 3, 2, 1, 2], 0.5,
                     [56, 48, 52, 46, 54, 48, 46, 50], rng, note_dur_mult=2.4)
        piano.note(bb, 3.8, n(rt) + 12, 60, rng=rng)
        add_pad_chord(strings, [arp[1], arp[2], arp[-1]], bb, 4.0, 56, rng)
        if bar in (0, 2, 4, 6):
            mbox.note(bb + 0.0, 2.6, n(arp[-1]) + 12, 48, rng=rng)
    strings.cc_ramp(a_start, a_start + 32.0, 11, 48, 86, steps=14)
    cello.cc_ramp(a_start, a_start + 32.0, 11, 74, 96, steps=14)

    # --- B REPRISE (Bars 12-19 = beats 48..80): EXACT Track 01 Royal Road Bridge! ---
    b_start = 48.0
    add_melody(piano, STARLIGHT_MOTIF_B, b_start, rng, jitter=0.015, vel_jitter=5, legato=0.98)
    add_melody(cello, [(o, d, p, max(54, v - 8)) for o, d, p, v in STARLIGHT_MOTIF_B],
               b_start, rng, jitter=0.018, vel_jitter=4, legato=1.06, octave_shift=-1)
    # Music box sparkles high octave on key peaks
    add_melody(mbox, [(o, d, p, max(44, v - 28)) for o, d, p, v in STARLIGHT_MOTIF_B if d >= 1.25],
               b_start, rng, jitter=0.018, vel_jitter=3)
    for bar, (arp, rt) in enumerate(chords_B):
        bb = b_start + bar * 4.0
        piano.pedal(bb, bb + 4.0)
        add_arpeggio(piano, arp, bb, [0, 1, 2, 3, 2, 1, 3, 2], 0.5,
                     [68, 58, 62, 70, 62, 58, 66, 60], rng, note_dur_mult=2.4)
        piano.note(bb, 3.8, n(rt) + 12, 72, rng=rng)
        add_pad_chord(strings, [arp[0], arp[2], arp[-1]], bb, 4.0, 74, rng)
        add_arpeggio(harp, arp, bb, [0, 2, 3, 2], 1.0, [50, 48, 52, 46], rng, note_dur_mult=2.4, octave_add=1)
    strings.cc_ramp(b_start, b_start + 22.0, 11, 86, 108, steps=10)
    strings.cc_ramp(b_start + 22.0, b_start + 32.0, 11, 108, 68, steps=6)

    # --- OUTRO (Bars 20-23 = beats 80..96): Quiet crystalline goodbye beneath summer stars ---
    out_start = 80.0
    out_chords = [
        (["D3", "A3", "E4", "F#4"], "D2"),
        (["G2", "D3", "F#3", "B3"], "G2"),
        (["A2", "E3", "A3", "D4"], "A2"),
        (["D3", "A3", "E4", "F#4"], "D2"),
    ]
    out_mel = [
        (0.0, 1.5, "F#5", 72), (1.5, 0.5, "E5", 66), (2.0, 2.0, "D5", 64),
        (4.0, 1.5, "B4", 60), (5.5, 0.5, "D5", 64), (6.0, 2.0, "F#5", 68),
        (8.0, 1.5, "E5", 62), (9.5, 0.5, "D5", 58), (10.0, 2.0, "E5", 60),
        (12.0, 3.8, "D5", 56),
    ]
    add_melody(mbox, out_mel, out_start, rng, jitter=0.02, vel_jitter=3)
    add_melody(piano, [(o, d, p, max(42, v - 10)) for o, d, p, v in out_mel], out_start, rng, jitter=0.02, vel_jitter=3)
    for bar, (arp, rt) in enumerate(out_chords):
        bb = out_start + bar * 4.0
        piano.pedal(bb, bb + 4.0)
        add_arpeggio(piano, arp, bb, [0, 1, 2, 3], 1.0, [48, 44, 46, 48], rng, note_dur_mult=3.0)
        add_pad_chord(strings, [arp[0], arp[2], arp[-1]], bb, 4.0, 52 - bar * 8, rng)
    cello.note(92.0, 3.8, n("D3"), 56, rng=rng)
    mbox.note(92.0, 3.8, n("A5"), 46, rng=rng)
    strings.cc_ramp(out_start, 96.0, 11, 66, 26, steps=8)
    return song


# ---------------------------------------------------------------------------
# Rendering & Mastering Pipeline
# ---------------------------------------------------------------------------

def find_soundfont() -> Optional[Path]:
    candidates = [
        Path("/usr/share/sounds/sf2/FluidR3_GM.sf2"),
        Path("/usr/share/sounds/sf2/default-GM.sf2"),
        Path("/usr/share/sounds/sf2/TimGM6mb.sf2"),
    ]
    for p in candidates:
        if p.exists() and p.stat().st_size > 1_000_000:
            return p
    return None


def detect_ogg_codec() -> Tuple[str, List[str]]:
    res = subprocess.run(["ffmpeg", "-encoders"], capture_output=True, text=True, check=False)
    out = res.stdout or ""
    if "libvorbis" in out:
        return "libvorbis", ["-c:a", "libvorbis", "-q:a", "5"]
    if "libopus" in out:
        return "libopus", ["-c:a", "libopus", "-b:a", "128k"]
    return "vorbis", ["-c:a", "vorbis", "-strict", "-2", "-q:a", "5"]


def render_and_master(filename: str, song: MidiSong, sf2: Optional[Path],
                      codec_args: List[str], has_fluidsynth: bool,
                      tail_fade: float = 2.6) -> None:
    WORK_DIR.mkdir(parents=True, exist_ok=True)
    BGM_DIR.mkdir(parents=True, exist_ok=True)

    stem = Path(filename).stem
    mid_path = WORK_DIR / f"{stem}.mid"
    wav_path = WORK_DIR / f"{stem}.wav"
    out_path = BGM_DIR / filename

    song.write_midi(mid_path)
    est_sec = song.estimate_seconds()
    print(f"[COMPOSE] {filename} | BPM={song.bpm:.0f} | ~{est_sec:.1f}s MIDI | tracks={len(song.tracks)}")

    if has_fluidsynth and sf2 is not None:
        cmd = [
            "fluidsynth", "-ni",
            "-T", "wav",
            "-F", str(wav_path),
            "-r", str(SAMPLE_RATE),
            "-g", "0.62",
            "-o", "synth.reverb.active=1",
            "-o", "synth.reverb.room-size=0.72",
            "-o", "synth.reverb.damp=0.42",
            "-o", "synth.reverb.width=0.90",
            "-o", "synth.reverb.level=0.52",
            "-o", "synth.chorus.active=1",
            "-o", "synth.chorus.nr=3",
            "-o", "synth.chorus.level=0.32",
            str(sf2),
            str(mid_path),
        ]
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode != 0 or not wav_path.exists() or wav_path.stat().st_size < 10000:
            print(f"[WARN] FluidSynth failed for {filename}, using fallback renderer: {res.stderr[:240]}")
            render_song_fallback_wav(song, wav_path, tail_sec=3.5)
    else:
        print(f"[FALLBACK] Rendering {filename} via pure-Python polyphonic synth...")
        render_song_fallback_wav(song, wav_path, tail_sec=3.5)

    # Probe raw wav duration so fade-out lands accurately at the end of the ring tail
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(wav_path)],
        capture_output=True, text=True, check=True
    )
    raw_dur = float(probe.stdout.strip())
    # Trim excessive FluidSynth trailing silence so loops resume naturally after ring-out
    target_dur = min(raw_dur, est_sec + 2.6, 94.0)
    fade_start = max(0.5, target_dur - tail_fade)

    # Warm orchestral mastering chain:
    #  - highpass 35Hz to clear mud
    #  - gentle lowpass 11.8kHz to smooth GM fizz
    #  - subtle warm body lift at 220Hz (+1.5dB), soft glare dip at 3.8kHz (-1.2dB)
    #  - gentle fade-in 0.3s + smooth tail fade-out
    #  - loudness normalize EBU R128 (-16 LUFS, TP -1.5dB)
    af = (
        f"atrim=0:{target_dur:.3f},"
        "highpass=f=35,"
        "equalizer=f=220:t=q:w=1.0:g=1.5,"
        "equalizer=f=3800:t=q:w=1.8:g=-1.2,"
        "lowpass=f=11800,"
        "afade=t=in:st=0:d=0.30,"
        f"afade=t=out:st={fade_start:.3f}:d={tail_fade:.3f},"
        "loudnorm=I=-16:TP=-1.5:LRA=11"
    )
    ff_cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-i", str(wav_path),
        "-af", af,
        "-ar", str(SAMPLE_RATE),
        "-ac", "2",
        *codec_args,
        str(out_path),
    ]
    subprocess.run(ff_cmd, check=True)
    # Remove intermediate WAV to keep scratch lean
    if wav_path.exists():
        wav_path.unlink()
    size_kb = out_path.stat().st_size / 1024.0
    print(f"[DONE]    {out_path.name} ({target_dur:.1f}s, {size_kb:.0f} KB)")


def main() -> int:
    if shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None:
        print("ERROR: ffmpeg/ffprobe not found!", file=sys.stderr)
        return 1

    has_fs = shutil.which("fluidsynth") is not None
    sf2 = find_soundfont()
    codec_name, codec_args = detect_ogg_codec()
    print(f"FluidSynth: {has_fs} | SoundFont: {sf2} | OGG codec: {codec_name}")

    tracks = [
        ("01_starlight_post_office.ogg", compose_01_starlight_post_office, 2.8),
        ("02_breeze_of_shiomi.ogg", compose_02_breeze_of_shiomi, 2.2),
        ("03_letters_in_amber.ogg", compose_03_letters_in_amber, 2.8),
        ("04_lemon_soda_afternoon.ogg", compose_04_lemon_soda_afternoon, 2.2),
        ("05_eaves_in_summer_rain.ogg", compose_05_eaves_in_summer_rain, 3.0),
        ("06_cicada_sunset.ogg", compose_06_cicada_sunset, 3.0),
        ("07_harbor_lanterns.ogg", compose_07_harbor_lanterns, 2.8),
        ("08_meteor_promise.ogg", compose_08_meteor_promise, 3.0),
        ("09_ten_years_later.ogg", compose_09_ten_years_later, 3.2),
    ]

    for fname, composer_fn, tail_fade in tracks:
        song = composer_fn()
        render_and_master(fname, song, sf2, codec_args, has_fs, tail_fade=tail_fade)

    print("All 9 BGM tracks composed and mastered successfully!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
