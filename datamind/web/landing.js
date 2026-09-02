/* ═══════════════════════════════════════════════════════════════════════════
   Landing experience — hero field, scroll choreography, connector flow.

   The hero is a real 3-D point field rendered to a canvas with a hand-written
   perspective projection: no WebGL, no library, nothing loaded over the network.
   It is not decoration. It shows the product's actual job — a cloud of dirty,
   mistyped, duplicated points collapsing into an ordered lattice, defects turning
   from red to teal as they snap into place — so the first thing a visitor sees is
   the thing the tool does.
   ═══════════════════════════════════════════════════════════════════════════ */

const RM = matchMedia('(prefers-reduced-motion:reduce)').matches;

/* ────────────────────────────── 3-D hero field ───────────────────────────── */
function heroField(canvas) {
  const ctx = canvas.getContext('2d', { alpha: true });
  const COLS = 30, ROWS = 16, LAYERS = 3;
  const N = COLS * ROWS * LAYERS;
  const pts = [];

  // Two poses for every point: where it lands when the data is clean (a lattice,
  // i.e. a table), and where it sits while the data is dirty (noise).
  for (let l = 0; l < LAYERS; l++) {
    for (let r = 0; r < ROWS; r++) {
      for (let c = 0; c < COLS; c++) {
        const clean = {
          x: (c - (COLS - 1) / 2) * 22,
          y: (r - (ROWS - 1) / 2) * 22,
          z: (l - (LAYERS - 1) / 2) * 86,
        };
        const bad = Math.random() < 0.17;          // a defective cell
        const dirty = {
          x: clean.x + (Math.random() - 0.5) * (bad ? 260 : 74),
          y: clean.y + (Math.random() - 0.5) * (bad ? 210 : 60),
          z: clean.z + (Math.random() - 0.5) * (bad ? 300 : 110),
        };
        pts.push({ clean, dirty, bad, c, r, l, seed: Math.random() * 6.28 });
      }
    }
  }

  let W = 0, H = 0, dpr = 1;
  function size() {
    dpr = Math.min(2, devicePixelRatio || 1);
    const r = canvas.getBoundingClientRect();
    W = r.width; H = r.height;
    canvas.width = Math.round(W * dpr);
    canvas.height = Math.round(H * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  }
  size();
  addEventListener('resize', size);

  const css = getComputedStyle(document.documentElement);
  let accent = css.getPropertyValue('--accent').trim() || '#27c3b2';
  let bad = css.getPropertyValue('--bad').trim() || '#ff6c86';
  let ink = css.getPropertyValue('--ink-tertiary').trim() || '#5e696e';
  new MutationObserver(() => {
    const c2 = getComputedStyle(document.documentElement);
    accent = c2.getPropertyValue('--accent').trim();
    bad = c2.getPropertyValue('--bad').trim();
    ink = c2.getPropertyValue('--ink-tertiary').trim();
  }).observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] });

  let mx = 0, my = 0, tmx = 0, tmy = 0;
  addEventListener('pointermove', e => {
    tmx = (e.clientX / innerWidth - 0.5) * 2;
    tmy = (e.clientY / innerHeight - 0.5) * 2;
  }, { passive: true });

  const FOCAL = 620;
  let start = performance.now(), raf = 0;

  function frame(now) {
    const time = (now - start) / 1000;
    // The loop dwells on the CLEAN lattice and only briefly scatters. A visitor
    // glancing at the page should mostly see the ordered table with defects being
    // repaired, not a noise cloud - the ordered state is the product's promise.
    const P = 13;                                        // seconds per loop
    const u = (time % P) / P;
    let settle;
    if (u < 0.16) settle = 1 - u / 0.16;                 // fall apart, fast
    else if (u < 0.30) settle = 0;                       // hold the mess briefly
    else if (u < 0.55) settle = (u - 0.30) / 0.25;       // rebuild
    else settle = 1;                                     // hold the lattice
    settle = settle * settle * (3 - 2 * settle);

    mx += (tmx - mx) * 0.045;
    my += (tmy - my) * 0.045;

    const yaw = time * 0.13 + mx * 0.5;
    const pitch = -0.22 + my * 0.28;
    const cy = Math.cos(yaw), sy = Math.sin(yaw);
    const cp = Math.cos(pitch), sp = Math.sin(pitch);

    ctx.clearRect(0, 0, W, H);
    const cxp = W / 2, cyp = H / 2;
    const drawn = [];

    for (let i = 0; i < N; i++) {
      const p = pts[i];
      p.proj = null;
      // points settle at slightly different times, which reads as a wave
      const lag = 0.72 + 0.28 * Math.sin(p.seed);
      const k = Math.max(0, Math.min(1, (settle - (1 - lag)) / lag));
      const jitter = (1 - k) * Math.sin(time * 1.7 + p.seed) * 3;

      let x = p.dirty.x + (p.clean.x - p.dirty.x) * k + jitter;
      let y = p.dirty.y + (p.clean.y - p.dirty.y) * k;
      let z = p.dirty.z + (p.clean.z - p.dirty.z) * k;

      const rx = x * cy - z * sy;
      const rz = x * sy + z * cy;
      const ry = y * cp - rz * sp;
      const rz2 = y * sp + rz * cp;

      const d = FOCAL + rz2;
      if (d < 60) continue;
      const s = FOCAL / d;
      const proj = { sx: cxp + rx * s, sy: cyp + ry * s, s, z: rz2, bad: p.bad, k, i };
      p.proj = proj;
      drawn.push(proj);
    }

    // Edges between lattice neighbours, fading in as the cloud settles. This is
    // what makes the point field read as a table rather than as noise: the grid
    // only exists once the data is clean.
    const grid = Math.max(0, (settle - 0.42) / 0.58);
    if (grid > 0.02) {
      ctx.strokeStyle = accent;
      ctx.lineWidth = 0.7;
      ctx.globalAlpha = grid * 0.22;
      ctx.beginPath();
      for (let i = 0; i < N; i++) {
        const p = pts[i];
        if (!p.proj || p.l !== 1) continue;              // middle layer only
        if (p.c < COLS - 1) {
          const q = pts[i + 1];
          if (q && q.proj) { ctx.moveTo(p.proj.sx, p.proj.sy); ctx.lineTo(q.proj.sx, q.proj.sy); }
        }
        if (p.r < ROWS - 1) {
          const q = pts[i + COLS];
          if (q && q.proj) { ctx.moveTo(p.proj.sx, p.proj.sy); ctx.lineTo(q.proj.sx, q.proj.sy); }
        }
      }
      ctx.stroke();
      ctx.globalAlpha = 1;
    }

    drawn.sort((a, b) => b.z - a.z);
    for (const p of drawn) {
      const alpha = Math.max(0.06, Math.min(0.95, p.s * 0.9));
      const rad = Math.max(0.8, p.s * (p.bad && p.k < 0.82 ? 3.1 : 2.4));
      // a defect stays red until it snaps into the lattice, then turns accent
      ctx.fillStyle = p.bad && p.k < 0.82 ? bad : (p.k > 0.5 ? accent : ink);
      ctx.globalAlpha = alpha * (p.bad && p.k < 0.82 ? 0.95 : 0.72);
      ctx.beginPath();
      ctx.arc(p.sx, p.sy, rad, 0, 6.2832);
      ctx.fill();
    }
    ctx.globalAlpha = 1;
    raf = requestAnimationFrame(frame);
  }

  if (RM) {
    // reduced motion: draw the settled lattice once, no loop
    start = performance.now() - 2750;
    frame(performance.now());
    cancelAnimationFrame(raf);
  } else {
    raf = requestAnimationFrame(frame);
    // stop burning frames when the hero is off screen
    new IntersectionObserver(es => {
      es.forEach(e => {
        if (e.isIntersecting && !raf) raf = requestAnimationFrame(frame);
        else if (!e.isIntersecting && raf) { cancelAnimationFrame(raf); raf = 0; }
      });
    }, { threshold: 0 }).observe(canvas);
  }
}

