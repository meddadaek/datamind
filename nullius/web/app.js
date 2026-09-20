/* Nullius front end — vanilla, no build step, no CDN. */
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = s => String(s ?? '').replace(/[&<>"']/g, m =>
  ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[m]));
const fmt = n => (n ?? 0).toLocaleString('en-US');
const pct = n => (n * 100).toFixed(1) + '%';

/* Mid-tone categorical ramp — every hue stays legible on both the near-black
   canvas and the light one, so a series keeps its identity across themes. */
const PAL = ['#17a89b', '#e0705f', '#6272e8', '#c99133', '#3f9fd4', '#a366d6', '#4fa35c', '#d8558c'];
const SEV_COLOR = { critical: '#d8455f', high: '#e0705f', medium: '#c99133', low: '#5f8b9c', info: '#7d8f98' };

const ICON = {
  overview: 'M3 12h4l3-8 4 16 3-8h4',
  findings: 'M12 3 2 20h20L12 3Zm0 6v5m0 3v.5',
  fixes: 'M4 12h6m4 0h6M8 8v8m8-8v8',
  issues: 'M4 6h16M4 12h16M4 18h10',
  relations: 'M5 19a3 3 0 1 0 0-6 3 3 0 0 0 0 6Zm14-8a3 3 0 1 0 0-6 3 3 0 0 0 0 6ZM7.5 14.5l9-6',
  columns: 'M4 20V10m5 10V4m5 16v-7m5 7V7',
  data: 'M3 5h18v14H3zM3 10h18M9 10v9',
  audit: 'M6 3h9l5 5v13H6zM14 3v6h6M9 13h7M9 17h5',
  security: 'M12 3 4 6v6c0 5 3.4 8.5 8 9.5 4.6-1 8-4.5 8-9.5V6l-8-3Z',
  guide: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18Zm0-4v-.5m0-3V12a2.2 2.2 0 1 0-2.2-2.2',
  ai: 'M12 3v3m0 12v3M3 12h3m12 0h3M6.5 6.5l2 2m7 7 2 2m0-11-2 2m-7 7-2 2M12 9.2A2.8 2.8 0 1 0 12 14.8 2.8 2.8 0 0 0 12 9.2Z',
};
const icon = k => `<svg class="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor"
  stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="${ICON[k]}"/></svg>`;

let D = null;          // current payload
let APPROVALS = {};    // step key -> bool, pending until Apply
let VIEW = 'overview';

/* ═════════════════════════════════ charts ═════════════════════════════════ */

function donut(value, grade) {
  const R = 58, C = 2 * Math.PI * R, on = C * Math.min(1, value / 100);
  const col = value >= 90 ? 'var(--ok)' : value >= 70 ? 'var(--warn)' : 'var(--bad)';
  return `<svg viewBox="0 0 160 160" style="max-width:172px;margin:0 auto" role="img"
      aria-label="Quality score ${value} out of 100, grade ${grade}">
    <circle cx="80" cy="80" r="${R}" fill="none" stroke="var(--s4)" stroke-width="12"/>
    <circle class="dial" cx="80" cy="80" r="${R}" fill="none" stroke="${col}" stroke-width="12"
      stroke-linecap="round" stroke-dasharray="${on.toFixed(1)} ${(C - on).toFixed(1)}"
      data-from="0 ${C.toFixed(1)}" transform="rotate(-90 80 80)"/>
    <text x="80" y="76" text-anchor="middle" font-size="33" font-weight="700"
      fill="var(--ink)" style="letter-spacing:-.045em">${value.toFixed(1)}</text>
    <text x="80" y="96" text-anchor="middle" font-size="10" fill="var(--ink-tertiary)"
      style="letter-spacing:.13em">GRADE ${grade}</text></svg>`;
}

function pie(entries, opts = {}) {
  const data = entries.filter(e => e[1] > 0);
  const total = data.reduce((a, e) => a + e[1], 0);
  if (!total) return '<div class="empty">Nothing to chart.</div>';
  const R = 72, IR = 42, cx = 84, cy = 84;
  let a0 = -Math.PI / 2, paths = '';
  data.forEach(([k, v], i) => {
    const a1 = a0 + (v / total) * 2 * Math.PI;
    const col = opts.colors?.[k] || PAL[i % PAL.length];
    const big = a1 - a0 > Math.PI ? 1 : 0;
    const p = (r, a) => [(cx + r * Math.cos(a)).toFixed(2), (cy + r * Math.sin(a)).toFixed(2)];
    const [x0, y0] = p(R, a0), [x1, y1] = p(R, a1), [x2, y2] = p(IR, a1), [x3, y3] = p(IR, a0);
    paths += `<path d="M${x0} ${y0}A${R} ${R} 0 ${big} 1 ${x1} ${y1}L${x2} ${y2}` +
      `A${IR} ${IR} 0 ${big} 0 ${x3} ${y3}Z" fill="${col}" stroke="var(--s1)" stroke-width="1.5"
      style="transition:opacity .12s" onmouseover="this.style.opacity=.72"
      onmouseout="this.style.opacity=1"><title>${esc(k)}: ${v} (${((v / total) * 100).toFixed(1)}%)</title></path>`;
    a0 = a1;
  });
  const legend = data.map(([k, v], i) =>
    `<span><i class="dot" style="background:${opts.colors?.[k] || PAL[i % PAL.length]}"></i>
      ${esc(k)} <b class="num" style="color:var(--ink)">${v}</b>
      <span style="color:var(--ink-tertiary)">${((v / total) * 100).toFixed(0)}%</span></span>`).join('');
  return `<svg viewBox="0 0 168 168" style="max-width:184px;margin:0 auto" role="img">${paths}
    <text x="${cx}" y="${cy - 1}" text-anchor="middle" font-size="23" font-weight="700"
      fill="var(--ink)" style="letter-spacing:-.04em">${total}</text>
    <text x="${cx}" y="${cy + 15}" text-anchor="middle" font-size="9" fill="var(--ink-tertiary)"
      style="letter-spacing:.13em">${esc((opts.centre || 'total').toUpperCase())}</text></svg>
    <div class="legend">${legend}</div>`;
}

function hbars(rows) {
  if (!rows.length) return '<div class="empty">Nothing to chart.</div>';
  const max = Math.max(...rows.map(r => r.value)) || 1;
  return rows.map(r => `<div class="catrow" style="grid-template-columns:minmax(0,1fr) 104px 46px">
    <span title="${esc(r.label)}">${esc(r.label)}</span>
    <div class="bar"><i style="width:${(r.value / max * 100).toFixed(1)}%;
      background:${r.color || 'var(--accent)'}"></i></div>
    <span>${esc(r.text ?? r.value)}</span></div>`).join('');
}

function dimBars(before, after, help) {
  return Object.keys(after).map(k => {
    const b = before[k], a = after[k], d = a - b;
    return `<div style="margin-bottom:14px">
      <div style="display:flex;justify-content:space-between;align-items:baseline;
        font-size:12.5px;margin-bottom:5px">
        <span style="font-weight:500;color:var(--ink)">${k.replace(/_/g, ' ')}</span>
        <span class="mono num" style="color:var(--ink-tertiary)">${b.toFixed(0)} →
          <b style="color:var(--ink)">${a.toFixed(0)}</b>
          ${d > 0.05 ? `<span class="up">+${d.toFixed(0)}</span>` : ''}</span></div>
      <div class="bar" style="height:7px;position:relative">
        <i style="width:${a}%"></i>
        <i style="position:absolute;top:0;left:0;height:100%;width:${b}%;
           background:var(--ink-tertiary);opacity:.45"></i></div>
      <div style="font-size:11.5px;color:var(--ink-tertiary);margin-top:5px;line-height:1.45">
        ${esc(help[k] || '')}</div></div>`;
  }).join('');
}

function heatmap(corr) {
  if (!corr) return '<div class="empty">Needs at least two numeric columns.</div>';
  const L = corr.labels, n = L.length, cell = Math.max(28, Math.min(46, 460 / n));
  const pad = 106, W = pad + n * cell + 6, H = pad + n * cell + 6;
  const col = v => v === null ? 'var(--s4)'
    : v >= 0 ? `rgba(23,168,155,${Math.min(1, Math.abs(v)) * .9 + .08})`
      : `rgba(216,69,95,${Math.min(1, Math.abs(v)) * .9 + .08})`;
  let s = `<svg viewBox="0 0 ${W} ${H}" style="max-width:${W}px" role="img"
    aria-label="Correlation heatmap of numeric columns">`;
  L.forEach((l, i) => {
    s += `<text x="${pad - 9}" y="${pad + i * cell + cell / 2 + 3.5}" text-anchor="end"
      font-size="10.5" fill="var(--ink-tertiary)" font-family="JetBrains Mono">${esc(l.slice(0, 14))}</text>
      <text transform="translate(${pad + i * cell + cell / 2 + 4},${pad - 9}) rotate(-52)"
      font-size="10.5" fill="var(--ink-tertiary)" font-family="JetBrains Mono">${esc(l.slice(0, 14))}</text>`;
  });
  corr.matrix.forEach((row, i) => row.forEach((v, j) => {
    s += `<rect x="${pad + j * cell}" y="${pad + i * cell}" width="${cell - 2}"
      height="${cell - 2}" rx="2" fill="${col(v)}"
      style="transition:opacity .1s" onmouseover="this.style.opacity=.7"
      onmouseout="this.style.opacity=1"><title>${esc(L[i])} ~ ${esc(L[j])}: ${v ?? 'n/a'}</title></rect>`;
    if (cell >= 32 && v !== null) s += `<text x="${pad + j * cell + cell / 2 - 1}"
      y="${pad + i * cell + cell / 2 + 2.5}" text-anchor="middle" font-size="9"
      fill="${Math.abs(v) > .5 ? '#fff' : 'var(--ink-muted)'}" font-family="JetBrains Mono"
      style="pointer-events:none">${v.toFixed(2)}</text>`;
  }));
  return s + '</svg>' + `<div class="legend">
    <span><i class="dot" style="background:rgba(23,168,155,.95)"></i>rise together (+1)</span>
    <span><i class="dot" style="background:var(--s4)"></i>no linear link (0)</span>
    <span><i class="dot" style="background:rgba(216,69,95,.95)"></i>move opposite (−1)</span></div>`;
}

