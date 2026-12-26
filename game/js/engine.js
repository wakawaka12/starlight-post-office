/**
 * Starlight Post Office VN Engine Core
 * Executes all 18 contracted script DSL commands, typewriter pacing,
 * Auto/Skip state machines, live 16:9 Canvas thumbnail capture, and Save/Load.
 */

import {
  BACKGROUNDS,
  CHAPTERS,
  CUTSCENE_VIDEOS,
  ENDINGS,
  GAME_META,
  getBackground,
  getCharacter,
  getEventCG,
} from './data/manifest.js';
import { SCRIPT_PROLOGUE } from './data/script_prologue.js';
import { SCRIPT_COMMON } from './data/script_common.js';
import { SCRIPT_XIAYIN } from './data/script_xiayin.js';
import { SCRIPT_RI } from './data/script_ri.js';
import { SCRIPT_ENDINGS } from './data/script_endings.js';
import { cloneRunState, createInitialRunState } from './state.js';

const POSITION_MAP = {
  'far-left': 14,
  left: 26,
  'mid-left': 34,
  center: 50,
  'mid-right': 66,
  right: 74,
  'far-right': 86,
};

function resolveFilterCSS(filter) {
  if (!filter || filter === 'none') return 'none';
  const presets = {
    sepia: 'sepia(0.58) contrast(1.04) brightness(0.94)',
    sunset: 'sepia(0.24) saturate(1.22) brightness(0.96)',
    night: 'brightness(0.68) saturate(0.86) contrast(1.06)',
    rain: 'brightness(0.78) saturate(0.72) contrast(1.04)',
    dream: 'brightness(1.05) saturate(0.9) contrast(0.94) blur(1.5px)',
    blur: 'blur(3px) brightness(0.88)',
    flashback: 'sepia(0.42) brightness(0.96) contrast(0.96)',
    memory: 'sepia(0.46) brightness(0.95) contrast(0.96) saturate(0.86)',
  };
  return presets[filter] || String(filter);
}

function resolvePosPercent(pos) {
  if (typeof pos === 'number' && Number.isFinite(pos)) return pos;
  if (typeof pos === 'string') {
    if (POSITION_MAP[pos] !== undefined) return POSITION_MAP[pos];
    const parsed = parseFloat(pos);
    if (Number.isFinite(parsed)) return parsed;
  }
  return 50;
}

export class VNEngine {
  constructor({ storage, audio, particles, achievements, ui }) {
    this.storage = storage;
    this.audio = audio;
    this.particles = particles;
    this.achievements = achievements;
    this.ui = ui;

    // Merge all 5 narrative modules cleanly
    this.scripts = {
      ...(SCRIPT_PROLOGUE || {}),
      ...(SCRIPT_COMMON || {}),
      ...(SCRIPT_XIAYIN || {}),
      ...(SCRIPT_RI || {}),
      ...(SCRIPT_ENDINGS || {}),
    };

    this.state = createInitialRunState();
    this.isTyping = false;
    this.isWaitingInput = false;
    this.isChoiceActive = false;
    this.isChapterCardActive = false;
    this.isPausedByModal = false;
    this.hudHidden = false;

    this.autoMode = false;
    this.skipMode = false;
    this.ctrlHeldSkip = false;

    this.typeTimer = null;
    this.autoTimer = null;
    this.skipTimer = null;
    this.chapterPrepTimer = null;
    this.chapterExitTimer = null;
    this.chapterPrepDone = false;
    this.lineToken = 0;
    this.currentFullText = '';
    this.currentTypedLen = 0;
    this.currentLineReadKey = null;

    this.playClockTimer = null;
    this._startPlayClock();
  }

  _startPlayClock() {
    clearInterval(this.playClockTimer);
    this.playClockTimer = setInterval(() => {
      if (this.state.mode === 'game' && !this.isPausedByModal) {
        this.state.playTimeSec += 1;
      }
    }, 1000);
  }

  // ---- Lifecycle ----

  newGame(startLabel = 'start', options = {}) {
    this._clearTimers();
    this.autoMode = false;
    this.skipMode = false;
    this.isChoiceActive = false;
    this.isChapterCardActive = false;
    this.hudHidden = false;
    this.ui.syncToggleStates();
    this.ui.setHudHidden(false);
    this.ui.hideChoices();
    this.ui.hideChapterCard();
    this.ui.hideEndingAndCredits();

    this.state = createInitialRunState();
    this.state.started = true;
    this.state.mode = 'game';
    this.state.label = startLabel;
    this.state.index = 0;

    if (options.seedAffection) {
      this.state.affection.xiayin = Number(options.seedAffection.xiayin || 0);
      this.state.affection.ri = Number(options.seedAffection.ri || 0);
    }
    if (options.chapterMeta) {
      this.state.chapter = { ...options.chapterMeta };
      this.ui.setChapterPill(this.state.chapter);
    }

    this.storage.markChapterVisited(startLabel);
    this.ui.clearStage();
    this.ui.showScreen('game');
    this.audio.stopVoice();
    this.step();
  }

