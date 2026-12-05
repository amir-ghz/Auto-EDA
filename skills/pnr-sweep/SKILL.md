---
name: pnr-sweep
description: >
  Fire a parallel BRACKET of P&R trials across distinct workdirs (varying die size, place
  density, escape-channel width) and keep whichever routes 0-DRC smallest — instead of serial
  5-hour guess-and-check. Use when a floorplan knob is uncertain and you have spare cores.
---

# Skill: pnr-sweep

**Goal:** replace serial trial-and-error ("run one config, wait 5 h, tweak, repeat") with a
concurrent bracket. This is the single biggest wall-clock lever in the flow.

## When to use
A floorplan knob is *uncertain* — die W/H, `PLACE_DENSITY`, escape-channel width, macro halo —
and you can't tell a priori which value closes. (If it's a specific *error*, that's
[`congestion-doctor`](../congestion-doctor/SKILL.md), not a sweep.)

## Procedure

1. **Branch from the latest shared `.odb` when upstream inputs are identical.** If synthesis (or
   placement/CTS) does not change across variants, fork from that checkpoint with
   [`scripts/branch_from_odb.py`](../../scripts/branch_from_odb.py) instead of re-running
   upstream stages from scratch:
   ```bash
   python3 scripts/branch_from_odb.py orfs_work_base orfs_work_chip_a --stage place
   ```

2. **Pick 3–8 variants** spanning the uncertain knob. Example: three die/density points around
   your best guess (smaller-tighter, nominal, larger-looser).

3. **Run an ASHA early-stopping bracket (`scripts/bracket_runner.py`) or a shell sweep.**
   `bracket_runner.py` materializes isolated `(orfs_design_<tag>, orfs_work_<tag>, _bracket_<tag>.log)`
   trees, screens all variants at `3_place.odb` (pruning the worst fraction by placement WNS,
   utilization, and estimated wirelength), advances survivors to routing, and terminates
   diverging TritonRoute runs early by explicit child process-group PID:
   ```bash
   python3 scripts/bracket_runner.py bracket_spec.json --json-out reports/bracket_summary.json
   ```
   For simple shell sweeps without early-stopping, `templates/flow/sweep.sh.tmpl` generates
   distinct workdirs from a base config + knob list:
   ```bash
   for N in a b c; do setsid bash run_chip_${N}.sh > reports/_chip_${N}.log 2>&1 & done
   ```

4. **Thread each variant's detailed route** (`NUM_CORES=16`) — TritonRoute is the one
   embarrassingly parallel stage. Do NOT expect global route to thread; that's why you bracket.

5. **Inspect results via `scripts/orfs_digest.py`, never raw multi-MB logs.** `orfs_digest.py`
   reads ORFS `METRICS2.1` stage JSONs and the TritonRoute iteration curve in ~40 lines.
   Among variants that reached **0 DRC**, keep the **smallest die**, and record the pruned/losing
   variants in the build log.

## Sizing rule of thumb
`concurrent_variants ≈ host_cores / threads_per_variant`. 128 cores, 16 threads → ~8 variants.
Leave a couple cores for the OS and monitors.

## Kill discipline
Detach with `setsid`. To stop a variant, `ps` and kill by **explicit PID** — never pattern-kill
(it has matched the operator's own shell; hard rule 5).

## Output
The winning floorplan (smallest 0-DRC), plus a recorded bracket showing the search — the
record matters as much as the answer, because it shows the floorplan was found, not guessed.
