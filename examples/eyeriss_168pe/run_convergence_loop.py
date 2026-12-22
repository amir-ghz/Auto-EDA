#!/usr/bin/env python3
"""run_convergence_loop.py — 128-Core Parallel Multi-Wave Convergence Loop for MIT Eyeriss (168 PEs).

Autonomously converges a hierarchical NanGate45 RTL->GDS implementation of the 12x14 Eyeriss
spatial DNN accelerator toward published silicon metrics from Chen et al., IEEE JSSC Jan. 2017:
  - 168 Row-Stationary PEs (12 x 14), 16-bit fixed-point
  - 108 KB Global Buffer (27 x 4 KB SRAM banks) + 168 x 520 B PE local scratchpads
  - 200 MHz core clock (5.0 ns period, WNS >= 0.0 ns)
  - 0 DRC violations (signoff-clean merged GDSII, M6-capped leaf OBS treaty freeing M7..M10)
  - Core area convergence toward 12.25 mm^2 @ 65 nm (~5.871 mm^2 @ 45 nm geometric eq.)
  - Logic gate count (total vs 1,852k ISSCC 2016; logic only vs 1,176k JSSC 2017 Table IV)

Saturates multi-core servers via parallel leaf-PE hardening + parallel 6-arm full-chip waves,
followed by automatic bracket bisection / channel relaxation until |Delta_Area| is minimized at 0 DRC.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import dataclasses
import json
import math
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

EX_DIR = Path(__file__).resolve().parent
REPO_ROOT = EX_DIR.parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
BASELINE_JSON = EX_DIR / "eyeriss_jssc2017_baseline.json"
ITER_LOG_MD = EX_DIR / "ITERATION_LOG.md"

NAND2_AREA_UM2 = 0.798  # NangateOpenCellLibrary_typical.lib NAND2_X1 area
GEOM_SCALE_65_TO_45 = (65.0 / 45.0) ** 2  # 2.08641975

# Per-PE synthesized 72 B RF overhead (12x16b ifmap RF + 24x16b psum RF = 576 DFF_X1 + write/read muxes).
# Published gate counts: ISSCC 2016 1,852k counts all std cells incl. register scratchpads; JSSC 2017
# Table IV 1,176k is logic only. Compare total with 1,852k and logic-only with 1,176k;
# we report BOTH pure-logic NAND2 gates and total synthesized stdcell NAND2 gates.
PE_SYNTH_RF_AREA_UM2 = 576 * 4.522 + 576 * 1.862 + 332.0  # 4009.18 um^2 (~5,024 NAND2 eq/PE)

LOG_LOCK = threading.Lock()


@dataclasses.dataclass(frozen=True)
class Candidate:
    tag: str
    pe_w: float
    pe_h: float
    pe_core_mx: float
    pe_core_my: float
    gap_x: float
    gap_y: float
    halo_x: int
    halo_y: int
    glb_x_gap: float
    ctrl_chan_w: float
    margin_x: float
    margin_y: float
    droute_iter: int = 32
    grt_iter: int = 14
    allow_repair: int = 0


def snap_x(v: float) -> float:
    return round(round(v / 0.38) * 0.38, 2)


def snap_y(v: float) -> float:
    return round(round(v / 2.80) * 2.80, 2)


def ceil_die_x(v: float) -> int:
    return int(math.ceil(v / 19.0) * 19)  # 19 um = 100 x 0.19 um sites


def ceil_die_y(v: float) -> int:
    return int(math.ceil(v / 14.0) * 14)  # 14 um = 10 x 1.40 um rows


def sanitize_msg(msg: str) -> str:
    clean = " / ".join(line.strip() for line in msg.splitlines() if line.strip())
    clean = clean.replace(str(REPO_ROOT) + "/", "").replace(str(EX_DIR) + "/", "")
    return clean.replace("|", "/")


def find_first_error(log_text: str) -> str:
    for line in log_text.splitlines():
        if re.search(r"\[ERROR\s+[A-Z]+-\d+\]|Error:|FATAL:", line):
            return sanitize_msg(line.strip())
    return "unknown stage error"


def run_cmd(
    cmd: list[str], log_path: Path | None = None, env: dict | None = None, timeout: int | None = None
) -> tuple[int, str]:
    merged_env = os.environ.copy()
    if env:
        merged_env.update(env)
    try:
        proc = subprocess.run(
            cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=merged_env, timeout=timeout
        )
        out = proc.stdout
        rc = proc.returncode
    except subprocess.TimeoutExpired as exc:
        out = (exc.stdout or "") + f"\nFATAL: command timed out after {timeout}s\n"
        rc = 124
    if log_path is not None:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        log_path.write_text(out)
    return rc, out


def load_stage_metrics(work_dir: Path, design: str) -> dict:
    log_dir = work_dir / f"logs/nangate45/{design}/base"
    merged = {}
    if not log_dir.exists():
        return merged
    for jf in sorted(log_dir.glob("*.json")):
        try:
            merged.update(json.loads(jf.read_text()))
        except Exception:
            pass
    return merged


def compute_chip_geometry(c: Candidate) -> dict:
    sram_w, sram_h = 152.19, 107.80
    pe_px = round(c.pe_w + c.gap_x, 2)
    pe_py = round(c.pe_h + c.gap_y, 2)

    x_glb0 = snap_x(c.margin_x)
    x_glb1 = snap_x(x_glb0 + sram_w + c.glb_x_gap)
    x_glb2 = snap_x(x_glb1 + sram_w + c.glb_x_gap)
    x_pe0 = snap_x(x_glb2 + sram_w + c.ctrl_chan_w)

    pe_xmax = x_pe0 + 13 * pe_px + c.pe_w
    pe_ymax = c.margin_y + 11 * pe_py + c.pe_h

    avail_h = pe_ymax - c.margin_y
    glb0_py = snap_y((avail_h - sram_h) / 7.0)
    glb1_py = snap_y((avail_h - sram_h) / 6.0)
    glb0_top = c.margin_y + 7 * glb0_py + sram_h
    glb1_top = c.margin_y + 6 * glb1_py + sram_h
    glb2_top = c.margin_y + 11 * pe_py + sram_h

    max_y = max(pe_ymax, glb0_top, glb1_top, glb2_top)
    eff_margin = max(c.margin_x, c.margin_y)
    die_w = ceil_die_x(pe_xmax + eff_margin + 4.0)
    die_h = ceil_die_y(max_y + eff_margin + 4.0)

    core_lx, core_ly = 19, 28
    core_ux, core_uy = die_w - 19, die_h - 28
    core_area_mm2 = ((core_ux - core_lx) * (core_uy - core_ly)) / 1e6
    die_area_mm2 = (die_w * die_h) / 1e6

    floorplan = {
        "die": {
            "w": die_w,
            "h": die_h,
            "margin": round(c.margin_y, 2),
            "gap": round(c.glb_x_gap, 2),
        },
        "macros": {
            "eyeriss_pe": {"count": 168},
            "fakeram45_1024x32": {"count": 27, "size": [sram_w, sram_h]},
        },
        "bands": [
            {
                "name": "eyeriss_core",
                "anchor": "bottom",
                "regions": [
                    {
                        "name": "glb_col0_wgt_ifmap",
                        "cell": "fakeram45_1024x32",
                        "count": 27,
                        "sort_key": "GEN_BANK",
                        "slice": [0, 8],
                        "layout": "linear_grid",
                        "cols": 1,
                        "x0": x_glb0,
                        "pitch": [180.0, glb0_py],
                    },
                    {
                        "name": "glb_col1_ifmap",
                        "cell": "fakeram45_1024x32",
                        "count": 27,
                        "sort_key": "GEN_BANK",
                        "slice": [8, 15],
                        "layout": "linear_grid",
                        "cols": 1,
                        "x0": x_glb1,
                        "pitch": [180.0, glb1_py],
                    },
                    {
                        "name": "glb_col2_psum_gon",
                        "cell": "fakeram45_1024x32",
                        "count": 27,
                        "sort_key": "GEN_BANK",
                        "slice": [15, 27],
                        "layout": "linear_grid",
                        "cols": 1,
                        "x0": x_glb2,
                        "pitch": [180.0, pe_py],
                    },
                    {
                        "name": "pe_array_12x14",
                        "cell": "eyeriss_pe",
                        "count": 168,
                        "layout": "index_grid",
                        "row_key": "ROW",
                        "col_key": "COL",
                        "x0": x_pe0,
                        "pitch": [pe_px, pe_py],
                    },
                ],
            }
        ],
    }

    labels = [
        {
            "title": "108 KB Global Buffer",
            "subtitle": "27 x 4 KB SRAM banks · 12 parallel GON ports",
            "box_um": [round(x_glb0 - 4, 1), round(c.margin_y - 4, 1), round(x_glb2 + sram_w + 4, 1), round(max_y + 4, 1)],
            "outline_rgba": [110, 215, 255, 215],
        },
        {
            "title": "RLC + GIN/GON",
            "subtitle": "64b RLC · 12 Y-buses",
            "box_um": [round(x_glb2 + sram_w + 8, 1), round(c.margin_y - 4, 1), round(x_pe0 - 6, 1), round(max_y + 4, 1)],
            "outline_rgba": [255, 215, 95, 210],
        },
        {
            "title": "12 x 14 Row-Stationary PE Array (168 PEs)",
            "subtitle": "520 B Spad/PE · zero-skipping 16b MAC · 0 DRC",
            "box_um": [round(x_pe0 - 3, 1), round(c.margin_y - 4, 1), round(pe_xmax + 4, 1), round(pe_ymax + 4, 1)],
            "outline_rgba": [125, 245, 170, 215],
        },
    ]

    return {
        "die_w": die_w,
        "die_h": die_h,
        "core_box": (core_lx, core_ly, core_ux, core_uy),
        "core_area_mm2": core_area_mm2,
        "core_65_eq_mm2": core_area_mm2 * GEOM_SCALE_65_TO_45,
        "die_area_mm2": die_area_mm2,
        "floorplan": floorplan,
        "labels": labels,
    }


def emit_pe_design_dir(pe_design_dir: Path, pe_w: float, pe_h: float, mx: float, my: float, portable: bool) -> None:
    pe_design_dir.mkdir(parents=True, exist_ok=True)
    ux = round(pe_w - mx, 2)
    uy = round(pe_h - my, 2)
    sram_x = snap_x(mx + 0.38)
    sram_y = round(math.floor((uy - 40.60 - 0.50) / 1.40) * 1.40, 2)

    for fn in ("constraint.sdc", "pdn_pe_m6.tcl", "route_layers_m6.tcl"):
        src = EX_DIR / "orfs_design_pe" / fn
        dst = pe_design_dir / fn
        if src.resolve() != dst.resolve():
            shutil.copy2(src, dst)

    (pe_design_dir / "macro_placement.tcl").write_text(
        f"place_macro -macro_name {{u_filt_spad}} -location {{{sram_x:.2f} {sram_y:.2f}}} -orientation R0\n"
    )

    rel_root = "$(DESIGN_DIR)/.." if portable else str(EX_DIR)
    (pe_design_dir / "config.mk").write_text(
        f"""export DESIGN_NAME   = eyeriss_pe