  jumpFromFlowchart(chapter) {
    if (!chapter) return;
    if (!this.storage.isChapterUnlocked(chapter)) return;
    this.newGame(chapter.label, {
      seedAffection: chapter.seedAffection || { xiayin: 0, ri: 0 },
      chapterMeta: {
        id: chapter.id,
        title: `${chapter.code} · ${chapter.title}`,
        subtitle: '',
        date: chapter.date || '',
      },
    });
  }

  continueLatest() {
    const latest = this.storage.getLatestSave();
    if (!latest) {
      this.newGame('start');
      return;
    }
    this.loadFromRecord(latest.data);
  }

  returnToTitle() {
    this._clearTimers();
    this.autoMode = false;
    this.skipMode = false;
    this.isChoiceActive = false;
    this.isChapterCardActive = false;
    this.hudHidden = false;
    this.audio.stopVoice();
    this.audio.stopAmbience(700);
    this.ui.hideChoices();
    this.ui.hideChapterCard();
    this.ui.hideEndingAndCredits();
    this.ui.setHudHidden(false);
    this.ui.syncToggleStates();
    this.state.mode = 'title';
    this.particles.setPreset('sunmotes');
    this.audio.playBGM('bgm_title', 900);
    this.ui.showScreen('title');
  }

  setModalPaused(paused) {
    this.isPausedByModal = Boolean(paused);
    if (paused) {
      clearTimeout(this.autoTimer);
      clearTimeout(this.skipTimer);
    } else if (this.state.mode === 'game') {
      if (this.isWaitingInput && !this.isChoiceActive) {
        if (this.autoMode) this._scheduleAutoAdvance(this.lineToken);
        if (this._isSkipping()) this._scheduleSkipAdvance(this.lineToken);
      }
    }
  }

  toggleHudHidden(force) {
    if (this.state.mode !== 'game' || this.isChoiceActive) return;
    this.hudHidden = force === undefined ? !this.hudHidden : Boolean(force);
    this.ui.setHudHidden(this.hudHidden);
    if (this.hudHidden) {
      clearTimeout(this.autoTimer);
    } else if (this.autoMode && this.isWaitingInput) {
      this._scheduleAutoAdvance(this.lineToken);
    }
  }

  toggleAuto() {
    this.autoMode = !this.autoMode;
    if (this.autoMode) {
      this.skipMode = false;
      if (this.state.mode === 'game' && this.isWaitingInput && !this.isTyping && !this.isChoiceActive) {
        this._scheduleAutoAdvance(this.lineToken);
      }
    } else {
      clearTimeout(this.autoTimer);
    }
    this.ui.syncToggleStates();
  }

  toggleSkip() {
    this.skipMode = !this.skipMode;
    if (this.skipMode) {
      this.autoMode = false;
      clearTimeout(this.autoTimer);
      if (this.state.mode === 'game') {
        this._driveSkipTick();
      }
    } else {
      clearTimeout(this.skipTimer);
    }
    this.ui.syncToggleStates();
  }

  setCtrlHeldSkip(held) {
    if (this.ctrlHeldSkip === held) return;
    this.ctrlHeldSkip = held;
    if (held && this.state.mode === 'game' && !this.isPausedByModal && !this.isChoiceActive) {
      this.autoMode = false;
      clearTimeout(this.autoTimer);
      this._driveSkipTick();
    } else {
      clearTimeout(this.skipTimer);
    }
    this.ui.syncToggleStates();
  }

  _isSkipping() {
    return (this.skipMode || this.ctrlHeldSkip) && !this.isChoiceActive && !this.isPausedByModal;
  }

  _canSkipCurrentLine(readKey) {
    if (this.storage.settings.skipMode === 'all') return true;
    return this.storage.isLineRead(readKey);
  }

  _driveSkipTick() {
    clearTimeout(this.skipTimer);
    if (!this._isSkipping() || this.state.mode !== 'game') return;
    if (this.isChapterCardActive) {
      this._prepareSceneBehindChapterCard();
      this.ui.hideChapterCard();
      this.isChapterCardActive = false;
      this.step();
      return;
    }
    if (this.isTyping) {
      if (this._canSkipCurrentLine(this.currentLineReadKey)) {
        this._finishTypewriterInstant();
        this._scheduleSkipAdvance(this.lineToken);
      } else {
        this._stopSkipDueToUnread();
      }
      return;
    }
    if (this.isWaitingInput) {
      if (this._canSkipCurrentLine(this.currentLineReadKey)) {
        this._scheduleSkipAdvance(this.lineToken);
      } else {
        this._stopSkipDueToUnread();
      }
    }
  }

