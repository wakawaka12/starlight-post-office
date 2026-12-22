/**
 * Ambient Canvas Particle Effects Engine
 * Renders coastal sunmotes, petals, summer rain, fireflies, stars, meteors, lanterns, snow, and leaves.
 */

export class ParticleEngine {
  constructor(canvas) {
    this.canvas = canvas;
    this.ctx = canvas.getContext('2d');
    this.preset = 'none';
    this.particles = [];
    this.meteors = [];
    this.rafId = null;
    this.lastTime = 0;
    this.width = 1280;
    this.height = 720;
    this.dpr = Math.min(window.devicePixelRatio || 1, 2);
    this.meteorTimer = 1.6;

    this._resizeObserver = new ResizeObserver(() => this.resize());
    if (canvas.parentElement) {
      this._resizeObserver.observe(canvas.parentElement);
    }
    this.resize();
  }

  resize() {
    const rect = this.canvas.parentElement?.getBoundingClientRect();
    const w = Math.max(320, Math.round(rect?.width || 1280));
    const h = Math.max(180, Math.round(rect?.height || 720));
    this.width = w;
    this.height = h;
    this.dpr = Math.min(window.devicePixelRatio || 1, 2);
    this.canvas.width = Math.round(w * this.dpr);
    this.canvas.height = Math.round(h * this.dpr);
    this.ctx.setTransform(this.dpr, 0, 0, this.dpr, 0, 0);
  }

  setPreset(preset) {
    const normalized = !preset || preset === 'clear' ? 'none' : String(preset).toLowerCase();
    if (this.preset === normalized) return;
    this.preset = normalized;
    this.particles = [];
    this.meteors = [];
    this._seedParticles();
    if (normalized === 'none') {
      this._clearCanvas();
      this.stop();
    } else {
      this.start();
    }
  }

  start() {
    if (this.rafId) return;
    this.lastTime = performance.now();
    const loop = (now) => {
      const dt = Math.min(0.05, Math.max(0.001, (now - this.lastTime) / 1000));
      this.lastTime = now;
      this._updateAndDraw(dt, now * 0.001);
      if (this.preset !== 'none') {
        this.rafId = requestAnimationFrame(loop);
      } else {
        this.rafId = null;
      }
    };
    this.rafId = requestAnimationFrame(loop);
  }

  stop() {
    if (this.rafId) {
      cancelAnimationFrame(this.rafId);
      this.rafId = null;
    }
  }

  _clearCanvas() {
    this.ctx.clearRect(0, 0, this.width, this.height);
  }

  _rand(min, max) {
    return min + Math.random() * (max - min);
  }

  _seedParticles() {
    const p = this.preset;
    if (p === 'none') return;

    const counts = {
      sunmotes: 42,
      petals: 28,
      rain: 95,
      fireflies: 28,
      stars: 72,
      meteors: 68,
      lanterns: 16,
      snow: 64,
      leaves: 18,
    };
    const count = counts[p] || 32;

    for (let i = 0; i < count; i++) {
      this.particles.push(this._makeParticle(p, true));
    }
  }

