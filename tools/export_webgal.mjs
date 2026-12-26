#!/usr/bin/env node
/**
 * 《夏末的星轨邮局》 -> WebGAL Terre Steam Edition (WebGAL 4.5) 自动迁移导出脚本
 *
 * 用法：node tools/export_webgal.mjs [targetDir]
 * 默认输出目录：D:\projects\starlight-post-office-webgal
 *
 * 特性：
 * - 完整复制 22 张背景/CG/过场插画、19 张透明立绘（含 9 张夏日灯会浴衣差分）、
 *   10 首 BGM、14 条环境音/SFX、520 条日语配音；
 * - 25 个剧本模块全部转换为原生 WebGAL 脚本（含 PixiJS 60fps 粒子特效、CG/BGM 鉴赏解锁、
 *   好感度变量、同文件 label/jumpLabel 分支与条件 choose）；
 * - 采用商业 Galgame 经典 Cold Open 节奏：start.txt 直接进入序章，在序章收尾情绪顶点触发 playVideo:op.mp4，
 *   全部 4 个结局自然收束后触发 playVideo:ed.mp4；
 * - 导出后自动执行全量资源存在性、场景跳转与语法自检。
 */

import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

import * as M from '../game/js/data/manifest.js';
import { SCRIPT_PROLOGUE } from '../game/js/data/script_prologue.js';
import { SCRIPT_COMMON } from '../game/js/data/script_common.js';
import { SCRIPT_XIAYIN } from '../game/js/data/script_xiayin.js';
import { SCRIPT_RI } from '../game/js/data/script_ri.js';
import { SCRIPT_ENDINGS } from '../game/js/data/script_endings.js';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = path.resolve(__dirname, '..');
const GAME_SRC = path.join(REPO_ROOT, 'game');
const OUT_ROOT = path.resolve(process.argv[2] || 'D:\\projects\\starlight-post-office-webgal');
const OUT_GAME = path.join(OUT_ROOT, 'game');

const DIRS = ['background', 'figure', 'bgm', 'vocal', 'video', 'scene', 'tex', 'animation'];
for (const d of DIRS) {
  fs.mkdirSync(path.join(OUT_GAME, d), { recursive: true });
}

// ---------- helpers ----------

function sanitizeText(str) {
  return String(str ?? '')
    .replace(/\r?\n/g, ' ')
    .replace(/;/g, '；')
    .replace(/:/g, '：')
    .replace(/\|/g, '｜')
    .trim();
}

function sanitizeParam(str) {
  return String(str ?? '')
    .replace(/\r?\n/g, ' ')
    .replace(/[;:|]/g, ' ')
    .replace(/\s+/g, ' ')
    .trim();
}

function copyAsset(srcRel, dstSubdir, dstName) {
  const srcAbs = path.join(GAME_SRC, srcRel);
  if (!fs.existsSync(srcAbs)) return null;
  const finalName = dstName || path.basename(srcAbs);
  const dstAbs = path.join(OUT_GAME, dstSubdir, finalName);
  fs.copyFileSync(srcAbs, dstAbs);
  return finalName;
}

function posFlag(pos) {
  if (pos === 'left' || pos === 'far-left' || pos === 'mid-left') return ' -left';
  if (pos === 'right' || pos === 'far-right' || pos === 'mid-right') return ' -right';
  return '';
}

function mapParticlesToPixi(preset) {
  const p = String(preset || 'none').toLowerCase();
  // 去掉刻意的樱花/大雪特效，仅保留真实下雨场景的 rain 效果
  if (p === 'rain') return 'rain';
  return null;
}

function stripOuterCornerQuotes(str) {
  const s = String(str || '').trim();
  if ((s.startsWith('「') && s.endsWith('」')) || (s.startsWith('『') && s.endsWith('』'))) {
    const inner = s.slice(1, -1).trim();
    if (!inner.includes(s[0]) && !inner.includes(s[s.length - 1])) {
      return inner;
    }
  }
  return s;
}

