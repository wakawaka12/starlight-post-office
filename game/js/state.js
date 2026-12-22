/**
 * Runtime Game State Factory & Snapshot Serialization
 * Pure JS state model shared by engine, save/load, and UI layers.
 */

import { GAME_META } from './data/manifest.js';

export function createInitialRunState() {
  return {
    started: false,
    mode: 'title', // 'splash' | 'title' | 'game' | 'credits' | 'ending'
    label: 'start',
    index: 0,
    // Inline sub-script queue produced when a choice option provides `lines: [...]`
    inlineQueue: null,
    inlineIndex: 0,
    // Scene visual state
    chapter: {
      id: 'start',
      title: '重返潮见町',
      subtitle: '',
      date: '8月20日',
    },
    bg: {
      id: null,
      filter: null,
    },
    cg: null,
    chars: {}, // { xiayin: { id, expr, pos }, ri: { id, expr, pos } }
    bgm: null,
    ambience: null,
    particles: 'sunmotes',
    // Current displayed line (restored on Load)
    currentLine: null, // { who, name, text, jp, voice, expr }
    // Story variables
    affection: {
      xiayin: 0,
      ri: 0,
    },
    flags: {},
    // Recent conversation log (capped to GAME_META.backlogLimit)
    backlog: [],
    // Accumulated session play time in seconds
    playTimeSec: 0,
  };
}

export function cloneRunState(state) {
  return {
    started: !!state.started,
    mode: 'game',
    label: state.label,
    index: state.index,
    inlineQueue: state.inlineQueue ? JSON.parse(JSON.stringify(state.inlineQueue)) : null,
    inlineIndex: state.inlineIndex || 0,
    chapter: state.chapter ? { ...state.chapter } : null,
    bg: state.bg ? { ...state.bg } : { id: null, filter: null },
    cg: state.cg || null,
    chars: JSON.parse(JSON.stringify(state.chars || {})),
    bgm: state.bgm || null,
    ambience: state.ambience || null,
    particles: state.particles || 'none',
    currentLine: state.currentLine ? { ...state.currentLine } : null,
    affection: {
      xiayin: Number(state.affection?.xiayin || 0),
      ri: Number(state.affection?.ri || 0),
    },
    flags: JSON.parse(JSON.stringify(state.flags || {})),
    backlog: JSON.parse(JSON.stringify((state.backlog || []).slice(-GAME_META.backlogLimit))),
    playTimeSec: Math.round(state.playTimeSec || 0),
  };
}

export function createDefaultSettings() {
  return {
    masterVol: 0.85,
    bgmVol: 0.62,
    ambVol: 0.5,
    sfxVol: 0.78,
    voiceVol: 0.96,
    voiceXiayin: true,
    voiceRi: true,
    interruptVoice: true,
    showJpSubtitle: true,
    textSpeed: 42, // characters per second (15..120, 120 = instant)
    autoDelay: 1800, // ms after BOTH text & voice complete
    skipMode: 'read', // 'read' | 'all'
    unlockAllChapters: false,
  };
}

export function createDefaultMeta() {
  return {
    unlockedCGs: [],
    unlockedAchievements: [],
    unlockedEndings: [],
    visitedChapters: ['start'],
    readLines: [],
    heardBGM: ['bgm_title'],
    totalClears: 0,
  };
}

export function formatPlayTime(totalSeconds) {
  const sec = Math.max(0, Math.floor(totalSeconds || 0));
  const h = Math.floor(sec / 3600);
  const m = Math.floor((sec % 3600) / 60);
  const s = sec % 60;
  if (h > 0) {
    return `${h}小时${String(m).padStart(2, '0')}分`;
  }
  return `${m}分${String(s).padStart(2, '0')}秒`;
}

export function formatTimestamp(ts) {
  if (!ts) return '';
  const d = new Date(ts);
  const y = d.getFullYear();
  const mo = String(d.getMonth() + 1).padStart(2, '0');
  const day = String(d.getDate()).padStart(2, '0');
  const h = String(d.getHours()).padStart(2, '0');
  const mi = String(d.getMinutes()).padStart(2, '0');
  return `${y}/${mo}/${day} ${h}:${mi}`;
}