  _makeParticle(p, initial = false) {
    const w = this.width;
    const h = this.height;
    switch (p) {
      case 'rain':
        return {
          x: initial ? this._rand(-100, w + 100) : this._rand(-120, w + 60),
          y: initial ? this._rand(0, h) : this._rand(-100, -10),
          vx: this._rand(-120, -85),
          vy: this._rand(720, 1020),
          len: this._rand(16, 30),
          alpha: this._rand(0.16, 0.42),
          width: this._rand(0.8, 1.5),
        };
      case 'petals':
        return {
          x: initial ? this._rand(0, w) : this._rand(w * 0.1, w + 120),
          y: initial ? this._rand(0, h) : this._rand(-60, -10),
          vx: this._rand(-45, -18),
          vy: this._rand(26, 52),
          size: this._rand(4.5, 9),
          rot: this._rand(0, Math.PI * 2),
          vrot: this._rand(-1.8, 1.8),
          phase: this._rand(0, Math.PI * 2),
          alpha: this._rand(0.42, 0.8),
          tint: Math.random() > 0.35 ? '252, 224, 218' : '248, 243, 232',
        };
      case 'leaves':
        return {
          x: initial ? this._rand(0, w) : this._rand(0, w + 100),
          y: initial ? this._rand(0, h) : this._rand(-50, -10),
          vx: this._rand(-52, -20),
          vy: this._rand(30, 60),
          size: this._rand(6, 12),
          rot: this._rand(0, Math.PI * 2),
          vrot: this._rand(-2.2, 2.2),
          phase: this._rand(0, Math.PI * 2),
          alpha: this._rand(0.4, 0.72),
        };
      case 'fireflies':
        return {
          x: this._rand(0, w),
          y: this._rand(h * 0.18, h * 0.94),
          vx: this._rand(-16, 16),
          vy: this._rand(-12, 12),
          size: this._rand(2, 4.2),
          phase: this._rand(0, Math.PI * 2),
          speed: this._rand(1.2, 2.6),
          hue: Math.random() > 0.2 ? '248, 214, 134' : '180, 216, 255',
        };
      case 'stars':
      case 'meteors':
        return {
          x: this._rand(0, w),
          y: this._rand(0, h * 0.72),
          size: this._rand(0.8, 2.4),
          phase: this._rand(0, Math.PI * 2),
          speed: this._rand(1.1, 3.2),
          tint: Math.random() > 0.25 ? '248, 243, 232' : '184, 208, 250',
        };
      case 'lanterns':
        return {
          x: this._rand(0, w),
          y: initial ? this._rand(0, h) : h + this._rand(20, 80),
          vx: this._rand(-10, 12),
          vy: this._rand(-28, -14),
          size: this._rand(5, 11),
          phase: this._rand(0, Math.PI * 2),
          alpha: this._rand(0.35, 0.72),
        };
      case 'snow':
        return {
          x: this._rand(0, w),
          y: initial ? this._rand(0, h) : this._rand(-40, -5),
          vx: this._rand(-18, 18),
          vy: this._rand(24, 58),
          size: this._rand(1.6, 4.2),
          phase: this._rand(0, Math.PI * 2),
          alpha: this._rand(0.3, 0.78),
        };
      case 'sunmotes':
      default:
        return {
          x: this._rand(0, w),
          y: this._rand(0, h),
          vx: this._rand(4, 14),
          vy: this._rand(-10, -2),
          size: this._rand(1.5, 4.6),
          phase: this._rand(0, Math.PI * 2),
          alpha: this._rand(0.14, 0.44),
        };
    }
  }

  _spawnMeteor() {
    const startX = this._rand(this.width * 0.22, this.width * 0.96);
    const startY = this._rand(-20, this.height * 0.34);
    const speed = this._rand(520, 820);
    const angle = this._rand(Math.PI * 0.72, Math.PI * 0.8);
    this.meteors.push({
      x: startX,
      y: startY,
      vx: Math.cos(angle) * speed,
      vy: Math.sin(angle) * speed,
      len: this._rand(110, 210),
      life: 0,
      maxLife: this._rand(0.65, 1.15),
    });
  }

