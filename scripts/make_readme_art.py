#!/usr/bin/env python3
"""Generate the README and docs-site art from data already in the repository.

Outputs (committed, so GitHub renders them without running anything):
  docs/assets/flow.svg                  five-stage flow figure (README, docs site, docs/02)
  docs/assets/demo_eyeriss_layers.gif   the routed Eyeriss layout built up one layer at a time,
                                        composited from the same per-layer masks and the same
                                        screen blend as the web viewer (docs/viewer_data/)
  docs/assets/social_preview.png        1280 x 640 card for GitHub's social preview and og:image
  docs/assets/readme/btn_*.svg          README call-to-action buttons

Usage:
  python3 scripts/make_readme_art.py            # all outputs (needs Pillow + numpy)
  python3 scripts/make_readme_art.py --svg-only # flow figure and buttons only (no dependencies)
"""
from __future__ import annotations

import argparse
import json
import os
from typing import List, Tuple

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASSETS = os.path.join(REPO, "docs", "assets")
VIEWER_DATA = os.path.join(REPO, "docs", "viewer_data")

FONT = "Inter, -apple-system, 'Segoe UI', Helvetica, Arial, sans-serif"
DEJAVU = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
DEJAVU_B = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"

# Site "silicon" palette (scripts/build_docs_site.py): stays dark on light and dark pages.
BG, CARD = "#07090b", "#0d1117"
TEXT, MUTED, DIM = "#f4f5f7", "#a3acb8", "#6b7380"
GOLD, GOLD_HI, CYAN, GREEN = "#e8b53d", "#f3c862", "#5cc8d8", "#56c98f"


def text_width(s: str, size: float, bold: bool = False) -> float:
    """Width in px. DejaVu runs wider than the browser's sans fonts, so layouts stay safe."""
    try:
        from PIL import ImageFont
        f = ImageFont.truetype(DEJAVU_B if bold else DEJAVU, int(round(size * 4)))
        return f.getlength(s) / 4.0
    except Exception:
        return len(s) * size * (0.64 if bold else 0.58)


def esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def t(x, y, s, size=13, fill=MUTED, weight=400, anchor="start", ls=None, opacity=None):
    extra = f' letter-spacing="{ls}"' if ls else ""
    extra += f' fill-opacity="{opacity}"' if opacity is not None else ""
    return (f'<text x="{x:.1f}" y="{y:.1f}" font-family="{FONT}" font-size="{size}" '
            f'font-weight="{weight}" fill="{fill}" text-anchor="{anchor}"{extra}>{esc(s)}</text>')


# --------------------------------------------------------------------------- flow figure
W, H = 1100, 548
CW, GAP, X0, Y0, CH = 178, 40, 25, 112, 262


def card_x(i: int) -> float:
    return X0 + i * (CW + GAP)


def icon_sim(bx, by):
    o = [t(bx, by + 16, "clk", 11.5, DIM), t(bx, by + 46, "data", 11.5, DIM)]
    pts, x, hi = [], bx + 34, False
    while x < bx + 146:
        y = by + 6 if hi else by + 18
        pts += [f"{x:.0f},{y}", f"{min(x + 14, bx + 146):.0f},{y}"]
        x += 14
        hi = not hi
    o.append(f'<polyline points="{" ".join(pts)}" fill="none" stroke="{CYAN}" stroke-width="1.6"/>')
    vals = ["3A", "07", "00", "5F"]
    for k, v in enumerate(vals):
        x0 = bx + 34 + k * 28
        o.append(f'<path d="M{x0} {by+42} l4 -7 h20 l4 7 l-4 7 h-20 z" fill="{GOLD}" fill-opacity="0.10" '
                 f'stroke="{GOLD}" stroke-width="1.2"/>')
        o.append(t(x0 + 14, by + 46, v, 10, GOLD_HI, 600, "middle"))
    o.append(f'<rect x="{bx+70}" y="{by+62}" width="76" height="22" rx="11" fill="{GREEN}" fill-opacity="0.14" '
             f'stroke="{GREEN}" stroke-opacity="0.7"/>')
    o.append(f'<path d="M{bx+82} {by+73} l4 4 l8 -9" fill="none" stroke="{GREEN}" stroke-width="2" '
             f'stroke-linecap="round" stroke-linejoin="round"/>')
    o.append(t(bx + 100, by + 77.5, "PASS", 11.5, GREEN, 700))
    return "".join(o)


