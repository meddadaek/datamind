/* DataMind front end — vanilla, no build step, no CDN. */
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = s => String(s ?? '').replace(/[&<>"']/g, m =>
  ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[m]));
const fmt = n => (n ?? 0).toLocaleString();
const pct = n => (n * 100).toFixed(1) + '%';

/* categorical palette — legible on both light and dark grounds */
const PAL = ['#0d9488', '#c2410c', '#4f46e5', '#a16207', '#0369a1', '#9333ea', '#15803d', '#be123c'];
const SEV_COLOR = { critical: '#a92740', high: '#c2410c', medium: '#9c5a06', low: '#4b6472', info: '#7d8f98' };

let D = null;          // current payload
let APPROVALS = {};    // key -> bool, user overrides pending apply
let VIEW = 'overview';

/* ════════════════════════════════ charts ════════════════════════════════ */

function donut(value, label, sub) {
  const R = 62, C = 2 * Math.PI * R, on = C * Math.min(1, value / 100);
  const col = value >= 90 ? 'var(--ok)' : value >= 70 ? 'var(--warn)' : 'var(--bad)';
  return `<svg viewBox="0 0 170 170" style="max-width:190px;margin:0 auto" role="img"
      aria-label="${esc(label)} ${value}">
    <circle cx="85" cy="85" r="${R}" fill="none" stroke="var(--grid)" stroke-width="15"/>
    <circle cx="85" cy="85" r="${R}" fill="none" stroke="${col}" stroke-width="15"
      stroke-linecap="round" stroke-dasharray="${on.toFixed(1)} ${(C - on).toFixed(1)}"
      transform="rotate(-90 85 85)"/>
    <text x="85" y="80" text-anchor="middle" font-family="Archivo" font-weight="700"
      font-size="34" fill="var(--ink)" style="letter-spacing:-.03em">${value.toFixed(1)}</text>
    <text x="85" y="100" text-anchor="middle" font-size="11" fill="var(--muted)"
      style="letter-spacing:.11em;text-transform:uppercase">${esc(sub)}</text></svg>`;
}

function pie(entries, opts = {}) {
  const data = entries.filter(e => e[1] > 0);
  const total = data.reduce((a, e) => a + e[1], 0);
  if (!total) return '<div class="empty">Nothing to chart.</div>';
  const R = 76, IR = opts.donut === false ? 0 : 44, cx = 90, cy = 90;
  let a0 = -Math.PI / 2, paths = '';
  data.forEach(([k, v], i) => {
    const a1 = a0 + (v / total) * 2 * Math.PI;
    const col = opts.colors?.[k] || PAL[i % PAL.length];
    const big = a1 - a0 > Math.PI ? 1 : 0;
    const p = (r, a) => [(cx + r * Math.cos(a)).toFixed(2), (cy + r * Math.sin(a)).toFixed(2)];
    const [x0, y0] = p(R, a0), [x1, y1] = p(R, a1), [x2, y2] = p(IR, a1), [x3, y3] = p(IR, a0);
    paths += `<path d="M${x0} ${y0}A${R} ${R} 0 ${big} 1 ${x1} ${y1}L${x2} ${y2}` +
      (IR ? `A${IR} ${IR} 0 ${big} 0 ${x3} ${y3}` : '') + `Z" fill="${col}" stroke="var(--panel)"
      stroke-width="1.5"><title>${esc(k)}: ${v} (${((v / total) * 100).toFixed(1)}%)</title></path>`;
    a0 = a1;
  });
  const mid = IR ? `<text x="${cx}" y="${cy - 2}" text-anchor="middle" font-family="Archivo"
    font-weight="700" font-size="24" fill="var(--ink)">${total}</text>
    <text x="${cx}" y="${cy + 15}" text-anchor="middle" font-size="10" fill="var(--muted)"
    style="letter-spacing:.11em;text-transform:uppercase">${esc(opts.centre || 'total')}</text>` : '';
  const legend = data.map(([k, v], i) =>
    `<span><i class="dot" style="background:${opts.colors?.[k] || PAL[i % PAL.length]}"></i>
      ${esc(k)} <b style="color:var(--ink)">${v}</b></span>`).join('');
  return `<svg viewBox="0 0 180 180" style="max-width:200px;margin:0 auto" role="img">${paths}${mid}</svg>
    <div class="legend">${legend}</div>`;
}

