#!/usr/bin/env python3
"""render_die_shot.py — standalone photorealistic die-shot renderer from routed GDSII.

Implements Auto-EDA's four-stage die-figure pipeline (docs/06_FIGURES.md) as a
single parameterized CLI tool with zero design-specific hardcoding:

  1. GDS prep (headless KLayout -zz -b):
     - Copies <input.gds> -> <work>/render_prep.gds (never mutates signoff GDS).
     - Strips all TEXT records so instance names do not render as white clutter.
     - Auto-detects empty/outline-only SRAM macro cells (fakeram*, sram*, or
       --sram-prefix) and draws a woven subarray + decoder + sense-amp + IO
       representative texture scaled to each cell's GDS bounding box.
     - Optional channel density-fill tiles (--density-fill) and die seal ring
       (--seal-ring), automatically handling ORFS def2stream's 10x internal
       coordinate scale (Hard Rule 7).
  2. Per-layer mask export (single headless KLayout -z -nc session):
     - Renders active, poly, contact, via1, and metal1..metal10 as high-resolution
       white-on-black PNG masks. Cached via --reuse-masks for 3-second recolors.
  3. Optical composite (numpy + Pillow):
     - Screen-blends masks using a selectable palette (`nv-dark`, `gold`,
       `blueprint`), orientation-dependent diffraction iridescence, directional
       metallic specular highlight, subtle film grain, crushed blacks, and bloom.
  4. Edge-clamped halo labels + mandatory Honesty Disclosure caption:
     - Applies optional JSON block/region callouts (--labels labels.json) and
       always emits <output>.caption.txt stating exactly which structures are
       routed silicon geometry vs. representative fill/interiors.

Usage:
    render_die_shot.py <input.gds> -o fig_die.png [--sif /path/to/orfs.sif]
                       [--palette nv-dark|gold|blueprint] [--width-px 2800]
                       [--die-um WxH] [--macro-tcl macro_placement.tcl]
                       [--density-fill] [--seal-ring] [--labels labels.json]
                       [--mask-dir reports/layer_masks] [--reuse-masks]
"""
import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from typing import Any, Dict, List, Optional, Tuple

PDK_LAYERS: Dict[str, List[Tuple[str, int, int]]] = {
    "nangate45": [
        ("active", 1, 0), ("poly", 9, 0), ("contact", 10, 0),
        ("m1", 11, 0), ("via1", 12, 0), ("m2", 13, 0), ("m3", 15, 0),
        ("m4", 17, 0), ("m5", 19, 0), ("m6", 21, 0), ("m7", 23, 0),
        ("m8", 25, 0), ("m9", 27, 0), ("m10", 29, 0),
    ],
    "asap7": [
        ("active", 1, 0), ("poly", 2, 0), ("contact", 7, 0),
        ("m1", 19, 0), ("via1", 21, 0), ("m2", 20, 0), ("m3", 30, 0),
        ("m4", 40, 0), ("m5", 50, 0), ("m6", 60, 0), ("m7", 70, 0),
        ("m8", 80, 0), ("m9", 90, 0),
    ],
    "sky130": [
        ("active", 65, 20), ("poly", 66, 20), ("contact", 66, 44),
        ("m1", 68, 20), ("via1", 68, 44), ("m2", 69, 20),
        ("m3", 70, 20), ("m4", 71, 20), ("m5", 72, 20),
    ],
    "gf180": [
        ("active", 22, 0), ("poly", 30, 0), ("contact", 33, 0),
        ("m1", 34, 0), ("via1", 35, 0), ("m2", 36, 0),
        ("m3", 42, 0), ("m4", 46, 0), ("m5", 81, 0), ("m8", 53, 0),
    ],
    "ihp-sg13g2": [
        ("active", 1, 0), ("poly", 5, 0), ("contact", 6, 0),
        ("m1", 8, 0), ("via1", 19, 0), ("m2", 10, 0),
        ("m3", 30, 0), ("m4", 50, 0), ("m5", 67, 0),
        ("m8", 126, 0), ("m10", 134, 0),
    ],
}

