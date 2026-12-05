#!/usr/bin/env python3
"""verify_signoff.py — independent signoff integrity and honesty auditor.

Autonomous agents under optimization pressure can inadvertently game metrics by
relaxing SDC clock periods, black-boxing or dropping SRAM/logic instances, or
reading stale reports from an earlier build.

This script audits an ORFS design + workdir out-of-band against Auto-EDA Gates
G1-G4 and the Honesty Doctrine (docs/00_PHILOSOPHY.md):
  1. Monotonic timestamp chain (RTL <= 1_2_yosys.v <= 6_final.odb, non-stale DRC rpt)
  2. SDC clock constraint preservation (primary clock period <= expected target)
  3. Instance & macro preservation (zero dropped macros, non-empty stdcell netlist)
  4. Optional block OBS layer-treaty verification (--block-lef NAME:PATH:MAX_METAL)
  5. Physical signoff: 0 routing DRC in both 5_2_route.json and 5_route_drc.rpt,
     plus explicit surfacing of any 6_report.log PDN/connectivity errors (e.g. PSM-0069)
  6. Emits a SHA-256 provenance manifest (--cert-out SIGNOFF_CERTIFICATE.md).

Exit code 0 = PASS (all enforced gates clean), 1 = FAIL.

Usage:
    verify_signoff.py <design_dir> <work_dir> [--expected-clock-ns FLOAT]
                      [--expected-macros INT] [--block-lef NAME:LEF:MAXM ...]
                      [--allow-psm-warnings] [--cert-out SIGNOFF_CERTIFICATE.md] [--json]
"""
import argparse
import glob
import hashlib
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SCRIPT_DIR)
import orfs_digest  # noqa: E402


def sha256_file(path: str, max_bytes: int = 64 * 1024 * 1024) -> str:
    """Compute SHA-256 (full hash up to max_bytes; head+tail+size fingerprint for huge binaries)."""
    st = os.stat(path)
    h = hashlib.sha256()
    with open(path, "rb") as f:
        if st.st_size <= max_bytes:
            while True:
                chunk = f.read(1024 * 1024)
                if not chunk:
                    break
                h.update(chunk)
            return h.hexdigest()
        h.update(f.read(4 * 1024 * 1024))
        f.seek(max(0, st.st_size - 4 * 1024 * 1024))
        h.update(f.read(4 * 1024 * 1024))
        h.update(str(st.st_size).encode("ascii"))
    return f"sampled:{h.hexdigest()[:32]}:size={st.st_size}"


def parse_config_mk(cfg_path: str) -> Dict[str, str]:
    out: Dict[str, str] = {}
    if not os.path.isfile(cfg_path):
        return out
    buf = ""
    with open(cfg_path, "r", encoding="utf-8", errors="replace") as f:
        for raw in f:
            line = raw.split("#", 1)[0].rstrip()
            if line.endswith("\\"):
                buf += line[:-1] + " "
                continue
            buf += line
            m = re.match(r"^\s*(?:export\s+)?([A-Za-z0-9_]+)\s*(?:\?=|:=|=)\s*(.*)$", buf)
            if m:
                out[m.group(1)] = m.group(2).strip()
            buf = ""
    return out


def extract_sdc_clocks(sdc_path: str) -> List[Tuple[str, float]]:
    clocks: List[Tuple[str, float]] = []
    if not sdc_path or not os.path.isfile(sdc_path):
        return clocks
    txt = open(sdc_path, "r", encoding="utf-8", errors="replace").read()
    # Handle explicit numbers and simple Tcl `set clk_period X` variables
    vars_map: Dict[str, float] = {}
    for mv in re.finditer(r"set\s+([A-Za-z0-9_]+)\s+([\d.]+)", txt):
        vars_map[mv.group(1)] = float(mv.group(2))
    for mc in re.finditer(r"create_clock\s+([^\n]+)", txt):
        body = mc.group(1)
        mp = re.search(r"-period\s+(?:\$([A-Za-z0-9_]+)|([\d.]+))", body)
        mn = re.search(r"-name\s+(\S+)", body)
        cname = mn.group(1) if mn else "clk"
        if mp:
            per = vars_map.get(mp.group(1), -1.0) if mp.group(1) else float(mp.group(2))
            if per > 0:
                clocks.append((cname, per))
    return clocks