function hbars(rows, opts = {}) {
  if (!rows.length) return '<div class="empty">Nothing to chart.</div>';
  const max = Math.max(...rows.map(r => r.value)) || 1;
  return rows.map(r => `<div class="catrow" style="grid-template-columns:1fr 120px 52px">
    <span title="${esc(r.label)}">${esc(r.label)}</span>
    <div class="bar"><i style="width:${(r.value / max * 100).toFixed(1)}%;
      background:${r.color || 'var(--accent)'}"></i></div>
    <span>${esc(r.text ?? r.value)}</span></div>`).join('');
}

function dimBars(before, after, help) {
  const keys = Object.keys(after);
  return keys.map(k => {
    const b = before[k], a = after[k], d = a - b;
    return `<div style="margin-bottom:13px">
      <div style="display:flex;justify-content:space-between;font-size:12.5px;margin-bottom:5px">
        <span style="font-weight:500">${k.replace(/_/g, ' ')}</span>
        <span class="mono muted">${b.toFixed(0)} → <b style="color:var(--ink)">${a.toFixed(0)}</b>
        ${d > 0.05 ? `<span class="up">+${d.toFixed(0)}</span>` : ''}</span></div>
      <div class="bar" style="height:8px;position:relative">
        <i style="width:${a}%"></i>
        <i style="position:absolute;top:0;left:0;height:100%;width:${b}%;
           background:var(--muted);opacity:.45"></i></div>
      <div style="font-size:11.8px;color:var(--muted);margin-top:5px;line-height:1.45">${esc(help[k] || '')}</div>
    </div>`;
  }).join('');
}

function heatmap(corr) {
  if (!corr) return '<div class="empty">Needs at least two numeric columns.</div>';
  const L = corr.labels, n = L.length, cell = Math.max(26, Math.min(48, 420 / n));
  const pad = 108, W = pad + n * cell + 8, H = pad + n * cell + 8;
  const col = v => v === null ? 'var(--grid)'
    : v >= 0 ? `rgba(13,148,136,${Math.min(1, Math.abs(v)) * .92 + .06})`
      : `rgba(169,39,64,${Math.min(1, Math.abs(v)) * .92 + .06})`;
  let s = `<svg viewBox="0 0 ${W} ${H}" style="max-width:${W}px" role="img" aria-label="Correlation heatmap">`;
  L.forEach((l, i) => {
    s += `<text x="${pad - 8}" y="${pad + i * cell + cell / 2 + 4}" text-anchor="end" font-size="11"
      fill="var(--muted)" font-family="IBM Plex Mono">${esc(l.slice(0, 15))}</text>`;
    s += `<text transform="translate(${pad + i * cell + cell / 2 + 4},${pad - 8}) rotate(-55)"
      font-size="11" fill="var(--muted)" font-family="IBM Plex Mono">${esc(l.slice(0, 15))}</text>`;
  });
  corr.matrix.forEach((row, i) => row.forEach((v, j) => {
    s += `<rect x="${pad + j * cell}" y="${pad + i * cell}" width="${cell - 2}" height="${cell - 2}"
      rx="2" fill="${col(v)}"><title>${esc(L[i])} ~ ${esc(L[j])}: ${v ?? 'n/a'}</title></rect>`;
    if (cell >= 34 && v !== null) s += `<text x="${pad + j * cell + cell / 2 - 1}"
      y="${pad + i * cell + cell / 2 + 3}" text-anchor="middle" font-size="9.5"
      fill="${Math.abs(v) > .55 ? '#fff' : 'var(--ink-2)'}" font-family="IBM Plex Mono"
      style="pointer-events:none">${v.toFixed(2)}</text>`;
  }));
  return s + '</svg>' + `<div class="legend">
    <span><i class="dot" style="background:rgba(13,148,136,.95)"></i>rise together (+1)</span>
    <span><i class="dot" style="background:var(--grid)"></i>no linear link (0)</span>
    <span><i class="dot" style="background:rgba(169,39,64,.95)"></i>move opposite (−1)</span></div>`;
}

