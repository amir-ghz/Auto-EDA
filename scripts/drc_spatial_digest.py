#!/usr/bin/env python3
"""drc_spatial_digest.py — spatially cluster OpenROAD DRC and congestion reports.

Raw 5_route_drc.rpt and congestion.rpt files list hundreds or thousands of raw
micron bounding boxes, which cause LLMs to misdiagnose spatial root causes. This
script cross-references every marker against placed macro bounding boxes (from
2_2_floorplan_macro.tcl or macro_placement.tcl + LEFs + netlist) and die bounds
to emit compact semantic clusters:
  - MACRO_EDGE (<macro>, <N/S/E/W edge>): pin-access or halo starvation
  - MACRO_INTERIOR (<macro>): OBS layer-treaty leak (Hard Rule 1, PDN-0006)
  - DIE_BOUNDARY (<edge>): strap-pitch / die-edge sliver (Hard Rule 9, PDN-0179)
  - CHANNEL_CLUSTER (grid region): routing escape-channel saturation (Hard Rule 4)

Optionally writes an annotated 2D PNG heatmap (--heatmap-png) showing die bounds,
placed macros, and violation density for visual inspection or multimodal agents.

Usage:
    drc_spatial_digest.py <rpt_or_workdir> [--macro-tcl FILE] [--netlist FILE]
                          [--lef CELL=PATH ...] [--die WxH] [--grid-um 200]
                          [--heatmap-png out.png] [--json]
"""
import argparse
import glob
import json
import math
import os
import re
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

# Verified NanGate45 fakeram45 sizes (W, H in um) from ORFS 26Q2 platform LEFs
BUILTIN_LEF_SIZES: Dict[str, Tuple[float, float]] = {
    "fakeram45_1024x32": (152.19, 107.80),
    "fakeram45_128x116": (74.48, 124.60),
    "fakeram45_128x256": (151.81, 223.90),
    "fakeram45_128x32": (78.47, 42.00),
    "fakeram45_2048x39": (206.91, 219.80),
    "fakeram45_256x16": (77.71, 40.60),
    "fakeram45_256x32": (78.66, 64.40),
    "fakeram45_256x34": (98.42, 65.80),
    "fakeram45_256x48": (115.71, 67.20),
    "fakeram45_256x95": (115.14, 119.00),
    "fakeram45_256x96": (115.14, 119.00),
    "fakeram45_32x32": (19.57, 40.60),
    "fakeram45_32x64": (36.86, 62.00),
    "fakeram45_512x64": (152.57, 113.40),
    "fakeram45_64x124": (78.09, 112.60),
    "fakeram45_64x15": (11.21, 58.80),
    "fakeram45_64x21": (15.77, 60.20),
    "fakeram45_64x32": (20.14, 61.60),
    "fakeram45_64x62": (77.90, 60.50),
    "fakeram45_64x64": (77.90, 62.20),
    "fakeram45_64x7": (10.64, 36.40),
    "fakeram45_64x96": (54.53, 89.40),
}


@dataclass
class Marker:
    vtype: str
    layer: str
    x0: float
    y0: float
    x1: float
    y1: float
    srcs: List[str]
    overflow: int = 1

    @property
    def cx(self) -> float:
        return 0.5 * (self.x0 + self.x1)

    @property
    def cy(self) -> float:
        return 0.5 * (self.y0 + self.y1)


@dataclass
class MacroBox:
    inst: str
    cell: str
    x0: float
    y0: float
    x1: float
    y1: float


def parse_lef_size(lef_path: str, macro_name: Optional[str] = None) -> Dict[str, Tuple[float, float]]:
    out: Dict[str, Tuple[float, float]] = {}
    with open(lef_path, "r", encoding="utf-8", errors="replace") as f:
        txt = f.read()
    for m in re.finditer(r"MACRO\s+(\S+).*?SIZE\s+([\d.]+)\s+BY\s+([\d.]+)", txt, re.S):
        nm, w, h = m.group(1), float(m.group(2)), float(m.group(3))
        if macro_name is None or nm == macro_name:
            out[nm] = (w, h)
    return out


