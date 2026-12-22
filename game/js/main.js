/**
 * Application Bootstrap & Global Keyboard Bindings
 * 《夏末的星轨邮局》 (Starlight Post Office at Summer's End)
 */

import { GameStorage } from './storage.js';
import { AudioEngine } from './audio.js';
import { ParticleEngine } from './effects.js';
import { AchievementManager } from './achievements.js';
import { VNUI } from './ui.js';
import { VNEngine } from './engine.js';

async function bootstrap() {
  const storage = new GameStorage();
  await storage.syncFromDesktopBridge();

  const audio = new AudioEngine(storage);
  const particleCanvas = document.getElementById('particle-canvas');
  const particles = new ParticleEngine(particleCanvas);

  let ui;
  const achievements = new AchievementManager(storage, audio, {
    onToast: (def, onDone) => ui?.showAchievementToast(def, onDone),
    onChanged: () => {
      if (ui?.activeScreen === 'title') ui.refreshTitleScreen();
    },
  });

  ui = new VNUI({ storage, audio, achievements });
  const engine = new VNEngine({ storage, audio, particles, achievements, ui });
  ui.bindEngine(engine);

  // Start gentle ambient sunmotes behind splash/title
  particles.setPreset('sunmotes');

  // Keyboard shortcuts & accessibility
  window.addEventListener('keydown', (e) => {
    const key = e.key;

    // Fullscreen toggle (F11)
    if (key === 'F11') {
      e.preventDefault();
      ui.toggleFullscreen();
      return;
    }

    // Confirm dialog handles Escape / Enter
    if (ui.confirmBackdrop?.classList.contains('is-visible')) {
      if (key === 'Escape') {
        e.preventDefault();
        ui._closeConfirm(false);
      } else if (key === 'Enter') {
        e.preventDefault();
        ui._closeConfirm(true);
      }
      return;
    }

    // Lightbox navigation
    if (ui.lightbox?.classList.contains('is-visible')) {
      if (key === 'Escape') {
        e.preventDefault();
        ui.closeLightbox();
      } else if (key === 'ArrowLeft') {
        e.preventDefault();
        ui._stepLightbox(-1);
      } else if (key === 'ArrowRight') {
        e.preventDefault();
        ui._stepLightbox(1);
      }
      return;
    }

    // Modal Escape
    if (ui.activeModal) {
      if (key === 'Escape') {
        e.preventDefault();
        ui.closeModal();
      }
      return;
    }

    // Credits skip
    if (ui.activeScreen === 'credits') {
      if (key === 'Escape' || key === ' ' || key === 'Enter') {
        e.preventDefault();
        ui.skipCredits();
      }
      return;
    }

    // Active game controls
    if (ui.activeScreen !== 'game') return;

    if (e.key === 'Control') {
      engine.setCtrlHeldSkip(true);
      return;
    }

    if (key === ' ' || key === 'Enter') {
      if (document.activeElement?.tagName === 'BUTTON' && key === 'Enter') return;
      e.preventDefault();
      audio.unlock();
      engine.advance();
      return;
    }

    // Choice number shortcuts (1..9)
    if (engine.isChoiceActive && /^[1-9]$/.test(key)) {
      const idx = Number(key) - 1;
      if (ui.pickChoiceByIndex(idx)) {
        e.preventDefault();
      }
      return;
    }

    const lower = key.toLowerCase();
    if (lower === 'v') {
      e.preventDefault();
      engine.replayVoice();
    } else if (lower === 'l') {
      e.preventDefault();
      ui.openBacklog();
    } else if (lower === 'a') {
      e.preventDefault();
      engine.toggleAuto();
    } else if (lower === 'h') {
      e.preventDefault();
      engine.toggleHudHidden();
    } else if (key === 'F5') {
      e.preventDefault();
      engine.quickSave();
    } else if (key === 'F9') {
      e.preventDefault();
      engine.quickLoad();
    } else if (key === 'Escape') {
      e.preventDefault();
      if (engine.hudHidden) {
        engine.toggleHudHidden(false);
      } else {
        ui.openSettings();
      }
    }
  });

  window.addEventListener('keyup', (e) => {
    if (e.key === 'Control') {
      engine.setCtrlHeldSkip(false);
    }
  });

  window.addEventListener('blur', () => {
    engine.setCtrlHeldSkip(false);
  });

  // Mouse wheel up opens backlog (classic commercial VN UX!)
  ui.stage?.addEventListener(
    'wheel',
    (e) => {
      if (ui.activeScreen !== 'game' || ui.activeModal || engine.isChoiceActive) return;
      if (e.deltaY < -28) {
        ui.openBacklog();
      }
    },
    { passive: true }
  );

  // Right-click hides HUD or closes modal (classic commercial VN UX!)
  ui.stage?.addEventListener('contextmenu', (e) => {
    if (ui.activeScreen !== 'game') return;
    e.preventDefault();
    if (ui.lightbox?.classList.contains('is-visible')) {
      ui.closeLightbox();
    } else if (ui.activeModal) {
      ui.closeModal();
    } else {
      engine.toggleHudHidden();
    }
  });

  // Flush read lines on unload
  window.addEventListener('beforeunload', () => {
    storage.saveMeta();
  });

  // Boot splash -> editorial title screen with theme BGM
  ui.playSplash(() => {
    audio.playBGM('bgm_title', 1100);
    ui.showScreen('title');
  });

  // Expose minimal debug hook strictly for QA inspection without interfering with gameplay
  window.__STARLIGHT_APP__ = { engine, ui, audio, storage, achievements };
}

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', bootstrap);
} else {
  bootstrap();
}
