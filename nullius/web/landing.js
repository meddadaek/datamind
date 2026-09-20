/* ═══════════════════════════════════════════════════════════════════════════
   Nullius — landing motion.

   The reference (waku.one) draws its imagery as point clouds that assemble and
   dissolve as you scroll. We borrow the technique and change what it draws: each
   figure here is a real analytical output — the coincidences a naive tool would
   report, a Simpson's paradox reversing, the egress boundary, a segmentation —
   rendered as thousands of points that resolve out of noise as the figure enters
   the viewport. The imagery is the argument, not decoration.

   No WebGL, no library, nothing fetched. Canvas 2D and a hand-written projection.
   ═══════════════════════════════════════════════════════════════════════════ */

(function () {
'use strict';

const RM = matchMedia('(prefers-reduced-motion:reduce)').matches;

/* palette is read from CSS so the figures follow the theme */
function pal() {
  const c = getComputedStyle(document.documentElement);
  const v = n => c.getPropertyValue(n).trim();
  return {
    accent: v('--l-accent') || '#2fd0bd',
    dim: v('--l-ink-3') || '#6e7479',
    bad: v('--l-bad') || '#ff6c86',
    warn: v('--l-warn') || '#e0a44a',
    rule: v('--l-rule') || '#2e3031',
    ink: v('--l-ink') || '#d3d7da',
  };
}

/* deterministic noise so a figure looks identical on every reload */
function rng(seed) {
  let s = seed >>> 0;
  return () => {
    s = (s * 1664525 + 1013904223) >>> 0;
    return s / 4294967296;
  };
}

/* ────────────────────────────── hero point field ────────────────────────── */
function heroField(canvas) {
  const ctx = canvas.getContext('2d');
  const COLS = 24, ROWS = 20, LAYERS = 3, N = COLS * ROWS * LAYERS;
  const rand = rng(7);
  const pts = [];
  for (let l = 0; l < LAYERS; l++)
    for (let r = 0; r < ROWS; r++)
      for (let c = 0; c < COLS; c++) {
        const clean = {
          x: (c - (COLS - 1) / 2) * 19,
          y: (r - (ROWS - 1) / 2) * 19,
          z: (l - (LAYERS - 1) / 2) * 76,
        };
        const bad = rand() < 0.15;
        pts.push({
          clean, bad, c, r, l, seed: rand() * 6.28,
          dirty: {
            x: clean.x + (rand() - 0.5) * (bad ? 280 : 78),
            y: clean.y + (rand() - 0.5) * (bad ? 220 : 62),
            z: clean.z + (rand() - 0.5) * (bad ? 320 : 120),
          },
        });
      }

  let W = 0, H = 0;
  const size = () => {
    const dpr = Math.min(2, devicePixelRatio || 1);
    const b = canvas.getBoundingClientRect();
    W = b.width; H = b.height;
    canvas.width = Math.round(W * dpr);
    canvas.height = Math.round(H * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  };
  size();
  addEventListener('resize', size);

  let P = pal();
  new MutationObserver(() => { P = pal(); })
    .observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] });

  let mx = 0, my = 0, tmx = 0, tmy = 0;
  addEventListener('pointermove', e => {
    tmx = (e.clientX / innerWidth - 0.5) * 2;
    tmy = (e.clientY / innerHeight - 0.5) * 2;
  }, { passive: true });

  const FOCAL = 820;
  let fade = 1;
  const start = performance.now();
  let raf = 0;

  function frame(now) {
    const t = (now - start) / 1000;
    /* The field recedes as the page scrolls away from it, so the hero hands
       over to the sections instead of simply being cut off. */
    const past = Math.max(0, Math.min(1, scrollY / Math.max(1, innerHeight * 0.9)));
    const fade = 1 - past;
    /* dwell on the ordered lattice; scatter only briefly */
    const u = (t % 14) / 14;
    let s = u < 0.15 ? 1 - u / 0.15
      : u < 0.28 ? 0
        : u < 0.52 ? (u - 0.28) / 0.24
          : 1;
    s = s * s * (3 - 2 * s);

    mx += (tmx - mx) * 0.04;
    my += (tmy - my) * 0.04;
    const yaw = t * 0.11 + mx * 0.45 + past * 0.35;
    const pitch = -0.2 + my * 0.24 - past * 0.18;
    const cy = Math.cos(yaw), sy = Math.sin(yaw), cp = Math.cos(pitch), sp = Math.sin(pitch);

    ctx.clearRect(0, 0, W, H);
    const cx = W / 2, cyp = H / 2, drawn = [];

    for (let i = 0; i < N; i++) {
      const p = pts[i];
      p.proj = null;
      const lag = 0.72 + 0.28 * Math.sin(p.seed);
      const k = Math.max(0, Math.min(1, (s - (1 - lag)) / lag));
      const jit = (1 - k) * Math.sin(t * 1.6 + p.seed) * 3;
      const x = p.dirty.x + (p.clean.x - p.dirty.x) * k + jit;
      const y = p.dirty.y + (p.clean.y - p.dirty.y) * k;
      const z = p.dirty.z + (p.clean.z - p.dirty.z) * k;
      const rx = x * cy - z * sy, rz = x * sy + z * cy;
      const ry = y * cp - rz * sp, rz2 = y * sp + rz * cp;
      const d = FOCAL + rz2 + past * 420;
      if (d < 60) continue;
      const sc = FOCAL / d;
      const o = { sx: cx + rx * sc, sy: cyp + ry * sc, s: sc, z: rz2, bad: p.bad, k };
      p.proj = o;
      drawn.push(o);
    }

    /* lattice edges appear only once the data is clean */
    const grid = Math.max(0, (s - 0.45) / 0.55);
    if (grid > 0.02) {
      ctx.strokeStyle = P.accent;
      ctx.lineWidth = 0.6;
      ctx.globalAlpha = grid * 0.075;
      ctx.beginPath();
      for (let i = 0; i < N; i++) {
        const p = pts[i];
        if (!p.proj || p.l !== 1) continue;
        if (p.c < COLS - 1 && pts[i + 1].proj) {
          ctx.moveTo(p.proj.sx, p.proj.sy);
          ctx.lineTo(pts[i + 1].proj.sx, pts[i + 1].proj.sy);
        }
        if (p.r < ROWS - 1 && pts[i + COLS] && pts[i + COLS].proj) {
          ctx.moveTo(p.proj.sx, p.proj.sy);
          ctx.lineTo(pts[i + COLS].proj.sx, pts[i + COLS].proj.sy);
        }
      }
      ctx.stroke();
      ctx.globalAlpha = 1;
    }

    drawn.sort((a, b) => b.z - a.z);
    for (const p of drawn) {
      const broken = p.bad && p.k < 0.8;
      /* Depth is carried by contrast, not uniform dimming: points near the
         camera read clearly while the far plane falls away. Flat opacity made
         the whole field mush, which is why it looked thin. */
      const depth = Math.max(0, Math.min(1, (p.s - 0.55) / 0.9));
      ctx.fillStyle = broken ? P.bad : (p.k > 0.5 ? P.accent : P.dim);
      ctx.globalAlpha = (0.10 + depth * 0.72) * (broken ? 1 : 0.68) * fade;
      ctx.beginPath();
      ctx.arc(p.sx, p.sy, Math.max(0.6, p.s * (broken ? 2.8 : 2.0)), 0, 6.2832);
      ctx.fill();
      /* a defect glows while it is still wrong */
      if (broken && depth > 0.35) {
        ctx.globalAlpha = 0.16 * depth * fade;
        ctx.beginPath();
        ctx.arc(p.sx, p.sy, p.s * 7, 0, 6.2832);
        ctx.fill();
      }
    }
    ctx.globalAlpha = 1;
    raf = requestAnimationFrame(frame);
  }

  if (RM) { frame(performance.now() + 9000); cancelAnimationFrame(raf); }
  else {
    raf = requestAnimationFrame(frame);
    addEventListener('scroll', () => { if (!raf) frame(performance.now()); }, { passive: true });
    new IntersectionObserver(es => es.forEach(e => {
      if (e.isIntersecting && !raf) raf = requestAnimationFrame(frame);
      else if (!e.isIntersecting && raf) { cancelAnimationFrame(raf); raf = 0; }
    }), { threshold: 0 }).observe(canvas);
  }
}