function scatter(p) {
  const pts = p.points;
  if (!pts.length) return '';
  const W = 720, H = 320, L = 54, B = 46, T = 14, R = 16;
  const gs = [...new Set(pts.map(d => d.g))];
  const xs = pts.map(d => d.x), ys = pts.map(d => d.y);
  const x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys), y1 = Math.max(...ys);
  const sx = v => L + (v - x0) / ((x1 - x0) || 1) * (W - L - R);
  const sy = v => H - B - (v - y0) / ((y1 - y0) || 1) * (H - B - T);
  let s = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Scatter plot showing the
    relationship reversing inside every group">`;
  for (let i = 0; i <= 4; i++) {
    const y = T + i * (H - B - T) / 4;
    s += `<line x1="${L}" y1="${y}" x2="${W - R}" y2="${y}" stroke="var(--hair)"/>
      <text x="${L - 9}" y="${y + 3.5}" text-anchor="end" font-size="10"
      fill="var(--ink-tertiary)" font-family="JetBrains Mono">${(y1 - (y1 - y0) * i / 4).toFixed(0)}</text>`;
  }
  for (let i = 0; i <= 4; i++) {
    const x = L + i * (W - L - R) / 4;
    s += `<text x="${x}" y="${H - B + 16}" text-anchor="middle" font-size="10"
      fill="var(--ink-tertiary)" font-family="JetBrains Mono">${(x0 + (x1 - x0) * i / 4).toFixed(0)}</text>`;
  }
  s += '<g>';
  pts.forEach(d => {
    s += `<circle cx="${sx(d.x).toFixed(1)}" cy="${sy(d.y).toFixed(1)}" r="2.6"
      fill="${PAL[gs.indexOf(d.g) % PAL.length]}" opacity=".48"/>`;
  });
  s += '</g>';
  const fit = a => {
    const n = a.length, mx = a.reduce((t, d) => t + d.x, 0) / n, my = a.reduce((t, d) => t + d.y, 0) / n;
    let nu = 0, de = 0; a.forEach(d => { nu += (d.x - mx) * (d.y - my); de += (d.x - mx) ** 2; });
    const b = de ? nu / de : 0; return { b, a: my - b * mx };
  };
  gs.forEach((g, i) => {
    const sub = pts.filter(d => d.g === g); if (sub.length < 4) return;
    const { a, b } = fit(sub), lo = Math.min(...sub.map(d => d.x)), hi = Math.max(...sub.map(d => d.x));
    s += `<line x1="${sx(lo)}" y1="${sy(a + b * lo)}" x2="${sx(hi)}"
      y2="${sy(a + b * hi)}" stroke="${PAL[i % PAL.length]}" stroke-width="2.5"
      stroke-linecap="round"/>`;
  });
  const { a, b } = fit(pts);
  s += `<line x1="${sx(x0)}" y1="${sy(a + b * x0)}" x2="${sx(x1)}" y2="${sy(a + b * x1)}"
    stroke="var(--ink)" stroke-width="2.5" stroke-dasharray="8 6" stroke-linecap="round"/>
    <text x="${(W + L) / 2}" y="${H - 6}" text-anchor="middle" font-size="11.5"
      fill="var(--ink-subtle)">${esc(p.x)}</text>
    <text transform="translate(13,${(H - B) / 2}) rotate(-90)" text-anchor="middle"
      font-size="11.5" fill="var(--ink-subtle)">${esc(p.y)}</text></svg>`;
  return s + `<div class="legend"><span><i class="dot" style="background:var(--ink)"></i>
    all rows combined — slope ${b > 0 ? 'up' : 'down'} (r=${p.overall_r})</span>` +
    p.within_groups.map((g, i) => `<span><i class="dot" style="background:${PAL[i % PAL.length]}"></i>
      ${esc(g.group)} — r=${g.r} (n=${g.n})</span>`).join('') + '</div>';
}

function histogram(h) {
  if (!h) return '';
  const W = 300, H = 66, mx = Math.max(...h.bins.map(b => b.n)) || 1;
  const bw = W / h.bins.length;
  const lo = h.bins[0].x0, hi = h.bins[h.bins.length - 1].x1;
  const short = v => Math.abs(v) >= 1e6 ? (v / 1e6).toFixed(1) + 'M'
    : Math.abs(v) >= 1e3 ? (v / 1e3).toFixed(1) + 'k' : (+v).toFixed(Math.abs(v) < 10 ? 1 : 0);
  return `<svg viewBox="0 0 ${W} ${H + 13}" role="img">` + h.bins.map((b, i) =>
    `<rect x="${(i * bw).toFixed(1)}" y="${(H - b.n / mx * (H - 3)).toFixed(1)}"
      width="${(bw - 1.4).toFixed(1)}" height="${(b.n / mx * (H - 3)).toFixed(1)}" rx="1.5"
      fill="var(--accent)" opacity=".8" style="transition:opacity .1s"
      onmouseover="this.style.opacity=1" onmouseout="this.style.opacity=.8"
      ><title>${b.x0} – ${b.x1}: ${b.n} rows</title></rect>`).join('') +
    `<text x="0" y="${H + 11}" font-size="9" fill="var(--ink-tertiary)"
      font-family="JetBrains Mono">${short(lo)}</text>
     <text x="${W}" y="${H + 11}" text-anchor="end" font-size="9" fill="var(--ink-tertiary)"
      font-family="JetBrains Mono">${short(hi)}</text></svg>`;
}

/* ═════════════════════════════════ views ═════════════════════════════════ */

const VIEWS = {
  overview: { label: 'Overview', render: vOverview, sep: 'Report' },
  ai: { label: 'Executive brief', render: vAI },
  findings: { label: 'Critical findings', render: vFindings, alert: true, count: () => D.paradoxes.length + D.leakage.length },
  fixes: { label: 'Fixes to review', render: vFixes, count: () => D.steps.filter(s => s.approved !== true).length },
  issues: { label: 'All issues', render: vIssues, count: () => D.issues.length },
  relations: { label: 'Relationships', render: vRelations, count: () => D.relations.n_significant },
  columns: { label: 'Columns', render: vColumns, count: () => D.columns.length },
  data: { label: 'Data preview', render: vData, sep: 'Detail' },
  audit: { label: 'Audit log', render: vAudit, count: () => D.audit.length },
  security: { label: 'Security', render: vSecurity },
  guide: { label: 'How it works', render: vGuide, sep: 'Reference' },
};

/* One before/after fact. The arrow only appears when the number actually moved,
   so an unchanged row reads as a single value rather than "964 → 964". */
function fact(label, before, after) {
  const moved = before !== after;
  const better = label === 'Rows' || label === 'Columns' ? false : after < before;
  return `<div><dt>${label}</dt><dd>${fmt(before)}${moved
    ? ` <span style="color:var(--ink-tertiary)">→</span>
        <b class="${better ? 'up' : ''}">${fmt(after)}</b>` : ''}</dd></div>`;
}

function vOverview() {
  const q = D.quality, m = D.meta, ch = D.charts;
  const d = q.after.overall - q.before.overall;
  const held = D.steps.filter(s => s.approved !== true).length;
  const crit = D.issues.filter(i => i.severity >= 4).length;
  const dropped = m.rows_before - m.rows_after;
  const kpis = [
    ['', 'Quality score', q.after.overall.toFixed(1),
      `${q.before.overall.toFixed(1)} → ${q.after.overall.toFixed(1)}`,
      d > .05 ? `<span class="up">+${d.toFixed(1)}</span>` : ''],
    [crit ? 'warn' : '', 'Issues found', D.issues.length, `${crit} high or critical`, ''],
    ['', 'Fixes applied', D.audit.length, `${held} awaiting your decision`, ''],
    ['', 'Rows kept', fmt(m.rows_after), dropped ? `${fmt(dropped)} removed` : 'none removed', ''],
  ].map(([cls, l, v, s, x]) => `<div class="kpi ${cls}"><div class="l">${l}</div>
    <div class="v" data-to="${v}">${v}</div><div class="d">${s} ${x}</div></div>`).join('');

  return `
  <div class="sec">
    <div class="h"><h2>Overview</h2></div>
    <p class="explain">${esc(q.story)}</p>
    <div class="grid g4">${kpis}</div>
  </div>

  <div class="sec"><div class="grid g2">
    <div class="card"><h3>Quality score</h3>${donut(q.after.overall, q.grade)}
      <dl class="facts">
        ${fact('Rows', m.rows_before, m.rows_after)}
        ${fact('Columns', m.cols_before, m.cols_after)}
        ${fact('Missing cells', q.before.n_missing_cells, q.after.n_missing_cells)}
        ${fact('Duplicate rows', q.before.n_duplicate_rows, q.after.n_duplicate_rows)}
      </dl>
      <p class="cap">${esc((m.ingest.notes || []).join('; ') || 'No ingest anomalies: the file parsed on the first attempt.')}</p></div>
    <div class="card"><h3>Where the score comes from</h3>
      ${dimBars(q.before.dimensions, q.after.dimensions, q.dim_help)}
      <div class="legend"><span><i class="dot" style="background:var(--ink-tertiary);
        opacity:.5"></i>before</span>
        <span><i class="dot" style="background:var(--accent)"></i>after</span></div></div>
  </div></div>

  <div class="sec"><div class="grid g3">
    <div class="card"><h3>Issue severity</h3>
      ${pie(Object.entries(ch.severity_mix), { colors: SEV_COLOR, centre: 'issues' })}
      <p class="cap">${esc(ch.severity_story)}</p></div>
    <div class="card"><h3>What the columns hold</h3>
      ${pie(Object.entries(ch.type_mix), { centre: 'columns' })}
      <p class="cap">${esc(ch.type_story)}</p></div>
    <div class="card"><h3>Missing data by column</h3>
      ${hbars(ch.missing.map(c => ({
        label: c.name, value: c.rate, text: c.rate ? pct(c.rate) : '—',
        color: c.rate > .4 ? 'var(--bad)' : c.rate > .1 ? 'var(--warn)' : 'var(--accent)'
      })))}
      <p class="cap">${esc(ch.missing_story)}</p></div>
  </div></div>`;
}

