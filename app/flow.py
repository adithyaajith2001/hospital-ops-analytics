"""Animated pipeline-flow track: replays the latest run, stage by stage, with its real numbers.

Every number comes from logs/run_manifest_latest.json and reports/*.json; nothing is invented.
The animation is a replay of the recorded run (timings scaled down), not a live job.
"""
from __future__ import annotations

import json

from theme import FONT, INK, MUTED


def build_stages(man: dict, metrics: dict, fmetrics: dict, smetrics: dict, n_high: int) -> list[dict]:
    raw = man.get("raw", {})
    enc_rows = sum(v["rows"] for k, v in raw.items() if k.startswith("encounters"))
    raw_mb = sum(v["bytes"] for v in raw.values()) / 1e6
    dq = man.get("data_quality", {})
    quarantined = sum(v.get("quarantined", 0) for v in dq.values())
    cur = man.get("curated", {})
    st = man.get("stages", {})
    ls = metrics.get("long_stay", {})
    chosen = ls.get(ls.get("chosen_model", ""), {}).get("test", {})
    fc = fmetrics.get("network_census", {})
    return [
        {"name": "Raw files", "value": enc_rows, "dec": 0, "unit": "encounters",
         "sub": f"{raw_mb:.0f} MB of Synthea CSV, SHA-256 logged", "secs": st.get("ingest", {}).get("seconds"),
         "log": f"ingest: {len(raw)} files hashed, {enc_rows:,} encounter rows"},
        {"name": "Validate", "value": quarantined, "dec": 0, "unit": "rows quarantined",
         "sub": "schema, timestamps, IDs, duplicates", "secs": st.get("validate", {}).get("seconds"),
         "log": f"validate: {quarantined} rows quarantined with a reason; PII dropped, IDs hashed"},
        {"name": "Stitch spells", "value": cur.get("stays", 0), "dec": 0, "unit": "hospital stays",
         "sub": f"from {cur.get('raw_inpatient_encounters', 0):,} inpatient encounters", "secs": None,
         "log": f"stitch: {cur.get('multi_segment_spells', 0)} transfers merged into single stays"},
        {"name": "Curate", "value": cur.get("census_rows", 0), "dec": 0, "unit": "census rows",
         "sub": "midnight census, KPIs, features", "secs": st.get("curate", {}).get("seconds"),
         "log": "curate: point-in-time features, daily census and Spark SQL KPIs written as Parquet"},
        {"name": "Train models", "value": chosen.get("roc_auc", 0), "dec": 3, "unit": "ROC-AUC, long stay",
         "sub": f"baseline {ls.get('baseline_service_line_rate', {}).get('test', {}).get('roc_auc', 0):.3f}",
         "secs": None, "log": f"train: Spark MLlib logistic regression chosen; PR-AUC {chosen.get('pr_auc', 0):.3f} on test"},
        {"name": "Forecast", "value": fc.get("model_mae", 0), "dec": 2, "unit": "beds MAE, 14 days ahead",
         "sub": f"seasonal-naive {fc.get('baseline_mae', 0):.2f}", "secs": None,
         "log": f"forecast: next 14 days of midnight census; back-test MAE {fc.get('model_mae', 0):.2f} beds"},
        {"name": "Stream replay", "value": smetrics.get("events", 0), "dec": 0, "unit": "events, simulated",
         "sub": f"{smetrics.get('batches', 0)} micro-batches, ~{smetrics.get('latency_median_s', 0)} s latency",
         "secs": smetrics.get("wall_seconds"),
         "log": f"stream: {smetrics.get('events', 0)} admission events replayed through Structured Streaming"},
        {"name": "Worklist", "value": n_high, "dec": 0, "unit": "high long-stay risk",
         "sub": "ranked for discharge planning", "secs": None,
         "log": f"app: {n_high} scored stays in the high band, ready for review"},
    ]


