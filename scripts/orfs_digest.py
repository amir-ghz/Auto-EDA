#!/usr/bin/env python3
"""orfs_digest.py — compact state digest of an OpenROAD-Flow-Scripts workdir.

Reads ORFS METRICS2.1 stage JSONs (logs/<platform>/<design>/<variant>/*.json) and
key signoff artifacts (5_route_drc.rpt, 6_report.log) to emit a single ~40-line
structured summary instead of dumping multi-megabyte tool logs into an agent's
context window.

Handles partial runs and mid-stage aborts (e.g., PSM-0069 aborting 6_report.tcl
before finish__* timing/area keys are written) by falling back to the latest
completed stage while surfacing the exact error codes.

Usage:
    orfs_digest.py <workdir> [--design NAME] [--platform PDK] [--variant VAR] [--json]
"""
import argparse
import glob
import json
import os
import re
import sys
from typing import Any, Dict, List, Optional, Tuple

STAGE_ORDER = [
    ("synth", "1_synth.json", "synth"),
    ("floorplan", "2_1_floorplan.json", "floorplan"),
    ("pdn", "2_4_floorplan_pdn.json", "pdn"),
    ("place_gp", "3_3_place_gp.json", "globalplace"),
    ("place_rsz", "3_4_place_resized.json", "placeopt"),
    ("place_dp", "3_5_place_dp.json", "detailedplace"),
    ("cts", "4_1_cts.json", "cts"),
    ("grt", "5_1_grt.json", "globalroute"),
    ("drt", "5_2_route.json", "detailedroute"),
    ("finish", "6_report.json", "finish"),
]

TIMING_PREFIXES = ["finish", "globalroute", "cts", "detailedplace", "placeopt", "globalplace"]
AREA_PREFIXES = ["finish", "globalroute", "cts", "detailedplace", "floorplan", "synth"]


def discover_triplet(workdir: str, platform: Optional[str], design: Optional[str], variant: str) -> Tuple[str, str, str]:
    logs_root = os.path.join(workdir, "logs")
    if not os.path.isdir(logs_root):
        sys.exit(f"FATAL: no logs/ directory under {workdir}")
    p_glob = platform or "*"
    d_glob = design or "*"
    pattern = os.path.join(logs_root, p_glob, d_glob, variant)
    matches = sorted(p for p in glob.glob(pattern) if os.path.isdir(p))
    if not matches:
        sys.exit(f"FATAL: no ORFS log triplet matching {pattern}")
    rel = os.path.relpath(matches[0], logs_root).split(os.sep)
    return rel[0], rel[1], rel[2]


def load_stage_jsons(log_dir: str) -> Tuple[Dict[str, Any], List[str]]:
    merged: Dict[str, Any] = {}
    completed: List[str] = []
    for stage_name, fname, _ in STAGE_ORDER:
        p = os.path.join(log_dir, fname)
        if os.path.isfile(p):
            try:
                with open(p, "r", encoding="utf-8") as f:
                    data = json.load(f)
                merged.update(data)
                completed.append(stage_name)
            except json.JSONDecodeError:
                pass
    return merged, completed


def pick_prefixed(merged: Dict[str, Any], prefixes: List[str], suffix: str) -> Tuple[Optional[Any], Optional[str]]:
    for pfx in prefixes:
        k = f"{pfx}__{suffix}"
        if k in merged:
            return merged[k], pfx
    return None, None


def extract_drt_curve(merged: Dict[str, Any], log_dir: str) -> List[Tuple[int, int]]:
    pts: Dict[int, int] = {}
    for k, v in merged.items():
        m = re.match(r"^detailedroute__route__drc_errors__iter:(\d+)$", k)
        if m:
            pts[int(m.group(1))] = int(v)
    if not pts:
        drt_log = os.path.join(log_dir, "5_2_route.log")
        if os.path.isfile(drt_log):
            with open(drt_log, "r", encoding="utf-8", errors="replace") as f:
                txt = f.read()
            for m in re.finditer(
                r"Start (\d+)\w* optimization iteration.*?(?:number of violations\s*=\s*(\d+))",
                txt,
                re.S | re.I,
            ):
                pts[int(m.group(1))] = int(m.group(2))
    return sorted(pts.items())


def classify_drt_curve(curve: List[Tuple[int, int]], final_drc: Optional[int]) -> str:
    if final_drc == 0 or (curve and curve[-1][1] == 0):
        return "CONVERGED_0_DRC"
    if not curve:
        return "NOT_RUN"
    v0 = max(1, curve[0][1])
    vk = curve[-1][1]
    if len(curve) >= 3 and vk > v0 * 1.1:
        return "DIVERGED"
    if len(curve) >= 4 and vk > v0 * 0.75:
        return "PLATEAUED"
    return "IN_PROGRESS_OR_RESIDUAL"