/* ──────────────────────────── figure builders ────────────────────────────
   Each returns { pts, lines } in a 0..1 normalised box. `c` selects the
   colour: 0 muted, 1 accent, 2 bad, 3 warn.                                  */

const FIGS = {
  /* 55 tested pairs; 41 are noise, 14 survive correction */
  coincidence() {
    const rand = rng(11), pts = [];
    for (let i = 0; i < 55; i++) {
      const survives = i < 14;
      const cx = 0.08 + rand() * 0.84, cy = 0.12 + rand() * 0.76;
      const n = survives ? 46 : 26;
      for (let k = 0; k < n; k++) {
        const a = rand() * 6.2832, r = Math.sqrt(rand()) * (survives ? 0.028 : 0.019);
        pts.push({ x: cx + Math.cos(a) * r, y: cy + Math.sin(a) * r * 1.4, c: survives ? 1 : 0 });
      }
    }
    return { pts, lines: [] };
  },

  /* The money figure: each group descends while the overall trend climbs.

     Coordinates here are CANVAS space, where y grows downward. A satisfaction
     score that falls therefore has an INCREASING y. Writing the real-world
     slopes directly renders the figure upside down and tells the opposite
     story - which is precisely the inversion this section is about. */
  paradox() {
    const rand = rng(23), pts = [];
    const groups = [
      /* low discount, middling satisfaction, falling  → starts higher up, drifts down */
      { x0: 0.06, x1: 0.42, y0: 0.44, y1: 0.63, c: 1 },
      /* high discount, high satisfaction, also falling → sits above group one */
      { x0: 0.56, x1: 0.94, y0: 0.15, y1: 0.34, c: 3 },
    ];
    for (const g of groups)
      for (let i = 0; i < 300; i++) {
        const t = rand();
        const x = g.x0 + t * (g.x1 - g.x0);
        const y = g.y0 + t * (g.y1 - g.y0) + (rand() - 0.5) * 0.085;
        pts.push({ x, y: Math.max(0.05, Math.min(0.93, y)), c: g.c });
      }
    return {
      pts,
      lines: [
        { x0: 0.06, y0: 0.44, x1: 0.42, y1: 0.63, c: 1, w: 2 },
        { x0: 0.56, y0: 0.15, x1: 0.94, y1: 0.34, c: 3, w: 2 },
        /* the headline trend, climbing across the whole cloud */
        { x0: 0.04, y0: 0.60, x1: 0.96, y1: 0.20, c: 2, w: 2, dash: [7, 6] },
      ],
    };
  },

  /* rows stay behind the boundary; only statistics cross it */
  boundary() {
    const rand = rng(41), pts = [];
    for (let r = 0; r < 16; r++)
      for (let c = 0; c < 22; c++)
        pts.push({
          x: 0.04 + c * 0.0165 + (rand() - 0.5) * 0.004,
          y: 0.10 + r * 0.05 + (rand() - 0.5) * 0.006,
          c: 0,
        });
    for (let i = 0; i < 5; i++) {
      const cy = 0.20 + i * 0.15;
      for (let k = 0; k < 90; k++) {
        const a = rand() * 6.2832, rr = Math.sqrt(rand()) * 0.035;
        pts.push({ x: 0.80 + Math.cos(a) * rr, y: cy + Math.sin(a) * rr, c: 1 });
      }
    }
    return {
      pts,
      lines: [{ x0: 0.58, y0: 0.02, x1: 0.58, y1: 0.98, c: 1, w: 1, dash: [5, 6] }],
    };
  },

  /* segmentation: a frame resolving into labelled regions */
  segment() {
    const rand = rng(67), pts = [];
    const shapes = [
      { kind: 'rect', x: 0.06, y: 0.16, w: 0.26, h: 0.56, c: 1, n: 900 },
      { kind: 'circ', cx: 0.54, cy: 0.36, r: 0.17, c: 3, n: 820 },
      { kind: 'tri', a: [0.46, 0.92], b: [0.72, 0.60], c2: [0.94, 0.90], c: 2, n: 620 },
    ];
    for (const s of shapes)
      for (let i = 0; i < s.n; i++) {
        if (s.kind === 'rect') pts.push({ x: s.x + rand() * s.w, y: s.y + rand() * s.h, c: s.c });
        else if (s.kind === 'circ') {
          const a = rand() * 6.2832, r = Math.sqrt(rand()) * s.r;
          pts.push({ x: s.cx + Math.cos(a) * r, y: s.cy + Math.sin(a) * r * 1.5, c: s.c });
        } else {
          let u = rand(), v = rand();
          if (u + v > 1) { u = 1 - u; v = 1 - v; }
          pts.push({
            x: s.a[0] + u * (s.b[0] - s.a[0]) + v * (s.c2[0] - s.a[0]),
            y: s.a[1] + u * (s.b[1] - s.a[1]) + v * (s.c2[1] - s.a[1]),
            c: s.c,
          });
        }
      }
    return { pts, lines: [] };
  },
};

