/**
 * Persistent Local Storage & Electron/Steam Bridge Sync
 * Handles 18 Save Slots + Auto/Quick Save + Meta Unlockables + Settings + JSON Export/Import.
 */

import { GAME_META } from './data/manifest.js';
import { createDefaultMeta, createDefaultSettings } from './state.js';

const KEYS = {
  META: 'spo_meta_v1',
  SETTINGS: 'spo_settings_v1',
  SAVES: 'spo_saves_v1',
};

function safeReadJSON(key, fallback) {
  try {
    const raw = window.localStorage.getItem(key);
    if (!raw) return fallback;
    const parsed = JSON.parse(raw);
    return parsed && typeof parsed === 'object' ? parsed : fallback;
  } catch (err) {
    console.debug('[Storage] Failed reading key:', key, err);
    return fallback;
  }
}

function safeWriteJSON(key, value) {
  try {
    window.localStorage.setItem(key, JSON.stringify(value));
    return true;
  } catch (err) {
    console.debug('[Storage] Failed writing key:', key, err);
    // Quota fallback: if saving screenshots fills quota, caller handles stripping thumbnails
    return false;
  }
}

export class GameStorage {
  constructor() {
    this.meta = { ...createDefaultMeta(), ...safeReadJSON(KEYS.META, {}) };
    this.settings = { ...createDefaultSettings(), ...safeReadJSON(KEYS.SETTINGS, {}) };
    this.saves = this._normalizeSaves(safeReadJSON(KEYS.SAVES, null));
    this.readLineSet = new Set(this.meta.readLines || []);
    this._readDirty = false;
  }

  _normalizeSaves(raw) {
    const empty = {
      slots: Array.from({ length: GAME_META.saveSlots }, () => null),
      auto: null,
      quick: null,
    };
    if (!raw || typeof raw !== 'object') return empty;
    if (Array.isArray(raw.slots)) {
      for (let i = 0; i < GAME_META.saveSlots; i++) {
        empty.slots[i] = raw.slots[i] || null;
      }
    }
    empty.auto = raw.auto || null;
    empty.quick = raw.quick || null;
    return empty;
  }

  async syncFromDesktopBridge() {
    const bridge = window.steamBridge;
    if (!bridge || typeof bridge.loadBackup !== 'function') return;
    try {
      const desktopData = await bridge.loadBackup();
      if (desktopData && desktopData.meta) {
        this.mergeMeta(desktopData.meta);
      }
    } catch (err) {
      console.debug('[Storage] Desktop bridge sync skipped:', err);
    }
  }

  _pushMetaToBridge() {
    const bridge = window.steamBridge;
    if (bridge && typeof bridge.saveMeta === 'function') {
      try {
        bridge.saveMeta(this.meta);
      } catch {
        // Ignore IPC errors
      }
    }
  }

  saveMeta() {
    if (this._readDirty) {
      // Cap read line set to keep localStorage well within limits while preserving hours of script
      const arr = Array.from(this.readLineSet);
      this.meta.readLines = arr.length > 15000 ? arr.slice(-15000) : arr;
      this._readDirty = false;
    }
    safeWriteJSON(KEYS.META, this.meta);
    this._pushMetaToBridge();
  }

  saveSettings() {
    safeWriteJSON(KEYS.SETTINGS, this.settings);
  }

  updateSetting(key, value) {
    this.settings[key] = value;
    this.saveSettings();
    return this.settings;
  }

  _commitSaves() {
    if (safeWriteJSON(KEYS.SAVES, this.saves)) return true;
    // Storage quota recovery: strip oldest slot thumbnail(s) beyond current write
    for (let i = this.saves.slots.length - 1; i >= 0; i--) {
      if (this.saves.slots[i]?.thumbnail) {
        this.saves.slots[i].thumbnail = null;
        if (safeWriteJSON(KEYS.SAVES, this.saves)) return true;
      }
    }
    return false;
  }

  writeSave(kind, slotIndex, record) {
    if (kind === 'auto') {
      this.saves.auto = record;
    } else if (kind === 'quick') {
      this.saves.quick = record;
    } else {
      const idx = Number(slotIndex);
      if (idx < 0 || idx >= GAME_META.saveSlots) return false;
      this.saves.slots[idx] = record;
    }
    return this._commitSaves();
  }

  readSave(kind, slotIndex) {
    if (kind === 'auto') return this.saves.auto;
    if (kind === 'quick') return this.saves.quick;
    const idx = Number(slotIndex);
    return this.saves.slots[idx] || null;
  }

  deleteSlot(slotIndex) {
    const idx = Number(slotIndex);
    if (idx < 0 || idx >= GAME_META.saveSlots) return false;
    this.saves.slots[idx] = null;
    return this._commitSaves();
  }

  hasAnyContinueSave() {
    return Boolean(this.saves.auto || this.saves.quick || this.saves.slots.some(Boolean));
  }

