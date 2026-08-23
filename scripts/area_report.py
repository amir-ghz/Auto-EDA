#!/usr/bin/env python3
"""area_report.py — pull the numbers the area-audit skill needs from signoff artifacts.

Parses a Yosys area report (`Chip area for module ...`, `sequential elements`) and, if given
an OpenROAD-style report, the die area / utilization / DRC lines. Emits a compact summary the
area-analyst turns into the comparison table. Numbers are reported as-measured; node scaling
and normalization happen downstream (see docs/05_AREA_METHODOLOGY.md) — this script never
scales or fudges.

Usage:
    area_report.py <yosys_area.txt> [openroad_report.txt ...]
"""
import re
import sys


def parse_yosys(path: str) -> dict:
    txt = open(path).read()
    out = {}
    m = re.search(r"Chip area for module '\\?([^']+)':\s*([0-9.]+)", txt)
    if m:
        out["top_module"] = m.group(1)
        out["cell_area_um2"] = float(m.group(2))
    m = re.search(r"sequential elements:\s*([0-9.]+)\s*\(([0-9.]+)%\)", txt)
    if m:
        out["seq_area_um2"] = float(m.group(1))
        out["seq_pct"] = float(m.group(2))
    m = re.search(r"^\s*([0-9]+)\s+.*cells", txt, re.M)
    if m:
        out["cell_count"] = int(m.group(1))
    return out


def parse_openroad(path: str) -> dict:
    txt = open(path).read()
    out = {}
    for key, pat in {
        "die_area": r"[Dd]ie area[^\d]*([\d.]+\s*x\s*[\d.]+|[\d.]+)",
        "utilization": r"[Uu]tilization[^\d]*([\d.]+)\s*%?",
        "drc_violations": r"(?:DRC|violations?)[^\d]*([\d]+)",
        "wns": r"wns[^\-\d]*(-?[\d.]+)",
        "tns": r"tns[^\-\d]*(-?[\d.]+)",
    }.items():
        m = re.search(pat, txt, re.I)
        if m:
            out[key] = m.group(1).strip()
    return out


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    summary = {"yosys": parse_yosys(sys.argv[1])}
    for p in sys.argv[2:]:
        summary.setdefault("openroad", {}).update(parse_openroad(p))

    print("=== area-audit raw summary (as-measured; not scaled) ===")
    for section, d in summary.items():
        print(f"[{section}]")
        for k, v in d.items():
            print(f"  {k:16} = {v}")
    print("\nReminder: report measured @node; scale/normalize downstream, labeled separately.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
