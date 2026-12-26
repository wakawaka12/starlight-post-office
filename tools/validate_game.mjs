#!/usr/bin/env node
/**
 * Comprehensive Automated QA Validator for 《夏末的星轨邮局》
 */
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const GAME = path.join(ROOT, 'game');
const errors = [];
const warnings = [];
const err = (msg) => errors.push(msg);
const warn = (msg) => warnings.push(msg);

async function loadMod(rel) {
  return import(pathToFileURL(path.join(GAME, rel)).href);
}

const manifest = await loadMod('js/data/manifest.js');
const { SCRIPT_PROLOGUE } = await loadMod('js/data/script_prologue.js');
const { SCRIPT_COMMON } = await loadMod('js/data/script_common.js');
const { SCRIPT_XIAYIN } = await loadMod('js/data/script_xiayin.js');
const { SCRIPT_RI } = await loadMod('js/data/script_ri.js');
const { SCRIPT_ENDINGS } = await loadMod('js/data/script_endings.js');

const allScripts = {
  script_prologue: SCRIPT_PROLOGUE,
  script_common: SCRIPT_COMMON,
  script_xiayin: SCRIPT_XIAYIN,
  script_ri: SCRIPT_RI,
  script_endings: SCRIPT_ENDINGS,
};

const flat = {};
const labelSource = {};
for (const [fname, obj] of Object.entries(allScripts)) {
  for (const [lbl, cmds] of Object.entries(obj)) {
    if (flat[lbl]) err(`Duplicate label: ${lbl}`);
    flat[lbl] = cmds;
    labelSource[lbl] = fname;
  }
}

function checkFile(rel, minBytes = 100) {
  const full = path.join(ROOT, rel);
  if (!fs.existsSync(full)) { err(`Missing file: ${rel}`); return 0; }
  const size = fs.statSync(full).size;
  if (size < minBytes) { err(`Tiny/empty file (${size}B): ${rel}`); }
  return size;
}

// 1. Validate core engine JS syntax / presence
for (const rel of [
  'game/index.html', 'game/css/tokens.css', 'game/css/engine.css', 'game/css/menus.css',
  'game/js/main.js', 'game/js/state.js', 'game/js/storage.js', 'game/js/audio.js',
  'game/js/effects.js', 'game/js/engine.js', 'game/js/ui.js', 'game/js/achievements.js',
]) checkFile(rel, 200);

// 2. Validate Steam/Desktop JSON
const pkg = JSON.parse(fs.readFileSync(path.join(ROOT, 'desktop/package.json'), 'utf8'));
const achSchema = JSON.parse(fs.readFileSync(path.join(ROOT, 'desktop/steam/achievements_schema.json'), 'utf8'));
const achList = Array.isArray(manifest.ACHIEVEMENTS) ? manifest.ACHIEVEMENTS : Object.values(manifest.ACHIEVEMENTS || {});
const manifestAchIds = new Set(achList.map((a) => a.id));
const schemaList = Array.isArray(achSchema) ? achSchema : (achSchema.achievements || []);
const schemaIds = new Set(schemaList.map((a) => a.api_name || a.id || a.name));
if (manifestAchIds.size !== 12) err(`Expected 12 manifest achievements, got ${manifestAchIds.size}`);
for (const id of manifestAchIds) {
  if (!schemaIds.has(id)) err(`Achievement missing in Steam schema: ${id}`);
}
if (!pkg.name || !pkg.main) err('desktop/package.json missing name or main');

// 3. Validate art & audio assets on disk
for (const id of ['xiayin', 'ri']) {
  const exprs = id === 'ri'
    ? ['normal', 'happy', 'shy', 'surprised', 'sad', 'yukata_normal', 'yukata_happy', 'yukata_shy', 'yukata_surprised', 'yukata_sad']
    : ['normal', 'happy', 'shy', 'surprised', 'sad', 'yukata_normal', 'yukata_happy', 'yukata_shy', 'yukata_surprised'];
  for (const ex of exprs) {
    checkFile(`game/assets/sprites/${id}_${ex}.png`, 50_000);
  }
}
for (const id of Object.keys(manifest.BACKGROUNDS || {})) {
  checkFile(`game/assets/bg/${id}.jpg`, 40_000);
}
checkFile('game/assets/cg/key_visual_title.jpg', 40_000);
const eventCgList = Array.isArray(manifest.EVENT_CGS) ? manifest.EVENT_CGS : Object.values(manifest.EVENT_CGS || {});
const eventCgMap = new Map(eventCgList.map((c) => [c.id, c]));
const eventCgs = [...eventCgMap.keys()];
for (const id of eventCgs) {
  checkFile(`game/assets/cg/${id}.jpg`, 40_000);
}
for (const cap of ['header_460x215.png', 'main_capsule_616x353.png', 'library_600x900.png', 'hero_1920x620.png']) {
  checkFile(`desktop/steam/capsules/${cap}`, 15_000);
}
// Validate optional animated WebM / MP4 loops declared in manifest
const videoEntries = [
  manifest.KEY_VISUAL,
  ...Object.values(manifest.BACKGROUNDS || {}),
  ...eventCgList,
].filter((e) => e && (e.videoMp4Src || e.videoSrc));
for (const entry of videoEntries) {
  if (entry.videoMp4Src) checkFile(`game/${entry.videoMp4Src}`, 50_000);
  if (entry.videoSrc) checkFile(`game/${entry.videoSrc}`, 50_000);
}
// Validate chapter eyecatch illustrations declared in manifest
for (const entry of Object.values(manifest.CHAPTER_EYECATCHES || {})) {
  if (entry && entry.src) {
    checkFile(`game/${entry.src}`, 20_000);
  }
}