def icon_harden(bx, by):
    o = [f'<rect x="{bx+2}" y="{by+4}" width="72" height="72" rx="4" fill="{GOLD}" fill-opacity="0.08" '
         f'stroke="{GOLD}" stroke-width="1.5"/>']
    for r in range(8):
        y = by + 12 + r * 8
        col = CYAN if r % 2 else GOLD
        o.append(f'<line x1="{bx+9}" y1="{y}" x2="{bx+67}" y2="{y}" stroke="{col}" stroke-opacity="0.45" '
                 f'stroke-width="3" stroke-dasharray="{5 + r % 3} 2"/>')
    for k in range(5):
        o.append(f'<rect x="{bx}" y="{by+12+k*13}" width="5" height="5" fill="{GOLD_HI}"/>')
        o.append(f'<rect x="{bx+71}" y="{by+12+k*13}" width="5" height="5" fill="{GOLD_HI}"/>')
    for k, op in enumerate((0.35, 0.6, 1.0)):
        x, y = bx + 92 + k * 9, by + 10 + k * 9
        o.append(f'<rect x="{x}" y="{y}" width="38" height="38" rx="3" fill="{CARD}" stroke="{GOLD}" '
                 f'stroke-opacity="{op}" stroke-width="1.4"/>')
    o.append(f'<path d="M{bx+80} {by+40} h8" stroke="{MUTED}" stroke-width="1.4" marker-end="url(#ah)"/>')
    o.append(t(bx + 129, by + 86, "× N", 15, GOLD_HI, 700, "middle"))
    return "".join(o)


def icon_assemble(bx, by):
    o = [f'<rect x="{bx+1}" y="{by+2}" width="144" height="84" rx="3" fill="none" stroke="{MUTED}" '
         f'stroke-opacity="0.55" stroke-dasharray="4 3"/>']
    for k in range(5):
        o.append(f'<rect x="{bx+8}" y="{by+9+k*15}" width="24" height="10" rx="1.5" fill="{CYAN}" '
                 f'fill-opacity="0.12" stroke="{CYAN}" stroke-width="1.2"/>')
    for r in range(4):
        for c in range(5):
            o.append(f'<rect x="{bx+42+c*20}" y="{by+9+r*19}" width="15" height="14" rx="1.5" fill="{GOLD}" '
                     f'fill-opacity="0.13" stroke="{GOLD}" stroke-width="1.1"/>')
    return "".join(o)


def icon_route(bx, by):
    o = []
    blocks = [(6, 6), (58, 6), (110, 6), (6, 52), (58, 52), (110, 52)]
    for (x, y) in blocks:
        o.append(f'<rect x="{bx+x}" y="{by+y}" width="30" height="28" rx="2" fill="{CARD}" stroke="{MUTED}" '
                 f'stroke-opacity="0.5"/>')
    gold = [f"M{bx+36} {by+14} H{bx+58}", f"M{bx+88} {by+22} H{bx+110}", f"M{bx+36} {by+66} H{bx+58}",
            f"M{bx+21} {by+34} V{by+43} H{bx+125} V{by+52}", f"M{bx+88} {by+74} H{bx+110}"]
    cyan = [f"M{bx+73} {by+34} V{by+52}", f"M{bx+50} {by+20} V{by+46} H{bx+99} V{by+60} H{bx+110}",
            f"M{bx+128} {by+34} V{by+40}"]
    for d in gold:
        o.append(f'<path d="{d}" fill="none" stroke="{GOLD}" stroke-width="2"/>')
    for d in cyan:
        o.append(f'<path d="{d}" fill="none" stroke="{CYAN}" stroke-width="1.6"/>')
    for (x, y) in [(50, 20), (99, 46), (73, 43), (125, 43)]:
        o.append(f'<rect x="{bx+x-2.5}" y="{by+y-2.5}" width="5" height="5" fill="{TEXT}" fill-opacity="0.85"/>')
    o.append(f'<circle cx="{bx+99}" cy="{by+46}" r="13" fill="none" stroke="{GOLD_HI}" stroke-width="1.4" '
             f'stroke-dasharray="3 3"/>')
    o.append(f'<path d="M{bx+108} {by+86} l4 4 l8 -9" fill="none" stroke="{GREEN}" stroke-width="2" '
             f'stroke-linecap="round" stroke-linejoin="round"/>')
    o.append(t(bx + 124, by + 90, "fixed", 11, GREEN, 600))
    return "".join(o)


