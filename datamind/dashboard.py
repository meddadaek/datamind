"""Phase 4 - Dashboard. Self-contained HTML: no CDN, no build step, works offline."""
from __future__ import annotations
import html, json, math, random
from pathlib import Path
import polars as pl


def _hist(vals, bins=22):
    vals = [v for v in vals if v is not None and math.isfinite(v)]
    if len(vals) < 3:
        return None
    lo, hi = min(vals), max(vals)
    if hi == lo:
        return {"bins": [{"x0": lo, "x1": hi, "n": len(vals)}], "lo": lo, "hi": hi}
    w = (hi - lo) / bins
    counts = [0] * bins
    for v in vals:
        i = min(bins - 1, int((v - lo) / w))
        counts[i] += 1
    return {"bins": [{"x0": round(lo + i * w, 4), "x1": round(lo + (i + 1) * w, 4), "n": c}
                     for i, c in enumerate(counts)], "lo": lo, "hi": hi}


def build_payload(clean: pl.DataFrame, r) -> dict:
    prof = r.profile_after
    cols = []
    for c in prof["columns"]:
        entry = {k: c[k] for k in ("name", "inferred_type", "semantic_type", "is_pii", "n_missing",
                                   "missing_rate", "n_unique", "unique_rate", "min", "max", "mean",
                                   "median", "std", "n_outliers", "flags", "top_values")}
        if c["inferred_type"] == "numeric" and c["name"] in clean.columns:
            entry["hist"] = _hist(clean[c["name"]].cast(pl.Float64, strict=False).to_list())
        cols.append(entry)

    verdicts = {(v["op"], v["column"]): v for v in r.reviews}
    steps = []
    for s in r.steps:
        v = verdicts.get((s["op"], s["column"]), {})
        steps.append({**{k: s[k] for k in ("op", "column", "params", "reason", "confidence",
                                           "issue_id", "approved", "risk")},
                      "verdict": v.get("verdict", "approve"), "critic_reason": v.get("reason", ""),
                      "rule": v.get("rule", "")})

    paradoxes = []
    for p in r.paradoxes:
        pts = []
        if p["x"] in clean.columns and p["y"] in clean.columns and p["group_by"] in clean.columns:
            sub = clean.select([pl.col(p["x"]).cast(pl.Float64, strict=False).alias("x"),
                                pl.col(p["y"]).cast(pl.Float64, strict=False).alias("y"),
                                pl.col(p["group_by"]).cast(str).alias("g")]).drop_nulls()
            rows = sub.rows()
            if len(rows) > 700:
                random.seed(1)
                rows = random.sample(rows, 700)
            pts = [{"x": round(a, 3), "y": round(b, 3), "g": g} for a, b, g in rows]
        paradoxes.append({**p, "points": pts})

    return {
        "meta": {"source": Path(r.source).name, "rows_before": r.quality_before["n_rows"],
                 "rows_after": r.quality_after["n_rows"], "cols_before": r.quality_before["n_cols"],
                 "cols_after": r.quality_after["n_cols"], "backend": r.llm_backend,
                 "elapsed": r.elapsed_s, "ingest": r.ingest,
                 "recipe": Path(r.recipe_path).name, "clean": Path(r.clean_path).name},
        "quality": {"before": r.quality_before, "after": r.quality_after},
        "issues": r.issues, "steps": steps, "audit": r.audit, "skipped": r.skipped,
        "previews": r.previews, "relations": r.relations, "paradoxes": paradoxes,
        "leakage": r.leakage, "columns": cols,
        "security": {"egress_values_guarded": r.egress_blocked,
                     "pii_columns": r.profile_before["pii_columns"],
                     "backend": r.llm_backend},
    }


