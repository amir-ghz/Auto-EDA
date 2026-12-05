#!/usr/bin/env python3
"""branch_from_odb.py — fork an ORFS workdir at a completed .odb stage checkpoint.

Lets pnr-sweep or congestion-doctor branch N downstream experiments directly from
1_synth, 2_floorplan, 3_place, 4_cts, or 5_1_grt without re-running upstream
stages. Hardlinks stage artifacts by default (zero extra disk, preserves exact
inode mtimes so GNU make in ORFS skips all upstream targets cleanly), falling
back to timestamp-preserving copies across filesystems.

Usage:
    branch_from_odb.py <src_workdir> <dst_workdir> --stage <synth|floorplan|place|cts|grt> [--copy]
"""
import argparse
import glob
import os
import shutil
import sys
from typing import Dict, List, Set, Tuple

STAGES = ("synth", "floorplan", "place", "cts", "grt")

STAGE_RULES: Dict[str, Dict[str, Tuple[str, ...]]] = {
    "synth": {
        "prefixes": ("1_",),
        "results_exact": ("mem.json", "clock_period.txt"),
        "objects_exact": ("abc.constr", "copyright.txt"),
        "reports_exact": ("synth_check.txt", "synth_stat.txt"),
    },
    "floorplan": {
        "prefixes": ("2_",),
        "results_exact": (),
        "objects_exact": ("klayout.lyt", "klayout_tech.lef", "rtlmp"),
        "reports_exact": ("2_floorplan_final.rpt",),
    },
    "place": {
        "prefixes": ("3_",),
        "results_exact": (),
        "objects_exact": (),
        "reports_exact": ("3_global_place.rpt", "3_resizer.rpt", "3_detailed_place.rpt"),
    },
    "cts": {
        "prefixes": ("4_",),
        "results_exact": (),
        "objects_exact": (),
        "reports_exact": ("4_cts_final.rpt",),
    },
    "grt": {
        "prefixes": ("5_1_",),
        "results_exact": ("route.guide", "updated_clks.sdc"),
        "objects_exact": (),
        "reports_exact": ("5_global_route.rpt", "congestion.rpt"),
    },
}

REQUIRED_CHECKPOINT = {
    "synth": "1_synth.odb",
    "floorplan": "2_floorplan.odb",
    "place": "3_place.odb",
    "cts": "4_cts.odb",
    "grt": "5_1_grt.odb",
}


def discover_triplet(workdir: str) -> Tuple[str, str, str]:
    res_root = os.path.join(workdir, "results")
    matches = sorted(p for p in glob.glob(os.path.join(res_root, "*", "*", "*")) if os.path.isdir(p))
    if not matches:
        sys.exit(f"FATAL: no results/<platform>/<design>/<variant> found under {workdir}")
    rel = os.path.relpath(matches[0], res_root).split(os.sep)
    return rel[0], rel[1], rel[2]


def active_rules(target_stage: str) -> Tuple[Tuple[str, ...], Set[str], Set[str], Set[str]]:
    idx = STAGES.index(target_stage)
    prefixes: List[str] = []
    res_exact: Set[str] = set()
    obj_exact: Set[str] = set()
    rpt_exact: Set[str] = set()
    for st in STAGES[: idx + 1]:
        r = STAGE_RULES[st]
        prefixes.extend(r["prefixes"])
        res_exact.update(r["results_exact"])
        obj_exact.update(r["objects_exact"])
        rpt_exact.update(r["reports_exact"])
    return tuple(prefixes), res_exact, obj_exact, rpt_exact


def clone_entry(src: str, dst: str, force_copy: bool) -> int:
    if os.path.isdir(src):
        os.makedirs(dst, exist_ok=True)
        count = 0
        for name in sorted(os.listdir(src)):
            count += clone_entry(os.path.join(src, name), os.path.join(dst, name), force_copy)
        st = os.stat(src)
        os.utime(dst, ns=(st.st_atime_ns, st.st_mtime_ns))
        return count
    if os.path.lexists(dst):
        os.unlink(dst)
    if not force_copy:
        try:
            os.link(src, dst)
            return 1
        except OSError:
            pass
    shutil.copy2(src, dst)
    st = os.stat(src)
    os.utime(dst, ns=(st.st_atime_ns, st.st_mtime_ns))
    return 1


def filter_and_clone(src_dir: str, dst_dir: str, prefixes: Tuple[str, ...], exact_names: Set[str], force_copy: bool) -> List[Tuple[int, str]]:
    if not os.path.isdir(src_dir):
        return []
    os.makedirs(dst_dir, exist_ok=True)
    items = []
    for name in os.listdir(src_dir):
        if name.startswith(prefixes) or name in exact_names:
            sp = os.path.join(src_dir, name)
            items.append((os.stat(sp).st_mtime_ns, name))
    items.sort(key=lambda x: (x[0], x[1]))
    cloned = []
    for mtime_ns, name in items:
        clone_entry(os.path.join(src_dir, name), os.path.join(dst_dir, name), force_copy)
        cloned.append((mtime_ns, name))
    return cloned


def main() -> int:
    ap = argparse.ArgumentParser(description="Branch an ORFS workdir at a completed .odb checkpoint.")
    ap.add_argument("src_workdir", help="Completed or partially completed source ORFS workdir")
    ap.add_argument("dst_workdir", help="Destination ORFS workdir to create/populate")
    ap.add_argument("--stage", required=True, choices=STAGES, help="Stage checkpoint to branch from")
    ap.add_argument("--copy", action="store_true", help="Copy files instead of hardlinking")
    args = ap.parse_args()

    src = os.path.abspath(args.src_workdir)
    dst = os.path.abspath(args.dst_workdir)
    if src == dst:
        sys.exit("FATAL: src_workdir and dst_workdir must be distinct")

    pdk, des, var = discover_triplet(src)
    req_odb = os.path.join(src, "results", pdk, des, var, REQUIRED_CHECKPOINT[args.stage])
    if not os.path.isfile(req_odb):
        sys.exit(f"FATAL: required checkpoint missing: {req_odb}")

    prefixes, res_exact, obj_exact, rpt_exact = active_rules(args.stage)

    total = 0
    for tree, exact in (
        ("results", res_exact),
        ("logs", set()),
        ("reports", rpt_exact),
        ("objects", obj_exact),
    ):
        s_sub = os.path.join(src, tree, pdk, des, var)
        d_sub = os.path.join(dst, tree, pdk, des, var)
        os.makedirs(d_sub, exist_ok=True)
        cloned = filter_and_clone(s_sub, d_sub, prefixes, exact, args.copy)
        total += len(cloned)

    mode = "copied" if args.copy else "hardlinked"
    print(
        f"Branched {des} ({pdk}/{var}) at stage '{args.stage}' "
        f"({REQUIRED_CHECKPOINT[args.stage]}) -> {dst} [{total} entries {mode}]"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