def unescape_odb(name: str) -> str:
    return name.replace("\\[", "[").replace("\\]", "]").lstrip("\\")


def map_inst_to_cell(netlist_path: str, known_cells: List[str]) -> Dict[str, str]:
    if not netlist_path or not os.path.isfile(netlist_path):
        return {}
    with open(netlist_path, "r", encoding="utf-8", errors="replace") as f:
        src = f.read()
    mapping: Dict[str, str] = {}
    for cell in known_cells:
        for inst in re.findall(rf"\b{re.escape(cell)}\s+(\\?\S+)\s*\(", src):
            mapping[unescape_odb(inst)] = cell
    return mapping


def parse_markers(rpt_path: str) -> List[Marker]:
    markers: List[Marker] = []
    if not os.path.isfile(rpt_path) or os.path.getsize(rpt_path) == 0:
        return markers
    vtype = "Unknown"
    srcs: List[str] = []
    overflow = 1
    bbox_re = re.compile(
        r"bbox\s*=\s*\(\s*([-\d.]+)\s*,\s*([-\d.]+)\s*\)\s*-\s*\(\s*([-\d.]+)\s*,\s*([-\d.]+)\s*\)\s*on\s+Layer\s+(\S+)"
    )
    with open(rpt_path, "r", encoding="utf-8", errors="replace") as f:
        for raw in f:
            line = raw.strip()
            if line.startswith("violation type:"):
                vtype = line.split(":", 1)[1].strip()
                srcs = []
                overflow = 1
            elif line.startswith("srcs:"):
                srcs = line.split(":", 1)[1].strip().split()[:8]
            elif line.startswith("comment:"):
                mc = re.search(r"congestion:(\d+)", line)
                if mc:
                    overflow = max(1, int(mc.group(1)))
            elif line.startswith("bbox"):
                mb = bbox_re.search(line)
                if mb:
                    markers.append(
                        Marker(
                            vtype=vtype,
                            layer=mb.group(5),
                            x0=float(mb.group(1)),
                            y0=float(mb.group(2)),
                            x1=float(mb.group(3)),
                            y1=float(mb.group(4)),
                            srcs=srcs,
                            overflow=overflow,
                        )
                    )
    return markers


def discover_workdir_context(path: str) -> Tuple[str, Optional[str], Optional[str], Dict[str, Tuple[float, float]], Optional[Tuple[float, float]]]:
    """Accept either a report file or an ORFS workdir; auto-discover macro tcl, netlist, LEFs, and die size."""
    sizes = dict(BUILTIN_LEF_SIZES)
    if os.path.isfile(path):
        return path, None, None, sizes, None

    drc_candidates = sorted(glob.glob(os.path.join(path, "reports", "*", "*", "*", "5_route_drc.rpt")))
    cong_candidates = sorted(glob.glob(os.path.join(path, "reports", "*", "*", "*", "congestion.rpt")))
    rpt = drc_candidates[0] if (drc_candidates and os.path.getsize(drc_candidates[0]) > 0) else (
        cong_candidates[0] if cong_candidates else (drc_candidates[0] if drc_candidates else "")
    )
    if not rpt:
        sys.exit(f"FATAL: no 5_route_drc.rpt or congestion.rpt found under {path}")

    mp_candidates = sorted(glob.glob(os.path.join(path, "results", "*", "*", "*", "2_2_floorplan_macro.tcl")))
    v_candidates = sorted(glob.glob(os.path.join(path, "results", "*", "*", "*", "1_2_yosys.v")))

    # Scan log files for read_lef / read_liberty or DIE_AREA hints
    die_wh: Optional[Tuple[float, float]] = None
    fp_logs = sorted(glob.glob(os.path.join(path, "logs", "*", "*", "*", "2_1_floorplan.log")))
    if fp_logs:
        with open(fp_logs[0], "r", encoding="utf-8", errors="replace") as f:
            ftxt = f.read()
        for lef_m in re.findall(r"read_lef\s+(\S+\.lef)", ftxt):
            if os.path.isfile(lef_m):
                sizes.update(parse_lef_size(lef_m))
        dm = re.search(r" DIE_AREA\s*=\s*0\s+0\s+([\d.]+)\s+([\d.]+)", ftxt)
        if not dm:
            dm = re.search(r"\(\s*0\.0*\s+0\.0*\s*\)\s*\(\s*([\d.]+)\s+([\d.]+)\s*\)", ftxt)
        if dm:
            die_wh = (float(dm.group(1)), float(dm.group(2)))

    # Fallback die bbox from floorplan report
    if die_wh is None:
        fp_rpts = sorted(glob.glob(os.path.join(path, "reports", "*", "*", "*", "2_floorplan_final.rpt")))
        for p in fp_rpts:
            with open(p, "r", encoding="utf-8", errors="replace") as f:
                m = re.search(r"Design area\s+\d+\s+u\^2\s+\d+%\s+utilization", f.read())
                _ = m
        jsons = sorted(glob.glob(os.path.join(path, "logs", "*", "*", "*", "2_1_floorplan.json")))
        if jsons:
            try:
                jd = json.load(open(jsons[0], "r", encoding="utf-8"))
                area = jd.get("floorplan__design__die__area")
                if area and area > 0:
                    side = math.sqrt(float(area))
                    die_wh = (side, side)
            except Exception:
                pass

    return (
        rpt,
        mp_candidates[0] if mp_candidates else None,
        v_candidates[0] if v_candidates else None,
        sizes,
        die_wh,
    )