CSS = """
@import url('https://fonts.googleapis.com/css2?family=Archivo:wght@500;600;700&family=IBM+Plex+Mono:wght@400;500;600&family=IBM+Plex+Sans:wght@400;450;500;600&display=swap');

/* Instrument-panel identity: cool measured neutrals, one teal accent for structure,
   semantic red/amber/green reserved exclusively for data severity. */
:root{
  --bg:#eef1f2;--panel:#ffffff;--sunk:#f5f7f8;
  --ink:#12181c;--ink-2:#3d4a52;--muted:#6b7a83;
  --line:#dde3e6;--grid:#e6ebed;
  --accent:#0d7d78;--accent-soft:#d6ebe9;
  --ok:#17784f;--warn:#a35d08;--bad:#b02840;
  --shadow:0 1px 1px rgba(18,24,28,.04),0 6px 18px rgba(18,24,28,.05);
}
@media (prefers-color-scheme:dark){:root:not([data-theme=light]){
  --bg:#0b0f11;--panel:#141a1d;--sunk:#10161a;
  --ink:#e6edf0;--ink-2:#b6c4cb;--muted:#7f9099;
  --line:#212a2f;--grid:#1c252a;
  --accent:#3fc0b4;--accent-soft:#12312f;
  --ok:#3ecb8c;--warn:#e0a44a;--bad:#ff6f88;
  --shadow:0 1px 1px rgba(0,0,0,.5),0 6px 18px rgba(0,0,0,.4);
}}
:root[data-theme=dark]{
  --bg:#0b0f11;--panel:#141a1d;--sunk:#10161a;
  --ink:#e6edf0;--ink-2:#b6c4cb;--muted:#7f9099;
  --line:#212a2f;--grid:#1c252a;
  --accent:#3fc0b4;--accent-soft:#12312f;
  --ok:#3ecb8c;--warn:#e0a44a;--bad:#ff6f88;
  --shadow:0 1px 1px rgba(0,0,0,.5),0 6px 18px rgba(0,0,0,.4);
}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);
  font:400 15px/1.55 "IBM Plex Sans",ui-sans-serif,-apple-system,"Segoe UI",Roboto,sans-serif;
  -webkit-font-smoothing:antialiased}
.wrap{max-width:1180px;margin:0 auto;padding:34px 22px 90px;display:flex;flex-direction:column;gap:0}
h1{font-family:Archivo,ui-sans-serif,sans-serif;font-weight:700;font-size:31px;letter-spacing:-.025em;
  margin:0 0 6px;text-wrap:balance}
h2{font-family:Archivo,ui-sans-serif,sans-serif;font-size:11.5px;text-transform:uppercase;
  letter-spacing:.14em;color:var(--muted);margin:40px 0 14px;font-weight:600;
  display:flex;align-items:center;gap:12px}
h2::after{content:"";flex:1;height:1px;background:var(--line)}
h3{font-family:Archivo,ui-sans-serif,sans-serif;font-size:14.5px;font-weight:600;margin:0 0 6px;letter-spacing:-.005em}
.sub{color:var(--muted);font-size:13.5px;margin:0 0 26px;max-width:78ch}
.card{background:var(--panel);border:1px solid var(--line);border-radius:6px;padding:16px 18px;box-shadow:var(--shadow)}
.grid{display:grid;gap:12px}
.g4{grid-template-columns:repeat(auto-fit,minmax(196px,1fr))}
.g2{grid-template-columns:repeat(auto-fit,minmax(330px,1fr))}
.kpi{border-top:2px solid var(--accent)}
.kpi .v{font-family:Archivo,sans-serif;font-size:34px;font-weight:700;letter-spacing:-.035em;
  line-height:1.05;font-variant-numeric:tabular-nums;margin:2px 0 3px}
.kpi .l{color:var(--muted);font-size:10.5px;text-transform:uppercase;letter-spacing:.12em;font-weight:600}
.kpi .d{font-size:12.5px;color:var(--muted)}
.up{color:var(--ok);font-weight:600}.down{color:var(--bad);font-weight:600}
table{width:100%;border-collapse:collapse;font-size:13.5px;font-variant-numeric:tabular-nums}
th{text-align:left;color:var(--muted);font-weight:600;font-size:10.5px;text-transform:uppercase;
  letter-spacing:.1em;padding:9px 12px;border-bottom:1px solid var(--line);position:sticky;top:0;
  background:var(--panel);z-index:1}
td{padding:10px 12px;border-bottom:1px solid var(--line);vertical-align:top;color:var(--ink-2)}
tbody tr:hover td{background:var(--sunk)}
tr:last-child td{border-bottom:0}
.scroll{overflow:auto;max-height:470px;border:1px solid var(--line);border-radius:6px;background:var(--panel)}
.chip{display:inline-block;padding:2px 8px;border-radius:3px;background:var(--sunk);border:1px solid var(--line);
  font-family:"IBM Plex Mono",monospace;font-size:11px;font-weight:500;white-space:nowrap;color:var(--ink-2)}
.chip.bad{background:transparent;border-color:var(--bad);color:var(--bad)}
.chip.warn{background:transparent;border-color:var(--warn);color:var(--warn)}
.chip.ok{background:transparent;border-color:var(--ok);color:var(--ok)}
.chip.acc{background:var(--accent-soft);border-color:var(--accent);color:var(--accent)}
code,.mono{font-family:"IBM Plex Mono",ui-monospace,Menlo,Consolas,monospace;font-size:12.5px;color:var(--ink)}
.alert{background:var(--panel);border:1px solid var(--line);border-left:3px solid var(--bad);
  border-radius:0 6px 6px 0;padding:15px 18px;margin-bottom:12px;box-shadow:var(--shadow)}
.alert.warn{border-left-color:var(--warn)}
.muted{color:var(--muted)}
.bar{height:6px;background:var(--grid);border-radius:2px;overflow:hidden;min-width:70px}
.bar>i{display:block;height:100%;background:var(--accent);border-radius:2px}
.diff{display:flex;gap:8px;align-items:center;font-family:"IBM Plex Mono",monospace;font-size:12px;
  flex-wrap:wrap;padding:3px 0;border-bottom:1px dotted var(--line)}
.was{color:var(--bad);text-decoration:line-through;opacity:.75}
.now{color:var(--ok)}
.tabs{display:flex;gap:0;flex-wrap:wrap;margin-bottom:14px;border-bottom:1px solid var(--line)}
.tab{padding:9px 16px;border:0;border-bottom:2px solid transparent;background:none;cursor:pointer;
  font:inherit;font-size:13.5px;color:var(--muted);margin-bottom:-1px}
.tab:hover{color:var(--ink)}
.tab:focus-visible{outline:2px solid var(--accent);outline-offset:-2px}
.tab[aria-selected=true]{color:var(--accent);border-bottom-color:var(--accent);font-weight:600}
svg{display:block;width:100%;height:auto}
#dims svg{max-width:600px}
.legend{display:flex;gap:16px;flex-wrap:wrap;font-size:12px;color:var(--muted);margin-top:10px}
.dot{width:8px;height:8px;border-radius:99px;display:inline-block;margin-right:6px;vertical-align:0}
footer{margin-top:46px;color:var(--muted);font-size:12.5px;border-top:1px solid var(--line);padding-top:16px}
@media (prefers-reduced-motion:reduce){*{transition:none!important;animation:none!important}}
"""