  _stopSkipDueToUnread() {
    if (this.skipMode) {
      this.skipMode = false;
      this.ui.syncToggleStates();
      this.ui.showNotice('已到达未读剧情，快进自动停止');
    }
  }

  // ---- Save / Load & Live Thumbnail ----

  captureThumbnail() {
    try {
      const canvas = document.createElement('canvas');
      canvas.width = 320;
      canvas.height = 180;
      const ctx = canvas.getContext('2d');
      ctx.fillStyle = '#0E1626';
      ctx.fillRect(0, 0, canvas.width, canvas.height);

      const drawCover = (img) => {
        if (!img || !img.complete || !img.naturalWidth) return false;
        const iw = img.naturalWidth;
        const ih = img.naturalHeight;
        const scale = Math.max(canvas.width / iw, canvas.height / ih);
        const dw = iw * scale;
        const dh = ih * scale;
        ctx.drawImage(img, (canvas.width - dw) / 2, (canvas.height - dh) / 2, dw, dh);
        return true;
      };

      const cgImg = this.ui.getActiveCGImage();
      const bgImg = this.ui.getActiveBGImage();
      if (cgImg && cgImg.complete && cgImg.naturalWidth) {
        drawCover(cgImg);
      } else if (bgImg) {
        const filter = resolveFilterCSS(this.state.bg?.filter);
        if (filter !== 'none') ctx.filter = filter;
        drawCover(bgImg);
        ctx.filter = 'none';

        // Draw active standing sprites preserving horizontal position
        const spriteEntries = this.ui.getVisibleSpriteImages();
        for (const entry of spriteEntries) {
          const img = entry.img;
          if (!img || !img.complete || !img.naturalWidth) continue;
          const dh = canvas.height * 0.96;
          const dw = (img.naturalWidth / img.naturalHeight) * dh;
          const cx = (entry.posPct / 100) * canvas.width;
          ctx.drawImage(img, cx - dw / 2, canvas.height - dh + 6, dw, dh);
        }
      }

      // Subtle warm twilight bottom vignette
      const grad = ctx.createLinearGradient(0, canvas.height * 0.55, 0, canvas.height);
      grad.addColorStop(0, 'rgba(10, 16, 30, 0)');
      grad.addColorStop(1, 'rgba(10, 16, 30, 0.72)');
      ctx.fillStyle = grad;
      ctx.fillRect(0, 0, canvas.width, canvas.height);

      return canvas.toDataURL('image/jpeg', 0.65);
    } catch (err) {
      console.debug('[Engine] Thumbnail capture fallback:', err);
      return null;
    }
  }

  saveTo(kind = 'slot', slotIndex = 0, silent = false) {
    if (this.state.mode !== 'game') return false;
    const snap = cloneRunState(this.state);
    // Point index back at the currently displayed line if waiting on a say line
    const lineSnippet = this.state.currentLine?.text || '';
    const record = {
      timestamp: Date.now(),
      chapterTitle: this.state.chapter?.title || '夏末的星轨邮局',
      dateLabel: this.state.chapter?.date || '',
      speaker: this.state.currentLine?.name || '',
      snippet: lineSnippet.slice(0, 56),
      playTimeSec: Math.round(this.state.playTimeSec || 0),
      thumbnail: this.captureThumbnail(),
      state: snap,
    };
    const ok = this.storage.writeSave(kind, slotIndex, record);
    if (ok && !silent) {
      const label =
        kind === 'quick'
          ? '已快速存档'
          : kind === 'auto'
          ? '已自动存档'
          : `已保存至档案 ${String(slotIndex + 1).padStart(2, '0')}`;
      this.ui.showNotice(label);
    }
    return ok;
  }

  quickSave() {
    if (this.state.mode !== 'game') return;
    this.audio.playSFX('sfx_ui_click');
    this.saveTo('quick', -1, false);
  }

  quickLoad() {
    const rec = this.storage.readSave('quick', -1);
    if (!rec) {
      this.ui.showNotice('尚无快速存档');
      return;
    }
    this.audio.playSFX('sfx_ui_click');
    this.loadFromRecord(rec);
    this.ui.showNotice('已读取快速存档');
  }

  loadFrom(kind = 'slot', slotIndex = 0) {
    const rec = this.storage.readSave(kind, slotIndex);
    if (!rec) return false;
    this.loadFromRecord(rec);
    return true;
  }