  getLatestSave() {
    const candidates = [
      this.saves.auto ? { kind: 'auto', slot: -1, data: this.saves.auto } : null,
      this.saves.quick ? { kind: 'quick', slot: -1, data: this.saves.quick } : null,
      ...this.saves.slots.map((s, i) => (s ? { kind: 'slot', slot: i, data: s } : null)),
    ].filter(Boolean);
    if (!candidates.length) return null;
    candidates.sort((a, b) => (b.data.timestamp || 0) - (a.data.timestamp || 0));
    return candidates[0];
  }

  // ---- Meta Progression Helpers ----

  unlockCG(cgId) {
    if (!cgId) return false;
    if (!this.meta.unlockedCGs.includes(cgId)) {
      this.meta.unlockedCGs.push(cgId);
      this.saveMeta();
      return true;
    }
    return false;
  }

  isCGUnlocked(cgId) {
    return this.meta.unlockedCGs.includes(cgId);
  }

  unlockAchievement(achId) {
    if (!achId) return false;
    if (!this.meta.unlockedAchievements.includes(achId)) {
      this.meta.unlockedAchievements.push(achId);
      this.saveMeta();
      return true;
    }
    return false;
  }

  isAchievementUnlocked(achId) {
    return this.meta.unlockedAchievements.includes(achId);
  }

  unlockEnding(endingId) {
    if (!endingId) return false;
    const isNew = !this.meta.unlockedEndings.includes(endingId);
    if (isNew) this.meta.unlockedEndings.push(endingId);
    this.meta.totalClears = (this.meta.totalClears || 0) + 1;
    this.saveMeta();
    return isNew;
  }

  isEndingUnlocked(endingId) {
    return this.meta.unlockedEndings.includes(endingId);
  }

  isSecretEpilogueUnlocked() {
    return (
      this.isEndingUnlocked('end_xiayin_true') &&
      this.isEndingUnlocked('end_ri_true')
    );
  }

  markChapterVisited(label) {
    if (!label) return;
    if (!this.meta.visitedChapters.includes(label)) {
      this.meta.visitedChapters.push(label);
      this.saveMeta();
    }
  }

  isChapterUnlocked(chapter) {
    if (!chapter) return false;
    if (chapter.id === 'start') return true;
    if (this.settings.unlockAllChapters) return true;
    if (chapter.requiresBothHeroines) {
      return this.isSecretEpilogueUnlocked() || this.meta.visitedChapters.includes(chapter.label);
    }
    return this.meta.visitedChapters.includes(chapter.label);
  }

  markBGMHeard(bgmId) {
    if (!bgmId) return;
    if (!this.meta.heardBGM.includes(bgmId)) {
      this.meta.heardBGM.push(bgmId);
      this.saveMeta();
    }
  }

  markLineRead(key) {
    if (!key || this.readLineSet.has(key)) return;
    this.readLineSet.add(key);
    this._readDirty = true;
    // Periodically flush
    if (this.readLineSet.size % 25 === 0) {
      this.saveMeta();
    }
  }

  isLineRead(key) {
    return this.readLineSet.has(key);
  }

  mergeMeta(other) {
    if (!other || typeof other !== 'object') return;
    const mergeUnique = (a, b) => Array.from(new Set([...(a || []), ...(b || [])]));
    this.meta.unlockedCGs = mergeUnique(this.meta.unlockedCGs, other.unlockedCGs);
    this.meta.unlockedAchievements = mergeUnique(
      this.meta.unlockedAchievements,
      other.unlockedAchievements
    );
    this.meta.unlockedEndings = mergeUnique(this.meta.unlockedEndings, other.unlockedEndings);
    this.meta.visitedChapters = mergeUnique(
      ['start', ...(this.meta.visitedChapters || [])],
      other.visitedChapters
    );
    this.meta.heardBGM = mergeUnique(this.meta.heardBGM, other.heardBGM);
    for (const key of other.readLines || []) {
      this.readLineSet.add(key);
    }
    this._readDirty = true;
    this.saveMeta();
  }

  resetReadData() {
    this.readLineSet.clear();
    this.meta.readLines = [];
    this._readDirty = false;
    this.saveMeta();
  }

  resetAllData() {
    this.meta = createDefaultMeta();
    this.readLineSet.clear();
    this._readDirty = false;
    this.saves = this._normalizeSaves(null);
    safeWriteJSON(KEYS.META, this.meta);
    safeWriteJSON(KEYS.SAVES, this.saves);
    this._pushMetaToBridge();
  }

  exportBackupJSON() {
    this.saveMeta();
    return JSON.stringify(
      {
        app: GAME_META.title,
        version: GAME_META.version,
        exportedAt: new Date().toISOString(),
        meta: this.meta,
        settings: this.settings,
        saves: this.saves,
      },
      null,
      2
    );
  }

  importBackupJSON(jsonString) {
    const data = JSON.parse(jsonString);
    if (!data || typeof data !== 'object' || (!data.saves && !data.meta)) {
      throw new Error('无效的存档备份文件格式');
    }
    if (data.meta) this.mergeMeta(data.meta);
    if (data.settings && typeof data.settings === 'object') {
      this.settings = { ...createDefaultSettings(), ...this.settings, ...data.settings };
      this.saveSettings();
    }
    if (data.saves && typeof data.saves === 'object') {
      this.saves = this._normalizeSaves(data.saves);
      this._commitSaves();
    }
    return true;
  }
}