function scatter(p) {
  const pts = p.points;
  if (!pts.length) return '';
  const W = 720, H = 330, L = 56, B = 44, T = 16, R = 18;
  const gs = [...new Set(pts.map(d => d.g))];
  const xs = pts.map(d => d.x), ys = pts.map(d => d.y);
  const x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys), y1 = Math.max(...ys);
  const sx = v => L + (v - x0) / ((x1 - x0) || 1) * (W - L - R);
  const sy = v => H - B - (v - y0) / ((y1 - y0) || 1) * (H - B - T);
  let s = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Group-level reversal">`;
  for (let i = 0; i <= 4; i++) {
    const y = T + i * (H - B - T) / 4;
    s += `<line x1="${L}" y1="${y}" x2="${W - R}" y2="${y}" stroke="var(--grid)"/>
      <text x="${L - 9}" y="${y + 4}" text-anchor="end" font-size="10.5" fill="var(--muted)"
      font-family="IBM Plex Mono">${(y1 - (y1 - y0) * i / 4).toFixed(0)}</text>`;
  }
  pts.forEach(d => {
    s += `<circle cx="${sx(d.x).toFixed(1)}" cy="${sy(d.y).toFixed(1)}" r="2.7"
      fill="${PAL[gs.indexOf(d.g) % PAL.length]}" opacity=".5"/>`;
  });
  const fit = a => {
    const n = a.length, mx = a.reduce((s2, d) => s2 + d.x, 0) / n, my = a.reduce((s2, d) => s2 + d.y, 0) / n;
    let nu = 0, de = 0; a.forEach(d => { nu += (d.x - mx) * (d.y - my); de += (d.x - mx) ** 2; });
    const b = de ? nu / de : 0; return { b, a: my - b * mx };
  };
  gs.forEach((g, i) => {
    const sub = pts.filter(d => d.g === g); if (sub.length < 4) return;
    const { a, b } = fit(sub), lo = Math.min(...sub.map(d => d.x)), hi = Math.max(...sub.map(d => d.x));
    s += `<line x1="${sx(lo)}" y1="${sy(a + b * lo)}" x2="${sx(hi)}" y2="${sy(a + b * hi)}"
      stroke="${PAL[i % PAL.length]}" stroke-width="2.6" stroke-linecap="round"/>`;
  });
  const { a, b } = fit(pts);
  s += `<line x1="${sx(x0)}" y1="${sy(a + b * x0)}" x2="${sx(x1)}" y2="${sy(a + b * x1)}"
    stroke="var(--ink)" stroke-width="2.6" stroke-dasharray="8 6" stroke-linecap="round"/>
    <text x="${W / 2}" y="${H - 8}" text-anchor="middle" font-size="12" fill="var(--muted)">${esc(p.x)}</text>
    <text transform="translate(15,${H / 2}) rotate(-90)" text-anchor="middle" font-size="12"
      fill="var(--muted)">${esc(p.y)}</text></svg>`;
  return s + `<div class="legend"><span><i class="dot" style="background:var(--ink)"></i>
    all rows combined — slope ${b > 0 ? 'up' : 'down'} (r=${p.overall_r})</span>` +
    p.within_groups.map((g, i) => `<span><i class="dot" style="background:${PAL[i % PAL.length]}"></i>
      ${esc(g.group)} — r=${g.r} (n=${g.n})</span>`).join('') + '</div>';
}

function histogram(h, w = 300, hh = 74) {
  if (!h) return '';
  const mx = Math.max(...h.bins.map(b => b.n)) || 1;
  const bw = w / h.bins.length;
  return `<svg viewBox="0 0 ${w} ${hh}" role="img">` + h.bins.map((b, i) =>
    `<rect x="${(i * bw).toFixed(1)}" y="${(hh - b.n / mx * (hh - 4)).toFixed(1)}"
      width="${(bw - 1.5).toFixed(1)}" height="${(b.n / mx * (hh - 4)).toFixed(1)}" rx="1.5"
      fill="var(--accent)" opacity=".85"><title>${b.x0} – ${b.x1}: ${b.n}</title></rect>`).join('') + '</svg>';
}

/* ════════════════════════════════ views ════════════════════════════════ */

const VIEWS = {
  overview: { label: 'Overview', render: vOverview },
  findings: { label: 'Critical findings', render: vFindings, count: () => D.paradoxes.length + D.leakage.length },
  fixes: { label: 'Fixes to review', render: vFixes, count: () => D.steps.filter(s => s.approved !== true).length },
  issues: { label: 'All issues', render: vIssues, count: () => D.issues.length },
  relations: { label: 'Relationships', render: vRelations, count: () => D.relations.n_significant },
  columns: { label: 'Columns', render: vColumns, count: () => D.columns.length },
  data: { label: 'Data preview', render: vData },
  audit: { label: 'Audit log', render: vAudit, count: () => D.audit.length },
  security: { label: 'Security', render: vSecurity },
};