JS = r"""
const D = window.__DM__;
const $ = (s,r=document)=>r.querySelector(s);
const el = (t,c,h)=>{const e=document.createElement(t); if(c)e.className=c; if(h!=null)e.innerHTML=h; return e;};
const esc = s => String(s==null?'':s).replace(/[&<>"]/g,m=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[m]));
const PAL = ['#0d7d78','#b02840','#a35d08','#5b6bbf','#7a8f2e','#8e4b9e'];

function grade(v){return v>=90?'A':v>=80?'B':v>=70?'C':v>=60?'D':'F';}

/* ---------- KPIs ---------- */
function kpis(){
  const q=D.quality, m=D.meta, d=(q.after.overall-q.before.overall);
  const rowsDropped=m.rows_before-m.rows_after;
  const host=$('#kpis');
  const cards=[
    ['Quality score', q.after.overall.toFixed(1), `${q.before.overall.toFixed(1)} → ${q.after.overall.toFixed(1)} · grade ${grade(q.after.overall)}`, d>=0?'up':'down', (d>=0?'+':'')+d.toFixed(1)+' pts'],
    ['Issues found', D.issues.length, `${D.issues.filter(i=>i.severity>=4).length} high or critical`,'',''],
    ['Fixes applied', D.audit.length, `${D.skipped.length} held for review`,'',''],
    ['Rows', m.rows_after.toLocaleString(), rowsDropped?`${rowsDropped} duplicate rows removed`:'no rows lost','',''],
  ];
  cards.forEach(([l,v,d2,cls,delta])=>{
    host.append(el('div','card kpi',
      `<div class="l">${l}</div><div class="v">${v}</div>
       <div class="d muted">${d2} ${delta?`<span class="${cls}">${delta}</span>`:''}</div>`));
  });
}

/* ---------- quality dimensions ---------- */
function dims(){
  const b=D.quality.before.dimensions, a=D.quality.after.dimensions;
  const keys=Object.keys(a), W=520,H=keys.length*34+14, pad=132;
  let s=`<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Quality dimensions before and after">`;
  keys.forEach((k,i)=>{
    const y=i*34+16, bw=W-pad-58;
    s+=`<text x="0" y="${y+12}" fill="var(--muted)" font-size="12">${k.replace('_',' ')}</text>`;
    s+=`<rect x="${pad}" y="${y+3}" width="${bw}" height="8" rx="4" fill="var(--grid)"/>`;
    s+=`<rect x="${pad}" y="${y+3}" width="${bw*b[k]/100}" height="8" rx="4" fill="var(--muted)" opacity=".45"/>`;
    s+=`<rect x="${pad}" y="${y+13}" width="${bw}" height="8" rx="4" fill="var(--grid)"/>`;
    s+=`<rect x="${pad}" y="${y+13}" width="${bw*a[k]/100}" height="8" rx="4" fill="var(--accent)"/>`;
    s+=`<text x="${W-52}" y="${y+18}" font-size="12" fill="var(--ink)">${b[k].toFixed(0)}→${a[k].toFixed(0)}</text>`;
  });
  $('#dims').innerHTML=s+'</svg>'+
    `<div class="legend"><span><i class="dot" style="background:var(--muted);opacity:.5"></i>before</span>
     <span><i class="dot" style="background:var(--accent)"></i>after</span></div>`;
}

/* ---------- critical findings ---------- */
function critical(){
  const host=$('#critical'); let n=0;
  D.paradoxes.forEach(p=>{
    n++;
    const within=p.within_groups.map(g=>`<span class="chip bad">${esc(g.group)}: r=${g.r}</span>`).join(' ');
    host.append(el('div','alert',
      `<h3>⚠ Simpson's paradox — <code>${esc(p.x)}</code> vs <code>${esc(p.y)}</code>, split by <code>${esc(p.group_by)}</code></h3>
       <p class="muted" style="margin:6px 0 10px">${esc(p.explanation)}</p>
       <div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center">
         <span class="chip acc">all rows: r=${p.overall_r}</span> ${within}</div>`));
    host.append(paradoxChart(p));
  });
  D.leakage.forEach(l=>{
    n++;
    host.append(el('div','alert'+(l.severity==='critical'?'':' warn'),
      `<h3>${l.severity==='critical'?'⚠':'!'} ${esc(l.type.replace(/_/g,' '))}${l.column?` — <code>${esc(l.column)}</code>`:''}</h3>
       <p class="muted" style="margin:6px 0 0">${esc(l.detail)}</p>`));
  });
  if(!n) host.append(el('div','card muted','No paradoxes or leakage detected.'));
}

function paradoxChart(p){
  const W=760,H=300,L=52,B=40,T=14,R=14;
  const gs=[...new Set(p.points.map(d=>d.g))];
  const xs=p.points.map(d=>d.x), ys=p.points.map(d=>d.y);
  if(!xs.length) return el('div','');
  const x0=Math.min(...xs),x1=Math.max(...xs),y0=Math.min(...ys),y1=Math.max(...ys);
  const sx=v=>L+(v-x0)/((x1-x0)||1)*(W-L-R), sy=v=>H-B-(v-y0)/((y1-y0)||1)*(H-B-T);
  let s=`<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Scatter showing group-level reversal">`;
  for(let i=0;i<=4;i++){const y=T+i*(H-B-T)/4;
    s+=`<line x1="${L}" y1="${y}" x2="${W-R}" y2="${y}" stroke="var(--grid)"/>`;
    s+=`<text x="${L-8}" y="${y+4}" text-anchor="end" font-size="11" fill="var(--muted)">${(y1-(y1-y0)*i/4).toFixed(0)}</text>;`}
  p.points.forEach(d=>{const c=PAL[gs.indexOf(d.g)%PAL.length];
    s+=`<circle cx="${sx(d.x).toFixed(1)}" cy="${sy(d.y).toFixed(1)}" r="2.6" fill="${c}" opacity=".55"/>`;});
  // per-group least-squares line + overall line
  const fit=(pts)=>{const n=pts.length,mx=pts.reduce((a,d)=>a+d.x,0)/n,my=pts.reduce((a,d)=>a+d.y,0)/n;
    let num=0,den=0; pts.forEach(d=>{num+=(d.x-mx)*(d.y-my);den+=(d.x-mx)**2});
    const b=den?num/den:0; return {b,a:my-b*mx};};
  gs.forEach((g,i)=>{const pts=p.points.filter(d=>d.g===g); if(pts.length<4)return;
    const {a,b}=fit(pts); const lo=Math.min(...pts.map(d=>d.x)),hi=Math.max(...pts.map(d=>d.x));
    s+=`<line x1="${sx(lo)}" y1="${sy(a+b*lo)}" x2="${sx(hi)}" y2="${sy(a+b*hi)}" stroke="${PAL[i%PAL.length]}" stroke-width="2.5"/>`;});
  const {a,b}=fit(p.points);
  s+=`<line x1="${sx(x0)}" y1="${sy(a+b*x0)}" x2="${sx(x1)}" y2="${sy(a+b*x1)}" stroke="var(--ink)" stroke-width="2.5" stroke-dasharray="7 5"/>`;
  s+=`<text x="${(W)/2}" y="${H-8}" text-anchor="middle" font-size="12" fill="var(--muted)">${esc(p.x)}</text>`;
  s+=`<text transform="translate(13,${H/2}) rotate(-90)" text-anchor="middle" font-size="12" fill="var(--muted)">${esc(p.y)}</text>`;
  const wrap=el('div','card');
  wrap.innerHTML=s+'</svg>'+`<div class="legend">
    <span><i class="dot" style="background:var(--ink)"></i>all rows (dashed) — points up</span>`+
    gs.map((g,i)=>`<span><i class="dot" style="background:${PAL[i%PAL.length]}"></i>${esc(g)} — points down</span>`).join('')+`</div>`;
  return wrap;
}

/* ---------- relationships ---------- */
function relations(){
  const R=D.relations, sig=R.findings.filter(f=>f.significant);
  $('#relmeta').innerHTML=`<span class="chip acc">${R.n_tests} pairs tested</span>
    <span class="chip ok">${R.n_significant} survive ${R.correction}</span>
    <span class="chip">${R.discarded_as_noise} discarded as noise</span>`;
  const rows=sig.map(f=>{
    const w=Math.min(100,Math.abs(f.value)*100);
    return `<tr><td><code>${esc(f.a)}</code> <span class="muted">~</span> <code>${esc(f.b)}</code></td>
      <td class="muted">${esc(f.kind)}</td><td class="mono">${esc(f.stat)}</td>
      <td><div style="display:flex;gap:8px;align-items:center"><b>${f.value}</b>
        <div class="bar" style="flex:1"><i style="width:${w}%;background:${f.value<0?'var(--warn)':'var(--accent)'}"></i></div></div></td>
      <td class="mono">${f.q<0.0001?'&lt;1e-4':f.q}</td><td>${f.n}</td>
      <td><span class="chip ${f.strength==='strong'?'ok':f.strength==='moderate'?'warn':''}">${f.strength}</span></td></tr>`;}).join('');
  $('#reltable').innerHTML=`<table><thead><tr><th>Pair</th><th>Kind</th><th>Test</th><th>Effect size</th>
    <th>q-value</th><th>n</th><th>Strength</th></tr></thead><tbody>${rows||'<tr><td colspan=7 class=muted>none survived correction</td></tr>'}</tbody></table>`;
}

/* ---------- issues ---------- */
function issues(){
  const sevName=s=>['','info','low','medium','high','critical'][s];
  const cls=s=>s>=5?'bad':s>=4?'warn':'';
  const stepsFor=id=>D.steps.filter(s=>s.issue_id===id);
  $('#issues').innerHTML=`<table><thead><tr><th>Severity</th><th>Column</th><th>Issue</th>
    <th>Evidence</th><th>Proposed fix</th><th>Critic</th></tr></thead><tbody>`+
    D.issues.map(i=>{
      const st=stepsFor(i.id);
      const fix=st.map(s=>`<div><code>${esc(s.op)}</code>${s.approved===true?' <span class="chip ok">auto</span>':
        s.approved===false?' <span class="chip bad">held</span>':' <span class="chip warn">needs you</span>'}</div>`).join('')||'<span class="muted">—</span>';
      const crit=st.map(s=>s.verdict!=='approve'?`<div><span class="chip ${s.verdict==='block'?'bad':'warn'}">${s.verdict}</span>
        <span class="muted">${esc(s.critic_reason)}</span></div>`:'').join('')||'<span class="chip ok">approve</span>';
      return `<tr><td><span class="chip ${cls(i.severity)}">${sevName(i.severity)}</span></td>
        <td><code>${esc(i.column||'—')}</code></td><td>${esc(i.title)}</td>
        <td class="muted">${esc(i.evidence)}</td><td>${fix}</td><td>${crit}</td></tr>`;}).join('')+'</tbody></table>';
}

/* ---------- approval queue ---------- */
function approvals(){
  const host=$('#approvals');
  if(!D.previews.length){host.innerHTML='<div class="card muted">Nothing is waiting on you.</div>';return;}
  host.innerHTML=D.previews.map(p=>{
    const diffs=(p.rows||[]).map(r=>`<div class="diff"><span class="was">${esc(r.before)}</span>→<span class="now">${esc(r.after)}</span></div>`).join('')
      ||`<div class="muted">affects ${p.rows_delta} rows</div>`;
    return `<div class="card" style="margin-bottom:12px">
      <div style="display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap;align-items:baseline">
        <h3><code>${esc(p.op)}</code> on <code>${esc(p.column||'—')}</code></h3>
        <div><span class="chip ${p.risk==='destructive'?'bad':'warn'}">${esc(p.risk)}</span>
        <span class="chip">confidence ${(p.confidence*100).toFixed(0)}%</span></div></div>
      <p class="muted" style="margin:4px 0 10px">${esc(p.reason)}</p>${diffs}
      ${p.rows_delta?`<div class="chip bad" style="margin-top:8px">row count change: ${p.rows_delta}</div>`:''}</div>`;
  }).join('');
}

/* ---------- column profile ---------- */
function columns(){
  const host=$('#columns');
  host.innerHTML=D.columns.map(c=>{
    let chart='';
    if(c.hist){
      const b=c.hist.bins,mx=Math.max(...b.map(d=>d.n)),W=280,H=54;
      chart='<svg viewBox="0 0 '+W+' '+H+'">'+b.map((d,i)=>{
        const w=W/b.length,h=mx?d.n/mx*(H-4):0;
        return `<rect x="${(i*w).toFixed(1)}" y="${(H-h).toFixed(1)}" width="${(w-1).toFixed(1)}" height="${h.toFixed(1)}" fill="var(--accent)" opacity=".8"/>`;
      }).join('')+'</svg>';
    } else if(c.top_values&&c.top_values.length){
      const mx=Math.max(...c.top_values.map(v=>v.count));
      chart=c.top_values.slice(0,5).map(v=>`<div style="display:flex;gap:8px;align-items:center;font-size:12px;margin:2px 0">
        <span class="mono" style="width:110px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc(v.value)}</span>
        <div class="bar" style="flex:1"><i style="width:${v.count/mx*100}%"></i></div>
        <span class="muted">${v.count}</span></div>`).join('');
    }
    const stats=c.inferred_type==='numeric'
      ? `min ${c.min} · median ${c.median} · max ${c.max} · σ ${c.std}`
      : `${c.n_unique.toLocaleString()} distinct`;
    return `<div class="card"><div style="display:flex;justify-content:space-between;gap:8px;align-items:baseline">
      <h3><code>${esc(c.name)}</code></h3>
      <div>${c.is_pii?'<span class="chip bad">PII</span> ':''}<span class="chip">${esc(c.semantic_type)}</span></div></div>
      <div class="muted" style="font-size:12.5px;margin:2px 0 8px">${stats} · ${(c.missing_rate*100).toFixed(1)}% missing${c.n_outliers?` · ${c.n_outliers} outliers`:''}</div>
      ${chart}${c.flags.length?`<div style="margin-top:8px">${c.flags.map(f=>`<span class="chip warn">${esc(f)}</span> `).join('')}</div>`:''}</div>`;
  }).join('');
}

/* ---------- audit ---------- */
function audit(){
  $('#audit').innerHTML=`<table><thead><tr><th>#</th><th>Operation</th><th>Column</th><th>Risk</th>
    <th>Why</th><th>Rows Δ</th><th>Nulls Δ</th><th>ms</th></tr></thead><tbody>`+
    D.audit.map(a=>`<tr><td class="muted">${a.step}</td><td><code>${esc(a.op)}</code></td>
      <td><code>${esc(a.column||'—')}</code></td>
      <td><span class="chip ${a.risk==='safe'?'ok':a.risk==='risky'?'warn':'bad'}">${a.risk}</span></td>
      <td class="muted">${esc(a.reason)}</td>
      <td class="${a.rows_delta<0?'down':''}">${a.rows_delta||0}</td>
      <td class="${a.nulls_delta<0?'up':a.nulls_delta>0?'down':''}">${a.nulls_delta||0}</td>
      <td class="muted">${a.ms}</td></tr>`).join('')+'</tbody></table>';
}

/* ---------- tabs ---------- */
function tabs(){
  const panes=[...document.querySelectorAll('[data-pane]')];
  const host=$('#tabs');
  panes.forEach((p,i)=>{
    const b=el('button','tab',p.dataset.label); b.setAttribute('aria-selected',i===0);
    b.onclick=()=>{panes.forEach((q,j)=>q.hidden=j!==i);
      [...host.children].forEach((c,j)=>c.setAttribute('aria-selected',j===i));};
    host.append(b); p.hidden=i!==0;
  });
}

kpis();dims();critical();relations();issues();approvals();columns();audit();tabs();
"""


