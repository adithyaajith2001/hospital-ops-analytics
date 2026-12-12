"""Line-art backdrop for the empty margins of the page.

Fixed behind the app at low opacity: a heartbeat line along the top, a hospital skyline with an
ambulance and walking figures along the bottom, and medical icons drifting up the side margins.
Content panels are opaque white, so the drawings show only in the free space around them.
Thin strokes, two colours, no fills beyond hints: professional rather than cartoon.
Motion stops when the viewer has reduced motion switched on.
"""
from __future__ import annotations

import random

STROKE = "#6366f1"   # indigo
TEAL = "#0d9488"
RED = "#e11d48"


def _ecg() -> str:
    beat = "l40 0 l8 -14 l8 14 l14 0 l6 10 l10 -58 l10 70 l8 -22 l12 0 l10 -10 l12 10 l42 0"
    path = "M0 40 " + " ".join([beat] * 12)
    return f"""
<svg class="bd-top" viewBox="0 0 2160 70" preserveAspectRatio="none" aria-hidden="true">
  <path d="{path}" fill="none" stroke="{TEAL}" stroke-width="2" stroke-linejoin="round" opacity=".22"/>
  <path class="ecg" d="{path}" fill="none" stroke="{TEAL}" stroke-width="2.5" stroke-linejoin="round" stroke-linecap="round"/>
</svg>"""


def _walker(dur: int, delay: int, direction: int, color: str) -> str:
    cls = "bd-walk-r" if direction == 1 else "bd-walk-l"
    flip = "" if direction == 1 else " scale(-1,1)"
    return f"""
  <g class="{cls}" style="animation-duration:{dur}s;animation-delay:{delay}s"><g transform="translate(0,182){flip}">
    <g fill="none" stroke="{color}" stroke-width="2.2" stroke-linecap="round">
      <circle cx="0" cy="-40" r="5"/>
      <line x1="0" y1="-34" x2="0" y2="-16"/>
      <g class="bd-limb a"><line x1="0" y1="-30" x2="0" y2="-20"/></g>
      <g class="bd-limb b"><line x1="0" y1="-30" x2="0" y2="-20"/></g>
      <g class="bd-limb b"><line x1="0" y1="-16" x2="0" y2="0"/></g>
      <g class="bd-limb a"><line x1="0" y1="-16" x2="0" y2="0"/></g>
    </g>
  </g></g>"""


def _skyline() -> str:
    rnd = random.Random(8)
    blocks, x = [], 0
    while x < 1600:
        w, h = rnd.randint(40, 90), rnd.randint(40, 110)
        if x > 1330:               # leave room for the hospital on the right
            break
        blocks.append(f'<rect x="{x}" y="{182 - h}" width="{w}" height="{h}" rx="2"/>')
        for wy in range(182 - h + 10, 172, 16):
            for wx in range(x + 8, x + w - 8, 14):
                if rnd.random() < .35:
                    blocks.append(f'<line x1="{wx}" y1="{wy}" x2="{wx + 6}" y2="{wy}"/>')
        x += w + rnd.randint(6, 20)
    hx = 1390   # hospital sits in the right-hand margin, where it stays visible
    hospital = (f'<rect x="{hx}" y="40" width="190" height="142" rx="3"/>'
                f'<rect x="{hx + 60}" y="140" width="70" height="42" rx="2"/><line x1="{hx + 95}" y1="140" x2="{hx + 95}" y2="182"/>'
                f'<rect x="{hx + 71}" y="6" width="48" height="48" rx="8" stroke="{RED}"/>'
                f'<path d="M{hx + 95} 16 v28 M{hx + 81} 30 h28" stroke="{RED}" stroke-width="5" stroke-linecap="round"/>'
                + "".join(f'<rect x="{hx + 16 + c * 34}" y="{62 + r * 24}" width="20" height="12" rx="2"/>'
                          for r in range(3) for c in range(5)))
    return "".join(blocks) + hospital


def _ambulance() -> str:
    return f"""
  <g class="bd-drive" style="animation-duration:22s"><g transform="translate(0,198)" fill="none" stroke="{STROKE}" stroke-width="2.2" stroke-linejoin="round">
    <rect x="-96" y="-40" width="64" height="32" rx="5"/>
    <path d="M-32 -30 h16 q8 0 11 8 l5 12 v2 h-32z"/>
    <path d="M-27 -26 h10 q4 0 6 5 l2 6 h-18z" stroke-width="1.6"/>
    <path d="M-68 -32 v16 M-76 -24 h16" stroke="{RED}" stroke-width="3" stroke-linecap="round"/>
    <rect class="bd-siren" x="-80" y="-47" width="14" height="6" rx="2" stroke="{RED}"/>
    <circle cx="-76" cy="-6" r="7"/><circle cx="-18" cy="-6" r="7"/>
  </g></g>"""