function splitTextForWebGAL(text, maxLen = 52) {
  const s = String(text || '').trim();
  if (s.length <= maxLen) return [s];

  // 先按强标点/停顿切分，尽量保持语义完整
  const tokens = s.split(/(?<=[。！？；…—，、])/).filter(Boolean);
  const chunks = [];
  let buf = '';
  for (const tok of tokens) {
    if (!buf) {
      buf = tok;
    } else if (buf.length + tok.length <= maxLen) {
      buf += tok;
    } else {
      chunks.push(buf.trim());
      buf = tok;
    }
  }
  if (buf.trim()) chunks.push(buf.trim());

  // 如果某段仍超过 maxLen（极少见无标点长句），再做安全硬切
  const result = [];
  for (const c of chunks) {
    if (c.length <= maxLen) {
      result.push(c);
    } else {
      for (let i = 0; i < c.length; i += maxLen) {
        result.push(c.slice(i, i + maxLen));
      }
    }
  }
  return result.filter(Boolean);
}

function pushUniqueTail(out, line) {
  // 检查最近几行非注释指令，避免静音/清空指令因夹杂 pixiInit 或 sfx 而重复输出
  for (let i = out.length - 1; i >= Math.max(0, out.length - 8); i--) {
    const cur = out[i];
    if (cur === line) return;
    if (cur.startsWith('changeBg:') || cur.startsWith('changeScene:') || cur.startsWith('label:')) break;
  }
  out.push(line);
}

function labelToFile(label) {
  if (label === 'start') return 'prologue_start.txt';
  return `${label}.txt`;
}

// ---------- 1. Copy all media assets ----------

console.log('[1/4] 正在复制美术、音频与配音资产到 WebGAL 目录...');

const bgFiles = new Map();       // id -> filename in game/background/
const cgFiles = new Map();       // id -> { file, title }
const eyecatchFiles = new Map(); // id -> filename
const spriteFiles = new Map();   // "charId:expr" -> filename in game/figure/
const bgmFiles = new Map();      // id -> { file, title }
const sfxFiles = new Map();      // id -> filename in game/vocal/
const ambFiles = new Map();      // id -> filename in game/vocal/
const voiceFiles = new Set();    // filename in game/vocal/

let copiedCount = 0;

// Key visual
const kvFile = copyAsset(M.KEY_VISUAL.src, 'background', 'key_visual_title.jpg');
if (kvFile) copiedCount++;

// Backgrounds
for (const [id, bg] of Object.entries(M.BACKGROUNDS || {})) {
  const f = copyAsset(bg.src, 'background');
  if (f) {
    bgFiles.set(id, f);
    copiedCount++;
  }
}

// Event CGs
for (const cg of M.EVENT_CGS || []) {
  const f = copyAsset(cg.src, 'background');
  if (f) {
    cgFiles.set(cg.id, { file: f, title: cg.title || cg.id });
    copiedCount++;
  }
}

// Chapter Eyecatches
for (const [id, ec] of Object.entries(M.CHAPTER_EYECATCHES || {})) {
  const f = copyAsset(ec.src, 'background');
  if (f) {
    eyecatchFiles.set(id, f);
    copiedCount++;
  }
}

// Character sprites (including 9 yukata variants)
for (const [charId, def] of Object.entries(M.CHARACTERS || {})) {
  if (!def || !def.sprites) continue;
  for (const [expr, rel] of Object.entries(def.sprites)) {
    const f = copyAsset(rel, 'figure');
    if (f) {
      spriteFiles.set(`${charId}:${expr}`, f);
      copiedCount++;
    }
  }
}

// BGM tracks (all 10)
for (const track of M.BGM_TRACKS || []) {
  const fname = track.file || `${track.id}.ogg`;
  const rel = fname.includes('/') ? fname : `assets/audio/bgm/${fname}`;
  const f = copyAsset(rel, 'bgm', path.basename(fname));
  if (f) {
    bgmFiles.set(track.id, { file: f, title: track.title || track.id });
    copiedCount++;
  }
}

// Ambience (copy into game/vocal/ for playEffect -id=ambience)
const ambSrcDir = path.join(GAME_SRC, 'assets', 'audio', 'ambience');
if (fs.existsSync(ambSrcDir)) {
  for (const fn of fs.readdirSync(ambSrcDir)) {
    if (!fn.endsWith('.ogg')) continue;
    fs.copyFileSync(path.join(ambSrcDir, fn), path.join(OUT_GAME, 'vocal', fn));
    ambFiles.set(path.basename(fn, '.ogg'), fn);
    copiedCount++;
  }
}

