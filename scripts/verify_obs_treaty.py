#!/usr/bin/env python3
"""verify_obs_treaty.py — enforce the layer treaty on a hardened block abstract.

A block abstract (LEF) must obstruct only up to a maximum metal layer, so the chip's
power-delivery network can own the top metals. A block that sneaks an obstruction onto a
top metal detonates the chip PDN (PDN-0006) hours into a later run. This is Auto-EDA hard
rule #1 (see docs/03_HARD_RULES.md) and block-harden Gate G1.

Usage:
    verify_obs_treaty.py <block.lef> <block_name> <max_metal>

    <max_metal> is the highest metalN the block is allowed to obstruct (e.g. 6 or 7).

Exit code 0 = CLEAN (safe for the chip to consume). 1 = FAIL (re-harden the block).
"""
import re
import sys


def main() -> int:
    if len(sys.argv) != 4:
        print(__doc__)
        return 2
    lef_path, name, mx = sys.argv[1], sys.argv[2], int(sys.argv[3])
    lef = open(lef_path).read()

    # grab the OBS ... END <name> region and collect the metal layers it obstructs
    obs = re.search(rf"OBS(.*?)END\s+{re.escape(name)}", lef, re.S)
    layers = sorted(set(int(l) for l in re.findall(r"LAYER metal(\d+)", obs.group(1)))) if obs else []
    bad = [l for l in layers if l > mx]

    status = f"FAIL: {bad}" if bad else "CLEAN"
    print(f"{name} OBS metal layers: {layers} (max allowed metal{mx}) -> {status}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
