---
name: area-audit
description: >
  Parse signoff reports (area/timing/power/DRC/wirelength) and build a defensible,
  node-normalized comparison table against published designs in your class — measured numbers
  first, scaled numbers labeled separately. Use at signoff, fed by baseline-researcher.
---

# Skill: area-audit

**Goal:** turn raw signoff reports into the area/SRAM/power comparison that a reviewer can
reconstruct and trust. Enforces the honesty doctrine on numbers (docs/05_AREA_METHODOLOGY.md).

## Inputs
- The chip signoff reports (`orfs_work_chip*/.../reports/`, yosys area report).
- The baseline rows extracted by [`baseline-researcher`](../../agents/baseline-researcher.md)
  (one row per competitor, verbatim + page reference, derived flagged).

## Procedure

1. **Verify signoff integrity first (`scripts/verify_signoff.py`).** Before quoting any number,
   run the out-of-band auditor to confirm monotonic `RTL -> 1_2_yosys.v -> 6_final.odb`
   timestamps, preserved SDC clock period, preserved macro/instance counts, and 0 routing DRC:
   ```bash
   python3 scripts/verify_signoff.py <orfs_design_dir> <orfs_work_dir> \
       --expected-clock-ns <period> --cert-out reports/SIGNOFF_CERTIFICATE.md
   ```

2. **Parse your design (`scripts/area_report.py` + optional `scripts/vcd_power.py`).** If an
   `rtl-verify` VCD waveform is available, run `scripts/vcd_power.py` against `6_final.spef`
   so power reflects real workload switching rather than ORFS default toggle rates. Then run
   `scripts/area_report.py --workdir <orfs_work_dir>` (with `--emit-latex reports/table_area.tex`
   when generating the paper's `booktabs` comparison table).

3. **Compute the SRAM fraction.** Memory-heavy dies commonly land at 80–95% SRAM by area —
   state it plainly; if it is the norm for your class, it is context, not a weakness.

4. **Build the comparison table** (template in docs/05_AREA_METHODOLOGY.md): one row per
   design — class, on-chip memory, chip area WITH NODE, node/flow, freq, power+method.
   Every baseline cell is quoted-with-page-ref or explicitly marked derived.

5. **Normalize** (the numbers that transfer across designs) — pick the unit your design class
   compares on and use it consistently:
   - area per unit of compute (e.g. mm² per multiplier, per core, per channel),
   - on-chip memory per unit of compute,
   - overhead logic per unit (the specialization story).

6. **Split measured vs scaled.** Headline = measured at your node (e.g. "X mm² @45 nm"). Any
   finer-node figure is analytic scaling, reported separately and labeled with its factor +
   source. Never blend them into one number.

7. **Sanity check.** If your open-tool area lands close to an independently-built baseline at
   the same node in your class, say so — that agreement is your strongest external check.
   Don't chase a *smaller* number than the in-family baseline.

## Honesty doctrine on numbers (non-negotiable)
- SRAM tier: OpenRAM is conservative vs a foundry compiler — report the fakeram-closure area
  and the OpenRAM estimate, and say which is which.
- Power: if bottom-up from per-block signoff at default activity, say so; cross-paper power is
  indicative, not calibrated.
- Frequency: if your clock is below a baseline's, at a finer commercial node, state the gap + why.
- Off-chip BW: if a simulator model with no PHY, say so (same status as most baselines).

## Output
The comparison table + normalized block + a short honest analysis paragraph — drop-in for the
paper's evaluation section, every number traceable.