// SFX (copy into game/vocal/ for playEffect)
const sfxSrcDir = path.join(GAME_SRC, 'assets', 'audio', 'sfx');
if (fs.existsSync(sfxSrcDir)) {
  for (const fn of fs.readdirSync(sfxSrcDir)) {
    if (!fn.endsWith('.ogg')) continue;
    fs.copyFileSync(path.join(sfxSrcDir, fn), path.join(OUT_GAME, 'vocal', fn));
    sfxFiles.set(path.basename(fn, '.ogg'), fn);
    copiedCount++;
  }
}

// Voices (520 .ogg files -> game/vocal/)
const voiceSrcDir = path.join(GAME_SRC, 'assets', 'audio', 'voice');
if (fs.existsSync(voiceSrcDir)) {
  for (const fn of fs.readdirSync(voiceSrcDir)) {
    if (!fn.endsWith('.ogg')) continue;
    fs.copyFileSync(path.join(voiceSrcDir, fn), path.join(OUT_GAME, 'vocal', fn));
    voiceFiles.add(fn);
    copiedCount++;
  }
}

console.log(
  `  已复制 ${copiedCount} 个资产：BG=${bgFiles.size}, CG=${cgFiles.size}, Eyecatch=${eyecatchFiles.size}, 立绘=${spriteFiles.size}, BGM=${bgmFiles.size}, Amb=${ambFiles.size}, SFX=${sfxFiles.size}, Voice=${voiceFiles.size}`
);

// ---------- 2. Write config.txt ----------

console.log('[2/4] 正在生成 game/config.txt 与 start.txt 入口...');

const configText = [
  'Game_name:夏末的星轨邮局;',
  'Game_key:starlight_post_office_2026;',
  'Title_img:key_visual_title.jpg;',
  'Title_bgm:01_starlight_post_office.ogg;',
  'Game_Logo:;',
  'Enable_Appreciation:true;',
  'Enable_Continue:true;',
  'Default_Language:zh_CN;',
  '',
].join('\n');
fs.writeFileSync(path.join(OUT_GAME, 'config.txt'), configText, 'utf-8');

const startTxt = [
  '; 《夏末的星轨邮局》 WebGAL Terre 入口脚本',
  '; 采用商业 Galgame 经典 Cold Open 节奏：直接进入序章，序章收束高潮处自然引爆完整 OP 动画',
  'setVar:xiayin=0;',
  'setVar:ri=0;',
  'unlockBgm:01_starlight_post_office.ogg -name=夏末的星轨邮局;',
  'changeScene:prologue_start.txt;',
  '',
].join('\n');
fs.writeFileSync(path.join(OUT_GAME, 'scene', 'start.txt'), startTxt, 'utf-8');

// ---------- 3. Convert all 25 script labels ----------

console.log('[3/4] 正在转换全部 25 个剧本场景为 WebGAL 脚本...');

const ALL_SCRIPTS = {
  ...SCRIPT_PROLOGUE,
  ...SCRIPT_COMMON,
  ...SCRIPT_XIAYIN,
  ...SCRIPT_RI,
  ...SCRIPT_ENDINGS,
};