/* ─────────────────────────── scroll-driven figure ───────────────────────── */
function figure(canvas) {
  const build = FIGS[canvas.dataset.fig];
  if (!build) return;
  const { pts, lines } = build();
  const ctx = canvas.getContext('2d');
  const rand = rng(97);
  /* every point gets a scattered origin it resolves from */
  for (const p of pts) {
    p.ox = p.x + (rand() - 0.5) * 0.85;
    p.oy = p.y + (rand() - 0.5) * 0.7;
    p.lag = 0.55 + rand() * 0.45;
    p.ph = rand() * 6.2832;
  }

  let W = 0, H = 0;
  const size = () => {
    const dpr = Math.min(2, devicePixelRatio || 1);
    W = canvas.getBoundingClientRect().width || 600;
    H = Math.round(W * 0.56);
    canvas.style.height = H + 'px';
    canvas.width = Math.round(W * dpr);
    canvas.height = Math.round(H * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  };
  size();
  addEventListener('resize', () => { size(); draw(0); });

  let P = pal();
  new MutationObserver(() => { P = pal(); })
    .observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] });
  const col = c => [P.dim, P.accent, P.bad, P.warn][c] || P.dim;

  /* progress: 0 as the figure enters from the bottom, 1 once it is settled */
  function progress() {
    const b = canvas.getBoundingClientRect();
    const p = 1 - (b.top - innerHeight * 0.25) / (innerHeight * 0.72);
    return Math.max(0, Math.min(1, p));
  }

  let raf = 0, live = false;
  function draw(now) {
    const t = (now || 0) / 1000;
    const g = RM ? 1 : progress();
    ctx.clearRect(0, 0, W, H);

    /* the figure's own ruling, fading in with the data */
    ctx.strokeStyle = P.rule;
    ctx.globalAlpha = 0.5 * g;
    ctx.lineWidth = 1;
    ctx.beginPath();
    for (let i = 1; i < 6; i++) {
      ctx.moveTo(0, (H * i) / 6); ctx.lineTo(W, (H * i) / 6);
      ctx.moveTo((W * i) / 6, 0); ctx.lineTo((W * i) / 6, H);
    }
    ctx.stroke();
    ctx.globalAlpha = 1;

    for (const p of pts) {
      const k = Math.max(0, Math.min(1, (g - (1 - p.lag)) / p.lag));
      const e = k * k * (3 - 2 * k);
      const drift = RM ? 0 : (1 - e) * Math.sin(t * 1.4 + p.ph) * 0.012;
      const x = (p.ox + (p.x - p.ox) * e + drift) * W;
      const y = (p.oy + (p.y - p.oy) * e) * H;
      ctx.fillStyle = col(p.c);
      ctx.globalAlpha = 0.14 + e * 0.5;
      ctx.beginPath();
      ctx.arc(x, y, 1.15, 0, 6.2832);
      ctx.fill();
    }

    /* trend lines draw themselves once the cloud has mostly resolved */
    const lg = Math.max(0, (g - 0.55) / 0.45);
    if (lg > 0.01) {
      for (const l of lines) {
        ctx.strokeStyle = col(l.c);
        ctx.globalAlpha = lg * 0.95;
        ctx.lineWidth = l.w || 2;
        ctx.setLineDash(l.dash || []);
        ctx.beginPath();
        ctx.moveTo(l.x0 * W, l.y0 * H);
        ctx.lineTo(l.x0 * W + (l.x1 - l.x0) * W * lg, l.y0 * H + (l.y1 - l.y0) * H * lg);
        ctx.stroke();
      }
      ctx.setLineDash([]);
    }
    ctx.globalAlpha = 1;
    if (live) raf = requestAnimationFrame(draw);
  }

  if (RM) { draw(0); return; }
  new IntersectionObserver(es => es.forEach(e => {
    if (e.isIntersecting && !live) { live = true; raf = requestAnimationFrame(draw); }
    else if (!e.isIntersecting && live) { live = false; cancelAnimationFrame(raf); }
  }), { threshold: 0 }).observe(canvas);
  draw(0);                                  // paint once even if the observer never fires
  setTimeout(() => { if (!live) draw(0); }, 1200);
}