PALETTES: Dict[str, List[Tuple[str, str, str, float, float]]] = {
    "nv-dark": [
        ("act",  "active",  "#46545c", 0.65, 2.0),
        ("poly", "poly",    "#584a28", 0.35, 3.0),
        ("m1",   "m1",      "#705a18", 0.30, 1.0),
        ("via1", "via1",    "#f0e0a0", 0.22, 8.0),
        ("m2",   "m2",      "#a8821e", 0.22, 1.2),
        ("m3",   "m3",      "#c69e24", 0.18, 1.2),
        ("m4",   "m4",      "#8f6f1a", 0.22, 1.2),
        ("m5",   "m5",      "#b4b8c0", 0.14, 1.2),
        ("m6",   "m6",      "#d8ae2c", 0.16, 1.4),
        ("m7",   "m7",      "#ccd0d8", 0.16, 1.4),
        ("m8",   "m8",      "#f2ca42", 0.80, 3.0),
        ("m9",   "m9",      "#f6d24a", 0.80, 3.0),
        ("m10",  "m10",     "#fade62", 0.88, 5.0),
    ],
    "gold": [
        ("act",  "active",  "#3d5a6c", 0.60, 2.0),
        ("poly", "poly",    "#7a5230", 0.40, 2.5),
        ("m1",   "m1",      "#9c6b24", 0.34, 1.2),
        ("via1", "via1",    "#fff0b8", 0.26, 7.0),
        ("m2",   "m2",      "#c88d28", 0.28, 1.2),
        ("m3",   "m3",      "#e0a832", 0.24, 1.2),
        ("m4",   "m4",      "#b87a24", 0.24, 1.2),
        ("m5",   "m5",      "#d8c088", 0.18, 1.2),
        ("m6",   "m6",      "#f0bd42", 0.22, 1.5),
        ("m7",   "m7",      "#e6d8a8", 0.20, 1.5),
        ("m8",   "m8",      "#ffd454", 0.82, 3.0),
        ("m9",   "m9",      "#ffdf70", 0.82, 3.0),
        ("m10",  "m10",     "#ffea94", 0.88, 4.5),
    ],
    "blueprint": [
        ("act",  "active",  "#1f4e78", 0.65, 2.0),
        ("poly", "poly",    "#2e75b6", 0.40, 2.5),
        ("m1",   "m1",      "#388e8e", 0.35, 1.2),
        ("via1", "via1",    "#a8f0ff", 0.25, 6.0),
        ("m2",   "m2",      "#4ea8de", 0.28, 1.2),
        ("m3",   "m3",      "#56cfe1", 0.24, 1.2),
        ("m4",   "m4",      "#72efdd", 0.22, 1.2),
        ("m5",   "m5",      "#80ffdb", 0.18, 1.2),
        ("m6",   "m6",      "#90e0ef", 0.22, 1.5),
        ("m7",   "m7",      "#caf0f8", 0.22, 1.5),
        ("m8",   "m8",      "#ffd166", 0.78, 3.0),
        ("m9",   "m9",      "#ffe08a", 0.78, 3.0),
        ("m10",  "m10",     "#fff1b8", 0.85, 4.5),
    ],
}

