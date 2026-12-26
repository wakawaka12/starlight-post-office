/**
 * Audio Engine: Dual-Deck BGM/Ambience Crossfader, SFX Pool,
 * Japanese Voice Channel (with per-character toggles & Auto-mode sync),
 * and WebAudio AnalyserNode Spectrum Visualizer.
 */

import {
  AMBIENCE_TRACKS,
  SFX_TRACKS,
  getBGMTrack,
  getVoicePath,
} from './data/manifest.js';

export class AudioEngine {
  constructor(storage) {
    this.storage = storage;
    this.ctx = null;
    this.masterGain = null;
    this.bgmGain = null;
    this.analyser = null;
    this.useWebAudioForBGM = false;
    this.freqData = null;

    // Dual HTML5 decks for smooth crossfade
    this.bgmDecks = [this._createDeck(true), this._createDeck(true)];
    this.activeBgmDeck = 0;
    this.currentBgmId = null;
    this.bgmFadeTimer = null;
    this.bgmLoopTimer = null;
    this._loopRelayLock = false;
    this.bgmLoop = true;
    this.bgmEndedCallback = null;
    this.musicRoomOverride = false;

    this.ambDecks = [this._createDeck(true), this._createDeck(true)];
    this.activeAmbDeck = 0;
    this.currentAmbId = null;
    this.ambFadeTimer = null;

    // Dedicated Japanese Voice channel
    this.voiceAudio = this._createDeck(false);
    this.lastVoice = null; // { voiceId, who, src }
    this.voicePlaying = false;
    this.voiceToken = 0;
    this.voiceListeners = new Set();
    this._voiceWaiters = [];

    // SFX pool cache
    this.sfxCache = new Map();

    // Deferred BGM if browser blocked autoplay before first gesture
    this.pendingBgm = null;
    this.pendingAmb = null;
    this.unlocked = false;

    // Bind deck events
    this.bgmDecks.forEach((deck, idx) => {
      deck.addEventListener('ended', () => {
        if (idx === this.activeBgmDeck && !deck.loop && this.bgmEndedCallback) {
          this.bgmEndedCallback();
        }
      });
    });

    this.voiceAudio.addEventListener('playing', () => {
      this._setVoicePlaying(true);
    });
    this.voiceAudio.addEventListener('ended', () => {
      this._setVoicePlaying(false);
    });
    this.voiceAudio.addEventListener('pause', () => {
      if (this.voiceAudio.ended || this.voiceAudio.currentTime === 0) {
        this._setVoicePlaying(false);
      }
    });
    this.voiceAudio.addEventListener('error', () => {
      this._setVoicePlaying(false);
    });

    // Attach unlock listener on first user interaction
    const unlockOnce = () => {
      this.unlock();
      window.removeEventListener('pointerdown', unlockOnce, true);
      window.removeEventListener('keydown', unlockOnce, true);
    };
    window.addEventListener('pointerdown', unlockOnce, true);
    window.addEventListener('keydown', unlockOnce, true);
  }

  _createDeck(loop) {
    const el = new Audio();
    el.preload = 'auto';
    el.loop = loop;
    el.crossOrigin = 'anonymous';
    el.volume = 0;
    el.dataset.targetGain = '0';
    return el;
  }

  _ensureAudioContext() {
    if (this.ctx) return this.ctx;
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    if (!AudioCtx) return null;
    try {
      this.ctx = new AudioCtx();
      this.masterGain = this.ctx.createGain();
      this.bgmGain = this.ctx.createGain();
      this.analyser = this.ctx.createAnalyser();
      this.analyser.fftSize = 128;
      this.analyser.smoothingTimeConstant = 0.82;
      this.freqData = new Uint8Array(this.analyser.frequencyBinCount);

      this.bgmGain.connect(this.analyser);
      this.analyser.connect(this.masterGain);
      this.masterGain.connect(this.ctx.destination);

      // Connect BGM decks through WebAudio for live spectrum visualization
      try {
        for (const deck of this.bgmDecks) {
          const srcNode = this.ctx.createMediaElementSource(deck);
          srcNode.connect(this.bgmGain);
        }
        this.useWebAudioForBGM = true;
      } catch (err) {
        console.debug('[Audio] MediaElementSource unavailable, falling back to element volume:', err);
        this.useWebAudioForBGM = false;
      }
      this.applyVolumes();
    } catch (err) {
      console.debug('[Audio] AudioContext init skipped:', err);
    }
    return this.ctx;
  }

