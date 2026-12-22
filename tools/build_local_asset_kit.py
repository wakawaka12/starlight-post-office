#!/usr/bin/env python3
"""Build the self-contained Google Flow local asset production kit for 《夏末的星轨邮局》.

Generates:
  - local_asset_kit/manifests/art_assets_master.json & art_assets_checklist.csv (26 assets)
  - local_asset_kit/manifests/voice_lines_master.json & voice_lines_master.csv (520 lines)
  - local_asset_kit/manifests/bgm_audio_master.json & bgm_audio_master.csv (23 tracks: 9 BGM + 4 AMB + 10 SFX)
  - local_asset_kit/references/* (existing anchor PNG copies if available)
  - local_asset_kit/inbox/{key_visual,cg,bg,sprites,bgm,ambience,sfx,voice}/.gitkeep
Also updates tools/art_workflow_prompts.json to include Phase 0 anchor jobs (total 26).
"""

from __future__ import annotations

import csv
import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
TOOLS_DIR = ROOT / "tools"
RAW_DIR = TOOLS_DIR / "raw_art"
PROMPTS_FILE = TOOLS_DIR / "art_workflow_prompts.json"
VOICES_MANIFEST = TOOLS_DIR / "voices_manifest.json"
GAME_MANIFEST_JS = ROOT / "game" / "js" / "data" / "manifest.js"

KIT_DIR = ROOT / "local_asset_kit"
MANIFESTS_DIR = KIT_DIR / "manifests"
REFS_DIR = KIT_DIR / "references"
INBOX_DIR = KIT_DIR / "inbox"

INBOX_CATEGORIES = [
    "key_visual",
    "cg",
    "bg",
    "sprites",
    "bgm",
    "ambience",
    "sfx",
    "voice",
]

GLOBAL_STYLE_DIRECTIVE = (
    "Commercial Japanese visual novel anime illustration inspired by Makoto Shinkai and Key Summer Pockets, "
    "crisp refined linework, luminous soft cel-shading, breathtaking atmospheric lighting, rich detail, "
    "pure-love nostalgic late-summer coastal mood, NO text, NO kanji, NO letters, NO readable signage, "
    "NO watermarks, NO speech bubbles."
)

NEGATIVE_GUARDRAILS = (
    "No text, no kanji, no hiragana, no English letters, no readable signs or labels, no watermarks, "
    "no signatures, no speech bubbles, no UI borders, no extra fingers or distorted hands, "
    "no duplicate characters, no green clothing or green tint on heroines, no NSFW/ecchi/NTR tone, "
    "no dark grim horror atmosphere."
)

PHASE0_JOBS: list[dict[str, Any]] = [
    {
        "id": "xiayin_normal",
        "priority": 0,
        "category": "sprites",
        "aspect_ratio": "3:4",
        "refs": [],
        "output_rel": "game/assets/sprites/xiayin_normal.png",
        "prompt": (
            "Character standing sprite portrait for a pure-love Japanese visual novel, centered knees-up "
            "front-facing three-quarter subtle pose with relaxed gentle arms holding the leather strap lightly. "
            "18-year-old Japanese girl Hayashi Xiayin (林夏音): warm chestnut-honey hair styled in a single loose "
            "side-braid draped over her left shoulder tied with a bright coral-red ribbon clip (#E87A5D), soft "
            "sun-kissed bangs, warm sparkling amber-gold eyes, gentle sunny welcoming slight closed-mouth smile, "
            "wearing a simple sleeveless cream linen summer sundress beneath a sky-blue cropped knit cardigan "
            "(sleeves pushed slightly up) and a vintage brown leather postal crossbody satchel resting at her hip. "
            "Place on a COMPLETELY FLAT UNIFORM SOLID PURE BRIGHT GREEN (#00FF00) chroma-key background with ZERO "
            "gradients, ZERO shadows, ZERO floor, ZERO props behind her. Strictly NO green anywhere on character, "
            "ribbon, eyes, clothing, or bag."
        ),
    },
    {
        "id": "ri_normal",
        "priority": 0,
        "category": "sprites",
        "aspect_ratio": "3:4",
        "refs": [],
        "output_rel": "game/assets/sprites/ri_normal.png",
        "prompt": (
            "Character standing sprite portrait for a pure-love Japanese visual novel, centered knees-up "
            "front-facing serene pose with hands gracefully folded gently in front of her pleated skirt. "
            "18-year-old Japanese girl Shirakawa Ri (白川璃): silky long straight midnight-indigo hair gently "
            "fading toward silver-blue at the tips, pinned on the left side with a delicate silver crescent-moon "
            "hairpin, luminous starry sapphire-violet eyes (#6B8FD4), calm tender slight smile, wearing an ivory "
            "short-sleeve sailor-collar summer blouse with a neat navy ribbon tie, a navy pleated skirt, and a "
            "soft translucent pale lavender chiffon scarf draped loosely around her neck with gently trailing ends. "
            "Place on a COMPLETELY FLAT UNIFORM SOLID PURE BRIGHT GREEN (#00FF00) chroma-key background with ZERO "
            "gradients, ZERO shadows, ZERO floor, ZERO props behind her. Strictly NO green anywhere on character, "
            "eyes, scarf, hair, or outfit."
        ),
    },
    {
        "id": "bg_post_office_int_day",
        "priority": 0,
        "category": "bg",
        "aspect_ratio": "16:9",
        "refs": [],
        "output_rel": "game/assets/bg/bg_post_office_int_day.jpg",
        "jpeg_quality": 90,
        "prompt": (
            "Cozy nostalgic wooden Japanese hillside coastal post office interior in bright late-summer morning. "
            "Left side: wide open white-mullioned lattice window with softly billowing sheer cream curtains looking "
            "out onto sparkling turquoise ocean, coastal road, and huge white cumulonimbus clouds in a clear blue sky; "
            "warm wooden waiting bench beneath the window and round vintage wall clock beside it. Back wall: floor-to-ceiling "
            "aged warm cedar mail pigeonholes filled neatly with twine-tied cream letter bundles. Right side: solid worn "
            "timber service counter holding a vintage brass balance scale, glass inkwell with dip pen, small ceramic vase "
            "of purple lavender, stacked envelopes, and a classic green-free brass banker desk lamp (switched OFF in morning). "
            "Golden diagonal morning sunlight streams across the slatted plank floor with tiny dust motes. Wide establishing "
            "visual novel background shot, keep lower 26% visually calm for dialogue HUD. NO people, NO characters, NO text, "
            "NO kanji, NO readable clock numbers or signs, NO watermarks."
        ),
    },
]

