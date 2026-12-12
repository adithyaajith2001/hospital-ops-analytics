"""Visual theme: white panels on a calm indigo-teal gradient; motion only inside the pipeline trail.

Palette: deep indigo ink, a teal primary, indigo and coral secondaries and an amber highlight,
on a dawn-sky background. One typeface, Atkinson Hyperlegible (designed by the Braille Institute
for legibility). Chart colours come from a colour-vision-deficiency-validated categorical order
and are fixed per service line, so a filter never repaints a line.
"""
from __future__ import annotations

import plotly.graph_objects as go
import plotly.io as pio

INK = "#1e1b4b"        # deep indigo ink
MUTED = "#475569"
SURFACE = "#ffffff"
HAIRLINE = "rgba(99,102,241,.18)"
TEAL = "#0d9488"
INDIGO = "#4f46e5"
CORAL = "#f43f5e"
AMBER = "#f59e0b"
ACCENT = TEAL
ACCENT_SOFT = "#ccfbf1"
PAPER = "#eef2ff"

# Value-kind tags (OBSERVED / ESTIMATE / PREDICTION / SIMULATED)
TAG = {"OBSERVED": "#2563eb", "ESTIMATE": "#b45309", "PREDICTION": "#7c3aed", "SIMULATED": "#475569"}

# Fixed categorical order (validated light-mode palette), one slot per service line.
SERVICE_LINE_COLORS = {
    "Behavioural Health": "#257de0",
    "Oncology": "#f47230",
    "Surgery": "#00b894",
    "Cardiology": "#f2a600",
    "Critical Care": "#ee7fac",
    "General Medicine": "#008a17",
    "Transplant": "#6a4ce2",
}
FONT = "Atkinson Hyperlegible, system-ui, -apple-system, Segoe UI, sans-serif"


def register_plotly_template() -> None:
    t = go.layout.Template()
    t.data.bar = [go.Bar(marker_line_color=SURFACE, marker_line_width=1.5)]
    t.layout = go.Layout(
        font=dict(family=FONT, color=INK, size=13),
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="#ffffff",
        colorway=list(SERVICE_LINE_COLORS.values()),
        title=dict(font=dict(size=15, color=INK), x=0, xanchor="left"),
        xaxis=dict(gridcolor="rgba(99,102,241,.10)", linecolor="rgba(99,102,241,.25)", zeroline=False),
        yaxis=dict(gridcolor="rgba(99,102,241,.10)", linecolor="rgba(99,102,241,.25)", zeroline=False),
        legend=dict(font=dict(color=MUTED, size=12), bgcolor="rgba(0,0,0,0)"),
        hoverlabel=dict(bgcolor=SURFACE, bordercolor="#c7d2fe", font=dict(family=FONT, color=INK)),
        margin=dict(l=48, r=16, t=48, b=40), bargap=0.25,
    )
    pio.templates["ward"] = t
    pio.templates.default = "plotly_white+ward"


GLASS = ("background: #ffffff; border: 1px solid #e0e7ff; box-shadow: 0 8px 24px rgba(30,27,75,.07);")

