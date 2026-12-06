#!/usr/bin/env python3
"""verify_obs_treaty.py — enforce the layer treaty on a hardened block abstract.

A block abstract (LEF) must obstruct only up to a maximum metal layer, so the chip's
power-delivery network can own the top metals. A block that sneaks an obstruction onto a
top metal detonates the chip PDN (PDN-0006) hours into a later run. This is Auto-EDA hard
rule #1 (see docs/03_HARD_RULES.md) and block-harden Gate G1.

Usage:
    verify_obs_treaty.py <block.lef> <block_name> <max_metal> [--array-coverage <0..1>]

    <max_metal> is the highest metalN the block is allowed to obstruct (e.g. 6 or 7).
    If --array-coverage >= 0.50 (or when 4 of 5 odd horizontal layers [1,3,5,7] are obstructed),
    prints an explicit Rule-13 horizontal-track advisory.

Exit code 0 = CLEAN (safe for the chip to consume). 1 = FAIL (re-harden the block).
"""
import argparse
import re
import sys


def main() -> int:
    ap = argparse.ArgumentParser(add_help=False)
    ap.add_argument("lef_path", nargs="?")
    ap.add_argument("name", nargs="?")
    ap.add_argument("mx", nargs="?", type=int)
    ap.add_argument("--array-coverage", type=float, default=0.0)
    a, extra = ap.parse_known_args()
    if extra or not a.lef_path or not a.name or a.mx is None:
        print(__doc__)
        return 2

    lef = open(a.lef_path).read()

    # grab the OBS ... END <name> region and collect the metal layers it obstructs
    obs = re.search(rf"OBS(.*?)END\s+{re.escape(a.name)}", lef, re.S)
    layers = sorted(set(int(l) for l in re.findall(r"LAYER metal(\d+)", obs.group(1)))) if obs else []
    bad = [l for l in layers if l > a.mx]

    status = f"FAIL: {bad}" if bad else "CLEAN"
    print(f"{a.name} OBS metal layers: {layers} (max allowed metal{a.mx}) -> {status}")

    horiz_blocked = [l for l in (1, 3, 5, 7) if l in layers]
    if not bad and len(horiz_blocked) >= 4:
        if a.array_coverage >= 0.50:
            print(f"FAIL Rule-13: {a.name} obstructs horizontal metals {horiz_blocked} while "
                  f"tiling {a.array_coverage * 100:.0f}% of the die -> cap leaf PDN at metal6.")
            return 1
        print(f"[NOTE Rule-13] {a.name} obstructs 4/5 horizontal metals {horiz_blocked}; safe for "
              f"sparse blocks, but cap at metal6 (templates/design/pdn_block_m6.tcl) if tiling >50% of die.")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
