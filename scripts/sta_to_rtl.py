#!/usr/bin/env python3
"""sta_to_rtl.py — decompose OpenSTA critical paths and map bottlenecks back to RTL.

Bridges physical STA reports (3_detailed_place.rpt, 4_cts_final.rpt, 5_global_route.rpt,
or 6_report.log) back to Yosys RTL source locations (`(* src = "rtl/foo.v:123" *)` in
1_1_yosys_canonicalize.rtlil / 1_2_yosys.v) and classifies each violating path into
one of five deterministic actions for the timing-doctor skill:

  - MACRO_INTERNAL_ARC : large library setup/clk-to-q inside a hardened block/SRAM
                         -> separate slow clock domain or multicycle/false-path (Hard Rule 3)
  - WIRE_DOMINATED     : >=45% of data delay is interconnect RC -> tighten macro proximity,
                         cap SYNTH_MAX_FANOUT, do not spam timing-repair buffers
  - SYNTH_TUNABLE      : moderate setup miss (<25% of period, <=30 logic levels) ->
                         bracket Yosys SYNTH_STRATEGY (DELAY 0..4 vs AREA 0..3), zero RTL edits
  - LOGIC_DEPTH_WALL   : >30 combinational levels or deep cell-dominated negative slack ->
                         pause at Human Gate with exact RTL file:line cone to pipeline + rtl-verify
  - HOLD_VIOLATION     : min-path hold failure -> adjust HOLD_SLACK_MARGIN or CTS skew

Usage:
    sta_to_rtl.py <rpt_or_workdir> [--rtlil FILE] [--clock-period-ns FLOAT] [--top-k 5] [--json]
"""
import argparse
import glob
import json
import os
import re
import sys
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

CLK_BUF_PREFIXES = ("clkbuf_", "clknet_", "wire")
CLK_CELL_RE = re.compile(r"^(CLKBUF|CLKINV|DLL|PLL)", re.I)
BUF_CELL_RE = re.compile(r"^(BUF_|INV_|CLKBUF_|TBUF_)", re.I)


@dataclass
class PathSummary:
    startpoint: str
    endpoint: str
    path_group: str
    path_type: str  # max (setup) or min (hold)
    slack_ns: float
    logic_levels: int = 0
    repair_buffers: int = 0
    cell_delay_ns: float = 0.0
    wire_delay_ns: float = 0.0
    lib_setup_ns: float = 0.0
    max_fanout: int = 0
    key_instances: List[str] = field(default_factory=list)
    rtl_sources: List[str] = field(default_factory=list)
    classification: str = ""
    recommendation: str = ""


def discover_inputs(target: str) -> Tuple[str, Optional[str], Optional[float]]:
    if os.path.isfile(target):
        return target, None, None
    rpt_order = ["6_finish.rpt", "5_global_route.rpt", "4_cts_final.rpt", "3_detailed_place.rpt"]
    chosen_rpt = ""
    for fn in rpt_order:
        hits = sorted(glob.glob(os.path.join(target, "reports", "*", "*", "*", fn)))
        if hits and os.path.getsize(hits[0]) > 0:
            chosen_rpt = hits[0]
            break
    if not chosen_rpt:
        logs = sorted(glob.glob(os.path.join(target, "logs", "*", "*", "*", "6_report.log")))
        if logs:
            chosen_rpt = logs[0]
    if not chosen_rpt:
        sys.exit(f"FATAL: no OpenSTA report found under {target}")

    rtlil_hits = sorted(glob.glob(os.path.join(target, "results", "*", "*", "*", "1_1_yosys_canonicalize.rtlil")))
    clk_hits = sorted(glob.glob(os.path.join(target, "results", "*", "*", "*", "clock_period.txt")))
    period_ns: Optional[float] = None
    if clk_hits:
        try:
            raw_p = float(open(clk_hits[0], "r", encoding="utf-8").read().strip())
            # ORFS clock_period.txt may be ps or ns depending on platform units; NanGate45 uses ns
            period_ns = raw_p / 1000.0 if raw_p > 200.0 else raw_p
        except ValueError:
            pass
    return chosen_rpt, (rtlil_hits[0] if rtlil_hits else None), period_ns