  loadFromRecord(record) {
    if (!record || !record.state) return;
    this._clearTimers();
    this.autoMode = false;
    this.skipMode = false;
    this.isChoiceActive = false;
    this.isChapterCardActive = false;
    this.hudHidden = false;
    this.ui.hideChoices();
    this.ui.hideChapterCard();
    this.ui.hideEndingAndCredits();
    this.ui.setHudHidden(false);
    this.ui.syncToggleStates();

    this.state = cloneRunState(record.state);
    this.state.mode = 'game';
    this.ui.showScreen('game');
    this.ui.clearStage();

    // Restore visual scene
    if (this.state.chapter) {
      this.ui.setChapterPill(this.state.chapter);
    }
    if (this.state.bg?.id) {
      const bgDef = getBackground(this.state.bg.id);
      if (bgDef) {
        this.ui.setBackground(bgDef, {
          transition: 'cut',
          duration: 0,
          filter: resolveFilterCSS(this.state.bg.filter),
        });
      }
    }
    if (this.state.cg) {
      const cgDef = getEventCG(this.state.cg);
      if (cgDef) {
        this.ui.setSpritesVisible(false);
        this.ui.setCG(cgDef, { transition: 'cut', duration: 0 });
      }
    } else {
      this.ui.setSpritesVisible(true);
      for (const ch of Object.values(this.state.chars || {})) {
        const def = getCharacter(ch.id);
        const src = def.sprites?.[ch.expr] || def.sprites?.normal;
        if (src) {
          this.ui.showCharacter(ch.id, src, ch.expr, resolvePosPercent(ch.pos), 'none');
        }
      }
    }

    // Restore audio & particles
    this.particles.setPreset(this.state.particles || 'none');
    if (this.state.bgm) {
      this.audio.playBGM(this.state.bgm, 600);
    } else {
      this.audio.stopBGM(400);
    }
    if (this.state.ambience) {
      this.audio.playAmbience(this.state.ambience, 700);
    } else {
      this.audio.stopAmbience(400);
    }

    // Restore current displayed dialogue line instantaneously
    if (this.state.currentLine) {
      const line = this.state.currentLine;
      this.lineToken += 1;
      this.currentFullText = line.text || '';
      this.currentTypedLen = this.currentFullText.length;
      this.currentLineReadKey = `${this.state.label}:${Math.max(0, this.state.index - 1)}`;
      this.isTyping = false;
      this.isWaitingInput = true;
      this.ui.renderDialogue(line, this.currentFullText, {
        showJp: this.storage.settings.showJpSubtitle,
        finished: true,
      });
      this.ui.setActiveSpeaker(line.who || null);
      if (line.voice) {
        this.audio.lastVoice = {
          voiceId: line.voice,
          who: line.who || null,
          src: `assets/audio/voice/${line.voice}.ogg`,
        };
      }
    } else {
      this.step();
    }
  }

  // ---- Input Handling ----

  advance() {
    if (this.state.mode !== 'game' || this.isPausedByModal) return;
    if (this.hudHidden) {
      this.toggleHudHidden(false);
      return;
    }
    if (this.isChapterCardActive) {
      // 淡入保护期：避免连点对话框时瞬间误跳过章节过场插画
      if (performance.now() - (this.ui.chapterCardShownAt || 0) < 550) {
        return;
      }
      this._finishChapterCardTransition();
      return;
    }
    if (this.isChoiceActive) return;

    if (this.isTyping) {
      this._finishTypewriterInstant();
      return;
    }

    if (this.isWaitingInput) {
      this.isWaitingInput = false;
      clearTimeout(this.autoTimer);
      clearTimeout(this.skipTimer);
      if (this.storage.settings.interruptVoice) {
        this.audio.stopVoice();
      }
      this.ui.setWaitingIndicator(false);
      this.step();
    }
  }

  replayVoice() {
    if (this.state.mode !== 'game' || this.isPausedByModal) return;
    if (!this.state.currentLine?.voice) return;
    this.audio.playVoice(this.state.currentLine.voice, this.state.currentLine.who, {
      force: true,
    });
  }

  // ---- DSL Execution Engine (All 18 Command Types) ----

  _fetchNextCommand() {
    if (this.state.inlineQueue && this.state.inlineQueue.length > 0) {
      if (this.state.inlineIndex < this.state.inlineQueue.length) {
        const cmd = this.state.inlineQueue[this.state.inlineIndex];
        const readKey = `inline:${this.state.label}:${this.state.index}:${this.state.inlineIndex}`;
        this.state.inlineIndex += 1;
        return { cmd, readKey };
      }
      this.state.inlineQueue = null;
      this.state.inlineIndex = 0;
    }

    const list = this.scripts[this.state.label];
    if (!list || this.state.index >= list.length) {
      return null;
    }
    const readKey = `${this.state.label}:${this.state.index}`;
    const cmd = list[this.state.index];
    this.state.index += 1;
    return { cmd, readKey };
  }

  step() {
    if (this.state.mode !== 'game') return;
    let guard = 0;

    while (guard < 500) {
      guard += 1;
      const fetched = this._fetchNextCommand();
      if (!fetched) {
        // Script exhausted gracefully -> Normal summary fallback
        this._execEnding({
          id: 'end_normal',
          title: '致明年的夏天',
          subtitle: '旅程暂告一段落',
          triggerCredits: false,
        });
        return;
      }

      const { cmd, readKey } = fetched;
      if (!cmd || typeof cmd !== 'object' || !cmd.type) continue;

      const shouldYield = this._executeCommand(cmd, readKey);
      if (shouldYield) return;
    }
    console.warn('[Engine] Script execution step guard hit at label:', this.state.label);
  }

