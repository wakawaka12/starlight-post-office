import { writeFileSync } from 'node:fs';
import { resolve, dirname } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const __dirname = dirname(fileURLToPath(import.meta.url));
const dataDir = resolve(__dirname, '../game/js/data');
const outPath = resolve(__dirname, 'voices_manifest.json');

const scriptSpecs = [
  { file: 'script_prologue.js', exportName: 'SCRIPT_PROLOGUE' },
  { file: 'script_common.js', exportName: 'SCRIPT_COMMON' },
  { file: 'script_xiayin.js', exportName: 'SCRIPT_XIAYIN' },
  { file: 'script_ri.js', exportName: 'SCRIPT_RI' },
  { file: 'script_endings.js', exportName: 'SCRIPT_ENDINGS' },
];

const entries = [];
const seen = new Map();
const duplicates = [];

function walkCommands(node, context) {
  if (!node || typeof node !== 'object') return;
  if (Array.isArray(node)) {
    for (const item of node) walkCommands(item, context);
    return;
  }

  if (typeof node.voice === 'string' && node.voice.trim().length > 0) {
    const id = node.voice.trim();
    const record = {
      voice: id,
      who: node.who || 'unknown',
      jp: typeof node.jp === 'string' ? node.jp : '',
      zh: typeof node.text === 'string' ? node.text : '',
      source: context.file,
      label: context.label,
      expr: node.expr || null,
    };
    if (seen.has(id)) {
      duplicates.push({ id, first: seen.get(id), second: record });
    } else {
      seen.set(id, record);
      entries.push(record);
    }
  }

  // Recurse into any nested arrays/objects (e.g. choice.options[].lines)
  for (const [k, v] of Object.entries(node)) {
    if (k === 'voice' || k === 'who' || k === 'jp' || k === 'text') continue;
    if (v && typeof v === 'object') {
      walkCommands(v, context);
    }
  }
}

for (const { file, exportName } of scriptSpecs) {
  const modUrl = pathToFileURL(resolve(dataDir, file)).href;
  const mod = await import(modUrl);
  const scriptObj = mod[exportName];
  if (!scriptObj || typeof scriptObj !== 'object') {
    throw new Error(`Missing export ${exportName} in ${file}`);
  }
  for (const [label, cmdList] of Object.entries(scriptObj)) {
    walkCommands(cmdList, { file, label });
  }
}

// Import manifest.js to grab exact character profile sample lines
const manifestMod = await import(pathToFileURL(resolve(dataDir, 'manifest.js')).href);
const chars = manifestMod.CHARACTERS || {};

const sampleFallbacks = [
  {
    key: 'xiayin',
    voice: 'vo_sample_xiayin',
    who: 'xiayin',
    jp: 'おかえり、晴！……ずっと、待ってたんだからね。',
    zh: '欢迎回来，晴！……我啊，一直都在等着你哦。',
  },
  {
    key: 'ri',
    voice: 'vo_sample_ri',
    who: 'ri',
    jp: '……今夜、ペルセウス座が綺麗に見えそうです。',
    zh: '……今晚的英仙座，好像会格外清晰呢。',
  },
];

for (const fb of sampleFallbacks) {
  const ch = chars[fb.key];
  const voice = ch?.sampleVoice || fb.voice;
  const jp = ch?.sampleQuote || fb.jp;
  const zh = ch?.sampleQuoteZh || fb.zh;
  const record = {
    voice,
    who: fb.who,
    jp,
    zh,
    source: 'manifest.js',
    label: 'character_profile_sample',
    expr: 'happy',
  };
  if (seen.has(voice)) {
    duplicates.push({ id: voice, first: seen.get(voice), second: record });
  } else {
    seen.set(voice, record);
    entries.push(record);
  }
}

// Validate
const emptyJp = entries.filter((e) => !e.jp || !e.jp.trim());
const byWho = {};
const bySource = {};
for (const e of entries) {
  byWho[e.who] = (byWho[e.who] || 0) + 1;
  bySource[e.source] = (bySource[e.source] || 0) + 1;
}

if (duplicates.length > 0) {
  console.error('DUPLICATE VOICE IDS FOUND:', JSON.stringify(duplicates, null, 2));
  process.exit(1);
}

writeFileSync(outPath, JSON.stringify(entries, null, 2), 'utf8');

console.log(`Extracted ${entries.length} unique voice entries -> ${outPath}`);
console.log('By character:', byWho);
console.log('By source:', bySource);
console.log('Duplicates:', duplicates.length);
console.log('Empty jp:', emptyJp.length);
if (emptyJp.length > 0) {
  console.log('Entries with empty jp:', emptyJp.map((e) => ({ voice: e.voice, who: e.who, zh: e.zh })));
}