def icon_signoff(bx, by):
    o = [f'<rect x="{bx+2}" y="{by+8}" width="62" height="62" rx="3" fill="{GOLD}" fill-opacity="0.14" '
         f'stroke="{GOLD}" stroke-width="1.5"/>']
    for k in range(1, 6):
        o.append(f'<line x1="{bx+2+k*10.3:.1f}" y1="{by+12}" x2="{bx+2+k*10.3:.1f}" y2="{by+66}" '
                 f'stroke="{GOLD}" stroke-opacity="0.35"/>')
        o.append(f'<line x1="{bx+6}" y1="{by+8+k*10.3:.1f}" x2="{bx+60}" y2="{by+8+k*10.3:.1f}" '
                 f'stroke="{CYAN}" stroke-opacity="0.30"/>')
    for k, s in enumerate(("0 DRC", "timing met", "area audited")):
        y = by + 18 + k * 24
        o.append(f'<path d="M{bx+76} {y-4} l3.5 3.5 l7 -8" fill="none" stroke="{GREEN}" stroke-width="2" '
                 f'stroke-linecap="round" stroke-linejoin="round"/>')
        o.append(t(bx + 92, y, s, 11.5, TEXT, 500))
    return "".join(o)


STAGES = [
    ("Simulate", "RTL VERIFICATION", ("Bit-exact against", "a reference model"), "Icarus Verilog", icon_sim),
    ("Harden blocks", "BLOCK HARDENING", ("Each repeated block", "is laid out once"), "Yosys · OpenROAD", icon_harden),
    ("Assemble", "CHIP ASSEMBLY", ("Blocks and memories", "placed on the die"), "OpenROAD", icon_assemble),
    ("Route", "PLACE & ROUTE", ("Every wire drawn,", "congestion fixed"), "OpenROAD", icon_route),
    ("Sign off", "SIGNOFF", ("Timing, rules, area", "checked again"), "OpenSTA · KLayout", icon_signoff),
]
GATES = {1: "G1", 2: "G2", 3: "G3"}  # gate on the connector leaving card i


def diamond(cx, cy, label=None, label_dx=0, label_dy=-14, anchor="middle"):
    o = [f'<rect x="{cx-6.5}" y="{cy-6.5}" width="13" height="13" transform="rotate(45 {cx} {cy})" '
         f'fill="{BG}" stroke="{GOLD}" stroke-width="1.8"/>',
         f'<rect x="{cx-2.2}" y="{cy-2.2}" width="4.4" height="4.4" transform="rotate(45 {cx} {cy})" fill="{GOLD}"/>']
    if label:
        o.append(t(cx + label_dx, cy + label_dy, label, 11.5, GOLD_HI, 700, anchor))
    return "".join(o)