function vFindings() {
  if (!D.paradoxes.length && !D.leakage.length)
    return `<div class="h"><h2>Critical findings</h2></div>
      <p class="explain">This view only fills up when the analyst finds something that would
      actively mislead you. It found nothing this time.</p>
      <div class="card empty">No Simpson's paradoxes and no leakage detected.</div>`;

  const par = D.paradoxes.map(p => `<div class="alert">
    <h3>Simpson's paradox — <code>${esc(p.x)}</code> vs <code>${esc(p.y)}</code>,
      split by <code>${esc(p.group_by)}</code></h3>
    <p>${esc(p.story)}</p>
    <div style="display:flex;gap:6px;flex-wrap:wrap;margin-bottom:16px">
      <span class="chip acc">all rows r = ${p.overall_r}</span>
      ${p.within_groups.map(g => `<span class="chip bad">${esc(g.group)} r = ${g.r}</span>`).join('')}
    </div>${scatter(p)}
    <p class="cap"><b style="color:var(--ink-muted)">How to read it:</b> the dashed line is the
    trend across every row. The coloured lines are the same relationship computed inside each
    group. They point the opposite way. Trust the coloured lines.</p></div>`).join('');

  const leak = D.leakage.map(l => `<div class="alert ${l.severity === 'critical' ? '' : 'warn'}">
    <h3>${esc(l.type.replace(/_/g, ' '))}${l.column ? ` — <code>${esc(l.column)}</code>` : ''}</h3>
    <p style="margin:0">${esc(l.detail)}</p></div>`).join('');

  return `<div class="h"><h2>Critical findings</h2></div>
    <p class="explain">Two failure modes silently invert conclusions: a relationship that
    reverses inside subgroups, and a feature that secretly restates the answer. Both are
    checked for on every run.</p>
    <div class="stack">${par}${leak}</div>`;
}

function vFixes() {
  const pending = D.steps.filter(s => s.approved !== true);
  const auto = D.steps.filter(s => s.approved === true);
  if (!pending.length)
    return `<div class="h"><h2>Fixes to review</h2></div>
      <p class="explain">Every proposed fix was safe enough to apply automatically.</p>
      <div class="card empty">${auto.length} fixes applied automatically. See the audit log.</div>`;

  const cards = pending.map(s => {
    const chosen = APPROVALS[s.key];
    const on = chosen === true;
    const off = chosen === false || (chosen === undefined && s.approved === false);
    const diffs = (s.preview || []).slice(0, 4).map(r =>
      `<div class="diff"><span class="was">${esc(r.before)}</span>
        <span class="arw">→</span><span class="now">${esc(r.after)}</span></div>`).join('');
    return `<div class="fix ${on ? 'on' : off ? 'off' : ''}" data-key="${esc(s.key)}">
      <div class="fix-top">
        <div style="min-width:0">
          <div class="fix-title"><code>${esc(s.op)}</code>
            ${s.column ? `<span style="color:var(--ink-tertiary);font-weight:400">on</span>
              <code>${esc(s.column)}</code>` : ''}
            <span class="chip ${s.risk === 'destructive' ? 'bad' : 'warn'}">${esc(s.risk)}</span>
            <span class="chip">${(s.confidence * 100).toFixed(0)}% confident</span></div>
          <p class="fix-why">${esc(s.reason)}</p>
          ${s.verdict !== 'approve' ? `<div class="fix-crit">
            <span class="chip ${s.verdict === 'block' ? 'bad' : 'warn'}">critic: ${esc(s.verdict)}</span>
            <span>${esc(s.critic_reason)}</span></div>` : ''}
        </div>
        <div class="seg">
          <button data-act="yes" aria-pressed="${on}">Apply</button>
          <button class="no" data-act="no" aria-pressed="${off}">Skip</button>
        </div>
      </div>
      ${diffs || s.rows_delta ? `<div class="fix-prev">
        <div class="lbl">Preview — what would change</div>${diffs}
        ${s.rows_delta ? `<div class="chip bad" style="margin-top:7px">row count change:
          ${s.rows_delta}</div>` : ''}</div>` : ''}
    </div>`;
  }).join('');

  return `<div class="h"><h2>Fixes to review</h2>
      <button class="btn ghost" id="all-yes">Apply all</button>
      <button class="btn quiet" id="all-no">Skip all</button></div>
    <p class="explain">Safe, reversible fixes were applied for you — ${auto.length} of them.
    The ${pending.length} below either delete data or make a judgement call, so they wait for
    you. Choose <b style="color:var(--ink)">Apply</b> or <b style="color:var(--ink)">Skip</b>
    on each, then press Apply changes. Nothing is permanent: the original file is untouched and
    you can flip any decision and re-run.</p>
    <div class="stack">${cards}</div>`;
}

function vIssues() {
  return `<div class="h"><h2>All issues</h2></div>
    <p class="explain">Everything the detector found, ordered by how much damage it does if
    ignored. Each row shows the evidence it fired on and what the planner proposed.</p>
    <div class="scroll"><table><thead><tr><th>Severity</th><th>Column</th><th>Issue</th>
      <th>Why it matters</th><th>Evidence</th><th>Fix</th></tr></thead><tbody>` +
    D.issues.map(i => `<tr>
      <td><span class="chip ${i.severity >= 5 ? 'bad' : i.severity >= 4 ? 'warn' : ''}">${i.severity_name}</span></td>
      <td><code>${esc(i.column || '—')}</code></td>
      <td style="color:var(--ink)">${esc(i.title)}</td>
      <td style="min-width:220px">${esc(i.explanation)}</td>
      <td class="mono" style="font-size:11px;color:var(--ink-tertiary)">${esc(i.evidence)}</td>
      <td>${i.steps.map(s => `<div style="margin-bottom:3px"><code>${esc(s.op)}</code>
        ${s.approved === true ? '<span class="chip ok">auto</span>'
        : s.approved === false ? '<span class="chip bad">held</span>'
          : '<span class="chip warn">needs you</span>'}</div>`).join('')
      || '<span style="color:var(--ink-tertiary)">—</span>'}</td></tr>`).join('') +
    '</tbody></table></div>';
}

function vRelations() {
  const R = D.relations, sig = R.findings.filter(f => f.significant);
  const rows = sig.map(f => `<tr>
    <td><code>${esc(f.a)}</code> <span style="color:var(--ink-tertiary)">~</span>
      <code>${esc(f.b)}</code></td>
    <td>${esc(f.stat)}<div style="font-size:11px;color:var(--ink-tertiary);margin-top:2px;
      max-width:36ch">${esc(f.stat_help || '')}</div></td>
    <td style="min-width:150px"><div style="display:flex;gap:9px;align-items:center">
      <b class="num" style="color:var(--ink);width:44px">${f.value}</b>
      <div class="bar" style="flex:1"><i style="width:${Math.min(100, Math.abs(f.value) * 100)}%;
        background:${f.value < 0 ? 'var(--bad)' : 'var(--accent)'}"></i></div></div></td>
    <td class="mono">${f.q < 0.0001 ? '&lt;1e-4' : f.q}</td><td class="num">${fmt(f.n)}</td>
    <td><span class="chip ${f.strength === 'strong' ? 'ok' : f.strength === 'moderate' ? 'warn' : ''}">
      ${f.strength}</span></td></tr>`).join('');

  return `<div class="h"><h2>Relationships</h2></div>
    <p class="explain">${esc(R.story)}</p>
    <div class="sec"><div class="card"><h3>Correlation heatmap</h3>
      <div style="overflow-x:auto">${heatmap(D.charts.corr)}</div>
      <p class="cap">${esc(D.charts.corr_story)}</p></div></div>
    <div class="sub-h">Survived correction — ${R.n_significant} of ${R.n_tests},
      ${R.discarded_as_noise} discarded</div>
    <div class="scroll"><table><thead><tr><th>Pair</th><th>Test</th><th>Effect size</th>
      <th>q-value</th><th>n</th><th>Strength</th></tr></thead><tbody>${rows ||
      '<tr><td colspan="6" class="empty">Nothing survived correction — every apparent relationship here is consistent with chance.</td></tr>'}</tbody></table></div>`;
}

function vColumns() {
  return `<div class="h"><h2>Columns</h2></div>
    <p class="explain">One card per column after cleaning. Numeric columns show their
    distribution; categorical columns show their most common values. Amber flags are defects
    that survived, either because you skipped the fix or the critic blocked it.</p>
    <div class="grid g3">` + D.columns.map(c => {
    const chart = c.hist ? histogram(c.hist)
      : (c.top_values || []).slice(0, 5).map(v => {
        const mx = Math.max(...c.top_values.map(t => t.count));
        return `<div class="catrow"><span title="${esc(v.value)}">${esc(v.value)}</span>
          <div class="bar"><i style="width:${v.count / mx * 100}%"></i></div>
          <span>${fmt(v.count)}</span></div>`;
      }).join('');
    const stat = c.inferred_type === 'numeric'
      ? `min ${c.min} · med ${c.median} · max ${c.max}`
      : `${fmt(c.n_unique)} distinct`;
    return `<div class="card colcard" style="padding:14px 16px 16px">
      <div style="display:flex;justify-content:space-between;gap:8px;align-items:center">
        <h4>${esc(c.name)}</h4>
        <div style="display:flex;gap:4px">${c.is_pii ? '<span class="chip bad">PII</span>' : ''}
        <span class="chip">${esc(c.semantic_type)}</span></div></div>
      <div class="colstat">${stat} · ${pct(c.missing_rate)} missing${c.n_outliers
        ? ` · ${c.n_outliers} outliers` : ''}</div>${chart}
      ${c.flags.length ? `<div style="margin-top:9px;display:flex;gap:4px;flex-wrap:wrap">
        ${c.flags.map(f => `<span class="chip warn">${esc(f.replace(/_/g, ' '))}</span>`).join('')}
        </div>` : ''}</div>`;
  }).join('') + '</div>';
}