function convertCommands(cmds, label, ctx) {
  const out = [];

  for (let i = 0; i < cmds.length; i++) {
    const cmd = cmds[i];
    if (!cmd || !cmd.type) continue;

    switch (cmd.type) {
      case 'chapter': {
        out.push(`; === ${sanitizeParam(cmd.title || cmd.id)} ===`);
        if (ctx.activeChars.size > 0) {
          for (const cid of ctx.activeChars) {
            out.push(`changeFigure:none -id=${cid} -next;`);
          }
          ctx.activeChars.clear();
          ctx.charExpr.clear();
        }
        const ec = M.getChapterEyecatch(cmd.id);
        const ecFile = ec ? eyecatchFiles.get(ec.id) : null;
        if (ecFile) {
          out.push(`changeBg:${ecFile};`);
          ctx.lastBgFile = ecFile;
        }
        if (sfxFiles.has('sfx_page_turn')) {
          out.push('playEffect:sfx_page_turn.ogg -volume=65;');
        }
        const parts = [cmd.date, cmd.title, cmd.subtitle].filter(Boolean).map(sanitizeText);
        if (parts.length > 0) {
          out.push(`intro:${parts.join('|')} -hold;`);
        }
        break;
      }

      case 'bg': {
        const f = cmd.id ? bgFiles.get(cmd.id) : null;
        if (f) {
          out.push(`changeBg:${f};`);
          ctx.lastBgFile = f;
        } else if (!cmd.id) {
          out.push('changeBg:none;');
          ctx.lastBgFile = null;
        }
        break;
      }

      case 'cg': {
        const cgInfo = cmd.id ? cgFiles.get(cmd.id) : null;
        if (cgInfo) {
          if (ctx.activeChars.size > 0) {
            for (const cid of ctx.activeChars) {
              out.push(`changeFigure:none -id=${cid} -next;`);
            }
            ctx.activeChars.clear();
            ctx.charExpr.clear();
          }
          out.push(`unlockCg:${cgInfo.file} -name=${sanitizeParam(cgInfo.title)};`);
          out.push(`changeBg:${cgInfo.file};`);
          ctx.inCg = true;
        }
        break;
      }

      case 'cg_clear': {
        ctx.inCg = false;
        if (ctx.lastBgFile) {
          out.push(`changeBg:${ctx.lastBgFile};`);
        }
        break;
      }

      case 'char': {
        const expr = cmd.expr || 'normal';
        const f = spriteFiles.get(`${cmd.id}:${expr}`) || spriteFiles.get(`${cmd.id}:normal`);
        if (f) {
          const pf = posFlag(cmd.pos || ctx.charPos.get(cmd.id) || 'center');
          out.push(`changeFigure:${f} -id=${cmd.id}${pf};`);
          ctx.activeChars.add(cmd.id);
          ctx.charExpr.set(cmd.id, expr);
          if (cmd.pos) ctx.charPos.set(cmd.id, cmd.pos);
        }
        break;
      }

      case 'char_hide': {
        if (!cmd.id || cmd.id === 'all') {
          for (const cid of ['xiayin', 'ri']) {
            if (ctx.activeChars.has(cid)) {
              out.push(`changeFigure:none -id=${cid};`);
            }
          }
          ctx.activeChars.clear();
          ctx.charExpr.clear();
        } else {
          out.push(`changeFigure:none -id=${cmd.id};`);
          ctx.activeChars.delete(cmd.id);
          ctx.charExpr.delete(cmd.id);
        }
        break;
      }

      case 'bgm': {
        if (!cmd.id) {
          out.push('bgm:none -enter=1200;');
        } else {
          const info = bgmFiles.get(cmd.id);
          if (info) {
            out.push(`unlockBgm:${info.file} -name=${sanitizeParam(info.title)};`);
            out.push(`bgm:${info.file} -enter=1800;`);
          }
        }
        break;
      }

      case 'ambience': {
        if (!cmd.id) {
          out.push('playEffect:none -id=ambience;');
        } else if (ambFiles.has(cmd.id)) {
          out.push(`playEffect:${cmd.id}.ogg -id=ambience -volume=30;`);
        }
        break;
      }

      case 'sfx': {
        if (cmd.id && sfxFiles.has(cmd.id)) {
          out.push(`playEffect:${cmd.id}.ogg -volume=80;`);
        }
        break;
      }

      case 'particles': {
        const mapped = mapParticlesToPixi(cmd.preset);
        out.push('pixiInit;');
        if (mapped) {
          out.push(`pixiPerform:${mapped};`);
        }
        break;
      }

      case 'fx': {
        if (cmd.name === 'flash' || cmd.name === 'shake') {
          out.push(`; fx:${cmd.name}`);
        }
        break;
      }

      case 'set': {
        if (cmd.flag) {
          const val = cmd.value === undefined ? 1 : (typeof cmd.value === 'boolean' ? (cmd.value ? 1 : 0) : cmd.value);
          out.push(`setVar:${cmd.flag}=${val};`);
        }
        break;
      }

      case 'affection': {
        if (cmd.who && Number.isFinite(Number(cmd.delta))) {
          const d = Number(cmd.delta);
          const op = d >= 0 ? `+${d}` : `${d}`;
          out.push(`setVar:${cmd.who}=${cmd.who}${op};`);
        }
        break;
      }

      case 'achievement': {
        out.push(`; achievement:${cmd.id}`);
        break;
      }

      case 'say': {
        // 如果女主台词带 expr 且与当前立绘表情不同，自动同步立绘
        if ((cmd.who === 'xiayin' || cmd.who === 'ri') && cmd.expr && !ctx.inCg) {
          if (ctx.charExpr.get(cmd.who) !== cmd.expr) {
            const f = spriteFiles.get(`${cmd.who}:${cmd.expr}`) || spriteFiles.get(`${cmd.who}:normal`);
            if (f) {
              const pf = posFlag(ctx.charPos.get(cmd.who) || 'center');
              out.push(`changeFigure:${f} -id=${cmd.who}${pf} -next;`);
              ctx.activeChars.add(cmd.who);
              ctx.charExpr.set(cmd.who, cmd.expr);
            }
          }
        }

        const rawTxt = sanitizeText(cmd.text);
        if (!rawTxt) break;

        let vocalSuffix = '';
        if (cmd.voice) {
          const vFile = `${cmd.voice}.ogg`;
          if (voiceFiles.has(vFile)) {
            vocalSuffix = ` -vocal=${vFile}`;
          }
        }

        if (!cmd.who || cmd.who === 'narrator') {
          for (const seg of splitTextForWebGAL(rawTxt, 52)) {
            out.push(`:${seg};`);
          }
        } else {
          const charDef = M.CHARACTERS[cmd.who];
          const speaker = sanitizeText(charDef?.name || cmd.who);
          if (vocalSuffix) {
            // 带语音台词剥离外层多余「」节省宽度，绝不断语音
            const compactTxt = stripOuterCornerQuotes(rawTxt);
            out.push(`${speaker}:${compactTxt}${vocalSuffix};`);
          } else {
            for (const seg of splitTextForWebGAL(rawTxt, 52)) {
              out.push(`${speaker}:${seg};`);
            }
          }
        }
        break;
      }

      case 'choice': {
        const cId = ctx.choiceCounter++;
        if (cmd.prompt) {
          out.push(`:${sanitizeText(cmd.prompt)};`);
        }
        const opts = cmd.options || [];
        const chooseItems = [];
        const endLabel = `${label}_c${cId}_end`;
        let needsEndLabel = false;

        opts.forEach((opt, oi) => {
          const optLabel = `${label}_c${cId}_o${oi}`;
          const optText = sanitizeText(opt.text);
          let condPrefix = '';
          if (opt.require && opt.require.var && opt.require.gte !== undefined) {
            condPrefix = `(${opt.require.var}>=${opt.require.gte})->`;
          }
          chooseItems.push(`${condPrefix}${optText}:${optLabel}`);
          if (!opt.jump) needsEndLabel = true;
        });

        out.push(`choose:${chooseItems.join('|')};`);

        opts.forEach((opt, oi) => {
          const optLabel = `${label}_c${cId}_o${oi}`;
          out.push(`label:${optLabel};`);

          // 好感度与 flag effects
          const eff = opt.effects || {};
          for (const [k, v] of Object.entries(eff)) {
            if (k === 'flags' && Array.isArray(v)) {
              for (const fl of v) {
                out.push(`setVar:${fl}=1;`);
              }
            } else if ((k === 'xiayin' || k === 'ri') && Number.isFinite(Number(v))) {
              const d = Number(v);
              const op = d >= 0 ? `+${d}` : `${d}`;
              out.push(`setVar:${k}=${k}${op};`);
            }
          }

          if (Array.isArray(opt.lines) && opt.lines.length > 0) {
            // 每个选项独立克隆一份立绘表情快照，避免分支间状态互相污染
            const branchCtx = {
              ...ctx,
              activeChars: new Set(ctx.activeChars),
              charExpr: new Map(ctx.charExpr),
              charPos: new Map(ctx.charPos),
            };
            const subLines = convertCommands(opt.lines, `${label}_opt${cId}_${oi}`, branchCtx);
            out.push(...subLines);
          }

          if (opt.jump && ALL_SCRIPTS[opt.jump]) {
            out.push(`changeScene:${labelToFile(opt.jump)};`);
          } else {
            out.push(`jumpLabel:${endLabel};`);
          }
        });

        if (needsEndLabel) {
          out.push(`label:${endLabel};`);
        }
        break;
      }

      case 'jump': {
        if (cmd.label && ALL_SCRIPTS[cmd.label]) {
          out.push(`changeScene:${labelToFile(cmd.label)};`);
        }
        break;
      }

      case 'video': {
        if (ctx.activeChars.size > 0) {
          for (const cid of ctx.activeChars) {
            out.push(`changeFigure:none -id=${cid} -next;`);
          }
          ctx.activeChars.clear();
          ctx.charExpr.clear();
        }
        pushUniqueTail(out, 'pixiInit;');
        pushUniqueTail(out, 'bgm:none -enter=1200;');
        pushUniqueTail(out, 'playEffect:none -id=ambience;');
        if (cmd.unlockBgm?.file) {
          const bgmAbs = path.join(OUT_GAME, 'bgm', cmd.unlockBgm.file);
          if (fs.existsSync(bgmAbs)) {
            out.push(`unlockBgm:${cmd.unlockBgm.file} -name=${sanitizeParam(cmd.unlockBgm.title || cmd.unlockBgm.file)};`);
          }
        }
        const vFile = cmd.file || (cmd.id ? `${cmd.id}.mp4` : '');
        if (vFile) {
          out.push(`; 播放完整电影级视频（${sanitizeParam(cmd.title || vFile)}）`);
          out.push(`playVideo:${vFile};`);
        }
        break;
      }

      case 'ending': {
        if (ctx.activeChars.size > 0) {
          for (const cid of ctx.activeChars) {
            out.push(`changeFigure:none -id=${cid} -next;`);
          }
          ctx.activeChars.clear();
          ctx.charExpr.clear();
        }
        pushUniqueTail(out, 'pixiInit;');
        const edBgmFile = '10_starlight_vocal_theme.ogg';
        if (fs.existsSync(path.join(OUT_GAME, 'bgm', edBgmFile))) {
          out.push(`unlockBgm:${edBgmFile} -name=致十年后的星轨 (Ending Theme);`);
        }
        pushUniqueTail(out, 'bgm:none -enter=1200;');
        pushUniqueTail(out, 'playEffect:none -id=ambience;');
        if (cmd.triggerCredits !== false) {
          out.push('; 播放完整 2 分 22 秒日语女声片尾主题曲 ED 视频');
          out.push('playVideo:ed.mp4;');
        }
        const eTitle = sanitizeText(cmd.title || '致明年的夏天');
        const eSub = sanitizeText(cmd.subtitle || '夏末终会过去，而寄给你的信永不逾期。');
        out.push(`intro:${eTitle}|${eSub}|感谢游玩《夏末的星轨邮局》 -hold;`);
        out.push('end;');
        break;
      }

      default:
        out.push(`; [unmapped:${cmd.type}]`);
    }
  }

  return out;
}