def count_rpt_violations(rpt_path: str) -> Optional[int]:
    if not os.path.isfile(rpt_path):
        return None
    if os.path.getsize(rpt_path) == 0:
        return 0
    cnt = 0
    with open(rpt_path, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            if line.startswith("violation type:"):
                cnt += 1
    return cnt


def scan_log_errors(log_dir: str) -> List[str]:
    codes: List[str] = []
    seen = set()
    for path in sorted(glob.glob(os.path.join(log_dir, "*.log"))):
        stage = os.path.basename(path)
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            for line in f:
                m = re.search(r"\[ERROR\s+([A-Z]+-\d+)\]\s*(.*)", line)
                if m:
                    key = (stage, m.group(1))
                    if key not in seen:
                        seen.add(key)
                        codes.append(f"{stage}: {m.group(1)} — {m.group(2).strip()[:100]}")
    return codes


def build_digest(workdir: str, platform: Optional[str] = None, design: Optional[str] = None, variant: str = "base") -> Dict[str, Any]:
    workdir = os.path.abspath(workdir)
    pdk, des, var = discover_triplet(workdir, platform, design, variant)
    log_dir = os.path.join(workdir, "logs", pdk, des, var)
    rpt_dir = os.path.join(workdir, "reports", pdk, des, var)
    res_dir = os.path.join(workdir, "results", pdk, des, var)

    merged, stages = load_stage_jsons(log_dir)
    last_stage = stages[-1] if stages else "none"

    die_um2, area_src = pick_prefixed(merged, AREA_PREFIXES, "design__die__area")
    core_um2, _ = pick_prefixed(merged, AREA_PREFIXES, "design__core__area")
    inst_um2, _ = pick_prefixed(merged, AREA_PREFIXES, "design__instance__area")
    std_um2, _ = pick_prefixed(merged, AREA_PREFIXES, "design__instance__area__stdcell")
    mac_um2, _ = pick_prefixed(merged, AREA_PREFIXES, "design__instance__area__macros")
    n_mac, _ = pick_prefixed(merged, AREA_PREFIXES, "design__instance__count__macros")
    n_std, _ = pick_prefixed(merged, AREA_PREFIXES, "design__instance__count__stdcell")
    util, _ = pick_prefixed(merged, AREA_PREFIXES, "design__instance__utilization")

    wns, tim_src = pick_prefixed(merged, TIMING_PREFIXES, "timing__setup__ws")
    tns, _ = pick_prefixed(merged, TIMING_PREFIXES, "timing__setup__tns")
    hold_wns, _ = pick_prefixed(merged, TIMING_PREFIXES, "timing__hold__ws")
    hold_tns, _ = pick_prefixed(merged, TIMING_PREFIXES, "timing__hold__tns")
    fmax_hz, _ = pick_prefixed(merged, TIMING_PREFIXES, "timing__fmax")
    pwr_w, pwr_src = pick_prefixed(merged, TIMING_PREFIXES, "power__total")

    grt_wl = merged.get("globalroute__global_route__wirelength")
    drt_wl = merged.get("detailedroute__route__wirelength")
    est_wl = merged.get("detailedplace__route__wirelength__estimated")

    rpt_drc = count_rpt_violations(os.path.join(rpt_dir, "5_route_drc.rpt"))
    json_drc = merged.get("detailedroute__route__drc_errors")
    final_drc = json_drc if json_drc is not None else rpt_drc
    cong_hotspots = count_rpt_violations(os.path.join(rpt_dir, "congestion.rpt"))

    drt_curve = extract_drt_curve(merged, log_dir)
    drt_status = classify_drt_curve(drt_curve, final_drc)
    errors = scan_log_errors(log_dir)

    finish_incomplete = ("finish" in stages) and ("finish__timing__setup__ws" not in merged)

    checkpoints = [
        fn for fn in ("1_synth.odb", "2_floorplan.odb", "3_place.odb", "4_cts.odb", "5_1_grt.odb", "6_final.odb", "6_final.gds")
        if os.path.isfile(os.path.join(res_dir, fn))
    ]

    return {
        "workdir": workdir,
        "platform": pdk,
        "design": des,
        "variant": var,
        "stages_completed": stages,
        "last_stage": last_stage,
        "finish_aborted_early": finish_incomplete,
        "checkpoints": checkpoints,
        "area": {
            "source_stage": area_src,
            "die_mm2": round(die_um2 / 1e6, 4) if die_um2 else None,
            "core_mm2": round(core_um2 / 1e6, 4) if core_um2 else None,
            "instance_mm2": round(inst_um2 / 1e6, 4) if inst_um2 else None,
            "macro_mm2": round(mac_um2 / 1e6, 4) if mac_um2 is not None else None,
            "stdcell_mm2": round(std_um2 / 1e6, 4) if std_um2 is not None else None,
            "macro_pct_of_instance": round(100.0 * mac_um2 / inst_um2, 1) if (mac_um2 and inst_um2) else 0.0,
            "macro_count": n_mac,
            "stdcell_count": n_std,
            "utilization": round(float(util), 4) if util is not None else None,
        },
        "timing": {
            "source_stage": tim_src,
            "setup_wns_ns": round(float(wns), 4) if wns is not None else None,
            "setup_tns_ns": round(float(tns), 3) if tns is not None else None,
            "hold_wns_ns": round(float(hold_wns), 4) if hold_wns is not None else None,
            "hold_tns_ns": round(float(hold_tns), 3) if hold_tns is not None else None,
            "fmax_mhz": round(float(fmax_hz) / 1e6, 2) if fmax_hz else None,
        },
        "power": {
            "source_stage": pwr_src,
            "total_w": round(float(pwr_w), 5) if pwr_w is not None else None,
        },
        "routing": {
            "drc_violations": final_drc,
            "drt_convergence": drt_status,
            "drt_iter_drc": [ {"iter": it, "drc": v} for it, v in drt_curve ],
            "grt_congestion_markers": cong_hotspots,
            "wirelength_um": drt_wl or grt_wl or est_wl,
        },
        "errors": errors,
    }


def format_human(d: Dict[str, Any]) -> str:
    a, t, p, r = d["area"], d["timing"], d["power"], d["routing"]
    lines = [
        f"=== ORFS Digest: {d['design']} ({d['platform']}/{d['variant']}) ===",
        f"workdir     : {d['workdir']}",
        f"stages      : {' -> '.join(d['stages_completed']) or 'none'}",
        f"checkpoints : {', '.join(d['checkpoints']) or 'none'}",
    ]
    if d["finish_aborted_early"]:
        lines.append("note        : 6_report.json lacks finish__* timing/area (final_report aborted; metrics below from fallback stage)")
    lines.extend([
        f"area        : die={a['die_mm2']} mm2 | inst={a['instance_mm2']} mm2 "
        f"(macros={a['macro_mm2']} mm2 [{a['macro_pct_of_instance']}%], stdcell={a['stdcell_mm2']} mm2) "
        f"| macros={a['macro_count']} | stdcells={a['stdcell_count']} | util={a['utilization']} [{a['source_stage']}]",
        f"timing      : setup WNS={t['setup_wns_ns']} ns, TNS={t['setup_tns_ns']} ns | "
        f"hold WNS={t['hold_wns_ns']} ns, TNS={t['hold_tns_ns']} ns | fmax={t['fmax_mhz']} MHz [{t['source_stage']}]",
        f"power       : total={p['total_w']} W (ORFS STA default activity unless VCD loaded) [{p['source_stage']}]",
        f"routing     : DRC={r['drc_violations']} ({r['drt_convergence']}) | "
        f"GRT congestion markers={r['grt_congestion_markers']} | WL={r['wirelength_um']} um",
    ])
    if r["drt_iter_drc"]:
        curve_str = " -> ".join(f"i{x['iter']}:{x['drc']}" for x in r["drt_iter_drc"])
        lines.append(f"drt_curve   : {curve_str}")
    if d["errors"]:
        lines.append("errors      :")
        for err in d["errors"]:
            lines.append(f"  - {err}")
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser(description="Emit compact structured digest of an ORFS workdir.")
    ap.add_argument("workdir", help="Path to ORFS workdir (containing logs/, reports/, results/)")
    ap.add_argument("--platform", default=None, help="PDK name (auto-detected if omitted)")
    ap.add_argument("--design", default=None, help="Design name (auto-detected if omitted)")
    ap.add_argument("--variant", default="base", help="ORFS FLOW_VARIANT (default: base)")
    ap.add_argument("--json", action="store_true", help="Emit JSON instead of aligned text")
    args = ap.parse_args()

    digest = build_digest(args.workdir, args.platform, args.design, args.variant)
    if args.json:
        print(json.dumps(digest, indent=2))
    else:
        print(format_human(digest))
    return 0


if __name__ == "__main__":
    sys.exit(main())