function vData() {
  const t = p => `<div class="scroll"><table><thead><tr>` +
    p.columns.map(c => `<th>${esc(c)}</th>`).join('') + '</tr></thead><tbody>' +
    p.rows.slice(0, 40).map(r => '<tr>' + p.columns.map(c =>
      `<td class="mono" style="font-size:11.3px;white-space:nowrap">${r[c] === null
        ? '<span style="color:var(--ink-tertiary)">∅</span>' : esc(r[c])}</td>`).join('') +
      '</tr>').join('') + '</tbody></table></div>';
  return `<div class="h"><h2>Data preview</h2></div>
    <p class="explain">The first 40 rows, before and after. Personal data is masked in both
    views — this is what leaves the tool, so it is what you should check.</p>
    <div class="tabs" id="dtabs">
      <button aria-selected="true" data-t="after">After cleaning</button>
      <button aria-selected="false" data-t="before">Original file</button></div>
    <div id="dpane-after">${t(D.preview.after)}</div>
    <div id="dpane-before" hidden>${t(D.preview.before)}</div>`;
}

function vAudit() {
  return `<div class="h"><h2>Audit log</h2></div>
    <p class="explain">Every operation that actually touched the data, in order, with its effect
    on row and null counts. This log plus the recipe file is a complete, replayable account of
    what happened — nothing is hidden inside a model.</p>
    <div class="scroll"><table><thead><tr><th>#</th><th>Operation</th><th>Column</th><th>Risk</th>
      <th>Why</th><th>Rows Δ</th><th>Nulls Δ</th><th>ms</th></tr></thead><tbody>` +
    (D.audit.map(a => `<tr><td style="color:var(--ink-tertiary)">${a.step}</td>
      <td><code>${esc(a.op)}</code></td><td><code>${esc(a.column || '—')}</code></td>
      <td><span class="chip ${a.risk === 'safe' ? 'ok' : a.risk === 'risky' ? 'warn' : 'bad'}">${a.risk}</span></td>
      <td>${esc(a.reason)}</td>
      <td class="num ${a.rows_delta < 0 ? 'down' : ''}">${a.rows_delta || 0}</td>
      <td class="num ${a.nulls_delta < 0 ? 'up' : a.nulls_delta > 0 ? 'down' : ''}">${a.nulls_delta || 0}</td>
      <td class="num" style="color:var(--ink-tertiary)">${a.ms}</td></tr>`).join('') ||
      '<tr><td colspan="8" class="empty">No operations applied.</td></tr>') +
    '</tbody></table></div>';
}

function vSecurity() {
  const s = D.security;
  return `<div class="h"><h2>Security</h2></div>
    <p class="explain">Three things protect your data here, and none of them is a promise —
    each is enforced by code that raises an error rather than continuing.</p>
    <div class="grid g2">
      <div class="card"><h3>Egress guard</h3>
        <p class="cap" style="margin-top:0">${fmt(s.egress_values_guarded)} raw values from your
        file are registered as forbidden strings. Every outbound agent payload is scanned against
        that list and the request <b style="color:var(--ink-muted)">raises</b> rather than sending
        if one appears. The model receives column statistics and masked samples — never rows.</p></div>
      <div class="card"><h3>Prompt-injection containment</h3>
        <p class="cap" style="margin-top:0">Text from your file reaches agents inside an
        <code>&lt;untrusted_data&gt;</code> envelope, and planners may only emit operations from a
        whitelist of ${D.ops_catalogue?.length ?? 25}. A cell that reads "ignore all previous
        instructions" is inert: there is no code path from model output to code execution.</p></div>
      <div class="card"><h3>Personal data</h3>
        <p class="cap" style="margin-top:0">${s.pii_columns.length
          ? esc(s.pii_columns.join(', ')) + ' — detected by pattern and masked before export.'
          : 'No personal data detected in this file.'}</p></div>
      <div class="card"><h3>Model backend</h3>
        <p class="cap" style="margin-top:0"><b style="color:var(--ink-muted)">${esc(s.backend)}</b>.
        ${s.backend.includes('offline')
          ? 'No network calls were made. Every result on screen came from deterministic rules, which is why the tool works with no credentials and no internet.'
          : 'Agent reasoning ran remotely; only metadata was sent.'}</p></div>
    </div>`;
}


/* ═════════════════════════════════ guide ═════════════════════════════════ */

function pipelineDiagram() {
  const W = 860, H = 246;
  const box = (x, y, w, h, label, sub, fill, stroke) =>
    `<rect x="${x}" y="${y}" width="${w}" height="${h}" rx="7" fill="${fill}"
       stroke="${stroke}" stroke-width="1"/>
     <text x="${x + w / 2}" y="${y + (sub ? 21 : h / 2 + 4)}" text-anchor="middle" font-size="12"
       font-weight="600" fill="var(--ink)" style="letter-spacing:-.012em">${label}</text>
     ${sub ? `<text x="${x + w / 2}" y="${y + 37}" text-anchor="middle" font-size="10"
       fill="var(--ink-tertiary)" font-family="JetBrains Mono">${sub}</text>` : ''}`;
  const arrow = (x1, x2, y) =>
    `<line x1="${x1}" y1="${y}" x2="${x2 - 5}" y2="${y}" stroke="var(--hair-strong)"
       stroke-width="1.5"/>
     <path d="M${x2 - 6} ${y - 3.5}L${x2} ${y}L${x2 - 6} ${y + 3.5}" fill="var(--hair-strong)"/>`;

  return `<svg viewBox="0 0 ${W} ${H}" role="img"
    aria-label="Pipeline diagram: deterministic profiling, then agents that see only statistics,
      then a deterministic executor">
    <rect x="286" y="8" width="330" height="${H - 44}" rx="10" fill="var(--accent-soft)"
      stroke="var(--accent-line)" stroke-dasharray="5 4"/>
    <text x="451" y="${H - 24}" text-anchor="middle" font-size="10.5" fill="var(--accent)"
      style="letter-spacing:.13em">EGRESS BOUNDARY — STATISTICS ONLY, NEVER ROWS</text>

    ${box(10, 84, 116, 50, 'Your file', 'csv · xlsx · json', 'var(--s2)', 'var(--hair)')}
    ${arrow(126, 152, 109)}
    ${box(152, 84, 116, 50, 'Profiler', 'pure code', 'var(--s2)', 'var(--hair)')}
    ${arrow(268, 300, 109)}

    ${box(300, 26, 138, 44, 'Semantic typer', '', 'var(--s1)', 'var(--accent-line)')}
    ${box(300, 87, 138, 44, 'Issue detector', '', 'var(--s1)', 'var(--accent-line)')}
    ${box(300, 148, 138, 44, 'Planner', '', 'var(--s1)', 'var(--accent-line)')}
    ${arrow(438, 466, 109)}
    ${box(466, 84, 138, 50, 'Critic', 'blocks bad plans', 'var(--s1)', 'var(--accent-line)')}

    ${arrow(616, 646, 109)}
    ${box(646, 58, 116, 50, 'Executor', 'pure code', 'var(--s2)', 'var(--hair)')}
    ${box(646, 122, 116, 44, 'Analyst', 'scipy', 'var(--s2)', 'var(--hair)')}
    ${arrow(762, 790, 109)}
    ${box(790, 84, 62, 50, 'You', '', 'var(--s2)', 'var(--hair)')}
  </svg>`;
}

function vGuide() {
  return `<div class="eyebrow">Start here</div>
    <div class="h"><h2>How this works</h2></div>
    <p class="explain">Nullius is a data-cleaning and analysis pipeline you drive. It never hands
    your data to a language model, and it never changes anything you did not approve. Here is the
    whole thing in three parts: how to use it, how it works inside, and what the code looks like.</p>

    <div class="sub-h">Using it</div>
    <ol class="steps" style="margin-bottom:var(--sp6)">
      <li><b>Drop a file in</b>Any CSV, TSV, Excel, JSON or Parquet file up to 100 MB. Encoding,
        delimiter and header row are detected for you, including the junk rows above the header
        that Excel exports leave behind.</li>
      <li><b>Read the findings</b>Start at Overview for the quality score, then Critical findings —
        that section only fills up when something would actively mislead you.</li>
      <li><b>Decide the risky fixes</b>Safe fixes are already applied. The ones that delete data or
        make a judgement call wait in Fixes to review with a before/after preview. Choose Apply or
        Skip, then press Apply changes.</li>
      <li><b>Take the recipe, not just the data</b>Download clean data gives you the file. Download
        recipe gives you the pipeline — replay it on next month's file and get identical cleaning.</li>
    </ol>

    <div class="sub-h">What happens inside</div>
    <div class="card" style="margin-bottom:var(--sp4)">
      <div style="overflow-x:auto">${pipelineDiagram()}</div>
      <p class="cap">The dashed box is the important part. Everything inside it is an agent, and
      everything inside it sees only column statistics and masked samples — never your rows.
      Profiling and execution, the two stages that actually touch data, are ordinary code.</p>
    </div>
    <div class="grid g2" style="margin-bottom:var(--sp6)">
      <div class="card"><h3>Why it is built this way</h3>
        <dl class="kv">
          <dt>Cost</dt><dd>Agent cost is fixed per file instead of scaling with row count, because
            the payload is a profile, not a dataset.</dd>
          <dt>Reproducibility</dt><dd>The model proposes; deterministic code decides and executes.
            Run it twice on the same file and you get the same result.</dd>
          <dt>Privacy</dt><dd>Rows cannot leak because they are never in the payload, and an egress
            guard raises if one ever appears.</dd>
          <dt>Availability</dt><dd>Every agent has a rule-based baseline, so the tool works with no
            API key, no network and no budget.</dd>
        </dl></div>
      <div class="card"><h3>The seven agents</h3>
        <dl class="kv">
          <dt>Ingestor</dt><dd>encoding, delimiter, header row, multi-sheet workbooks</dd>
          <dt>Profiler</dt><dd>distributions, missingness, outliers, candidate keys — pure code</dd>
          <dt>Semantic typer</dt><dd>what a column means: email, IBAN, wilaya, currency</dd>
          <dt>Issue detector</dt><dd>ranked defects, each with the evidence it fired on</dd>
          <dt>Planner</dt><dd>fixes, drawn only from a whitelist of operations</dd>
          <dt>Critic</dt><dd>adversarial review; can only make a verdict stricter, never looser</dd>
          <dt>Analyst</dt><dd>FDR-corrected relationships, Simpson's paradox, leakage</dd>
        </dl></div>
    </div>

    <div class="sub-h">The code</div>
    <div class="grid g2">
      <div class="card"><h3>Structure</h3><pre class="tree"><b>nullius/</b>
├── <b>core/</b>            <i>no model ever runs here</i>
│   ├── ingest.py       <i>format, encoding, header sniffing</i>
│   ├── profile.py      <i>statistics + semantic patterns</i>
│   ├── ops.py          <i>the operation whitelist</i>
│   ├── executor.py     <i>applies a recipe, writes the audit log</i>
│   └── quality.py      <i>the five-dimension scorecard</i>
├── <b>agents/</b>
│   ├── client.py       <i>egress guard + injection containment</i>
│   └── pipeline.py     <i>semantic · detector · planner · critic</i>
├── <b>analysis/</b>
│   ├── relations.py    <i>every pair tested, then FDR-corrected</i>
│   ├── paradox.py      <i>sign reversal inside subgroups</i>
│   └── leakage.py      <i>target leakage, ID columns, split risk</i>
├── orchestrator.py <i>analyze() then execute()</i>
├── server.py       <i>FastAPI</i>
└── <b>web/</b>            <i>this page — vanilla JS, hand-drawn SVG</i></pre></div>
      <div class="card"><h3>Running it without the browser</h3>
        <p class="cap" style="margin-top:0">The web app is one entry point. The same pipeline runs
        headless, which is how you would put it in a scheduled job:</p>
        <pre class="tree" style="margin-top:var(--sp3)"><i># clean a file and write a recipe</i>
python -m nullius.cli clean data.csv --target revenue

<i># replay that recipe on next month's file</i>
python -m nullius.cli replay new.csv out/data.recipe.json

<i># optional: real model reasoning instead of rules</i>
export HF_TOKEN=hf_xxx</pre>
        <p class="cap">Without a token the agents fall back to their rule layer, which is what
        produced everything on this page. Setting one switches the semantic typer, detector,
        planner and critic to a real model; the deterministic stages never change.</p></div>
    </div>`;
}