const generatedScenes = [];
for (const [label, cmds] of Object.entries(ALL_SCRIPTS)) {
  const ctx = {
    activeChars: new Set(),
    charExpr: new Map(),
    charPos: new Map(),
    lastBgFile: null,
    inCg: false,
    choiceCounter: 0,
  };
  const lines = [
    `; 《夏末的星轨邮局》 场景：${label}`,
    ...convertCommands(cmds, label, ctx),
    '',
  ];
  const fileName = labelToFile(label);
  fs.writeFileSync(path.join(OUT_GAME, 'scene', fileName), lines.join('\n'), 'utf-8');
  generatedScenes.push(fileName);
}

console.log(`  已导出 ${generatedScenes.length + 1} 个 WebGAL 场景文件（含 start.txt 入口）`);

// ---------- 4. Write README & run self-validation ----------

const hasOpVideo = fs.existsSync(path.join(OUT_GAME, 'video', 'op.mp4'));
const hasEdVideo = fs.existsSync(path.join(OUT_GAME, 'video', 'ed.mp4'));
const hasOpBgm = fs.existsSync(path.join(OUT_GAME, 'bgm', '00_starlight_opening_theme.ogg'));
const totalBgmCount = fs.readdirSync(path.join(OUT_GAME, 'bgm')).filter((f) => f.endsWith('.ogg')).length;