MOTION_PROMPTS: dict[str, str] = {
    "key_visual_title": "Subtle gentle sea breeze blowing hair strands, pale lavender scarf ends, billowing curtain edge, drifting white petals and floating cream envelopes across sunlit cumulus clouds; sparkling ocean shimmer; soft locked camera.",
    "cg_xiayin_confession": "Warm golden sunset god-rays softly pulsing, gentle breeze swaying chestnut braid strands and glowing amber petals drifting across the bay, tiny shimmering highlights on happy tears; locked intimate framing.",
    "cg_ri_meteors": "Delicate shooting stars occasionally streaking across the Milky Way, gentle breeze moving silky indigo hair and lavender scarf tails, soft twinkle over distant harbor lights; serene locked camera.",
    "cg_xiayin_bike": "Lively sea wind fluttering sundress hem, coral ribbon, hair strands and twine-tied letters in satchel; bright glittering ocean waves and drifting sunlit clouds; subtle camera breathing.",
    "cg_ri_fireworks": "Soft blossoming fireworks shimmering and reflecting across dark harbor ripples, warm paper lanterns swaying gently, starry highlights glistening in eyes; serene locked camera.",
    "cg_xiayin_rain": "Sparkling diagonal summer rain streaks falling past warm wooden eaves, gentle mist swaying foliage outside, subtle condensation shimmer on iced lemon soda bottle; cozy locked framing.",
    "cg_ri_sketch": "Floating sunlit dust motes drifting lazily through golden window beams, sheer lace curtain breathing softly in sea breeze, gentle ocean shimmer outside window; tranquil locked camera.",
    "cg_true_epilogue": "Warm golden paper lanterns swaying lightly at twilight, glowing fireflies drifting outside the open sea window, soft evening sky gradient shimmer; heartwarming locked camera.",
    "bg_post_office_ext_day": "Gentle summer breeze swaying sunflowers and pine needles, sparkling ocean bay in distance, slow drifting white cumulonimbus clouds; locked camera.",
    "bg_post_office_int_day": "Sheer cream curtains billowing gently by open sea window, sunlit dust motes floating across diagonal light beams, calm shimmering ocean outside; locked camera.",
    "bg_post_office_int_evening": "Warm brass desk lamp glowing softly with gentle floating golden dust motes, sunset reflections flickering over calm bay outside window; locked camera.",
    "bg_seaside_sunset": "Coastal grass swaying gently in evening breeze, warm rose-gold water shimmer below white lighthouse, slow drifting amber clouds; locked camera.",
    "bg_observatory_night": "Subtle Milky Way twinkle, occasional faint shooting star streak, hilltop summer grass swaying gently in night wind; locked camera.",
    "bg_harbor_festival_night": "Paper lanterns swaying gently above calm harbor water, distant fireworks blooming softly and reflecting across ripples; locked camera.",
    "bg_coastal_road_day": "Wild daisies swaying along white guardrail, glittering emerald ocean ripples, billowing white cumulus clouds drifting slowly; locked camera.",
    "bg_bakery_cafe": "Warm sea breeze gently moving striped awning fringe, sparkling blue harbor visible beyond railing, subtle sunlit dust motes on terrace; locked camera.",
}

SAFE_ZONES: dict[str, str] = {
    "key_visual": "Left third open (bright sky & sea) for title typography; BOTH heroines on right half, heads clear of top 12% and bottom 20% for Steam capsules.",
    "cg": "Keep faces/key focal action in upper 72%; bottom 26% remains calm for translucent dialogue box HUD.",
    "bg": "Wide establishing shot; keep bottom 26% uncluttered for dialogue HUD and center clear for standing sprites.",
    "sprites": "3:4 knees-up centered vertical framing; leave ~5% headroom above top of hair; pure #00FF00 background or clean RGBA transparency.",
}