/* ─────────────────────────────── page motion ────────────────────────────── */
function reveal() {
  if (RM) return;
  document.documentElement.classList.add('anim-on');
  const io = new IntersectionObserver(es => es.forEach(e => {
    if (e.isIntersecting) { e.target.classList.add('seen'); io.unobserve(e.target); }
  }), { rootMargin: '0px 0px -10% 0px', threshold: 0.06 });
  document.querySelectorAll('[data-reveal]').forEach(el => {
    if (el.getBoundingClientRect().top < innerHeight) el.classList.add('seen');
    else io.observe(el);
  });
  setTimeout(() => document.querySelectorAll('[data-reveal]')
    .forEach(el => el.classList.add('seen')), 4000);
}

function rail() {
  const r = document.getElementById('rail');
  if (!r) return;
  const on = () => {
    const h = document.documentElement.scrollHeight - innerHeight;
    r.style.transform = `scaleX(${h > 0 ? Math.min(1, scrollY / h) : 0})`;
  };
  addEventListener('scroll', on, { passive: true });
  on();
}

/* the pipeline ladder lights rung by rung — with a scroll fallback, because a
   throttled observer must never leave the sequence unplayed */
function ladder() {
  const wrap = document.getElementById('ladder');
  if (!wrap) return;
  const rungs = [...wrap.querySelectorAll('.rung')];
  let played = false;
  const play = () => {
    if (played) return;
    played = true;
    if (RM) return rungs.forEach(r => r.classList.add('lit'));
    rungs.forEach((r, i) => setTimeout(() => r.classList.add('lit'), i * 260));
  };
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

/* hero command block: switch harness, copy the line */
function commandBlock() {
  const tabs = [...document.querySelectorAll('.l-cmd-tabs button')];
  const out = document.getElementById('cmd-text');
  const copy = document.getElementById('cmd-copy');
  if (!tabs.length || !out) return;
  const set = b => {
    tabs.forEach(x => x.setAttribute('aria-selected', x === b));
    out.textContent = b.dataset.cmd;
  };
  tabs.forEach(b => b.onclick = () => set(b));
  set(tabs[0]);
  if (copy) copy.onclick = async () => {
    const was = copy.innerHTML;
    try { await navigator.clipboard.writeText(out.textContent); } catch (e) { return; }
    copy.textContent = 'copied';
    setTimeout(() => { copy.innerHTML = was; }, 1400);
  };
}

/* One packet per connector wire. Each rides its own path via offset-path, so
   the dot and the line can never fall out of sync. */
function packets() {
  const svg = document.querySelector('.wires svg');
  if (!svg || RM) return;
  const NS = 'http://www.w3.org/2000/svg';
  [...svg.querySelectorAll('.wire')].forEach((w, i) => {
    const d = w.getAttribute('d');
    const dot = document.createElementNS(NS, 'circle');
    dot.setAttribute('r', '2.6');
    dot.setAttribute('class', 'packet');
    dot.setAttribute('cx', '0');
    dot.setAttribute('cy', '0');
    dot.style.offsetPath = `path('${d}')`;
    dot.style.animationDelay = (i * 0.38) + 's';
    svg.appendChild(dot);
  });
}


/* ───────────────────────── MCP client picker ──────────────────────────────
   The buttons and every config panel are static markup, so the section is fully
   usable with no JavaScript at all: without it the Claude Desktop panel is
   simply the one already showing. This only adds the switching and the copy
   button. Building the markup here instead meant a stale or failed script left
   an empty box - which is exactly what the client reported seeing. */
function mcpPicker() {
  const pick = document.getElementById('mcp-pick');
  const box = document.getElementById('mcp-box');
  if (!pick || !box) return;
  const panels = [...box.querySelectorAll('.mcp-panel')];

  [...pick.children].forEach(btn => btn.onclick = () => {
    [...pick.children].forEach(b => b.setAttribute('aria-selected', b === btn));
    panels.forEach(p => { p.hidden = p.dataset.c !== btn.dataset.c; });
  });

  panels.forEach(panel => {
    const copy = panel.querySelector('.mcp-copy');
    const code = panel.querySelector('.mcp-code');
    if (!copy || !code) return;
    copy.onclick = async () => {
      const label = copy.querySelector('em');
      try { await navigator.clipboard.writeText(code.textContent); } catch (e) { return; }
      label.textContent = 'copied';
      setTimeout(() => { label.textContent = 'copy'; }, 1500);
    };
  });
}

addEventListener('DOMContentLoaded', () => {
  const hero = document.getElementById('hero-canvas');
  if (hero) heroField(hero);
  document.querySelectorAll('canvas[data-fig]').forEach(figure);
  reveal();
  rail();
  ladder();
  commandBlock();
  packets();
  mcpPicker();
});
})();