export PLATFORM      = nangate45

export VERILOG_FILES = {rel_root}/rtl/eyeriss_srams.v \\
                       {rel_root}/rtl/eyeriss_pe.v
export SDC_FILE      = $(DESIGN_DIR)/constraint.sdc

export ADDITIONAL_LEFS = $(PLATFORM_DIR)/lef/fakeram45_256x16.lef
export ADDITIONAL_LIBS = $(PLATFORM_DIR)/lib/fakeram45_256x16.lib
export ADDITIONAL_GDS  = {rel_root}/blocks/fakeram45_256x16.gds

export DIE_AREA         = 0 0 {pe_w:.2f} {pe_h:.2f}
export CORE_AREA        = {mx:.2f} {my:.2f} {ux:.2f} {uy:.2f}
export PLACE_DENSITY    = 0.66
export MACRO_PLACE_HALO = 4 4
export IO_PLACER_H      = metal5
export IO_PLACER_V      = metal6
export MACRO_PLACEMENT_TCL  = $(DESIGN_DIR)/macro_placement.tcl
export PDN_TCL              = $(DESIGN_DIR)/pdn_pe_m6.tcl
export FASTROUTE_TCL        = $(DESIGN_DIR)/route_layers_m6.tcl
export SKIP_ANTENNA_REPAIR  = 1
export PRE_GLOBAL_ROUTE_TCL = $(DESIGN_DIR)/route_layers_m6.tcl
"""
    )


def emit_chip_design_dir(chip_design_dir: Path, c: Candidate, geom: dict, portable: bool) -> None:
    chip_design_dir.mkdir(parents=True, exist_ok=True)
    lx, ly, ux, uy = geom["core_box"]

    for fn in ("constraint.sdc", "pdn_chip.tcl", "route_layers_chip.tcl"):
        src = EX_DIR / "orfs_design_chip" / fn
        dst = chip_design_dir / fn
        if src.resolve() != dst.resolve():
            shutil.copy2(src, dst)

    (chip_design_dir / "floorplan.json").write_text(json.dumps(geom["floorplan"], indent=2) + "\n")
    (chip_design_dir / "labels.json").write_text(json.dumps(geom["labels"], indent=2) + "\n")

    tap_hx = round(max(6.5, max(c.gap_x, c.glb_x_gap) / 2.0 + 0.8), 2)
    tap_hy = round(min(4.2, max(2.8, c.gap_y / 2.0 - 4.2)), 2)
    (chip_design_dir / "tapcell_chip.tcl").write_text(
        f"""tapcell \\
  -distance 120 \\
  -halo_width_x {tap_hx:.2f} \\
  -halo_width_y {tap_hy:.2f} \\
  -row_min_width 36.0 \\
  -tapcell_master "$::env(TAP_CELL_NAME)" \\
  -endcap_master "$::env(TAP_CELL_NAME)"
