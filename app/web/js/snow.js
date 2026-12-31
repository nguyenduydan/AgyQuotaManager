/**
 * Lightweight snowfall, uneven snow accumulation, and click-interactive snow bursts.
 * Optimized for WebView2: dpr=1, 30 FPS cap, batched draws, zero per-frame allocations,
 * automatic pause in System Tray, and full buffer release when toggled off.
 */

import { $ } from './utils.js';

const STORAGE_KEY = 'snow';
const FRAME_INTERVAL_MS = 1000 / 20;
const MAX_DRIFT_PX = 26;
const BIN_WIDTH = 5;
const BURST_POOL_SIZE = 40;
const FREEZE_DURATION_SEC = 36;
const INTERACT_SELECTOR = '.acc, .btn, .seg button';
const REDUCED_MOTION = matchMedia('(prefers-reduced-motion: reduce)');

// 3 depth layers for batched rendering (1 ctx.fill per layer)
const LAYERS = [
  { rMin: 0.9, rMax: 1.4, vyMin: 16, vyMax: 25, sway: 6, darkFill: 'rgba(226,242,255,0.36)', lightFill: 'rgba(186,225,250,0.65)' },
  { rMin: 1.4, rMax: 2.1, vyMin: 24, vyMax: 36, sway: 11, darkFill: 'rgba(238,247,255,0.58)', lightFill: 'rgba(147,208,248,0.78)' },
  { rMin: 2.0, rMax: 2.8, vyMin: 34, vyMax: 48, sway: 16, darkFill: 'rgba(248,252,255,0.82)', lightFill: 'rgba(125,211,252,0.86)' },
];

function isLightTheme() {
  return document.documentElement.dataset.theme === 'light';
}

function isPageInactive() {
  return document.hidden || !document.hasFocus();
}

function readSnowPref() {
  try {
    return localStorage.getItem(STORAGE_KEY) !== 'off';
  } catch {
    return true;
  }
}

function writeSnowPref(enabled) {
  try {
    localStorage.setItem(STORAGE_KEY, enabled ? 'on' : 'off');
  } catch {
    // Ignore storage quota/security errors; UI still toggles for current session.
  }
}

function resetFlake(f, width, height, randomY) {
  const layerIdx = f.layer;
  const cfg = LAYERS[layerIdx];
  const r = cfg.rMin + Math.random() * (cfg.rMax - cfg.rMin);
  f.x = Math.random() * width;
  f.y = randomY ? Math.random() * height : -r - Math.random() * 20;
  f.r = r;
  f.vy = cfg.vyMin + Math.random() * (cfg.vyMax - cfg.vyMin);
  f.vx = (Math.random() - 0.5) * 10;
  f.ivx = 0;
  f.ivy = 0;
  f.phase = Math.random() * Math.PI * 2;
  f.swayFreq = 0.55 + Math.random() * 0.75;
  return f;
}

function createFlake(layerIdx, width, height, randomY) {
  return resetFlake({ layer: layerIdx, x: 0, y: 0, r: 1, vy: 20, vx: 0, ivx: 0, ivy: 0, phase: 0, swayFreq: 1 }, width, height, randomY);
}

function buildDriftProfile(bins, phases) {
  const profile = new Float32Array(bins);
  const [p1, p2, p3] = phases;
  for (let i = 0; i < bins; i++) {
    const t = bins > 1 ? i / (bins - 1) : 0;
    const wave =
      0.5 +
      0.26 * Math.sin(t * Math.PI * 3.2 + p1) +
      0.16 * Math.sin(t * Math.PI * 7.5 + p2) +
      0.08 * Math.cos(t * Math.PI * 13.0 + p3);
    profile[i] = Math.max(0.28, Math.min(1, wave));
  }
  return profile;
}

function hash2d(ix, iy, seed) {
  let n = Math.imul(ix, 374761393) + Math.imul(iy, 668265263) + Math.imul(seed, 1442695041);
  n = (n ^ (n >>> 13)) >>> 0;
  n = Math.imul(n, 1274126177) >>> 0;
  return ((n ^ (n >>> 16)) >>> 0) / 4294967295;
}