VOICE_PROFILES = {
    "xiayin": {
        "name_zh": "林夏音",
        "name_jp": "林 夏音",
        "profile_en": (
            "Bright, warm, energetic 18-year-old Japanese girl next door (genki childhood friend); "
            "clear sunny mid-high soprano tone, lively expressive pacing, affectionate and genuine, "
            "never shrill or overly childish."
        ),
    },
    "ri": {
        "name_zh": "白川璃",
        "name_jp": "白川 璃",
        "profile_en": (
            "Calm, poetic, crystalline 18-year-old Japanese girl (quiet starry-eyed illustrator); "
            "gentle airy soft-spoken alto-soprano tone, unhurried poised pacing with delicate breathiness, "
            "warm and sincerely tender when shy or moved."
        ),
    },
}

EXPR_DIRECTION = {
    "xiayin": {
        "normal": ("Natural warm conversational tone with gentle smile.", "自然温暖、带浅笑的日常语气"),
        "happy": ("Bright beaming voice, lively upward inflection, bubbly joy.", "明朗开心、语调轻快上扬"),
        "shy": ("Soft flustered hesitation, blushing warmth, gentle nervous chuckle.", "害羞慌张、略带停顿与羞涩笑意"),
        "surprised": ("Quick gasp, raised bright pitch, vivid genuine surprise.", "惊讶吸气、音高微抬且充满真情"),
        "sad": ("Quiet tender bittersweet voice, softer slower breath, emotional sincerity.", "轻柔微酸、放慢呼吸表达真挚思念"),
    },
    "ri": {
        "normal": ("Calm crystalline voice, steady unhurried poetic cadence.", "平静清澈、舒缓克制的诗意语调"),
        "happy": ("Rare soft glowing smile audible in voice, gentle warmth.", "浅浅微笑、温柔松弛的轻声欣喜"),
        "shy": ("Delicate quiet shyness, faint hesitant breath, tender blush.", "轻声含蓄害羞、略带微颤与停顿"),
        "surprised": ("Subtle soft gasp, politely startled, gentle bright curiosity.", "轻微怔愣、克制又带着好奇的惊讶"),
        "sad": ("Hushed wistful fragile tone, poignant longing, translucent delicacy.", "轻悄黯然、透着淡淡思念与柔软"),
    },
}