def flow_svg() -> str:
    o: List[str] = []
    o.append(f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" '
             f'role="img" aria-labelledby="ttl desc">')
    o.append('<title id="ttl">How Auto-EDA works</title>')
    o.append('<desc id="desc">Five stages from Verilog to a routed GDSII layout: simulate, harden blocks, '
             'assemble, route, sign off. Human approval gates G1 to G5 sit between stages. When a run '
             'fails the agent reads the log, matches a hard rule, applies the fix and runs again.</desc>')
    o.append('<defs>'
             f'<pattern id="grid" width="22" height="22" patternUnits="userSpaceOnUse">'
             f'<path d="M22 0H0V22" fill="none" stroke="{GOLD}" stroke-opacity="0.06"/></pattern>'
             f'<radialGradient id="glow" cx="0.82" cy="0.12" r="0.7">'
             f'<stop offset="0" stop-color="{GOLD}" stop-opacity="0.13"/>'
             f'<stop offset="1" stop-color="{GOLD}" stop-opacity="0"/></radialGradient>'
             f'<radialGradient id="glow2" cx="0.05" cy="1.0" r="0.6">'
             f'<stop offset="0" stop-color="{CYAN}" stop-opacity="0.09"/>'
             f'<stop offset="1" stop-color="{CYAN}" stop-opacity="0"/></radialGradient>'
             f'<marker id="ah" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" '
             f'orient="auto-start-reverse"><path d="M0 0L10 5L0 10z" fill="{MUTED}"/></marker>'
             f'<marker id="ahg" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" '
             f'orient="auto-start-reverse"><path d="M0 0L10 5L0 10z" fill="{GOLD}"/></marker>'
             '</defs>')
    o.append(f'<rect width="{W}" height="{H}" rx="18" fill="{BG}"/>')
    o.append(f'<rect width="{W}" height="{H}" rx="18" fill="url(#grid)"/>')
    o.append(f'<rect width="{W}" height="{H}" rx="18" fill="url(#glow)"/>')
    o.append(f'<rect width="{W}" height="{H}" rx="18" fill="url(#glow2)"/>')
    o.append(f'<rect x="0.75" y="0.75" width="{W-1.5}" height="{H-1.5}" rx="17.5" fill="none" '
             f'stroke="{GOLD}" stroke-opacity="0.28" stroke-width="1.5"/>')
    # corner ticks, as on a die
    for (x, y, dx, dy) in [(14, 14, 1, 1), (W - 14, 14, -1, 1), (14, H - 14, 1, -1), (W - 14, H - 14, -1, -1)]:
        o.append(f'<path d="M{x} {y + 14*dy} V{y} H{x + 14*dx}" fill="none" stroke="{GOLD}" '
                 f'stroke-opacity="0.55" stroke-width="1.5"/>')

    # header
    o.append(t(X0 + 4, 46, "HOW AUTO-EDA WORKS", 12, CYAN, 700, ls="1.6"))
    o.append(t(X0 + 4, 78, "Verilog in, routed GDSII layout out", 24, TEXT, 700))
    # legend (right aligned)
    l2 = "You approve each gate"
    l1 = "Agent runs each stage"
    xr = card_x(4) + CW
    w2 = text_width(l2, 13)
    w1 = text_width(l1, 13)
    x2 = xr - w2
    o.append(diamond(x2 - 16, 70))
    o.append(t(x2, 74.5, l2, 13, MUTED))
    x1 = x2 - 44 - w1
    o.append(f'<circle cx="{x1-16}" cy="70" r="6.5" fill="none" stroke="{CYAN}" stroke-width="1.8"/>'
             f'<circle cx="{x1-16}" cy="70" r="2.4" fill="{CYAN}"/>')
    o.append(t(x1, 74.5, l1, 13, MUTED))

    cy_conn = Y0 + 124
    for i, (title, tech, desc, tools, icon) in enumerate(STAGES):
        x = card_x(i)
        o.append(f'<rect x="{x}" y="{Y0}" width="{CW}" height="{CH}" rx="12" fill="{CARD}" '
                 f'stroke="#ffffff" stroke-opacity="0.11"/>')
        o.append(f'<line x1="{x+16}" y1="{Y0+0.5}" x2="{x+CW-16}" y2="{Y0+0.5}" stroke="{GOLD}" '
                 f'stroke-opacity="0.75" stroke-width="1.6"/>')
        o.append(f'<circle cx="{x+28}" cy="{Y0+28}" r="12" fill="{BG}" stroke="{CYAN}" stroke-width="1.5"/>')
        o.append(t(x + 28, Y0 + 32.5, str(i + 1), 13, CYAN, 700, "middle"))
        o.append(t(x + 48, Y0 + 32, tech, 10.5, CYAN, 700, ls="0.9", opacity=0.9))
        o.append(t(x + 16, Y0 + 66, title, 18.5, TEXT, 700))
        o.append(icon(x + 16, Y0 + 80))
        o.append(t(x + 16, Y0 + 198, desc[0], 13.5, MUTED))
        o.append(t(x + 16, Y0 + 217, desc[1], 13.5, MUTED))
        tw = text_width(tools, 11.5, True) + 22
        o.append(f'<rect x="{x+16}" y="{Y0+230}" width="{tw:.0f}" height="20" rx="10" fill="#ffffff" '
                 f'fill-opacity="0.05" stroke="#ffffff" stroke-opacity="0.12"/>')
        o.append(t(x + 27, Y0 + 244, tools, 11.5, MUTED, 600))
        if i < 4:
            xa, xb = x + CW + 3, card_x(i + 1) - 3
            o.append(f'<line x1="{xa}" y1="{cy_conn}" x2="{xb}" y2="{cy_conn}" stroke="{MUTED}" '
                     f'stroke-width="1.5" marker-end="url(#ah)"/>')
            if i in GATES:
                o.append(diamond((xa + xb) / 2 - 2, cy_conn, GATES[i]))

    # bottom: agent loop (under stages 1-4) and output (under stage 5)
    by0, by1 = Y0 + CH + 30, H - 26
    lx0, lx1 = X0, card_x(3) + CW
    o.append(f'<rect x="{lx0}" y="{by0}" width="{lx1-lx0}" height="{by1-by0}" rx="12" fill="{GOLD}" '
             f'fill-opacity="0.04" stroke="{GOLD}" stroke-opacity="0.32" stroke-dasharray="5 4"/>')
    c4 = card_x(3) + CW / 2
    o.append(f'<line x1="{c4}" y1="{Y0+CH+3}" x2="{c4}" y2="{by0-3}" stroke="{GOLD}" stroke-opacity="0.7" '
             f'stroke-width="1.5" stroke-dasharray="3 3"/>')
    o.append(t(lx0 + 20, by0 + 27, "When a run fails", 14.5, GOLD_HI, 700))
    o.append(t(lx1 - 20, by0 + 27, "13 hard rules, each learned from a real failure", 12.5, MUTED, 400, "end"))
    pills = ["Read the log", "Match a hard rule", "Apply the written fix", "Re-run as parallel trials"]
    px, py, ph = lx0 + 20, by0 + 42, 30
    centers = []
    for k, p in enumerate(pills):
        pw = text_width(p, 13, True) + 30
        o.append(f'<rect x="{px:.1f}" y="{py}" width="{pw:.1f}" height="{ph}" rx="15" fill="{CARD}" '
                 f'stroke="{GOLD}" stroke-opacity="0.55"/>')
        o.append(t(px + pw / 2, py + 19.5, p, 13, TEXT, 600, "middle"))
        centers.append(px + pw / 2)
        if k < len(pills) - 1:
            o.append(f'<line x1="{px+pw+4:.1f}" y1="{py+15}" x2="{px+pw+30:.1f}" y2="{py+15}" stroke="{GOLD}" '
                     f'stroke-width="1.5" marker-end="url(#ahg)"/>')
        px += pw + 34
    ya, yb = py + ph + 2, py + ph + 16
    o.append(f'<path d="M{centers[-1]:.1f} {ya} V{yb-6} Q{centers[-1]:.1f} {yb} {centers[-1]-6:.1f} {yb} '
             f'H{centers[0]+6:.1f} Q{centers[0]:.1f} {yb} {centers[0]:.1f} {yb-6} V{ya+4}" fill="none" '
             f'stroke="{GOLD}" stroke-opacity="0.7" stroke-width="1.5" marker-end="url(#ahg)"/>')
    o.append(t((centers[0] + centers[-1]) / 2, yb + 15, "until the check passes", 11.5, DIM, 400, "middle"))

    ox0 = card_x(4)
    o.append(f'<rect x="{ox0}" y="{by0}" width="{CW}" height="{by1-by0}" rx="12" fill="{GREEN}" '
             f'fill-opacity="0.05" stroke="{GREEN}" stroke-opacity="0.45"/>')
    c5 = ox0 + CW / 2
    o.append(f'<line x1="{c5}" y1="{Y0+CH+3}" x2="{c5}" y2="{by0-3}" stroke="{MUTED}" stroke-width="1.5" '
             f'marker-end="url(#ah)"/>')
    o.append(diamond(c5, (Y0 + CH + by0) / 2, "G4 · G5", 14, 4.5, "start"))
    o.append(t(ox0 + 18, by0 + 27, "You get", 14.5, GREEN, 700))
    for k, s in enumerate(("GDSII layout file", "Area, timing, power", "Die figure + caption")):
        y = by0 + 52 + k * 21
        o.append(f'<rect x="{ox0+18}" y="{y-10}" width="9" height="11" rx="1.5" fill="none" stroke="{GREEN}" '
                 f'stroke-width="1.3"/>')
        o.append(t(ox0 + 34, y, s, 12.5, TEXT, 500))
    o.append('</svg>')
    return "\n".join(o) + "\n"