/* ═════════════════════════════════ shell ═════════════════════════════════ */

const REDUCED = matchMedia('(prefers-reduced-motion:reduce)').matches;
let spy = null, reveal = null;

/* One continuous page. Clicking the sidebar scrolls to a section instead of
   swapping the view, so the reader never loses their place and never has to
   re-scroll ground they already covered. */
function activeViews() { return VISION ? VISION_VIEWS : VIEWS; }

function renderNav() {
  $('#nav').innerHTML = Object.entries(activeViews()).map(([k, v]) =>
    (v.sep ? `<div class="sep">${v.sep}</div>` : '') +
    `<button data-v="${k}" aria-current="${k === VIEW}">${icon(k)}
      <span class="lbl">${v.label}</span>
      ${v.count ? `<span class="n${v.alert && v.count() ? ' n-hot' : ''}">${v.count()}</span>` : ''}
    </button>`).join('');
  $$('#nav button').forEach(b => b.onclick = () => go(b.dataset.v));
}

function markNav(k) {
  VIEW = k;
  $$('#nav button').forEach(b => b.setAttribute('aria-current', b.dataset.v === k));
}

function go(k) {
  const el = document.getElementById('sec-' + k);
  if (!el) return;
  markNav(k);
  el.scrollIntoView({ behavior: REDUCED ? 'auto' : 'smooth', block: 'start' });
}

function renderMain(keepScroll) {
  const y = keepScroll ? window.scrollY : 0;
  $('#main').innerHTML = Object.entries(activeViews()).map(([k, v], i) =>
    `<section class="block" id="sec-${k}">` +
    `<div class="sec-no">[${String(i + 1).padStart(2, '0')}]</div>` +
    `${v.render()}</section>`).join('');
  wire();
  observe();
  animateIn();
  if (!VISION && D) { wireAI(); loadSummary(); }
  window.scrollTo({ top: y, behavior: 'auto' });
}

/* Scroll-spy for the sidebar, plus a one-shot reveal per section. */
function observe() {
  if (spy) spy.disconnect();
  if (reveal) reveal.disconnect();
  const secs = $$('#main .block');

  spy = new IntersectionObserver(entries => {
    const seen = entries.filter(e => e.isIntersecting)
      .sort((a, b) => a.boundingClientRect.top - b.boundingClientRect.top);
    if (seen.length) markNav(seen[0].target.id.replace('sec-', ''));
  }, { rootMargin: '-64px 0px -62% 0px', threshold: 0 });

  // Purely additive: a section that scrolls into view plays its entrance once.
  // If this never fires the section is simply already visible.
  reveal = new IntersectionObserver(entries => {
    entries.forEach(e => {
      if (e.isIntersecting) { e.target.classList.add('in'); reveal.unobserve(e.target); }
    });
  }, { rootMargin: '0px 0px -8% 0px', threshold: 0.02 });

  secs.forEach((s, i) => {
    spy.observe(s);
    if (s.getBoundingClientRect().top < innerHeight) {
      s.style.animationDelay = (i * 0.06) + 's';   // stagger what is already on screen
      s.classList.add('in');
    } else {
      reveal.observe(s);
    }
  });

  // The observer is the nice path, never the only one: a scroll listener catches
  // anything it misses, and a timer guarantees every section is eventually
  // marked. The entrance is additive, so a missed mark costs motion, not content.
  const mark = () => secs.forEach(s => {
    if (s.getBoundingClientRect().top < innerHeight * 0.92) s.classList.add('in');
  });
  addEventListener('scroll', mark, { passive: true });
  setTimeout(() => secs.forEach(s => s.classList.add('in')), 6000);
}

/* The dial sweeps to its value; KPI figures count up. */
function animateIn() {
  if (REDUCED) return;
  // The dial's attribute already holds its true value. The sweep runs through
  // the Web Animations API with the default 'none' fill, so the element never
  // stops rendering the real arc - if the animation never ticks, the chart is
  // simply correct and static instead of blank.
  $$('.dial').forEach(c => {
    if (!c.animate) return;
    c.animate(
      [{ strokeDasharray: c.dataset.from }, { strokeDasharray: c.getAttribute('stroke-dasharray') }],
      { duration: 950, easing: 'cubic-bezier(.2,.8,.2,1)' });
  });
  $$('.kpi .v').forEach(el => {
    const raw = String(el.dataset.to);
    const target = parseFloat(raw.replace(/,/g, ''));
    if (!isFinite(target)) return;
    const decimals = (raw.split('.')[1] || '').length;
    const t0 = performance.now(), dur = 700;
    const step = now => {
      const p = Math.min(1, (now - t0) / dur);
      const eased = 1 - Math.pow(1 - p, 3);
      el.textContent = (target * eased).toLocaleString('en-US',
        { minimumFractionDigits: decimals, maximumFractionDigits: decimals });
      if (p < 1) requestAnimationFrame(step); else el.textContent = raw;
    };
    requestAnimationFrame(step);
    setTimeout(() => { el.textContent = raw; }, dur + 250);
  });
}

function wire() {
  $$('.fix .seg button').forEach(b =>
    b.onclick = () => setChoice(b.closest('.fix'), b.dataset.act === 'yes'));
  const all = v => { $$('.fix').forEach(c => setChoice(c, v)); };
  if ($('#all-yes')) $('#all-yes').onclick = () => all(true);
  if ($('#all-no')) $('#all-no').onclick = () => all(false);
  $$('#dtabs button').forEach(b => b.onclick = () => {
    $$('#dtabs button').forEach(x => x.setAttribute('aria-selected', x === b));
    $('#dpane-after').hidden = b.dataset.t !== 'after';
    $('#dpane-before').hidden = b.dataset.t !== 'before';
  });
  if ($('#to-table')) $('#to-table').onclick = regionsToTable;
}

function setChoice(card, yes) {
  APPROVALS[card.dataset.key] = yes;
  card.classList.toggle('on', yes);
  card.classList.toggle('off', !yes);
  $$('.seg button', card).forEach(x =>
    x.setAttribute('aria-pressed', (x.dataset.act === 'yes') === yes));
  syncApplyBar();
}

function syncApplyBar() {
  const n = Object.keys(APPROVALS).length;
  $('#applybar').hidden = !n;
  if (!n) return;
  const yes = Object.values(APPROVALS).filter(Boolean).length;
  $('#apply-text').innerHTML = `<b style="color:var(--ink)">${n}</b> decision${n === 1 ? '' : 's'}
    pending — ${yes} to apply, ${n - yes} to skip.`;
}

function renderApp(keepScroll) {
  $('#landing').hidden = true; $('#running').hidden = true; $('#app').hidden = false;
  if (!REDUCED && 'IntersectionObserver' in window)
    document.documentElement.classList.add('js-anim');
  const m = D.meta;
  $('#tb-file').textContent = m.source;
  $('#tb-meta').textContent =
    `${fmt(m.rows_before)} rows × ${m.cols_before} cols · ${m.elapsed}s · ${m.backend}`;
  const g = D.quality.grade;
  $('#tb-grade').innerHTML = `<b class="${g === 'C' || g === 'D' ? 'c' : g === 'F' ? 'f' : ''}">${g}</b>
    <span>quality ${D.quality.after.overall.toFixed(1)}</span>`;
  renderNav(); renderMain(keepScroll); syncApplyBar();
}

/* ══════════════════════════════════ theme ══════════════════════════════════ */

const SUN = 'M12 4V2m0 20v-2m8-8h2M2 12h2m13.7-5.7 1.4-1.4M4.9 19.1l1.4-1.4m11.4 0 1.4 1.4M4.9 4.9l1.4 1.4M16 12a4 4 0 1 1-8 0 4 4 0 0 1 8 0Z';
const MOON = 'M20 14.5A8.5 8.5 0 0 1 9.5 4a8.5 8.5 0 1 0 10.5 10.5Z';

