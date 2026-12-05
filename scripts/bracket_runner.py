#!/usr/bin/env python3
"""bracket_runner.py — Asynchronous Successive-Halving (ASHA) P&R bracket runner.

Upgrades serial guess-and-check and blind sweep.sh runs into a two-rung tournament
across distinct ORFS workdirs:

  Rung 1 (place): Run all N variants to 3_place.odb (or fork from an upstream
                  checkpoint via branch_from_odb.py). Rank by placement timing,
                  utilization, and estimated wirelength; prune the worst fraction.
  Rung 2 (route): Advance survivors through CTS, global route, detailed route, and
                  finish while tailing TritonRoute's per-iteration DRC curve.
                  Diverging or plateaued routes are killed early by explicit child
                  process-group PID (never pkill — Hard Rule 5).

Selects the smallest-die variant achieving 0 DRC violations and writes a machine-
and human-readable tournament report.

Usage:
    bracket_runner.py <bracket_spec.json> [--dry-run] [--json-out report.json]
"""
import argparse
import json
import math
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SCRIPT_DIR)
import branch_from_odb  # noqa: E402
import orfs_digest      # noqa: E402


@dataclass
class VariantState:
    tag: str
    design_dir: str
    work_dir: str
    log_path: str
    config_vars: Dict[str, str]
    make_vars: Dict[str, str]
    floorplan_die: Optional[str] = None
    proc: Optional[subprocess.Popen] = None
    pgid: Optional[int] = None
    status: str = "PENDING"
    prune_reason: str = ""
    place_score: float = float("inf")
    digest: Optional[Dict[str, Any]] = None
    drt_iters_seen: Dict[int, int] = field(default_factory=dict)


def rewrite_config_mk(cfg_path: str, overrides: Dict[str, str]) -> None:
    with open(cfg_path, "r", encoding="utf-8") as f:
        lines = f.readlines()
    remaining = dict(overrides)
    out: List[str] = []
    for line in lines:
        m = re.match(r"^\s*(export\s+)?([A-Za-z0-9_]+)\s*(\?=|:=|=)(.*)$", line)
        if m and m.group(2) in remaining:
            key = m.group(2)
            out.append(f"export {key} = {remaining.pop(key)}\n")
        else:
            out.append(line)
    for key, val in remaining.items():
        out.append(f"export {key} = {val}\n")
    with open(cfg_path, "w", encoding="utf-8") as f:
        f.writelines(out)


def build_shell_cmd(spec: Dict[str, Any], v: VariantState, targets: List[str]) -> str:
    flow_home = os.path.abspath(spec["flow_home"])
    cfg_mk = os.path.join(v.design_dir, "config.mk")
    threads = int(spec.get("threads_per_variant", 16))

    cli_vars = {
        "NUM_CORES": str(threads),
        "MIN_CLK_ROUTING_LAYER": "metal6",
        "GLOBAL_ROUTE_ARGS": "-congestion_iterations 8 -allow_congestion -congestion_report_iter_step 2",
        "DETAILED_ROUTE_ARGS": "-droute_end_iter 8",
        "SKIP_INCREMENTAL_REPAIR": "1",
        "SKIP_ANTENNA_REPAIR": "1",
        "RECOVER_POWER": "0",
        "GENERATE_ARTIFACTS_ON_FAILURE": "1",
    }
    cli_vars.update({k: str(val) for k, val in spec.get("common_make_vars", {}).items()})
    cli_vars.update({k: str(val) for k, val in v.make_vars.items()})

    kv_str = " ".join(
        f'{k}="{val}"' if (" " in val or "\t" in val) else f"{k}={val}"
        for k, val in cli_vars.items()
    )
    tgt_str = " ".join(targets)
    uid = os.getuid()
    inner = (
        f"source /OpenROAD-flow-scripts/env.sh >/dev/null 2>&1 && "
        f"export XDG_RUNTIME_DIR=/tmp/xdg_{uid}_{v.tag} QT_QPA_PLATFORM=offscreen FLOW_HOME={flow_home} && "
        f"mkdir -p $XDG_RUNTIME_DIR {v.work_dir} && "
        f"cd {v.work_dir} && "
        f"make -f $FLOW_HOME/Makefile DESIGN_CONFIG={cfg_mk} WORK_HOME={v.work_dir} "
        f"YOSYS_EXE=/OpenROAD-flow-scripts/tools/install/yosys/bin/yosys "
        f"OPENROAD_EXE=/OpenROAD-flow-scripts/tools/install/OpenROAD/bin/openroad "
        f"{kv_str} {tgt_str}"
    )

    runtime = spec.get("container_runtime", "apptainer")
    if runtime == "apptainer":
        sif = os.path.abspath(spec["container_image"])
        return f"apptainer exec {sif} bash -c '{inner}'"
    if runtime in ("docker", "podman"):
        img = spec["container_image"]
        mount_root = os.path.abspath(spec.get("mount_root", os.getcwd()))
        return f"{runtime} run --rm -u {uid}:{os.getgid()} -v {mount_root}:{mount_root} -w {v.work_dir} {img} bash -c '{inner}'"
    if runtime == "native":
        return inner
    sys.exit(f"FATAL: unsupported container_runtime '{runtime}'")


