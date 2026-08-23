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

1. **Pick 3–8 variants** spanning the uncertain knob. Example: three die/density points around
   your best guess (smaller-tighter, nominal, larger-looser).

2. **Materialize each as a self-contained quadruple** so they never collide:
   ```
   orfs_design_chip<N>/config.mk   (the varied knob)
   orfs_work_chip<N>/              (its build tree)
   run_chip<N>.sh                  (its runner)
   reports/_chip<N>.log            (its log)
   ```
   `templates/flow/sweep.sh.tmpl` generates these from a base config + a knob list.

3. **Launch concurrently, sized to the host.** Each chip P&R wants ~8–16 detailed-route
   threads, so on a 128-core box run 6–8 variants at once without oversubscribing:
   ```bash
   for N in a b c; do setsid bash run_chip_${N}.sh > reports/_chip_${N}.log 2>&1 & done
   ```

4. **Thread each variant's detailed route** (`NUM_CORES=16`) — TritonRoute is the one
   embarrassingly parallel stage. Do NOT expect global route to thread; that's why you bracket.

5. **Pick the winner:** among variants that reached **0 DRC**, keep the **smallest die**. Record
   the losers and why (so the design log shows the search, not just the answer).

## Sizing rule of thumb
`concurrent_variants ≈ host_cores / threads_per_variant`. 128 cores, 16 threads → ~8 variants.
Leave a couple cores for the OS and monitors.

## Kill discipline
Detach with `setsid`. To stop a variant, `ps` and kill by **explicit PID** — never pattern-kill
(it has matched the operator's own shell; hard rule 5).

## Output
The winning floorplan (smallest 0-DRC), plus a recorded bracket showing the search — the
record matters as much as the answer, because it shows the floorplan was found, not guessed.