function paintTheme() {
  let t; try { t = localStorage.getItem('dm-theme'); } catch (e) { }
  const dark = t === 'dark' || (!t && matchMedia('(prefers-color-scheme:dark)').matches);
  $('#theme').innerHTML = `<svg class="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor"
    stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">
    <path d="${dark ? SUN : MOON}"/></svg>`;
}
$('#theme').onclick = () => {
  const now = document.documentElement.dataset.theme
    || (matchMedia('(prefers-color-scheme:dark)').matches ? 'dark' : 'light');
  const next = now === 'dark' ? 'light' : 'dark';
  document.documentElement.dataset.theme = next;
  try { localStorage.setItem('dm-theme', next); } catch (e) { }
  paintTheme();
};
paintTheme();

/* ═════════════════════════════ AI section ═════════════════════════════ */

let SUMMARY = null, QA = [];

function vAI() {
  const live = AI?.active?.live;
  const s = SUMMARY;
  const badge = s
    ? `<span class="ai-src ${s.source === 'model' ? 'model' : 'rules'}">${
        s.source === 'model' ? 'written by ' + esc(s.model || 'model') : 'written by the rule engine'}</span>`
    : '';

  const body = s ? `
    <p class="ai-quote">${esc(s.headline)}</p>
    ${(s.paragraphs || []).map(p => `<p class="explain" style="max-width:70ch">${esc(p)}</p>`).join('')}
    <div class="grid g2" style="margin-top:var(--sp4)">
      ${(s.watch_outs || []).length ? `<div class="card"><h3>Watch out for</h3>
        <ul style="margin:0;padding-left:17px;font-size:13px;color:var(--ink-subtle);line-height:1.65">
        ${s.watch_outs.map(w => `<li>${esc(w)}</li>`).join('')}</ul></div>` : ''}
      ${(s.next_analyses || []).length ? `<div class="card"><h3>Worth asking next</h3>
        <div class="chips" style="margin:0">${s.next_analyses.map(n =>
          `<button data-ask="${esc(n.question)}" title="${esc(n.why || '')}">${esc(n.question)}</button>`).join('')}
        </div></div>` : ''}
    </div>`
    : `<div class="card"><span class="dots"><i></i><i></i><i></i></span>
        <span class="muted" style="margin-left:8px">Writing the brief…</span></div>`;

  const suggestions = suggestQuestions();

  return `<div class="eyebrow">AI layer</div>
    <div class="h"><h2>Executive brief</h2>${badge}
      <button class="btn quiet" id="ai-refresh">Rewrite</button></div>
    <p class="explain">A written read of this dataset. ${live
      ? `Produced by <b style="color:var(--ink)">${esc(AI.active.label)}</b> from column statistics
         only — the model never receives your rows.`
      : `No model is connected, so this is assembled from the deterministic findings. Connect one
         from the pill in the top bar to get a written analysis and Ask&nbsp;your&nbsp;data.`}</p>
    ${body}

    <div class="sub-h" style="margin-top:var(--sp6)">Ask your data</div>
    <p class="explain">Questions are answered from the profile and the statistics on this page.
    The model cannot read individual rows and is instructed to say so rather than guess.</p>
    <form class="asker" id="ask-form">
      <input id="ask-q" placeholder="e.g. which column is least trustworthy, and why?"
        autocomplete="off">
      <button class="btn" type="submit">Ask</button>
    </form>
    <div class="chips">${suggestions.map(q =>
      `<button data-ask="${esc(q)}">${esc(q)}</button>`).join('')}</div>
    <div id="qa-list">${QA.map(renderQA).join('')}</div>`;
}

function suggestQuestions() {
  const out = [];
  if (D.paradoxes.length) {
    const p = D.paradoxes[0];
    out.push(`Should I trust the ${p.x}–${p.y} relationship?`);
  }
  if (D.leakage.length) out.push('What do I do about the leakage you found?');
  const worst = [...D.columns].sort((a, b) => b.missing_rate - a.missing_rate)[0];
  if (worst?.missing_rate > 0.1) out.push(`Can I still use ${worst.name}?`);
  out.push('Which columns are safe to model on?');
  out.push('What is the single biggest risk in this data?');
  return out.slice(0, 5);
}

function renderQA(x) {
  if (x.pending) return `<div class="qa"><div class="q">${esc(x.question)}</div>
    <div class="a"><span class="dots"><i></i><i></i><i></i></span></div></div>`;
  const conf = x.confidence === 'high' ? 'ok' : x.confidence === 'medium' ? 'warn' : '';
  return `<div class="qa"><div class="q">${esc(x.question)}</div>
    <div class="a">${esc(x.answer)}</div>
    ${(x.evidence || []).length ? `<ul>${x.evidence.map(e => `<li>${esc(e)}</li>`).join('')}</ul>` : ''}
    <div style="margin-top:9px;display:flex;gap:6px;flex-wrap:wrap;align-items:center">
      ${x.needsModel ? '<button class="btn sm" data-connect>Connect a model</button>' : ''}
      <span class="chip ${conf}">confidence ${esc(x.confidence || 'low')}</span>
      <span class="chip ${x.source === 'model' ? 'ok' : 'warn'}">${
        x.source === 'model' ? esc(x.model || 'model') : 'no model'}</span></div></div>`;
}

async function loadSummary(force) {
  if (SUMMARY && !force) return;
  try {
    SUMMARY = await post('/api/ai/summary', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ sid: D.sid })
    });
  } catch (e) { SUMMARY = { headline: 'Could not produce a brief.', paragraphs: [e.message], source: 'rules' }; }
  const host = document.getElementById('sec-ai');
  if (host) {
    // The brief re-renders its own section once the summary lands. Rewriting
    // innerHTML wholesale dropped the [0N] marker the shell had injected, so
    // this section alone lost its number. Carry it across.
    const no = host.querySelector('.sec-no');
    host.innerHTML = (no ? no.outerHTML : '') + vAI();
    wireAI();
  }
}

function wireAI() {
  const form = $('#ask-form');
  if (form) form.onsubmit = e => { e.preventDefault(); askQuestion($('#ask-q').value.trim()); };
  $$('[data-ask]').forEach(b => b.onclick = () => askQuestion(b.dataset.ask));
  if ($('#ai-refresh')) $('#ai-refresh').onclick = () => { SUMMARY = null; loadSummary(true); };
  $$('[data-connect]').forEach(b => b.onclick = () => openAiModal());
}

async function askQuestion(q) {
  if (!q) return;
  // Without a model the field still takes the question and answers it honestly,
  // rather than sitting disabled and reading as broken.
  if (!AI || !AI.active || !AI.active.live) {
    QA.unshift({
      question: q, source: 'unavailable', confidence: 'low', needsModel: true, evidence: [],
      answer: 'No model is connected, so this question cannot be answered. Everything else '
        + 'on this page - the cleaning, the statistics, the paradox and leakage checks - is '
        + 'computed by deterministic code and needs no model at all. Connect Ollama locally, '
        + 'or paste a free Hugging Face token, to enable this.',
    });
    if ($('#qa-list')) $('#qa-list').innerHTML = QA.map(renderQA).join('');
    if ($('#ask-q')) $('#ask-q').value = '';
    wireAI();
    return;
  }
  QA.unshift({ question: q, pending: true });
  const host = $('#qa-list');
  if (host) host.innerHTML = QA.map(renderQA).join('');
  try {
    const r = await post('/api/ai/ask', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ sid: D.sid, question: q })
    });
    QA[0] = r;
  } catch (e) {
    QA[0] = { question: q, answer: e.message, source: 'unavailable', confidence: 'low' };
  }
  if ($('#qa-list')) $('#qa-list').innerHTML = QA.map(renderQA).join('');
  if ($('#ask-q')) $('#ask-q').value = '';
}

/* ═════════════════════════════ vision views ═════════════════════════════ */

function areaChart(series) {
  const W = 720, H = 190, L = 46, B = 34, T = 12, R = 12;
  const { time, coverage, regions } = series;
  if (!time.length) return '';
  const maxC = Math.max(...coverage, 1), maxR = Math.max(...regions, 1);
  const sx = i => L + (i / Math.max(1, time.length - 1)) * (W - L - R);
  const sy = v => H - B - (v / maxC) * (H - B - T);
  const path = coverage.map((v, i) => `${i ? 'L' : 'M'}${sx(i).toFixed(1)} ${sy(v).toFixed(1)}`).join('');
  const area = path + `L${sx(time.length - 1).toFixed(1)} ${H - B}L${L} ${H - B}Z`;
  let g = '';
  for (let i = 0; i <= 3; i++) {
    const y = T + i * (H - B - T) / 3;
    g += `<line x1="${L}" y1="${y}" x2="${W - R}" y2="${y}" stroke="var(--hair)"/>
      <text x="${L - 8}" y="${y + 3.5}" text-anchor="end" font-size="10" fill="var(--ink-tertiary)"
        font-family="JetBrains Mono">${(maxC - maxC * i / 3).toFixed(0)}%</text>`;
  }
  const dots = regions.map((n, i) =>
    `<circle cx="${sx(i).toFixed(1)}" cy="${(H - B - (n / maxR) * (H - B - T)).toFixed(1)}" r="3"
      fill="var(--warn)"><title>${n} regions at ${time[i]}s</title></circle>`).join('');
  return `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Coverage and region count over time">
    ${g}<path d="${area}" fill="var(--accent)" opacity=".14"/>
    <path d="${path}" fill="none" stroke="var(--accent)" stroke-width="2.2" stroke-linejoin="round"/>
    ${dots}
    <text x="${(W + L) / 2}" y="${H - 6}" text-anchor="middle" font-size="11"
      fill="var(--ink-subtle)">seconds</text></svg>
    <div class="legend"><span><i class="dot" style="background:var(--accent)"></i>coverage %</span>
      <span><i class="dot" style="background:var(--warn)"></i>regions detected</span></div>`;
}