  unlock() {
    this.unlocked = true;
    const ctx = this._ensureAudioContext();
    if (ctx && ctx.state === 'suspended') {
      ctx.resume().catch(() => {});
    }
    this.applyVolumes();
    if (this.pendingBgm && !this.currentBgmId) {
      const { id, fade } = this.pendingBgm;
      this.pendingBgm = null;
      this.playBGM(id, fade);
    } else if (this.currentBgmId) {
      const deck = this.bgmDecks[this.activeBgmDeck];
      if (deck && deck.paused && !this._userPausedBgm && deck.src) {
        deck.play().catch(() => {});
      }
    }
    if (this.pendingAmb && !this.currentAmbId) {
      const { id, fade } = this.pendingAmb;
      this.pendingAmb = null;
      this.playAmbience(id, fade);
    }
  }

  _vol(channel) {
    const s = this.storage.settings;
    const master = Math.max(0, Math.min(1, Number(s.masterVol ?? 0.85)));
    const ch = Math.max(0, Math.min(1, Number(s[channel] ?? 1)));
    return master * ch;
  }

  applyVolumes() {
    if (this.masterGain && this.useWebAudioForBGM) {
      this.masterGain.gain.value = 1;
      this.bgmGain.gain.value = 1;
    }
    // Scale currently playing BGM deck
    const bgmDeck = this.bgmDecks[this.activeBgmDeck];
    if (bgmDeck && bgmDeck.dataset.active === '1') {
      bgmDeck.volume = this._vol('bgmVol');
    }
    // Scale currently playing Ambience deck
    const ambDeck = this.ambDecks[this.activeAmbDeck];
    if (ambDeck && ambDeck.dataset.active === '1') {
      ambDeck.volume = this._vol('ambVol');
    }
    // Scale active Voice deck
    this.voiceAudio.volume = this._vol('voiceVol');
  }

  // ---- BGM Crossfade Engine ----

  playBGM(id, fadeMs = 900, options = {}) {
    if (!id) {
      this.stopBGM(fadeMs);
      return;
    }
    const track = getBGMTrack(id);
    if (!track) {
      console.debug('[Audio] Unknown BGM id:', id);
      return;
    }
    this._userPausedBgm = false;
    const forceRestart = Boolean(options.restart);
    if (this.currentBgmId === id && !forceRestart) {
      const curr = this.bgmDecks[this.activeBgmDeck];
      if (curr.paused && this.unlocked) {
        curr.play().catch(() => {});
      }
      return;
    }

    this.storage.markBGMHeard(id);
    const oldDeck = this.bgmDecks[this.activeBgmDeck];
    const nextIdx = 1 - this.activeBgmDeck;
    const newDeck = this.bgmDecks[nextIdx];

    this.activeBgmDeck = nextIdx;
    this.currentBgmId = id;

    clearInterval(this.bgmFadeTimer);
    this.bgmFadeTimer = null;
    this._loopRelayLock = false;
    oldDeck.dataset.active = '0';
    newDeck.dataset.active = '1';
    newDeck.loop = this.bgmLoop;
    newDeck.src = track.src;
    newDeck.currentTime = 0;
    const targetVol = this._vol('bgmVol');
    newDeck.volume = fadeMs > 0 ? 0 : targetVol;

    const startPlay = () => {
      newDeck.play().catch((err) => {
        console.debug('[Audio] BGM play deferred/missing:', track.src, err?.message || err);
        if (!this.unlocked) {
          this.pendingBgm = { id, fade: fadeMs };
          this.currentBgmId = null;
        }
      });
    };
    startPlay();
    this._startBgmLoopRelay();

    if (fadeMs <= 0) {
      oldDeck.pause();
      oldDeck.volume = 0;
      newDeck.volume = this._vol('bgmVol');
      return;
    }

    const startOldVol = oldDeck.volume;
    const startTime = performance.now();
    this.bgmFadeTimer = setInterval(() => {
      const p = Math.min(1, (performance.now() - startTime) / fadeMs);
      const curTarget = this._vol('bgmVol');
      // 等功率正弦交叉淡化曲线，避免切歌中段声音能量塌陷
      const outGain = Math.cos(p * Math.PI * 0.5);
      const inGain = Math.sin(p * Math.PI * 0.5);
      oldDeck.volume = Math.max(0, startOldVol * outGain);
      newDeck.volume = Math.max(0, curTarget * inGain);
      if (p >= 1) {
        clearInterval(this.bgmFadeTimer);
        this.bgmFadeTimer = null;
        oldDeck.pause();
        oldDeck.volume = 0;
      }
    }, 30);
  }