/* ─────────────────────────── scroll choreography ─────────────────────────── */
function scrollReveal() {
  if (RM) return;
  document.documentElement.classList.add('anim-on');
  const io = new IntersectionObserver(es => {
    es.forEach(e => {
      if (e.isIntersecting) { e.target.classList.add('seen'); io.unobserve(e.target); }
    });
  }, { rootMargin: '0px 0px -12% 0px', threshold: 0.08 });
  document.querySelectorAll('[data-reveal]').forEach(el => {
    if (el.getBoundingClientRect().top < innerHeight) el.classList.add('seen');
    else io.observe(el);
  });
  // hard safety net: never let a missed callback hide real content
  setTimeout(() => document.querySelectorAll('[data-reveal]')
    .forEach(el => el.classList.add('seen')), 4000);
}

/* progress rail that fills as the story scrolls */
function scrollRail() {
  const rail = document.getElementById('rail');
  if (!rail) return;
  const on = () => {
    const h = document.documentElement.scrollHeight - innerHeight;
    rail.style.transform = `scaleX(${h > 0 ? Math.min(1, scrollY / h) : 0})`;
  };
  addEventListener('scroll', on, { passive: true });
  on();
}

/* the pipeline diagram lights up stage by stage as it enters view */
function pipelineRun() {
  const wrap = document.getElementById('pipe');
  if (!wrap) return;
  const stages = [...wrap.querySelectorAll('[data-stage]')];
  let played = false;
  const play = () => {
    if (played) return;
    played = true;
    if (RM) { stages.forEach(s => s.classList.add('lit')); return; }
    stages.forEach((s, i) => setTimeout(() => s.classList.add('lit'), i * 300));
  };
  // Same rule as every other reveal here: the observer is the nice path, not the
  // only path. If it is throttled or never fires, the sequence still runs.
  const io = new IntersectionObserver(es => {
    if (es.some(e => e.isIntersecting)) { play(); io.disconnect(); }
  }, { rootMargin: '0px 0px -20% 0px', threshold: 0 });
  io.observe(wrap);
  if (wrap.getBoundingClientRect().top < innerHeight) play();
  addEventListener('scroll', function once() {
    if (wrap.getBoundingClientRect().top < innerHeight * 0.9) {
      play(); removeEventListener('scroll', once);
    }
  }, { passive: true });
}