function regionTable(regions) {
  return `<div class="scroll"><table><thead><tr><th>Region</th><th>Share</th><th>Pixels</th>
    <th>Colour</th><th>Box</th><th>Solidity</th>${regions.some(r => r.confidence != null)
      ? '<th>Conf.</th>' : ''}</tr></thead><tbody>` +
    regions.map(r => `<tr>
      <td style="color:var(--ink)">${esc(r.label)}</td>
      <td style="min-width:130px"><div style="display:flex;gap:8px;align-items:center">
        <b class="num" style="color:var(--ink);width:46px">${r.area_pct}%</b>
        <div class="bar" style="flex:1"><i style="width:${Math.min(100, r.area_pct)}%"></i></div></div></td>
      <td class="num">${fmt(r.area_px)}</td>
      <td><span class="swatch" style="background:${r.hex}"></span>
        <code style="margin-left:6px">${r.hex}</code></td>
      <td class="mono" style="font-size:11px">${r.bbox.join(' · ')}</td>
      <td class="num">${r.solidity}</td>
      ${r.confidence != null ? `<td class="num">${r.confidence}</td>` : ''}</tr>`).join('') +
    '</tbody></table></div>';
}

function vSeg() {
  const V = VISION;
  const isVideo = V.kind === 'video';
  const kpis = (isVideo
    ? [['Duration', V.duration_s + 's', `${V.total_frames} frames at ${V.fps} fps`],
       ['Frames sampled', V.sampled, 'segmented independently'],
       ['Mean regions', V.stability.mean_regions, `± ${V.stability.std_regions} across frames`],
       ['Mean coverage', V.stability.mean_coverage + '%', `largest jump ${V.stability.max_change}%`]]
    : [['Regions', V.n_regions, 'distinct areas found'],
       ['Coverage', V.coverage_pct + '%', 'of the frame assigned'],
       ['Resolution', `${V.width}×${V.height}`, 'analysis size'],
       ['Time', V.elapsed_s + 's', 'on this machine, offline']]
  ).map(([l, v, d]) => `<div class="kpi"><div class="l">${l}</div>
    <div class="v" data-to="${v}">${v}</div><div class="d">${d}</div></div>`).join('');

  const imgs = isVideo ? '' : `<div class="seg-wrap" style="margin-bottom:var(--sp5)">
      <div class="seg-img"><span class="tag">original</span><img src="${V.original}" alt="original"></div>
      <div class="seg-img"><span class="tag">segmentation</span><img src="${V.overlay}" alt="segmentation overlay"></div>
    </div>`;

  const strip = isVideo ? `<div class="card" style="margin-bottom:var(--sp5)">
      <h3>Sampled frames</h3><div class="strip">${V.frames.map(f =>
        `<figure><img src="${f.overlay}" alt="frame ${f.index}">
          <figcaption>${f.time_s}s · ${f.n_regions} regions · ${f.coverage_pct}%</figcaption></figure>`).join('')}
      </div></div>` : '';

  const series = isVideo ? `<div class="card" style="margin-bottom:var(--sp5)">
      <h3>Segmentation over time</h3>${areaChart(V.series)}
      <p class="cap">A stable clip holds a flat coverage line. Spikes are cuts, camera moves, or
      something entering the frame — each is worth looking at in the strip above.</p></div>` : '';

  const regions = isVideo
    ? (V.frames[0]?.regions || []) : V.regions;

  return `<div class="eyebrow">${esc(V.engine)} engine</div>
    <div class="h"><h2>Segmentation</h2></div>
    <p class="explain">${esc(V.source || 'This media')} was segmented on this machine — no upload
    to any service, no model download. ${isVideo
      ? 'Each sampled frame was segmented independently, then tracked over time.'
      : 'Each region below is a contiguous area of similar colour, with its own geometry and statistics.'}</p>
    <div class="grid g4" style="margin-bottom:var(--sp5)">${kpis}</div>
    ${imgs}${strip}${series}
    <div class="sub-h">Regions${isVideo ? ' in the first sampled frame' : ''}</div>
    ${regions.length ? regionTable(regions) : '<div class="card empty">No regions found.</div>'}
    ${isVideo && Object.keys(V.label_counts).length ? `<div class="sub-h"
      style="margin-top:var(--sp5)">Labels seen across frames</div>
      <div class="card">${hbars(Object.entries(V.label_counts).map(([k, v]) =>
        ({ label: k, value: v, text: v })))}</div>` : ''}`;
}

function vSegNext() {
  return `<div class="h"><h2>Analyse the regions as data</h2></div>
    <p class="explain">Segmentation produces a table: one row per region, with area, position,
    geometry and colour. Pushing it through the tabular pipeline gives you the same treatment as
    any spreadsheet — quality scoring, outlier detection, FDR-corrected relationships between
    size, shape and position, and Simpson's paradox checks across frames.</p>
    <div class="card">
      <button class="btn" id="to-table">Run the full pipeline on these regions</button>
      <p class="cap">Useful for asking whether region size varies with position, whether a video is
      stable, or which frames are outliers.</p></div>`;
}

const VISION_VIEWS = {
  overview: { label: 'Segmentation', render: vSeg, sep: 'Media' },
  data: { label: 'Analyse as data', render: vSegNext, sep: 'Next' },
  guide: { label: 'How it works', render: vGuide, sep: 'Reference' },
};

function renderVisionApp() {
  $('#landing').hidden = true; $('#running').hidden = true; $('#app').hidden = false;
  $('#applybar').hidden = true;
  if (!REDUCED && 'IntersectionObserver' in window)
    document.documentElement.classList.add('js-anim');
  $('#tb-file').textContent = VISION.source || 'media';
  $('#tb-meta').textContent = VISION.kind === 'video'
    ? `${VISION.sampled} frames sampled · ${VISION.engine} · ${VISION.elapsed_s}s`
    : `${VISION.width}×${VISION.height} · ${VISION.engine} · ${VISION.elapsed_s}s`;
  $('#tb-grade').innerHTML = `<b class="">${VISION.kind === 'video' ? 'V' : 'I'}</b>
    <span>${VISION.kind === 'video' ? VISION.sampled + ' frames' : VISION.n_regions + ' regions'}</span>`;
  VIEW = 'overview';
  renderNav(); renderMain();
}

async function regionsToTable() {
  startRun('regions.csv');
  try {
    D = await post('/api/vision/to-table', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ sid: VISION.sid })
    });
    VISION = null; afterLoad();
  } catch (e) { finishRun(); $('#running').hidden = true; $('#app').hidden = false; toast(e.message, 5000); }
}


/* ══════════════════════════════════ flow ══════════════════════════════════ */

const STAGES = [
  ['ingest', 'Ingestor', 'sniffing encoding, delimiter and header row'],
  ['profile', 'Profiler', 'distributions, missingness, candidate keys — no model involved'],
  ['semantic', 'Semantic typer', 'what each column means in the real world'],
  ['detect', 'Issue detector', 'defects with evidence and severity'],
  ['plan', 'Planner', 'fixes drawn only from the operation whitelist'],
  ['critic', 'Critic', 'adversarial review — blocks anything that destroys data'],
  ['analyse', 'Analyst', 'relationships, paradoxes, leakage'],
];
const MEDIA_STAGES = [
  ['ingest', 'Decoder', 'reading pixels, sampling frames'],
  ['profile', 'Superpixels', 'over-segmenting into perceptually uniform patches'],
  ['semantic', 'Region merge', 'joining neighbours with similar colour in Lab space'],
  ['detect', 'Region stats', 'area, solidity, eccentricity, mean colour'],
  ['analyse', 'Overlay', 'compositing masks and boundaries'],
];
let stageTimer = null;

function startRun(name, stages = STAGES) {
  $('#landing').hidden = true; $('#app').hidden = true; $('#running').hidden = false;
  $('#run-file').textContent = name;
  $('#agents').innerHTML = stages.map(([k, t, s]) =>
    `<li data-a="${k}"><b>${t}</b><span>${s}</span></li>`).join('');
  let i = 0;
  const tick = () => {
    if (i > 0) $(`#agents li[data-a="${stages[i - 1][0]}"]`).className = 'done';
    if (i < stages.length) {
      $(`#agents li[data-a="${stages[i][0]}"]`).className = 'on';
      $('#run-prog').style.width = ((i + 1) / stages.length * 92).toFixed(0) + '%';
      i++;
      stageTimer = setTimeout(tick, 400);
    }
  };
  tick();
}
function finishRun() { clearTimeout(stageTimer); $('#run-prog').style.width = '100%'; }

function toast(msg, ms = 3000) {
  const t = $('#toast'); t.textContent = msg; t.hidden = false;
  clearTimeout(t._t); t._t = setTimeout(() => t.hidden = true, ms);
}

async function post(url, opts) {
  const res = await fetch(url, opts);
  if (!res.ok) {
    let d = 'Request failed';
    try { d = (await res.json()).detail || d; } catch (e) { }
    throw new Error(d);
  }
  return res.json();
}

function failRun(e) {
  finishRun(); $('#running').hidden = true; $('#landing').hidden = false;
  toast(e.message, 5500);
}

async function analyseFile(file) {
  startRun(file.name);
  const fd = new FormData();
  fd.append('file', file);
  fd.append('target', $('#target').value.trim());
  try {
    D = await post('/api/analyze', { method: 'POST', body: fd });
    afterLoad();
  } catch (e) { failRun(e); }
}

function afterLoad() {
  APPROVALS = {}; VIEW = 'overview'; VISION = null;
  finishRun(); renderApp(); paintAiPill();
}

async function applyChanges() {
  $('#apply-go').disabled = true;
  try {
    const prev = D.quality.after.overall;
    D = await post('/api/apply', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ sid: D.sid, approvals: APPROVALS })
    });
    APPROVALS = {}; renderApp(true);
    const now = D.quality.after.overall;
    toast(now === prev ? 'Applied — quality unchanged at ' + now.toFixed(1)
      : `Applied — quality ${prev.toFixed(1)} → ${now.toFixed(1)}`);
  } catch (e) { toast(e.message, 5500); }
  $('#apply-go').disabled = false;
}

/* ════════════════════════════ landing: modes ════════════════════════════ */