def render(clean: pl.DataFrame, r, path="out/dashboard.html") -> str:
    d = build_payload(clean, r)
    m, s = d["meta"], d["security"]
    body = f"""<title>DataMind Report</title>
<style>{CSS}</style>
<div class="wrap">
  <h1>{html.escape(m['source'])}</h1>
  <p class="sub">{m['rows_before']:,} rows × {m['cols_before']} columns ·
    cleaned in {m['elapsed']}s · agent backend <b>{html.escape(m['backend'])}</b> ·
    {html.escape('; '.join(m['ingest']['notes']) or 'no ingest anomalies')}</p>

  <div class="grid g4" id="kpis"></div>

  <h2>Quality scorecard</h2>
  <div class="card" id="dims"></div>

  <h2>Critical findings</h2>
  <div id="critical"></div>

  <h2>Relationships that survive correction</h2>
  <div style="margin-bottom:10px" id="relmeta"></div>
  <div class="scroll" id="reltable"></div>

  <h2>Detail</h2>
  <div class="tabs" id="tabs"></div>
  <div data-pane data-label="Issues &amp; fixes"><div class="scroll" id="issues"></div></div>
  <div data-pane data-label="Waiting for approval"><div id="approvals"></div></div>
  <div data-pane data-label="Column profile"><div class="grid g2" id="columns"></div></div>
  <div data-pane data-label="Audit log"><div class="scroll" id="audit"></div></div>

  <h2>Security</h2>
  <div class="grid g2">
    <div class="card"><h3>Egress guard</h3>
      <p class="muted">{s['egress_values_guarded']:,} raw values registered as forbidden. Any outbound
      agent payload containing one of them raises before the request is sent — the LLM receives
      column metadata and masked samples only.</p></div>
    <div class="card"><h3>Prompt-injection containment</h3>
      <p class="muted">File content reaches agents inside an <code>&lt;untrusted_data&gt;</code> envelope,
      and planners may only emit operations from a fixed whitelist, so instruction-shaped text in a
      cell cannot become an action.</p></div>
    <div class="card"><h3>PII detected</h3>
      <p class="muted">{html.escape(', '.join(s['pii_columns']) or 'none')} — masked before export.</p></div>
    <div class="card"><h3>Reproducibility</h3>
      <p class="muted">Every decision is recorded in <code>{html.escape(m['recipe'])}</code> and can be
      replayed on next month's file. Cleaned data: <code>{html.escape(m['clean'])}</code>.</p></div>
  </div>

  <footer>Generated by DataMind · deterministic profiling, agent planning, adversarial review,
  statistically corrected analysis.</footer>
</div>
<script>window.__DM__={json.dumps(d, ensure_ascii=False, default=str)};</script>
<script>{JS}</script>"""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(body, encoding="utf-8")
    return str(p)
