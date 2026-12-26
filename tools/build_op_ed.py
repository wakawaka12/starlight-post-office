#!/usr/bin/env python3
"""
《夏末的星轨邮局》业界标准长度 OP / ED 电影级 1080p 合成器（原生 24fps 无降速直出版）
依赖：D:/anaconda/python.exe (Pillow) + D:/flow-asset-pipeline/node_modules/ffmpeg-static/ffmpeg.exe

核心防抽搐原则：
1. 全程锁死原生 24fps，与 Veo 1080p 原片 1:1 严格帧率对齐（零 24->30 重复帧 Judder）；
2. 彻底禁止 setpts 降速拉慢，每段 Veo 原片严格 1.00x 原速且 <= 7.8s；
3. 2K 静态过场插画先升采样至 3840x2160 再做浮点亚像素 zoompan（零整数坐标台阶抖动）；
4. 采用 2 组分组 xfade 稳妥拼接，降低内存峰值。
"""

import argparse
import os
import re
import subprocess
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

FFMPEG = r"D:\flow-asset-pipeline\node_modules\ffmpeg-static\ffmpeg.exe"
DL_DIR = Path(r"C:\Users\EMT\.gemini\antigravity\brain\cf54106f-4176-4956-bb73-ef7b73f1cb90\browser_sandbox\downloads")
GAME_DIR = Path(r"D:\projects\starlight-post-office\game")
EYECATCH_DIR = GAME_DIR / "assets" / "eyecatch"
SCRATCH = Path(r"C:\Users\EMT\.gemini\antigravity\brain\cf54106f-4176-4956-bb73-ef7b73f1cb90\scratch\op_ed_build_24fps")
SCRATCH.mkdir(parents=True, exist_ok=True)

W, H = 1920, 1080
FPS = 24


def load_font(candidates, size):
    fonts_dir = Path(r"C:\Windows\Fonts")
    for name in candidates:
        p = fonts_dir / name
        if p.exists():
            try:
                return ImageFont.truetype(str(p), size)
            except Exception:
                pass
    return ImageFont.load_default()


SERIF_CANDS = ["NotoSerifSC-VF.ttf", "STSONG.TTF", "simsun.ttc", "msyh.ttc"]
SANS_CANDS = ["Noto Sans SC Medium (TrueType).otf", "Noto Sans SC (TrueType).otf", "msyh.ttc", "simhei.ttf"]
SANS_BOLD_CANDS = ["Noto Sans SC Bold (TrueType).otf", "msyhbd.ttc", "simhei.ttf"]
JP_CANDS = ["YuGothM.ttc", "YuGothR.ttc", "Noto Sans SC Medium (TrueType).otf", "msyh.ttc"]


def probe_duration(media_path: str) -> float:
    proc = subprocess.run([FFMPEG, "-i", str(media_path)], capture_output=True, text=True, encoding="utf-8", errors="replace")
    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", proc.stderr)
    if not m:
        raise RuntimeError(f"无法读取时长: {media_path}")
    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))


def find_clip(prefix: str) -> Path:
    for pat in (f"{prefix}*1080p.mp4", f"{prefix}*.mp4"):
        matches = sorted(DL_DIR.glob(pat), key=lambda p: p.stat().st_mtime, reverse=True)
        if matches:
            return matches[0]
    raise FileNotFoundError(f"未找到视频素材前缀: {prefix} in {DL_DIR}")


def find_image(prefix: str) -> Path:
    for pat in (f"{prefix}*2K.jpg", f"{prefix}*.jpg", f"{prefix}*.png"):
        matches = sorted(DL_DIR.glob(pat), key=lambda p: p.stat().st_mtime, reverse=True)
        if matches:
            return matches[0]
    raise FileNotFoundError(f"未找到图片素材前缀: {prefix} in {DL_DIR}")


def make_clip_segment(src: Path, out_mp4: Path, target_dur: float, start_offset: float = 0.0):
    """严格 1.00x 原速、原生 24fps 直出（绝不做 setpts 降速或 24->30 插帧）。"""
    src_dur = probe_duration(str(src))
    avail = src_dur - start_offset
    if target_dur > avail + 0.05:
        raise ValueError(f"{src.name} 可用时长 {avail:.2f}s < 目标 {target_dur:.2f}s（严禁降速拉长）")
    use_dur = min(target_dur, avail)
    vf = f"scale={W}:{H}:force_original_aspect_ratio=increase:flags=lanczos,crop={W}:{H},fps={FPS},format=yuv420p"
    cmd = [
        FFMPEG, "-y",
        "-ss", f"{start_offset:.3f}",
        "-i", str(src),
        "-t", f"{use_dur:.3f}",
        "-vf", vf,
        "-an",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p",
        str(out_mp4),
    ]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return out_mp4, probe_duration(str(out_mp4))