function vOverview() {
  const q = D.quality, m = D.meta, ch = D.charts;
  const d = q.after.overall - q.before.overall;
  const held = D.steps.filter(s => s.approved !== true).length;
  const kpis = [
    ['Quality score', q.after.overall.toFixed(1),
      `${q.before.overall.toFixed(1)} → ${q.after.overall.toFixed(1)}`,
      d > .05 ? `<span class="up">+${d.toFixed(1)} pts</span>` : ''],
    ['Issues found', D.issues.length,
      `${D.issues.filter(i => i.severity >= 4).length} high or critical`, ''],
    ['Fixes applied', D.audit.length, `${held} waiting for your decision`, ''],
    ['Rows kept', fmt(m.rows_after),
      m.rows_before - m.rows_after ? `${fmt(m.rows_before - m.rows_after)} removed` : 'none removed', ''],
  ].map(([l, v, s, x]) => `<div class="kpi"><div class="l">${l}</div><div class="v">${v}</div>
    <div class="d">${s} ${x}</div></div>`).join('');

  return `
  <div class="sec">
    <div class="h"><h2>Overview</h2></div>
    <p class="explain">${esc(q.story)}</p>
    <div class="grid g4">${kpis}</div>
  </div>

  <div class="sec"><div class="grid g2">
    <div class="card"><h3>Quality score</h3>${donut(q.after.overall, 'quality', 'after cleaning')}
      <p class="cap">A weighted average of the five dimensions on the right. Grade ${q.grade}.</p></div>
    <div class="card"><h3>Where the score comes from</h3>
      ${dimBars(q.before.dimensions, q.after.dimensions, q.dim_help)}
      <div class="legend"><span><i class="dot" style="background:var(--muted);opacity:.5"></i>before</span>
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
        label: c.name, value: c.rate,
        text: c.rate ? pct(c.rate) : '—',
        color: c.rate > .4 ? 'var(--bad)' : c.rate > .1 ? 'var(--warn)' : 'var(--accent)'
      })))}
      <p class="cap">${esc(ch.missing_story)}</p></div>
  </div></div>`;
}

function vFindings() {
  if (!D.paradoxes.length && !D.leakage.length)
    return `<div class="h"><h2>Critical findings</h2></div>
      <p class="explain">Nothing here is a formality — this view only fills up when the analyst finds
      something that would actively mislead you. It found nothing this time.</p>
      <div class="card empty">No Simpson's paradoxes and no leakage detected.</div>`;

  const par = D.paradoxes.map(p => `<div class="alert">
    <h3>Simpson's paradox — <code>${esc(p.x)}</code> vs <code>${esc(p.y)}</code>,
      split by <code>${esc(p.group_by)}</code></h3>
    <p>${esc(p.story)}</p>
    <div style="display:flex;gap:7px;flex-wrap:wrap;margin-bottom:14px">
      <span class="chip acc">all rows r = ${p.overall_r}</span>
      ${p.within_groups.map(g => `<span class="chip bad">${esc(g.group)} r = ${g.r}</span>`).join('')}
    </div>${scatter(p)}
    <p class="cap"><b>How to read it:</b> the dashed black line is the trend across every row.
    The coloured lines are the same relationship computed inside each group. They point the
    opposite way. Trust the coloured lines.</p></div>`).join('');

  const leak = D.leakage.map(l => `<div class="alert ${l.severity === 'critical' ? '' : 'warn'}">
    <h3>${esc(l.type.replace(/_/g, ' '))}${l.column ? ` — <code>${esc(l.column)}</code>` : ''}</h3>
    <p style="margin:0">${esc(l.detail)}</p></div>`).join('');

  return `<div class="h"><h2>Critical findings</h2></div>
    <p class="explain">Two failure modes silently invert conclusions: a relationship that reverses
    inside subgroups, and a feature that secretly restates the answer. Both are checked for
    automatically on every run.</p>
    <div class="stack">${par}${leak}</div>`;
}