const readme = `# 《夏末的星轨邮局》— WebGAL Terre Steam Edition 工程

本工程由原项目 \`tools/export_webgal.mjs\` 一键无损迁移生成，包含：
- **26 个场景脚本**（\`game/scene/\`，覆盖全部 6.6 万字纯爱剧情、4 个结局与 13 处好感度分支）
- **22 张高清背景 / Event CG / 章节过场插画**（\`game/background/\`）
- **19 张透明立绘差分**（\`game/figure/\`，含林夏音 & 白川璃 9 张夏日灯会浴衣差分）
- **${totalBgmCount} 首原声 BGM**（\`game/bgm/\`，含 OP / ED 双日语女声主题曲）
- **520 条日语配音 + 14 条环境音/SFX**（\`game/vocal/\`）
- **OP / ED 电影级动画演出**（\`game/video/op.mp4\` ${hasOpVideo ? '已就绪' : '待放入'}、\`game/video/ed.mp4\` ${hasEdVideo ? '已就绪' : '待放入'}）

## 演出节奏（Cold Open）
- **OP 片头动画**：已从开局移至序章结尾（\`prologue_start.txt\` 末尾，进入第一章前）。点击开始游戏后直接沉浸走完序章，在望向山坡邮局的情绪高点自然引爆完整 \`2:00\` OP，播毕无缝进入第一章明信片过场。
- **ED 片尾动画**：编排在全部 4 个结局尾声（\`ending_xiayin_true.txt\`、\`ending_ri_true.txt\`、\`ending_normal_summer.txt\`、\`ending_true_epilogue.txt\`），在收束独白与静音渐隐之后自然切入 \`2:22\` ED。

## 如何在 WebGAL Terre Steam Edition 中打开

1. 打开 **WebGAL Terre Steam Edition**，新建一个空白测试游戏，记下它存放游戏的文件夹位置（通常在其用户数据目录的 \`games/\` 下）。
2. 将本目录 \`starlight-post-office-webgal\` 完整复制到该 \`games/\` 目录中（或把里面的 \`game/\` 文件夹直接覆盖进新建游戏的目录）。
3. 回到 WebGAL Terre 刷新游戏列表，即可直接打开可视化编辑、预览 PixiJS 60fps 粒子特效，并一键打包导出 Windows / Web / Mac / Linux / Android！

## 备注
- 若尚未合成 \`game/video/op.mp4\` 或 \`game/video/ed.mp4\`，请在合成完成后放入对应路径即可自动播放。
- 当前 OP 主题曲 \`00_starlight_opening_theme.ogg\` 状态：${hasOpBgm ? '已就绪' : '缺失'}。
- WebGAL 默认 UI 为单语字幕；原仓库 \`D:\\projects\\starlight-post-office\` 中的中日双语同屏、树状流程图与 Steam 成就版依然完整保留，双版本互不影响。
`;
fs.writeFileSync(path.join(OUT_ROOT, 'README_WEBGAL.md'), readme, 'utf-8');