# --------------------------------------------------------------------------- buttons
ICONS = {
    "book": '<path d="M3 4.5C3 3.7 3.7 3 4.5 3H9c1.1 0 2 .9 2 2v11c0-.8-.7-1.5-1.5-1.5H3z M19 4.5C19 3.7 18.3 3 '
            '17.5 3H13c-1.1 0-2 .9-2 2v11c0-.8.7-1.5 1.5-1.5H19z" fill="none" stroke="{c}" stroke-width="1.8" '
            'stroke-linejoin="round"/>',
    "layers": '<path d="M11 3l8 4.2-8 4.2-8-4.2z" fill="none" stroke="{c}" stroke-width="1.8" stroke-linejoin="round"/>'
              '<path d="M3 11l8 4.2 8-4.2M3 15l8 4.2 8-4.2" fill="none" stroke="{c}" stroke-width="1.8" '
              'stroke-linejoin="round"/>',
    "play": '<circle cx="11" cy="11" r="8.2" fill="none" stroke="{c}" stroke-width="1.8"/>'
            '<path d="M9 7.6v6.8l5.4-3.4z" fill="{c}"/>',
    "terminal": '<rect x="2.5" y="4" width="17" height="14" rx="2.5" fill="none" stroke="{c}" stroke-width="1.8"/>'
                '<path d="M6.5 9l2.8 2.2-2.8 2.2M11.5 14h4" fill="none" stroke="{c}" stroke-width="1.8" '
                'stroke-linecap="round" stroke-linejoin="round"/>',
    "chip": '<rect x="5.5" y="5.5" width="11" height="11" rx="1.5" fill="none" stroke="{c}" stroke-width="1.8"/>'
            '<path d="M8.5 2.5v3M13.5 2.5v3M8.5 16.5v3M13.5 16.5v3M2.5 8.5h3M2.5 13.5h3M16.5 8.5h3M16.5 13.5h3" '
            'stroke="{c}" stroke-width="1.6" stroke-linecap="round"/>',
}
BUTTONS = [
    ("btn_docs.svg", "Read the docs", "book", True),
    ("btn_viewer.svg", "Explore the chip", "layers", False),
    ("btn_quickstart.svg", "Quickstart", "play", False),
    ("btn_codespaces.svg", "Open in Codespaces", "terminal", False),
]