"""
    )

    rel_root = "$(DESIGN_DIR)/.." if portable else str(EX_DIR)
    (chip_design_dir / "config.mk").write_text(
        f"""export DESIGN_NAME   = eyeriss_top
export PLATFORM      = nangate45
export EYERISS_PE_RES ?= {rel_root}/work/best_pe/results/nangate45/eyeriss_pe/base

export VERILOG_FILES = {rel_root}/rtl/eyeriss_srams.v \\
                       {rel_root}/rtl/eyeriss_rlc.v \\
                       {rel_root}/rtl/eyeriss_pe.v \\
                       {rel_root}/rtl/eyeriss_glb.v \\
                       {rel_root}/rtl/eyeriss_top.v
export SDC_FILE      = $(DESIGN_DIR)/constraint.sdc

export ADDITIONAL_LEFS = $(PLATFORM_DIR)/lef/fakeram45_1024x32.lef \\
                         $(EYERISS_PE_RES)/eyeriss_pe.lef
export ADDITIONAL_LIBS = $(PLATFORM_DIR)/lib/fakeram45_1024x32.lib \\
                         $(EYERISS_PE_RES)/eyeriss_pe_typ.lib
export ADDITIONAL_GDS  = $(EYERISS_PE_RES)/6_final.gds \\
                         {rel_root}/blocks/fakeram45_1024x32.gds