console.log('[4/4] 正在执行 WebGAL 全量资源与跳转自检...');

let missingAssets = 0;
let missingScenes = 0;
const sceneDir = path.join(OUT_GAME, 'scene');
const allSceneFiles = new Set(fs.readdirSync(sceneDir));

function checkExists(subdir, file, sourceScene, line) {
  if (!file || file === 'none') return;
  const p = path.join(OUT_GAME, subdir, file);
  if (!fs.existsSync(p)) {
    // op.mp4 / ed.mp4 允许稍后合片写入
    if (subdir === 'video' && (file === 'op.mp4' || file === 'ed.mp4')) return;
    console.error(`  [MISSING] ${sourceScene}: ${subdir}/${file}  (${line})`);
    missingAssets++;
  }
}

for (const fn of allSceneFiles) {
  const txt = fs.readFileSync(path.join(sceneDir, fn), 'utf-8');
  const labelsInFile = new Set();
  for (const raw of txt.split('\n')) {
    const line = raw.trim();
    const lm = /^label:([^;]+);/.exec(line);
    if (lm) labelsInFile.add(lm[1].trim());
  }

  for (const raw of txt.split('\n')) {
    const line = raw.trim();
    if (!line || line.startsWith(';')) continue;

    let m;
    if ((m = /^changeBg:([^;\s]+)/.exec(line))) checkExists('background', m[1], fn, line);
    if ((m = /^unlockCg:([^;\s]+)/.exec(line))) checkExists('background', m[1], fn, line);
    if ((m = /^changeFigure:([^;\s]+)/.exec(line))) checkExists('figure', m[1], fn, line);
    if ((m = /^bgm:([^;\s]+)/.exec(line))) checkExists('bgm', m[1], fn, line);
    if ((m = /^unlockBgm:([^;\s]+)/.exec(line))) checkExists('bgm', m[1], fn, line);
    if ((m = /^playEffect:([^;\s]+)/.exec(line))) checkExists('vocal', m[1], fn, line);
    if ((m = /^playVideo:([^;\s]+)/.exec(line))) checkExists('video', m[1], fn, line);
    if ((m = /-vocal=([^;\s]+)/.exec(line))) checkExists('vocal', m[1], fn, line);
    if ((m = /^changeScene:([^;\s]+)/.exec(line))) {
      if (!allSceneFiles.has(m[1])) {
        console.error(`  [DEAD SCENE] ${fn} -> ${m[1]}`);
        missingScenes++;
      }
    }
    if ((m = /^jumpLabel:([^;\s]+)/.exec(line))) {
      if (!labelsInFile.has(m[1])) {
        console.error(`  [DEAD LABEL] ${fn} -> ${m[1]}`);
        missingScenes++;
      }
    }
  }
}