def button_svg(label: str, icon: str, primary: bool) -> str:
    h, size = 44, 15.5
    # Browsers render these with Segoe UI / Helvetica / Arial bold, about 0.9x DejaVu Bold.
    # textLength pins the label to that width so both paddings stay equal on every system.
    tw = text_width(label, size, True) * 0.9
    w = int(round(20 + 22 + 10 + tw + 20))
    fill, fg, stroke = (GOLD, "#16110a", GOLD) if primary else (CARD, TEXT, GOLD)
    so = "1" if primary else "0.55"
    ic = ICONS[icon].replace("{c}", fg if primary else GOLD_HI)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" '
            f'aria-label="{esc(label)}"><title>{esc(label)}</title>'
            f'<rect x="0.75" y="0.75" width="{w-1.5}" height="{h-1.5}" rx="10" fill="{fill}" stroke="{stroke}" '
            f'stroke-opacity="{so}" stroke-width="1.5"/>'
            f'<g transform="translate(20 {h/2-11})">{ic}</g>'
            f'<text x="52" y="{h/2+5.5}" font-family="{FONT}" font-size="{size}" font-weight="700" '
            f'fill="{fg}" textLength="{tw:.1f}" lengthAdjust="spacing">{esc(label)}</text></svg>\n')


# --------------------------------------------------------------------------- raster art
LAYERS = [  # id, plain caption, nv-dark colour and weight from scripts/export_web_viewer.py
    ("active", "Transistors", "active area of every cell", "#46545c", 0.68),
    ("poly", "Transistor gates", "polysilicon", "#584a28", 0.38),
    ("m1", "Metal 1", "wiring inside each cell", "#705a18", 0.34),
    ("via1", "Via 1", "first vertical connections", "#f0e0a0", 0.28),
    ("m2", "Metal 2", "local wiring", "#a8821e", 0.28),
    ("m3", "Metal 3", "local wiring", "#c69e24", 0.24),
    ("m4", "Metal 4", "wiring between cells", "#8f6f1a", 0.26),
    ("m5", "Metal 5", "wiring between cells", "#b4b8c0", 0.20),
    ("m6", "Metal 6", "top layer inside each block", "#d8ae2c", 0.24),
    ("m7", "Metal 7", "chip-level wiring", "#ccd0d8", 0.26),
    ("m8", "Metal 8", "power grid", "#f2ca42", 0.80),
    ("m9", "Metal 9", "power grid", "#f6d24a", 0.80),
    ("m10", "Metal 10", "top power straps", "#fade62", 0.88),
]


def load_masks(slug: str, width: int):
    import numpy as np
    from PIL import Image
    man = json.load(open(os.path.join(VIEWER_DATA, slug, "manifest.json")))
    chans = {}
    for pack in man["packs"]:
        im = Image.open(os.path.join(VIEWER_DATA, slug, pack["file"])).convert("RGB")
        hgt = int(round(im.size[1] * width / im.size[0]))
        for k, lid in enumerate(pack["channels"]):
            if lid:
                ch = im.getchannel(k).resize((width, hgt), Image.LANCZOS)
                chans[lid] = np.asarray(ch, dtype=np.float32) / 255.0
    return man, chans


def composite(chans, upto: int):
    """Screen blend identical to the web viewer's CPU path (nv-dark palette)."""
    import numpy as np
    h, w = next(iter(chans.values())).shape
    acc = np.empty((h, w, 3), np.float32)
    acc[..., 0], acc[..., 1], acc[..., 2] = 0.028, 0.034, 0.043
    for lid, _, _, hexc, wt in LAYERS[:upto]:
        if lid not in chans:
            continue
        rgb = np.array([int(hexc[i:i + 2], 16) / 255.0 for i in (1, 3, 5)], np.float32)
        m = chans[lid][..., None] * wt
        acc = 1.0 - (1.0 - acc) * (1.0 - rgb * m)
    return np.clip((acc - 0.015) * 1.06 * 255.0, 0, 255).astype(np.uint8)