def index_rtl_sources(rtlil_path: Optional[str]) -> Dict[str, str]:
    """Extract wire/cell identifier -> source file:line from Yosys RTLIL attributes."""
    if not rtlil_path or not os.path.isfile(rtlil_path):
        return {}
    mapping: Dict[str, str] = {}
    pending_src: Optional[str] = None
    src_re = re.compile(r'attribute\s+\\src\s+"([^"]+)"')
    obj_re = re.compile(r"^\s*(?:wire|cell)\s+(?:[^\s]+\s+)*\\(\S+)")
    with open(rtlil_path, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            ms = src_re.search(line)
            if ms:
                pending_src = ms.group(1).split("|")[0]
                continue
            if pending_src:
                mo = obj_re.match(line)
                if mo:
                    ident = mo.group(1).lstrip("\\")
                    mapping[ident] = pending_src
                    base = ident.split("$")[0].split("[")[0]
                    if base and base not in mapping:
                        mapping[base] = pending_src
                    pending_src = None
    return mapping


def parse_sta_text(rpt_path: str) -> List[PathSummary]:
    with open(rpt_path, "r", encoding="utf-8", errors="replace") as f:
        lines = f.readlines()

    paths: List[PathSummary] = []
    i = 0
    n = len(lines)

    row_cell_re = re.compile(
        r"^\s*(\d+)\s+([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\s+[\^v]\s+(\S+)\s+\(([^)]+)\)"
    )
    row_pin_re = re.compile(
        r"^\s+([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\s+[\^v]\s+(\S+)\s+\(([^)]+)\)"
    )

    while i < n:
        line = lines[i]
        if not line.startswith("Startpoint:"):
            i += 1
            continue
        startpoint = line.split(":", 1)[1].strip().split()[0]
        endpoint, pgroup, ptype = "", "default", "max"
        i += 1
        while i < n and not lines[i].strip().startswith("Fanout"):
            l2 = lines[i].strip()
            if l2.startswith("Endpoint:"):
                endpoint = l2.split(":", 1)[1].strip().split()[0]
            elif l2.startswith("Path Group:"):
                pgroup = l2.split(":", 1)[1].strip()
            elif l2.startswith("Path Type:"):
                ptype = l2.split(":", 1)[1].strip()
            elif l2.startswith("Startpoint:"):
                break
            i += 1

        in_data_window = False
        past_arrival = False
        logic_levels = 0
        repair_bufs = 0
        cell_delay = 0.0
        wire_delay = 0.0
        lib_setup = 0.0
        max_fo = 0
        insts: List[str] = []
        slack_val: Optional[float] = None

        while i < n:
            l3 = lines[i]
            if l3.startswith("Startpoint:"):
                break
            if "data arrival time" in l3 and not past_arrival:
                in_data_window = False
                past_arrival = True
                i += 1
                continue
            if "library setup time" in l3 or "library hold time" in l3:
                nums = re.findall(r"-?\d+\.\d+", l3)
                if nums:
                    lib_setup = abs(float(nums[0]))
            if "slack (" in l3:
                nums = re.findall(r"-?\d+\.\d+", l3)
                if nums:
                    slack_val = float(nums[0])
                i += 1
                break

            if not past_arrival:
                mc = row_cell_re.match(l3)
                if mc:
                    fo = int(mc.group(1))
                    dly = float(mc.group(4))
                    pin = mc.group(6)
                    cell = mc.group(7)
                    # Launch flop Q, macro output (after /CK or /clk), or non-clock primary input starts data window
                    if not in_data_window:
                        is_data_in = (cell == "in" and not pin.startswith("clk"))
                        is_seq_out = any(tok in pin for tok in ("/Q", "/QN", "/rd_out", "/dout", "/rdata"))
                        if is_data_in or is_seq_out:
                            in_data_window = True
                            cell_delay += dly
                            max_fo = max(max_fo, fo)
                            inst_base = pin.rsplit("/", 1)[0]
                            if inst_base not in insts:
                                insts.append(inst_base)
                    else:
                        cell_delay += dly
                        max_fo = max(max_fo, fo)
                        if BUF_CELL_RE.match(cell):
                            repair_bufs += 1
                        else:
                            logic_levels += 1
                        inst_base = pin.rsplit("/", 1)[0]
                        if inst_base not in insts and len(insts) < 25:
                            insts.append(inst_base)
                    i += 1
                    continue

                mp = row_pin_re.match(l3)
                if mp and in_data_window:
                    dly = float(mp.group(2))
                    pin = mp.group(4)
                    wire_delay += dly
                    inst_base = pin.rsplit("/", 1)[0]
                    if inst_base not in insts and len(insts) < 25:
                        insts.append(inst_base)
            i += 1

        if slack_val is not None:
            paths.append(
                PathSummary(
                    startpoint=startpoint,
                    endpoint=endpoint,
                    path_group=pgroup,
                    path_type=ptype,
                    slack_ns=slack_val,
                    logic_levels=logic_levels,
                    repair_buffers=repair_bufs,
                    cell_delay_ns=round(cell_delay, 4),
                    wire_delay_ns=round(wire_delay, 4),
                    lib_setup_ns=round(lib_setup, 4),
                    max_fanout=max_fo,
                    key_instances=insts[:8],
                )
            )
    return paths


def classify_path(p: PathSummary, period_ns: Optional[float], src_map: Dict[str, str]) -> None:
    # Map startpoint, endpoint, and key instances back to RTL source lines
    hits: List[str] = []
    for cand in [p.startpoint, p.endpoint] + p.key_instances:
        clean = cand.lstrip("\\")
        stem = clean.split("$")[0].split(".")[0].split("[")[0]
        sub = clean.split("$")[0].split("[")[0]
        for key in (clean, sub, stem):
            if key in src_map and src_map[key] not in hits:
                hits.append(src_map[key])
    p.rtl_sources = hits[:5]

    if p.slack_ns >= 0.0:
        p.classification = "MET"
        p.recommendation = "Timing met; no action needed."
        return

    if p.path_type == "min":
        p.classification = "HOLD_VIOLATION"
        p.recommendation = (
            "Hold violation on shallow path: set HOLD_SLACK_MARGIN = -0.15 (down to -0.30) "
            "if RSZ-0060 buffer cap hits, or check multi-clock skew."
        )
        return

    tot_data = max(1e-6, p.cell_delay_ns + p.wire_delay_ns)
    wire_pct = 100.0 * p.wire_delay_ns / tot_data

    if p.lib_setup_ns >= 1.2 and p.lib_setup_ns > tot_data:
        p.classification = "MACRO_INTERNAL_ARC"
        p.recommendation = (
            f"Endpoint '{p.endpoint}' has a {p.lib_setup_ns:.2f} ns internal library setup arc "
            "(hardened block or slow macro). Put slow control/preprocessing blocks on a dedicated "
            "slow clock domain or declare multicycle/false-path in constraint.sdc (Hard Rule 3)."
        )
        return

    if wire_pct >= 45.0 and tot_data > 0.25:
        p.classification = "WIRE_DOMINATED"
        p.recommendation = (
            f"Interconnect RC is {wire_pct:.0f}% of data delay (max fanout={p.max_fanout}): "
            "tighten macro placement proximity in floorplan.json or cap SYNTH_MAX_FANOUT; "
            "do not rely on buffer insertion alone."
        )
        return

    miss_ratio = abs(p.slack_ns) / period_ns if (period_ns and period_ns > 0) else 0.30
    if p.logic_levels <= 30 and miss_ratio <= 0.25:
        p.classification = "SYNTH_TUNABLE"
        p.recommendation = (
            f"Moderate cell-dominated miss ({p.logic_levels} logic levels, slack={p.slack_ns:.3f} ns): "
            "sweep Yosys SYNTH_STRATEGY ('DELAY 0'..'DELAY 4') before editing RTL."
        )
        return

    p.classification = "LOGIC_DEPTH_WALL"
    loc = f" near {', '.join(p.rtl_sources)}" if p.rtl_sources else ""
    p.recommendation = (
        f"Combinational depth wall ({p.logic_levels} logic levels, {p.repair_buffers} buffers, "
        f"slack={p.slack_ns:.3f} ns){loc}: buffers cannot fix logic depth. Either move to a slower "
        "clock domain (Hard Rule 3) or pause at a Gate to pipeline RTL and re-run rtl-verify."
    )


def main() -> int:
    ap = argparse.ArgumentParser(description="Analyze OpenSTA timing paths and map bottlenecks back to RTL.")
    ap.add_argument("target", help="OpenSTA .rpt/.log file or ORFS workdir")
    ap.add_argument("--rtlil", default=None, help="Explicit 1_1_yosys_canonicalize.rtlil for file:line lookup")
    ap.add_argument("--clock-period-ns", type=float, default=None, help="Target clock period in ns")
    ap.add_argument("--top-k", type=int, default=5, help="Max paths per type (max/min) to emit")
    ap.add_argument("--json", action="store_true", help="Emit JSON output")
    args = ap.parse_args()

    rpt_path, auto_rtlil, auto_period = discover_inputs(args.target)
    period = args.clock_period_ns or auto_period
    src_map = index_rtl_sources(args.rtlil or auto_rtlil)
    all_paths = parse_sta_text(rpt_path)
    deduped: List[PathSummary] = []
    seen_keys = set()
    for p in all_paths:
        k = (p.startpoint, p.endpoint, p.path_type, round(p.slack_ns, 3))
        if k not in seen_keys:
            seen_keys.add(k)
            classify_path(p, period, src_map)
            deduped.append(p)

    setup_paths = sorted([p for p in deduped if p.path_type == "max"], key=lambda x: x.slack_ns)[: args.top_k]
    hold_paths = sorted([p for p in deduped if p.path_type == "min"], key=lambda x: x.slack_ns)[: args.top_k]

    payload: Dict[str, Any] = {
        "report_path": os.path.abspath(rpt_path),
        "clock_period_ns": period,
        "rtl_symbols_indexed": len(src_map),
        "setup_paths": [p.__dict__ for p in setup_paths],
        "hold_paths": [p.__dict__ for p in hold_paths],
    }

    if args.json:
        print(json.dumps(payload, indent=2))
        return 0

    print(f"=== STA-to-RTL Timing Digest ({os.path.basename(rpt_path)}) ===")
    print(f"report      : {payload['report_path']} (period_ns={period}, rtl_symbols={len(src_map)})")
    for label, plist in (("Setup (max)", setup_paths), ("Hold (min)", hold_paths)):
        if not plist:
            continue
        print(f"\n[{label} paths]")
        for idx, p in enumerate(plist, 1):
            tot = max(1e-6, p.cell_delay_ns + p.wire_delay_ns)
            wpct = 100.0 * p.wire_delay_ns / tot if (p.cell_delay_ns + p.wire_delay_ns) > 0 else 0.0
            print(
                f"  {idx}. {p.startpoint} -> {p.endpoint} (group={p.path_group}) | "
                f"slack={p.slack_ns:+.3f} ns | [{p.classification}]"
            )
            print(
                f"     levels={p.logic_levels}, bufs={p.repair_buffers}, "
                f"cell={p.cell_delay_ns:.3f} ns, wire={p.wire_delay_ns:.3f} ns ({wpct:.0f}%), "
                f"lib_setup={p.lib_setup_ns:.3f} ns, max_fo={p.max_fanout}"
            )
            if p.rtl_sources:
                print(f"     rtl_src : {', '.join(p.rtl_sources)}")
            print(f"     action  : {p.recommendation}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