  _executeCommand(cmd, readKey) {
    switch (cmd.type) {
      case 'chapter': {
        const info = {
          id: cmd.id || this.state.label,
          title: cmd.title || '',
          subtitle: cmd.subtitle || '',
          date: cmd.date || '',
        };
        this.state.chapter = info;
        this.storage.markChapterVisited(this.state.label);
        if (cmd.id) this.storage.markChapterVisited(cmd.id);
        this.ui.setChapterPill(info);
        // Auto-save cleanly on chapter transitions
        this.saveTo('auto', -1, true);

        if (this._isSkipping()) {
          return false;
        }
        this.isChapterCardActive = true;
        this.chapterPrepDone = false;
        this.ui.showChapterCard(info, () => {
          this._finishChapterCardTransition();
        });
        // 等待全屏明信片插画完全淡入遮盖画面后，在幕后悄然切换新章节背景与音乐
        clearTimeout(this.chapterPrepTimer);
        this.chapterPrepTimer = setTimeout(() => {
          this._prepareSceneBehindChapterCard();
        }, 620);
        return true;
      }

      case 'bg': {
        const bgDef = getBackground(cmd.id);
        this.state.bg = { id: cmd.id, filter: cmd.filter || null };
        if (this.state.cg) {
          this.state.cg = null;
          this.ui.clearCG('fade', cmd.duration ?? 450);
          this.ui.setSpritesVisible(true);
        }
        if (bgDef) {
          this.ui.setBackground(bgDef, {
            transition: cmd.transition || 'fade',
            duration: cmd.duration ?? (this._isSkipping() ? 80 : 720),
            filter: resolveFilterCSS(cmd.filter),
          });
        } else {
          console.debug('[Engine] Unknown background:', cmd.id);
        }
        return false;
      }

      case 'cg': {
        const cgDef = getEventCG(cmd.id);
        this.state.cg = cmd.id;
        this.ui.setSpritesVisible(false);
        if (cgDef) {
          this.ui.setCG(cgDef, {
            transition: cmd.transition || 'fade',
            duration: cmd.duration ?? (this._isSkipping() ? 100 : 850),
          });
          const newlyUnlocked = this.storage.unlockCG(cmd.id);
          if (newlyUnlocked) {
            this.ui.showNotice(`✨ 已收录珍藏 CG：《${cgDef.title}》`);
          }
          this.achievements.checkCGCollector();
        } else {
          console.debug('[Engine] Unknown CG:', cmd.id);
        }
        return false;
      }

      case 'cg_clear': {
        this.state.cg = null;
        this.ui.clearCG(cmd.transition || 'fade', cmd.duration ?? (this._isSkipping() ? 80 : 650));
        this.ui.setSpritesVisible(true);
        return false;
      }

      case 'char': {
        const def = getCharacter(cmd.id);
        const expr = cmd.expr || 'normal';
        const prev = this.state.chars[cmd.id];
        const posPct =
          cmd.pos !== undefined
            ? resolvePosPercent(cmd.pos)
            : prev?.pos !== undefined
            ? prev.pos
            : 50;
        const src = def.sprites?.[expr] || def.sprites?.normal;
        if (!src) {
          console.debug('[Engine] Missing sprite for:', cmd.id, expr);
          return false;
        }
        this.state.chars[cmd.id] = { id: cmd.id, expr, pos: posPct };
        this.ui.showCharacter(cmd.id, src, expr, posPct, this._isSkipping() ? 'none' : cmd.anim || 'fade');
        return false;
      }

      case 'char_hide': {
        const anim = this._isSkipping() ? 'none' : cmd.anim || 'fade';
        if (!cmd.id || cmd.id === 'all') {
          this.state.chars = {};
          this.ui.hideAllCharacters(anim);
        } else {
          delete this.state.chars[cmd.id];
          this.ui.hideCharacter(cmd.id, anim);
        }
        return false;
      }

      case 'bgm': {
        this.state.bgm = cmd.id || null;
        if (cmd.id) {
          this.audio.playBGM(cmd.id, cmd.fade ?? 900);
        } else {
          this.audio.stopBGM(cmd.fade ?? 700);
        }
        return false;
      }

      case 'ambience': {
        this.state.ambience = cmd.id || null;
        if (cmd.id) {
          this.audio.playAmbience(cmd.id, cmd.fade ?? 1000);
        } else {
          this.audio.stopAmbience(cmd.fade ?? 700);
        }
        return false;
      }

      case 'sfx': {
        if (!this._isSkipping()) {
          this.audio.playSFX(cmd.id);
        }
        return false;
      }

      case 'particles': {
        this.state.particles = cmd.preset || 'none';
        this.particles.setPreset(this.state.particles);
        return false;
      }

      case 'fx': {
        if (!this._isSkipping()) {
          this.ui.triggerFX(cmd.name, cmd.duration);
        }
        return false;
      }

      case 'say': {
        this._execSay(cmd, readKey);
        return true;
      }

      case 'choice': {
        this._execChoice(cmd);
        return true;
      }

      case 'set': {
        if (cmd.flag) {
          this.state.flags[cmd.flag] = cmd.value === undefined ? true : cmd.value;
        }
        return false;
      }

      case 'affection': {
        this._applyAffection(cmd.who, cmd.delta);
        return false;
      }

      case 'achievement': {
        this.achievements.unlock(cmd.id);
        return false;
      }

      case 'jump': {
        if (cmd.label && this.scripts[cmd.label]) {
          this.state.label = cmd.label;
          this.state.index = 0;
          this.state.inlineQueue = null;
          this.state.inlineIndex = 0;
          this.storage.markChapterVisited(cmd.label);
        } else {
          console.warn('[Engine] Jump target not found:', cmd.label);
        }
        return false;
      }

      case 'ending': {
        this._execEnding(cmd);
        return true;
      }

      case 'video': {
        // 清理残留立绘，避免影片衔接时闪烁；网页端未启用大体积过场视频时静默顺滑跳过
        if (Object.keys(this.state.chars || {}).length > 0) {
          this.state.chars = {};
          this.ui.hideAllCharacters(this._isSkipping() ? 'none' : 'fade');
        }
        const videoDef = cmd.id ? CUTSCENE_VIDEOS[cmd.id] : null;
        if (this._isSkipping() || !videoDef?.enabledInWeb) {
          return false;
        }
        return false;
      }

      default:
        console.debug('[Engine] Unknown DSL command type:', cmd.type);
        return false;
    }
  }