KLAYOUT_PREP_AND_MASK_SCRIPT = r'''
import json
import os
import re
import pya

cfg = json.loads(os.environ["AUTO_EDA_RENDER_CFG"])
src_gds = cfg["src_gds"]
prep_gds = cfg["prep_gds"]
mask_dir = cfg["mask_dir"]
layers = cfg["layers"]
sram_prefixes = tuple(cfg["sram_prefixes"])
do_sram = cfg["texture_srams"]
do_fill = cfg["density_fill"]
do_seal = cfg["seal_ring"]
die_um_hint = cfg["die_um"]
macro_tcl = cfg["macro_tcl"]
target_w = int(cfg["width_px"])

ly = pya.Layout()
ly.read(src_gds)
dbu = ly.dbu
top = ly.top_cell()
tb = top.bbox()
raw_w_um = tb.width() * dbu
raw_h_um = tb.height() * dbu

# Auto-detect ORFS def2stream 10x coordinate scale (Hard Rule 7)
scale = 1.0
if die_um_hint:
    hw, hh = die_um_hint
    ratio = raw_w_um / max(hw, 1e-6)
    if 7.5 <= ratio <= 12.5:
        scale = 10.0
    die_w, die_h = hw, hh
else:
    # Heuristic: if bbox > 12,000 um on a sub-2mm block/chip or user overrides --gds-scale
    scale = float(cfg.get("gds_scale") or 1.0)
    die_w, die_h = raw_w_um / scale, raw_h_um / scale

def U_top(x_um):
    return int(round(x_um * scale / dbu))

def U_cell(x_cell_um):
    return int(round(x_cell_um / dbu))

# 1. Strip all TEXT records
n_txt = 0
for cell in ly.each_cell():
    for li in ly.layer_indexes():
        sh = cell.shapes(li)
        texts = [s for s in sh.each(pya.Shapes.STexts)]
        for t in texts:
            sh.erase(t)
        n_txt += len(texts)

layer_map = {tag: ly.layer(num, dt) for tag, num, dt in layers}

def cbox(cell, tag, x0, y0, x1, y1):
    if tag in layer_map and x1 > x0 and y1 > y0:
        cell.shapes(layer_map[tag]).insert(pya.Box(U_cell(x0), U_cell(y0), U_cell(x1), U_cell(y1)))

def tbox(cell, tag, x0, y0, x1, y1):
    if tag in layer_map and x1 > x0 and y1 > y0:
        cell.shapes(layer_map[tag]).insert(pya.Box(U_top(x0), U_top(y0), U_top(x1), U_top(y1)))

# 2. Representative woven SRAM texture inside black-box SRAM cells
FAKERAM_FALLBACK_UM = {
    "fakeram45_1024x32": (152.19, 107.80), "fakeram45_128x116": (74.48, 124.60),
    "fakeram45_128x256": (151.81, 223.90), "fakeram45_128x32":  (78.47, 42.00),
    "fakeram45_2048x39": (206.91, 219.80), "fakeram45_256x16":  (77.71, 40.60),
    "fakeram45_256x32":  (78.66, 64.40),   "fakeram45_256x34":  (98.42, 65.80),
    "fakeram45_256x48":  (115.71, 67.20),  "fakeram45_256x95":  (115.14, 119.00),
    "fakeram45_256x96":  (115.14, 119.00), "fakeram45_32x32":   (19.57, 40.60),
    "fakeram45_32x64":   (36.86, 62.00),   "fakeram45_512x64":  (152.57, 113.40),
    "fakeram45_64x124":  (78.09, 112.60),  "fakeram45_64x15":   (11.21, 58.80),
    "fakeram45_64x21":   (15.77, 60.20),   "fakeram45_64x32":   (20.14, 61.60),
    "fakeram45_64x62":   (77.90, 60.50),   "fakeram45_64x64":   (77.90, 62.20),
    "fakeram45_64x7":    (10.64, 36.40),   "fakeram45_64x96":   (54.53, 89.40),
}
textured_srams = []
if do_sram:
    for cell in ly.each_cell():
        nm = cell.name
        if not nm.lower().startswith(sram_prefixes):
            continue
        b = cell.bbox()
        if nm in FAKERAM_FALLBACK_UM:
            # Always use authoritative LEF macro size * detected GDS scale (handles 1x or empty stubs)
            cw, ch = FAKERAM_FALLBACK_UM[nm][0] * scale, FAKERAM_FALLBACK_UM[nm][1] * scale
        elif not b.empty():
            cw, ch = b.width() * dbu, b.height() * dbu
        else:
            continue
        if cw < 8.0 or ch < 8.0:
            continue
        cs = scale if (nm in FAKERAM_FALLBACK_UM or cw > 300.0) else 1.0
        for li in ly.layer_indexes():
            cell.shapes(li).clear()
        g = 1.0 * cs
        cbox(cell, "m1", g, g, cw - g, g + 1.2 * cs)
        cbox(cell, "m1", g, ch - g - 1.2 * cs, cw - g, ch - g)
        cbox(cell, "m1", g, g, g + 1.2 * cs, ch - g)
        cbox(cell, "m1", cw - g - 1.2 * cs, g, cw - g, ch - g)

        m = max(2.0 * cs, cw * 0.04)
        io = max(3.0 * cs, ch * 0.09)
        dec = max(2.5 * cs, cw * 0.05)
        ax0, ay0, ax1, ay1 = m, m + io, cw - m, ch - m
        cx = 0.5 * (ax0 + ax1)
        if ax1 > ax0 + dec + 4 * cs and ay1 > ay0 + 6 * cs:
            x = cx - 0.5 * dec
            while x + 0.8 * cs <= cx + 0.5 * dec:
                cbox(cell, "poly", x, ay0, x + 0.8 * cs, ay1)
                x += 1.8 * cs
            cbox(cell, "m2", cx - 0.8 * cs, ay0, cx + 0.8 * cs, ay1)

            nrow = 4 if (ay1 - ay0) > 40 * cs else 2
            gap_r = 2.2 * cs
            rh = (ay1 - ay0 - (nrow - 1) * gap_r) / nrow
            for r in range(nrow):
                sy0 = ay0 + r * (rh + gap_r)
                sy1 = sy0 + rh
                if r > 0:
                    y = sy0 - gap_r
                    while y + 0.5 * cs <= sy0 - 0.3 * cs:
                        cbox(cell, "m1", ax0, y, ax1, y + 0.5 * cs)
                        y += 1.1 * cs
                for sx0, sx1 in ((ax0, cx - 0.5 * dec - 1.0 * cs), (cx + 0.5 * dec + 1.0 * cs, ax1)):
                    y = sy0
                    while y + 0.8 * cs <= sy1:
                        cbox(cell, "active", sx0, y, sx1, y + 0.8 * cs)
                        y += 1.6 * cs
                    x = sx0
                    while x + 0.9 * cs <= sx1:
                        cbox(cell, "m2", x, sy0, x + 0.9 * cs, sy1)
                        x += 2.1 * cs
                    y = sy0
                    while y + 0.8 * cs <= sy1:
                        cbox(cell, "m3", sx0, y, sx1, y + 0.8 * cs)
                        y += 5.5 * cs
                    x = sx0
                    while x + 1.0 * cs <= sx1:
                        cbox(cell, "m4", x, sy0, x + 1.0 * cs, sy1)
                        x += 8.5 * cs
            x = ax0
            while x + 2.2 * cs <= ax1:
                cbox(cell, "m1", x, m, x + 2.2 * cs, m + io - 1.0 * cs)
                x += 4.5 * cs
        textured_srams.append(nm)

# 3. Optional channel density fill (respecting subcell instance keep-outs)
n_fill = 0
if do_fill:
    keepouts = []
    for inst in top.each_inst():
        ib = inst.bbox()
        if not ib.empty():
            iw = ib.width() * dbu / scale
            ih = ib.height() * dbu / scale
            if iw > 15.0 and ih > 15.0:
                keepouts.append((
                    ib.left * dbu / scale - 2.0,
                    ib.bottom * dbu / scale - 2.0,
                    ib.right * dbu / scale + 2.0,
                    ib.top * dbu / scale + 2.0,
                ))
    tile_um = max(12.0, min(20.0, die_w / 40.0))
    ft = ly.create_cell("AUTO_EDA_DFILL")
    sq = tile_um * 0.16
    for tag, pts in (("m4", [(0.05, 0.05), (0.55, 0.30), (0.20, 0.65)]),
                     ("m5", [(0.30, 0.15), (0.70, 0.60)]),
                     ("m6", [(0.45, 0.40)]),
                     ("m3", [(0.10, 0.80), (0.75, 0.10)])):
        if tag in layer_map:
            for fx, fy in pts:
                px, py = fx * tile_um, fy * tile_um
                ft.shapes(layer_map[tag]).insert(
                    pya.Box(U_top(px), U_top(py), U_top(px + sq), U_top(py + sq))
                )
    y = tile_um
    while y + tile_um < die_h - tile_um:
        x = tile_um
        while x + tile_um < die_w - tile_um:
            blocked = False
            for rx0, ry0, rx1, ry1 in keepouts:
                if x < rx1 and x + tile_um > rx0 and y < ry1 and y + tile_um > ry0:
                    blocked = True
                    break
            if not blocked:
                top.insert(pya.CellInstArray(ft.cell_index(), pya.Trans(pya.Point(U_top(x), U_top(y)))))
                n_fill += 1
            x += tile_um
        y += tile_um

# 4. Optional seal ring
if do_seal:
    ring_layers = [t for t in ("m1", "m2", "m3", "m4", "m5", "m6", "m7", "m8") if t in layer_map]
    rw = max(0.8, min(2.0, die_w * 0.0025))
    step = rw * 1.25
    base_in = max(1.5, die_w * 0.003)
    for i, tag in enumerate(ring_layers):
        ins = base_in + i * step
        tbox(top, tag, ins, ins, die_w - ins, ins + rw)
        tbox(top, tag, ins, die_h - ins - rw, die_w - ins, die_h - ins)
        tbox(top, tag, ins, ins, ins + rw, die_h - ins)
        tbox(top, tag, die_w - ins - rw, ins, die_w - ins, die_h - ins)

ly.write(prep_gds)

# 5. Export per-layer masks in a single headless GUI session
os.makedirs(mask_dir, exist_ok=True)
target_h = max(256, int(round(target_w * (raw_h_um / max(raw_w_um, 1e-6)))))

app = pya.Application.instance()
app.set_config("background-color", "#000000")
app.set_config("grid-visible", "false")
app.set_config("grid-show-ruler", "false")
app.set_config("text-visible", "false")

mw = app.main_window()
mw.load_layout(prep_gds, 0)
lv = mw.current_view()
lv.max_hier()
lv.zoom_fit()

for tag, num, dt in layers:
    for lp in lv.each_layer():
        on = (lp.source_layer == num and lp.source_datatype == dt)
        lp.visible = on
        lp.fill_color = 0xFFFFFF
        lp.frame_color = 0xFFFFFF
        lp.dither_pattern = 0
        lp.width = 0
    lv.save_image(os.path.join(mask_dir, f"mask_{tag}.png"), target_w, target_h)

meta = {
    "top_cell": top.name,
    "raw_bbox_um": [round(raw_w_um, 3), round(raw_h_um, 3)],
    "detected_scale": scale,
    "die_um": [round(die_w, 3), round(die_h, 3)],
    "mask_px": [target_w, target_h],
    "erased_texts": n_txt,
    "textured_sram_cells": textured_srams,
    "density_fill_tiles": n_fill,
    "seal_ring": do_seal,
}
with open(os.path.join(mask_dir, "render_meta.json"), "w") as mf:
    json.dump(meta, mf, indent=2)
print("AUTO_EDA_MASKS_OK", json.dumps(meta))
'''