BGM_SPECS: dict[str, dict[str, Any]] = {
    "bgm_title": {
        "time_signature": "4/4",
        "target_duration_sec": 120,
        "seamless_loop": True,
        "instrumentation": "Felt grand piano, delicate celesta/music box, warm chamber strings pad, subtle distant soft ocean shimmer",
        "scene_usage_zh": "标题画面、序章开场回忆与主题再现",
        "prompt": (
            "Instrumental only, no vocals. Bittersweet luminous Japanese visual novel main theme inspired by Key and Makoto Shinkai soundtracks, "
            "76 BPM, D major, 4/4. Opens with intimate felt grand piano arpeggios and crystalline music box melody representing ten-year-old letters, "
            "gradually blooming into warm sweeping chamber strings at the chorus before resolving gently back for a seamless loop. "
            "Nostalgic late-summer coastal twilight mood, studio-mastered clean dynamic mix, no drums, no harsh synths."
        ),
    },
    "bgm_morning_breeze": {
        "time_signature": "4/4",
        "target_duration_sec": 105,
        "seamless_loop": True,
        "instrumentation": "Bright steel-string acoustic guitar, airy concert flute, light upright bass, soft shaker/brush percussion",
        "scene_usage_zh": "海岸坡道骑行、清晨送信、明朗白昼日常",
        "prompt": (
            "Instrumental only, no vocals. Refreshing sunlit Japanese seaside visual novel daytime theme, 108 BPM, G major, 4/4. "
            "Crisp rhythmic acoustic guitar strumming, breezy singing concert flute melody, warm plucked upright bass, delicate brushed shaker. "
            "Evokes cycling past sparkling turquoise ocean and blooming sunflowers on a clear August morning. Seamless loop ending, clean studio acoustic mix."
        ),
    },
    "bgm_post_office": {
        "time_signature": "3/4",
        "target_duration_sec": 110,
        "seamless_loop": True,
        "instrumentation": "Warm Rhodes electric piano, lyrical solo cello, soft pizzicato strings, delicate glockenspiel accents",
        "scene_usage_zh": "旧木造邮局分拣信件、阅读旧明信片、安静午后",
        "prompt": (
            "Instrumental only, no vocals. Gentle nostalgic waltz for a cozy wooden coastal post office in a Japanese visual novel, "
            "84 BPM, F major, 3/4 time signature. Warm mellow electric piano chords, tender singing solo cello carrying the melody, "
            "subtle light pizzicato strings and tiny glockenspiel sparkles like floating dust motes in afternoon sunbeams. "
            "Peaceful, handcrafted, warm analog intimacy. Seamless loop, no vocals."
        ),
    },
    "bgm_bakery_banter": {
        "time_signature": "4/4",
        "target_duration_sec": 95,
        "seamless_loop": True,
        "instrumentation": "Playful ukulele, warm French musette accordion, bouncy pizzicato bass, light woodblock/tambourine",
        "scene_usage_zh": "潮风面包坊拌嘴、柠檬汽水小憩、欢快互动",
        "prompt": (
            "Instrumental only, no vocals. Cheerful heartwarming slice-of-life cafe theme for a Japanese visual novel, "
            "116 BPM, C major, 4/4. Playful bright ukulele rhythm, charming European-Japanese accordion melody, bouncy pizzicato bass, "
            "very light crisp woodblock and soft shaker. Evokes fresh baked lemon bread, clinking iced soda glasses, and carefree teasing laughter "
            "with a childhood friend. Seamless loop, clean acoustic production."
        ),
    },
    "bgm_gentle_rain": {
        "time_signature": "4/4",
        "target_duration_sec": 110,
        "seamless_loop": True,
        "instrumentation": "Intimate solo acoustic grand piano with subtle warm room reverb and ultra-soft high string harmonic bed",
        "scene_usage_zh": "夏末骤雨檐下避雨、安静倾诉与心事",
        "prompt": (
            "Instrumental only, no vocals. Tender intimate late-summer rain-shelter piano piece for a Japanese visual novel, "
            "72 BPM, Bb major, 4/4. Expressive delicate solo grand piano with lingering sustain pedal notes resembling raindrops falling off wooden eaves, "
            "barely-there translucent high violin harmonic cushion in the bridge. Quiet, safe, pure-love emotional closeness (never tragic or dark). "
            "Seamless loop, pristine close-miked piano."
        ),
    },
    "bgm_sunset_glow": {
        "time_signature": "4/4",
        "target_duration_sec": 115,
        "seamless_loop": True,
        "instrumentation": "Nylon-string acoustic guitar, expressive solo violin, warm viola/cello ensemble pad",
        "scene_usage_zh": "落日海堤谈心、夏末黄昏告别前的依恋",
        "prompt": (
            "Instrumental only, no vocals. Poignant golden-hour sunset romance theme for a Japanese visual novel, "
            "80 BPM, A major, 4/4. Fingerpicked warm nylon acoustic guitar beneath a soaring yet tender solo violin melody and rich warm string swells. "
            "Captures coral-amber light stretching across calm ocean waves and the sweet reluctance of summer ending. Seamless loop, cinematic acoustic warmth."
        ),
    },
    "bgm_festival_night": {
        "time_signature": "4/4",
        "target_duration_sec": 110,
        "seamless_loop": True,
        "instrumentation": "Celesta, glockenspiel, soft koto-like plucked harp, warm strings, gentle festival hand-percussion and wind chimes",
        "scene_usage_zh": "海港灯笼夏祭、花火夜色与勾小指约定",
        "prompt": (
            "Instrumental only, no vocals. Enchanting Japanese coastal summer lantern festival night theme for a pure-love visual novel, "
            "102 BPM, E minor resolving warmly to G major, 4/4. Shimmering glockenspiel and delicate plucked harp/koto motifs dancing over warm flowing strings "
            "and soft restrained taiko-inspired muffled pulse with glass wind chime sparkles. Magical, romantic, glowing amber lantern mood (not bombastic battle music). "
            "Seamless loop."
        ),
    },
    "bgm_starlight_confession": {
        "time_signature": "4/4",
        "target_duration_sec": 135,
        "seamless_loop": True,
        "instrumentation": "Grand piano, lush full orchestral strings, harp arpeggios, shimmering celesta chimes, warm French horn swell",
        "scene_usage_zh": "落日灯塔告白、英仙座流星雨下的誓约与感情高潮",
        "prompt": (
            "Instrumental only, no vocals. Emotionally transcendent pure-love confession climax theme for a Japanese visual novel, "
            "86 BPM, Eb major, 4/4. Starts with fragile breathy piano and distant harp shimmer, builds gracefully with heartfelt strings, "
            "and soars into a luminous tear-jerking orchestral peak radiant like shooting stars crossing the Milky Way, with subtle French horn warmth and celesta stars. "
            "Deeply romantic and triumphant yet gentle. Seamless loop."
        ),
    },
    "bgm_memory_box": {
        "time_signature": "4/4",
        "target_duration_sec": 130,
        "seamless_loop": False,
        "instrumentation": "Grand piano, crystalline music box, gentle cello & warm closing string quartet",
        "scene_usage_zh": "结局片尾字幕滚动、隐藏终章《一年后的星轨邮局》",
        "prompt": (
            "Instrumental only, no vocals. Heartwarming closing credits piano and music-box ballad for a pure-love Japanese visual novel, "
            "78 BPM, D major, 4/4. Tender nostalgic reprise echoing a simple lullaby-like post-office motif, supported by soft warm cello and string quartet, "
            "ending NOT as a loop but with a radiant bittersweet final resolved major chord fading peacefully to silence with music-box sparkles."
        ),
    },
}