function valueNoise(x, y, scale, seed) {
  const gx = x / scale;
  const gy = y / scale;
  const ix = Math.floor(gx);
  const iy = Math.floor(gy);
  const fx = gx - ix;
  const fy = gy - iy;
  const ux = fx * fx * (3 - 2 * fx);
  const uy = fy * fy * (3 - 2 * fy);
  const a = hash2d(ix, iy, seed);
  const b = hash2d(ix + 1, iy, seed);
  const c = hash2d(ix, iy + 1, seed);
  const d = hash2d(ix + 1, iy + 1, seed);
  return a + (b - a) * ux + (c - a) * uy + (a - b - c + d) * ux * uy;
}

function makeRng(seed) {
  let s = seed >>> 0;
  return () => {
    s = (Math.imul(s, 1664525) + 1013904223) >>> 0;
    return s / 4294967296;
  };
}

function createFrostDustDataUrl(w, h, corner, light, seed) {
  const off = document.createElement('canvas');
  off.width = w;
  off.height = h;
  const octx = off.getContext('2d');
  if (!octx) return '';

  const isRight = corner === 'tr' || corner === 'br';
  const isBottom = corner === 'bl' || corner === 'br';

  // Thin, organic corner frost spreading asymmetrically with mixed tiny & larger clinging grains
  const img = octx.createImageData(w, h);
  const data = img.data;
  const baseR = light ? 24 : 226;
  const baseG = light ? 142 : 240;
  const baseB = light ? 216 : 255;

  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      const nx = isRight ? (w - 1 - x) / w : x / w;
      const ny = isBottom ? (h - 1 - y) / h : y / h;
      const patch = valueNoise(x, y, 22, seed) * 0.6 + valueNoise(x, y, 7.5, seed + 19) * 0.4;
      // Asymmetric reach driven by patch noise so frost creeps organically from the corner
      const reach = 0.72 + patch * 0.56;
      const dist = Math.hypot(nx, ny * 1.06) / reach;
      const radial = Math.max(0, 1 - dist);
      const mask = Math.pow(radial, 1.5);
      if (mask <= 0.008) continue;

      const grain = hash2d(x, y, seed + 73);
      const fine = hash2d(x, y, seed + 131);

      let alpha = mask * Math.max(0, patch - 0.5) * (light ? 0.08 : 0.1);
      if (grain > 0.74 && patch > 0.28) {
        const dust = (grain - 0.74) / 0.26;
        alpha += Math.pow(mask, 1.1) * dust * (light ? 0.18 : 0.22);
      }
      if (fine > 0.92 && mask > 0.06) {
        alpha += Math.pow(mask, 0.95) * (light ? 0.15 : 0.19);
      }
      if (alpha <= 0.01) continue;

      const idx = (y * w + x) * 4;
      const glint = fine > 0.93 || grain > 0.91 ? 22 : 0;
      data[idx] = Math.min(255, baseR + glint);
      data[idx + 1] = Math.min(255, baseG + glint);
      data[idx + 2] = Math.min(255, baseB + glint);
      data[idx + 3] = Math.min(255, Math.round(Math.min(0.28, alpha) * 255));
    }
  }
  octx.putImageData(img, 0, 0);

  // Add sparse larger frosted crystal specks clinging naturally across the wider frost zone
  const rand = makeRng(seed + 211);
  const rgb = light ? '14,132,208' : '232,244,255';
  const bigCount = 52;
  for (let i = 0; i < bigCount; i++) {
    const rNorm = Math.pow(rand(), 1.45) * 0.88;
    const angle = rand() * (Math.PI * 0.5);
    const nx = Math.cos(angle) * rNorm;
    const ny = Math.sin(angle) * rNorm;
    const px = isRight ? w - 1 - nx * w : nx * w;
    const py = isBottom ? h - 1 - ny * h : ny * h;
    const radius = 0.75 + rand() * 0.95;
    const falloff = Math.pow(Math.max(0, 1 - rNorm / 0.95), 1.35);
    const alpha = (0.09 + rand() * 0.17) * falloff;
    if (alpha <= 0.015) continue;

    octx.fillStyle = `rgba(${rgb},${alpha.toFixed(3)})`;
    octx.beginPath();
    octx.arc(px, py, radius, 0, Math.PI * 2);
    octx.fill();
  }

  const url = off.toDataURL('image/png');
  off.width = 0;
  off.height = 0;
  return `url("${url}")`;
}