def terminate_variant(v: VariantState, reason: str) -> None:
    """Kill only the tracked process group of this variant (Hard Rule 5)."""
    v.status = "PRUNED"
    v.prune_reason = reason
    if v.proc is None or v.proc.poll() is not None:
        return
    if v.pgid is not None and v.pgid > 1 and v.pgid != os.getpgrp():
        try:
            os.killpg(v.pgid, signal.SIGTERM)
            time.sleep(0.5)
            if v.proc.poll() is None:
                os.killpg(v.pgid, signal.SIGKILL)
            return
        except ProcessLookupError:
            return
    try:
        v.proc.terminate()
    except ProcessLookupError:
        pass


def check_drt_divergence(v: VariantState, spec: Dict[str, Any]) -> Optional[str]:
    """Inspect live 5_2_route.log; return a prune reason if detailed route diverged."""
    matches = []
    logs_dir = os.path.join(v.work_dir, "logs")
    if not os.path.isdir(logs_dir):
        return None
    for root, _, files in os.walk(logs_dir):
        if "5_2_route.log" in files:
            matches.append(os.path.join(root, "5_2_route.log"))
    if not matches:
        return None
    with open(matches[0], "r", encoding="utf-8", errors="replace") as f:
        txt = f.read()
    cur_iter = 0
    for line in txt.splitlines():
        m_it = re.search(r"Start (\d+)\w* optimization iteration", line)
        if m_it:
            cur_iter = int(m_it.group(1))
        m_v = re.search(r"number of violations\s*=\s*(\d+)", line)
        if m_v:
            v.drt_iters_seen[cur_iter] = int(m_v.group(1))

    max_iter3 = int(spec.get("max_iter3_drc", 75000))
    min_decay = float(spec.get("max_iter3_ratio_vs_iter1", 0.85))
    if 3 in v.drt_iters_seen:
        v3 = v.drt_iters_seen[3]
        v1 = v.drt_iters_seen.get(1, v.drt_iters_seen.get(0, max(v3, 1)))
        if v3 > max_iter3:
            return f"DRT iter 3 violations ({v3}) > threshold ({max_iter3})"
        if v1 > 200 and v3 > v1 * min_decay:
            return f"DRT plateaued: iter1={v1} -> iter3={v3} (>{min_decay:.0%} retained)"
    return None