  _execSay(cmd, readKey) {
    const who = cmd.who || null;
    const chDef = who ? getCharacter(who) : null;
    const displayName =
      cmd.name !== undefined
        ? cmd.name
        : who && who !== 'narrator'
        ? chDef?.name || who
        : '';

    // Auto-update active sprite expression when `expr` provided on visible character
    if (who && cmd.expr && this.state.chars[who] && !this.state.cg) {
      const src = chDef?.sprites?.[cmd.expr];
      if (src) {
        this.state.chars[who].expr = cmd.expr;
        this.ui.updateCharacterExpression(who, src, cmd.expr);
      }
    }

    this.ui.setActiveSpeaker(who && who !== 'narrator' ? who : null);

    const lineRecord = {
      who,
      name: displayName,
      accent: chDef?.accent || null,
      text: String(cmd.text || ''),
      jp: cmd.jp || '',
      voice: cmd.voice || null,
      expr: cmd.expr || null,
      chapterTitle: this.state.chapter?.title || '',
    };

    this.state.currentLine = lineRecord;
    this.state.backlog.push({
      who: lineRecord.who,
      name: lineRecord.name,
      accent: lineRecord.accent,
      text: lineRecord.text,
      jp: lineRecord.jp,
      voice: lineRecord.voice,
      chapterTitle: lineRecord.chapterTitle,
    });
    if (this.state.backlog.length > GAME_META.backlogLimit) {
      this.state.backlog.shift();
    }

    this.lineToken += 1;
    const token = this.lineToken;
    this.currentFullText = lineRecord.text;
    this.currentTypedLen = 0;
    this.currentLineReadKey = readKey;

    clearTimeout(this.typeTimer);
    clearTimeout(this.autoTimer);
    clearTimeout(this.skipTimer);
    this.ui.setWaitingIndicator(false);

    // Handle voice playback (skip suppresses voice so audio stays crisp)
    if (lineRecord.voice && !this._isSkipping()) {
      this.audio.playVoice(lineRecord.voice, who);
    } else if (this.storage.settings.interruptVoice) {
      this.audio.stopVoice();
    }

    const canSkipNow = this._isSkipping() && this._canSkipCurrentLine(readKey);
    const speed = Number(this.storage.settings.textSpeed || 42);

    if (canSkipNow || speed >= 115 || this.currentFullText.length === 0) {
      this.currentTypedLen = this.currentFullText.length;
      this.isTyping = false;
      this.isWaitingInput = true;
      this.storage.markLineRead(readKey);
      this.ui.renderDialogue(lineRecord, this.currentFullText, {
        showJp: this.storage.settings.showJpSubtitle,
        finished: true,
      });
      this.ui.setWaitingIndicator(true);
      if (canSkipNow) {
        this._scheduleSkipAdvance(token);
      } else {
        if (this._isSkipping()) this._stopSkipDueToUnread();
        if (this.autoMode) this._scheduleAutoAdvance(token);
      }
      return;
    }

    // Start variable-punctuation typewriter
    this.isTyping = true;
    this.isWaitingInput = false;
    this.ui.renderDialogue(lineRecord, '', {
      showJp: this.storage.settings.showJpSubtitle,
      finished: false,
    });

    const baseMs = Math.max(8, 1000 / speed);
    const tick = () => {
      if (token !== this.lineToken || !this.isTyping) return;
      this.currentTypedLen += 1;
      const shown = this.currentFullText.slice(0, this.currentTypedLen);
      this.ui.updateDialogueText(shown, false);

      if (this.currentTypedLen >= this.currentFullText.length) {
        this._completeCurrentTyping(token);
        return;
      }

      const ch = this.currentFullText[this.currentTypedLen - 1];
      let delay = baseMs;
      if ('。？！?!'.includes(ch)) delay = baseMs * 3.1;
      else if ('、，,;；:：…—'.includes(ch)) delay = baseMs * 1.9;
      this.typeTimer = setTimeout(tick, delay);
    };
    this.typeTimer = setTimeout(tick, baseMs);
  }