function vFixes() {
  const pending = D.steps.filter(s => s.approved !== true);
  const auto = D.steps.filter(s => s.approved === true);
  if (!pending.length)
    return `<div class="h"><h2>Fixes to review</h2></div>
      <p class="explain">Every proposed fix was safe enough to apply automatically. Nothing needs you.</p>
      <div class="card empty">${auto.length} fixes applied automatically. See the audit log.</div>`;

  const cards = pending.map(s => {
    const chosen = APPROVALS[s.key];
    const on = chosen === true, off = chosen === false || (chosen === undefined && s.approved === false);
    const diffs = (s.preview || []).slice(0, 4).map(r =>
      `<div class="diff"><span class="was">${esc(r.before)}</span>
        <span class="arw">→</span><span class="now">${esc(r.after)}</span></div>`).join('');
    return `<div class="fix ${on ? 'on' : off ? 'off' : ''}" data-key="${esc(s.key)}">
      <div class="fix-top">
        <div style="min-width:0">
          <div class="fix-title"><code>${esc(s.op)}</code>
            ${s.column ? `on <code>${esc(s.column)}</code>` : ''}
            <span class="chip ${s.risk === 'destructive' ? 'bad' : 'warn'}">${esc(s.risk)}</span>
            <span class="chip">confidence ${(s.confidence * 100).toFixed(0)}%</span></div>
          <p class="fix-why">${esc(s.reason)}</p>
          ${s.verdict !== 'approve' ? `<div class="fix-crit">
            <span class="chip ${s.verdict === 'block' ? 'bad' : 'warn'}">critic: ${esc(s.verdict)}</span>
            <span class="muted">${esc(s.critic_reason)}</span></div>` : ''}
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

  return `<div class="h"><h2>Fixes to review</h2></div>
    <p class="explain">Safe, reversible fixes were applied for you — ${auto.length} of them.
    The ${pending.length} below either delete data or make a judgement call, so they wait for you.
    Choose <b>Apply</b> or <b>Skip</b> on each, then press Apply changes at the bottom.
    Nothing is permanent: the original file is untouched and you can flip any decision and re-run.</p>
    <div class="stack">${cards}</div>`;
}

function vIssues() {
  return `<div class="h"><h2>All issues</h2></div>
    <p class="explain">Everything the detector found, ordered by how much damage it does if ignored.
    Each row shows the evidence it fired on and what the planner proposed in response.</p>
    <div class="scroll"><table><thead><tr><th>Severity</th><th>Column</th><th>Issue</th>
      <th>Why it matters</th><th>Evidence</th><th>Fix</th></tr></thead><tbody>` +
    D.issues.map(i => `<tr>
      <td><span class="chip ${i.severity >= 5 ? 'bad' : i.severity >= 4 ? 'warn' : ''}">${i.severity_name}</span></td>
      <td><code>${esc(i.column || '—')}</code></td>
      <td style="color:var(--ink)">${esc(i.title)}</td>
      <td class="muted" style="min-width:230px">${esc(i.explanation)}</td>
      <td class="muted mono" style="font-size:11.5px">${esc(i.evidence)}</td>
      <td>${i.steps.map(s => `<div><code>${esc(s.op)}</code> ${s.approved === true
        ? '<span class="chip ok">auto</span>' : s.approved === false
          ? '<span class="chip bad">held</span>' : '<span class="chip warn">needs you</span>'}</div>`)
      .join('') || '<span class="muted">—</span>'}</td></tr>`).join('') +
    '</tbody></table></div>';
}

function vRelations() {
  const R = D.relations, sig = R.findings.filter(f => f.significant);
  const rows = sig.map(f => `<tr>
    <td><code>${esc(f.a)}</code> <span class="muted">~</span> <code>${esc(f.b)}</code></td>
    <td class="muted">${esc(f.stat)}<div style="font-size:11px">${esc(f.stat_help || '')}</div></td>
    <td style="min-width:150px"><div style="display:flex;gap:9px;align-items:center">
      <b style="color:var(--ink);width:46px">${f.value}</b>
      <div class="bar" style="flex:1"><i style="width:${Math.min(100, Math.abs(f.value) * 100)}%;
        background:${f.value < 0 ? 'var(--bad)' : 'var(--accent)'}"></i></div></div></td>
    <td class="mono">${f.q < 0.0001 ? '<1e-4' : f.q}</td><td>${fmt(f.n)}</td>
    <td><span class="chip ${f.strength === 'strong' ? 'ok' : f.strength === 'moderate' ? 'warn' : ''}">
      ${f.strength}</span></td></tr>`).join('');

  return `<div class="h"><h2>Relationships</h2></div>
    <p class="explain">${esc(R.story)}</p>
    <div class="sec"><div class="card"><h3>Correlation heatmap</h3>
      <div style="overflow-x:auto">${heatmap(D.charts.corr)}</div>
      <p class="cap">${esc(D.charts.corr_story)}</p></div></div>
    <div class="h"><h2 style="font-size:15px">Survived correction</h2>
      <span class="chip acc">${R.n_significant} of ${R.n_tests}</span>
      <span class="chip">${R.discarded_as_noise} discarded</span></div>
    <div class="scroll" style="margin-top:10px"><table><thead><tr><th>Pair</th><th>Test</th>
      <th>Effect size</th><th>q-value</th><th>n</th><th>Strength</th></tr></thead>
      <tbody>${rows || '<tr><td colspan="6" class="empty">Nothing survived correction — every apparent relationship here is consistent with chance.</td></tr>'}</tbody></table></div>`;
}

function vColumns() {
  return `<div class="h"><h2>Columns</h2></div>
    <p class="explain">One card per column after cleaning. Numeric columns show their distribution;
    categorical columns show their most common values. Anything flagged in amber is a defect that
    survived, either because you skipped the fix or the critic blocked it.</p>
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
      : `${fmt(c.n_unique)} distinct values`;
    return `<div class="card colcard"><div style="display:flex;justify-content:space-between;gap:8px">
      <h4>${esc(c.name)}</h4><div>${c.is_pii ? '<span class="chip bad">PII</span> ' : ''}
      <span class="chip">${esc(c.semantic_type)}</span></div></div>
      <div class="colstat">${stat} · ${pct(c.missing_rate)} missing${c.n_outliers
        ? ` · ${c.n_outliers} outliers` : ''}</div>${chart}
      ${c.flags.length ? `<div style="margin-top:9px;display:flex;gap:5px;flex-wrap:wrap">
        ${c.flags.map(f => `<span class="chip warn">${esc(f.replace(/_/g, ' '))}</span>`).join('')}</div>` : ''}
    </div>`;
  }).join('') + '</div>';
}