def run_pool(variants: List[VariantState], targets: List[str], spec: Dict[str, Any], monitor_drt: bool) -> None:
    max_parallel = max(1, int(spec.get("max_parallel", 4)))
    queue = list(variants)
    active: List[VariantState] = []

    while queue or active:
        while queue and len(active) < max_parallel:
            v = queue.pop(0)
            cmd = build_shell_cmd(spec, v, targets)
            os.makedirs(os.path.dirname(v.log_path), exist_ok=True)
            lf = open(v.log_path, "a", encoding="utf-8")
            lf.write(f"\n=== AUTO-EDA LAUNCH ({' '.join(targets)}) ===\n{cmd}\n")
            lf.flush()
            proc = subprocess.Popen(
                ["bash", "-c", cmd],
                stdout=lf,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
            v.proc = proc
            v.pgid = proc.pid
            v.status = f"RUNNING:{'+'.join(targets)}"
            active.append(v)
            print(f"[launch] {v.tag} pid={proc.pid} targets={targets}", flush=True)

        time.sleep(float(spec.get("poll_seconds", 5.0)))
        still_active: List[VariantState] = []
        for v in active:
            assert v.proc is not None
            rc = v.proc.poll()
            if rc is not None:
                v.status = "OK" if rc == 0 else f"FAILED(rc={rc})"
                print(f"[done]   {v.tag} -> {v.status}", flush=True)
                continue
            if monitor_drt:
                reason = check_drt_divergence(v, spec)
                if reason:
                    terminate_variant(v, reason)
                    print(f"[prune]  {v.tag} -> {reason}", flush=True)
                    continue
            still_active.append(v)
        active = still_active


def score_place_stage(d: Dict[str, Any]) -> float:
    """Lower is better: penalize negative setup slack, extreme utilization, and long wirelength."""
    die = d["area"]["die_mm2"] or 1e6
    wns = d["timing"]["setup_wns_ns"]
    util = d["area"]["utilization"] or 0.0
    wl_mm = (d["routing"]["wirelength_um"] or 0.0) / 1e3
    slack_pen = abs(min(0.0, wns)) * 50.0 if wns is not None else 100.0
    util_pen = max(0.0, util - 0.72) * 200.0
    return die + slack_pen + util_pen + 0.001 * wl_mm


def prepare_variants(spec: Dict[str, Any], dry_run: bool) -> List[VariantState]:
    base_design = os.path.abspath(spec["base_design_dir"])
    out_root = os.path.abspath(spec["output_root"])
    branch_spec = spec.get("branch_from")  # {"workdir": "...", "stage": "synth"}

    out: List[VariantState] = []
    for item in spec["variants"]:
        tag = item["tag"]
        ddir = os.path.join(out_root, f"orfs_design_{tag}")
        wdir = os.path.join(out_root, f"orfs_work_{tag}")
        lpath = os.path.join(out_root, "reports", f"_bracket_{tag}.log")

        v = VariantState(
            tag=tag,
            design_dir=ddir,
            work_dir=wdir,
            log_path=lpath,
            config_vars={k: str(val) for k, val in item.get("config_vars", {}).items()},
            make_vars={k: str(val) for k, val in item.get("make_vars", {}).items()},
            floorplan_die=item.get("die_override"),
        )
        out.append(v)
        if dry_run:
            continue

        if os.path.exists(ddir):
            shutil.rmtree(ddir)
        shutil.copytree(base_design, ddir)

        if v.floorplan_die and "floorplan_generator" in spec:
            fp_cfg = spec["floorplan_generator"]
            mp_out = os.path.join(ddir, fp_cfg.get("out_tcl_name", "macro_placement.tcl"))
            cmd = [
                sys.executable,
                os.path.join(SCRIPT_DIR, "gen_macro_placement.py"),
                os.path.abspath(fp_cfg["floorplan_json"]),
                os.path.abspath(fp_cfg["synth_netlist"]),
                mp_out,
                "--die",
                v.floorplan_die,
            ]
            for name, lef in fp_cfg.get("lefs", {}).items():
                cmd.extend(["--lef", f"{name}={os.path.abspath(lef)}"])
            res = subprocess.run(cmd, capture_output=True, text=True)
            if res.returncode != 0:
                v.status = "PRUNED"
                v.prune_reason = f"Gate G2 macro fit failed: {res.stderr.strip() or res.stdout.strip()}"
                continue
            v.config_vars["MACRO_PLACEMENT_TCL"] = mp_out

        rewrite_config_mk(os.path.join(ddir, "config.mk"), v.config_vars)
        os.makedirs(wdir, exist_ok=True)

        if branch_spec:
            src_w = os.path.abspath(branch_spec["workdir"])
            st = branch_spec["stage"]
            subprocess.run(
                [sys.executable, os.path.join(SCRIPT_DIR, "branch_from_odb.py"), src_w, wdir, "--stage", st],
                check=True,
            )
    return out


def summarize(variants: List[VariantState], winner: Optional[VariantState]) -> Dict[str, Any]:
    rows = []
    for v in variants:
        d = v.digest or {}
        rows.append({
            "tag": v.tag,
            "status": v.status,
            "prune_reason": v.prune_reason,
            "place_score": None if math.isinf(v.place_score) else round(v.place_score, 3),
            "die_mm2": d.get("area", {}).get("die_mm2"),
            "drc_violations": d.get("routing", {}).get("drc_violations"),
            "setup_wns_ns": d.get("timing", {}).get("setup_wns_ns"),
            "work_dir": v.work_dir,
            "design_dir": v.design_dir,
        })
    return {
        "winner": winner.tag if winner else None,
        "winner_die_mm2": winner.digest["area"]["die_mm2"] if (winner and winner.digest) else None,
        "variants": rows,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Run an ASHA early-stopping ORFS P&R bracket.")
    ap.add_argument("spec", help="Path to JSON bracket specification")
    ap.add_argument("--dry-run", action="store_true", help="Print planned commands and rung logic without running ORFS")
    ap.add_argument("--json-out", default=None, help="Write structured summary JSON to path")
    args = ap.parse_args()

    with open(args.spec, "r", encoding="utf-8") as f:
        spec = json.load(f)

    variants = prepare_variants(spec, args.dry_run)
    early_stop = bool(spec.get("asha_early_stop", True))
    branch_stage = (spec.get("branch_from") or {}).get("stage")
    skip_rung1 = branch_stage in ("place", "cts", "grt")

    if args.dry_run:
        for v in variants:
            r1 = [] if (not early_stop or skip_rung1) else ["place"]
            r2 = ["cts", "route", "finish"] if r1 else ["synth", "floorplan", "place", "cts", "route", "finish"]
            if branch_stage == "cts":
                r2 = ["route", "finish"]
            elif branch_stage == "grt":
                r2 = ["route", "finish"]
            print(f"[dry-run] {v.tag}: rung1={r1} rung2={r2}")
            print("  cmd:", build_shell_cmd(spec, v, r1 or r2))
        return 0

    eligible = [v for v in variants if v.status == "PENDING"]

    # Rung 1: placement screen
    if early_stop and not skip_rung1 and len(eligible) > int(spec.get("min_survivors", 2)):
        run_pool(eligible, ["place"], spec, monitor_drt=False)
        placed: List[VariantState] = []
        for v in eligible:
            if v.status == "OK":
                try:
                    v.digest = orfs_digest.build_digest(v.work_dir)
                    v.place_score = score_place_stage(v.digest)
                    placed.append(v)
                except SystemExit:
                    v.status = "FAILED(no_place_digest)"
        placed.sort(key=lambda x: x.place_score)
        keep_ratio = float(spec.get("keep_ratio", 0.5))
        keep_n = max(int(spec.get("min_survivors", 2)), math.ceil(len(placed) * keep_ratio))
        survivors = placed[:keep_n]
        for loser in placed[keep_n:]:
            loser.status = "PRUNED"
            loser.prune_reason = f"ASHA Rung 1 place_score={loser.place_score:.2f} > cutoff={survivors[-1].place_score:.2f}"
            print(f"[asha]   pruned {loser.tag}: {loser.prune_reason}", flush=True)
        eligible = survivors

    # Rung 2: full route + DRT slope guard
    r2_targets = spec.get("final_targets", ["cts", "route", "finish"] if (early_stop and not skip_rung1) else [" finish"])
    r2_targets = [t.strip() for t in r2_targets if t.strip()]
    if eligible:
        run_pool(eligible, r2_targets, spec, monitor_drt=True)

    clean_ZeroDrc: List[VariantState] = []
    for v in variants:
        if os.path.isdir(os.path.join(v.work_dir, "logs")):
            try:
                v.digest = orfs_digest.build_digest(v.work_dir)
                drc = v.digest["routing"]["drc_violations"]
                if drc == 0 and "finish" in v.digest["stages_completed"]:
                    clean_ZeroDrc.append(v)
            except SystemExit:
                pass

    clean_ZeroDrc.sort(key=lambda x: (x.digest["area"]["die_mm2"] or float("inf")))  # type: ignore[index]
    winner = clean_ZeroDrc[0] if clean_ZeroDrc else None
    summary = summarize(variants, winner)

    out_path = args.json_out or os.path.join(os.path.abspath(spec["output_root"]), "reports", "bracket_summary.json")
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)

    print("\n=== Bracket Summary ===")
    for r in summary["variants"]:
        print(
            f"  {r['tag']:10} status={r['status']:16} die={str(r['die_mm2']):8} mm2 "
            f"DRC={str(r['drc_violations']):6} WNS={str(r['setup_wns_ns']):8} {r['prune_reason']}"
        )
    print(f"Winner: {summary['winner']} (die={summary['winner_die_mm2']} mm2)")
    return 0 if winner else 1


if __name__ == "__main__":
    sys.exit(main())