  _startBgmLoopRelay() {
    if (this.bgmLoopTimer) return;
    this.bgmLoopTimer = setInterval(() => {
      if (
        !this.bgmLoop ||
        !this.currentBgmId ||
        this._userPausedBgm ||
        this._loopRelayLock ||
        this.bgmFadeTimer
      ) {
        return;
      }
      const activeDeck = this.bgmDecks[this.activeBgmDeck];
      if (!activeDeck || activeDeck.paused || !activeDeck.src) return;
      const dur = activeDeck.duration;
      const cur = activeDeck.currentTime;
      if (!Number.isFinite(dur) || dur <= 12) return;
      // 距离曲尾 <= 2.6s 时在另一条 Audio Deck 提前接力淡入，彻底消灭 EOF 回绕断音
      if (dur - cur <= 2.6) {
        this._triggerBgmLoopRelay();
      }
    }, 200);
  }

  _stopBgmLoopRelay() {
    if (this.bgmLoopTimer) {
      clearInterval(this.bgmLoopTimer);
      this.bgmLoopTimer = null;
    }
    this._loopRelayLock = false;
  }

  _triggerBgmLoopRelay() {
    const oldDeck = this.bgmDecks[this.activeBgmDeck];
    const nextIdx = 1 - this.activeBgmDeck;
    const newDeck = this.bgmDecks[nextIdx];
    if (!oldDeck || !newDeck || !oldDeck.src) return;

    this._loopRelayLock = true;
    const trackSrc = oldDeck.src;
    oldDeck.dataset.active = '0';
    newDeck.dataset.active = '1';
    newDeck.loop = this.bgmLoop;
    if (newDeck.src !== trackSrc) {
      newDeck.src = trackSrc;
    }
    newDeck.currentTime = 0;
    newDeck.volume = 0;
    this.activeBgmDeck = nextIdx;

    newDeck.play().catch(() => {
      // 接力播放失败则回退到原轨继续
      oldDeck.dataset.active = '1';
      newDeck.dataset.active = '0';
      this.activeBgmDeck = 1 - nextIdx;
      this._loopRelayLock = false;
      return;
    });

    const relayMs = 2200;
    const startOldVol = oldDeck.volume;
    const startTime = performance.now();
    this.bgmFadeTimer = setInterval(() => {
      const p = Math.min(1, (performance.now() - startTime) / relayMs);
      const curTarget = this._vol('bgmVol');
      const outGain = Math.cos(p * Math.PI * 0.5);
      const inGain = Math.sin(p * Math.PI * 0.5);
      oldDeck.volume = Math.max(0, startOldVol * outGain);
      newDeck.volume = Math.max(0, curTarget * inGain);
      if (p >= 1) {
        clearInterval(this.bgmFadeTimer);
        this.bgmFadeTimer = null;
        oldDeck.pause();
        oldDeck.volume = 0;
        this._loopRelayLock = false;
      }
    }, 30);
  }

  stopBGM(fadeMs = 700) {
    clearInterval(this.bgmFadeTimer);
    this.bgmFadeTimer = null;
    this._stopBgmLoopRelay();
    this.currentBgmId = null;
    const deck = this.bgmDecks[this.activeBgmDeck];
    deck.dataset.active = '0';
    if (fadeMs <= 0) {
      deck.pause();
      deck.volume = 0;
      return;
    }
    const startVol = deck.volume;
    const startTime = performance.now();
    this.bgmFadeTimer = setInterval(() => {
      const p = Math.min(1, (performance.now() - startTime) / fadeMs);
      deck.volume = Math.max(0, startVol * (1 - p));
      if (p >= 1) {
        clearInterval(this.bgmFadeTimer);
        this.bgmFadeTimer = null;
        deck.pause();
        deck.volume = 0;
      }
    }, 30);
  }

  pauseBGM() {
    this._userPausedBgm = true;
    const deck = this.bgmDecks[this.activeBgmDeck];
    deck.pause();
  }

  resumeBGM() {
    this._userPausedBgm = false;
    this.unlock();
    const deck = this.bgmDecks[this.activeBgmDeck];
    if (deck.src) {
      deck.volume = this._vol('bgmVol');
      deck.play().catch(() => {});
    }
  }