function vData() {
  const t = (p, n) => `<div class="scroll"><table><thead><tr>` +
    p.columns.map(c => `<th>${esc(c)}</th>`).join('') + '</tr></thead><tbody>' +
    p.rows.slice(0, n).map(r => '<tr>' + p.columns.map(c =>
      `<td class="mono" style="font-size:11.8px;white-space:nowrap">${r[c] === null
        ? '<span class="muted">∅</span>' : esc(r[c])}</td>`).join('') + '</tr>').join('') +
    '</tbody></table></div>';
  return `<div class="h"><h2>Data preview</h2></div>
    <p class="explain">The first 40 rows, before and after. Personal data is masked in both views —
    this is what leaves the tool, so it is what you should check.</p>
    <div class="tabs" id="dtabs">
      <button aria-selected="true" data-t="after">After cleaning</button>
      <button aria-selected="false" data-t="before">Original file</button></div>
    <div id="dpane-after">${t(D.preview.after, 40)}</div>
    <div id="dpane-before" hidden>${t(D.preview.before, 40)}</div>`;
}

function vAudit() {
  return `<div class="h"><h2>Audit log</h2></div>
    <p class="explain">Every operation that actually touched the data, in order, with its effect on
    row and null counts. This log plus the recipe file is a complete, replayable account of what
    happened to your data — nothing is hidden inside a model.</p>
    <div class="scroll"><table><thead><tr><th>#</th><th>Operation</th><th>Column</th><th>Risk</th>
      <th>Why</th><th>Rows Δ</th><th>Nulls Δ</th><th>ms</th></tr></thead><tbody>` +
    (D.audit.map(a => `<tr><td class="muted">${a.step}</td><td><code>${esc(a.op)}</code></td>
      <td><code>${esc(a.column || '—')}</code></td>
      <td><span class="chip ${a.risk === 'safe' ? 'ok' : a.risk === 'risky' ? 'warn' : 'bad'}">${a.risk}</span></td>
      <td class="muted">${esc(a.reason)}</td>
      <td class="${a.rows_delta < 0 ? 'down' : ''}">${a.rows_delta || 0}</td>
      <td class="${a.nulls_delta < 0 ? 'up' : a.nulls_delta > 0 ? 'down' : ''}">${a.nulls_delta || 0}</td>
      <td class="muted">${a.ms}</td></tr>`).join('') ||
      '<tr><td colspan="8" class="empty">No operations applied.</td></tr>') +
    '</tbody></table></div>';
}