/* ─────────────────────────── segmentation demo ──────────────────────────── */
/* Draws the same shapes twice — raw, then with region tint and boundaries —
   and wipes between them, so the segmentation idea reads without an upload. */
function segDemo(canvas) {
  const ctx = canvas.getContext('2d');
  const W = 520, H = 300;
  const dpr = Math.min(2, devicePixelRatio || 1);
  canvas.width = W * dpr; canvas.height = H * dpr;
  ctx.scale(dpr, dpr);

  const shapes = [
    { kind: 'rect', x: 40, y: 60, w: 150, h: 170, fill: '#c8563f', tint: '#17a89b' },
    { kind: 'circle', cx: 300, cy: 120, r: 68, fill: '#3f7fc8', tint: '#e0705f' },
    { kind: 'tri', pts: [[250, 275], [380, 190], [455, 270]], fill: '#c8a33f', tint: '#6272e8' },
  ];

  function paint(t) {
    ctx.clearRect(0, 0, W, H);
    ctx.fillStyle = '#14181b'; ctx.fillRect(0, 0, W, H);
    const wipe = W * t;

    for (const s of shapes) {
      // base pass
      ctx.save();
      ctx.beginPath();
      if (s.kind === 'rect') ctx.rect(s.x, s.y, s.w, s.h);
      if (s.kind === 'circle') ctx.arc(s.cx, s.cy, s.r, 0, 6.2832);
      if (s.kind === 'tri') { ctx.moveTo(...s.pts[0]); s.pts.slice(1).forEach(p => ctx.lineTo(...p)); ctx.closePath(); }
      ctx.fillStyle = s.fill; ctx.fill();
      // segmented pass, revealed by the wipe
      ctx.clip();
      ctx.beginPath(); ctx.rect(0, 0, wipe, H);
      ctx.fillStyle = s.tint; ctx.globalAlpha = 0.5; ctx.fill();
      ctx.globalAlpha = 1;
      ctx.restore();

      // boundary, drawn only on the segmented side
      ctx.save();
      ctx.beginPath(); ctx.rect(0, 0, wipe, H); ctx.clip();
      ctx.beginPath();
      if (s.kind === 'rect') ctx.rect(s.x, s.y, s.w, s.h);
      if (s.kind === 'circle') ctx.arc(s.cx, s.cy, s.r, 0, 6.2832);
      if (s.kind === 'tri') { ctx.moveTo(...s.pts[0]); s.pts.slice(1).forEach(p => ctx.lineTo(...p)); ctx.closePath(); }
      ctx.strokeStyle = 'rgba(255,255,255,.9)'; ctx.lineWidth = 2; ctx.stroke();
      ctx.restore();
    }

    // the wipe edge itself
    if (t > 0.001 && t < 0.999) {
      ctx.fillStyle = 'rgba(255,255,255,.55)';
      ctx.fillRect(wipe - 1, 0, 2, H);
    }
    ctx.font = '600 11px "JetBrains Mono", monospace';
    ctx.fillStyle = 'rgba(255,255,255,.55)';
    ctx.fillText('RAW', 14, 24);
    ctx.textAlign = 'right';
    ctx.fillText('SEGMENTED', W - 14, 24);
    ctx.textAlign = 'left';
  }

  if (RM) { paint(1); return; }
  let t0 = 0;
  const loop = now => {
    if (!t0) t0 = now;
    const p = ((now - t0) / 4200) % 1;
    const tri = p < 0.5 ? p * 2 : 2 - p * 2;      // sweep out and back
    paint(tri * tri * (3 - 2 * tri));
    requestAnimationFrame(loop);
  };
  requestAnimationFrame(loop);
}

/* ───────────────────────────── connector flow ───────────────────────────── */
/* Packets travel along the SVG paths from each source into the core, then out to
   the MCP clients. Pure SVG + CSS offset-path, no library. */
function connectorFlow() {
  document.querySelectorAll('.flow-path').forEach((p, i) => {
    const len = p.getTotalLength();
    p.style.setProperty('--len', len);
    p.style.animationDelay = (i * 0.18) + 's';
  });
}

/* ──────────────────────────────── boot ──────────────────────────────────── */
addEventListener('DOMContentLoaded', () => {
  const hero = document.getElementById('hero-canvas');
  if (hero) heroField(hero);
  const seg = document.getElementById('seg-canvas');
  if (seg) segDemo(seg);
  scrollReveal();
  scrollRail();
  pipelineRun();
  connectorFlow();
});