ICONS = [
    '<path d="M6 3h8l4 4v14H6z M14 3v4h4"/><path d="M9 12h6M9 16h6"/>',                       # file
    '<path d="M12 3l7 3v6c0 4-3 7-7 9-4-2-7-5-7-9V6z"/><path d="M9 12l2 2 4-4"/>',            # shield check
    '<path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1"/><path d="M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1"/>',  # link
    '<path d="M12 3l9 5-9 5-9-5z"/><path d="M3 13l9 5 9-5"/>',                                 # layers
    '<path d="M4 19V5M4 19h16"/><path d="M7 15l4-4 3 3 5-6"/>',                                # chart
    '<path d="M3 17l6-6 4 4 8-8"/><path d="M14 7h7v7"/>',                                       # trend
    '<path d="M2 12h3l3-7 4 14 3-7h7"/>',                                                       # pulse
    '<path d="M9 4h6v3H9z"/><path d="M7 5H5v16h14V5h-2"/><path d="M8 12l2 2 5-5"/>',            # clipboard
]
COLORS = ["#0d9488", "#2563eb", "#7c3aed", "#db2777", "#e11d48", "#d97706", "#0891b2", "#16a34a"]

# Node positions on a serpentine trail (viewBox 1000 x 400): row 1 left->right, row 2 right->left.
NODES = [(110, 150), (350, 150), (590, 150), (830, 150), (830, 330), (590, 330), (350, 330), (110, 330)]
TRAIL = "M 30 150 L 830 150 C 975 150, 975 330, 830 330 L 110 330 L 30 330"