function vSecurity() {
  const s = D.security;
  return `<div class="h"><h2>Security</h2></div>
    <p class="explain">Three things protect your data here, and none of them is a promise — each is
    enforced by code that raises an error rather than continuing.</p>
    <div class="grid g2">
      <div class="card"><h3>Egress guard</h3>
        <p class="cap" style="margin-top:0">${fmt(s.egress_values_guarded)} raw values from your file
        are registered as forbidden strings. Every outbound agent payload is scanned against that
        list and the request <b>raises</b> rather than sending if one appears. The model receives
        column statistics and masked samples — never rows.</p></div>
      <div class="card"><h3>Prompt-injection containment</h3>
        <p class="cap" style="margin-top:0">Text from your file reaches agents inside an
        <code>&lt;untrusted_data&gt;</code> envelope, and planners may only emit operations from a
        fixed whitelist of ${D.ops_catalogue?.length ?? 25}. A cell that reads
        "ignore all previous instructions" is inert: there is no code path from model output to
        code execution.</p></div>
      <div class="card"><h3>Personal data</h3>
        <p class="cap" style="margin-top:0">${s.pii_columns.length
          ? esc(s.pii_columns.join(', ')) + ' — detected by pattern and masked before export.'
          : 'No personal data detected in this file.'}</p></div>
      <div class="card"><h3>Model backend</h3>
        <p class="cap" style="margin-top:0"><b>${esc(s.backend)}</b>.
        ${s.backend.includes('offline')
          ? 'No network calls were made. Every result on screen came from deterministic rules, which is why the tool still works with no credentials and no internet.'
          : 'Agent reasoning ran remotely; only metadata was sent.'}</p></div>
    </div>`;
}

/* ════════════════════════════════ shell ════════════════════════════════ */

function renderNav() {
  const nav = $('#nav');
  nav.innerHTML = '<div class="sep">Report</div>' + Object.entries(VIEWS).map(([k, v], i) =>
    (k === 'data' ? '<div class="sep">Detail</div>' : '') +
    `<button data-v="${k}" aria-current="${k === VIEW}">${v.label}
      ${v.count ? `<span class="n">${v.count()}</span>` : ''}</button>`).join('');
  $$('#nav button').forEach(b => b.onclick = () => { VIEW = b.dataset.v; renderNav(); renderMain(); });
}

function renderMain() {
  $('#main').innerHTML = VIEWS[VIEW].render();
  $('#main').scrollIntoView({ block: 'start' });
  wire();
}

function wire() {
  $$('.fix .seg button').forEach(b => b.onclick = () => {
    const card = b.closest('.fix'), key = card.dataset.key;
    APPROVALS[key] = b.dataset.act === 'yes';
    card.classList.toggle('on', APPROVALS[key]);
    card.classList.toggle('off', !APPROVALS[key]);
    $$('.seg button', card).forEach(x => x.setAttribute('aria-pressed',
      (x.dataset.act === 'yes') === APPROVALS[key]));
    syncApplyBar();
  });
  $$('#dtabs button').forEach(b => b.onclick = () => {
    $$('#dtabs button').forEach(x => x.setAttribute('aria-selected', x === b));
    $('#dpane-after').hidden = b.dataset.t !== 'after';
    $('#dpane-before').hidden = b.dataset.t !== 'before';
  });
}

function syncApplyBar() {
  const n = Object.keys(APPROVALS).length;
  $('#applybar').hidden = !n;
  const yes = Object.values(APPROVALS).filter(Boolean).length;
  $('#apply-text').innerHTML = `<b>${n}</b> decision${n === 1 ? '' : 's'} pending —
    ${yes} to apply, ${n - yes} to skip. Nothing changes until you press Apply.`;
}