ICONS = {
    "cross": '<path d="M9 3h6v6h6v6h-6v6H9v-6H3V9h6z"/>',
    "heart": '<path d="M12 20s-7-4.5-7-10a4 4 0 0 1 7-2.6A4 4 0 0 1 19 10c0 5.5-7 10-7 10z"/>',
    "pill": '<rect x="3" y="8" width="18" height="8" rx="4"/><line x1="12" y1="8" x2="12" y2="16"/>',
    "steth": '<path d="M6 3v6a4 4 0 0 0 8 0V3"/><path d="M10 13v3a4 4 0 0 0 8 0v-2"/><circle cx="18" cy="12" r="2"/>',
    "pulse": '<path d="M2 12h4l3-7 4 14 3-7h6"/>',
    "drop": '<path d="M12 3s6 7 6 11a6 6 0 0 1-12 0c0-4 6-11 6-11z"/>',
}


def _floaters(side: str) -> str:
    rnd = random.Random(1 if side == "left" else 2)
    names = list(ICONS)
    out = []
    for i in range(7):
        name = names[(i + (0 if side == "left" else 3)) % len(names)]
        left = rnd.randint(10, 70)
        size = rnd.randint(22, 34)
        dur = rnd.randint(26, 40)
        delay = -rnd.uniform(0, dur)
        col = STROKE if i % 2 else TEAL
        out.append(f'<svg class="bd-float" style="left:{left}%;width:{size}px;height:{size}px;'
                   f'animation-duration:{dur}s;animation-delay:{delay:.1f}s" viewBox="0 0 24 24" fill="none" '
                   f'stroke="{col}" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">{ICONS[name]}</svg>')
    return f'<div class="bd-side bd-{side}">' + "".join(out) + "</div>"


def backdrop_html() -> str:
    walkers = "".join([_walker(40, 0, 1, TEAL), _walker(52, -20, -1, STROKE), _walker(46, -34, 1, STROKE),
                       _walker(58, -10, -1, TEAL)])
    return f"""
<div class="bd" aria-hidden="true">
  {_ecg()}
  {_floaters("left")}{_floaters("right")}
  <svg class="bd-bottom" viewBox="0 0 1600 210" preserveAspectRatio="xMidYMax slice">
    <g fill="none" stroke="{STROKE}" stroke-width="1.6" opacity=".55">{_skyline()}</g>
    <line x1="0" y1="183" x2="1600" y2="183" stroke="{STROKE}" stroke-width="1.6" opacity=".5"/>
    <line x1="0" y1="206" x2="1600" y2="206" stroke="{STROKE}" stroke-width="1.2" stroke-dasharray="24 18" opacity=".35"/>
    {walkers}
    {_ambulance()}
  </svg>
</div>"""


BACKDROP_CSS = """
<style>
.bd { position: fixed; inset: 0; z-index: -1; pointer-events: none; }
.bd-top { position: absolute; left: 0; top: 0; width: 100%; height: 56px; opacity: .7; }
.bd-bottom { position: absolute; left: 0; bottom: 0; width: 100%; height: 210px; opacity: .55; }
.bd-side { position: absolute; top: 60px; bottom: 210px; width: 7vw; overflow: hidden; opacity: .32; }
.bd-left { left: 300px; }   /* just right of the sidebar */
.bd-right { right: 0; }
.bd-float { position: absolute; bottom: -40px; animation: bd-rise linear infinite; }
@keyframes bd-rise { from { transform: translateY(0) rotate(0deg); } to { transform: translateY(-110vh) rotate(25deg); } }
.bd .ecg { stroke-dasharray: 260 2400; animation: bd-ecg 6s linear infinite; }
@keyframes bd-ecg { from { stroke-dashoffset: 2660; } to { stroke-dashoffset: 0; } }
.bd * { transform-box: fill-box; }
.bd-walk-r, .bd-drive { animation: bd-r linear infinite; }
.bd-walk-l { animation: bd-l linear infinite; }
@keyframes bd-r { from { transform: translateX(-120px); } to { transform: translateX(1720px); } }
@keyframes bd-l { from { transform: translateX(1720px); } to { transform: translateX(-120px); } }
.bd-limb { transform-origin: 50% 0; }
.bd-limb.a { animation: bd-swing .8s ease-in-out infinite alternate; }
.bd-limb.b { animation: bd-swing .8s ease-in-out infinite alternate-reverse; }
@keyframes bd-swing { from { transform: rotate(28deg); } to { transform: rotate(-28deg); } }
.bd-siren { animation: bd-blink .6s steps(1) infinite; }
@keyframes bd-blink { 50% { opacity: .1; } }
@media (prefers-reduced-motion: reduce) { .bd * { animation: none !important; } }
</style>
"""