function createFrostStreakDataUrl(w, h, corner, light, seed) {
  const off = document.createElement('canvas');
  off.width = w;
  off.height = h;
  const octx = off.getContext('2d');
  if (!octx) return '';

  const isRight = corner === 'tr' || corner === 'br';
  const isBottom = corner === 'bl' || corner === 'br';
  const rand = makeRng(seed + 101);
  const rgb = light ? '14,132,208' : '228,242,255';

  const toX = (nx) => (isRight ? w - nx : nx);
  const toY = (ny) => (isBottom ? h - ny : ny);

  function drawStippledPlume(x0, y0, angle, length, baseWidth, maxAlpha) {
    const cos = Math.cos(angle);
    const sin = Math.sin(angle);
    const pxDir = -sin;
    const pyDir = cos;
    const dots = Math.round(length * 2.0);

    for (let i = 0; i < dots; i++) {
      // Cluster denser near the rim edge and taper sparsely inward
      const t = Math.pow(rand(), 1.35);
      // Natural broken gap so streaks look like brushed frost crystals, never solid lines
      if (rand() < 0.28 + t * 0.34) continue;

      const spread = (rand() - 0.5) * 2 * baseWidth * (0.2 + (1 - t) * 0.8);
      const x = x0 + cos * (t * length) + pxDir * spread;
      const y = y0 + sin * (t * length) + pyDir * spread;
      if (x < 0 || x >= w || y < 0 || y >= h) continue;

      const edgeFade = Math.pow(1 - t, 1.55);
      const alpha = maxAlpha * edgeFade * (0.3 + rand() * 0.72);
      if (alpha <= 0.015) continue;

      const r = 0.35 + rand() * 0.5;
      octx.fillStyle = `rgba(${rgb},${alpha.toFixed(3)})`;
      octx.fillRect(x, y, r, r);
    }
  }

  // 1. Stippled grainy frost streaks brushed diagonally inward from both top/bottom & side edges
  const hStreaks = 10;
  for (let i = 0; i < hStreaks; i++) {
    const frac = i / (hStreaks - 1);
    const sx = toX(frac * w * 0.82 + (rand() - 0.5) * 14);
    const sy = toY(rand() * 3);
    const localAngle = Math.PI * (0.38 + rand() * 0.34);
    const angle = Math.atan2(
      Math.sin(localAngle) * (isBottom ? -1 : 1),
      Math.cos(localAngle) * (isRight ? -1 : 1)
    );
    const len = (24 + rand() * 44) * (1 - frac * 0.45);
    const baseW = 0.75 + rand() * 0.65;
    const alpha = (light ? 0.22 : 0.28) * (1 - frac * 0.45);
    drawStippledPlume(sx, sy, angle, len, baseW, alpha);
  }

  const vStreaks = 7;
  for (let i = 0; i < vStreaks; i++) {
    const frac = i / (vStreaks - 1);
    const sx = toX(rand() * 3);
    const sy = toY(6 + frac * h * 0.76 + (rand() - 0.5) * 12);
    const localAngle = Math.PI * (0.04 + rand() * 0.28);
    const angle = Math.atan2(
      Math.sin(localAngle) * (isBottom ? -1 : 1),
      Math.cos(localAngle) * (isRight ? -1 : 1)
    );
    const len = (20 + rand() * 36) * (1 - frac * 0.42);
    const baseW = 0.7 + rand() * 0.6;
    const alpha = (light ? 0.2 : 0.26) * (1 - frac * 0.42);
    drawStippledPlume(sx, sy, angle, len, baseW, alpha);
  }

  // 2. Soft patchy frosted crystal cluster right in the corner apex (matching the reference photo)
  const patches = 5;
  for (let i = 0; i < patches; i++) {
    const cx = toX(rand() * 34);
    const cy = toY(rand() * 24);
    const rad = 10 + rand() * 14;
    const count = 34;
    for (let j = 0; j < count; j++) {
      const a = rand() * Math.PI * 2;
      const d = Math.pow(rand(), 0.75) * rad;
      const px = cx + Math.cos(a) * d;
      const py = cy + Math.sin(a) * d;
      if (px < 0 || px >= w || py < 0 || py >= h) continue;
      const alpha = (light ? 0.16 : 0.22) * (1 - d / rad) * (0.4 + rand() * 0.6);
      if (alpha <= 0.015) continue;
      const r = 0.4 + rand() * 0.6;
      octx.fillStyle = `rgba(${rgb},${alpha.toFixed(3)})`;
      octx.fillRect(px, py, r, r);
    }
  }

  const url = off.toDataURL('image/png');
  off.width = 0;
  off.height = 0;
  return `url("${url}")`;
}