$$('#modes button').forEach(b => b.onclick = () => {
  $$('#modes button').forEach(x => x.setAttribute('aria-selected', x === b));
  $$('[data-pane]').forEach(p => p.hidden = p.dataset.pane !== b.dataset.m);
  const shown = $(`[data-pane="${b.dataset.m}"]`);
  if (shown) { shown.style.animation = 'none'; void shown.offsetWidth; shown.style.animation = ''; }
  if (b.dataset.m === 'connect') loadConnectors();
  if (b.dataset.m === 'media') loadEngines();
});

/* file mode */
const drop = $('#drop'), input = $('#file');
function wireDrop(zone, field, handler) {
  zone.onclick = () => field.click();
  zone.onkeydown = e => {
    if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); field.click(); }
  };
  field.onchange = () => field.files[0] && handler(field.files[0]);
  ['dragenter', 'dragover'].forEach(ev =>
    zone.addEventListener(ev, e => { e.preventDefault(); zone.classList.add('over'); }));
  ['dragleave', 'drop'].forEach(ev =>
    zone.addEventListener(ev, e => { e.preventDefault(); zone.classList.remove('over'); }));
  zone.addEventListener('drop', e => { const f = e.dataTransfer.files[0]; if (f) handler(f); });
}
wireDrop(drop, input, analyseFile);

/* Top-bar links scroll the visitor to the relevant section rather than opening a
   dialog on top of a page they have not read yet. */
const jump = sel => () => {
  const el = $(sel);
  if (el) el.scrollIntoView({ behavior: REDUCED ? 'auto' : 'smooth', block: 'start' });
};
[['#nav-how', '#sec-how'], ['#nav-model', '#sec-model'], ['#nav-start', '#start']]
  .forEach(([btn, target]) => { if ($(btn)) $(btn).onclick = jump(target); });
if ($('#hero-start')) $('#hero-start').onclick = jump('#start');
if ($('#l-connect')) $('#l-connect').onclick = () => openAiModal();
if ($('#hero-sample')) $('#hero-sample').onclick = () => $('#try-sample').click();

$('#try-sample').onclick = async () => {
  startRun('messy_sales.csv');
  try { D = await post('/api/sample', { method: 'POST' }); afterLoad(); }
  catch (e) { failRun(e); }
};

/* ════════════════════════════ media mode ════════════════════════════ */

let VISION = null;

async function loadEngines() {
  const sel = $('#vengine');
  if (sel.dataset.loaded) return;
  try {
    const { engines } = await post('/api/vision/engines', { method: 'GET' });
    sel.innerHTML = engines.map(e =>
      `<option value="${e.id}" ${e.available ? '' : 'disabled'}>${esc(e.label)}${e.available ? '' : ' — not installed'}</option>`).join('');
    sel.dataset.loaded = '1';
  } catch (e) { sel.innerHTML = '<option value="classical">Colour-region segmentation</option>'; }
}

async function analyseMedia(file) {
  startRun(file.name, MEDIA_STAGES);
  const fd = new FormData();
  fd.append('file', file);
  fd.append('engine', $('#vengine').value || 'classical');
  fd.append('max_frames', $('#vframes').value || 10);
  try {
    VISION = await post('/api/vision', { method: 'POST', body: fd });
    D = null; finishRun(); renderVisionApp();
  } catch (e) { failRun(e); }
}
wireDrop($('#mdrop'), $('#mfile'), analyseMedia);

/* ════════════════════════════ connectors ════════════════════════════ */

let CONNECTORS = [];
async function loadConnectors() {
  const host = $('#conn-grid');
  if (CONNECTORS.length) return;
  try {
    const r = await post('/api/connectors', { method: 'GET' });
    CONNECTORS = r.connectors;
  } catch (e) { host.innerHTML = '<div class="empty">Could not load connectors.</div>'; return; }
  host.innerHTML = CONNECTORS.map(c =>
    `<button class="conn-card" data-c="${c.id}" ${c.available ? '' : 'disabled'}>
      <b>${esc(c.label)}</b><span>${esc(c.detail)}${c.available ? '' : ' · ' + esc(c.reason)}</span>
    </button>`).join('');
  $$('.conn-card').forEach(b => b.onclick = () => openConnector(b.dataset.c));
}

function openConnector(id) {
  const c = CONNECTORS.find(x => x.id === id);
  if (!c) return;
  openModal(c.label, `<p class="cap" style="margin:0 0 var(--sp4)">${esc(c.detail)}</p>
    <form id="conn-form">${c.fields.map(f => `<label class="field">
        <span>${esc(f.label)}${f.required ? '' : ' <em style="color:var(--ink-tertiary)">optional</em>'}</span>
        <input name="${f.name}" type="${f.type === 'password' ? 'password' : 'text'}"
          placeholder="${esc(f.placeholder)}" ${f.required ? 'required' : ''}></label>`).join('')}
      <button class="btn" type="submit" style="width:100%;justify-content:center;margin-top:8px">
        Load this source</button></form>`);
  $('#conn-form').onsubmit = async ev => {
    ev.preventDefault();
    const params = Object.fromEntries(new FormData(ev.target).entries());
    closeModal();
    startRun(c.label);
    try {
      D = await post('/api/connect', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ kind: id, params })
      });
      afterLoad();
    } catch (e) { failRun(e); }
  };
}

/* ════════════════════════════ modal ════════════════════════════ */

function openModal(title, html) {
  $('#modal-title').textContent = title;
  $('#modal-body').innerHTML = html;
  $('#scrim').hidden = false;
}
function closeModal() { $('#scrim').hidden = true; }
$('#modal-close').onclick = closeModal;
$('#scrim').addEventListener('click', e => { if (e.target === $('#scrim')) closeModal(); });
addEventListener('keydown', e => { if (e.key === 'Escape') closeModal(); });

/* ════════════════════════════ model status ════════════════════════════ */

let AI = null;

async function paintAiPill() {
  try { AI = await post('/api/ai/status', { method: 'GET' }); }
  catch (e) { return; }
  const a = AI.active;
  const pill = $('#aipill');
  if (pill) {
    pill.className = 'aipill' + (a.live ? ' live' : '');
    pill.innerHTML = `<span class="led"></span>${esc(a.live ? a.label : 'No model')}`;
    pill.title = a.live ? `${a.label} · ${a.model}` : a.detail;
  }
  // the landing carries the same status, next to the question it answers
  const state = $('#l-ai-state');
  if (state) {
    state.className = 'connect-state' + (a.live ? ' live' : '');
    state.innerHTML = `<i class="led"></i>${esc(a.live
      ? a.label + (a.model ? ' · ' + a.model : '') : 'No model connected')}`;
  }
}

$('#aipill').onclick = () => openAiModal();

function openAiModal() {
  const opts = (AI?.options || []);
  const ol = opts.find(o => o.kind === 'ollama') || {};
  const hf = opts.find(o => o.kind === 'huggingface') || {};
  openModal('Connect a model', `
    <p class="cap" style="margin:0 0 var(--sp4)">Cleaning, statistics, paradox and leakage
    detection are deterministic and never need a model. A model adds semantic column typing,
    written summaries and Ask&nbsp;your&nbsp;data. Both options below are free and need no
    payment card.</p>

    <div class="opt" data-on="${!!ol.live}">
      <div><b>Ollama — local${ol.live ? ' · connected' : ''}</b>
      <small>${ol.live ? esc(ol.model || '') + ' · nothing leaves this machine'
      : 'Install from ollama.com, then run: <code>ollama pull qwen2.5:7b</code>. Detected automatically.'}</small></div>
    </div>

    <form id="ai-form">
      <label class="field"><span>Hugging Face token${hf.live ? ' — configured' : ''}</span>
        <input name="api_key" type="password" placeholder="hf_…" autocomplete="off"></label>
      <p class="cap" style="margin:-4px 0 var(--sp4)">Free, email-only signup at
        huggingface.co → Settings → Access Tokens. No card.</p>
      <button class="btn" type="submit" style="width:100%;justify-content:center">Save and test</button>
    </form>
    <button class="btn quiet" id="ai-clear" style="width:100%;justify-content:center;margin-top:8px">
      Use the rule engine only</button>`);

  $('#ai-form').onsubmit = async ev => {
    ev.preventDefault();
    const key = new FormData(ev.target).get('api_key');
    const btn = ev.target.querySelector('button');
    btn.disabled = true; btn.textContent = 'Testing…';
    try {
      AI = await post('/api/ai/configure', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ kind: key ? 'huggingface' : 'auto', api_key: key })
      });
      await paintAiPill();
      closeModal();
      toast(AI.active.live ? `Connected: ${AI.active.label}` : AI.active.detail, 4500);
      if (D) renderMain(true);
    } catch (e) { toast(e.message, 5000); btn.disabled = false; btn.textContent = 'Save and test'; }
  };
  $('#ai-clear').onclick = async () => {
    AI = await post('/api/ai/configure', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ kind: 'heuristic' })
    });
    await paintAiPill(); closeModal(); if (D) renderMain(true);
  };
}

/* ════════════════════════════ top bar ════════════════════════════ */

$('#apply-go').onclick = applyChanges;
$('#apply-reset').onclick = () => { APPROVALS = {}; renderMain(true); syncApplyBar(); };
$('#dl-clean').onclick = () => D && (location.href = `/api/download/${D.sid}/clean`);
$('#dl-recipe').onclick = () => D && (location.href = `/api/download/${D.sid}/recipe`);
$('#new-file').onclick = () => {
  D = null; VISION = null; APPROVALS = {};
  $('#app').hidden = true; $('#applybar').hidden = true; $('#landing').hidden = false;
  input.value = '';
};

/* 1-9 jumps between sections */
addEventListener('keydown', e => {
  if ($('#app').hidden || e.metaKey || e.ctrlKey || e.altKey) return;
  if (/^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement?.tagName)) return;
  const i = parseInt(e.key, 10);
  const keys = Object.keys(activeViews());
  if (i >= 1 && i <= keys.length) { e.preventDefault(); go(keys[i - 1]); }
});

/* Safety net: if the hero entrance never runs, drop the class so nothing can be
   left mid-animation and invisible. */
setTimeout(() => $$('.rise').forEach(el => el.classList.remove('rise')), 1600);
paintAiPill();