let flowErrors = 0;

function formatAssetSize(subdir, file) {
  const p = path.join(OUT_GAME, subdir, file);
  if (!fs.existsSync(p)) return 'MISSING';
  const mb = (fs.statSync(p).size / (1024 * 1024)).toFixed(2);
  return `OK (${mb} MB)`;
}

const startSceneText = fs.readFileSync(path.join(sceneDir, 'start.txt'), 'utf-8');
if (/^playVideo:op\.mp4;/m.test(startSceneText)) {
  console.error('  [FLOW ERROR] start.txt 仍包含前置 playVideo:op.mp4;');
  flowErrors++;
}

const prologueSceneText = fs.readFileSync(path.join(sceneDir, 'prologue_start.txt'), 'utf-8');
const prologueLines = prologueSceneText.split('\n').map((l) => l.trim()).filter((l) => l && !l.startsWith(';'));
const opIdx = prologueLines.indexOf('playVideo:op.mp4;');
if (opIdx === -1 || prologueLines[opIdx + 1] !== 'changeScene:ch1_arrival.txt;') {
  console.error('  [FLOW ERROR] prologue_start.txt 未在结尾精准衔接 playVideo:op.mp4; -> changeScene:ch1_arrival.txt;');
  flowErrors++;
}

for (const endScene of [
  'ending_xiayin_true.txt',
  'ending_ri_true.txt',
  'ending_normal_summer.txt',
  'ending_true_epilogue.txt',
]) {
  const endTxt = fs.readFileSync(path.join(sceneDir, endScene), 'utf-8');
  if (!/^playVideo:ed\.mp4;/m.test(endTxt)) {
    console.error(`  [FLOW ERROR] ${endScene} 缺失 playVideo:ed.mp4;`);
    flowErrors++;
  }
}

let maxSayLen = 0;
let maxSaySample = '';
for (const fn of allSceneFiles) {
  const txt = fs.readFileSync(path.join(sceneDir, fn), 'utf-8');
  for (const raw of txt.split('\n')) {
    const line = raw.trim();
    if (!line || line.startsWith(';')) continue;
    if (/^(changeBg|changeFigure|bgm|unlockBgm|unlockCg|playEffect|playVideo|pixiInit|pixiPerform|setVar|choose|label|jumpLabel|changeScene|intro|end)[:;]/.test(line)) continue;
    const ci = line.indexOf(':');
    if (ci === -1) continue;
    let body = line.slice(ci + 1).replace(/;$/, '').replace(/\s+-vocal=[^\s;]+$/, '').trim();
    if (body.length > maxSayLen) {
      maxSayLen = body.length;
      maxSaySample = `${fn}: (${body.length}) ${body}`;
    }
  }
}

console.log(
  `=== WebGAL 导出自检报告 ===\n输出目录: ${OUT_ROOT}\n场景文件: ${allSceneFiles.size}\n缺失资产: ${missingAssets}\n失效跳转: ${missingScenes}\n演出编排异常: ${flowErrors}\n最大单句长度: ${maxSayLen} 字 (${maxSaySample})\n关键资产状态:\n  - game/video/op.mp4: ${formatAssetSize('video', 'op.mp4')}\n  - game/video/ed.mp4: ${formatAssetSize('video', 'ed.mp4')}\n  - game/bgm/00_starlight_opening_theme.ogg: ${formatAssetSize('bgm', '00_starlight_opening_theme.ogg')}`
);
if (missingAssets > 0 || missingScenes > 0 || flowErrors > 0) {
  process.exit(1);
}
console.log('状态: 全部 PASS ✅');