def make_kenburns_segment(img_path: Path, out_mp4: Path, target_dur: float, zoom_dir: str = "in"):
    """2K 静态插画 -> 64 位浮点亚像素仿射变换 (Pillow AFFINE+BICUBIC) -> 1920x1080 24fps 零抽搐直出。"""
    frames = max(2, int(round(target_dur * FPS)))
    im = Image.open(img_path).convert("RGB")
    iw, ih = im.size
    base_scale = min(iw / W, ih / H)

    cmd = [
        FFMPEG, "-y", "-v", "error",
        "-f", "rawvideo", "-pix_fmt", "rgb24",
        "-s", f"{W}x{H}", "-r", str(FPS),
        "-i", "-",
        "-an",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p",
        str(out_mp4),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    assert proc.stdin is not None
    for i in range(frames):
        u = i / max(1, frames - 1)
        if zoom_dir == "in":
            z = 1.0 + 0.055 * u
            s = base_scale / z
            tx = (iw - W * s) * 0.5
            ty = (ih - H * s) * 0.5
        elif zoom_dir == "out":
            z = 1.055 - 0.055 * u
            s = base_scale / z
            tx = (iw - W * s) * 0.5
            ty = (ih - H * s) * 0.5
        elif zoom_dir == "pan_left":
            z = 1.07
            s = base_scale / z
            tx = (iw - W * s) * (1.0 - u)
            ty = (ih - H * s) * 0.5
        elif zoom_dir == "pan_right":
            z = 1.07
            s = base_scale / z
            tx = (iw - W * s) * u
            ty = (ih - H * s) * 0.5
        else:
            raise ValueError(f"未知运镜方向: {zoom_dir}")
        fr = im.transform(
            (W, H),
            Image.Transform.AFFINE,
            (s, 0.0, tx, 0.0, s, ty),
            resample=Image.Resampling.BICUBIC,
        )
        proc.stdin.write(fr.tobytes())
    proc.stdin.close()
    ret = proc.wait()
    if ret != 0:
        raise RuntimeError(f"亚像素运镜编码失败 ({ret}): {out_mp4}")
    return out_mp4, probe_duration(str(out_mp4))


def _xfade_batch(seg_paths, seg_durs, out_mp4: Path, xfade_dur: float):
    if len(seg_paths) == 1:
        return seg_paths[0], seg_durs[0]
    inputs = []
    for p in seg_paths:
        inputs.extend(["-i", str(p)])
    fc_parts = []
    prev_label = "[0:v]"
    cumulative = seg_durs[0]
    for i in range(1, len(seg_paths)):
        offset = max(0.1, cumulative - xfade_dur)
        out_label = f"[v{i}]" if i < len(seg_paths) - 1 else "[vout]"
        fc_parts.append(f"{prev_label}[{i}:v]xfade=transition=fade:duration={xfade_dur:.3f}:offset={offset:.3f}{out_label}")
        prev_label = out_label
        cumulative = offset + seg_durs[i]
    cmd = [
        FFMPEG, "-y",
        *inputs,
        "-filter_complex", ";".join(fc_parts),
        "-map", "[vout]",
        "-an",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "17", "-pix_fmt", "yuv420p",
        "-r", str(FPS),
        str(out_mp4),
    ]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return out_mp4, probe_duration(str(out_mp4))


def concat_with_xfade_grouped(seg_paths, seg_durs, out_mp4: Path, xfade_dur: float = 0.65):
    """分 2 组 xfade 再合并，降低内存峰值且保证精确接缝。"""
    if len(seg_paths) <= 12:
        return _xfade_batch(seg_paths, seg_durs, out_mp4, xfade_dur)
    mid = len(seg_paths) // 2
    g1_mp4 = out_mp4.with_name(out_mp4.stem + "_g1.mp4")
    g2_mp4 = out_mp4.with_name(out_mp4.stem + "_g2.mp4")
    _, d1 = _xfade_batch(seg_paths[:mid], seg_durs[:mid], g1_mp4, xfade_dur)
    _, d2 = _xfade_batch(seg_paths[mid:], seg_durs[mid:], g2_mp4, xfade_dur)
    return _xfade_batch([g1_mp4, g2_mp4], [d1, d2], out_mp4, xfade_dur)


def draw_text_shadow(draw, xy, text, font, fill, anchor="mm", shadow=(0, 0, 0, 175), offset=(0, 3)):
    draw.text((xy[0] + offset[0], xy[1] + offset[1]), text, font=font, fill=shadow, anchor=anchor)
    draw.text(xy, text, font=font, fill=fill, anchor=anchor)


def generate_ed_credits_strip(out_png: Path, strip_h: int = 3900, strip_w: int = 760):
    img = Image.new("RGBA", (strip_w, strip_h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    f_title = load_font(SERIF_CANDS, 46)
    f_jp = load_font(JP_CANDS, 22)
    f_head = load_font(SANS_BOLD_CANDS, 22)
    f_name = load_font(SERIF_CANDS, 28)
    f_small = load_font(SANS_CANDS, 20)

    gold = (242, 210, 139, 255)
    ivory = (250, 244, 232, 255)
    muted = (212, 204, 190, 230)
    cx = strip_w // 2
    y = 140

    draw_text_shadow(draw, (cx, y), "夏末的星轨邮局", f_title, ivory); y += 56
    draw_text_shadow(draw, (cx, y), "夏終わりの星軌郵便局", f_jp, gold); y += 44
    draw.line([(cx - 90, y), (cx + 90, y)], fill=(242, 210, 139, 170), width=2); y += 84

    sections = [
        ("企划与原案", [
            ("原作 / 企划", "星轨工作室 · Starlight Studio"),
            ("制作委员会", "《夏末的星轨邮局》制作委员会"),
        ]),
        ("剧本与文字演出", [
            ("序章 · 共通线", "Narrative Team · Coastal Breeze"),
            ("林夏音纯爱线", "Narrative Team · Coral Sunset"),
            ("白川璃纯爱线", "Narrative Team · Starlight Sketch"),
            ("终章与隐藏尾声", "Narrative Team · Ten Years Later"),
        ]),
        ("角色设计与美术", [
            ("主视觉 / 7 张珍藏 CG", "Google Flow · Nano Banana 3"),
            ("8 张海滨场景 / 6 张过场插画", "Nano Banana 3 & 2.1"),
            ("立绘差分 (含 9 张灯会浴衣)", "Sprite Refinement Pipeline"),
            ("动态演出镜头", "Google Flow · Veo 3.1 - Lite"),
        ]),
        ("音乐与主题歌", [
            ("片头曲 OP", "「夏終わりの星軌」"),
            ("片尾曲 ED", "「十年後の君へ — Ending Theme」"),
            ("原创原声带", "11 Tracks · Lyria 4 (含 OP & ED 人声主题曲)"),
            ("00", "夏終わりの星軌 (Opening Theme)"),
            ("01", "夏末的星轨邮局"),
            ("02", "潮见坡道的晨风"),
            ("03", "琥珀色信笺"),
            ("04", "柠檬汽水的午后"),
            ("05", "檐下阵雨"),
            ("06", "蝉声与夕阳"),
            ("07", "海港灯会"),
            ("08", "流星下的约定"),
            ("09", "致十年后的你"),
            ("10", "致十年后的星轨 (Ending Theme)"),
        ]),
        ("声优与音效设计", [
            ("林夏音 (Hayashi Xiayin)", "AI Voice · 明るく温かい"),
            ("白川璃 (Shirakawa Ri)", "AI Voice · 静かで透き通る"),
            ("环境音与写实拟音", "Veo Native Audio & Shiomi Foley"),
        ]),
        ("引擎与工程", [
            ("Web 独立版", "Starlight VN Engine (Vanilla ES)"),
            ("Terre 桌面版", "WebGAL Terre Steam Edition"),
            ("多媒体流水线", "Flow Asset Pipeline CLI"),
        ]),
        ("特别鸣谢", [
            ("致每一位来到潮见町的你", "愿这封迟到了十年的信"),
            ("", "温暖你漫长余生中的每一个夏天"),
        ]),
    ]

    for heading, items in sections:
        draw_text_shadow(draw, (cx, y), heading, f_head, gold); y += 30
        draw.line([(cx - 42, y), (cx + 42, y)], fill=(242, 210, 139, 130), width=1); y += 42
        for role, name in items:
            if role and len(role) <= 2 and role.isdigit():
                draw_text_shadow(draw, (cx, y), f"TRACK {role}  ·  {name}", f_small, muted); y += 38
            else:
                if role:
                    draw_text_shadow(draw, (cx, y), role, f_small, muted); y += 30
                draw_text_shadow(draw, (cx, y), name, f_name, ivory); y += 54
        y += 66

    actual_h = min(strip_h, y + 120)
    img.crop((0, 0, strip_w, actual_h)).save(out_png)
    return actual_h


def generate_ed_fin_card(out_png: Path):
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    cx, cy = W // 2, H // 2 - 20
    draw_text_shadow(draw, (cx, cy - 55), "夏末的星轨邮局", load_font(SERIF_CANDS, 68), (252, 246, 236, 255))
    draw.line([(cx - 120, cy + 12), (cx + 120, cy + 12)], fill=(242, 210, 139, 200), width=2)
    draw_text_shadow(draw, (cx, cy + 56), "—  Fin.  —", load_font(JP_CANDS, 26), (242, 210, 139, 255))
    draw_text_shadow(draw, (cx, cy + 114), "愿你与重要之人，来年也在星光下重逢", load_font(SERIF_CANDS, 28), (244, 236, 222, 240))
    img.save(out_png)


def generate_ed_right_shade(out_png: Path):
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gd = ImageDraw.Draw(img)
    for x in range(860, W):
        t = (x - 860.0) / (W - 860.0)
        a = int(175 * (t ** 1.35))
        gd.line([(x, 0), (x, H)], fill=(7, 11, 20, a))
    img.save(out_png)


def generate_ed_cg_badge(out_png: Path, num: int, route_tag: str, title: str, jp_title: str):
    """在左上角安全区（腾空左下字幕区，远离右侧 x=1140..1900 Staff 滚屏）绘制鎏金解锁 CG 铭牌。"""
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    x0, y0, x1, y1 = 56, 48, 700, 166
    draw.rounded_rectangle(
        [(x0, y0), (x1, y1)],
        radius=12,
        fill=(10, 16, 30, 168),
        outline=(242, 210, 139, 175),
        width=2,
    )
    # 左侧 4px 暖金竖条
    draw.rounded_rectangle(
        [(x0 + 14, y0 + 16), (x0 + 18, y1 - 16)],
        radius=2,
        fill=(242, 210, 139, 235),
    )

    f_tag = load_font(SANS_BOLD_CANDS, 17)
    f_title = load_font(SERIF_CANDS, 34)
    f_jp = load_font(JP_CANDS, 18)

    tx = x0 + 34
    draw_text_shadow(
        draw,
        (tx, y0 + 27),
        f"UNLOCKED CG {num:02d}  ·  {route_tag}",
        f_tag,
        (242, 210, 139, 245),
        anchor="lm",
        offset=(0, 2),
    )
    draw_text_shadow(
        draw,
        (tx, y0 + 64),
        title,
        f_title,
        (252, 247, 238, 255),
        anchor="lm",
        offset=(0, 2),
    )
    draw_text_shadow(
        draw,
        (tx, y0 + 96),
        jp_title,
        f_jp,
        (220, 210, 192, 230),
        anchor="lm",
        offset=(0, 1),
    )
    img.save(out_png)


def generate_ed_sub_shade(out_png: Path):
    """ED 底部左半侧柔和字幕托底渐变（x=0..1180 右缘平滑衰减至 0，不影响右侧 Staff）。"""
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    px = img.load()
    start_y = H - 180
    fade_x0, fade_x1 = 920, 1180
    for y in range(start_y, H):
        ty = ((y - start_y) / 180.0) ** 1.45
        for x in range(fade_x1):
            if x <= fade_x0:
                tx = 1.0
            else:
                tx = max(0.0, 1.0 - (x - fade_x0) / (fade_x1 - fade_x0)) ** 1.5
            a = int(130 * ty * tx)
            if a > 0:
                px[x, y] = (7, 11, 20, a)
    img.save(out_png)


def generate_op_bottom_shade(out_png: Path):
    """OP 底部 190px 柔和字幕托底渐变，让日中双语歌词在亮海画面上也清晰通透。"""
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gd = ImageDraw.Draw(img)
    start_y = H - 190
    for y in range(start_y, H):
        t = (y - start_y) / 190.0
        a = int(138 * (t ** 1.45))
        gd.line([(0, y), (W, y)], fill=(7, 11, 20, a))
    img.save(out_png)


def generate_op_overlay(out_png: Path, kind: str):
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    if kind == "studio":
        draw_text_shadow(draw, (W // 2, H // 2 - 18), "星轨工作室", load_font(SERIF_CANDS, 54), (252, 246, 236, 255))
        draw.line([(W // 2 - 80, H // 2 + 28), (W // 2 + 80, H // 2 + 28)], fill=(242, 210, 139, 200), width=2)
        draw_text_shadow(draw, (W // 2, H // 2 + 64), "STARLIGHT STUDIO  PRESENTS", load_font(SANS_CANDS, 22), (242, 210, 139, 245))

    elif kind == "title":
        draw_text_shadow(draw, (W // 2, H // 2 - 84), "夏終わりの星軌郵便局", load_font(JP_CANDS, 28), (242, 210, 139, 255))
        draw_text_shadow(draw, (W // 2, H // 2 - 4), "夏末的星轨邮局", load_font(SERIF_CANDS, 88), (255, 250, 242, 255))
        draw.line([(W // 2 - 170, H // 2 + 64), (W // 2 + 170, H // 2 + 64)], fill=(242, 210, 139, 215), width=2)
        draw_text_shadow(draw, (W // 2, H // 2 + 102), "十年後の君へ  —  Starlight Post Office at Summer's End", load_font(SANS_CANDS, 24), (244, 238, 226, 240))

    elif kind == "title_left":
        # 左侧碧海蓝天留白处排版，完全避开右侧双女主主体
        grad = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        gd = ImageDraw.Draw(grad)
        for x in range(0, 980):
            a = int(125 * (1.0 - x / 980.0) ** 1.6)
            gd.line([(x, 0), (x, H)], fill=(8, 16, 32, a))
        img = Image.alpha_composite(img, grad)
        draw = ImageDraw.Draw(img)
        cx, cy = 490, 520
        draw_text_shadow(draw, (cx, cy - 82), "夏終わりの星軌郵便局", load_font(JP_CANDS, 26), (242, 210, 139, 255))
        draw_text_shadow(draw, (cx, cy - 10), "夏末的星轨邮局", load_font(SERIF_CANDS, 76), (255, 250, 242, 255))
        draw.line([(cx - 160, cy + 54), (cx + 160, cy + 54)], fill=(242, 210, 139, 220), width=2)
        draw_text_shadow(draw, (cx, cy + 92), "十年後の君へ", load_font(JP_CANDS, 24), (246, 240, 230, 242))
        draw_text_shadow(draw, (cx, cy + 128), "Starlight Post Office at Summer's End", load_font(SANS_CANDS, 20), (228, 222, 212, 232))

    elif kind == "char_xiayin":
        grad = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        gd = ImageDraw.Draw(grad)
        for x in range(0, 980):
            a = int(175 * (1.0 - x / 980.0) ** 1.45)
            gd.line([(x, 0), (x, H)], fill=(14, 18, 30, a))
        img = Image.alpha_composite(img, grad)
        draw = ImageDraw.Draw(img)
        draw.line([(106, 405), (420, 405)], fill=(238, 134, 102, 255), width=4)
        draw_text_shadow(draw, (104, 336), "林夏音", load_font(SERIF_CANDS, 86), (255, 248, 240, 255), anchor="lm")
        draw_text_shadow(draw, (108, 446), "HAYASHI XIAYIN  ·  林 夏音", load_font(JP_CANDS, 24), (248, 174, 148, 255), anchor="lm")
        draw_text_shadow(draw, (108, 512), "「欢迎回来，晴！\n  ……我啊，一直都在等着你哦。」", load_font(SERIF_CANDS, 28), (250, 244, 234, 248), anchor="la")
        draw_text_shadow(draw, (108, 616), "潮见町面包屋女儿 · 骑着旧单车的元气青梅", load_font(SANS_CANDS, 22), (232, 222, 212, 235), anchor="lm")

    elif kind == "char_ri":
        grad = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        gd = ImageDraw.Draw(grad)
        for x in range(940, W):
            a = int(185 * ((x - 940.0) / (W - 940.0)) ** 1.45)
            gd.line([(x, 0), (x, H)], fill=(10, 16, 32, a))
        img = Image.alpha_composite(img, grad)
        draw = ImageDraw.Draw(img)
        draw.line([(1500, 405), (1814, 405)], fill=(126, 172, 244, 255), width=4)
        draw_text_shadow(draw, (1816, 336), "白川璃", load_font(SERIF_CANDS, 86), (248, 250, 255, 255), anchor="rm")
        draw_text_shadow(draw, (1812, 446), "白川 璃  ·  SHIRAKAWA RI", load_font(JP_CANDS, 24), (164, 200, 252, 255), anchor="rm")
        draw_text_shadow(draw, (1812, 512), "「……今晚的英仙座，\n好像会格外清晰呢。」", load_font(SERIF_CANDS, 28), (246, 248, 255, 248), anchor="ra")
        draw_text_shadow(draw, (1812, 616), "驻町观星绘师 · 携着水彩本的安静少女", load_font(SANS_CANDS, 22), (214, 224, 240, 235), anchor="rm")

    elif kind == "tagline":
        draw_text_shadow(draw, (W // 2, H - 150), "那封迟到了十年的信，正乘着夏末海风抵达", load_font(SERIF_CANDS, 38), (252, 246, 236, 250))
        draw_text_shadow(draw, (W // 2, H - 98), "PURE LOVE  ·  STARLIGHT POST OFFICE AT SUMMER'S END", load_font(SANS_CANDS, 20), (242, 210, 139, 230))

    img.save(out_png)


def render_timeline_segments(items, seg_dur, tag_prefix):
    seg_paths, seg_durs = [], []
    for idx, (kind, ref, extra) in enumerate(items):
        seg = SCRATCH / f"{tag_prefix}_seg_{idx:02d}.mp4"
        if kind == "video":
            src = find_clip(ref)
            _, actual = make_clip_segment(src, seg, seg_dur, start_offset=extra)
            print(f"  [{tag_prefix.upper()} {idx+1:2d}/{len(items)}] VIDEO 1.00x {src.name} -> {actual:.2f}s")
        else:
            p = Path(ref)
            if p.is_absolute():
                img_p = p
            elif ref.startswith("dl_prefix:"):
                img_p = find_image(ref[len("dl_prefix:"):])
            elif ref.startswith("dl/"):
                img_p = DL_DIR / ref[3:]
            elif (GAME_DIR / "assets" / ref).exists():
                img_p = GAME_DIR / "assets" / ref
            else:
                img_p = EYECATCH_DIR / ref
            _, actual = make_kenburns_segment(img_p, seg, seg_dur, zoom_dir=extra)
            print(f"  [{tag_prefix.upper()} {idx+1:2d}/{len(items)}] SUBPIX {img_p.name} ({extra}) -> {actual:.2f}s")
        seg_paths.append(seg)
        seg_durs.append(actual)
    return seg_paths, seg_durs


def build_op(audio_path: Path, out_mp4: Path, reuse_base: bool = False):
    total = probe_duration(str(audio_path))
    print(f"[OP 24fps] 音频时长: {total:.2f}s -> {out_mp4} (reuse_base={reuse_base})")

    # 20 段：零剧透日常启程 OP（前 14 段与结尾主标题严格对齐已打轴歌词与角色卡；第 15-19 段替换为日常美景）
    items = [
        ("video", "op_01_prologue_box",        0.0),
        ("video", "op_02_coastal_road",        0.0),
        ("image", "eyecatch_daily_mail.jpg",   "in"),
        ("video", "op_03_post_office_ext",     0.0),
        ("video", "bg_post_office_int_day",    0.0),
        ("video", "op_04_xiayin_ride_wave",    0.0),  # 林夏音角色卡
        ("video", "op_05_ri_sketch_v2",        0.0),  # 白川璃角色卡
        ("image", "eyecatch_xiayin.jpg",       "out"),
        ("video", "bg_post_office_int_evening",0.0),
        ("video", "op_06_xiayin_rain",         0.0),
        ("image", "eyecatch_festival.jpg",     "in"),
        ("video", "op_07_harbor_festival",     0.0),
        ("image", "cg/cg_ri_fireworks.jpg",     "in"),  # 13. 花火下小指勾约（重绘零手指穿帮+亚像素零抖动）
        ("image", "eyecatch_ri.jpg",           "out"),
        ("image", "bg/bg_bakery_cafe.jpg",        "pan_right"),  # 15. 潮风面包坊
        ("image", "bg/bg_coastal_road_day.jpg",   "out"),        # 16. 晴日海岸坡道
        ("image", "bg/bg_post_office_ext_day.jpg","in"),         # 17. 星轨邮局外观
        ("image", "bg/bg_observatory_night.jpg",  "pan_left"),   # 18. 旧天文台星夜
        ("image", "eyecatch_prologue.jpg",        "in"),         # 19. 序章旧信箱回望
        ("video", "key_visual_title_loop",     0.0),  # 结尾左侧主标题定格
    ]
    xf = 0.60
    base_mp4 = SCRATCH / "op_base.mp4"
    if reuse_base and base_mp4.exists() and base_mp4.stat().st_size > 1_000_000:
        print(f"  [OP] 复用已有底片: {base_mp4} ({base_mp4.stat().st_size / (1024*1024):.1f} MB)")
    else:
        seg_dur = (total + 0.35 + xf * (len(items) - 1)) / len(items)
        seg_paths, seg_durs = render_timeline_segments(items, seg_dur, "op")
        print("  [OP] 分组 xfade 拼接底片...")
        concat_with_xfade_grouped(seg_paths, seg_durs, base_mp4, xfade_dur=xf)

    ov_studio = SCRATCH / "op_ov_studio.png"
    ov_title = SCRATCH / "op_ov_title.png"
    ov_title_left = SCRATCH / "op_ov_title_left.png"
    ov_xiayin = SCRATCH / "op_ov_xiayin.png"
    ov_ri = SCRATCH / "op_ov_ri.png"
    ov_tag = SCRATCH / "op_ov_tag.png"
    ov_sub_shade = SCRATCH / "op_ov_sub_shade.png"
    for p, k in [
        (ov_studio, "studio"),
        (ov_title, "title"),
        (ov_title_left, "title_left"),
        (ov_xiayin, "char_xiayin"),
        (ov_ri, "char_ri"),
        (ov_tag, "tagline"),
    ]:
        generate_op_overlay(p, k)
    generate_op_bottom_shade(ov_sub_shade)

    # 精准对应各镜头出现时间（宣传标语挪到 67.2..75.5 纯电吉他间奏段，零重叠！）
    t_studio = (0.8, 5.4)
    t_title1 = (6.8, 12.2)
    t_xiayin = (30.5, 36.0)
    t_ri     = (36.6, 42.1)
    t_tag    = (67.2, 75.5)
    t_title2 = (total - 6.8, total - 1.2)
    fade_out = max(1.0, total - 2.4)

    ass_path = out_mp4.parent / "op_lyrics.ass"
    ass_filter = ""
    if ass_path.exists():
        # libass Windows 路径转义：反斜杠换正斜杠，盘符冒号转义为 \:
        esc = str(ass_path.resolve()).replace("\\", "/").replace(":", "\\:")
        ass_filter = f",ass='{esc}'"
        print(f"  [OP] 启用日中双语 ASS 字幕: {ass_path}")

    fc = (
        f"[0:v]vignette=PI/6[bg];"
        f"[8:v]format=rgba[ssh];"
        f"[bg][ssh]overlay=0:0:enable='between(t,13.5,66.2)+between(t,76.5,112.0)'[bgs];"
        f"[1:v]format=rgba,fade=t=in:st={t_studio[0]:.2f}:d=0.8:alpha=1,fade=t=out:st={t_studio[1]-0.8:.2f}:d=0.8:alpha=1[s1];"
        f"[2:v]format=rgba,fade=t=in:st={t_title1[0]:.2f}:d=0.8:alpha=1,fade=t=out:st={t_title1[1]-0.8:.2f}:d=0.8:alpha=1[s2];"
        f"[3:v]format=rgba,fade=t=in:st={t_xiayin[0]:.2f}:d=0.6:alpha=1,fade=t=out:st={t_xiayin[1]-0.6:.2f}:d=0.6:alpha=1[s3];"
        f"[4:v]format=rgba,fade=t=in:st={t_ri[0]:.2f}:d=0.6:alpha=1,fade=t=out:st={t_ri[1]-0.6:.2f}:d=0.6:alpha=1[s4];"
        f"[5:v]format=rgba,fade=t=in:st={t_tag[0]:.2f}:d=0.8:alpha=1,fade=t=out:st={t_tag[1]-0.8:.2f}:d=0.8:alpha=1[s5];"
        f"[6:v]format=rgba,fade=t=in:st={t_title2[0]:.2f}:d=0.9:alpha=1,fade=t=out:st={t_title2[1]-0.6:.2f}:d=1.0:alpha=1[s6];"
        f"[bgs][s1]overlay=0:0:enable='between(t,{t_studio[0]-0.2:.2f},{t_studio[1]+0.2:.2f})'[o1];"
        f"[o1][s2]overlay=0:0:enable='between(t,{t_title1[0]-0.2:.2f},{t_title1[1]+0.2:.2f})'[o2];"
        f"[o2][s3]overlay=0:0:enable='between(t,{t_xiayin[0]-0.2:.2f},{t_xiayin[1]+0.2:.2f})'[o3];"
        f"[o3][s4]overlay=0:0:enable='between(t,{t_ri[0]-0.2:.2f},{t_ri[1]+0.2:.2f})'[o4];"
        f"[o4][s5]overlay=0:0:enable='between(t,{t_tag[0]-0.2:.2f},{t_tag[1]+0.2:.2f})'[o5];"
        f"[o5][s6]overlay=0:0:enable='between(t,{t_title2[0]-0.2:.2f},{total:.2f})'"
        f"{ass_filter},"
        f"fade=t=in:st=0:d=0.9,fade=t=out:st={fade_out:.2f}:d=2.2,format=yuv420p[vout];"
        f"[7:a]afade=t=in:st=0:d=0.4,afade=t=out:st={fade_out:.2f}:d=2.2[aout]"
    )

    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    tmp_out = out_mp4.with_suffix(".tmp.mp4")
    cmd = [
        FFMPEG, "-y",
        "-i", str(base_mp4),
        "-loop", "1", "-r", str(FPS), "-t", f"{total:.2f}", "-i", str(ov_studio),
        "-loop", "1", "-r", str(FPS), "-t", f"{total:.2f}", "-i", str(ov_title),
        "-loop", "1", "-r", str(FPS), "-t", f"{total:.2f}", "-i", str(ov_xiayin),
        "-loop", "1", "-r", str(FPS), "-t", f"{total:.2f}", "-i", str(ov_ri),
        "-loop", "1", "-r", str(FPS), "-t", f"{total:.2f}", "-i", str(ov_tag),
        "-loop", "1", "-r", str(FPS), "-t", f"{total:.2f}", "-i", str(ov_title_left),
        "-i", str(audio_path),
        "-loop", "1", "-r", str(FPS), "-t", f"{total:.2f}", "-i", str(ov_sub_shade),
        "-filter_complex", fc,
        "-map", "[vout]", "-map", "[aout]",
        "-t", f"{total:.2f}",
        "-r", str(FPS),
        "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-ar", "44100",
        "-movflags", "+faststart",
        str(tmp_out),
    ]
    print("  [OP] 最终合成原生 24fps 1080p H.264 + AAC...")
    subprocess.run(cmd, check=True)
    os.replace(tmp_out, out_mp4)
    print(f"[OP DONE] {out_mp4} | {out_mp4.stat().st_size / (1024*1024):.2f} MB | {probe_duration(str(out_mp4)):.2f}s")


def build_ed(audio_path: Path, out_mp4: Path, reuse_base: bool = False):
    total = probe_duration(str(audio_path))
    print(f"[ED 24fps] 音频时长: {total:.2f}s -> {out_mp4} (reuse_base={reuse_base})")

    # 20 段：真·0% 视觉重合 ED 专属通关回忆与后日谈画卷（不含任何真结局/路线标签）
    items = [
        ("image", "bg/bg_seaside_sunset.jpg",                     "pan_left"),   # 00 序幕·落日海堤
        ("image", "dl_prefix:ed_cg_01_stamp_hands",               "in"),         # 01 共同盖下星轨火漆印
        ("image", "dl_prefix:ed_cg_02_bakery_morning",            "out"),        # 02 潮风面包坊清晨
        ("image", "dl_prefix:ed_cg_03_autumn_seawall_walk",       "in"),         # 03 秋日海堤牵手散步
        ("image", "dl_prefix:ed_cg_04_sunflower_dusk",            "pan_right"),  # 04 暮光向日葵花田
        ("video", "cg_xiayin_confession_loop",                  0.0),          # 05 动态·落日灯塔誓约 (眼泪全段自然无穿帮)
        ("image", "cg/cg_xiayin_confession.jpg",                  "out"),        # 06 落日灯塔誓约余韵
        ("image", "dl_prefix:ed_cg_05_ri_watercolor_frame",       "in"),         # 07 阳光画室水彩画
        ("image", "dl_prefix:ed_cg_06_ri_two_mugs_window",        "pan_left"),   # 08 窗台双马克杯与星图本
        ("image", "dl_prefix:ed_cg_07_observatory_dawn",          "out"),        # 09 天文台黎明晨星
        ("video", "cg_ri_meteors_b807802a_1080p",                 0.0),          # 10 动态·英仙座流星雨 (jitter_d2=1.66)
        ("image", "cg/cg_ri_meteors.jpg",                         "out"),        # 11 流星雨余韵
        ("image", "dl_prefix:ed_cg_08_yukata_harbor_bench",       "in"),         # 12 灯会余韵海港双人浴衣
        ("image", "dl_prefix:ed_cg_09_coastal_train_sunset",      "pan_right"),  # 13 夕阳海岸电车
        ("image", "dl_prefix:ed_cg_10_bookmark_train_window",     "in"),         # 14 车窗星轨书签与热面包
        ("image", "dl_prefix:ed_cg_11_post_office_lantern_night", "out"),        # 15 一年后萤火灯串星轨邮局
        ("image", "cg/cg_true_epilogue.jpg",                      "in"),         # 16 一年后的星轨邮局重逢
        ("image", "dl_prefix:ed_cg_12_starlight_beach_two",       "pan_left"),   # 17 潮见海滩落日双人合影
        ("image", "dl_prefix:ed_cg_13_starlight_mailbox_night",   "in"),         # 18 银河星空红色邮筒
        ("image", "eyecatch_finale.jpg",                          "out"),        # 19 双信封木栏夕阳 (配 Fin.)
    ]
    xf = 0.70
    base_mp4 = SCRATCH / "ed_base.mp4"
    seg_dur = (total + 0.35 + xf * (len(items) - 1)) / len(items)
    if reuse_base and base_mp4.exists() and base_mp4.stat().st_size > 1_000_000:
        print(f"  [ED] 复用已有底片: {base_mp4} ({base_mp4.stat().st_size / (1024*1024):.1f} MB)")
    else:
        seg_paths, seg_durs = render_timeline_segments(items, seg_dur, "ed")
        print("  [ED] 分组 xfade 拼接底片...")
        concat_with_xfade_grouped(seg_paths, seg_durs, base_mp4, xfade_dur=xf)

    credits_png = SCRATCH / "ed_credits.png"
    shade_png = SCRATCH / "ed_shade.png"
    fin_png = SCRATCH / "ed_fin.png"
    sub_shade_png = SCRATCH / "ed_sub_shade.png"
    strip_h = generate_ed_credits_strip(credits_png)
    generate_ed_right_shade(shade_png)
    generate_ed_fin_card(fin_png)
    generate_ed_sub_shade(sub_shade_png)
    print(f"  [ED] 滚屏 Staff 长图高度: {strip_h}px（已彻底移除所有 CG/真结局标签）")

    scroll_start = 6.0
    scroll_end = total - 15.0
    scroll_dur = max(10.0, scroll_end - scroll_start)
    fin_start = total - 14.0
    fade_out_start = max(1.0, total - 3.2)

    ass_path = out_mp4.parent / "ed_lyrics.ass"
    ass_filter = ""
    if ass_path.exists():
        # libass Windows 路径转义：反斜杠换正斜杠，盘符冒号转义为 \:
        esc = str(ass_path.resolve()).replace("\\", "/").replace(":", "\\:")
        ass_filter = f",ass='{esc}'"
        print(f"  [ED] 启用日中双语 ASS 字幕: {ass_path}")

    fc = (
        f"[0:v]vignette=PI/5[bg];"
        f"[5:v]format=rgba,fade=t=in:st=11.00:d=0.8:alpha=1,fade=t=out:st=116.40:d=0.8:alpha=1[ssh];"
        f"[bg][ssh]overlay=0:0:enable='between(t,10.8,117.4)'[bgsub];"
        f"[4:v]format=rgba,fade=t=in:st={scroll_start-1.2:.2f}:d=1.2:alpha=1,fade=t=out:st={scroll_end-0.5:.2f}:d=1.4:alpha=1[shd];"
        f"[bgsub][shd]overlay=0:0:enable='between(t,{scroll_start-1.5:.2f},{scroll_end+1.2:.2f})'[bgs];"
        f"[1:v]format=rgba[cr];"
        f"[bgs][cr]overlay=x=1140:y='if(lt(t,{scroll_start:.2f}),{H},if(gt(t,{scroll_end:.2f}),-{strip_h},{H}-((t-{scroll_start:.2f})/{scroll_dur:.2f})*({H}+{strip_h})))':"
        f"enable='between(t,{scroll_start-0.5:.2f},{scroll_end+0.5:.2f})'[vcr];"
        f"[2:v]format=rgba,fade=t=in:st={fin_start:.2f}:d=1.4:alpha=1,fade=t=out:st={total-2.8:.2f}:d=1.8:alpha=1[fin];"
        f"[vcr][fin]overlay=0:0:enable='gte(t,{fin_start-0.5:.2f})'"
        f"{ass_filter},"
        f"fade=t=in:st=0:d=1.2,fade=t=out:st={fade_out_start:.2f}:d=3.0,format=yuv420p[vout];"
        f"[3:a]afade=t=in:st=0:d=0.6,afade=t=out:st={fade_out_start:.2f}:d=3.0[aout]"
    )

    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    tmp_out = out_mp4.with_suffix(".tmp.mp4")
    cmd = [
        FFMPEG, "-y",
        "-i", str(base_mp4),
        "-loop", "1", "-r", str(FPS), "-t", f"{total:.2f}", "-i", str(credits_png),
        "-loop", "1", "-r", str(FPS), "-t", f"{total:.2f}", "-i", str(fin_png),
        "-i", str(audio_path),
        "-loop", "1", "-r", str(FPS), "-t", f"{total:.2f}", "-i", str(shade_png),
        "-loop", "1", "-r", str(FPS), "-t", f"{total:.2f}", "-i", str(sub_shade_png),
        "-filter_complex", fc,
        "-map", "[vout]", "-map", "[aout]",
        "-t", f"{total:.2f}",
        "-r", str(FPS),
        "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-ar", "44100",
        "-movflags", "+faststart",
        str(tmp_out),
    ]
    print("  [ED] 最终合成原生 24fps 1080p H.264 + AAC...")
    subprocess.run(cmd, check=True)
    os.replace(tmp_out, out_mp4)
    print(f"[ED DONE] {out_mp4} | {out_mp4.stat().st_size / (1024*1024):.2f} MB | {probe_duration(str(out_mp4)):.2f}s")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["op", "ed"], required=True)
    ap.add_argument("--audio", required=False)
    ap.add_argument("--out", required=True)
    ap.add_argument("--reuse-base", action="store_true")
    args = ap.parse_args()

    if args.mode == "ed":
        audio = Path(args.audio) if args.audio else (GAME_DIR / "assets" / "audio" / "bgm" / "10_starlight_vocal_theme.ogg")
        build_ed(audio, Path(args.out), reuse_base=args.reuse_base)
    else:
        if not args.audio:
            raise SystemExit("OP 模式必须指定 --audio 路径")
        build_op(Path(args.audio), Path(args.out), reuse_base=args.reuse_base)


if __name__ == "__main__":
    main()