def render(stages: list[dict], run_id: str, ok: bool) -> str:
    for i, s in enumerate(stages):
        s["icon"], s["color"] = ICONS[i % len(ICONS)], COLORS[i % len(COLORS)]
        s["x"], s["y"] = NODES[i]
    data = json.dumps(stages)
    return f"""
<link href="https://fonts.googleapis.com/css2?family=Atkinson+Hyperlegible:wght@400;700&display=swap" rel="stylesheet">
<style>
  * {{ box-sizing:border-box; }}
  body {{ margin:0; font-family:{FONT}; color:{INK}; background:transparent; }}
  .wrap {{ background:#fff; border:1px solid #e0e7ff; border-radius:18px; padding:18px 20px 14px; }}
  .top {{ display:flex; justify-content:space-between; align-items:center; gap:12px; flex-wrap:wrap; }}
  .top h2 {{ margin:0; font-size:1.2rem; }}
  .top p {{ margin:3px 0 0; color:{MUTED}; font-size:.9rem; max-width:80ch; }}
  button {{ font:inherit; font-weight:700; color:#fff; border:0; border-radius:10px; padding:9px 18px; cursor:pointer;
           background:linear-gradient(135deg,#0d9488,#4f46e5); }}
  button:hover {{ filter:brightness(1.08); }}
  button:focus-visible {{ outline:3px solid #a5b4fc; outline-offset:2px; }}
  svg.map {{ width:100%; height:auto; display:block; margin-top:6px; }}
  .trail-base {{ fill:none; stroke:#e2e8f0; stroke-width:16; stroke-linecap:round; stroke-linejoin:round; }}
  .trail-dash {{ fill:none; stroke:#f8fafc; stroke-width:2; stroke-dasharray:2 10; stroke-linecap:round; }}
  .trail-lit {{ fill:none; stroke:url(#lit); stroke-width:8; stroke-linecap:round; stroke-linejoin:round; }}
  .node circle.ring {{ fill:#fff; stroke:#cbd5e1; stroke-width:3; transition:stroke .4s, fill .4s; }}
  .node .glyph {{ color:#94a3b8; transition:color .4s; }}
  .node.on circle.ring {{ stroke:var(--c); fill:color-mix(in srgb, var(--c) 12%, white); }}
  .node.on .glyph {{ color:var(--c); }}
  .node .pulse {{ fill:none; stroke:var(--c); stroke-width:3; opacity:0; }}
  .node.hit .pulse {{ animation: pulse 1s ease-out; }}
  @keyframes pulse {{ from {{ r:30; opacity:.8; }} to {{ r:52; opacity:0; }} }}
  .lbl {{ font-size:15px; font-weight:700; fill:{INK}; }}
  .val {{ font-size:22px; font-weight:700; font-variant-numeric:tabular-nums; fill:#94a3b8; transition:fill .4s; }}
  .node.on .val {{ fill:var(--c); }}
  .unit {{ font-size:12px; fill:{MUTED}; }}
  .step {{ font-size:12px; fill:#94a3b8; font-weight:700; }}
  .token circle {{ stroke:#fff; stroke-width:1.5; }}
  .log {{ margin-top:6px; background:#1e1b4b; color:#e0e7ff; border-radius:12px; padding:10px 14px; height:120px; overflow-y:auto;
          font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size:.8rem; line-height:1.55; }}
  .log .t {{ color:#a5b4fc; }} .log .ok {{ color:#5eead4; }}
  .legend {{ display:flex; gap:18px; flex-wrap:wrap; margin-top:8px; font-size:.8rem; color:{MUTED}; align-items:center; }}
  .legend i {{ display:inline-block; width:10px; height:10px; border-radius:50%; margin-right:6px; vertical-align:-1px; }}
</style>
<div class="wrap">
  <div class="top">
    <div><h2>Data journey: from raw records to the discharge worklist</h2>
      <p>Each marker on the trail is a batch of records moving through the pipeline, like a patient moving through a hospital.
      Replay of run {run_id} {'(completed)' if ok else '(failed: see the Data quality tab)'}; times are scaled down.</p></div>
    <button id="replay" type="button">Replay run</button>
  </div>
  <svg class="map" id="map" viewBox="0 0 1000 470" role="img" aria-label="Pipeline trail with eight stages">
    <defs>
      <linearGradient id="lit" gradientUnits="userSpaceOnUse" x1="0" y1="0" x2="1000" y2="0">
        <stop offset="0" stop-color="#0d9488"/><stop offset=".5" stop-color="#4f46e5"/><stop offset="1" stop-color="#e11d48"/>
      </linearGradient>
    </defs>
    <path class="trail-base" d="{TRAIL}"/>
    <path class="trail-dash" d="{TRAIL}"/>
    <path class="trail-lit" id="lit-path" d="{TRAIL}"/>
    <path d="M 22 330 l 14 -9 v 18 z" fill="#94a3b8"/>
    <g id="nodes"></g>
    <g id="tokens"></g>
  </svg>
  <div class="log" id="log" aria-live="polite"></div>
  <div class="legend"><span><i style="background:#0d9488"></i>record batch on the move</span>
    <span>Ring lights up when a stage finishes</span><span>Numbers come from the run manifest and model reports</span></div>
</div>
<script>
const S = {data};
const NS = 'http://www.w3.org/2000/svg';
const path = document.getElementById('lit-path'), L = path.getTotalLength();
const nodesG = document.getElementById('nodes'), tokG = document.getElementById('tokens'), log = document.getElementById('log');
const reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
// arc-length position of each node on the trail
const stops = S.map(s => {{ let best = 0, bd = 1e9; for (let l = 0; l <= L; l += 2) {{ const p = path.getPointAtLength(l);
  const d = (p.x - s.x) ** 2 + (p.y - s.y) ** 2; if (d < bd) {{ bd = d; best = l; }} }} return best; }});
function fmt(v, d) {{ return Number(v).toLocaleString('en-IN', {{minimumFractionDigits:d, maximumFractionDigits:d}}); }}
function el(tag, attrs, parent) {{ const e = document.createElementNS(NS, tag); for (const k in attrs) e.setAttribute(k, attrs[k]); parent && parent.appendChild(e); return e; }}
function buildNodes() {{
  nodesG.innerHTML = '';
  S.forEach((s, i) => {{
    const g = el('g', {{class:'node', id:'n' + i, transform:`translate(${{s.x}},${{s.y}})`}}, nodesG);
    g.style.setProperty('--c', s.color);
    el('circle', {{class:'pulse', r:30}}, g);
    el('circle', {{class:'ring', r:28}}, g);
    const ic = el('g', {{class:'glyph', transform:'translate(-12,-12)', fill:'none', stroke:'currentColor', 'stroke-width':2,
                       'stroke-linecap':'round', 'stroke-linejoin':'round'}}, g); ic.innerHTML = s.icon;
    const above = s.y < 240, ty = above ? -114 : 48;
    const t1 = el('text', {{class:'step', x:0, y:ty, 'text-anchor':'middle'}}, g); t1.textContent = 'Step ' + (i + 1);
    const t2 = el('text', {{class:'lbl', x:0, y:ty + 18, 'text-anchor':'middle'}}, g); t2.textContent = s.name;
    const t3 = el('text', {{class:'val', id:'v' + i, x:0, y:ty + 42, 'text-anchor':'middle'}}, g); t3.textContent = '0';
    const t4 = el('text', {{class:'unit', x:0, y:ty + 58, 'text-anchor':'middle'}}, g); t4.textContent = s.unit;
  }});
}}
// patient-style markers: a head and a body, coloured by how far along the trail they are
function makeToken() {{
  const g = el('g', {{class:'token'}}, tokG);
  el('circle', {{r:7, cy:-2, fill:'#0d9488'}}, g);
  el('circle', {{r:3.2, cy:-4.5, fill:'#fff', stroke:'none'}}, g);
  el('path', {{d:'M -3.6 3 q 3.6 -4.5 7.2 0', stroke:'#fff', 'stroke-width':1.6, fill:'none'}}, g);
  return g;
}}
const MIX = ['#0d9488', '#4f46e5', '#e11d48'];
function colorAt(f) {{ return f < .5 ? MIX[0] : (f < .8 ? MIX[1] : MIX[2]); }}
let frontier = 0, target = 0, tokens = [], raf = null, timers = [], last = 0;
function setLit(len) {{ path.style.strokeDasharray = L; path.style.strokeDashoffset = L - len; }}
function write(line, cls) {{ const p = document.createElement('div');
  p.innerHTML = `<span class="t">${{new Date().toTimeString().slice(0, 8)}}</span> <span class="${{cls || ''}}">${{line}}</span>`;
  log.appendChild(p); log.scrollTop = log.scrollHeight; }}
function count(i, s, ms) {{
  const e = document.getElementById('v' + i);
  if (reduce) {{ e.textContent = fmt(s.value, s.dec); return; }}
  const t0 = performance.now();
  (function step(t) {{ const k = Math.min(1, (t - t0) / ms), q = 1 - Math.pow(1 - k, 3);
    e.textContent = fmt(s.value * q, s.dec); if (k < 1) requestAnimationFrame(step); }})(t0);
}}
function tick(t) {{
  const dt = Math.min(50, t - (last || t)); last = t;
  if (frontier < target) frontier = Math.min(target, frontier + dt * 0.45);
  setLit(frontier);
  const span = Math.max(frontier, 1);
  tokens.forEach(tk => {{
    tk.pos += dt * tk.speed;
    if (tk.pos > span) tk.pos = 0;
    const p = path.getPointAtLength(Math.min(tk.pos, L));
    tk.g.setAttribute('transform', `translate(${{p.x}},${{p.y}})`);
    tk.g.firstChild.setAttribute('fill', colorAt(tk.pos / L));
    tk.g.style.opacity = frontier > 5 ? 1 : 0;
  }});
  raf = requestAnimationFrame(tick);
}}
function run() {{
  timers.forEach(clearTimeout); timers = []; cancelAnimationFrame(raf); last = 0;
  buildNodes(); tokG.innerHTML = ''; log.innerHTML = ''; frontier = 0; target = 0; setLit(0);
  tokens = reduce ? [] : Array.from({{length: 12}}, (_, k) => ({{g: makeToken(), pos: -k * 70, speed: 0.10 + (k % 3) * 0.015}}));
  write('run started', 'ok');
  let t = 300;
  S.forEach((s, i) => {{
    const dwell = reduce ? 0 : Math.min(1800, 900 + (s.secs || 0) * 16);
    timers.push(setTimeout(() => {{ target = stops[i]; }}, t));
    timers.push(setTimeout(() => {{
      const n = document.getElementById('n' + i); n.classList.add('on', 'hit'); count(i, s, 700); write(s.log);
      setTimeout(() => n.classList.remove('hit'), 1000);
    }}, reduce ? 0 : t + Math.max(300, (stops[i] - (i ? stops[i - 1] : 0)) / 0.45)));
    t += dwell;
  }});
  timers.push(setTimeout(() => {{ target = L; write('run complete: worklist ready for the bed meeting', 'ok'); }}, reduce ? 0 : t + 1200));
  if (reduce) {{ setLit(L); S.forEach((s, i) => {{ document.getElementById('n' + i).classList.add('on'); count(i, s, 0); }}); }}
  else raf = requestAnimationFrame(tick);
}}
document.getElementById('replay').addEventListener('click', run);
run();
</script>
"""