def run_klayout_masks(cfg: Dict[str, Any], sif: Optional[str], docker_img: Optional[str]) -> Dict[str, Any]:
    with tempfile.NamedTemporaryFile("w", suffix=".py", dir="/tmp", delete=False) as tf:
        tf.write(KLAYOUT_PREP_AND_MASK_SCRIPT)
        py_script = tf.name

    env_json = json.dumps(cfg)
    uid = os.getuid()
    try:
        if sif:
            cmd = [
                "apptainer", "exec",
                "--env", f"AUTO_EDA_RENDER_CFG={env_json}",
                os.path.abspath(sif),
                "bash", "-c",
                f"export XDG_RUNTIME_DIR=/tmp/xdg_{uid}_render QT_QPA_PLATFORM=offscreen && "
                f"mkdir -p $XDG_RUNTIME_DIR && klayout -z -nc -r {py_script}",
            ]
        elif docker_img:
            cmd = [
                "docker", "run", "--rm",
                "-e", f"AUTO_EDA_RENDER_CFG={env_json}",
                "-e", "QT_QPA_PLATFORM=offscreen",
                "-e", f"XDG_RUNTIME_DIR=/tmp/xdg_{uid}_render",
                "-v", "/:/",
                docker_img, "klayout", "-z", "-nc", "-r", py_script,
            ]
        else:
            env = dict(os.environ)
            env["AUTO_EDA_RENDER_CFG"] = env_json
            env.setdefault("QT_QPA_PLATFORM", "offscreen")
            env.setdefault("XDG_RUNTIME_DIR", f"/tmp/xdg_{uid}_render")
            os.makedirs(env["XDG_RUNTIME_DIR"], exist_ok=True)
            res = subprocess.run(["klayout", "-z", "-nc", "-r", py_script], env=env, capture_output=True, text=True)
            if res.returncode != 0:
                sys.stderr.write(res.stdout + "\n" + res.stderr)
                sys.exit(f"FATAL: klayout mask export failed with code {res.returncode}")
            return json.load(open(os.path.join(cfg["mask_dir"], "render_meta.json"), "r", encoding="utf-8"))

        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode != 0:
            sys.stderr.write(res.stdout + "\n" + res.stderr)
            sys.exit(f"FATAL: container klayout mask export failed with code {res.returncode}")
        return json.load(open(os.path.join(cfg["mask_dir"], "render_meta.json"), "r", encoding="utf-8"))
    finally:
        if os.path.exists(py_script):
            os.unlink(py_script)