def font(size: int, bold=False):
    from PIL import ImageFont
    return ImageFont.truetype(DEJAVU_B if bold else DEJAVU, size)


def hexrgb(hx: str, a: int = 255) -> Tuple[int, int, int, int]:
    return (int(hx[1:3], 16), int(hx[3:5], 16), int(hx[5:7], 16), a)


def draw_labels(img, man):
    """Block outlines and titles from the manifest, placed like the web viewer (pos_frac or box centre)."""
    from PIL import ImageDraw
    d = ImageDraw.Draw(img, "RGBA")
    dw, dh = man["die_um"]
    W_, H_ = img.size
    f1, f2 = font(15, True), font(12)
    for lab in man.get("labels", []):
        x0, y0, x1, y1 = lab["box_um"]
        px0, px1 = x0 / dw * W_, x1 / dw * W_
        py0, py1 = (dh - y1) / dh * H_, (dh - y0) / dh * H_
        col = tuple(lab.get("outline_rgba", (232, 181, 61, 210)))
        d.rectangle([px0, py0, px1, py1], outline=col, width=2)
    for lab in man.get("labels", []):
        x0, y0, x1, y1 = lab["box_um"]
        title, sub = lab["title"], lab.get("subtitle", "")
        tw = max(d.textlength(title, font=f1), d.textlength(sub, font=f2))
        if "pos_frac" in lab:
            cx, cy = lab["pos_frac"][0] * W_, lab["pos_frac"][1] * H_
        else:
            cx, cy = (x0 + x1) / 2 / dw * W_, H_ - (y0 + y1) / 2 / dh * H_
        tx = min(max(cx - tw / 2, 10), W_ - tw - 14)
        ty = min(max(cy - 19, 50), H_ - 50)
        d.rounded_rectangle([tx - 7, ty - 5, tx + tw + 7, ty + 38], 6, fill=(7, 9, 11, 215),
                            outline=tuple(lab.get("outline_rgba", (232, 181, 61, 210))))
        d.text((tx, ty), title, font=f1, fill=(244, 245, 247, 255))
        d.text((tx, ty + 20), sub, font=f2, fill=(163, 172, 184, 255))


def demo_gif(out_path: str, width: int = 800, colors: int = 160):
    from PIL import Image, ImageDraw
    man, chans = load_masks("eyeriss_168pe", width)
    h_die = next(iter(chans.values())).shape[0]
    bar = 70
    frames, durations = [], []
    n = len(LAYERS)
    seq = list(range(1, n + 1))
    for upto in seq + ["labels"]:
        k = n if upto == "labels" else upto
        die = Image.fromarray(composite(chans, k), "RGB")
        if upto == "labels":
            draw_labels(die, man)
        fr = Image.new("RGB", (width, h_die + bar), (7, 9, 11))
        fr.paste(die, (0, 0))
        d = ImageDraw.Draw(fr, "RGBA")
        # top-left tag
        tag = "MIT Eyeriss replica  ·  routed 45 nm layout built with Auto-EDA"
        ft = font(13)
        tw = d.textlength(tag, font=ft)
        d.rounded_rectangle([12, 12, 12 + tw + 20, 40], 7, fill=(7, 9, 11, 215), outline=(232, 181, 61, 110))
        d.text((22, 18), tag, font=ft, fill=(244, 245, 247, 255))
        # bottom bar
        y0 = h_die
        d.line([0, y0, width, y0], fill=(232, 181, 61, 90), width=1)
        if upto == "labels":
            d.text((22, y0 + 13), "All 13 layers", font=font(21, True), fill=hexrgb(GOLD_HI))
            d.text((22, y0 + 42), "168 processing elements + 27 memory banks  ·  0 design-rule violations",
                   font=font(13), fill=hexrgb(MUTED))
            for i, s_ in enumerate(("Explore every layer in your browser", "amir-ghz.github.io/Auto-EDA/viewer")):
                f_ = font(13, i == 1)
                d.text((width - 22 - d.textlength(s_, font=f_), y0 + 16 + i * 22), s_, font=f_,
                       fill=hexrgb(GOLD_HI if i else MUTED))
            frames.append(fr)
            durations.append(3400)
            continue
        _, name, plain, _, _ = LAYERS[k - 1]
        d.text((22, y0 + 13), name, font=font(21, True), fill=hexrgb(TEXT))
        d.text((22, y0 + 42), plain, font=font(14), fill=hexrgb(MUTED))
        # progress ticks
        tick_w, gap_ = 19, 4
        tx0 = width - 22 - n * tick_w - (n - 1) * gap_
        d.text((tx0, y0 + 14), f"Layer {k} of {n}", font=font(12), fill=hexrgb(DIM))
        for i in range(n):
            x = tx0 + i * (tick_w + gap_)
            on = i < k
            d.rounded_rectangle([x, y0 + 38, x + tick_w, y0 + 45], 3,
                                fill=hexrgb(GOLD) if on else (255, 255, 255, 28))
        frames.append(fr)
        durations.append(1100 if k == 1 else 420)
    # Open on the labelled full chip (the frame people see first), then build it up layer by layer.
    frames, durations = frames[-1:] + frames[:-1], durations[-1:] + durations[:-1]
    pal_frames = [f.quantize(colors=colors, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE) for f in frames]
    pal_frames[0].save(out_path, save_all=True, append_images=pal_frames[1:], duration=durations, loop=0,
                       optimize=True, disposal=1)