export function initSnowEffect() {
  const canvas = $('#snowCanvas');
  const toggleBtn = $('#snowBtn');
  if (!canvas || !toggleBtn) return;

  const ctx = canvas.getContext('2d');
  if (!ctx) return;

  let enabled = readSnowPref();
  let rafId = 0;
  let lastDrawTs = 0;
  let elapsedSec = 0;
  let width = 0;
  let height = 0;
  let flakes = [];
  let drift = new Float32Array(0);
  let driftProfile = new Float32Array(0);
  let driftDirty = false;
  let driftMaxH = 0;
  let driftGrad = null;
  let driftGradKey = '';
  let frostThemeKey = '';
  let resizeTimer = 0;
  const driftPhases = [Math.random() * Math.PI * 2, Math.random() * Math.PI * 2, Math.random() * Math.PI * 2];

  // Fixed-size pool for click-triggered snow bursts (zero GC)
  const bursts = Array.from({ length: BURST_POOL_SIZE }, () => ({
    active: false,
    x: 0,
    y: 0,
    vx: 0,
    vy: 0,
    r: 1.5,
    life: 0,
    maxLife: 0.7,
  }));
  let burstCursor = 0;

  function syncFrostTextures() {
    if (!enabled) return;
    const light = isLightTheme();
    const key = light ? 'L' : 'D';
    if (frostThemeKey === key) return;
    frostThemeKey = key;
    const rootStyle = document.documentElement.style;
    const corners = [
      ['tl', 7],
      ['tr', 19],
      ['bl', 37],
      ['br', 53],
    ];
    for (const [corner, seed] of corners) {
      rootStyle.setProperty(`--frost-streak-${corner}`, createFrostStreakDataUrl(248, 152, corner, light, seed));
      rootStyle.setProperty(`--frost-dust-${corner}`, createFrostDustDataUrl(208, 124, corner, light, seed));
    }
  }

  function clearFrostTextures() {
    frostThemeKey = '';
    const rootStyle = document.documentElement.style;
    for (const corner of ['tl', 'tr', 'bl', 'br']) {
      rootStyle.removeProperty(`--frost-streak-${corner}`);
      rootStyle.removeProperty(`--frost-dust-${corner}`);
    }
  }

  function resizeCanvas() {
    if (!enabled || REDUCED_MOTION.matches || isPageInactive() || window.innerWidth < 10 || window.innerHeight < 10) {
      return;
    }

    const nextWidth = window.innerWidth;
    const nextHeight = window.innerHeight;
    if (nextWidth === width && nextHeight === height && canvas.width === nextWidth && canvas.height === nextHeight) {
      return;
    }

    // dpr = 1 reduces canvas framebuffer RAM by 75% on HiDPI Windows displays
    canvas.width = nextWidth;
    canvas.height = nextHeight;

    const nextBins = Math.max(2, Math.ceil(nextWidth / BIN_WIDTH) + 1);
    const nextDrift = new Float32Array(nextBins);
    if (drift.length > 1) {
      for (let i = 0; i < nextBins; i++) {
        const srcIdx = Math.min(drift.length - 1, Math.round((i / (nextBins - 1)) * (drift.length - 1)));
        nextDrift[i] = drift[srcIdx];
      }
    }
    drift = nextDrift;
    if (driftProfile.length !== nextBins) {
      driftProfile = buildDriftProfile(nextBins, driftPhases);
    }
    driftGrad = null;
    driftGradKey = '';

    width = nextWidth;
    height = nextHeight;

    for (let i = 0; i < flakes.length; i++) {
      const f = flakes[i];
      if (f.x < 0 || f.x > width) f.x = ((f.x % width) + width) % width;
      if (f.y >= height) f.y = Math.random() * height;
    }

    const targetCount = Math.max(18, Math.min(36, Math.round((width * height) / 30000)));
    while (flakes.length < targetCount) {
      const layerIdx = flakes.length % LAYERS.length;
      flakes.push(createFlake(layerIdx, width, height, true));
    }
    if (flakes.length > targetCount) {
      flakes.length = targetCount;
    }
  }

  function spawnBurstParticle(x, y, vx, vy, r) {
    const p = bursts[burstCursor];
    burstCursor = (burstCursor + 1) % BURST_POOL_SIZE;
    p.active = true;
    p.x = x;
    p.y = y;
    p.vx = vx;
    p.vy = vy;
    p.r = r;
    p.life = 0;
    p.maxLife = 0.55 + Math.random() * 0.45;
  }

  function triggerInteraction(clientX, clientY, targetEl) {
    // 1. Gently push nearby falling flakes outward from the click point
    const pushRadiusSq = 115 * 115;
    for (let i = 0; i < flakes.length; i++) {
      const f = flakes[i];
      const dx = f.x - clientX;
      const dy = f.y - clientY;
      const distSq = dx * dx + dy * dy;
      if (distSq > 1 && distSq < pushRadiusSq) {
        const dist = Math.sqrt(distSq);
        const force = (1 - dist / 115) * 95;
        f.ivx += (dx / dist) * force;
        f.ivy += (dy / dist) * force * 0.65 - 18;
      }
    }

    // 2. Puff 6 mini snowflakes out from the click point
    for (let i = 0; i < 6; i++) {
      const angle = (Math.PI * 2 * i) / 6 + (Math.random() - 0.5) * 0.5;
      const speed = 28 + Math.random() * 48;
      spawnBurstParticle(
        clientX + (Math.random() - 0.5) * 8,
        clientY + (Math.random() - 0.5) * 6,
        Math.cos(angle) * speed,
        Math.sin(angle) * speed - 22,
        1.1 + Math.random() * 1.4
      );
    }

    // 3. Shake 4 tiny snow flakes loose off the element's snowy top edge
    if (targetEl) {
      const rect = targetEl.getBoundingClientRect();
      if (rect.width > 20 && rect.top >= 0 && rect.top <= height) {
        for (let i = 0; i < 4; i++) {
          const sx = rect.left + 12 + Math.random() * Math.max(8, rect.width - 24);
          spawnBurstParticle(
            sx,
            rect.top + 2,
            (Math.random() - 0.5) * 32,
            10 + Math.random() * 24,
            1.2 + Math.random() * 1.2
          );
        }
      }
    }
  }

  function depositSnow(x, radius) {
    if (drift.length === 0) return;
    const center = Math.max(0, Math.min(drift.length - 1, Math.round(x / BIN_WIDTH)));
    const amount = 0.32 + radius * 0.18;
    const spread = 2;
    for (let offset = -spread; offset <= spread; offset++) {
      const idx = center + offset;
      if (idx < 0 || idx >= drift.length) continue;
      const weight = Math.exp(-(offset * offset) / 3.2);
      const localMax = MAX_DRIFT_PX * (driftProfile[idx] || 0.6);
      const next = Math.min(localMax, drift[idx] + amount * weight);
      drift[idx] = next;
      if (next > driftMaxH) driftMaxH = next;
    }
    driftDirty = true;
  }

  function smoothDrift() {
    const len = drift.length;
    if (len < 3) return;
    let maxH = 0;
    for (let i = 1; i < len - 1; i++) {
      const avg = (drift[i - 1] + drift[i] * 2 + drift[i + 1]) * 0.25;
      drift[i] += (avg - drift[i]) * 0.14;
      if (drift[i] > maxH) maxH = drift[i];
    }
    driftMaxH = maxH;
    driftDirty = false;
  }

  function getDriftGradient(light) {
    const key = `${height}:${light ? 'L' : 'D'}`;
    if (driftGrad && driftGradKey === key) return driftGrad;
    const grad = ctx.createLinearGradient(0, height - MAX_DRIFT_PX - 2, 0, height);
    if (light) {
      grad.addColorStop(0, '#ffffff');
      grad.addColorStop(0.55, '#e6f3fd');
      grad.addColorStop(1, '#cde6fb');
    } else {
      grad.addColorStop(0, '#f4f9ff');
      grad.addColorStop(0.55, '#dcebf8');
      grad.addColorStop(1, '#c2dcf2');
    }
    driftGrad = grad;
    driftGradKey = key;
    return grad;
  }

  function drawDrift(light) {
    const len = drift.length;
    if (len < 2 || driftMaxH < 0.4) return;

    ctx.beginPath();
    ctx.moveTo(0, height);
    for (let i = 0; i < len; i++) {
      ctx.lineTo(Math.min(width, i * BIN_WIDTH), height - drift[i]);
    }
    ctx.lineTo(width, height);
    ctx.closePath();
    ctx.fillStyle = getDriftGradient(light);
    ctx.fill();

    ctx.beginPath();
    for (let i = 0; i < len; i++) {
      const x = Math.min(width, i * BIN_WIDTH);
      const y = height - drift[i];
      if (i === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    }
    ctx.strokeStyle = light ? 'rgba(14, 165, 233, 0.4)' : 'rgba(255, 255, 255, 0.85)';
    ctx.lineWidth = 1;
    ctx.stroke();
  }

  function step(ts) {
    rafId = 0;
    if (!enabled || isPageInactive() || REDUCED_MOTION.matches) return;

    if (lastDrawTs && ts - lastDrawTs < FRAME_INTERVAL_MS) {
      rafId = requestAnimationFrame(step);
      return;
    }
    const dt = lastDrawTs ? Math.min(0.06, (ts - lastDrawTs) / 1000) : 0.033;
    lastDrawTs = ts;
    elapsedSec += dt;

    const wind = Math.sin(elapsedSec * 0.32) * 11 + Math.cos(elapsedSec * 0.16) * 5;
    const light = isLightTheme();
    const impulseDecay = Math.exp(-3.4 * dt);

    ctx.clearRect(0, 0, width, height);

    // Update all flakes first
    for (let i = 0; i < flakes.length; i++) {
      const f = flakes[i];
      const cfg = LAYERS[f.layer];
      f.ivx *= impulseDecay;
      f.ivy *= impulseDecay;
      f.y += (f.vy + f.ivy) * dt;
      f.x += (f.vx + f.ivx + wind + Math.sin(elapsedSec * f.swayFreq + f.phase) * cfg.sway) * dt;

      if (f.x < -f.r) f.x = width + f.r;
      else if (f.x > width + f.r) f.x = -f.r;

      const bin = Math.max(0, Math.min(drift.length - 1, Math.round(f.x / BIN_WIDTH)));
      const groundY = height - (drift[bin] || 0);
      if (f.y >= groundY) {
        depositSnow(f.x, f.r);
        resetFlake(f, width, height, false);
      }
    }

    // Batched draw: 1 fill call per depth layer (3 calls total)
    for (let layerIdx = 0; layerIdx < LAYERS.length; layerIdx++) {
      const cfg = LAYERS[layerIdx];
      ctx.beginPath();
      for (let i = 0; i < flakes.length; i++) {
        const f = flakes[i];
        if (f.layer !== layerIdx) continue;
        ctx.moveTo(f.x + f.r, f.y);
        ctx.arc(f.x, f.y, f.r, 0, Math.PI * 2);
      }
      ctx.fillStyle = light ? cfg.lightFill : cfg.darkFill;
      ctx.fill();
    }

    // Update & draw interactive burst particles (single batched fill)
    let hasBurst = false;
    ctx.beginPath();
    for (let i = 0; i < BURST_POOL_SIZE; i++) {
      const p = bursts[i];
      if (!p.active) continue;
      p.life += dt;
      if (p.life >= p.maxLife) {
        p.active = false;
        continue;
      }
      p.vy += 90 * dt;
      p.vx *= impulseDecay;
      p.x += p.vx * dt;
      p.y += p.vy * dt;
      const radius = p.r * (1 - p.life / p.maxLife * 0.55);
      ctx.moveTo(p.x + radius, p.y);
      ctx.arc(p.x, p.y, radius, 0, Math.PI * 2);
      hasBurst = true;
    }
    if (hasBurst) {
      ctx.fillStyle = light ? 'rgba(56, 189, 248, 0.72)' : 'rgba(240, 249, 255, 0.88)';
      ctx.fill();
    }

    if (driftDirty) smoothDrift();
    drawDrift(light);

    rafId = requestAnimationFrame(step);
  }

  function startLoop() {
    if (!enabled || isPageInactive()) return;
    if (REDUCED_MOTION.matches) {
      canvas.width = 0;
      canvas.height = 0;
      return;
    }
    if (width < 10 || height < 10) return;
    if (!rafId) {
      lastDrawTs = 0;
      rafId = requestAnimationFrame(step);
    }
  }

  function stopLoop(releaseMemory) {
    if (rafId) {
      cancelAnimationFrame(rafId);
      rafId = 0;
    }
    if (releaseMemory) {
      clearTimeout(resizeTimer);
      resizeTimer = 0;
      // Zero canvas dimensions so WebView2/Chromium releases the framebuffer RAM
      canvas.width = 0;
      canvas.height = 0;
      width = 0;
      height = 0;
      flakes = [];
      drift = new Float32Array(0);
      driftProfile = new Float32Array(0);
      driftGrad = null;
      driftGradKey = '';
      driftMaxH = 0;
      driftDirty = false;
      for (let i = 0; i < BURST_POOL_SIZE; i++) bursts[i].active = false;
      elapsedSec = 0;
    }
  }

  function syncUi() {
    document.documentElement.dataset.snow = enabled ? 'on' : 'off';
    toggleBtn.setAttribute('aria-pressed', String(enabled));
    toggleBtn.title = enabled ? 'Tắt hiệu ứng tuyết rơi' : 'Bật hiệu ứng tuyết rơi';

    if (enabled) {
      document.querySelectorAll('#cards .acc').forEach((card) => {
        card.style.removeProperty('--snow-delay');
      });
      syncFrostTextures();
      if (!REDUCED_MOTION.matches) resizeCanvas();
      startLoop();
    } else {
      clearFrostTextures();
      stopLoop(true);
    }
  }

  // Keep snow/frost progress intact on cards recreated during filter/sort/view switches
  const cardsEl = $('#cards');
  if (cardsEl) {
    new MutationObserver((mutations) => {
      if (!enabled || elapsedSec <= 0) return;
      const delay = `-${Math.min(FREEZE_DURATION_SEC, elapsedSec).toFixed(2)}s`;
      for (const mutation of mutations) {
        for (const node of mutation.addedNodes) {
          if (node instanceof Element && node.classList.contains('acc')) {
            node.style.setProperty('--snow-delay', delay);
          }
        }
      }
    }).observe(cardsEl, { childList: true });
  }

  new MutationObserver(() => {
    if (enabled) syncFrostTextures();
  }).observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] });

  toggleBtn.onclick = () => {
    enabled = !enabled;
    writeSnowPref(enabled);
    syncUi();
  };

  document.addEventListener(
    'pointerdown',
    (event) => {
      if (event.button !== 0 || !enabled || isPageInactive() || REDUCED_MOTION.matches) return;
      const target = event.target instanceof Element ? event.target.closest(INTERACT_SELECTOR) : null;
      if (!target || target === toggleBtn) return;
      triggerInteraction(event.clientX, event.clientY, target);
    },
    { passive: true }
  );

  addEventListener('resize', () => {
    if (!enabled || REDUCED_MOTION.matches) return;
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(resizeCanvas, 100);
  });

  function syncActivity() {
    if (!enabled) return;
    if (isPageInactive()) {
      stopLoop(false);
    } else {
      if (!REDUCED_MOTION.matches) resizeCanvas();
      startLoop();
    }
  }

  document.addEventListener('visibilitychange', syncActivity);
  addEventListener('blur', syncActivity);
  addEventListener('focus', syncActivity);

  REDUCED_MOTION.addEventListener('change', () => {
    if (!enabled) return;
    if (REDUCED_MOTION.matches) {
      stopLoop(true);
    } else {
      resizeCanvas();
      startLoop();
    }
  });

  syncUi();
}