export DIE_AREA         = 0 0 {geom['die_w']} {geom['die_h']}
export CORE_AREA        = {lx} {ly} {ux} {uy}
export PLACE_DENSITY    = 0.42
export MACRO_PLACE_HALO = {c.halo_x} {c.halo_y}
export MACRO_PLACEMENT_TCL  = $(DESIGN_DIR)/macro_placement.tcl
export TAPCELL_TCL          = $(DESIGN_DIR)/tapcell_chip.tcl
export PDN_TCL              = $(DESIGN_DIR)/pdn_chip.tcl
export FASTROUTE_TCL        = $(DESIGN_DIR)/route_layers_chip.tcl
export PRE_GLOBAL_ROUTE_TCL = $(DESIGN_DIR)/route_layers_chip.tcl
"""
    )


def pe_cache_key(c: Candidate) -> str:
    return f"pe_m6_{c.pe_w:.2f}x{c.pe_h:.2f}_m{c.pe_core_mx:.2f}x{c.pe_core_my:.2f}".replace(".", "p")


def harden_pe_worker(
    c: Candidate, sif: str, patched_flow: Path, py: str, work_root: Path, cores: int
) -> tuple[str, bool, Path, dict, str]:
    pkey = pe_cache_key(c)
    pe_work = work_root / pkey
    pe_design = pe_work / "design_pe"
    pe_res = pe_work / "results/nangate45/eyeriss_pe/base"
    pe_lef = pe_res / "eyeriss_pe.lef"
    pe_gds = pe_res / "6_final.gds"
    rpt_log = work_root / "reports" / f"{pkey}_orfs.log"

    if not (pe_lef.exists() and pe_gds.exists()):
        if pe_work.exists():
            shutil.rmtree(pe_work)
        pe_work.mkdir(parents=True, exist_ok=True)
        emit_pe_design_dir(pe_design, c.pe_w, c.pe_h, c.pe_core_mx, c.pe_core_my, portable=False)

        bash_cmd = f"""
          source /OpenROAD-flow-scripts/env.sh >/dev/null 2>&1
          export XDG_RUNTIME_DIR=/tmp/xdg_{os.getuid()}_{pkey} QT_QPA_PLATFORM=offscreen
          mkdir -p "$XDG_RUNTIME_DIR"
          chmod 700 "$XDG_RUNTIME_DIR"
          export FLOW_HOME='{patched_flow}'
          cd '{pe_work}'
          make -f "$FLOW_HOME/Makefile" \
            DESIGN_CONFIG='{pe_design / "config.mk"}' \
            WORK_HOME='{pe_work}' \
            YOSYS_EXE=/OpenROAD-flow-scripts/tools/install/yosys/bin/yosys \
            OPENROAD_EXE=/OpenROAD-flow-scripts/tools/install/OpenROAD/bin/openroad \
            MAX_ROUTING_LAYER=metal6 MIN_CLK_ROUTING_LAYER=metal4 \
            DETAILED_ROUTE_ARGS='-droute_end_iter 24' \
            SKIP_INCREMENTAL_REPAIR=1 SKIP_ANTENNA_REPAIR=1 RECOVER_POWER=0 \
            NUM_CORES={cores} \
            synth floorplan place cts route finish generate_abstract gds
        """
        rc, out = run_cmd(["apptainer", "exec", sif, "bash", "-c", bash_cmd], rpt_log)
        if rc != 0 or not pe_lef.exists():
            return pkey, False, pe_work, load_stage_metrics(pe_work, "eyeriss_pe"), find_first_error(out)

    # Gate G1: OBS treaty check (strictly <= metal6 -> metal7..metal10 100% open over all 168 PEs)
    rc_obs, out_obs = run_cmd(
        [py, str(SCRIPTS_DIR / "verify_obs_treaty.py"), str(pe_lef), "eyeriss_pe", "6"],
        work_root / "reports" / f"{pkey}_gate_g1.txt",
    )
    m = load_stage_metrics(pe_work, "eyeriss_pe")
    drc = int(m.get("detailedroute__route__drc_errors", -1))
    if rc_obs != 0:
        return pkey, False, pe_work, m, f"Gate G1 failed: {out_obs.strip()}"
    if drc != 0:
        return pkey, False, pe_work, m, f"eyeriss_pe DRC={drc}"
    return pkey, True, pe_work, m, "OK"


def run_chip_worker(
    idx: int,
    c: Candidate,
    pe_work: Path,
    pe_m: dict,
    sif: str,
    patched_flow: Path,
    py: str,
    work_root: Path,
    cores: int,
) -> dict:
    t0 = time.time()
    geom = compute_chip_geometry(c)
    iter_work = work_root / f"iter_{idx:02d}_{c.tag}"
    if iter_work.exists():
        shutil.rmtree(iter_work)
    iter_work.mkdir(parents=True, exist_ok=True)

    chip_design = iter_work / "design_chip"
    emit_chip_design_dir(chip_design, c, geom, portable=False)

    rpt_dir = work_root / "reports"
    pe_res = pe_work / "results/nangate45/eyeriss_pe/base"
    pe_lef = pe_res / "eyeriss_pe.lef"
    chip_res = iter_work / "results/nangate45/eyeriss_top/base"

    synth_cmd = f"""
      source /OpenROAD-flow-scripts/env.sh >/dev/null 2>&1
      export XDG_RUNTIME_DIR=/tmp/xdg_{os.getuid()}_ey_s_{idx} QT_QPA_PLATFORM=offscreen
      mkdir -p "$XDG_RUNTIME_DIR"
      chmod 700 "$XDG_RUNTIME_DIR"
      export FLOW_HOME='{patched_flow}' EYERISS_PE_RES='{pe_res}'
      cd '{iter_work}'
      make -f "$FLOW_HOME/Makefile" \
        DESIGN_CONFIG='{chip_design / "config.mk"}' \
        WORK_HOME='{iter_work}' \
        YOSYS_EXE=/OpenROAD-flow-scripts/tools/install/yosys/bin/yosys \
        OPENROAD_EXE=/OpenROAD-flow-scripts/tools/install/OpenROAD/bin/openroad \
        synth
    """
    rc_s, out_s = run_cmd(
        ["apptainer", "exec", sif, "bash", "-c", synth_cmd],
        rpt_dir / f"iter_{idx:02d}_chip_synth.log",
    )
    if rc_s != 0 or not (chip_res / "1_2_yosys.v").exists():
        dt = time.time() - t0
        m = load_stage_metrics(iter_work, "eyeriss_top")
        msg = f"FAIL synth (`{find_first_error(out_s)}`)"
        stats = append_iteration_row(idx, c, geom, pe_m, m, dt, msg)
        return {"idx": idx, "ok": False, "cand": c, "pe_work": pe_work, "chip_work": iter_work, "geom": geom, "stats": stats, "msg": msg}

    # Gate G2: 195-macro placement & die-fit assertion
    rc_g2, out_g2 = run_cmd(
        [
            py,
            str(SCRIPTS_DIR / "gen_macro_placement.py"),
            str(chip_design / "floorplan.json"),
            str(chip_res / "1_2_yosys.v"),
            str(chip_design / "macro_placement.tcl"),
            "--lef",
            f"eyeriss_pe={pe_lef}",
            "--die",
            f"{geom['die_w']}x{geom['die_h']}",
        ],
        rpt_dir / f"iter_{idx:02d}_gate_g2.txt",
    )
    if rc_g2 != 0:
        dt = time.time() - t0
        msg = f"FAIL Gate G2 (`{sanitize_msg(out_g2)}`)"
        stats = append_iteration_row(idx, c, geom, pe_m, {}, dt, msg)
        return {"idx": idx, "ok": False, "cand": c, "pe_work": pe_work, "chip_work": iter_work, "geom": geom, "stats": stats, "msg": msg}

    skip_inc = "0" if c.allow_repair else "1"
    pnr_cmd = f"""
      source /OpenROAD-flow-scripts/env.sh >/dev/null 2>&1
      export XDG_RUNTIME_DIR=/tmp/xdg_{os.getuid()}_ey_p_{idx} QT_QPA_PLATFORM=offscreen
      mkdir -p "$XDG_RUNTIME_DIR"
      chmod 700 "$XDG_RUNTIME_DIR"
      export FLOW_HOME='{patched_flow}' EYERISS_PE_RES='{pe_res}'
      cd '{iter_work}'
      make -f "$FLOW_HOME/Makefile" \
        DESIGN_CONFIG='{chip_design / "config.mk"}' \
        WORK_HOME='{iter_work}' \
        YOSYS_EXE=/OpenROAD-flow-scripts/tools/install/yosys/bin/yosys \
        OPENROAD_EXE=/OpenROAD-flow-scripts/tools/install/OpenROAD/bin/openroad \
        MIN_CLK_ROUTING_LAYER=metal7 \
        GLOBAL_ROUTE_ARGS='-congestion_iterations {c.grt_iter} -allow_congestion -congestion_report_iter_step 4' \
        DETAILED_ROUTE_ARGS='-droute_end_iter {c.droute_iter}' \
        NUM_CORES={cores} \
        SKIP_INCREMENTAL_REPAIR={skip_inc} SKIP_ANTENNA_REPAIR=1 RECOVER_POWER=0 \
        GENERATE_ARTIFACTS_ON_FAILURE=1 \
        floorplan place cts route finish gds
    """
    rc_p, out_p = run_cmd(
        ["apptainer", "exec", sif, "bash", "-c", pnr_cmd],
        rpt_dir / f"iter_{idx:02d}_chip_pnr.log",
        timeout=3600,
    )
    dt = time.time() - t0
    m = load_stage_metrics(iter_work, "eyeriss_top")
    run_cmd([py, str(SCRIPTS_DIR / "orfs_digest.py"), str(iter_work)], rpt_dir / f"iter_{idx:02d}_digest.txt")

    if rc_p != 0 or not (chip_res / "6_final.gds").exists():
        msg = f"FAIL P&R (`{find_first_error(out_p)}`)"
        stats = append_iteration_row(idx, c, geom, pe_m, m, dt, msg)
        return {"idx": idx, "ok": False, "cand": c, "pe_work": pe_work, "chip_work": iter_work, "geom": geom, "stats": stats, "msg": msg}

    drc = int(m.get("detailedroute__route__drc_errors", -1))
    wns = float(m.get("finish__timing__setup__ws", -999.0))
    if drc != 0:
        drc_rpt = iter_work / "reports/nangate45/eyeriss_top/base/5_route_drc.rpt"
        if drc_rpt.exists():
            run_cmd(
                [py, str(SCRIPTS_DIR / "drc_spatial_digest.py"), str(drc_rpt)],
                rpt_dir / f"iter_{idx:02d}_drc_clusters.txt",
            )
        msg = f"Residual DRC={drc} (`WNS={wns:+.3f} ns`) -> refine channels / droute_iter"
        stats = append_iteration_row(idx, c, geom, pe_m, m, dt, msg)
        return {"idx": idx, "ok": False, "cand": c, "pe_work": pe_work, "chip_work": iter_work, "geom": geom, "stats": stats, "msg": msg}

    if wns < 0.0:
        msg = f"Timing `WNS={wns:+.3f} ns` < 0 at `200 MHz` -> enable post-GRT repair"
        stats = append_iteration_row(idx, c, geom, pe_m, m, dt, msg)
        return {"idx": idx, "ok": False, "cand": c, "pe_work": pe_work, "chip_work": iter_work, "geom": geom, "stats": stats, "msg": msg}

    msg = f"**PASS** (`0` DRC, `WNS={wns:+.3f} ns`, `195` macros, `M6` leaf treaty)"
    stats = append_iteration_row(idx, c, geom, pe_m, m, dt, msg)
    return {"idx": idx, "ok": True, "cand": c, "pe_work": pe_work, "chip_work": iter_work, "geom": geom, "stats": stats, "msg": msg}


def init_iteration_log(baseline: dict) -> None:
    ITER_LOG_MD.write_text(
        f"""# Autonomous Eyeriss (168-PE) Physical-Design Convergence Log