AMBIENCE_SPECS: dict[str, dict[str, Any]] = {
    "amb_sea_cicadas": {
        "title_zh": "海潮与夏蝉",
        "duration_sec": 35,
        "scene_usage_zh": "白天海岸坡道、邮局外观与室外晴景",
        "prompt": "Seamless loopable clean nature field recording, 35 seconds: gentle calm Pacific ocean waves lapping a distant pebble shore mixed softly with warm late-summer Japanese coastal cicadas (higurashi/minminzemi) and light sea breeze. No voices, no music, no harsh peaks.",
    },
    "amb_post_office": {
        "title_zh": "旧木邮局静谧室内",
        "duration_sec": 35,
        "scene_usage_zh": "邮局内部晨光与黄昏场景",
        "prompt": "Seamless loopable interior ambient recording, 35 seconds: cozy quiet wooden seaside post office room tone, subtle steady soft ticking of an old vintage wall clock, faint distant muffled sea breeze through an open window, rare faint paper rustle. No voices, no music.",
    },
    "amb_summer_rain": {
        "title_zh": "檐下夏末阵雨",
        "duration_sec": 35,
        "scene_usage_zh": "雨中避雨与阴雨情绪场景",
        "prompt": "Seamless loopable gentle rain ambience, 35 seconds: warm steady late-summer rain pattering softly on a weathered wooden roof overhang and splashing quietly into small garden puddles outside eaves, soothing cozy acoustic shelter vibe. No thunderclaps, no voices, no music.",
    },
    "amb_night_crickets": {
        "title_zh": "夏夜虫鸣与微风",
        "duration_sec": 35,
        "scene_usage_zh": "山丘天文台星夜与海港夜色",
        "prompt": "Seamless loopable serene summer night field recording, 35 seconds: soft rhythmic Japanese suzumushi bell-crickets and distant gentle hilltop crickets chirping under a starry coastal breeze with very faint harbor water hush. No voices, no music.",
    },
}

SFX_SPECS: dict[str, dict[str, Any]] = {
    "sfx_ui_hover": ("UI 悬停轻响", 0.12, -20, "Ultra-subtle delicate soft wooden/glass UI hover tick, warm airy minimal sound, 120ms, clean silence after."),
    "sfx_ui_click": ("UI 确认点击", 0.18, -17, "Crisp pleasant boutique stationery UI click chime, subtle warm brass-stamp tap feel, 180ms, clean decay."),
    "sfx_page_turn": ("书信与素描翻页", 0.55, -18, "Realistic close-miked single crisp textured cotton paper sketchbook page turn, soft warm brush, 550ms."),
    "sfx_envelope": ("拆封信笺与蜡封", 0.70, -17, "Gentle authentic rustling and opening of a thick cream paper postal envelope, crisp tiny paper crease, 700ms."),
    "sfx_door_chime": ("木门黄铜风铃", 2.20, -15, "Warm nostalgic brass hanging shop door bell chime ringing gently twice as a wooden post office door opens, luminous natural decay, 2.2s."),
    "sfx_bike_bell": ("复古单车双响铃", 1.50, -15, "Classic bright cheerful vintage bicycle bell double ring 'chirin-chirin!' in sunny outdoor coastal air, natural sparkle, 1.5s."),
    "sfx_fireworks": ("远处夏日花火", 2.80, -15, "Soft distant summer festival firework shell rising faintly and blossoming with a warm echoing boom and delicate crackle over water, 2.8s."),
    "sfx_shooting_star": ("流星划过星芒音", 2.00, -16, "Magical delicate crystalline high harp glissando and soft shimmering fairy bell tail representing a Perseid shooting star streaking across the night sky, 2.0s."),
    "sfx_heartbeat": ("柔和心跳声", 1.40, -15, "Warm intimate quiet muffled double heartbeat 'ba-dump... ba-dump' feeling close and romantic (not horror), 1.4s."),
    "sfx_achievement": ("成就解锁星铃", 2.40, -15, "Uplifting gentle commercial visual novel achievement unlock chime: bright celesta/harp ascending arpeggio chord with warm luminous shimmer, 2.4s."),
}


def load_game_manifest() -> dict[str, Any]:
    js_url = GAME_MANIFEST_JS.as_uri()
    code = (
        f"import({json.dumps(js_url)}).then(m => {{"
        "console.log(JSON.stringify({"
        "KEY_VISUAL: m.KEY_VISUAL,"
        "CHARACTERS: m.CHARACTERS,"
        "BACKGROUNDS: m.BACKGROUNDS,"
        "EVENT_CGS: m.EVENT_CGS,"
        "BGM_TRACKS: m.BGM_TRACKS,"
        "AMBIENCE_TRACKS: m.AMBIENCE_TRACKS,"
        "SFX_TRACKS: m.SFX_TRACKS"
        "}));"
        "});"
    )
    res = subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True)
    return json.loads(res.stdout)


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    tmp.replace(path)