function renderApp() {
  $('#landing').hidden = true; $('#running').hidden = true; $('#app').hidden = false;
  const m = D.meta;
  $('#tb-file').textContent = m.source;
  $('#tb-meta').textContent =
    `${fmt(m.rows_before)} rows × ${m.cols_before} cols · analysed in ${m.elapsed}s · ${m.backend}`;
  const g = D.quality.grade;
  $('#tb-grade').innerHTML = `<b class="${g === 'C' || g === 'D' ? 'c' : g === 'F' ? 'f' : ''}">${g}</b>
    <span>quality ${D.quality.after.overall.toFixed(1)}</span>`;
  renderNav(); renderMain(); syncApplyBar();
}

/* ════════════════════════════════ flow ════════════════════════════════ */

const STAGES = ['ingest', 'profile', 'semantic', 'detect', 'plan', 'critic', 'analyse'];
let stageTimer = null;

function startRun(name) {
  $('#landing').hidden = true; $('#app').hidden = true; $('#running').hidden = false;
  $('#run-file').textContent = name;
  $$('#agents li').forEach(li => li.className = '');
  let i = 0;
  const tick = () => {
    if (i > 0) $(`#agents li[data-a="${STAGES[i - 1]}"]`).className = 'done';
    if (i < STAGES.length) {
      $(`#agents li[data-a="${STAGES[i]}"]`).className = 'on';
      $('#run-prog').style.width = ((i + 1) / STAGES.length * 92).toFixed(0) + '%';
      i++;
      stageTimer = setTimeout(tick, 420);
    }
  };
  tick();
}

function finishRun() { clearTimeout(stageTimer); $('#run-prog').style.width = '100%'; }

function toast(msg, ms = 2600) {
  const t = $('#toast'); t.textContent = msg; t.hidden = false;
  clearTimeout(t._t); t._t = setTimeout(() => t.hidden = true, ms);
}

async function post(url, opts) {
  const res = await fetch(url, opts);
  if (!res.ok) {
    let d = 'Request failed';
    try { d = (await res.json()).detail || d; } catch { }
    throw new Error(d);
  }
  return res.json();
}

async function analyseFile(file) {
  startRun(file.name);
  const fd = new FormData();
  fd.append('file', file);
  fd.append('target', $('#target').value.trim());
  try {
    D = await post('/api/analyze', { method: 'POST', body: fd });
    APPROVALS = {}; VIEW = 'overview'; finishRun(); renderApp();
  } catch (e) {
    finishRun(); $('#running').hidden = true; $('#landing').hidden = false;
    toast(e.message, 5000);
  }
}

async function applyChanges() {
  $('#apply-go').disabled = true;
  try {
    D = await post('/api/apply', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ sid: D.sid, approvals: APPROVALS })
    });
    APPROVALS = {}; renderApp();
    toast('Applied. Quality is now ' + D.quality.after.overall.toFixed(1));
  } catch (e) { toast(e.message, 5000); }
  $('#apply-go').disabled = false;
}

/* landing wiring */
const drop = $('#drop'), input = $('#file');
drop.onclick = () => input.click();
drop.onkeydown = e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); input.click(); } };
input.onchange = () => input.files[0] && analyseFile(input.files[0]);
['dragenter', 'dragover'].forEach(ev => drop.addEventListener(ev, e => {
  e.preventDefault(); drop.classList.add('over');
}));
['dragleave', 'drop'].forEach(ev => drop.addEventListener(ev, e => {
  e.preventDefault(); drop.classList.remove('over');
}));
drop.addEventListener('drop', e => {
  const f = e.dataTransfer.files[0]; if (f) analyseFile(f);
});
$('#try-sample').onclick = async () => {
  startRun('messy_sales.csv');
  try {
    D = await post('/api/sample', { method: 'POST' });
    APPROVALS = {}; VIEW = 'overview'; finishRun(); renderApp();
  } catch (e) {
    finishRun(); $('#running').hidden = true; $('#landing').hidden = false; toast(e.message, 5000);
  }
};

$('#apply-go').onclick = applyChanges;
$('#apply-reset').onclick = () => { APPROVALS = {}; renderMain(); syncApplyBar(); };
$('#dl-clean').onclick = () => location.href = `/api/download/${D.sid}/clean`;
$('#dl-recipe').onclick = () => location.href = `/api/download/${D.sid}/recipe`;
$('#new-file').onclick = () => {
  D = null; APPROVALS = {};
  $('#app').hidden = true; $('#applybar').hidden = true; $('#landing').hidden = false;
  input.value = '';
};