const bgmList = Array.isArray(manifest.BGM_TRACKS) ? manifest.BGM_TRACKS : Object.values(manifest.BGM_TRACKS || {});
const bgmMap = Object.fromEntries(bgmList.map((t) => [t.id, t]));
for (const [id, info] of Object.entries(bgmMap)) {
  const f = typeof info === 'string' ? info : (info.file || `${id}.ogg`);
  const rel = f.includes('/') ? `game/${f}` : `game/assets/audio/bgm/${f}`;
  checkFile(rel, 200_000);
}
for (const [id, info] of Object.entries(manifest.AMBIENCE_TRACKS || {})) {
  const f = typeof info === 'string' ? info : (info.file || `${id}.ogg`);
  const rel = f.includes('/') ? `game/${f}` : `game/assets/audio/ambience/${f}`;
  checkFile(rel, 50_000);
}
for (const [id, info] of Object.entries(manifest.SFX_TRACKS || {})) {
  const f = typeof info === 'string' ? info : (info.file || `${id}.ogg`);
  const rel = f.includes('/') ? `game/${f}` : `game/assets/audio/sfx/${f}`;
  checkFile(rel, 2_000);
}
// Sample voices
checkFile('game/assets/audio/voice/vo_sample_xiayin.ogg', 2_000);
checkFile('game/assets/audio/voice/vo_sample_ri.ogg', 2_000);

// 4. Walk all scripts: stats, voice coverage, BGM coverage, NTR scan, DSL validity
const VALID_TYPES = new Set([
  'chapter', 'bg', 'cg', 'cg_clear', 'char', 'char_hide', 'bgm', 'ambience', 'sfx',
  'particles', 'fx', 'say', 'choice', 'set', 'affection', 'achievement', 'jump', 'ending',
  'video',
]);
const NTR_TERMS = ['ntr', '绿帽', '出轨', '背叛感情', '偷情', '戴绿', '寝取', '夺爱'];
const usedBgm = new Set();
const usedVoice = new Set();
const seenCg = new Set();
const seenAch = new Set();
const seenEnd = new Set();
const fileStats = {};
let totalHanzi = 0;
let totalChars = 0;
let totalSay = 0;
let totalVoiced = 0;
let ntrHits = 0;

function walkCmds(cmds, fname, lbl) {
  for (const cmd of cmds) {
    if (!VALID_TYPES.has(cmd.type)) err(`Invalid DSL type '${cmd.type}' in ${fname}:${lbl}`);
    if (cmd.type === 'bgm' && cmd.id) {
      usedBgm.add(cmd.id);
      if (!bgmMap[cmd.id]) err(`Unknown BGM '${cmd.id}' in ${lbl}`);
    }
    if (cmd.type === 'cg') {
      seenCg.add(cmd.id);
      if (!eventCgMap.has(cmd.id)) err(`Unknown CG '${cmd.id}' in ${lbl}`);
    }
    if (cmd.type === 'bg' && !manifest.BACKGROUNDS?.[cmd.id]) {
      err(`Unknown BG '${cmd.id}' in ${lbl}`);
    }
    if (cmd.type === 'achievement') {
      seenAch.add(cmd.id);
      if (!manifestAchIds.has(cmd.id)) err(`Unknown achievement '${cmd.id}' in ${lbl}`);
    }
    if (cmd.type === 'ending') {
      seenEnd.add(cmd.id);
      if (cmd.triggerCredits !== false) {
        usedBgm.add('bgm_ending_vocal');
      }
    }
    if (cmd.type === 'jump' && !flat[cmd.label]) {
      err(`Broken jump target '${cmd.label}' in ${lbl}`);
    }
    if (cmd.type === 'say') {
      totalSay++;
      const t = cmd.text || '';
      const h = (t.match(/[\u4e00-\u9fff]/g) || []).length;
      const c = t.replace(/\s+/g, '').length;
      totalHanzi += h;
      totalChars += c;
      fileStats[fname].hanzi += h;
      fileStats[fname].chars += c;
      fileStats[fname].say += 1;
      const low = t.toLowerCase();
      for (const kw of NTR_TERMS) {
        if (low.includes(kw)) { ntrHits++; warn(`Potential NTR keyword '${kw}' in ${lbl}: ${t.slice(0, 40)}`); }
      }
      if (cmd.who === 'xiayin' || cmd.who === 'ri') {
        if (!cmd.voice || !cmd.jp) err(`Missing voice/jp for ${cmd.who} in ${lbl}: ${t.slice(0, 30)}`);
        if (cmd.voice) {
          if (usedVoice.has(cmd.voice)) err(`Duplicate voice ID '${cmd.voice}'`);
          usedVoice.add(cmd.voice);
          totalVoiced++;
          fileStats[fname].voiced += 1;
          checkFile(`game/assets/audio/voice/${cmd.voice}.ogg`, 1_500);
        }
      }
    }
    if (cmd.type === 'choice') {
      for (const opt of cmd.options || []) {
        if (opt.lines) walkCmds(opt.lines, fname, lbl);
        if (opt.jump && !flat[opt.jump]) err(`Broken choice jump '${opt.jump}' in ${lbl}`);
      }
    }
  }
}