  isBGMPaused() {
    const deck = this.bgmDecks[this.activeBgmDeck];
    return !this.currentBgmId || deck.paused;
  }

  setBGMLoop(loop) {
    this.bgmLoop = Boolean(loop);
    this.bgmDecks.forEach((d) => {
      d.loop = this.bgmLoop;
    });
  }

  setBGMEndedCallback(cb) {
    this.bgmEndedCallback = cb;
  }

  getBGMProgress() {
    const deck = this.bgmDecks[this.activeBgmDeck];
    const duration = Number.isFinite(deck.duration) ? deck.duration : 0;
    const current = Number.isFinite(deck.currentTime) ? deck.currentTime : 0;
    return {
      current,
      duration,
      ratio: duration > 0 ? Math.min(1, current / duration) : 0,
    };
  }

  seekBGM(ratio) {
    const deck = this.bgmDecks[this.activeBgmDeck];
    if (Number.isFinite(deck.duration) && deck.duration > 0) {
      deck.currentTime = Math.max(0, Math.min(1, ratio)) * deck.duration;
    }
  }

  /**
   * Returns normalized bar values (0..1) for the Music Room visualizer.
   * Uses real WebAudio AnalyserNode FFT when live; smoothly synthesizes a subtle
   * reactive fallback curve only if playback is active and WebAudio returns zeros.
   */
  getSpectrumData(barCount = 32) {
    const out = new Array(barCount).fill(0.05);
    const active = this.currentBgmId && !this.bgmDecks[this.activeBgmDeck].paused;
    if (!active) return out;

    let hasRealSignal = false;
    if (this.analyser && this.useWebAudioForBGM && this.freqData) {
      this.analyser.getByteFrequencyData(this.freqData);
      const binLimit = Math.min(this.freqData.length, 48);
      for (let i = 0; i < barCount; i++) {
        const idx = Math.floor((i / barCount) * binLimit);
        const val = this.freqData[idx] / 255;
        if (val > 0.01) hasRealSignal = true;
        out[i] = Math.max(0.06, Math.pow(val, 0.85));
      }
    }

    if (!hasRealSignal) {
      const t = performance.now() * 0.004;
      for (let i = 0; i < barCount; i++) {
        const wave =
          Math.sin(t * 1.4 + i * 0.42) * 0.25 +
          Math.sin(t * 0.7 - i * 0.21) * 0.2 +
          0.32;
        const arch = Math.sin((i / (barCount - 1)) * Math.PI);
        out[i] = Math.max(0.08, Math.min(0.92, wave * (0.35 + arch * 0.8)));
      }
    }
    return out;
  }

  // ---- Ambience Loop Engine ----

  playAmbience(id, fadeMs = 1100) {
    if (!id) {
      this.stopAmbience(fadeMs);
      return;
    }
    const src = AMBIENCE_TRACKS[id];
    if (!src) {
      console.debug('[Audio] Unknown ambience id:', id);
      return;
    }
    if (this.currentAmbId === id) return;

    const oldDeck = this.ambDecks[this.activeAmbDeck];
    const nextIdx = 1 - this.activeAmbDeck;
    const newDeck = this.ambDecks[nextIdx];

    this.activeAmbDeck = nextIdx;
    this.currentAmbId = id;

    clearInterval(this.ambFadeTimer);
    oldDeck.dataset.active = '0';
    newDeck.dataset.active = '1';
    newDeck.src = src;
    newDeck.loop = true;
    newDeck.volume = fadeMs > 0 ? 0 : this._vol('ambVol');
    newDeck.play().catch((err) => {
      console.debug('[Audio] Ambience play deferred/missing:', src, err?.message || err);
      if (!this.unlocked) {
        this.pendingAmb = { id, fade: fadeMs };
        this.currentAmbId = null;
      }
    });

    if (fadeMs <= 0) {
      oldDeck.pause();
      oldDeck.volume = 0;
      newDeck.volume = this._vol('ambVol');
      return;
    }

    const startOld = oldDeck.volume;
    const startTime = performance.now();
    this.ambFadeTimer = setInterval(() => {
      const p = Math.min(1, (performance.now() - startTime) / fadeMs);
      const target = this._vol('ambVol');
      oldDeck.volume = Math.max(0, startOld * (1 - p));
      newDeck.volume = Math.max(0, target * p);
      if (p >= 1) {
        clearInterval(this.ambFadeTimer);
        this.ambFadeTimer = null;
        oldDeck.pause();
        oldDeck.volume = 0;
      }
    }, 40);
  }