def load_macros(mp_tcl: Optional[str], netlist: Optional[str], sizes: Dict[str, Tuple[float, float]]) -> List[MacroBox]:
    if not mp_tcl or not os.path.isfile(mp_tcl):
        return []
    inst_map = map_inst_to_cell(netlist or "", list(sizes.keys()))
    boxes: List[MacroBox] = []
    with open(mp_tcl, "r", encoding="utf-8", errors="replace") as f:
        txt = f.read()
    pat = re.compile(
        r"place_macro\s+-macro_name\s+\{([^}]+)\}\s+-location\s+\{([-\d.]+)\s+([-\d.]+)\}(?:\s+-orientation\s+(\S+))?"
    )
    for m in pat.finditer(txt):
        raw_inst, x, y, orient = m.group(1), float(m.group(2)), float(m.group(3)), (m.group(4) or "R0")
        clean_inst = unescape_odb(raw_inst)
        cell = inst_map.get(clean_inst, "")
        if not cell:
            for c_cand in sizes:
                if c_cand in clean_inst:
                    cell = c_cand
                    break
        w, h = sizes.get(cell, (100.0, 100.0))
        if orient in ("R90", "R270", "MXR90", "MYR90"):
            w, h = h, w
        boxes.append(MacroBox(inst=clean_inst, cell=cell or "macro", x0=x, y0=y, x1=x + w, y1=y + h))
    return boxes