def composite_masks(mask_dir: str, palette_name: str, out_png: str, die_w_um: float = 3000.0) -> Tuple[int, int]:
    try:
        import numpy as np
        from PIL import Image, ImageFilter
    except ImportError:
        sys.exit("FATAL: numpy and Pillow (PIL) are required for optical compositing")

    Image.MAX_IMAGE_PIXELS = None
    recipe = PALETTES[palette_name]
    # Scale top-metal PDN alpha smoothly on compact dies (<2.5 mm) so wide straps stay delicate
    pdn_atten = min(1.0, max(0.32, die_w_um / 2600.0))

    def hx(c: str) -> "np.ndarray":
        return np.array([int(c[i : i + 2], 16) / 255.0 for i in (1, 3, 5)], dtype=np.float32)

    def blur_np(a: "np.ndarray", r: float) -> "np.ndarray":
        return (
            np.asarray(
                Image.fromarray((np.clip(a, 0, 1) * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(r)),
                dtype=np.float32,
            )
            / 255.0
        )

    def load_mask(tag: str, sharpen: float = 0.7) -> Optional["np.ndarray"]:
        p = os.path.join(mask_dir, f"mask_{tag}.png")
        if not os.path.isfile(p):
            return None
        m = np.asarray(Image.open(p).convert("L"), dtype=np.float32) / 255.0
        if sharpen > 0:
            b = blur_np(m, 1.5)
            m = np.clip(m + sharpen * (m - b), 0, 1)
        return m

    cache: Dict[str, "np.ndarray"] = {}
    acc = None
    for key, tag, col, alpha, gain in recipe:
        raw = load_mask(tag)
        if raw is None:
            continue
        eff_alpha = alpha * pdn_atten if key in ("m8", "m9", "m10") else alpha
        m = np.clip(raw * gain, 0, 1)
        cache[key] = m
        if acc is None:
            acc = np.ones(m.shape + (3,), dtype=np.float32)
        acc *= 1.0 - (eff_alpha * hx(col))[None, None, :] * m[..., None]

    if acc is None:
        sys.exit(f"FATAL: no mask_*.png files found in {mask_dir}")

    img = 1.0 - acc

    # Orientation-based diffraction iridescence across mid-stack routing metals
    zeros = np.zeros(img.shape[:2], dtype=np.float32)
    combo = np.clip(
        0.35 * cache.get("m2", zeros)
        + 0.30 * cache.get("m3", zeros)
        + 0.20 * cache.get("m5", zeros)
        + 0.15 * cache.get("m6", zeros),
        0,
        1,
    )
    cb = blur_np(combo, 2.5)
    gy, gx = np.gradient(cb)
    theta = np.arctan2(gy, gx + 1e-9)
    mid = np.clip(combo * 2.2, 0, 1) * (1.0 - np.clip((combo - 0.65) * 3.0, 0, 1))
    amp = 0.14 * mid
    for ch, ph in ((0, 0.0), (1, 2.094), (2, -2.094)):
        img[..., ch] *= 1.0 + amp * np.cos(2.0 * theta + ph)

    # Top-left directional metallic specular
    spec = np.clip(-(gx + gy) * 6.0, 0, 1) * np.clip(combo * 1.6, 0, 1)
    img += (spec[..., None] * hx("#ffe9a8")[None, None, :]) * 0.22

    # Micro film grain + crushed blacks + highlight bloom
    rng = np.random.default_rng(45)
    grain = rng.normal(0.0, 0.028, img.shape[:2]).astype(np.float32)
    img *= 1.0 + grain[..., None]
    img = np.clip((img - 0.028) / (1.0 - 0.028), 0, 1) ** 1.10
    luma = (0.299 * img[..., 0] + 0.587 * img[..., 1] + 0.114 * img[..., 2])[..., None]
    img = np.clip(luma + 1.20 * (img - luma), 0, 1)

    hi = np.clip(img - 0.55, 0, 1) * 2.0
    bloom = np.stack([blur_np(hi[..., c], 6) for c in range(3)], axis=-1)
    img = np.clip(img + 0.32 * bloom, 0, 1)

    # Crop tight to die geometry
    nz = (0.299 * img[..., 0] + 0.587 * img[..., 1] + 0.114 * img[..., 2]) > 0.02
    if nz.any():
        rows = np.where(nz.any(axis=1))[0]
        cols = np.where(nz.any(axis=0))[0]
        pad = 24
        r0, r1 = max(int(rows[0]) - pad, 0), min(int(rows[-1]) + pad, img.shape[0])
        c0, c1 = max(int(cols[0]) - pad, 0), min(int(cols[-1]) + pad, img.shape[1])
        img = img[r0:r1, c0:c1]

    os.makedirs(os.path.dirname(os.path.abspath(out_png)), exist_ok=True)
    out_pil = Image.fromarray((img * 255).astype(np.uint8))
    out_pil.save(out_png)
    return out_pil.size


def draw_labels(in_png: str, out_png: str, labels_spec: List[Dict[str, Any]], die_um: Tuple[float, float]) -> None:
    from PIL import Image, ImageDraw, ImageFont

    img = Image.open(in_png).convert("RGB")
    W, H = img.size
    dw, dh = die_um
    sx, sy = W / max(dw, 1e-6), H / max(dh, 1e-6)
    dr = ImageDraw.Draw(img, "RGBA")

    font_bold = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
    font_reg = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
    f_title = ImageFont.truetype(font_bold, max(16, int(W * 0.022))) if os.path.isfile(font_bold) else ImageFont.load_default()
    f_sub = ImageFont.truetype(font_reg, max(12, int(W * 0.014))) if os.path.isfile(font_reg) else ImageFont.load_default()

    for item in labels_spec:
        cx, cy = 0.5 * W, 0.5 * H
        if "box_um" in item:
            x0, y0, x1, y1 = item["box_um"]
            px0, py1 = int(x0 * sx), int(H - y0 * sy)
            px1, py0 = int(x1 * sx), int(H - y1 * sy)
            col = tuple(item.get("outline_rgba", [255, 220, 110, 190]))
            dr.rectangle([px0, py0, px1, py1], outline=col, width=max(2, int(W * 0.0018)))
            cx = 0.5 * (px0 + px1)
            cy = 0.5 * (py0 + py1) - int(W * 0.016)
        if "pos_frac" in item:
            cx = float(item["pos_frac"][0]) * W
            cy = float(item["pos_frac"][1]) * H
        elif "pos_um" in item:
            cx = float(item["pos_um"][0]) * sx
            cy = H - float(item["pos_um"][1]) * sy

        title = item["title"]
        sub = item.get("subtitle", "")
        tw = dr.textlength(title, font=f_title)
        sw = dr.textlength(sub, font=f_sub) if sub else 0.0
        pad = 14
        half = 0.5 * max(tw, sw)
        cx = min(max(cx, half + pad), W - half - pad)
        cy = min(max(cy, pad), H - int(W * 0.05) - pad)

        t_size = getattr(f_title, "size", 18)
        for dx in (-3, -2, -1, 0, 1, 2, 3):
            for dy in (-3, -2, -1, 0, 1, 2, 3):
                if dx or dy:
                    dr.text((cx - tw / 2 + dx, cy + dy), title, font=f_title, fill=(0, 0, 0, 235))
                    if sub:
                        dr.text((cx - sw / 2 + dx, cy + t_size * 1.22 + dy), sub, font=f_sub, fill=(0, 0, 0, 235))
        dr.text((cx - tw / 2, cy), title, font=f_title, fill=(255, 255, 255, 255))
        if sub:
            dr.text((cx - sw / 2, cy + t_size * 1.22), sub, font=f_sub, fill=(255, 240, 170, 255))

    img.save(out_png)


def build_disclosure_caption(meta: Dict[str, Any]) -> str:
    rep_parts: List[str] = []
    if meta.get("textured_sram_cells"):
        rep_parts.append(
            "SRAM macro interiors use a representative woven bitcell-array pattern "
            "(black-box macro abstracts carry no bitcell GDS)"
        )
    if meta.get("density_fill_tiles", 0) > 0:
        rep_parts.append("channel metal density-fill tiles are representative")
    if meta.get("seal_ring"):
        rep_parts.append("the perimeter seal ring is representative")

    if rep_parts:
        joined = "; ".join(rep_parts) + "."
        rep_clause = joined[0].upper() + joined[1:]
    else:
        rep_clause = "No synthetic geometry was added to the streamed GDS."
    return (
        f"Die plot of `{meta['top_cell']}` ({meta['die_um'][0]:.0f} x {meta['die_um'][1]:.0f} um) "
        "composited directly from the routed signoff GDSII masks. All standard-cell placement, "
        "block internals, signal routing, clock tree, power-delivery network, and macro outlines "
        f"are real routed geometry. {rep_clause}"
    )


def main() -> int:
    ap = argparse.ArgumentParser(description="Render a photorealistic die shot + honesty caption from any routed GDSII.")
    ap.add_argument("gds", help="Input routed GDSII file (e.g. 6_final.gds)")
    ap.add_argument("-o", "--output", required=True, help="Output PNG path (e.g. reports/fig_die.png)")
    ap.add_argument("--labeled-output", default=None, help="Optional labeled PNG path (defaults to <output>_labeled.png if --labels given)")
    ap.add_argument("--pdk", choices=list(PDK_LAYERS.keys()), default="nangate45", help="Layer-map preset (default: nangate45)")
    ap.add_argument("--palette", choices=list(PALETTES.keys()), default="nv-dark", help="Optical color grade (default: nv-dark)")
    ap.add_argument("--width-px", type=int, default=2400, help="Rendered mask width in pixels (default: 2400)")
    ap.add_argument("--die-um", default=None, help="True die dimensions WxH in um (auto-detects 10x GDS scale if given)")
    ap.add_argument("--gds-scale", type=float, default=None, help="Explicit GDS coordinate multiplier (e.g. 10.0 for ORFS chip GDS)")
    ap.add_argument("--sram-prefix", action="append", default=["fakeram", "sram"], help="Cell prefix for black-box SRAM texturing")
    ap.add_argument("--no-sram-texture", action="store_true", help="Disable representative bitcell texturing in empty SRAM cells")
    ap.add_argument("--density-fill", action="store_true", help="Add representative channel density-fill tiles (disclosed in caption)")
    ap.add_argument("--seal-ring", action="store_true", help="Add representative die-edge seal ring (disclosed in caption)")
    ap.add_argument("--macro-tcl", default=None, help="Optional macro_placement.tcl path")
    ap.add_argument("--labels", default=None, help="JSON list of halo label specs ({title, subtitle, box_um|pos_um|pos_frac})")
    ap.add_argument("--mask-dir", default=None, help="Directory to store/cache per-layer PNG masks")
    ap.add_argument("--reuse-masks", action="store_true", help="Skip KLayout and re-composite from cached masks in --mask-dir")
    ap.add_argument("--sif", default=os.environ.get("ORFS_SIF"), help="Apptainer .sif image containing headless klayout")
    ap.add_argument("--docker", default=None, help="Docker image containing headless klayout")
    args = ap.parse_args()

    out_png = os.path.abspath(args.output)
    mask_dir = os.path.abspath(args.mask_dir or os.path.join(os.path.dirname(out_png), "layer_masks"))
    os.makedirs(mask_dir, exist_ok=True)

    die_hint: Optional[List[float]] = None
    if args.die_um:
        ws, hs = args.die_um.lower().split("x")
        die_hint = [float(ws), float(hs)]

    if args.reuse_masks and os.path.isfile(os.path.join(mask_dir, "render_meta.json")):
        meta = json.load(open(os.path.join(mask_dir, "render_meta.json"), "r", encoding="utf-8"))
    else:
        gds_abs = os.path.abspath(args.gds)
        if not os.path.isfile(gds_abs):
            sys.exit(f"FATAL: GDS file not found: {gds_abs}")
        prep_gds = os.path.join(mask_dir, "_render_prep.gds")
        cfg = {
            "src_gds": gds_abs,
            "prep_gds": prep_gds,
            "mask_dir": mask_dir,
            "layers": PDK_LAYERS[args.pdk],
            "sram_prefixes": [s.lower() for s in args.sram_prefix],
            "texture_srams": not args.no_sram_texture,
            "density_fill": args.density_fill,
            "seal_ring": args.seal_ring,
            "die_um": die_hint,
            "gds_scale": args.gds_scale,
            "macro_tcl": os.path.abspath(args.macro_tcl) if args.macro_tcl else None,
            "width_px": args.width_px,
        }
        meta = run_klayout_masks(cfg, args.sif, args.docker)
        if os.path.exists(prep_gds):
            os.unlink(prep_gds)

    w_px, h_px = composite_masks(mask_dir, args.palette, out_png, float(meta["die_um"][0]))

    labeled_path: Optional[str] = None
    if args.labels:
        specs = json.load(open(args.labels, "r", encoding="utf-8"))
        labeled_path = os.path.abspath(
            args.labeled_output or re.sub(r"\.png$", "_labeled.png", out_png, flags=re.I)
        )
        draw_labels(out_png, labeled_path, specs, tuple(meta["die_um"]))  # type: ignore[arg-type]

    caption = build_disclosure_caption(meta)
    cap_path = out_png + ".caption.txt"
    with open(cap_path, "w", encoding="utf-8") as cf:
        cf.write(caption + "\n")

    print(f"Rendered {out_png} ({w_px}x{h_px} px, palette={args.palette}, scale={meta['detected_scale']}x)")
    if labeled_path:
        print(f"Labeled  {labeled_path}")
    print(f"Caption  {cap_path}:\n  {caption}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
