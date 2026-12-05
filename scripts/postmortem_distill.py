#!/usr/bin/env python3
"""postmortem_distill.py — distill a failed->passing P&R recovery into a Hard Rule.

Operationalizes Auto-EDA's self-improvement loop (docs/00_PHILOSOPHY.md, Section 16 of
README.md): given a failed ORFS (design_dir, work_dir) pair and the clean 0-DRC
(design_dir, work_dir) pair that fixed it, extracts the failure symptom from the
failed run's logs/DRC digest, diffs config.mk and constraint.sdc, and emits a
structured symptom -> root cause -> fix entry ready for docs/03_HARD_RULES.md.

Usage:
    postmortem_distill.py <failed_design> <failed_work> <clean_design> <clean_work> [--json]
"""
import argparse
import json
import os
import sys
from typing import Any, Dict, List

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SCRIPT_DIR)
import orfs_digest      # noqa: E402
import verify_signoff   # noqa: E402


def normalize_cfg(cfg: Dict[str, str], design_dir: str) -> Dict[str, str]:
    abs_d = os.path.abspath(design_dir)
    out: Dict[str, str] = {}
    for k, v in cfg.items():
        norm = " ".join(v.replace(abs_d, "$DESIGN_DIR").split())
        out[k] = norm
    return out


def diff_dict(before: Dict[str, str], after: Dict[str, str]) -> Dict[str, Dict[str, str]]:
    changes: Dict[str, Dict[str, str]] = {}
    for k in sorted(set(before) | set(after)):
        b, a = before.get(k, "<unset>"), after.get(k, "<unset>")
        if b != a:
            changes[k] = {"failed": b, "clean": a}
    return changes


def extract_symptom(fd: Dict[str, Any]) -> str:
    if fd["errors"]:
        return fd["errors"][0]
    drc = fd["routing"]["drc_violations"]
    conv = fd["routing"]["drt_convergence"]
    if drc and drc > 0:
        return f"detailed route ended with {drc} DRC violations ({conv})"
    wns = fd["timing"]["setup_wns_ns"]
    if wns is not None and wns < 0:
        return f"setup timing violation WNS={wns} ns at stage {fd['timing']['source_stage']}"
    return f"stopped at stage {fd['last_stage']}"


def main() -> int:
    ap = argparse.ArgumentParser(description="Diff a failed ORFS run against a clean 0-DRC run to draft a Hard Rule.")
    ap.add_argument("failed_design", help="Failed ORFS design dir")
    ap.add_argument("failed_work", help="Failed ORFS work dir")
    ap.add_argument("clean_design", help="Passing 0-DRC ORFS design dir")
    ap.add_argument("clean_work", help="Passing 0-DRC ORFS work dir")
    ap.add_argument("--json", action="store_true", help="Emit JSON output")
    args = ap.parse_args()

    f_cfg = normalize_cfg(verify_signoff.parse_config_mk(os.path.join(args.failed_design, "config.mk")), args.failed_design)
    c_cfg = normalize_cfg(verify_signoff.parse_config_mk(os.path.join(args.clean_design, "config.mk")), args.clean_design)
    cfg_delta = diff_dict(f_cfg, c_cfg)

    f_dig = orfs_digest.build_digest(args.failed_work)
    c_dig = orfs_digest.build_digest(args.clean_work)

    symptom = extract_symptom(f_dig)
    fix_parts: List[str] = [f"`{k}`: `{v['failed']}` -> `{v['clean']}`" for k, v in cfg_delta.items()]
    fix_summary = "; ".join(fix_parts) if fix_parts else "make CLI / floorplan.json adjustment (inspect run_*.sh diff)"

    payload: Dict[str, Any] = {
        "symptom": symptom,
        "failed_metrics": {
            "last_stage": f_dig["last_stage"],
            "die_mm2": f_dig["area"]["die_mm2"],
            "drc": f_dig["routing"]["drc_violations"],
            "wns_ns": f_dig["timing"]["setup_wns_ns"],
        },
        "clean_metrics": {
            "last_stage": c_dig["last_stage"],
            "die_mm2": c_dig["area"]["die_mm2"],
            "drc": c_dig["routing"]["drc_violations"],
            "wns_ns": c_dig["timing"]["setup_wns_ns"],
        },
        "config_mk_delta": cfg_delta,
        "markdown_table_row": f"| `{symptom}` | <fill physical root cause> | {fix_summary} |",
    }

    if args.json:
        print(json.dumps(payload, indent=2))
        return 0

    print("=== Candidate Hard Rule Entry (for docs/03_HARD_RULES.md) ===\n")
    print(f"- **Observed symptom:** {symptom}")
    print(
        f"- **Outcome shift:** DRC `{f_dig['routing']['drc_violations']}` -> `{c_dig['routing']['drc_violations']}`, "
        f"Die `{f_dig['area']['die_mm2']}` -> `{c_dig['area']['die_mm2']} mm^2`, "
        f"WNS `{f_dig['timing']['setup_wns_ns']}` -> `{c_dig['timing']['setup_wns_ns']} ns`"
    )
    print(f"- **Config delta:** {fix_summary}\n")
    print("Paste into `docs/03_HARD_RULES.md` symptom -> root cause -> fix table:")
    print(payload["markdown_table_row"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