  stopAmbience(fadeMs = 800) {
    clearInterval(this.ambFadeTimer);
    this.currentAmbId = null;
    const deck = this.ambDecks[this.activeAmbDeck];
    deck.dataset.active = '0';
    if (fadeMs <= 0) {
      deck.pause();
      deck.volume = 0;
      return;
    }
    const startVol = deck.volume;
    const startTime = performance.now();
    this.ambFadeTimer = setInterval(() => {
      const p = Math.min(1, (performance.now() - startTime) / fadeMs);
      deck.volume = Math.max(0, startVol * (1 - p));
      if (p >= 1) {
        clearInterval(this.ambFadeTimer);
        this.ambFadeTimer = null;
        deck.pause();
        deck.volume = 0;
      }
    }, 40);
  }

  // ---- SFX Pool ----

  playSFX(id) {
    if (!id) return;
    const src = SFX_TRACKS[id];
    if (!src) {
      console.debug('[Audio] Unknown SFX id:', id);
      return;
    }
    const vol = this._vol('sfxVol');
    if (vol <= 0.001) return;

    let template = this.sfxCache.get(id);
    if (!template) {
      template = new Audio(src);
      template.preload = 'auto';
      this.sfxCache.set(id, template);
    }
    try {
      const inst = template.cloneNode();
      inst.volume = vol;
      inst.play().catch((err) => {
        console.debug('[Audio] SFX skipped:', src, err?.message || err);
      });
    } catch {
      template.volume = vol;
      template.currentTime = 0;
      template.play().catch(() => {});
    }
  }

  // ---- Japanese Voice Channel ----

  isCharacterVoiceEnabled(who) {
    const s = this.storage.settings;
    if (who === 'xiayin') return s.voiceXiayin !== false;
    if (who === 'ri') return s.voiceRi !== false;
    return true;
  }

  onVoiceStateChange(listener) {
    this.voiceListeners.add(listener);
    return () => this.voiceListeners.delete(listener);
  }

  _setVoicePlaying(playing) {
    this.voicePlaying = playing;
    for (const cb of this.voiceListeners) {
      try {
        cb(playing, this.lastVoice);
      } catch {
        // Ignore listener error
      }
    }
    if (!playing && this._voiceWaiters.length) {
      const waiters = this._voiceWaiters.splice(0, this._voiceWaiters.length);
      waiters.forEach((resolve) => resolve());
    }
  }

  playVoice(voiceId, who = null, options = {}) {
    if (!voiceId) return false;
    const force = Boolean(options.force);
    if (!force && !this.isCharacterVoiceEnabled(who)) return false;
    const src = getVoicePath(voiceId);
    if (!src) return false;

    const vol = this._vol('voiceVol');
    this.lastVoice = { voiceId, who, src };
    this.voiceToken += 1;
    const myToken = this.voiceToken;

    try {
      this.voiceAudio.pause();
      this.voiceAudio.currentTime = 0;
    } catch {
      // Ignore
    }

    if (vol <= 0.001 && !force) {
      this._setVoicePlaying(false);
      return false;
    }

    this.voiceAudio.src = src;
    this.voiceAudio.volume = vol;
    this._setVoicePlaying(true);

    this.voiceAudio.play().catch((err) => {
      if (myToken !== this.voiceToken) return;
      console.debug('[Audio] Voice clip missing/blocked:', src, err?.message || err);
      this._setVoicePlaying(false);
    });
    return true;
  }

  stopVoice() {
    this.voiceToken += 1;
    try {
      this.voiceAudio.pause();
      this.voiceAudio.currentTime = 0;
    } catch {
      // Ignore
    }
    this._setVoicePlaying(false);
  }

  replayLastVoice() {
    if (!this.lastVoice) return false;
    return this.playVoice(this.lastVoice.voiceId, this.lastVoice.who, { force: true });
  }

  isVoicePlaying() {
    return this.voicePlaying && !this.voiceAudio.paused && !this.voiceAudio.ended;
  }

  waitForVoiceEnd() {
    if (!this.isVoicePlaying()) return Promise.resolve();
    return new Promise((resolve) => {
      this._voiceWaiters.push(resolve);
    });
  }
}