  _updateAndDraw(dt, t) {
    const ctx = this.ctx;
    const w = this.width;
    const h = this.height;
    ctx.clearRect(0, 0, w, h);

    const p = this.preset;
    for (let i = 0; i < this.particles.length; i++) {
      const pt = this.particles[i];
      if (p === 'rain') {
        pt.x += pt.vx * dt;
        pt.y += pt.vy * dt;
        ctx.strokeStyle = `rgba(218, 232, 248, ${pt.alpha})`;
        ctx.lineWidth = pt.width;
        ctx.beginPath();
        ctx.moveTo(pt.x, pt.y);
        ctx.lineTo(pt.x - pt.vx * 0.025, pt.y - pt.len);
        ctx.stroke();
        if (pt.y > h + 40) {
          this.particles[i] = this._makeParticle(p, false);
        }
      } else if (p === 'petals') {
        pt.x += (pt.vx + Math.sin(t * 1.4 + pt.phase) * 14) * dt;
        pt.y += pt.vy * dt;
        pt.rot += pt.vrot * dt;
        const wobble = Math.max(0.28, Math.abs(Math.cos(t * 1.8 + pt.phase)));
        ctx.save();
        ctx.translate(pt.x, pt.y);
        ctx.rotate(pt.rot);
        ctx.fillStyle = `rgba(${pt.tint}, ${pt.alpha})`;
        ctx.beginPath();
        ctx.ellipse(0, 0, pt.size, pt.size * 0.56 * wobble, 0, 0, Math.PI * 2);
        ctx.fill();
        ctx.restore();
        if (pt.y > h + 30 || pt.x < -40) {
          this.particles[i] = this._makeParticle(p, false);
        }
      } else if (p === 'leaves') {
        pt.x += (pt.vx + Math.sin(t * 1.2 + pt.phase) * 18) * dt;
        pt.y += pt.vy * dt;
        pt.rot += pt.vrot * dt;
        ctx.save();
        ctx.translate(pt.x, pt.y);
        ctx.rotate(pt.rot);
        ctx.fillStyle = `rgba(232, 134, 93, ${pt.alpha})`;
        ctx.beginPath();
        ctx.ellipse(0, 0, pt.size, pt.size * 0.42, 0, 0, Math.PI * 2);
        ctx.fill();
        ctx.restore();
        if (pt.y > h + 30 || pt.x < -40) {
          this.particles[i] = this._makeParticle(p, false);
        }
      } else if (p === 'fireflies') {
        pt.x += (pt.vx + Math.sin(t * 0.9 + pt.phase) * 12) * dt;
        pt.y += (pt.vy + Math.cos(t * 0.7 + pt.phase) * 10) * dt;
        if (pt.x < -20) pt.x = w + 10;
        if (pt.x > w + 20) pt.x = -10;
        if (pt.y < h * 0.1) pt.y = h * 0.9;
        if (pt.y > h + 10) pt.y = h * 0.2;
        const glow = 0.25 + 0.75 * (0.5 + 0.5 * Math.sin(t * pt.speed + pt.phase));
        const grad = ctx.createRadialGradient(pt.x, pt.y, 0, pt.x, pt.y, pt.size * 4.5);
        grad.addColorStop(0, `rgba(${pt.hue}, ${glow * 0.9})`);
        grad.addColorStop(0.35, `rgba(${pt.hue}, ${glow * 0.3})`);
        grad.addColorStop(1, `rgba(${pt.hue}, 0)`);
        ctx.fillStyle = grad;
        ctx.beginPath();
        ctx.arc(pt.x, pt.y, pt.size * 4.5, 0, Math.PI * 2);
        ctx.fill();
      } else if (p === 'stars' || p === 'meteors') {
        const twinkle = 0.25 + 0.75 * (0.5 + 0.5 * Math.sin(t * pt.speed + pt.phase));
        ctx.fillStyle = `rgba(${pt.tint}, ${twinkle * 0.8})`;
        ctx.beginPath();
        ctx.arc(pt.x, pt.y, pt.size, 0, Math.PI * 2);
        ctx.fill();
      } else if (p === 'lanterns') {
        pt.x += (pt.vx + Math.sin(t * 0.6 + pt.phase) * 8) * dt;
        pt.y += pt.vy * dt;
        const pulse = 0.72 + 0.28 * Math.sin(t * 2 + pt.phase);
        const r = pt.size * 2.8;
        const grad = ctx.createRadialGradient(pt.x, pt.y, 0, pt.x, pt.y, r);
        grad.addColorStop(0, `rgba(255, 224, 152, ${pt.alpha * pulse})`);
        grad.addColorStop(0.38, `rgba(232, 138, 86, ${pt.alpha * 0.45 * pulse})`);
        grad.addColorStop(1, 'rgba(232, 122, 93, 0)');
        ctx.fillStyle = grad;
        ctx.beginPath();
        ctx.arc(pt.x, pt.y, r, 0, Math.PI * 2);
        ctx.fill();
        ctx.fillStyle = `rgba(255, 240, 200, ${pt.alpha * pulse})`;
        ctx.fillRect(pt.x - pt.size * 0.34, pt.y - pt.size * 0.44, pt.size * 0.68, pt.size * 0.88);
        if (pt.y < -60) {
          this.particles[i] = this._makeParticle(p, false);
        }
      } else if (p === 'snow') {
        pt.x += (pt.vx + Math.sin(t + pt.phase) * 10) * dt;
        pt.y += pt.vy * dt;
        ctx.fillStyle = `rgba(248, 243, 232, ${pt.alpha})`;
        ctx.beginPath();
        ctx.arc(pt.x, pt.y, pt.size, 0, Math.PI * 2);
        ctx.fill();
        if (pt.y > h + 20) {
          this.particles[i] = this._makeParticle(p, false);
        }
      } else {
        // sunmotes
        pt.x += pt.vx * dt;
        pt.y += pt.vy * dt;
        if (pt.x > w + 20) pt.x = -10;
        if (pt.y < -20) pt.y = h + 10;
        const pulse = 0.4 + 0.6 * (0.5 + 0.5 * Math.sin(t * 1.1 + pt.phase));
        const r = pt.size * 3.2;
        const grad = ctx.createRadialGradient(pt.x, pt.y, 0, pt.x, pt.y, r);
        grad.addColorStop(0, `rgba(252, 236, 198, ${pt.alpha * pulse})`);
        grad.addColorStop(0.45, `rgba(212, 175, 106, ${pt.alpha * 0.38 * pulse})`);
        grad.addColorStop(1, 'rgba(212, 175, 106, 0)');
        ctx.fillStyle = grad;
        ctx.beginPath();
        ctx.arc(pt.x, pt.y, r, 0, Math.PI * 2);
        ctx.fill();
      }
    }

    // Perseid shooting stars for `meteors` preset
    if (p === 'meteors') {
      this.meteorTimer -= dt;
      if (this.meteorTimer <= 0) {
        this._spawnMeteor();
        this.meteorTimer = this._rand(1.4, 3.4);
      }
      for (let i = this.meteors.length - 1; i >= 0; i--) {
        const m = this.meteors[i];
        m.life += dt;
        m.x += m.vx * dt;
        m.y += m.vy * dt;
        const ratio = 1 - m.life / m.maxLife;
        if (ratio <= 0) {
          this.meteors.splice(i, 1);
          continue;
        }
        const mag = Math.hypot(m.vx, m.vy) || 1;
        const tailX = m.x - (m.vx / mag) * m.len;
        const tailY = m.y - (m.vy / mag) * m.len;
        const grad = ctx.createLinearGradient(m.x, m.y, tailX, tailY);
        grad.addColorStop(0, `rgba(255, 250, 238, ${Math.min(1, ratio * 1.4)})`);
        grad.addColorStop(0.22, `rgba(176, 206, 252, ${ratio * 0.7})`);
        grad.addColorStop(1, 'rgba(107, 143, 212, 0)');
        ctx.strokeStyle = grad;
        ctx.lineWidth = 2.2;
        ctx.beginPath();
        ctx.moveTo(m.x, m.y);
        ctx.lineTo(tailX, tailY);
        ctx.stroke();

        ctx.fillStyle = `rgba(255, 252, 244, ${ratio})`;
        ctx.beginPath();
        ctx.arc(m.x, m.y, 2.2, 0, Math.PI * 2);
        ctx.fill();
      }
    }
  }

  destroy() {
    this.stop();
    this._resizeObserver?.disconnect();
  }
}