  _finishTypewriterInstant() {
    clearTimeout(this.typeTimer);
    this.currentTypedLen = this.currentFullText.length;
    this.ui.updateDialogueText(this.currentFullText, true);
    this._completeCurrentTyping(this.lineToken);
  }

  _completeCurrentTyping(token) {
    if (token !== this.lineToken) return;
    this.isTyping = false;
    this.isWaitingInput = true;
    this.ui.updateDialogueText(this.currentFullText, true);
    this.ui.setWaitingIndicator(true);
    this.storage.markLineRead(this.currentLineReadKey);

    if (this.autoMode && !this.isPausedByModal && !this.hudHidden) {
      this._scheduleAutoAdvance(token);
    }
  }

  async _scheduleAutoAdvance(token) {
    clearTimeout(this.autoTimer);
    if (!this.autoMode || this.isPausedByModal || this.isChoiceActive || this.hudHidden) return;

    // Wait cleanly for Japanese voice clip playback to finish before starting the delay timer
    if (this.audio.isVoicePlaying()) {
      await this.audio.waitForVoiceEnd();
    }
    if (
      token !== this.lineToken ||
      !this.autoMode ||
      this.isPausedByModal ||
      this.isChoiceActive ||
      this.hudHidden ||
      !this.isWaitingInput
    ) {
      return;
    }

    const delay = Math.max(400, Number(this.storage.settings.autoDelay ?? 1800));
    this.autoTimer = setTimeout(() => {
      if (
        token === this.lineToken &&
        this.autoMode &&
        !this.isPausedByModal &&
        !this.isChoiceActive &&
        !this.hudHidden &&
        this.isWaitingInput
      ) {
        this.advance();
      }
    }, delay);
  }

  _scheduleSkipAdvance(token) {
    clearTimeout(this.skipTimer);
    if (!this._isSkipping()) return;
    this.skipTimer = setTimeout(() => {
      if (token === this.lineToken && this._isSkipping() && this.isWaitingInput) {
        this.advance();
      }
    }, 68);
  }

  _evalRequirement(req) {
    if (!req || typeof req !== 'object') return true;
    const varName = req.var;
    let val;
    if (varName === 'xiayin' || varName === 'ri') {
      val = this.state.affection[varName] || 0;
    } else if (varName === 'both_true_endings') {
      val = this.storage.isSecretEpilogueUnlocked() ? 1 : 0;
    } else {
      val = this.state.flags[varName];
    }
    if (req.gte !== undefined) {
      return Number(val || 0) >= Number(req.gte);
    }
    if (req.eq !== undefined) {
      return val === req.eq;
    }
    return Boolean(val);
  }

  _execChoice(cmd) {
    // Pause skip/auto cleanly and auto-save before branch
    this.skipMode = false;
    this.ctrlHeldSkip = false;
    clearTimeout(this.autoTimer);
    clearTimeout(this.skipTimer);
    this.isChoiceActive = true;
    this.isWaitingInput = false;
    this.ui.syncToggleStates();
    this.ui.setWaitingIndicator(false);
    this.saveTo('auto', -1, true);

    const options = (cmd.options || []).map((opt) => ({
      ...opt,
      unlocked: this._evalRequirement(opt.require),
    }));

    this.ui.showChoices(cmd.prompt || '', options, (chosen) => {
      if (!this.isChoiceActive || !chosen || !chosen.unlocked) return;
      this.audio.playSFX('sfx_ui_click');
      this.isChoiceActive = false;
      this.ui.hideChoices();

      // Apply affection & flags effects
      if (chosen.effects) {
        if (typeof chosen.effects.xiayin === 'number' && chosen.effects.xiayin !== 0) {
          this._applyAffection('xiayin', chosen.effects.xiayin);
        }
        if (typeof chosen.effects.ri === 'number' && chosen.effects.ri !== 0) {
          this._applyAffection('ri', chosen.effects.ri);
        }
        if (chosen.effects.flags && typeof chosen.effects.flags === 'object') {
          Object.assign(this.state.flags, chosen.effects.flags);
        }
      }

      // Queue inline reaction lines + optional jump seamlessly
      const hasLines = Array.isArray(chosen.lines) && chosen.lines.length > 0;
      if (hasLines) {
        const queued = JSON.parse(JSON.stringify(chosen.lines));
        if (chosen.jump) {
          queued.push({ type: 'jump', label: chosen.jump });
        }
        this.state.inlineQueue = queued;
        this.state.inlineIndex = 0;
      } else if (chosen.jump && this.scripts[chosen.jump]) {
        this.state.label = chosen.jump;
        this.state.index = 0;
        this.state.inlineQueue = null;
        this.state.inlineIndex = 0;
        this.storage.markChapterVisited(chosen.jump);
      }

      this.step();
    });
  }