def classify_marker(
    mk: Marker,
    macros: List[MacroBox],
    die_wh: Optional[Tuple[float, float]],
    grid_um: float,
    halo_um: float = 8.0,
) -> Tuple[str, str]:
    cx, cy = mk.cx, mk.cy
    for mb in macros:
        if mb.x0 + 1.0 < cx < mb.x1 - 1.0 and mb.y0 + 1.0 < cy < mb.y1 - 1.0:
            return (f"MACRO_INTERIOR:{mb.inst}({mb.cell})", "OBS/PDN overlap inside macro — verify block OBS layer treaty (Hard Rule 1)")
        if (mb.x0 - halo_um <= cx <= mb.x1 + halo_um) and (mb.y0 - halo_um <= cy <= mb.y1 + halo_um):
            dists = {
                "W": abs(cx - mb.x0),
                "E": abs(cx - mb.x1),
                "S": abs(cy - mb.y0),
                "N": abs(cy - mb.y1),
            }
            edge = min(dists, key=dists.get)  # type: ignore[arg-type]
            return (f"MACRO_EDGE:{mb.inst}:{edge}", "Pin-access or halo choke on macro boundary — check MACRO_PLACE_HALO / channel gap")

    if die_wh:
        dw, dh = die_wh
        margin = 20.0
        if cx < margin or cx > dw - margin or cy < margin or cy > dh - margin:
            edge = "W" if cx < margin else ("E" if cx > dw - margin else ("S" if cy < margin else "N"))
            return (f"DIE_BOUNDARY:{edge}", "Die-edge sliver / IO or PDN strap pitch mismatch (Hard Rule 9)")

    gx = int(cx // grid_um) * int(grid_um)
    gy = int(cy // grid_um) * int(grid_um)
    return (
        f"CHANNEL_TILE:({gx}..{gx + int(grid_um)}, {gy}..{gy + int(grid_um)})",
        "Routing channel congestion — widen full-width escape channel or lower PLACE_DENSITY (Hard Rule 4)",
    )


def render_heatmap(
    out_png: str,
    markers: List[Marker],
    macros: List[MacroBox],
    die_wh: Optional[Tuple[float, float]],
    grid_um: float,
) -> None:
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        print("WARN: Pillow (PIL) not installed; skipping --heatmap-png", file=sys.stderr)
        return

    max_x = max([m.x1 for m in markers] + [mb.x1 for mb in macros] + ([die_wh[0]] if die_wh else [1000.0]))
    max_y = max([m.y1 for m in markers] + [mb.y1 for mb in macros] + ([die_wh[1]] if die_wh else [1000.0]))
    dw, dh = die_wh if die_wh else (max_x * 1.03, max_y * 1.03)

    W = 1400
    H = max(400, int(round(W * (dh / max(dw, 1.0)))))
    pad = 40
    sx = (W - 2 * pad) / max(dw, 1.0)
    sy = (H - 2 * pad) / max(dh, 1.0)

    def to_px(x: float, y: float) -> Tuple[int, int]:
        return int(round(pad + x * sx)), int(round(H - pad - y * sy))

    img = Image.new("RGB", (W, H), (14, 16, 22))
    dr = ImageDraw.Draw(img, "RGBA")

    # Die outline
    x0p, y1p = to_px(0, 0)
    x1p, y0p = to_px(dw, dh)
    dr.rectangle([x0p, y0p, x1p, y1p], outline=(110, 120, 140, 255), width=2)

    # Placed macros
    for mb in macros:
        mx0, my1 = to_px(mb.x0, mb.y0)
        mx1, my0 = to_px(mb.x1, mb.y1)
        dr.rectangle([mx0, my0, mx1, my1], fill=(38, 52, 74, 190), outline=(90, 135, 190, 230), width=1)

    # Grid heat bins
    bins: Dict[Tuple[int, int], int] = defaultdict(int)
    for mk in markers:
        bx, by = int(mk.cx // grid_um), int(mk.cy // grid_um)
        bins[(bx, by)] += mk.overflow
    peak = max(bins.values(), default=1)
    for (bx, by), val in bins.items():
        frac = min(1.0, math.log1p(val) / math.log1p(peak))
        tx0, ty1 = to_px(bx * grid_um, by * grid_um)
        tx1, ty0 = to_px((bx + 1) * grid_um, (by + 1) * grid_um)
        r = int(255 * min(1.0, frac * 1.4))
        g = int(180 * max(0.0, 1.0 - abs(frac - 0.5) * 2.0))
        alpha = int(55 + 155 * frac)
        dr.rectangle([tx0, ty0, tx1, ty1], fill=(r, g, 25, alpha))

    # Individual violation markers (capped for visual clarity)
    for mk in markers[:5000]:
        px, py = to_px(mk.cx, mk.cy)
        dr.ellipse([px - 2, py - 2, px + 2, py + 2], fill=(255, 235, 90, 235))

    os.makedirs(os.path.dirname(os.path.abspath(out_png)), exist_ok=True)
    img.save(out_png)


def main() -> int:
    ap = argparse.ArgumentParser(description="Spatially cluster DRC or GRT congestion markers against placed macros.")
    ap.add_argument("target", help="Path to 5_route_drc.rpt, congestion.rpt, or an ORFS workdir")
    ap.add_argument("--macro-tcl", default=None, help="Explicit macro_placement.tcl or 2_2_floorplan_macro.tcl")
    ap.add_argument("--netlist", default=None, help="Synthesized 1_2_yosys.v netlist for instance->cell mapping")
    ap.add_argument("--lef", action="append", default=[], help="Additional CELL=PATH.lef or PATH.lef")
    ap.add_argument("--die", default=None, help="Die dimensions WxH in um (e.g. 5400x6800)")
    ap.add_argument("--grid-um", type=float, default=200.0, help="Spatial bin size in um (default: 200)")
    ap.add_argument("--heatmap-png", default=None, help="Optional path to render 2D PNG hotspot map")
    ap.add_argument("--json", action="store_true", help="Emit JSON output")
    args = ap.parse_args()

    rpt_path, auto_mp, auto_v, sizes, auto_die = discover_workdir_context(args.target)
    for item in args.lef:
        if "=" in item:
            nm, lp = item.split("=", 1)
            sizes.update(parse_lef_size(lp, nm))
        else:
            sizes.update(parse_lef_size(item))

    die_wh = auto_die
    if args.die:
        w_s, h_s = args.die.lower().split("x")
        die_wh = (float(w_s), float(h_s))

    macros = load_macros(args.macro_tcl or auto_mp, args.netlist or auto_v, sizes)
    markers = parse_markers(rpt_path)

    by_type = Counter(m.vtype for m in markers)
    by_layer = Counter(m.layer for m in markers)
    clusters: Dict[str, Dict[str, Any]] = {}

    for mk in markers:
        cid, hint = classify_marker(mk, macros, die_wh, args.grid_um)
        if cid not in clusters:
            clusters[cid] = {
                "cluster": cid,
                "count": 0,
                "overflow_sum": 0,
                "layers": Counter(),
                "types": Counter(),
                "bbox_um": [mk.x0, mk.y0, mk.x1, mk.y1],
                "sample_nets": [],
                "hint": hint,
            }
        c = clusters[cid]
        c["count"] += 1
        c["overflow_sum"] += mk.overflow
        c["layers"][mk.layer] += 1
        c["types"][mk.vtype] += 1
        b = c["bbox_um"]
        c["bbox_um"] = [min(b[0], mk.x0), min(b[1], mk.y0), max(b[2], mk.x1), max(b[3], mk.y1)]
        for s in mk.srcs:
            if s not in c["sample_nets"] and len(c["sample_nets"]) < 5:
                c["sample_nets"].append(s)

    ranked = sorted(clusters.values(), key=lambda x: (-x["overflow_sum"], -x["count"]))
    for c in ranked:
        c["layers"] = dict(c["layers"].most_common(4))
        c["types"] = dict(c["types"].most_common(4))
        c["bbox_um"] = [round(v, 2) for v in c["bbox_um"]]

    if args.heatmap_png:
        render_heatmap(args.heatmap_png, markers, macros, die_wh, args.grid_um)

    payload = {
        "report_path": os.path.abspath(rpt_path),
        "total_markers": len(markers),
        "macros_loaded": len(macros),
        "die_um": list(die_wh) if die_wh else None,
        "by_type": dict(by_type.most_common()),
        "by_layer": dict(by_layer.most_common()),
        "top_clusters": ranked[:15],
        "heatmap_png": os.path.abspath(args.heatmap_png) if args.heatmap_png else None,
    }

    if args.json:
        print(json.dumps(payload, indent=2))
        return 0

    print(f"=== Spatial DRC / Congestion Digest ({os.path.basename(rpt_path)}) ===")
    print(f"report      : {payload['report_path']}")
    print(f"markers     : {payload['total_markers']} (macros cross-referenced: {payload['macros_loaded']}, die_um: {payload['die_um']})")
    if not markers:
        print("status      : CLEAN (0 markers)")
        return 0
    print(f"by_type     : {payload['by_type']}")
    print(f"by_layer    : {payload['by_layer']}")
    print("top_clusters:")
    for idx, c in enumerate(payload["top_clusters"][:10], 1):
        print(
            f"  {idx:2d}. {c['cluster']} — markers={c['count']} (weight={c['overflow_sum']}) "
            f"layers={c['layers']} bbox={c['bbox_um']}"
        )
        print(f"      hint: {c['hint']}")
    if payload["heatmap_png"]:
        print(f"heatmap_png : {payload['heatmap_png']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