def expand_design_vars(raw_val: str, design_dir: str) -> str:
    return raw_val.replace("$(DESIGN_DIR)", design_dir).replace("${DESIGN_DIR}", design_dir)


def expand_verilog_files(raw_val: str, design_dir: str) -> List[str]:
    expanded = expand_design_vars(raw_val, design_dir)
    files: List[str] = []
    for tok in expanded.split():
        if "$" in tok:
            continue
        p = tok if os.path.isabs(tok) else os.path.join(design_dir, tok)
        hits = glob.glob(os.path.normpath(p))
        files.extend(h for h in hits if os.path.isfile(h))
    return sorted(set(files))


def render_certificate(audit: Dict[str, Any]) -> str:
    verdict = "PASS" if audit["passed"] else "FAIL"
    lines = [
        f"# Auto-EDA Signoff Audit Certificate — `{audit['design']}` ({verdict})",
        "",
        f"- **Timestamp (UTC):** `{audit['timestamp_utc']}`",
        f"- **Platform / Variant:** `{audit['platform']}` / `{audit['variant']}` (measured at `{audit['platform']}`, never scaled)",
        f"- **Overall Verdict:** **{verdict}**",
        "",
        "## Gate Checks",
        "",
        "| Check | Status | Detail |",
        "|---|---|---|",
    ]
    for chk in audit["checks"]:
        st = "PASS" if chk["passed"] else ("WARN" if chk.get("severity") == "warn" else "FAIL")
        lines.append(f"| `{chk['name']}` | **{st}** | {chk['detail']} |")

    d = audit["digest"]
    a, t, p, r = d["area"], d["timing"], d["power"], d["routing"]
    lines.extend([
        "",
        "## Measured Signoff Summary (Unscaled)",
        "",
        f"- **Die Area:** `{a['die_mm2']} mm^2` (`{audit['platform']}`) — Instance: `{a['instance_mm2']} mm^2` "
        f"(Macros: `{a['macro_mm2']} mm^2` [{a['macro_pct_of_instance']}%], StdCell: `{a['stdcell_mm2']} mm^2`)",
        f"- **Counts:** `{a['macro_count']}` macros, `{a['stdcell_count']}` standard cells, utilization `{a['utilization']}`",
        f"- **Timing (`{t['source_stage']}`):** Setup WNS `{t['setup_wns_ns']} ns`, TNS `{t['setup_tns_ns']} ns`, `fmax = {t['fmax_mhz']} MHz`",
        f"- **Power (`{p['source_stage']}`):** `{p['total_w']} W` (label switching-activity source in paper text)",
        f"- **Routing DRC:** `{r['drc_violations']}` violations (`{r['drt_convergence']}`)",
        "",
        "## Artifact Fingerprints (SHA-256)",
        "",
    ])
    for fn, digest_hex in audit["hashes"].items():
        lines.append(f"- `{fn}`: `{digest_hex}`")
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser(description="Independent signoff integrity and honesty verifier.")
    ap.add_argument("design_dir", help="ORFS design directory containing config.mk and constraint.sdc")
    ap.add_argument("work_dir", help="ORFS work directory containing logs/, reports/, results/")
    ap.add_argument("--expected-clock-ns", type=float, default=None, help="Maximum allowed primary clock period in ns")
    ap.add_argument("--expected-macros", type=int, default=None, help="Expected macro instance count")
    ap.add_argument("--block-lef", action="append", default=[], help="Verify Gate G1 OBS treaty: NAME:LEF_PATH:MAX_METAL")
    ap.add_argument("--allow-psm-warnings", action="store_true", help="Downgrade PSM-0069 finish errors to warnings if 0 routing DRC")
    ap.add_argument("--cert-out", default=None, help="Write Markdown signoff certificate to path")
    ap.add_argument("--json", action="store_true", help="Emit JSON output")
    args = ap.parse_args()

    ddir = os.path.abspath(args.design_dir)
    wdir = os.path.abspath(args.work_dir)
    cfg_mk = os.path.join(ddir, "config.mk")
    cfg = parse_config_mk(cfg_mk)

    digest = orfs_digest.build_digest(wdir)
    pdk, des, var = digest["platform"], digest["design"], digest["variant"]
    res_dir = os.path.join(wdir, "results", pdk, des, var)
    rpt_dir = os.path.join(wdir, "reports", pdk, des, var)
    log_dir = os.path.join(wdir, "logs", pdk, des, var)

    checks: List[Dict[str, Any]] = []

    def add_check(name: str, passed: bool, detail: str, severity: str = "error") -> None:
        checks.append({"name": name, "passed": passed, "detail": detail, "severity": severity})

    # 1. Timestamp chain check
    synth_v = os.path.join(res_dir, "1_2_yosys.v")
    final_odb = os.path.join(res_dir, "6_final.odb")
    route_odb = os.path.join(res_dir, "5_2_route.odb")
    drc_rpt = os.path.join(rpt_dir, "5_route_drc.rpt")

    rtl_files = expand_verilog_files(cfg.get("VERILOG_FILES", ""), ddir)
    if os.path.isfile(synth_v) and os.path.isfile(final_odb):
        t_synth = os.stat(synth_v).st_mtime
        t_final = os.stat(final_odb).st_mtime
        rtl_newer = [os.path.basename(p) for p in rtl_files if os.stat(p).st_mtime > t_synth + 2.0]
        chain_ok = (t_final + 2.0 >= t_synth) and not rtl_newer
        detail = f"1_2_yosys.v <= 6_final.odb ({len(rtl_files)} RTL files checked)"
        if rtl_newer:
            detail = f"STALE SYNTHESIS: RTL modified after 1_2_yosys.v: {rtl_newer}"
        elif t_final + 2.0 < t_synth:
            detail = "STALE FINAL ODB: 6_final.odb is older than 1_2_yosys.v"
        add_check("timestamp_chain", chain_ok, detail)
    else:
        add_check("timestamp_chain", False, "Missing 1_2_yosys.v or 6_final.odb")

    if os.path.isfile(drc_rpt) and os.path.isfile(route_odb):
        drc_fresh = os.stat(drc_rpt).st_mtime + 60.0 >= os.stat(route_odb).st_mtime
        add_check("drc_report_freshness", drc_fresh, f"5_route_drc.rpt matches 5_2_route.odb window ({drc_fresh})")
    else:
        add_check("drc_report_freshness", False, "Missing 5_route_drc.rpt or 5_2_route.odb")

    # 2. SDC clock integrity
    sdc_cfg = expand_design_vars(cfg.get("SDC_FILE", os.path.join(ddir, "constraint.sdc")), ddir)
    if not os.path.isabs(sdc_cfg):
        sdc_cfg = os.path.join(ddir, sdc_cfg)
    sdc_cfg = os.path.normpath(sdc_cfg)
    final_sdc = os.path.join(res_dir, "6_1_fill.sdc")
    if not os.path.isfile(final_sdc):
        final_sdc = os.path.join(res_dir, "4_cts.sdc")
    clks_in = extract_sdc_clocks(sdc_cfg)
    clks_out = extract_sdc_clocks(final_sdc)
    if args.expected_clock_ns is not None:
        observed = clks_out or clks_in
        if observed:
            p_main = observed[0][1]
            ok_clk = p_main <= args.expected_clock_ns + 1e-4
            add_check("clock_constraint", ok_clk, f"Observed {observed[0][0]}={p_main} ns vs limit {args.expected_clock_ns} ns")
        else:
            add_check("clock_constraint", False, "Could not parse create_clock period from SDC")
    elif clks_in and clks_out:
        ok_match = abs(clks_in[0][1] - clks_out[0][1]) < 1e-3
        add_check("clock_constraint", ok_match, f"Design SDC {clks_in[0]} vs final SDC {clks_out[0]}")
    else:
        add_check("clock_constraint", bool(clks_in or clks_out), f"Parsed clocks: design={clks_in}, stage={clks_out}")

    # 3. Instance & macro preservation
    synth_json_p = os.path.join(log_dir, "1_synth.json")
    s_mac = None
    if os.path.isfile(synth_json_p):
        sj = json.load(open(synth_json_p, "r", encoding="utf-8"))
        s_mac = sj.get("synth__design__instance__count__macros")
    f_mac = digest["area"]["macro_count"]
    f_std = digest["area"]["stdcell_count"] or 0

    mac_ok = (f_std > 0) and (s_mac == f_mac if (s_mac is not None and f_mac is not None) else True)
    if args.expected_macros is not None and f_mac != args.expected_macros:
        mac_ok = False
    add_check(
        "netlist_preservation",
        mac_ok,
        f"synth_macros={s_mac}, final_macros={f_mac}"
        + (f" (expected={args.expected_macros})" if args.expected_macros is not None else "")
        + f", stdcells={f_std}",
    )

    # 4. Optional Gate G1 OBS layer treaty checks
    for spec in args.block_lef:
        parts = spec.split(":")
        if len(parts) != 3:
            sys.exit(f"FATAL: invalid --block-lef '{spec}' (expected NAME:LEF_PATH:MAX_METAL)")
        bname, blef, maxm = parts
        res = subprocess.run(
            [sys.executable, os.path.join(SCRIPT_DIR, "verify_obs_treaty.py"), blef, bname, maxm],
            capture_output=True,
            text=True,
        )
        add_check(f"obs_treaty:{bname}", res.returncode == 0, res.stdout.strip() or res.stderr.strip())

    # 5. Gate G3: 0 DRC + finish error check
    drc_cnt = digest["routing"]["drc_violations"]
    add_check("zero_routing_drc", drc_cnt == 0, f"DRC violations = {drc_cnt} ({digest['routing']['drt_convergence']})")

    errs = digest["errors"]
    if not errs:
        add_check("flow_error_log", True, "0 [ERROR] lines across stage logs")
    else:
        only_psm = all("PSM-" in e for e in errs)
        sev = "warn" if (only_psm and args.allow_psm_warnings) else "error"
        add_check("flow_error_log", False, "; ".join(errs), severity=sev)

    hashes: Dict[str, str] = {}
    for label, p in (
        ("config.mk", cfg_mk),
        ("constraint.sdc", sdc_cfg),
        ("1_2_yosys.v", synth_v),
        ("6_final.odb", final_odb),
        ("6_final.gds", os.path.join(res_dir, "6_final.gds")),
    ):
        if os.path.isfile(p):
            hashes[label] = sha256_file(p)

    passed = all(c["passed"] or c.get("severity") == "warn" for c in checks)
    audit = {
        "design": des,
        "platform": pdk,
        "variant": var,
        "timestamp_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "passed": passed,
        "checks": checks,
        "hashes": hashes,
        "digest": digest,
    }

    cert_md = render_certificate(audit)
    if args.cert_out:
        os.makedirs(os.path.dirname(os.path.abspath(args.cert_out)), exist_ok=True)
        with open(args.cert_out, "w", encoding="utf-8") as f:
            f.write(cert_md)

    if args.json:
        print(json.dumps(audit, indent=2))
    else:
        print(cert_md)
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
