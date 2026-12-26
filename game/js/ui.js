/**
 * Commercial UI Controller for 《夏末的星轨邮局》
 * Warm Japanese Coastal Stationery & Twilight Glass visual system.
 * Manages stage layers, dialogue box, all 7 modals, credits, ending summary, and custom confirm dialog.
 */

import {
  ACHIEVEMENTS,
  BGM_TRACKS,
  CHAPTERS,
  CHARACTERS,
  CREDITS_SECTIONS,
  EVENT_CGS,
  GAME_META,
  KEY_VISUAL,
  getChapterEyecatch,
  getCharacter,
} from './data/manifest.js';
import { formatPlayTime, formatTimestamp } from './state.js';

function esc(str) {
  return String(str ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

function attachImageFallback(imgEl, fallbackSrc) {
  if (!fallbackSrc) return;
  imgEl.addEventListener(
    'error',
    () => {
      if (imgEl.dataset.fallbackTried === '1') return;
      imgEl.dataset.fallbackTried = '1';
      imgEl.src = fallbackSrc;
    },
    { once: false }
  );
}

export class VNUI {
  constructor({ storage, audio, achievements }) {
    this.storage = storage;
    this.audio = audio;
    this.achievements = achievements;
    this.engine = null; // Wired from main.js

    this.activeScreen = 'splash';
    this.activeModal = null;
    this.saveLoadMode = 'save';
    this.savePage = 0;
    this.galleryTab = 'cg';
    this.archiveCharId = 'xiayin';
    this.archiveExpr = 'normal';
    this.settingsTab = 'audio';
    this.lightboxIndex = -1;
    this.lightboxItems = [];

    this.bgFrontIdx = 0;
    this.cgActiveEl = null;
    this.spriteEls = new Map(); // id -> { wrap, img, posPct }
    this.spritesVisible = true;
    this.chapterCardTimer = null;
    this.chapterCardDone = null;
    this.chapterCardShownAt = 0;
    this.creditsDone = null;
    this.creditsRaf = null;
    this.musicRaf = null;
    this.confirmCallback = null;
    this.musicIndex = 0;

    this._cacheElements();
    this._bindCoreEvents();
    this._bindVoiceIndicator();
    this._setupMusicEndedHook();
  }

  bindEngine(engine) {
    this.engine = engine;
  }

  _cacheElements() {
    this.stage = document.getElementById('vn-stage');
    this.screens = {
      splash: document.getElementById('screen-splash'),
      title: document.getElementById('screen-title'),
      game: document.getElementById('screen-game'),
      credits: document.getElementById('screen-credits'),
      ending: document.getElementById('screen-ending'),
    };

    // Title
    this.titleKV = document.getElementById('title-kv-img');
    this.titleBgWrap = this.titleKV?.parentElement || null;
    this.titleKVVideo = document.getElementById('title-kv-video');
    this.btnTitleContinue = document.getElementById('btn-title-continue');
    this.btnTitleSecret = document.getElementById('btn-title-secret');
    this.titleMetaStats = document.getElementById('title-meta-stats');

    // Stage visual layers
    this.bgLayers = [
      document.getElementById('bg-layer-0'),
      document.getElementById('bg-layer-1'),
    ];
    this.cgLayer = document.getElementById('cg-layer');
    this.spriteLayer = document.getElementById('sprite-layer');
    this.fxOverlay = document.getElementById('fx-overlay');
    this.hudLayer = document.getElementById('hud-layer');
    this.clickCatcher = document.getElementById('stage-click-catcher');

    // HUD top-left chapter/date pill
    this.chapterPill = document.getElementById('chapter-pill');
    this.chapterPillDate = document.getElementById('chapter-pill-date');
    this.chapterPillTitle = document.getElementById('chapter-pill-title');

    // Chapter intertitle card
    this.chapterCard = document.getElementById('chapter-card');
    this.chapterCardImg = document.getElementById('chapter-card-img');
    this.chapterCardRoute = document.getElementById('chapter-card-route');
    this.chapterCardStampDate = document.getElementById('chapter-card-stamp-date');
    this.chapterCardStampCode = document.getElementById('chapter-card-stamp-code');
    this.chapterCardDate = document.getElementById('chapter-card-date');
    this.chapterCardTitle = document.getElementById('chapter-card-title');
    this.chapterCardSubtitle = document.getElementById('chapter-card-subtitle');

    // Dialogue box
    this.dialogueWrap = document.getElementById('dialogue-wrap');
    this.dialogueBox = document.getElementById('dialogue-box');
    this.speakerPlate = document.getElementById('speaker-plate');
    this.speakerName = document.getElementById('speaker-name');
    this.voiceWave = document.getElementById('voice-wave');
    this.btnVoiceReplay = document.getElementById('btn-voice-replay');
    this.dialogueText = document.getElementById('dialogue-text');
    this.dialogueJp = document.getElementById('dialogue-jp');
    this.nextCaret = document.getElementById('next-caret');

    // Quick toolbar toggle buttons
    this.btnAuto = document.getElementById('tb-auto');
    this.btnSkip = document.getElementById('tb-skip');
    this.btnTbVoice = document.getElementById('tb-voice');

    // Choices
    this.choiceLayer = document.getElementById('choice-layer');
    this.choicePrompt = document.getElementById('choice-prompt');
    this.choiceList = document.getElementById('choice-list');

    // Floating notices & badges
    this.noticeToast = document.getElementById('notice-toast');
    this.affectionLayer = document.getElementById('affection-layer');
    this.achToast = document.getElementById('achievement-toast');

    // Modals container
    this.modalBackdrop = document.getElementById('modal-backdrop');
    this.modalCard = document.getElementById('modal-card');
    this.modalTitle = document.getElementById('modal-title');
    this.modalSubtitle = document.getElementById('modal-subtitle');
    this.modalBody = document.getElementById('modal-body');

    // Lightbox
    this.lightbox = document.getElementById('cg-lightbox');
    this.lightboxImg = document.getElementById('lightbox-img');
    this.lightboxTitle = document.getElementById('lightbox-title');
    this.lightboxJp = document.getElementById('lightbox-jp');
    this.lightboxCaption = document.getElementById('lightbox-caption');
    this.lightboxCounter = document.getElementById('lightbox-counter');

    // Confirm dialog
    this.confirmBackdrop = document.getElementById('confirm-backdrop');
    this.confirmMessage = document.getElementById('confirm-message');
    this.confirmOk = document.getElementById('confirm-ok');
    this.confirmCancel = document.getElementById('confirm-cancel');

    // Credits & Ending
    this.creditsTrack = document.getElementById('credits-track');
    this.endingCard = document.getElementById('ending-summary-card');
    this.endingTitle = document.getElementById('ending-title');
    this.endingSubtitle = document.getElementById('ending-subtitle');
    this.endingMeta = document.getElementById('ending-meta');
    this.endingSecretNotice = document.getElementById('ending-secret-notice');
    this.btnEndingSecret = document.getElementById('btn-ending-secret');

    // Fallback for title key visual
    if (this.titleKV) {
      attachImageFallback(this.titleKV, KEY_VISUAL.fallbackSrc);
      this.titleKV.src = KEY_VISUAL.src;
    }
    if (this.titleKVVideo && (KEY_VISUAL.videoMp4Src || KEY_VISUAL.videoSrc)) {
      this.titleKVVideo.addEventListener('playing', () => {
        this.titleKVVideo.classList.add('is-playing');
        this.titleBgWrap?.classList.add('has-video-playing');
      });
      this.titleKVVideo.addEventListener('error', () => {
        this.titleKVVideo.classList.remove('is-playing');
        this.titleBgWrap?.classList.remove('has-video-playing');
      });
      this._setVideoSources(this.titleKVVideo, KEY_VISUAL);
    }
  }

  _setVideoSources(videoEl, def) {
    if (!videoEl || !def) return;
    videoEl.removeAttribute('src');
    while (videoEl.firstChild) videoEl.removeChild(videoEl.firstChild);
    if (def.videoMp4Src) {
      const s = document.createElement('source');
      s.src = def.videoMp4Src;
      s.type = 'video/mp4';
      videoEl.appendChild(s);
    }
    if (def.videoSrc) {
      const s = document.createElement('source');
      s.src = def.videoSrc;
      s.type = 'video/webm';
      videoEl.appendChild(s);
    }
    videoEl.load();
  }

  _bindCoreEvents() {
    // Stage advance click
    this.clickCatcher?.addEventListener('click', () => {
      this.audio.unlock();
      this.engine?.advance();
    });
    this.dialogueBox?.addEventListener('click', (e) => {
      if (e.target.closest('button')) return;
      this.audio.unlock();
      this.engine?.advance();
    });
    this.chapterCard?.addEventListener('click', () => {
      this.engine?.advance();
    });

    // Subtle UI click/hover SFX delegation
    document.addEventListener('click', (e) => {
      const btn = e.target.closest('[data-sfx="click"], .title-menu-btn, .tb-btn, .modal-tab-btn');
      if (btn) this.audio.playSFX('sfx_ui_click');
    });
    document.addEventListener(
      'pointerenter',
      (e) => {
        const target = e.target;
        if (!(target instanceof Element)) return;
        const btn = target.closest('.title-menu-btn, .choice-btn:not(.is-locked), .cg-card.is-unlocked, .flowchart-node.is-unlocked');
        if (btn && !btn.dataset.hovered) {
          this.audio.playSFX('sfx_ui_hover');
        }
      },
      true
    );

    // Voice replay buttons
    this.btnVoiceReplay?.addEventListener('click', (e) => {
      e.stopPropagation();
      this.engine?.replayVoice();
    });
    this.btnTbVoice?.addEventListener('click', () => this.engine?.replayVoice());

    // Toolbar actions
    document.getElementById('tb-backlog')?.addEventListener('click', () => this.openBacklog());
    this.btnAuto?.addEventListener('click', () => this.engine?.toggleAuto());
    this.btnSkip?.addEventListener('click', () => this.engine?.toggleSkip());
    document.getElementById('tb-qsave')?.addEventListener('click', () => this.engine?.quickSave());
    document.getElementById('tb-qload')?.addEventListener('click', () => this.engine?.quickLoad());
    document.getElementById('tb-save')?.addEventListener('click', () => this.openSaveLoad('save'));
    document.getElementById('tb-load')?.addEventListener('click', () => this.openSaveLoad('load'));
    document.getElementById('tb-hide')?.addEventListener('click', () => this.engine?.toggleHudHidden());
    document.getElementById('tb-settings')?.addEventListener('click', () => this.openSettings());
    document.getElementById('tb-title')?.addEventListener('click', () => {
      this.confirm('返回标题画面？未保存的当前进度可能会丢失。', () => {
        this.engine?.returnToTitle();
      });
    });

    // Title screen menu buttons
    document.getElementById('btn-title-new')?.addEventListener('click', () => {
      this.audio.unlock();
      this.engine?.newGame('start');
    });
    this.btnTitleContinue?.addEventListener('click', () => {
      this.audio.unlock();
      this.engine?.continueLatest();
    });
    document.getElementById('btn-title-load')?.addEventListener('click', () => this.openSaveLoad('load'));
    document.getElementById('btn-title-gallery')?.addEventListener('click', () => this.openGallery('cg'));
    document.getElementById('btn-title-music')?.addEventListener('click', () => this.openMusicRoom());
    document.getElementById('btn-title-ach')?.addEventListener('click', () => this.openAchievements());
    document.getElementById('btn-title-flow')?.addEventListener('click', () => this.openFlowchart());
    document.getElementById('btn-title-settings')?.addEventListener('click', () => this.openSettings());
    this.btnTitleSecret?.addEventListener('click', () => {
      this.audio.unlock();
      const ch = CHAPTERS.find((c) => c.id === 'secret_epilogue_start');
      if (ch) this.engine?.jumpFromFlowchart(ch);
    });

    // Credits skip
    this.screens.credits?.addEventListener('click', () => this.skipCredits());

    // Ending summary actions
    document.getElementById('btn-ending-title')?.addEventListener('click', () => {
      this.engine?.returnToTitle();
    });
    document.getElementById('btn-ending-flow')?.addEventListener('click', () => {
      this.engine?.returnToTitle();
      this.openFlowchart();
    });
    this.btnEndingSecret?.addEventListener('click', () => {
      const ch = CHAPTERS.find((c) => c.id === 'secret_epilogue_start');
      if (ch) this.engine?.jumpFromFlowchart(ch);
    });

    // Modal close handlers
    document.getElementById('modal-close-btn')?.addEventListener('click', () => this.closeModal());
    this.modalBackdrop?.addEventListener('click', (e) => {
      if (e.target === this.modalBackdrop) this.closeModal();
    });

    // Lightbox controls
    document.getElementById('lightbox-close')?.addEventListener('click', () => this.closeLightbox());
    document.getElementById('lightbox-prev')?.addEventListener('click', () => this._stepLightbox(-1));
    document.getElementById('lightbox-next')?.addEventListener('click', () => this._stepLightbox(1));
    this.lightbox?.addEventListener('click', (e) => {
      if (e.target === this.lightbox) this.closeLightbox();
    });

    // Confirm controls
    this.confirmCancel?.addEventListener('click', () => this._closeConfirm(false));
    this.confirmOk?.addEventListener('click', () => this._closeConfirm(true));
    this.confirmBackdrop?.addEventListener('click', (e) => {
      if (e.target === this.confirmBackdrop) this._closeConfirm(false);
    });
  }

  _bindVoiceIndicator() {
    this.audio.onVoiceStateChange((playing) => {
      this.voiceWave?.classList.toggle('is-playing', playing);
      this.btnVoiceReplay?.classList.toggle('is-speaking', playing);
    });
  }

  _setupMusicEndedHook() {
    this.audio.setBGMEndedCallback(() => {
      if (this.activeModal === 'music') {
        this._musicStep(1);
      }
    });
  }

  // ---- Screen Switching & Splash ----

  showScreen(name) {
    this.activeScreen = name;
    for (const [key, el] of Object.entries(this.screens)) {
      el?.classList.toggle('is-active', key === name);
    }
    if (name === 'title') {
      this.refreshTitleScreen();
      if (this.titleKVVideo && (KEY_VISUAL.videoMp4Src || KEY_VISUAL.videoSrc) && this.titleKVVideo.paused) {
        this.titleKVVideo.play().catch(() => {});
      }
    } else if (this.titleKVVideo) {
      this.titleKVVideo.pause();
    }
  }

  playSplash(onDone) {
    this.showScreen('splash');
    let finished = false;
    const finish = () => {
      if (finished) return;
      finished = true;
      this.screens.splash?.removeEventListener('click', finish);
      window.removeEventListener('keydown', finish);
      onDone();
    };
    this.screens.splash?.addEventListener('click', finish);
    window.addEventListener('keydown', finish, { once: true });
    setTimeout(finish, 2250);
  }

  refreshTitleScreen() {
    const hasSave = this.storage.hasAnyContinueSave();
    if (this.btnTitleContinue) {
      this.btnTitleContinue.classList.toggle('is-hidden', !hasSave);
    }
    const secretUnlocked = this.storage.isSecretEpilogueUnlocked();
    if (this.btnTitleSecret) {
      this.btnTitleSecret.classList.toggle('is-hidden', !secretUnlocked);
    }
    if (this.titleMetaStats) {
      const ach = this.achievements.getProgress();
      const cgCount = EVENT_CGS.filter((c) => this.storage.isCGUnlocked(c.id)).length;
      const endCount = this.storage.meta.unlockedEndings.length;
      this.titleMetaStats.textContent = `CG ${cgCount}/${EVENT_CGS.length} · 成就 ${ach.unlocked}/${ach.total} · 结局 ${endCount}/4`;
    }
  }

  // ---- Stage Visual Operations ----

  clearStage() {
    for (const layer of this.bgLayers) {
      if (!layer) continue;
      layer.querySelectorAll('video').forEach((v) => v.pause());
      layer.style.opacity = '0';
      layer.innerHTML = '';
    }
    this.cgLayer.querySelectorAll('video').forEach((v) => v.pause());
    this.cgLayer.innerHTML = '';
    this.cgLayer.style.opacity = '0';
    this.cgActiveEl = null;
    this.spriteLayer.innerHTML = '';
    this.spriteEls.clear();
    this.spritesVisible = true;
    this.spriteLayer.classList.remove('is-hidden-for-cg');
    this.fxOverlay.className = 'fx-overlay';
    this.fxOverlay.style.opacity = '0';
    this.dialogueText.textContent = '';
    this.dialogueJp.textContent = '';
    this.speakerPlate.classList.add('is-hidden');
  }

  clearSpritesForTransition() {
    this.spriteLayer.innerHTML = '';
    this.spriteEls.clear();
    this.spritesVisible = true;
    this.spriteLayer.classList.remove('is-hidden-for-cg');
    this.dialogueText.textContent = '';
    this.dialogueJp.textContent = '';
    this.speakerPlate.classList.add('is-hidden');
    this.setWaitingIndicator(false);
  }

  setBackground(bgDef, { transition = 'fade', duration = 700, filter = 'none' } = {}) {
    const nextIdx = 1 - this.bgFrontIdx;
    const prevLayer = this.bgLayers[this.bgFrontIdx];
    const nextLayer = this.bgLayers[nextIdx];
    this.bgFrontIdx = nextIdx;

    const img = document.createElement('img');
    img.className = 'bg-img';
    img.alt = bgDef.label || '';
    img.style.filter = filter || 'none';
    attachImageFallback(img, bgDef.fallbackSrc);
    img.src = bgDef.src;

    nextLayer.innerHTML = '';
    nextLayer.appendChild(img);

    if (bgDef.videoMp4Src || bgDef.videoSrc) {
      const vid = document.createElement('video');
      vid.className = 'bg-video';
      vid.muted = true;
      vid.loop = true;
      vid.playsInline = true;
      vid.autoplay = true;
      vid.preload = 'auto';
      vid.style.filter = filter || 'none';
      vid.setAttribute('aria-hidden', 'true');
      vid.addEventListener('playing', () => vid.classList.add('is-playing'), { once: true });
      vid.addEventListener('error', () => vid.remove(), { once: true });
      this._setVideoSources(vid, bgDef);
      nextLayer.appendChild(vid);
      vid.play().catch(() => {});
    }

    if (transition === 'cut' || duration <= 0) {
      nextLayer.style.transition = 'none';
      nextLayer.style.transform = 'translateX(0)';
      nextLayer.style.opacity = '1';
      prevLayer.style.transition = 'none';
      prevLayer.style.opacity = '0';
      prevLayer.querySelectorAll('video').forEach((v) => { v.pause(); v.remove(); });
      return;
    }

    if (transition === 'slideLeft') {
      nextLayer.style.transition = 'none';
      nextLayer.style.transform = 'translateX(6%)';
      nextLayer.style.opacity = '0';
      void nextLayer.offsetWidth;
      nextLayer.style.transition = `opacity ${duration}ms ease, transform ${duration}ms cubic-bezier(0.22, 1, 0.36, 1)`;
      nextLayer.style.transform = 'translateX(0)';
      nextLayer.style.opacity = '1';
    } else {
      nextLayer.style.transition = 'none';
      nextLayer.style.transform = 'translateX(0)';
      nextLayer.style.opacity = '0';
      void nextLayer.offsetWidth;
      nextLayer.style.transition = `opacity ${duration}ms ease`;
      nextLayer.style.opacity = '1';
    }

    prevLayer.style.transition = `opacity ${duration}ms ease`;
    prevLayer.style.opacity = '0';
    setTimeout(() => {
      if (this.bgLayers[this.bgFrontIdx] !== prevLayer) {
        prevLayer.querySelectorAll('video').forEach((v) => { v.pause(); v.remove(); });
      }
    }, duration + 60);
  }

  setCG(cgDef, { transition = 'fade', duration = 850 } = {}) {
    const wrap = document.createElement('div');
    wrap.className = 'cg-img';

    const img = document.createElement('img');
    img.className = 'cg-img';
    img.alt = cgDef.title || '';
    attachImageFallback(img, cgDef.fallbackSrc);
    img.src = cgDef.src;
    wrap.appendChild(img);

    if (cgDef.videoMp4Src || cgDef.videoSrc) {
      const vid = document.createElement('video');
      vid.className = 'cg-video';
      vid.muted = true;
      vid.loop = true;
      vid.playsInline = true;
      vid.autoplay = true;
      vid.preload = 'auto';
      vid.setAttribute('aria-hidden', 'true');
      vid.addEventListener('playing', () => vid.classList.add('is-playing'), { once: true });
      vid.addEventListener('error', () => vid.remove(), { once: true });
      this._setVideoSources(vid, cgDef);
      wrap.appendChild(vid);
      vid.play().catch(() => {});
    }

    const oldEl = this.cgActiveEl;
    this.cgActiveEl = wrap;
    this.cgLayer.style.opacity = '1';
    this.cgLayer.appendChild(wrap);

    if (transition === 'cut' || duration <= 0) {
      wrap.style.opacity = '1';
      if (oldEl) {
        oldEl.querySelectorAll('video').forEach((v) => v.pause());
        oldEl.remove();
      }
      return;
    }
    wrap.style.opacity = '0';
    void wrap.offsetWidth;
    wrap.style.transition = `opacity ${duration}ms ease`;
    wrap.style.opacity = '1';
    if (oldEl) {
      setTimeout(() => {
        oldEl.querySelectorAll('video').forEach((v) => v.pause());
        oldEl.remove();
      }, duration + 40);
    }
  }

  clearCG(transition = 'fade', duration = 600) {
    const oldEl = this.cgActiveEl;
    this.cgActiveEl = null;
    if (!oldEl) {
      this.cgLayer.style.opacity = '0';
      return;
    }
    if (transition === 'cut' || duration <= 0) {
      oldEl.querySelectorAll('video').forEach((v) => v.pause());
      oldEl.remove();
      this.cgLayer.style.opacity = '0';
      return;
    }
    oldEl.style.transition = `opacity ${duration}ms ease`;
    oldEl.style.opacity = '0';
    setTimeout(() => {
      oldEl.querySelectorAll('video').forEach((v) => v.pause());
      oldEl.remove();
      if (!this.cgActiveEl) this.cgLayer.style.opacity = '0';
    }, duration + 40);
  }

  setSpritesVisible(visible) {
    this.spritesVisible = Boolean(visible);
    this.spriteLayer.classList.toggle('is-hidden-for-cg', !this.spritesVisible);
  }

  showCharacter(id, src, expr, posPct, anim = 'fade') {
    let entry = this.spriteEls.get(id);
    const isNew = !entry;

    if (!entry) {
      const wrap = document.createElement('div');
      wrap.className = 'sprite-slot';
      wrap.dataset.char = id;
      wrap.style.left = `${posPct}%`;
      wrap.style.opacity = '0';

      const img = document.createElement('img');
      img.className = 'sprite-img';
      img.alt = getCharacter(id).name || id;
      img.draggable = false;
      img.src = src;
      wrap.appendChild(img);
      this.spriteLayer.appendChild(wrap);
      entry = { wrap, img, posPct, expr };
      this.spriteEls.set(id, entry);
    } else {
      entry.posPct = posPct;
      entry.wrap.style.left = `${posPct}%`;
      if (entry.img.getAttribute('src') !== src) {
        entry.img.style.transition = 'opacity 140ms ease';
        entry.img.style.opacity = '0.68';
        entry.img.src = src;
        requestAnimationFrame(() => {
          entry.img.style.opacity = '1';
        });
      }
      entry.expr = expr;
    }

    // Remove previous transient anim classes
    entry.wrap.classList.remove(
      'anim-bounce',
      'anim-hop',
      'anim-shake',
      'anim-blush',
      'anim-slide-l',
      'anim-slide-r',
      'anim-slide-in-up'
    );
    void entry.wrap.offsetWidth;

    if (anim === 'none') {
      entry.wrap.style.transition = 'none';
      entry.wrap.style.opacity = '1';
    } else if (isNew) {
      entry.wrap.style.transition = 'opacity 360ms ease, left 460ms cubic-bezier(0.22, 1, 0.36, 1)';
      if (anim === 'slideLeft') {
        entry.wrap.classList.add('anim-slide-l');
      } else if (anim === 'slideRight') {
        entry.wrap.classList.add('anim-slide-r');
      } else if (anim === 'slideIn') {
        if (posPct < 45) entry.wrap.classList.add('anim-slide-l');
        else if (posPct > 55) entry.wrap.classList.add('anim-slide-r');
        else entry.wrap.classList.add('anim-slide-in-up');
      }
      requestAnimationFrame(() => {
        entry.wrap.style.opacity = '1';
      });
    } else {
      entry.wrap.style.transition = 'opacity 260ms ease, left 460ms cubic-bezier(0.22, 1, 0.36, 1)';
      entry.wrap.style.opacity = '1';
    }

    if (anim === 'bounce') entry.wrap.classList.add('anim-bounce');
    else if (anim === 'hop') entry.wrap.classList.add('anim-hop');
    else if (anim === 'shake') entry.wrap.classList.add('anim-shake');
    else if (anim === 'blush') entry.wrap.classList.add('anim-blush');
  }

  updateCharacterExpression(id, src, expr) {
    const entry = this.spriteEls.get(id);
    if (!entry) return;
    if (entry.img.getAttribute('src') !== src) {
      entry.img.src = src;
    }
    entry.expr = expr;
  }

  hideCharacter(id, anim = 'fade') {
    const entry = this.spriteEls.get(id);
    if (!entry) return;
    this.spriteEls.delete(id);
    if (anim === 'none') {
      entry.wrap.remove();
      return;
    }
    entry.wrap.style.transition = 'opacity 320ms ease, transform 320ms ease';
    entry.wrap.style.opacity = '0';
    if (anim === 'slideLeft') entry.wrap.style.transform = 'translate(-62%, 0)';
    else if (anim === 'slideRight') entry.wrap.style.transform = 'translate(-38%, 0)';
    setTimeout(() => entry.wrap.remove(), 360);
  }

  hideAllCharacters(anim = 'fade') {
    for (const id of Array.from(this.spriteEls.keys())) {
      this.hideCharacter(id, anim);
    }
  }

  setActiveSpeaker(who) {
    for (const [id, entry] of this.spriteEls.entries()) {
      const isSpeaking = Boolean(who && id === who);
      const someoneElseSpeaking = Boolean(who && id !== who);
      entry.wrap.classList.toggle('is-speaking', isSpeaking);
      entry.wrap.classList.toggle('is-dimmed', someoneElseSpeaking);
    }
  }

  getActiveBGImage() {
    const layer = this.bgLayers[this.bgFrontIdx];
    return layer?.querySelector('img') || null;
  }

  getActiveCGImage() {
    return this.cgActiveEl || null;
  }

  getVisibleSpriteImages() {
    if (!this.spritesVisible) return [];
    return Array.from(this.spriteEls.values()).map((e) => ({
      img: e.img,
      posPct: e.posPct,
    }));
  }

  triggerFX(name, duration = 600) {
    const ms = Math.max(120, Number(duration) || 600);
    if (name === 'shake') {
      this.stage.classList.remove('fx-shake');
      void this.stage.offsetWidth;
      this.stage.style.setProperty('--shake-ms', `${ms}ms`);
      this.stage.classList.add('fx-shake');
      setTimeout(() => this.stage.classList.remove('fx-shake'), ms + 60);
      return;
    }

    this.fxOverlay.className = 'fx-overlay';
    if (name === 'flash' || name === 'fadeWhite') {
      this.fxOverlay.classList.add('fx-white');
    } else if (name === 'fadeBlack') {
      this.fxOverlay.classList.add('fx-black');
    } else {
      return;
    }

    this.fxOverlay.style.transition = `opacity ${Math.round(ms * 0.35)}ms ease`;
    this.fxOverlay.style.opacity = name === 'flash' ? '0.88' : '0.96';
    setTimeout(() => {
      this.fxOverlay.style.transition = `opacity ${Math.round(ms * 0.65)}ms ease`;
      this.fxOverlay.style.opacity = '0';
    }, Math.round(ms * 0.38));
  }

  // ---- HUD & Dialogue ----

  setHudHidden(hidden) {
    this.hudLayer?.classList.toggle('is-hud-hidden', hidden);
    this.chapterPill?.classList.toggle('is-hud-hidden', hidden);
  }

  setChapterPill(info) {
    if (!this.chapterPill) return;
    if (!info || (!info.date && !info.title)) {
      this.chapterPill.classList.add('is-empty');
      return;
    }
    this.chapterPill.classList.remove('is-empty');
    this.chapterPillDate.textContent = info.date || '';
    this.chapterPillDate.classList.toggle('is-hidden', !info.date);
    this.chapterPillTitle.textContent = info.title || '';
  }

  showChapterCard(info, onDone) {
    clearTimeout(this.chapterCardTimer);
    this.chapterCardDone = onDone;

    const eyecatch = getChapterEyecatch(info.id);
    if (this.chapterCard) {
      this.chapterCard.style.setProperty('--cc-accent', eyecatch.accent || '#D4AF6A');
    }
    if (this.chapterCardImg && eyecatch.src) {
      this.chapterCardImg.src = eyecatch.src;
    }
    if (this.chapterCardRoute) {
      this.chapterCardRoute.textContent = eyecatch.routeTag || '';
    }
    if (this.chapterCardStampCode) {
      this.chapterCardStampCode.textContent = eyecatch.stampCode || 'SHIOMI';
    }
    if (this.chapterCardStampDate) {
      const m = /(\d{1,2})\s*月\s*(\d{1,2})\s*日/.exec(info.date || '');
      this.chapterCardStampDate.textContent = m
        ? `${m[1].padStart(2, '0')}.${m[2].padStart(2, '0')}`
        : info.date
        ? String(info.date).slice(0, 6)
        : 'SUMMER';
    }

    this.chapterCardDate.textContent = info.date || '';
    this.chapterCardTitle.textContent = info.title || '';
    this.chapterCardSubtitle.textContent = info.subtitle || '';
    this.chapterCardSubtitle.classList.toggle('is-hidden', !info.subtitle);

    // 重置 Ken Burns 与错峰淡入动效
    this.chapterCard.classList.remove('is-visible');
    void this.chapterCard.offsetWidth;
    this.chapterCard.classList.add('is-visible');
    this.chapterCardShownAt = performance.now();
    this.audio.playSFX('sfx_page_turn');

    this.chapterCardTimer = setTimeout(() => {
      const cb = this.chapterCardDone;
      this.hideChapterCard();
      cb?.();
    }, 3600);
  }

  hideChapterCard() {
    clearTimeout(this.chapterCardTimer);
    this.chapterCardDone = null;
    this.chapterCard.classList.remove('is-visible');
  }

  renderDialogue(line, shownText, { showJp = true, finished = false } = {}) {
    const isNarration = !line.name;
    this.dialogueBox.classList.toggle('is-narration', isNarration);

    if (isNarration) {
      this.speakerPlate.classList.add('is-hidden');
      this.dialogueBox.style.setProperty('--speaker-accent', '#D4AF6A');
    } else {
      const accent = line.accent || '#D4AF6A';
      this.speakerPlate.classList.remove('is-hidden');
      this.speakerName.textContent = line.name;
      this.dialogueBox.style.setProperty('--speaker-accent', accent);
    }

    const hasVoice = Boolean(line.voice);
    this.btnVoiceReplay?.classList.toggle('is-hidden', !hasVoice);
    this.btnTbVoice?.classList.toggle('is-disabled', !hasVoice);

    this.dialogueText.textContent = shownText;

    const jpLine = showJp && line.jp ? line.jp : '';
    this.dialogueJp.textContent = jpLine;
    this.dialogueJp.classList.toggle('is-hidden', !jpLine);
    this.dialogueJp.classList.toggle('is-revealed', finished || !jpLine);

    this.setWaitingIndicator(finished);
  }

  updateDialogueText(shownText, finished) {
    this.dialogueText.textContent = shownText;
    if (finished && this.dialogueJp.textContent) {
      this.dialogueJp.classList.add('is-revealed');
    }
  }

  setWaitingIndicator(visible) {
    this.nextCaret?.classList.toggle('is-visible', Boolean(visible));
  }

  syncToggleStates() {
    if (!this.engine) return;
    this.btnAuto?.classList.toggle('is-on', this.engine.autoMode);
    this.btnSkip?.classList.toggle('is-on', this.engine.skipMode || this.engine.ctrlHeldSkip);
  }

  // ---- Choices ----

  showChoices(prompt, options, onChoose) {
    this.choicePrompt.textContent = prompt || '';
    this.choicePrompt.classList.toggle('is-hidden', !prompt);
    this.choiceList.innerHTML = '';

    options.forEach((opt, i) => {
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'choice-btn';
      if (!opt.unlocked) btn.classList.add('is-locked');

      const accentHint = opt.effects?.xiayin
        ? 'choice-coral'
        : opt.effects?.ri
        ? 'choice-periwinkle'
        : '';
      if (accentHint && opt.unlocked) btn.classList.add(accentHint);

      btn.innerHTML = `
        <span class="choice-idx">${i + 1}</span>
        <span class="choice-copy">
          <span class="choice-text">${esc(opt.text)}</span>
          ${
            !opt.unlocked
              ? `<span class="choice-hint is-lock-hint">未满足羁绊条件</span>`
              : opt.hint
              ? `<span class="choice-hint">${esc(opt.hint)}</span>`
              : ''
          }
        </span>
      `;
      if (opt.unlocked) {
        btn.addEventListener('click', () => onChoose(opt));
      } else {
        btn.disabled = true;
      }
      this.choiceList.appendChild(btn);
    });

    this.choiceLayer.classList.add('is-visible');
    this._currentChoiceHandlers = { options, onChoose };
  }

  pickChoiceByIndex(idx) {
    if (!this._currentChoiceHandlers) return false;
    const opt = this._currentChoiceHandlers.options[idx];
    if (opt && opt.unlocked) {
      this._currentChoiceHandlers.onChoose(opt);
      return true;
    }
    return false;
  }

  hideChoices() {
    this.choiceLayer.classList.remove('is-visible');
    this._currentChoiceHandlers = null;
  }

  // ---- Floating Toasts & Affection Shimmer ----

  showNotice(text) {
    if (!this.noticeToast) return;
    this.noticeToast.textContent = text;
    this.noticeToast.classList.add('is-visible');
    clearTimeout(this._noticeTimer);
    this._noticeTimer = setTimeout(() => {
      this.noticeToast.classList.remove('is-visible');
    }, 2400);
  }

  showAffectionToast(who, delta) {
    if (!this.affectionLayer) return;
    const ch = getCharacter(who);
    const badge = document.createElement('div');
    badge.className = 'affection-badge';
    badge.style.setProperty('--badge-accent', ch.accent || '#D4AF6A');
    const symbol = who === 'xiayin' ? '☀' : who === 'ri' ? '✦' : '♡';
    badge.innerHTML = `<span class="aff-sym">${symbol}</span> ${esc(ch.name || who)} <span>+${delta}</span>`;
    this.affectionLayer.appendChild(badge);
    requestAnimationFrame(() => badge.classList.add('is-show'));
    setTimeout(() => badge.remove(), 2200);
  }

  showAchievementToast(def, onDone) {
    if (!this.achToast) {
      onDone?.();
      return;
    }
    this.achToast.innerHTML = `
      <div class="ach-toast-icon">${esc(def.icon || '✦')}</div>
      <div class="ach-toast-meta">
        <div class="ach-toast-label">STEAM 成就已解锁</div>
        <div class="ach-toast-title">${esc(def.title)}</div>
        <div class="ach-toast-desc">${esc(def.jpTitle || def.description)}</div>
      </div>
    `;
    this.achToast.classList.add('is-visible');
    setTimeout(() => {
      this.achToast.classList.remove('is-visible');
      setTimeout(() => onDone?.(), 420);
    }, 3600);
  }

  // ---- Generic Modal Shell ----

  _openModal(kind, title, subtitle, wide = false) {
    this.activeModal = kind;
    this.modalTitle.textContent = title;
    this.modalSubtitle.textContent = subtitle || '';
    this.modalCard.classList.toggle('is-wide', Boolean(wide));
    if (this.modalBody) this.modalBody.scrollTop = 0;
    this.modalBackdrop.classList.add('is-visible');
    this.engine?.setModalPaused(true);
    this._stopMusicVisualizer();
  }

  closeModal() {
    if (!this.activeModal) return;
    this.activeModal = null;
    this.modalBackdrop.classList.remove('is-visible');
    this._stopMusicVisualizer();
    // Restore title BGM if Music Room changed it while on title
    this.engine?.setModalPaused(false);
    if (this.activeScreen === 'title') {
      this.refreshTitleScreen();
    }
  }

  confirm(message, onYes) {
    this.confirmMessage.textContent = message;
    this.confirmCallback = onYes;
    this.confirmBackdrop.classList.add('is-visible');
  }

  _closeConfirm(accepted) {
    this.confirmBackdrop.classList.remove('is-visible');
    const cb = this.confirmCallback;
    this.confirmCallback = null;
    if (accepted && cb) cb();
  }

  // ---- Modal 1: 18-Slot Save / Load ----

  openSaveLoad(mode = 'save') {
    if (mode === 'save' && this.engine?.state.mode !== 'game') {
      mode = 'load';
    }
    this.saveLoadMode = mode;
    this._openModal(
      'saveload',
      mode === 'save' ? '保存旅程' : '读取存档',
      mode === 'save' ? 'SAVE ARCHIVE · 18 组信笺档案' : 'LOAD ARCHIVE · 选择一封过往记录',
      true
    );
    this._renderSaveLoad();
  }

  _renderSaveLoad() {
    const isSave = this.saveLoadMode === 'save';
    const perPage = GAME_META.slotsPerPage;
    const totalPages = Math.ceil(GAME_META.saveSlots / perPage);
    const startIdx = this.savePage * perPage;

    const autoRec = this.storage.saves.auto;
    const quickRec = this.storage.saves.quick;

    const renderCard = (rec, label, kind, idx, deletable = false) => {
      const thumbHTML = rec?.thumbnail
        ? `<img src="${rec.thumbnail}" alt="存档缩略图" class="save-thumb-img" />`
        : `<div class="save-thumb-empty">${rec ? '✉' : '空白信笺'}</div>`;
      const bodyHTML = rec
        ? `
          <div class="save-card-title">${esc(rec.dateLabel ? `${rec.dateLabel} · ` : '')}${esc(rec.chapterTitle)}</div>
          <div class="save-card-snippet">${esc(rec.speaker ? `${rec.speaker}：` : '')}${esc(rec.snippet || '……')}</div>
          <div class="save-card-meta">${esc(formatTimestamp(rec.timestamp))} · ${esc(formatPlayTime(rec.playTimeSec))}</div>
        `
        : `<div class="save-card-empty-hint">${isSave ? '点击封存当前进度' : '暂无记录'}</div>`;
      return `
        <div class="save-card ${rec ? 'has-data' : 'is-empty'} ${!isSave && !rec ? 'is-disabled' : ''}" data-kind="${kind}" data-idx="${idx}">
          <div class="save-thumb">
            ${thumbHTML}
            <span class="save-slot-badge">${esc(label)}</span>
            ${
              deletable && rec
                ? `<button type="button" class="save-del-btn" data-del="${idx}" title="删除存档">×</button>`
                : ''
            }
          </div>
          <div class="save-card-body">${bodyHTML}</div>
        </div>
      `;
    };

    const pinnedHTML = `
      <div class="save-pinned-row">
        ${renderCard(autoRec, 'AUTO · 自动存档', 'auto', -1, false)}
        ${renderCard(quickRec, 'QUICK · 快速存档', 'quick', -1, false)}
      </div>
    `;

    let gridHTML = '<div class="save-grid">';
    for (let i = startIdx; i < startIdx + perPage; i++) {
      const rec = this.storage.saves.slots[i];
      gridHTML += renderCard(rec, `NO.${String(i + 1).padStart(2, '0')}`, 'slot', i, true);
    }
    gridHTML += '</div>';

    const pagesHTML = Array.from({ length: totalPages }, (_, p) => `
      <button type="button" class="page-pill ${p === this.savePage ? 'is-active' : ''}" data-page="${p}">
        第 ${p + 1} 册 (${p * perPage + 1}–${(p + 1) * perPage})
      </button>
    `).join('');

    this.modalBody.innerHTML = `
      <div class="modal-toolbar-row">
        <div class="modal-tabs-inline">
          ${this.engine?.state.mode === 'game' ? `<button type="button" class="modal-tab-btn ${isSave ? 'is-active' : ''}" data-mode="save">存档</button>` : ''}
          <button type="button" class="modal-tab-btn ${!isSave ? 'is-active' : ''}" data-mode="load">读档</button>
        </div>
        <div class="save-pages">${pagesHTML}</div>
      </div>
      ${pinnedHTML}
      ${gridHTML}
      <div class="save-footer-tools">
        <button type="button" class="ghost-btn" id="btn-export-json">导出存档备份 (JSON)</button>
        <button type="button" class="ghost-btn" id="btn-import-json">导入存档备份</button>
        <input type="file" id="input-import-json" accept=".json,application/json" class="is-hidden" />
      </div>
    `;

    this.modalBody.querySelectorAll('[data-mode]').forEach((b) => {
      b.addEventListener('click', () => {
        this.saveLoadMode = b.dataset.mode;
        this.modalTitle.textContent = this.saveLoadMode === 'save' ? '保存旅程' : '读取存档';
        this._renderSaveLoad();
      });
    });
    this.modalBody.querySelectorAll('[data-page]').forEach((b) => {
      b.addEventListener('click', () => {
        this.savePage = Number(b.dataset.page);
        this._renderSaveLoad();
      });
    });
    this.modalBody.querySelectorAll('.save-del-btn').forEach((b) => {
      b.addEventListener('click', (e) => {
        e.stopPropagation();
        const idx = Number(b.dataset.del);
        this.confirm(`确定删除档案 NO.${String(idx + 1).padStart(2, '0')} 吗？`, () => {
          this.storage.deleteSlot(idx);
          this._renderSaveLoad();
        });
      });
    });
    this.modalBody.querySelectorAll('.save-card').forEach((card) => {
      card.addEventListener('click', () => {
        const kind = card.dataset.kind;
        const idx = Number(card.dataset.idx);
        const rec = this.storage.readSave(kind, idx);
        if (this.saveLoadMode === 'save') {
          if (kind === 'auto') {
            this.showNotice('自动存档由系统在章节与分支处自动记录');
            return;
          }
          const doSave = () => {
            this.engine.saveTo(kind, idx, false);
            this._renderSaveLoad();
          };
          if (rec && kind === 'slot') {
            this.confirm(`覆盖档案 NO.${String(idx + 1).padStart(2, '0')} 吗？`, doSave);
          } else {
            doSave();
          }
        } else {
          if (!rec) return;
          this.audio.playSFX('sfx_ui_click');
          this.closeModal();
          this.engine.loadFromRecord(rec);
        }
      });
    });

    this.modalBody.querySelector('#btn-export-json')?.addEventListener('click', () => {
      const json = this.storage.exportBackupJSON();
      const blob = new Blob([json], { type: 'application/json' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `starlight-post-office-save-${new Date().toISOString().slice(0, 10)}.json`;
      a.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      this.showNotice('已导出存档备份文件');
    });

    const importInput = this.modalBody.querySelector('#input-import-json');
    this.modalBody.querySelector('#btn-import-json')?.addEventListener('click', () => {
      importInput?.click();
    });
    importInput?.addEventListener('change', async () => {
      const file = importInput.files?.[0];
      if (!file) return;
      try {
        const text = await file.text();
        this.storage.importBackupJSON(text);
        this.showNotice('存档备份导入成功！');
        this._renderSaveLoad();
      } catch (err) {
        this.showNotice(`导入失败：${err.message || '格式无效'}`);
      }
    });
  }

  // ---- Modal 2: Backlog ----

  openBacklog() {
    if (this.engine?.state.mode !== 'game') return;
    this._openModal('backlog', '剧情回顾', 'BACKLOG · 最近 200 句对话与配音重听', false);
    const entries = this.engine.state.backlog || [];
    if (!entries.length) {
      this.modalBody.innerHTML = `<div class="empty-state">尚未开启对话记录。</div>`;
      return;
    }

    const showJp = this.storage.settings.showJpSubtitle;
    this.modalBody.innerHTML = `<div class="backlog-list">${entries
      .map((item, i) => {
        const accent = item.accent || '#D4AF6A';
        return `
          <div class="backlog-row">
            <div class="backlog-head">
              <span class="backlog-speaker" style="color:${item.name ? accent : 'var(--paper-dim)'}">
                ${esc(item.name || '旁白')}
              </span>
              ${
                item.voice
                  ? `<button type="button" class="backlog-voice-btn" data-vidx="${i}" title="重听此句日语配音">🔊 重听</button>`
                  : ''
              }
            </div>
            <div class="backlog-text">${esc(item.text)}</div>
            ${showJp && item.jp ? `<div class="backlog-jp">${esc(item.jp)}</div>` : ''}
          </div>
        `;
      })
      .join('')}</div>`;

    this.modalBody.querySelectorAll('.backlog-voice-btn').forEach((btn) => {
      btn.addEventListener('click', () => {
        const item = entries[Number(btn.dataset.vidx)];
        if (item?.voice) {
          this.audio.playVoice(item.voice, item.who, { force: true });
        }
      });
    });

    // Scroll to bottom (most recent line)
    requestAnimationFrame(() => {
      this.modalBody.scrollTop = this.modalBody.scrollHeight;
    });
  }

  // ---- Modal 3: Gallery & Character Profile Archive ----

  openGallery(tab = 'cg') {
    this.galleryTab = tab;
    this._openModal(
      'gallery',
      '画廊与角色档案',
      'MEMORY GALLERY & CHARACTER DOSSIER',
      true
    );
    this._renderGallery();
  }

  _renderGallery() {
    const cgUnlockedCount = EVENT_CGS.filter((c) => this.storage.isCGUnlocked(c.id)).length;

    const tabs = `
      <div class="modal-toolbar-row">
        <div class="modal-tabs-inline">
          <button type="button" class="modal-tab-btn ${this.galleryTab === 'cg' ? 'is-active' : ''}" data-gtab="cg">
            CG 画廊 (${cgUnlockedCount}/${EVENT_CGS.length})
          </button>
          <button type="button" class="modal-tab-btn ${this.galleryTab === 'archive' ? 'is-active' : ''}" data-gtab="archive">
            角色档案与语音试听
          </button>
        </div>
      </div>
    `;

    if (this.galleryTab === 'cg') {
      const showcase = [
        { ...KEY_VISUAL, unlocked: true, routeLabel: '主视觉' },
        ...EVENT_CGS.map((cg) => ({
          ...cg,
          unlocked: this.storage.isCGUnlocked(cg.id),
        })),
      ];
      this.lightboxItems = showcase.filter((x) => x.unlocked);

      const grid = showcase
        .map(
          (item, i) => `
          <div class="cg-card ${item.unlocked ? 'is-unlocked' : 'is-locked'}" data-cg-id="${esc(item.id)}" data-idx="${i}">
            <div class="cg-thumb">
              ${
                item.unlocked
                  ? `<img src="${esc(item.src)}" data-fallback="${esc(item.fallbackSrc || '')}" alt="${esc(item.title)}" class="cg-thumb-img" />`
                  : `<div class="cg-locked-mark"><span>✦</span><small>尚未收录</small></div>`
              }
              <span class="cg-route-tag route-${esc(item.route)}">${esc(item.routeLabel || '')}</span>
            </div>
            <div class="cg-card-meta">
              <div class="cg-card-title">${item.unlocked ? esc(item.title) : '？？？'}</div>
              <div class="cg-card-jp">${item.unlocked ? esc(item.jpTitle) : '在对应剧情章节中解锁'}</div>
            </div>
          </div>
        `
        )
        .join('');

      this.modalBody.innerHTML = `${tabs}<div class="cg-grid">${grid}</div>`;
      this.modalBody.querySelectorAll('.cg-thumb-img').forEach((img) => {
        if (img.dataset.fallback) attachImageFallback(img, img.dataset.fallback);
      });
      this.modalBody.querySelectorAll('.cg-card.is-unlocked').forEach((card) => {
        card.addEventListener('click', () => {
          const id = card.dataset.cgId;
          const idx = this.lightboxItems.findIndex((x) => x.id === id);
          if (idx >= 0) this.openLightbox(idx);
        });
      });
    } else {
      const ch = CHARACTERS[this.archiveCharId] || CHARACTERS.xiayin;
      const spriteSrc = ch.sprites?.[this.archiveExpr] || ch.sprites?.normal || '';

      this.modalBody.innerHTML = `
        ${tabs}
        <div class="archive-layout" style="--archive-accent: ${ch.accent}">
          <div class="archive-stage">
            <img src="${esc(spriteSrc)}" alt="${esc(ch.name)}" class="archive-sprite" id="archive-sprite-img" />
            <div class="archive-char-switch">
              <button type="button" class="archive-pill ${this.archiveCharId === 'xiayin' ? 'is-active' : ''}" data-char="xiayin" style="--pill-c:#E87A5D">林夏音</button>
              <button type="button" class="archive-pill ${this.archiveCharId === 'ri' ? 'is-active' : ''}" data-char="ri" style="--pill-c:#6B8FD4">白川璃</button>
            </div>
          </div>
          <div class="archive-info">
            <div class="archive-jp">${esc(ch.jpName)} · ${esc(ch.romaji)}</div>
            <h3 class="archive-name">${esc(ch.name)}</h3>
            <div class="archive-role">${esc(ch.role)}</div>
            <div class="archive-specs">
              <div><span>生日</span><strong>${esc(ch.birthday)}</strong></div>
              <div><span>身高</span><strong>${esc(ch.height)}</strong></div>
              <div><span>声音演出</span><strong>${esc(ch.cv)}</strong></div>
              <div class="archive-likes"><span>喜爱之物</span><strong>${esc(ch.likes)}</strong></div>
            </div>
            <p class="archive-bio">${esc(ch.bio)}</p>
            <div class="archive-section-label">差分表情预览</div>
            <div class="archive-expr-row">
              ${ch.expressions
                .map(
                  (ex) => `
                <button type="button" class="expr-btn ${this.archiveExpr === ex.id ? 'is-active' : ''}" data-expr="${esc(ex.id)}">
                  ${esc(ex.label)}
                </button>
              `
                )
                .join('')}
            </div>
            <div class="archive-voice-card">
              <div class="archive-voice-quote">
                <div class="avq-jp">「${esc(ch.sampleQuote)}」</div>
                <div class="avq-zh">${esc(ch.sampleQuoteZh)}</div>
              </div>
              <button type="button" class="primary-gold-btn" id="btn-play-sample-voice">
                🔊 播放语音试听
              </button>
            </div>
          </div>
        </div>
      `;

      this.modalBody.querySelectorAll('[data-char]').forEach((b) => {
        b.addEventListener('click', () => {
          this.archiveCharId = b.dataset.char;
          this.archiveExpr = 'normal';
          this._renderGallery();
        });
      });
      this.modalBody.querySelectorAll('[data-expr]').forEach((b) => {
        b.addEventListener('click', () => {
          this.archiveExpr = b.dataset.expr;
          this._renderGallery();
        });
      });
      this.modalBody.querySelector('#btn-play-sample-voice')?.addEventListener('click', () => {
        this.audio.unlock();
        this.audio.playVoice(ch.sampleVoice, ch.id, { force: true });
      });
    }

    this.modalBody.querySelectorAll('[data-gtab]').forEach((b) => {
      b.addEventListener('click', () => {
        this.galleryTab = b.dataset.gtab;
        this._renderGallery();
      });
    });
  }

  openLightbox(index) {
    if (!this.lightboxItems.length) return;
    this.lightboxIndex = (index + this.lightboxItems.length) % this.lightboxItems.length;
    const item = this.lightboxItems[this.lightboxIndex];
    attachImageFallback(this.lightboxImg, item.fallbackSrc);
    this.lightboxImg.src = item.src;
    this.lightboxTitle.textContent = item.title;
    this.lightboxJp.textContent = item.jpTitle || '';
    this.lightboxCaption.textContent = item.caption || '';
    this.lightboxCounter.textContent = `${this.lightboxIndex + 1} / ${this.lightboxItems.length}`;
    this.lightbox.classList.add('is-visible');
  }

  _stepLightbox(delta) {
    if (this.lightboxIndex < 0) return;
    this.openLightbox(this.lightboxIndex + delta);
  }

  closeLightbox() {
    this.lightboxIndex = -1;
    this.lightbox.classList.remove('is-visible');
  }

  // ---- Modal 4: 9-Track Music Room + Live AnalyserNode Visualizer ----

  openMusicRoom() {
    const currentIdx = BGM_TRACKS.findIndex((t) => t.id === this.audio.currentBgmId);
    this.musicIndex = currentIdx >= 0 ? currentIdx : 0;
    this._openModal('music', '音乐鉴赏室', `ORIGINAL SOUNDTRACK · ${BGM_TRACKS.length} TRACKS`, true);
    this._renderMusicRoom();
    this._startMusicVisualizer();
  }

  _musicStep(delta) {
    this.musicIndex = (this.musicIndex + delta + BGM_TRACKS.length) % BGM_TRACKS.length;
    const track = BGM_TRACKS[this.musicIndex];
    this.audio.unlock();
    this.audio.playBGM(track.id, 450, { restart: true });
    this._renderMusicRoom();
  }

  _renderMusicRoom() {
    const track = BGM_TRACKS[this.musicIndex];
    const isPlaying = this.audio.currentBgmId === track.id && !this.audio.isBGMPaused();
    const barsHTML = Array.from({ length: 32 }, () => `<span class="spec-bar"></span>`).join('');

    this.modalBody.innerHTML = `
      <div class="music-layout">
        <div class="music-list">
          ${BGM_TRACKS.map(
            (t, i) => `
            <button type="button" class="music-track-row ${i === this.musicIndex ? 'is-active' : ''} ${this.audio.currentBgmId === t.id ? 'is-current' : ''}" data-midx="${i}">
              <span class="mt-num">${String(i + 1).padStart(2, '0')}</span>
              <span class="mt-info">
                <span class="mt-title">${esc(t.title)}</span>
                <span class="mt-jp">${esc(t.jpTitle)}</span>
              </span>
              <span class="mt-bpm">${esc(t.key)}</span>
            </button>
          `
          ).join('')}
        </div>
        <div class="music-player-panel">
          <div class="music-now-badge">NOW PLAYING · TRACK ${String(this.musicIndex + 1).padStart(2, '0')}</div>
          <h3 class="music-track-title">${esc(track.title)}</h3>
          <div class="music-track-jp">${esc(track.jpTitle)}</div>
          <div class="music-meta-pills">
            <span>BPM ${esc(track.bpm)}</span>
            <span>${esc(track.key)}</span>
            <span>${esc(track.mood)}</span>
          </div>
          <div class="spectrum-box" id="music-spectrum">${barsHTML}</div>
          <div class="music-seek-wrap">
            <input type="range" id="music-seek" class="vn-slider" min="0" max="1000" value="0" aria-label="播放进度" />
            <div class="music-time-row">
              <span id="music-cur-time">00:00</span>
              <span id="music-dur-time">00:00</span>
            </div>
          </div>
          <div class="music-controls">
            <button type="button" class="ghost-btn" id="music-prev">⏮ 上一首</button>
            <button type="button" class="primary-gold-btn" id="music-play">${isPlaying ? '⏸ 暂停' : '▶ 播放'}</button>
            <button type="button" class="ghost-btn" id="music-next">⏭ 下一首</button>
            <button type="button" class="ghost-btn ${this.audio.bgmLoop ? 'is-toggled' : ''}" id="music-loop">
              ${this.audio.bgmLoop ? '🔂 单曲循环' : '↻ 列表顺序'}
            </button>
          </div>
          <div class="music-liner">
            <div class="music-liner-label">作曲家手记 · LINER NOTES</div>
            <p>${esc(track.linerNote)}</p>
          </div>
        </div>
      </div>
    `;

    this.modalBody.querySelectorAll('[data-midx]').forEach((b) => {
      b.addEventListener('click', () => {
        this.musicIndex = Number(b.dataset.midx);
        this.audio.unlock();
        this.audio.playBGM(BGM_TRACKS[this.musicIndex].id, 400, { restart: true });
        this._renderMusicRoom();
      });
    });
    this.modalBody.querySelector('#music-prev')?.addEventListener('click', () => this._musicStep(-1));
    this.modalBody.querySelector('#music-next')?.addEventListener('click', () => this._musicStep(1));
    this.modalBody.querySelector('#music-play')?.addEventListener('click', () => {
      this.audio.unlock();
      if (this.audio.currentBgmId !== track.id) {
        this.audio.playBGM(track.id, 300);
      } else if (this.audio.isBGMPaused()) {
        this.audio.resumeBGM();
      } else {
        this.audio.pauseBGM();
      }
      this._renderMusicRoom();
    });
    this.modalBody.querySelector('#music-loop')?.addEventListener('click', () => {
      this.audio.setBGMLoop(!this.audio.bgmLoop);
      this._renderMusicRoom();
    });
    const seek = this.modalBody.querySelector('#music-seek');
    seek?.addEventListener('input', () => {
      this.audio.seekBGM(Number(seek.value) / 1000);
    });
  }

  _startMusicVisualizer() {
    this._stopMusicVisualizer();
    const fmt = (sec) => {
      const s = Math.max(0, Math.floor(sec || 0));
      return `${String(Math.floor(s / 60)).padStart(2, '0')}:${String(s % 60).padStart(2, '0')}`;
    };
    const tick = () => {
      if (this.activeModal !== 'music') return;
      const spec = document.getElementById('music-spectrum');
      if (spec) {
        const bars = spec.children;
        const data = this.audio.getSpectrumData(bars.length);
        for (let i = 0; i < bars.length; i++) {
          bars[i].style.transform = `scaleY(${Math.max(0.06, data[i]).toFixed(3)})`;
        }
      }
      const prog = this.audio.getBGMProgress();
      const seek = document.getElementById('music-seek');
      if (seek && document.activeElement !== seek) {
        seek.value = String(Math.round(prog.ratio * 1000));
      }
      const curEl = document.getElementById('music-cur-time');
      const durEl = document.getElementById('music-dur-time');
      if (curEl) curEl.textContent = fmt(prog.current);
      if (durEl) durEl.textContent = fmt(prog.duration);
      this.musicRaf = requestAnimationFrame(tick);
    };
    this.musicRaf = requestAnimationFrame(tick);
  }

  _stopMusicVisualizer() {
    if (this.musicRaf) {
      cancelAnimationFrame(this.musicRaf);
      this.musicRaf = null;
    }
  }

  // ---- Modal 5: 12 Steam Achievements Cabinet ----

  openAchievements() {
    const prog = this.achievements.getProgress();
    this._openModal(
      'achievements',
      '成就殿堂',
      `STEAM ACHIEVEMENTS · 已达成 ${prog.unlocked} / ${prog.total}`,
      true
    );
    const pct = Math.round(prog.ratio * 100);
    this.modalBody.innerHTML = `
      <div class="ach-progress-card">
        <div class="ach-progress-head">
          <span>潮见町回忆收集度</span>
          <strong>${prog.unlocked} / ${prog.total} (${pct}%)</strong>
        </div>
        <div class="ach-progress-bar"><div class="ach-progress-fill" style="width:${pct}%"></div></div>
      </div>
      <div class="ach-grid">
        ${ACHIEVEMENTS.map((a) => {
          const unlocked = this.storage.isAchievementUnlocked(a.id);
          const hidden = a.secret && !unlocked;
          return `
            <div class="ach-card ${unlocked ? 'is-unlocked' : 'is-locked'} route-${esc(a.route)}">
              <div class="ach-icon">${unlocked ? esc(a.icon) : '◌'}</div>
              <div class="ach-meta">
                <div class="ach-title">${hidden ? '隐藏成就' : esc(a.title)}</div>
                <div class="ach-jp">${hidden ? 'シークレット' : esc(a.jpTitle)}</div>
                <div class="ach-desc">${hidden ? '达成两位女主真结局后揭晓秘密' : esc(a.description)}</div>
              </div>
              <div class="ach-state">${unlocked ? '已达成' : '未解锁'}</div>
            </div>
          `;
        }).join('')}
      </div>
    `;
  }

  // ---- Modal 6: Route Flowchart / Chapter Jump ----

  openFlowchart() {
    this._openModal(
      'flowchart',
      '章节流程',
      'ROUTE FLOWCHART · 点击已解锁章节即可直接跳转阅读',
      true
    );
    const colW = 152;
    const rowH = 112;
    const padX = 28;
    const padY = 24;
    const nodeW = 132;
    const nodeH = 72;
    const totalW = padX * 2 + colW * 9;
    const totalH = padY * 2 + rowH * 3;

    const getCenter = (ch) => ({
      x: padX + ch.col * colW + nodeW / 2,
      y: padY + ch.row * rowH + nodeH / 2,
    });

    const linesSVG = [];
    for (const ch of CHAPTERS) {
      const from = getCenter(ch);
      for (const targetId of ch.next || []) {
        const target = CHAPTERS.find((c) => c.id === targetId);
        if (!target) continue;
        const to = getCenter(target);
        const mx = (from.x + to.x) / 2;
        const active =
          this.storage.isChapterUnlocked(ch) && this.storage.isChapterUnlocked(target);
        linesSVG.push(
          `<path d="M ${from.x} ${from.y} C ${mx} ${from.y}, ${mx} ${to.y}, ${to.x} ${to.y}" class="flow-edge ${active ? 'is-active' : ''} route-${esc(target.route)}" />`
        );
      }
    }

    const nodesHTML = CHAPTERS.map((ch) => {
      const unlocked = this.storage.isChapterUnlocked(ch);
      const completed = ch.endingId ? this.storage.isEndingUnlocked(ch.endingId) : false;
      const x = padX + ch.col * colW;
      const y = padY + ch.row * rowH;
      return `
        <button type="button"
          class="flowchart-node route-${esc(ch.route)} ${unlocked ? 'is-unlocked' : 'is-locked'} ${completed ? 'is-cleared' : ''}"
          style="left:${x}px;top:${y}px;width:${nodeW}px;height:${nodeH}px;"
          data-chid="${esc(ch.id)}"
          ${unlocked ? '' : 'disabled'}>
          <div class="fn-code">${esc(ch.code)} ${completed ? '★' : ''}</div>
          <div class="fn-title">${unlocked ? esc(ch.title) : '未解锁'}</div>
          <div class="fn-date">${unlocked ? esc(ch.date) : '—'}</div>
        </button>
      `;
    }).join('');

    this.modalBody.innerHTML = `
      <div class="flowchart-legend">
        <span class="leg-item leg-common">共通线</span>
        <span class="leg-item leg-xiayin">林夏音线</span>
        <span class="leg-item leg-ri">白川璃线</span>
        <span class="leg-item leg-normal">普通结局</span>
        <span class="leg-item leg-true">隐藏终章（双女主真结局通关后解锁）</span>
      </div>
      <div class="flowchart-scroll">
        <div class="flowchart-canvas" style="width:${totalW}px;height:${totalH}px;">
          <svg class="flowchart-svg" viewBox="0 0 ${totalW} ${totalH}" width="${totalW}" height="${totalH}">
            ${linesSVG.join('')}
          </svg>
          ${nodesHTML}
        </div>
      </div>
    `;

    this.modalBody.querySelectorAll('.flowchart-node.is-unlocked').forEach((btn) => {
      btn.addEventListener('click', () => {
        const ch = CHAPTERS.find((c) => c.id === btn.dataset.chid);
        if (!ch) return;
        const doJump = () => {
          this.closeModal();
          this.engine.jumpFromFlowchart(ch);
        };
        if (this.engine?.state.mode === 'game') {
          this.confirm(`确定跳转至《${ch.code} · ${ch.title}》吗？当前未保存进度将被替换。`, doJump);
        } else {
          doJump();
        }
      });
    });
  }

  // ---- Modal 7: Tabbed Settings ----

  openSettings(tab = 'audio') {
    this.settingsTab = tab;
    this._openModal('settings', '系统设置', 'PREFERENCES · 音频、配音字幕与阅读体验', false);
    this._renderSettings();
  }

  _renderSettings() {
    const s = this.storage.settings;
    const tabs = `
      <div class="modal-toolbar-row">
        <div class="modal-tabs-inline">
          <button type="button" class="modal-tab-btn ${this.settingsTab === 'audio' ? 'is-active' : ''}" data-stab="audio">音频与配音</button>
          <button type="button" class="modal-tab-btn ${this.settingsTab === 'display' ? 'is-active' : ''}" data-stab="display">显示与文本</button>
        </div>
      </div>
    `;

    const sliderRow = (id, label, value, min, max, step, display) => `
      <div class="set-row">
        <div class="set-label">${label}</div>
        <div class="set-control">
          <input type="range" id="${id}" class="vn-slider" min="${min}" max="${max}" step="${step}" value="${value}" />
          <span class="set-val" id="${id}-val">${display}</span>
        </div>
      </div>
    `;
    const toggleRow = (id, label, desc, checked) => `
      <div class="set-row">
        <div class="set-label">
          <div>${label}</div>
          ${desc ? `<small>${desc}</small>` : ''}
        </div>
        <button type="button" class="vn-toggle ${checked ? 'is-on' : ''}" id="${id}" role="switch" aria-checked="${checked}">
          <span class="vn-toggle-knob"></span>
          <span class="vn-toggle-txt">${checked ? '开启' : '关闭'}</span>
        </button>
      </div>
    `;

    if (this.settingsTab === 'audio') {
      this.modalBody.innerHTML = `
        ${tabs}
        <div class="settings-panel">
          ${sliderRow('s-master', '主音量', s.masterVol, 0, 1, 0.01, `${Math.round(s.masterVol * 100)}%`)}
          ${sliderRow('s-bgm', '背景音乐 (BGM)', s.bgmVol, 0, 1, 0.01, `${Math.round(s.bgmVol * 100)}%`)}
          ${sliderRow('s-amb', '环境音 (海风 / 蝉鸣 / 雨声)', s.ambVol, 0, 1, 0.01, `${Math.round(s.ambVol * 100)}%`)}
          ${sliderRow('s-sfx', '界面与剧情音效 (SFX)', s.sfxVol, 0, 1, 0.01, `${Math.round(s.sfxVol * 100)}%`)}
          ${sliderRow('s-voice', '角色配音音量 (JP Voice)', s.voiceVol, 0, 1, 0.01, `${Math.round(s.voiceVol * 100)}%`)}
          <div class="set-divider"></div>
          ${toggleRow('s-vo-xiayin', '林夏音 日语配音', 'CV: AI Voice · 明るく温かい', s.voiceXiayin !== false)}
          ${toggleRow('s-vo-ri', '白川璃 日语配音', 'CV: AI Voice · 静かで透き通る', s.voiceRi !== false)}
          ${toggleRow('s-interrupt', '切换对白时中断上一句语音', '关闭后可让上一句配音自然收尾', s.interruptVoice !== false)}
          ${toggleRow('s-jp-sub', '显示日文双语字幕', '在中文对白下方柔和显示原声日语台词', s.showJpSubtitle !== false)}
        </div>
      `;

      const wireVol = (id, key) => {
        const el = this.modalBody.querySelector(`#${id}`);
        const valEl = this.modalBody.querySelector(`#${id}-val`);
        el?.addEventListener('input', () => {
          const v = Number(el.value);
          this.storage.updateSetting(key, v);
          this.audio.applyVolumes();
          if (valEl) valEl.textContent = `${Math.round(v * 100)}%`;
        });
      };
      wireVol('s-master', 'masterVol');
      wireVol('s-bgm', 'bgmVol');
      wireVol('s-amb', 'ambVol');
      wireVol('s-sfx', 'sfxVol');
      wireVol('s-voice', 'voiceVol');

      const wireToggle = (id, key, onAfter) => {
        const btn = this.modalBody.querySelector(`#${id}`);
        btn?.addEventListener('click', () => {
          const next = !this.storage.settings[key];
          this.storage.updateSetting(key, next);
          btn.classList.toggle('is-on', next);
          btn.setAttribute('aria-checked', String(next));
          btn.querySelector('.vn-toggle-txt').textContent = next ? '开启' : '关闭';
          onAfter?.(next);
        });
      };
      wireToggle('s-vo-xiayin', 'voiceXiayin');
      wireToggle('s-vo-ri', 'voiceRi');
      wireToggle('s-interrupt', 'interruptVoice');
      wireToggle('s-jp-sub', 'showJpSubtitle', (next) => {
        if (this.engine?.state.currentLine) {
          this.dialogueJp.textContent = next ? this.engine.state.currentLine.jp || '' : '';
          this.dialogueJp.classList.toggle('is-hidden', !next || !this.engine.state.currentLine.jp);
        }
      });
    } else {
      const speedLabel = s.textSpeed >= 115 ? '瞬间显示' : `${s.textSpeed} 字/秒`;
      this.modalBody.innerHTML = `
        ${tabs}
        <div class="settings-panel">
          ${sliderRow('s-speed', '文字显示速度', s.textSpeed, 15, 120, 1, speedLabel)}
          ${sliderRow('s-auto', '自动播放停顿（等待语音结束后）', s.autoDelay, 600, 4500, 100, `${(s.autoDelay / 1000).toFixed(1)} 秒`)}
          <div class="set-row">
            <div class="set-label">快进模式范围</div>
            <div class="set-seg">
              <button type="button" class="seg-btn ${s.skipMode === 'read' ? 'is-active' : ''}" data-skip="read">仅已读文本</button>
              <button type="button" class="seg-btn ${s.skipMode === 'all' ? 'is-active' : ''}" data-skip="all">全部文本</button>
            </div>
          </div>
          <div class="set-row">
            <div class="set-label">
              <div>全屏显示 (F11)</div>
              <small>沉浸式 16:9 海岸剧场视图</small>
            </div>
            <button type="button" class="ghost-btn" id="s-fullscreen">${document.fullscreenElement ? '退出全屏' : '进入全屏'}</button>
          </div>
          <div class="set-divider"></div>
          ${toggleRow('s-unlock-all', '解锁全章节预览 (审阅模式)', '开启后可在章节流程图中任意跳转体验全部路线', Boolean(s.unlockAllChapters))}
          <div class="set-row">
            <div class="set-label">
              <div>重置已读记录 / 全部数据</div>
              <small>清除全部数据将删除存档、画廊解锁与成就</small>
            </div>
            <div class="set-danger-btns">
              <button type="button" class="ghost-btn" id="s-reset-read">重置已读</button>
              <button type="button" class="ghost-btn is-danger" id="s-reset-all">清空全部数据</button>
            </div>
          </div>
        </div>
      `;

      const sp = this.modalBody.querySelector('#s-speed');
      const spVal = this.modalBody.querySelector('#s-speed-val');
      sp?.addEventListener('input', () => {
        const v = Number(sp.value);
        this.storage.updateSetting('textSpeed', v);
        if (spVal) spVal.textContent = v >= 115 ? '瞬间显示' : `${v} 字/秒`;
      });

      const au = this.modalBody.querySelector('#s-auto');
      const auVal = this.modalBody.querySelector('#s-auto-val');
      au?.addEventListener('input', () => {
        const v = Number(au.value);
        this.storage.updateSetting('autoDelay', v);
        if (auVal) auVal.textContent = `${(v / 1000).toFixed(1)} 秒`;
      });

      this.modalBody.querySelectorAll('[data-skip]').forEach((b) => {
        b.addEventListener('click', () => {
          this.storage.updateSetting('skipMode', b.dataset.skip);
          this._renderSettings();
        });
      });

      this.modalBody.querySelector('#s-fullscreen')?.addEventListener('click', () => {
        this.toggleFullscreen();
        setTimeout(() => this._renderSettings(), 160);
      });

      const unlockBtn = this.modalBody.querySelector('#s-unlock-all');
      unlockBtn?.addEventListener('click', () => {
        const next = !this.storage.settings.unlockAllChapters;
        this.storage.updateSetting('unlockAllChapters', next);
        unlockBtn.classList.toggle('is-on', next);
        unlockBtn.querySelector('.vn-toggle-txt').textContent = next ? '开启' : '关闭';
        this.showNotice(next ? '已开启全章节预览模式' : '已恢复常规章节解锁规则');
      });

      this.modalBody.querySelector('#s-reset-read')?.addEventListener('click', () => {
        this.confirm('确定清空已读对白标记吗？存档与画廊不受影响。', () => {
          this.storage.resetReadData();
          this.showNotice('已清空已读记录');
        });
      });
      this.modalBody.querySelector('#s-reset-all')?.addEventListener('click', () => {
        this.confirm('确定清空全部存档、CG 画廊、结局与成就记录吗？此操作不可撤销。', () => {
          this.storage.resetAllData();
          this.showNotice('已重置全部数据');
          this.refreshTitleScreen();
        });
      });
    }

    this.modalBody.querySelectorAll('[data-stab]').forEach((b) => {
      b.addEventListener('click', () => {
        this.settingsTab = b.dataset.stab;
        this._renderSettings();
      });
    });
  }

  toggleFullscreen() {
    if (window.steamBridge?.toggleFullscreen) {
      window.steamBridge.toggleFullscreen();
      return;
    }
    if (!document.fullscreenElement) {
      document.documentElement.requestFullscreen?.().catch(() => {});
    } else {
      document.exitFullscreen?.().catch(() => {});
    }
  }

  // ---- Credits Roll & Ending Summary ----

  showCredits(endingInfo, onComplete) {
    this.creditsDone = onComplete;
    const html = [
      `<div class="cred-hero">
        <div class="cred-jp">${esc(GAME_META.jpTitle)}</div>
        <h2 class="cred-title">${esc(GAME_META.title)}</h2>
        <div class="cred-sub">${esc(endingInfo.title)} · ${esc(endingInfo.subtitle)}</div>
      </div>`,
      ...CREDITS_SECTIONS.map(
        (sec) => `
        <div class="cred-section">
          <div class="cred-heading">${esc(sec.heading)}</div>
          ${sec.items
            .map(
              ([k, v]) => `
            <div class="cred-pair">
              <span class="cred-k">${esc(k)}</span>
              <span class="cred-v">${esc(v)}</span>
            </div>
          `
            )
            .join('')}
        </div>
      `
      ),
      `<div class="cred-fin">
        <div class="cred-fin-line">Thank you for playing</div>
        <div class="cred-fin-stamp">潮見町郵便局 · ${esc(GAME_META.stampDate)}</div>
      </div>`,
    ].join('');

    this.creditsTrack.innerHTML = html;
    this.creditsTrack.style.transform = 'translateY(100%)';
    this.showScreen('credits');

    const startTime = performance.now();
    const duration = 26000;
    const stageH = this.screens.credits.clientHeight || 720;
    const totalScroll = this.creditsTrack.scrollHeight + stageH * 1.15;

    const animate = (now) => {
      if (this.activeScreen !== 'credits') return;
      const p = Math.min(1, (now - startTime) / duration);
      const y = stageH - totalScroll * p;
      this.creditsTrack.style.transform = `translateY(${y}px)`;
      if (p < 1) {
        this.creditsRaf = requestAnimationFrame(animate);
      } else {
        this.skipCredits();
      }
    };
    this.creditsRaf = requestAnimationFrame(animate);
  }

  skipCredits() {
    if (this.activeScreen !== 'credits') return;
    cancelAnimationFrame(this.creditsRaf);
    const cb = this.creditsDone;
    this.creditsDone = null;
    cb?.();
  }

  showEndingSummary(info) {
    this.endingCard.style.setProperty('--end-accent', info.accent || '#D4AF6A');
    this.endingTitle.textContent = info.title || '夏末的星轨邮局';
    this.endingSubtitle.textContent = info.subtitle || 'Ending';
    const ach = this.achievements.getProgress();
    const cgCount = EVENT_CGS.filter((c) => this.storage.isCGUnlocked(c.id)).length;
    this.endingMeta.innerHTML = `
      <span>本次游玩时长：${esc(formatPlayTime(info.playTimeSec))}</span>
      <span>珍藏 CG：${cgCount} / ${EVENT_CGS.length}</span>
      <span>成就达成：${ach.unlocked} / ${ach.total}</span>
      <span>已解锁结局：${this.storage.meta.unlockedEndings.length} / 4</span>
    `;
    const canSecret = this.storage.isSecretEpilogueUnlocked() && info.id !== 'end_true_epilogue';
    this.endingSecretNotice.classList.toggle('is-hidden', !info.secretJustUnlocked);
    this.btnEndingSecret.classList.toggle('is-hidden', !canSecret);
    this.showScreen('ending');
  }

  hideEndingAndCredits() {
    cancelAnimationFrame(this.creditsRaf);
    this.creditsDone = null;
  }
}