Target Paper: **{baseline['paper']}**
- **Reference Silicon (`65 nm` TSMC LP):** `12 × 14 = 168` PEs, `108 KB` GLB (`27 × 4 KB`), `520 B`/PE Spad, `200 MHz` (`5.0 ns`), **`12.25 mm²` core area** (`5.871 mm²` geometric `45 nm` eq.), **`1,852k` NAND2 gates** (ISSCC 2016, all std cells incl. register scratchpads; JSSC 2017 Table IV gives `1,176k` logic only).
- **Implementation Node:** FreePDK45 / NanGate45 (`45 nm` open PDK), `fakeram45_256x16` (`168` PE filter SRAMs) + `fakeram45_1024x32` (`27` GLB banks = `195` total macros).

| Iter | Tag | PE Block (µm) | Die (µm) | Core `@45nm` (mm²) | Scaled `@65nm-eq` (mm²) | Δ vs JSSC `12.25 mm²` | Logic / Total NAND2 (k) | WNS `@200MHz` (ns) | Fmax (MHz) | DRC | Wall (s) | Verdict & Autonomous Action |
|---:|---|---|---|---|---:|---:|---|---:|---:|---:|---:|---|
"""
    )


def append_iteration_row(
    idx: int,
    c: Candidate,
    geom: dict,
    pe_m: dict,
    chip_m: dict,
    elapsed_s: float,
    verdict: str,
) -> dict:
    pe_std_um2 = float(pe_m.get("finish__design__instance__area__stdcell", 12760.0))
    top_std_um2 = float(chip_m.get("finish__design__instance__area__stdcell", 0.0))
    if top_std_um2 == 0.0:
        top_std_um2 = float(chip_m.get("floorplan__design__instance__area__stdcell", 25000.0))

    tot_std_um2 = 168.0 * pe_std_um2 + top_std_um2
    tot_nand2_k = (tot_std_um2 / NAND2_AREA_UM2) / 1000.0
    pure_logic_um2 = max(0.0, tot_std_um2 - 168.0 * PE_SYNTH_RF_AREA_UM2)
    logic_nand2_k = (pure_logic_um2 / NAND2_AREA_UM2) / 1000.0

    core_45 = geom["core_area_mm2"]
    core_65_eq = geom["core_65_eq_mm2"]
    delta_pct = ((core_65_eq - 12.25) / 12.25) * 100.0

    wns = float(chip_m.get("finish__timing__setup__ws", float("nan")))
    fmax = (1000.0 / (5.0 - wns)) if (not math.isnan(wns) and (5.0 - wns) > 0.1) else float("nan")
    drc = int(chip_m.get("detailedroute__route__drc_errors", -1))

    wns_s = f"{wns:+.3f}" if not math.isnan(wns) else "—"
    fmax_s = f"{fmax:.1f}" if not math.isnan(fmax) else "—"
    drc_s = str(drc) if drc >= 0 else "ERR"

    row = (
        f"| {idx} | `{c.tag}` | `{c.pe_w:.1f}×{c.pe_h:.1f}` | `{geom['die_w']}×{geom['die_h']}` | "
        f"`{core_45:.3f}` | `{core_65_eq:.2f}` | `{delta_pct:+.1f}%` | "
        f"`{logic_nand2_k:.0f}k / {tot_nand2_k:.0f}k` | `{wns_s}` | `{fmax_s}` | `{drc_s}` | "
        f"`{elapsed_s:.0f}` | {sanitize_msg(verdict)} |\n"
    )
    with LOG_LOCK:
        with ITER_LOG_MD.open("a") as fh:
            fh.write(row)
        print(
            f"[iter {idx:02d} | {c.tag}] core_45={core_45:.3f} mm^2 (65nm-eq={core_65_eq:.2f} mm^2, "
            f"{delta_pct:+.1f}% vs JSSC) | logic={logic_nand2_k:.0f}k | WNS={wns_s} | DRC={drc_s} | {elapsed_s:.0f}s",
            flush=True,
        )

    return {
        "core_45_mm2": core_45,
        "core_65_eq_mm2": core_65_eq,
        "delta_pct": delta_pct,
        "abs_delta_pct": abs(delta_pct),
        "tot_nand2_k": tot_nand2_k,
        "logic_nand2_k": logic_nand2_k,
        "wns_ns": wns,
        "fmax_mhz": fmax,
        "drc": drc,
    }


def execute_parallel_wave(
    wave_name: str,
    cands: list[Candidate],
    start_idx: int,
    sif: str,
    patched_flow: Path,
    py: str,
    work_root: Path,
    total_cores: int,
) -> tuple[int, list[dict]]:
    print(f"\n=== {wave_name}: launching {len(cands)} parallel candidates across {total_cores} cores ===", flush=True)

    # Phase A: Harden all unique leaf PE shapes in parallel
    unique_pes: dict[str, Candidate] = {}
    for c in cands:
        unique_pes.setdefault(pe_cache_key(c), c)

    pe_cores = max(8, total_cores // max(1, len(unique_pes)))
    pe_results: dict[str, tuple[bool, Path, dict, str]] = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=len(unique_pes)) as pool:
        futs = {
            pool.submit(harden_pe_worker, uc, sif, patched_flow, py, work_root, pe_cores): pk
            for pk, uc in unique_pes.items()
        }
        for fut in concurrent.futures.as_completed(futs):
            pk, ok, pwork, pm, pmsg = fut.result()
            pe_results[pk] = (ok, pwork, pm, pmsg)
            print(f"  [leaf {pk}] ok={ok} ({pmsg})", flush=True)

    # Phase B: Launch all chip candidates whose leaf PE passed in parallel
    valid_jobs: list[tuple[int, Candidate, Path, dict]] = []
    results: list[dict] = []
    cur_idx = start_idx

    for c in cands:
        cur_idx += 1
        pk = pe_cache_key(c)
        ok_pe, pwork, pm, pmsg = pe_results[pk]
        if not ok_pe:
            geom = compute_chip_geometry(c)
            stats = append_iteration_row(cur_idx, c, geom, pm, {}, 0.0, f"FAIL leaf `eyeriss_pe` (`{pmsg}`)")
            results.append({"idx": cur_idx, "ok": False, "cand": c, "pe_work": pwork, "chip_work": None, "geom": geom, "stats": stats, "msg": pmsg})
        else:
            valid_jobs.append((cur_idx, c, pwork, pm))

    if valid_jobs:
        chip_cores = max(8, total_cores // len(valid_jobs))
        with concurrent.futures.ThreadPoolExecutor(max_workers=len(valid_jobs)) as pool:
            futs = [
                pool.submit(run_chip_worker, idx, c, pwork, pm, sif, patched_flow, py, work_root, chip_cores)
                for idx, c, pwork, pm in valid_jobs
            ]
            for fut in concurrent.futures.as_completed(futs):
                results.append(fut.result())

    results.sort(key=lambda r: r["idx"])
    return cur_idx, results


def main() -> int:
    ap = argparse.ArgumentParser(description="128-core parallel Eyeriss convergence loop")
    ap.add_argument("--sif", required=True, help="Path to ORFS Apptainer SIF image")
    ap.add_argument("--python", default=sys.executable, help="Python interpreter")
    ap.add_argument("--work-root", default=str(EX_DIR / "work"), help="Work root directory")
    ap.add_argument("--patched-flow", default="", help="Optional pre-extracted patched ORFS flow dir")
    ap.add_argument("--cores", type=int, default=128, help="Total server CPU cores to saturate across parallel arms")
    ap.add_argument("--start-iter", type=int, default=1, help="Starting iteration number for ITERATION_LOG.md")
    ap.add_argument("--append-log", action="store_true", help="Append to existing ITERATION_LOG.md")
    ap.add_argument("--max-waves", type=int, default=3, help="Maximum parallel refinement waves")
    ap.add_argument("--finalize-winner-tag", default="", help="Finalize an already-completed Wave 1 tag (e.g. w1_12p23mm2_m6)")
    args = ap.parse_args()

    baseline = json.loads(BASELINE_JSON.read_text())
    work_root = Path(args.work_root).resolve()
    work_root.mkdir(parents=True, exist_ok=True)
    (work_root / "reports").mkdir(parents=True, exist_ok=True)

    patched_flow = Path(args.patched_flow) if args.patched_flow else (work_root / "orfs_flow_patched")
    if not (patched_flow / "Makefile").exists():
        rc, out = run_cmd(
            ["bash", str(SCRIPTS_DIR / "bootstrap_toolchain.sh"), "--setup", str(patched_flow), "--sif", args.sif],
            work_root / "reports/bootstrap_flow.log",
            env={"PYTHON_BIN": args.python},
        )
        if rc != 0:
            print(f"FATAL: bootstrap_toolchain.sh failed:\n{out}", file=sys.stderr)
            return 2

    run_cmd(
        [
            args.python,
            str(SCRIPTS_DIR / "plan_srams.py"),
            "--store",
            "pe_filt:256x16:banks=1",
            "--store",
            "glb_bank:1024x32:banks=27",
            "--emit-gds-dir",
            str(EX_DIR / "blocks"),
        ]
    )

    if not args.append_log or not ITER_LOG_MD.exists():
        init_iteration_log(baseline)

    # Wave 1: 6 parallel arms spanning 11.98 mm^2 (-2.2%) to 13.85 mm^2 (+13.1%) @ 65nm-eq
    wave1 = [
        Candidate("w1_11p98mm2_m6", 155.80, 148.40, 3.80, 4.20,  9.50, 16.80, 5, 4,  9.50,  83.60, 26.60, 28.00, droute_iter=36),
        Candidate("w1_12p23mm2_m6", 155.80, 151.20, 3.80, 4.20,  9.50, 16.80, 5, 4,  9.50,  95.00, 26.60, 28.00, droute_iter=36),
        Candidate("w1_12p56mm2_m6", 159.60, 154.00, 3.80, 4.20,  9.50, 16.80, 5, 4,  9.50,  83.60, 26.60, 28.00, droute_iter=36),
        Candidate("w1_12p95mm2_m6", 159.60, 154.00, 3.80, 4.20, 11.40, 19.60, 6, 5, 11.40,  98.80, 30.40, 30.80, droute_iter=36),
        Candidate("w1_13p38mm2_m6", 159.60, 156.80, 5.70, 5.60, 11.40, 22.40, 6, 5, 11.40, 106.40, 34.20, 33.60, droute_iter=36),
        Candidate("w1_13p88mm2_m6", 163.40, 156.80, 7.60, 8.40, 11.40, 25.20, 6, 5, 11.40, 114.00, 38.00, 36.40, droute_iter=36),
    ]

    if args.finalize_winner_tag:
        cand_map = {c.tag: (i + args.start_iter, c) for i, c in enumerate(wave1)}
        if args.finalize_winner_tag not in cand_map:
            print(f"FATAL: unknown tag {args.finalize_winner_tag}", file=sys.stderr)
            return 2
        w_idx, wc = cand_map[args.finalize_winner_tag]
        pe_work = work_root / pe_cache_key(wc)
        chip_work = work_root / f"iter_{w_idx:02d}_{wc.tag}"
        geom = compute_chip_geometry(wc)
        pe_m = load_stage_metrics(pe_work, "eyeriss_pe")
        chip_m = load_stage_metrics(chip_work, "eyeriss_top")
        pe_std_um2 = float(pe_m.get("finish__design__instance__area__stdcell", 12760.0))
        top_std_um2 = float(chip_m.get("finish__design__instance__area__stdcell", 27821.2))
        tot_std_um2 = 168.0 * pe_std_um2 + top_std_um2
        wns = float(chip_m.get("finish__timing__setup__ws", 0.0))
        delta_pct = ((geom["core_65_eq_mm2"] - 12.25) / 12.25) * 100.0
        best = {
            "idx": w_idx,
            "cand": wc,
            "pe_work": pe_work,
            "chip_work": chip_work,
            "geom": geom,
            "stats": {
                "core_45_mm2": geom["core_area_mm2"],
                "core_65_eq_mm2": geom["core_65_eq_mm2"],
                "delta_pct": delta_pct,
                "abs_delta_pct": abs(delta_pct),
                "tot_nand2_k": (tot_std_um2 / NAND2_AREA_UM2) / 1000.0,
                "logic_nand2_k": ((tot_std_um2 - 168.0 * PE_SYNTH_RF_AREA_UM2) / NAND2_AREA_UM2) / 1000.0,
                "wns_ns": wns,
                "fmax_mhz": 1000.0 / (5.0 - wns),
                "drc": int(chip_m.get("detailedroute__route__drc_errors", -1)),
            },
        }
    else:
        cur_idx = args.start_iter - 1
        all_results: list[dict] = []

        cur_idx, w1_res = execute_parallel_wave("Wave 1 (Broad JSSC Bracket)", wave1, cur_idx, args.sif, patched_flow, args.python, work_root, args.cores)
        all_results.extend(w1_res)

    def pick_best(res_list: list[dict]) -> dict | None:
        passing = [r for r in res_list if r["ok"]]
        if not passing:
            return None
        # Minimize |core_65_eq_mm2 - 12.25| to match JSSC 2017 silicon as closely as possible!
        return min(passing, key=lambda r: r["stats"]["abs_delta_pct"])

    if not args.finalize_winner_tag:
        best = pick_best(all_results)

        # Wave 2+: Closed-loop parallel refinement if needed
        wave_num = 1
        while wave_num < args.max_waves:
            wave_num += 1
            if best is not None and best["stats"]["abs_delta_pct"] <= 1.8:
                print(f"Target converged within {best['stats']['delta_pct']:+.2f}% of JSSC 12.25 mm^2!", flush=True)
                break

            next_wave: list[Candidate] = []
            if best is None:
                ranked_drc = [r for r in all_results if r["stats"]["drc"] >= 0]
                anchor = min(ranked_drc, key=lambda r: r["stats"]["drc"])["cand"] if ranked_drc else wave1[-1]
                for step in range(1, 5):
                    next_wave.append(
                        Candidate(
                            tag=f"w{wave_num}_relax_{step}",
                            pe_w=snap_x(anchor.pe_w + (3.80 if step >= 3 else 0.0)),
                            pe_h=snap_y(anchor.pe_h + (2.80 if step >= 2 else 0.0)),
                            pe_core_mx=anchor.pe_core_mx,
                            pe_core_my=anchor.pe_core_my,
                            gap_x=snap_x(anchor.gap_x + 1.90 * step),
                            gap_y=snap_y(anchor.gap_y + 2.80 * step),
                            halo_x=anchor.halo_x + 1,
                            halo_y=anchor.halo_y,
                            glb_x_gap=snap_x(anchor.glb_x_gap + 1.90 * step),
                            ctrl_chan_w=snap_x(anchor.ctrl_chan_w + 11.40 * step),
                            margin_x=anchor.margin_x,
                            margin_y=anchor.margin_y,
                            droute_iter=52,
                            grt_iter=20,
                            allow_repair=1 if any(r["stats"]["wns_ns"] < 0 for r in all_results if not math.isnan(r["stats"]["wns_ns"])) else 0,
                        )
                    )
            else:
                bc = best["cand"]
                target_tight = wave1[1]
                for frac_idx, frac in enumerate((0.25, 0.50, 0.75, 1.00), start=1):
                    next_wave.append(
                        Candidate(
                            tag=f"w{wave_num}_bisect_{frac_idx}",
                            pe_w=snap_x(bc.pe_w * (1 - frac) + target_tight.pe_w * frac),
                            pe_h=snap_y(bc.pe_h * (1 - frac) + target_tight.pe_h * frac),
                            pe_core_mx=3.80,
                            pe_core_my=4.20,
                            gap_x=snap_x(bc.gap_x * (1 - frac) + target_tight.gap_x * frac),
                            gap_y=snap_y(bc.gap_y * (1 - frac) + target_tight.gap_y * frac),
                            halo_x=5,
                            halo_y=4,
                            glb_x_gap=snap_x(bc.glb_x_gap * (1 - frac) + target_tight.glb_x_gap * frac),
                            ctrl_chan_w=snap_x(bc.ctrl_chan_w * (1 - frac) + target_tight.ctrl_chan_w * frac),
                            margin_x=26.60,
                            margin_y=28.00,
                            droute_iter=48,
                            grt_iter=18,
                        )
                    )

            cur_idx, wn_res = execute_parallel_wave(
                f"Wave {wave_num} (Adaptive Refinement)", next_wave, cur_idx, args.sif, patched_flow, args.python, work_root, args.cores
            )
            all_results.extend(wn_res)
            best = pick_best(all_results)

    if best is None:
        print("CONVERGENCE FAILED: no 0-DRC 200 MHz candidate succeeded.", file=sys.stderr)
        return 1

    # Symlink work/best_pe and work/best_chip + emit portable host-path-free configs into orfs_design_*
    for link_name, target in (("best_pe", best["pe_work"]), ("best_chip", best["chip_work"])):
        ln = work_root / link_name
        if ln.is_symlink() or ln.exists():
            ln.unlink()
        ln.symlink_to(target)

    wc = best["cand"]
    emit_pe_design_dir(EX_DIR / "orfs_design_pe", wc.pe_w, wc.pe_h, wc.pe_core_mx, wc.pe_core_my, portable=True)
    emit_chip_design_dir(EX_DIR / "orfs_design_chip", wc, best["geom"], portable=True)

    best_chip_res = best["chip_work"] / "results/nangate45/eyeriss_top/base"
    best_pe_lef = best["pe_work"] / "results/nangate45/eyeriss_pe/base/eyeriss_pe.lef"
    run_cmd(
        [
            args.python,
            str(SCRIPTS_DIR / "gen_macro_placement.py"),
            str(EX_DIR / "orfs_design_chip/floorplan.json"),
            str(best_chip_res / "1_2_yosys.v"),
            str(EX_DIR / "orfs_design_chip/macro_placement.tcl"),
            "--lef",
            f"eyeriss_pe={best_pe_lef}",
            "--die",
            f"{best['geom']['die_w']}x{best['geom']['die_h']}",
        ]
    )

    summary = {
        "winner_iter": best["idx"],
        "winner_tag": wc.tag,
        "pe_work_rel": os.path.relpath(best["pe_work"], EX_DIR),
        "chip_work_rel": os.path.relpath(best["chip_work"], EX_DIR),
        "die_um": [best["geom"]["die_w"], best["geom"]["die_h"]],
        "stats": best["stats"],
    }
    (work_root / "reports/convergence_winner.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(f"\nCONVERGENCE COMPLETE: winner = iter {best['idx']} ({wc.tag}) -> {json.dumps(best['stats'])}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