CSS = f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=Atkinson+Hyperlegible:wght@400;700&display=swap');
html, body, [class*="css"], .stApp, .stMarkdown, button, input, textarea, select {{ font-family: {FONT} !important; }}
html, body {{ background: linear-gradient(160deg, #eef2ff 0%, #f0fdfa 55%, #fdf2f8 100%) fixed; }}
.stApp, [data-testid="stAppViewContainer"], [data-testid="stMain"], .main, [data-testid="stHeader"] {{ background: transparent !important; }}
.stApp {{ color: {INK}; }}
.block-container {{ padding-top: 2.2rem; max-width: 1300px; }}
h1, h2, h3 {{ color: {INK}; letter-spacing: -0.01em; }}
h2 {{ font-size: 1.35rem !important; }}
h3 {{ font-size: 1.1rem !important; }}

/* sidebar as a glass column */
section[data-testid="stSidebar"], [data-testid="stSidebarContent"] {{
  background: linear-gradient(180deg, #e0e7ff 0%, #ccfbf1 100%) !important; }}
section[data-testid="stSidebar"] {{ border-right: 1px solid #c7d2fe; }}
[data-testid="stSidebarContent"] h3 {{ color: {INK}; }}
[data-testid="stSidebar"] [data-baseweb="select"] > div, [data-testid="stSidebar"] [data-baseweb="input"] > div {{
  background: rgba(255,255,255,.85); border-color: #a5b4fc; }}

/* header board: glass with a teal-indigo-coral edge */
.board {{ {GLASS} border-radius: 18px; padding: 20px 24px; margin-bottom: 14px; position: relative; overflow: hidden; }}
.board::before {{ content: ""; position: absolute; left: 0; top: 0; bottom: 0; width: 7px;
  background: linear-gradient(180deg, {TEAL}, {INDIGO} 55%, {CORAL}); }}
.board h1 {{ font-size: 1.9rem; margin: 0 0 6px 0; line-height: 1.15;
  background: linear-gradient(90deg, {INK}, {INDIGO}); -webkit-background-clip: text; background-clip: text; color: transparent; }}
.board p {{ margin: 0 0 12px; color: {MUTED}; max-width: 72ch; }}
.board-status {{ display: flex; flex-wrap: wrap; gap: 8px; }}
.chip {{ display: inline-flex; align-items: center; gap: 7px; border-radius: 999px; padding: 5px 12px; font-size: .86rem;
  color: {INK}; background: rgba(238,242,255,.9); border: 1px solid #c7d2fe; white-space: nowrap; }}
.chip.teal {{ background: #ccfbf1; border-color: #5eead4; }}
.chip.coral {{ background: #ffe4e6; border-color: #fda4af; }}
.chip.amber {{ background: #fef3c7; border-color: #fcd34d; }}
.chip b {{ font-variant-numeric: tabular-nums; }}
.dot {{ width: 9px; height: 9px; border-radius: 50%; background: #16a34a; position: relative; }}
.dot.bad {{ background: #dc2626; }}
.dot::after {{ content: ""; position: absolute; inset: -4px; border-radius: 50%; border: 2px solid #16a34a;
  opacity: 0; animation: ping 2.4s ease-out infinite; }}
.dot.bad::after {{ border-color: #dc2626; }}
@keyframes ping {{ 0% {{ transform: scale(.6); opacity: .7; }} 100% {{ transform: scale(1.8); opacity: 0; }} }}

/* tabs: a glass pill bar; the active tab gets the brand gradient (Streamlit 1.68 markup) */
.stTabs [role="tablist"] {{ {GLASS} border-radius: 14px; padding: 6px; gap: 4px; border-bottom: none; }}
.stTabs [role="tablist"] > div:not([role="tab"]) {{ display: none; }}
.stTabs [role="tab"] {{ padding: 8px 14px; border-radius: 10px; color: {MUTED}; font-weight: 700; height: auto;
  border: 0; transition: background .2s, color .2s; }}
.stTabs [role="tab"]:hover {{ background: rgba(224,231,255,.8); color: {INK}; }}
.stTabs [role="tab"][aria-selected="true"] {{ color: #fff !important; background: linear-gradient(135deg, {TEAL}, {INDIGO}); }}
.stTabs [role="tab"][aria-selected="true"] p {{ color: #fff !important; }}
[data-testid="stTabPanel"] {{ {GLASS} border-radius: 18px; padding: 20px 22px !important; margin-top: 12px; }}

/* buttons */
.stButton > button {{ background: linear-gradient(135deg, {TEAL}, {INDIGO}); color: #fff; border: 0; border-radius: 10px; font-weight: 700; }}
.stButton > button:hover {{ filter: brightness(1.08); color: #fff; }}

/* KPI tiles: colour stripe by value kind */
.kpis {{ display: grid; grid-template-columns: repeat(5, minmax(0, 1fr)); gap: 12px; margin: 4px 0 16px; }}
.kpi {{ background: #ffffff; border: 1px solid #e0e7ff; border-radius: 14px; padding: 12px 14px 12px 16px;
  position: relative; overflow: hidden; transition: transform .2s; }}
.kpi::before {{ content: ""; position: absolute; left: 0; top: 0; bottom: 0; width: 5px; background: var(--k); }}
.kpi:hover {{ transform: translateY(-2px); }}
.kpi .k-label {{ font-size: .86rem; color: {MUTED}; display: flex; flex-direction: column; align-items: flex-start; gap: 6px; }}
.kpi .k-value {{ font-size: 1.75rem; font-weight: 700; color: {INK}; font-variant-numeric: tabular-nums; line-height: 1.2; margin-top: 6px; }}
.kpi .k-help {{ font-size: .8rem; color: {MUTED}; margin-top: 2px; }}
.tag {{ color: #fff; border-radius: 5px; padding: 1px 7px; font-size: .68rem; font-weight: 700; }}
.note {{ background: linear-gradient(135deg, rgba(204,251,241,.95), rgba(224,231,255,.95)); border: 1px solid #a5f3fc;
  border-radius: 14px; padding: 12px 16px; color: {INK}; }}

[data-testid="stMetric"] {{ background: rgba(255,255,255,.9); border: 1px solid #e0e7ff; border-radius: 12px; padding: 10px 14px; }}
@media (max-width: 900px) {{ .kpis {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }} }}
@media (prefers-reduced-motion: reduce) {{ .dot::after {{ animation: none; }} .kpi {{ transition: none; }} }}
</style>
"""

KIND_STRIPE = {"OBSERVED": "#2563eb", "ESTIMATE": "#f59e0b", "PREDICTION": "#7c3aed", "SIMULATED": "#64748b"}


def tag(kind: str) -> str:
    return f"<span class='tag' style='background:{TAG[kind]}'>{kind}</span>"


def kpi_grid(items: list[dict]) -> str:
    """items: dicts with label, value, kind, help."""
    cells = []
    for it in items:
        cells.append(
            f"<div class='kpi' style='--k:{KIND_STRIPE[it['kind']]}'><div class='k-label'>{tag(it['kind'])}"
            f"<span>{it['label']}</span></div><div class='k-value'>{it['value']}</div>"
            f"<div class='k-help'>{it.get('help') or '&nbsp;'}</div></div>")
    return "<div class='kpis'>" + "".join(cells) + "</div>"