  _applyAffection(who, delta) {
    if (!who || !Number.isFinite(Number(delta))) return;
    const d = Number(delta);
    this.state.affection[who] = (this.state.affection[who] || 0) + d;
    if (d > 0) {
      this.ui.showAffectionToast(who, d);
    }
  }

  _execEnding(cmd) {
    this._clearTimers();
    this.autoMode = false;
    this.skipMode = false;
    this.isChoiceActive = false;
    this.audio.stopVoice();
    this.ui.hideChoices();
    this.ui.hideChapterCard();
    this.ui.syncToggleStates();

    const endDef = ENDINGS[cmd.id] || {
      id: cmd.id || 'end_normal',
      title: cmd.title || '夏末的星轨邮局',
      subtitle: cmd.subtitle || 'Ending',
      accent: '#D4AF6A',
      achievementId: null,
    };

    const wasSecretUnlockedBefore = this.storage.isSecretEpilogueUnlocked();
    this.storage.unlockEnding(endDef.id);
    if (endDef.achievementId) {
      this.achievements.unlock(endDef.achievementId);
    }
    const secretJustUnlocked =
      !wasSecretUnlockedBefore && this.storage.isSecretEpilogueUnlocked();

    const endingInfo = {
      id: endDef.id,
      title: cmd.title || endDef.title,
      subtitle: cmd.subtitle || endDef.subtitle,
      accent: endDef.accent || '#D4AF6A',
      playTimeSec: this.state.playTimeSec,
      secretJustUnlocked,
    };

    this.state.mode = cmd.triggerCredits === false ? 'ending' : 'credits';
    this.particles.setPreset('stars');
    this.audio.stopAmbience(800);
    this.audio.playBGM(cmd.triggerCredits === false ? 'bgm_memory_box' : 'bgm_ending_vocal', 1400);

    if (cmd.triggerCredits === false) {
      this.ui.showEndingSummary(endingInfo);
    } else {
      this.ui.showCredits(endingInfo, () => {
        this.state.mode = 'ending';
        this.ui.showEndingSummary(endingInfo);
      });
    }
  }

  _prepareSceneBehindChapterCard() {
    if (!this.isChapterCardActive || this.chapterPrepDone) return;
    this.chapterPrepDone = true;
    clearTimeout(this.chapterPrepTimer);

    // 清掉上一章残留立绘、CG 与对话文字
    this.state.chars = {};
    if (this.state.cg) {
      this.state.cg = null;
      this.ui.clearCG('none', 0);
    }
    this.ui.clearSpritesForTransition();

    // 预执行紧跟在 chapter 后的纯场景布置指令，让新场景在幕后完成淡入就绪
    if (this.state.inlineQueue) return;
    const list = this.scripts[this.state.label];
    if (!list) return;
    const prepTypes = new Set(['bg', 'bgm', 'ambience', 'particles', 'char_hide', 'cg_clear']);
    while (this.state.index < list.length) {
      const nextCmd = list[this.state.index];
      if (!nextCmd || !prepTypes.has(nextCmd.type)) break;
      this.state.index += 1;
      this._executeCommand(nextCmd, `${this.state.label}:${this.state.index - 1}`);
    }
  }

  _finishChapterCardTransition() {
    if (!this.isChapterCardActive) return;
    this._prepareSceneBehindChapterCard();
    this.isChapterCardActive = false;
    this.ui.hideChapterCard();
    clearTimeout(this.chapterExitTimer);
    // 过场插画淡出大半后再展开新章节首句对白，衔接自然不抢戏
    this.chapterExitTimer = setTimeout(() => {
      if (this.state.mode === 'game' && !this.isChapterCardActive) {
        this.step();
      }
    }, 320);
  }

  _clearTimers() {
    clearTimeout(this.typeTimer);
    clearTimeout(this.autoTimer);
    clearTimeout(this.skipTimer);
    clearTimeout(this.chapterPrepTimer);
    clearTimeout(this.chapterExitTimer);
  }
}

export { BACKGROUNDS, CHAPTERS };
