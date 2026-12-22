/**
 * Achievement Manager & Steamworks Bridge Emitter
 * Coordinates 12 Steam achievements, CG Collector auto-check, and toast queue.
 */

import { ACHIEVEMENTS, EVENT_CGS, getAchievement } from './data/manifest.js';

export class AchievementManager {
  constructor(storage, audio, uiCallbacks = {}) {
    this.storage = storage;
    this.audio = audio;
    this.onToast = uiCallbacks.onToast || (() => {});
    this.onChanged = uiCallbacks.onChanged || (() => {});
    this.toastQueue = [];
    this.isShowingToast = false;
  }

  unlock(id) {
    const def = getAchievement(id);
    if (!def) {
      console.debug('[Achievements] Unknown achievement id:', id);
      return false;
    }
    const newlyUnlocked = this.storage.unlockAchievement(id);
    if (newlyUnlocked) {
      // Sync to Electron Steamworks bridge if available
      try {
        window.steamBridge?.unlockAchievement?.(id);
      } catch {
        // Ignore bridge errors in browser mode
      }
      this.audio?.playSFX?.('sfx_achievement');
      this.toastQueue.push(def);
      this._drainQueue();
      this.onChanged();
    }
    return newlyUnlocked;
  }

  checkCGCollector() {
    const allUnlocked = EVENT_CGS.every((cg) => this.storage.isCGUnlocked(cg.id));
    if (allUnlocked) {
      this.unlock('ach_collector');
    }
  }

  getProgress() {
    const unlocked = ACHIEVEMENTS.filter((a) => this.storage.isAchievementUnlocked(a.id)).length;
    return {
      unlocked,
      total: ACHIEVEMENTS.length,
      ratio: ACHIEVEMENTS.length ? unlocked / ACHIEVEMENTS.length : 0,
    };
  }

  _drainQueue() {
    if (this.isShowingToast || this.toastQueue.length === 0) return;
    this.isShowingToast = true;
    const def = this.toastQueue.shift();
    this.onToast(def, () => {
      this.isShowingToast = false;
      setTimeout(() => this._drainQueue(), 240);
    });
  }
}