for (const [fname, obj] of Object.entries(allScripts)) {
  fileStats[fname] = { hanzi: 0, chars: 0, say: 0, voiced: 0 };
  for (const [lbl, cmds] of Object.entries(obj)) {
    walkCmds(cmds, fname, lbl);
  }
}

// 5. BFS Reachability from start + secret_epilogue_start
const visited = new Set();
const reachableCg = new Set();
const reachableAch = new Set();
const reachableEnd = new Set();
const queue = ['start', 'secret_epilogue_start'];
while (queue.length) {
  const lbl = queue.shift();
  if (!lbl || visited.has(lbl) || !flat[lbl]) continue;
  visited.add(lbl);
  const scan = (cmds) => {
    for (const cmd of cmds) {
      if (cmd.type === 'cg') reachableCg.add(cmd.id);
      if (cmd.type === 'achievement') reachableAch.add(cmd.id);
      if (cmd.type === 'ending') reachableEnd.add(cmd.id);
      if (cmd.type === 'jump' && !visited.has(cmd.label)) queue.push(cmd.label);
      if (cmd.type === 'choice') {
        for (const opt of cmd.options || []) {
          if (opt.lines) scan(opt.lines);
          if (opt.jump && !visited.has(opt.jump)) queue.push(opt.jump);
        }
      }
    }
  };
  scan(flat[lbl]);
}

for (const id of Object.keys(bgmMap)) {
  if (!usedBgm.has(id)) err(`Unused BGM track in scripts: ${id}`);
}
for (const cg of eventCgs) {
  if (!reachableCg.has(cg)) err(`Unreachable Event CG: ${cg}`);
}
for (const e of ['end_xiayin_true', 'end_ri_true', 'end_normal', 'end_true_epilogue']) {
  if (!reachableEnd.has(e)) err(`Unreachable Ending: ${e}`);
}
for (const a of manifestAchIds) {
  if (a === 'ach_collector') continue; // auto-awarded by engine
  if (!reachableAch.has(a)) err(`Unreachable Achievement: ${a}`);
}

// 6. Length & Playtime Estimate
// Realistic voiced VN reading pace: ~330 Hanzi/min + voice pauses/choices/transitions
const estMinutes = totalHanzi / 330 + (totalVoiced * 3.8) / 60 + 18;
const estHours = estMinutes / 60;
if (totalHanzi < 50_000) err(`Pure Hanzi count ${totalHanzi} < 50,000 minimum!`);
if (estHours < 2.0) err(`Estimated playtime ${estHours.toFixed(2)}h < 2.0h minimum!`);

console.log('=== 《夏末的星轨邮局》 Automated QA Report ===');
console.log(`Labels total: ${Object.keys(flat).length} | Reachable: ${visited.size}`);
for (const [k, v] of Object.entries(fileStats)) {
  console.log(`  - ${k.padEnd(16)} ${String(v.hanzi).padStart(6)} Hanzi | ${String(v.chars).padStart(6)} chars | ${String(v.say).padStart(3)} say | ${String(v.voiced).padStart(3)} JP voices`);
}
console.log(`TOTAL: ${totalHanzi} pure Hanzi (${totalChars} non-ws chars) | ${totalSay} say beats | ${totalVoiced} script JP voices + 2 samples`);
console.log(`Estimated full voiced playtime: ${estMinutes.toFixed(1)} min (${estHours.toFixed(2)} hours)`);
console.log(`BGM used: ${usedBgm.size}/${Object.keys(bgmMap).length} | Event CGs reachable: ${reachableCg.size}/${eventCgs.length}`);
console.log(`Endings reachable: ${reachableEnd.size}/4 | Achievements reachable: ${reachableAch.size}/11 (+ ach_collector auto)`);
console.log(`NTR keyword hits: ${ntrHits}`);
console.log(`Warnings: ${warnings.length} | Errors: ${errors.length}`);
for (const w of warnings) console.warn('  WARN:', w);
for (const e of errors) console.error('  ERR :', e);
process.exit(errors.length ? 1 : 0);