def write_csv(path: Path, fieldnames: list[str], rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def infer_acting(who: str, expr: str | None, jp: str, label: str) -> tuple[str, str]:
    base_en, base_zh = EXPR_DIRECTION[who].get(expr or "normal", EXPR_DIRECTION[who]["normal"])
    cues_en: list[str] = []
    cues_zh: list[str] = []
    low_lbl = (label or "").lower()
    if "confession" in low_lbl or "epilogue" in low_lbl or "ending_" in low_lbl:
        cues_en.append("Emotional climax warmth, deeply sincere pure-love intimacy.")
        cues_zh.append("高潮/结局真挚情感")
    if "！？" in jp or "!?" in jp:
        cues_en.append("Heightened startled exclamation.")
        cues_zh.append("惊呼强调")
    elif "！" in jp or "!" in jp:
        cues_en.append("Energetic bright emphasis.")
        cues_zh.append("情绪饱满")
    if "……" in jp or "..." in jp:
        cues_en.append("Include natural gentle pauses.")
        cues_zh.append("带自然停顿")
    if any(tok in jp for tok in ("えへへ", "ふふ", "くすっ", "あはは")):
        cues_en.append("Soft affectionate giggle.")
        cues_zh.append("轻笑尾音")
    if "っ" in jp and expr in ("shy", "surprised"):
        cues_en.append("Tiny breathless hitch.")
        cues_zh.append("微颤气音")
    if "約束" in jp or "大好き" in jp or "ありがとう" in jp:
        cues_en.append("Speak straight from the heart.")
        cues_zh.append("真心告白感")
    en = " ".join([base_en, *cues_en]).strip()
    zh = "；".join([base_zh, *cues_zh]).strip()
    return en, zh


def main() -> int:
    MANIFESTS_DIR.mkdir(parents=True, exist_ok=True)
    REFS_DIR.mkdir(parents=True, exist_ok=True)
    INBOX_DIR.mkdir(parents=True, exist_ok=True)
    for cat in INBOX_CATEGORIES:
        d = INBOX_DIR / cat
        d.mkdir(parents=True, exist_ok=True)
        keep = d / ".gitkeep"
        if not keep.exists():
            keep.write_text("", encoding="utf-8")

    # Copy existing anchor reference PNGs if present
    ref_copies = {
        "xiayin_normal_raw.png": "ref_xiayin_normal.png",
        "ri_normal_raw.png": "ref_ri_normal.png",
        "bg_post_office_int_day_raw.png": "ref_bg_post_office_int_day.png",
        "key_visual_title_raw.png": "ref_key_visual_title.png",
    }
    copied_refs: list[str] = []
    for src_name, dst_name in ref_copies.items():
        sp = RAW_DIR / src_name
        if sp.exists():
            shutil.copy2(sp, REFS_DIR / dst_name)
            copied_refs.append(dst_name)

    gm = load_game_manifest()

    # Load existing tools/art_workflow_prompts.json and ensure Phase 0 anchors are included
    catalog = json.loads(PROMPTS_FILE.read_text(encoding="utf-8"))
    by_id: dict[str, dict[str, Any]] = {j["id"]: j for j in catalog["jobs"]}
    for j in PHASE0_JOBS:
        by_id[j["id"]] = j
    style_prefix = catalog.get("style_prefix", GLOBAL_STYLE_DIRECTIVE).strip()
    merged_jobs = sorted(by_id.values(), key=lambda j: (int(j["priority"]), j["id"]))
    assert len(merged_jobs) == 26, f"Expected 26 art jobs, got {len(merged_jobs)}"
    catalog["jobs"] = merged_jobs
    write_json(PROMPTS_FILE, catalog)

    # Map titles from manifest.js
    title_map: dict[str, str] = {
        "key_visual_title": gm["KEY_VISUAL"]["title"] + "（主视觉）",
        "xiayin_normal": "林夏音 · 平静（基准立绘）",
        "xiayin_happy": "林夏音 · 欢笑",
        "xiayin_shy": "林夏音 · 害羞",
        "xiayin_surprised": "林夏音 · 惊讶",
        "xiayin_sad": "林夏音 · 低落",
        "ri_normal": "白川璃 · 平静（基准立绘）",
        "ri_happy": "白川璃 · 浅笑",
        "ri_shy": "白川璃 · 微醺",
        "ri_surprised": "白川璃 · 怔愣",
        "ri_sad": "白川璃 · 黯然",
    }
    for cg in gm["EVENT_CGS"]:
        title_map[cg["id"]] = cg["title"]
    for bid, info in gm["BACKGROUNDS"].items():
        title_map[bid] = info["label"]

    art_assets: list[dict[str, Any]] = []
    art_rows: list[dict[str, Any]] = []
    for job in merged_jobs:
        aid = job["id"]
        cat = job["category"]
        phase = int(job["priority"])
        if phase == 0:
            flow_phase = 0
        elif cat in ("key_visual", "cg"):
            flow_phase = 1
        elif cat == "bg":
            flow_phase = 2
        else:
            flow_phase = 3

        refs = list(job.get("refs", []))
        ingredients = [r.removesuffix("_raw.png") for r in refs]
        ref_files = [f"local_asset_kit/references/ref_{ing}.png" for ing in ingredients]
        target_res = "900x1200" if cat == "sprites" else "1920x1080"
        inbox_rel = f"local_asset_kit/inbox/{cat}/{aid}.png"
        game_rel = job["output_rel"]
        flow_prompt = f"{style_prefix} {job['prompt'].strip()}"
        safe_zone = SAFE_ZONES[cat]

        entry = {
            "flow_phase": flow_phase,
            "id": aid,
            "category": cat,
            "title_zh": title_map.get(aid, aid),
            "aspect_ratio": job["aspect_ratio"],
            "target_resolution": target_res,
            "ingredients": ingredients,
            "reference_files": ref_files,
            "inbox_path": inbox_rel,
            "game_path": game_rel,
            "jpeg_quality": job.get("jpeg_quality") if cat != "sprites" else None,
            "safe_zone": safe_zone,
            "flow_prompt": flow_prompt,
            "negative_guardrails": NEGATIVE_GUARDRAILS,
            "flow_motion_prompt": MOTION_PROMPTS.get(aid, ""),
        }
        art_assets.append(entry)
        art_rows.append({
            "flow_phase": flow_phase,
            "id": aid,
            "category": cat,
            "title_zh": entry["title_zh"],
            "aspect_ratio": entry["aspect_ratio"],
            "target_resolution": target_res,
            "ingredients": ",".join(ingredients),
            "inbox_path": inbox_rel,
            "game_path": game_rel,
            "safe_zone": safe_zone,
            "flow_prompt": flow_prompt,
        })

    art_assets.sort(key=lambda x: (x["flow_phase"], x["category"], x["id"]))
    art_rows.sort(key=lambda x: (x["flow_phase"], x["category"], x["id"]))

    write_json(MANIFESTS_DIR / "art_assets_master.json", {
        "project": "夏末的星轨邮局 (Starlight Post Office at Summer's End)",
        "workflow_target": "Google Flow Global Skill (Natural-Language + Ingredients)",
        "total_assets": len(art_assets),
        "global_style_directive": GLOBAL_STYLE_DIRECTIVE,
        "negative_guardrails": NEGATIVE_GUARDRAILS,
        "phase_summary": {
            "phase_0_anchors": 3,
            "phase_1_key_visual_and_cgs": 8,
            "phase_2_backgrounds": 7,
            "phase_3_expression_sprites": 8,
        },
        "assets": art_assets,
    })
    write_csv(
        MANIFESTS_DIR / "art_assets_checklist.csv",
        ["flow_phase", "id", "category", "title_zh", "aspect_ratio", "target_resolution", "ingredients", "inbox_path", "game_path", "safe_zone", "flow_prompt"],
        art_rows,
    )

    # ---- Voice lines master (520 lines) ----
    raw_voices = json.loads(VOICES_MANIFEST.read_text(encoding="utf-8"))
    assert len(raw_voices) == 520, f"Expected 520 voice lines, got {len(raw_voices)}"

    voice_items: list[dict[str, Any]] = []
    voice_rows: list[dict[str, Any]] = []
    for v in raw_voices:
        vid = v["voice"]
        who = v["who"]
        jp = v["jp"]
        zh = v["zh"]
        expr = v.get("expr")
        prof = VOICE_PROFILES[who]
        act_en, act_zh = infer_acting(who, expr, jp, v.get("label", ""))
        item = {
            "voice_id": vid,
            "speaker_id": who,
            "speaker_name_zh": prof["name_zh"],
            "speaker_name_jp": prof["name_jp"],
            "expr": expr,
            "source": v.get("source", ""),
            "label": v.get("label", ""),
            "jp_text": jp,
            "zh_text": zh,
            "voice_profile_en": prof["profile_en"],
            "acting_direction_en": act_en,
            "acting_direction_zh": act_zh,
            "inbox_path": f"local_asset_kit/inbox/voice/{vid}.wav",
            "accepted_extensions": [".wav", ".mp3", ".ogg", ".flac", ".m4a", ".aac", ".opus"],
            "game_path": f"game/assets/audio/voice/{vid}.ogg",
            "audio_spec": "44100Hz mono Ogg Vorbis -q:a 5, -14 LUFS",
        }
        voice_items.append(item)
        voice_rows.append({
            "voice_id": vid,
            "speaker_id": who,
            "speaker_name_zh": prof["name_zh"],
            "expr": expr or "normal",
            "source": item["source"],
            "label": item["label"],
            "jp_text": jp,
            "zh_text": zh,
            "acting_direction_zh": act_zh,
            "acting_direction_en": act_en,
            "inbox_path": item["inbox_path"],
            "game_path": item["game_path"],
        })

    write_json(MANIFESTS_DIR / "voice_lines_master.json", {
        "project": "夏末的星轨邮局 (Starlight Post Office at Summer's End)",
        "total_lines": len(voice_items),
        "speakers": VOICE_PROFILES,
        "output_spec": {
            "format": "Ogg Vorbis (.ogg)",
            "sample_rate_hz": 44100,
            "channels": 1,
            "quality": "-q:a 5",
            "target_lufs": -14,
            "true_peak_db": -1.5,
        },
        "lines": voice_items,
    })
    write_csv(
        MANIFESTS_DIR / "voice_lines_master.csv",
        ["voice_id", "speaker_id", "speaker_name_zh", "expr", "source", "label", "jp_text", "zh_text", "acting_direction_zh", "acting_direction_en", "inbox_path", "game_path"],
        voice_rows,
    )

    # ---- BGM / Ambience / SFX master (23 tracks) ----
    bgm_list: list[dict[str, Any]] = []
    amb_list: list[dict[str, Any]] = []
    sfx_list: list[dict[str, Any]] = []
    audio_rows: list[dict[str, Any]] = []

    for tr in gm["BGM_TRACKS"]:
        tid = tr["id"]
        spec = BGM_SPECS[tid]
        fname = tr["file"]
        stem = Path(fname).stem
        item = {
            "category": "bgm",
            "id": tid,
            "filename": fname,
            "stem": stem,
            "title_zh": tr["title"],
            "title_jp": tr["jpTitle"],
            "bpm": str(tr["bpm"]),
            "key": tr["key"],
            "time_signature": spec["time_signature"],
            "mood": tr["mood"],
            "target_duration_sec": spec["target_duration_sec"],
            "seamless_loop": spec["seamless_loop"],
            "loudness_target_lufs": -16,
            "instrumentation": spec["instrumentation"],
            "scene_usage_zh": spec["scene_usage_zh"],
            "liner_note": tr["linerNote"],
            "inbox_path": f"local_asset_kit/inbox/bgm/{stem}.wav",
            "accepted_aliases": [stem, tid],
            "game_path": f"game/{tr['src']}",
            "flow_audio_prompt": spec["prompt"],
        }
        bgm_list.append(item)
        audio_rows.append({
            "category": "bgm",
            "id": tid,
            "filename": fname,
            "title_zh": tr["title"],
            "bpm": str(tr["bpm"]),
            "key": tr["key"],
            "target_duration_sec": spec["target_duration_sec"],
            "seamless_loop": spec["seamless_loop"],
            "loudness_target_lufs": -16,
            "scene_usage_zh": spec["scene_usage_zh"],
            "inbox_path": item["inbox_path"],
            "game_path": item["game_path"],
            "flow_audio_prompt": spec["prompt"],
        })

    for aid, rel_src in gm["AMBIENCE_TRACKS"].items():
        spec = AMBIENCE_SPECS[aid]
        fname = Path(rel_src).name
        item = {
            "category": "ambience",
            "id": aid,
            "filename": fname,
            "stem": Path(fname).stem,
            "title_zh": spec["title_zh"],
            "target_duration_sec": spec["duration_sec"],
            "seamless_loop": True,
            "loudness_target_lufs": -20,
            "scene_usage_zh": spec["scene_usage_zh"],
            "inbox_path": f"local_asset_kit/inbox/ambience/{aid}.wav",
            "game_path": f"game/{rel_src}",
            "flow_audio_prompt": spec["prompt"],
        }
        amb_list.append(item)
        audio_rows.append({
            "category": "ambience",
            "id": aid,
            "filename": fname,
            "title_zh": spec["title_zh"],
            "bpm": "",
            "key": "",
            "target_duration_sec": spec["duration_sec"],
            "seamless_loop": True,
            "loudness_target_lufs": -20,
            "scene_usage_zh": spec["scene_usage_zh"],
            "inbox_path": item["inbox_path"],
            "game_path": item["game_path"],
            "flow_audio_prompt": spec["prompt"],
        })

    for sid, rel_src in gm["SFX_TRACKS"].items():
        title_zh, dur_sec, lufs, prompt = SFX_SPECS[sid]
        fname = Path(rel_src).name
        item = {
            "category": "sfx",
            "id": sid,
            "filename": fname,
            "stem": Path(fname).stem,
            "title_zh": title_zh,
            "target_duration_sec": dur_sec,
            "seamless_loop": False,
            "loudness_target_lufs": lufs,
            "scene_usage_zh": title_zh,
            "inbox_path": f"local_asset_kit/inbox/sfx/{sid}.wav",
            "game_path": f"game/{rel_src}",
            "flow_audio_prompt": prompt,
        }
        sfx_list.append(item)
        audio_rows.append({
            "category": "sfx",
            "id": sid,
            "filename": fname,
            "title_zh": title_zh,
            "bpm": "",
            "key": "",
            "target_duration_sec": dur_sec,
            "seamless_loop": False,
            "loudness_target_lufs": lufs,
            "scene_usage_zh": title_zh,
            "inbox_path": item["inbox_path"],
            "game_path": item["game_path"],
            "flow_audio_prompt": prompt,
        })

    assert len(bgm_list) == 9 and len(amb_list) == 4 and len(sfx_list) == 10
    write_json(MANIFESTS_DIR / "bgm_audio_master.json", {
        "project": "夏末的星轨邮局 (Starlight Post Office at Summer's End)",
        "counts": {
            "bgm": len(bgm_list),
            "ambience": len(amb_list),
            "sfx": len(sfx_list),
            "total": len(bgm_list) + len(amb_list) + len(sfx_list),
        },
        "output_specs": {
            "bgm": "44100Hz stereo Ogg Vorbis -q:a 6, -16 LUFS, seamless loop (except track 09 ending cadence)",
            "ambience": "44100Hz stereo Ogg Vorbis -q:a 6, -20 LUFS, seamless loop",
            "sfx": "44100Hz stereo Ogg Vorbis -q:a 5, -15..-20 LUFS, clean one-shot tail",
        },
        "bgm": bgm_list,
        "ambience": amb_list,
        "sfx": sfx_list,
    })
    write_csv(
        MANIFESTS_DIR / "bgm_audio_master.csv",
        ["category", "id", "filename", "title_zh", "bpm", "key", "target_duration_sec", "seamless_loop", "loudness_target_lufs", "scene_usage_zh", "inbox_path", "game_path", "flow_audio_prompt"],
        audio_rows,
    )

    print(f"[KIT OK] art={len(art_assets)} | voices={len(voice_items)} | audio={len(audio_rows)} (bgm={len(bgm_list)}, amb={len(amb_list)}, sfx={len(sfx_list)})")
    print(f"[KIT OK] references copied: {copied_refs}")
    print(f"[KIT OK] tools/art_workflow_prompts.json synced to {len(merged_jobs)} jobs")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