def social_png(out_path: str):
    from PIL import Image, ImageDraw
    Wp, Hp = 1280, 640
    img = Image.new("RGB", (Wp, Hp), (7, 9, 11))
    d = ImageDraw.Draw(img, "RGBA")
    for x in range(0, Wp, 32):
        d.line([x, 0, x, Hp], fill=(232, 181, 61, 14))
    for y in range(0, Hp, 32):
        d.line([0, y, Wp, y], fill=(232, 181, 61, 14))
    man, chans = load_masks("eyeriss_168pe", 560)
    die = Image.fromarray(composite(chans, len(LAYERS)), "RGB")
    dx, dy = Wp - die.size[0] - 56, (Hp - die.size[1]) // 2
    d.rounded_rectangle([dx - 14, dy - 14, dx + die.size[0] + 14, dy + die.size[1] + 14], 16,
                        fill=(5, 6, 7, 255), outline=(232, 181, 61, 120), width=2)
    img.paste(die, (dx, dy))
    x0 = 64
    d.text((x0, 112), "OPEN-SOURCE RTL-TO-GDS", font=font(20, True), fill=hexrgb(CYAN))
    d.text((x0, 146), "Auto-EDA", font=font(82, True), fill=hexrgb(TEXT))
    lines = ["An AI coding agent takes your", "Verilog to a DRC-clean chip", "layout with free tools."]
    for i, s in enumerate(lines):
        d.text((x0, 264 + i * 40), s, font=font(29, True), fill=hexrgb(GOLD_HI))
    d.text((x0, 404), "Yosys  ·  OpenROAD  ·  KLayout  ·  Claude Code  ·  MCP",
           font=font(19), fill=hexrgb(MUTED))
    chips = ["MIT Eyeriss replica", "0 DRC", "−0.18% area"]
    cx = x0
    for s in chips:
        w_ = d.textlength(s, font=font(17, True)) + 30
        d.rounded_rectangle([cx, 458, cx + w_, 494], 18, fill=(255, 255, 255, 12), outline=(255, 255, 255, 40))
        d.text((cx + 15, 466), s, font=font(17, True), fill=hexrgb(TEXT))
        cx += w_ + 10
    d.text((x0, 548), "github.com/amir-ghz/Auto-EDA", font=font(19), fill=hexrgb(DIM))
    img.save(out_path, optimize=True)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--svg-only", action="store_true", help="skip the GIF and PNG (no Pillow/numpy needed)")
    a = ap.parse_args()
    os.makedirs(os.path.join(ASSETS, "readme"), exist_ok=True)
    with open(os.path.join(ASSETS, "flow.svg"), "w") as f:
        f.write(flow_svg())
    for fn, label, icon, primary in BUTTONS:
        with open(os.path.join(ASSETS, "readme", fn), "w") as f:
            f.write(button_svg(label, icon, primary))
    print("wrote docs/assets/flow.svg and", len(BUTTONS), "buttons in docs/assets/readme/")
    if a.svg_only:
        return
    gif = os.path.join(ASSETS, "demo_eyeriss_layers.gif")
    demo_gif(gif)
    print(f"wrote {os.path.relpath(gif, REPO)} ({os.path.getsize(gif)/1e6:.2f} MB)")
    png = os.path.join(ASSETS, "social_preview.png")
    social_png(png)
    print(f"wrote {os.path.relpath(png, REPO)} ({os.path.getsize(png)/1e6:.2f} MB)")


if __name__ == "__main__":
    main()
