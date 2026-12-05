---
name: timing-doctor
description: >
  Diagnose setup and hold violations from OpenSTA reports, map critical paths back to exact
  Verilog file:line cones via Yosys RTLIL attributes, and apply the right fix: multi-clock
  domain separation, macro proximity, Yosys SYNTH_STRATEGY sweeps, or gated RTL pipelining.
---

# Skill: timing-doctor

**Goal:** close setup and hold timing without letting `repair_timing` grind for hours trying to
buffer away logic depth or macro setup arcs.

## When to use
- Setup WNS < 0 after `3_place`, `4_cts`, `5_1_grt`, or `6_report`.
- `repair_timing` loops or stalls with WNS pinned at a large negative number.
- `RSZ-0060 max buffer count` fires during CTS or post-route hold repair.

## Procedure

1. **Run `scripts/sta_to_rtl.py` on the workdir (never eyeball raw 50 MB STA logs):**
   ```bash
   python3 scripts/sta_to_rtl.py <orfs_work_dir> --top-k 5
   ```
   The script parses the latest OpenSTA `.rpt`, indexes Yosys `1_1_yosys_canonicalize.rtlil`
   `(* src *)` attributes back to `rtl/*.v:line`, separates cell delay, interconnect RC delay,
   repair-buffer count, and macro library setup arcs, and classifies every violating path.

2. **Dispatch strictly by path classification:**

   | classification | what the report shows | fix |
   |---|---|---|
   | `MACRO_INTERNAL_ARC` | `lib_setup` > 1.2 ns dominates arrival inside a hardened block/SRAM | **Hard Rule 3.** Put slow control/preprocessing blocks on their own slow clock domain, or add an explicit `set_multicycle_path` / `set_false_path` in `constraint.sdc` (with human signoff). |
   | `WIRE_DOMINATED` | interconnect RC is ≥ 45% of data delay | Tighten macro placement proximity in `floorplan.json` or cap `SYNTH_MAX_FANOUT`. Do **not** spam buffers across a 3 mm channel. |
   | `SYNTH_TUNABLE` | ≤ 30 logic levels, miss ≤ 25% of clock period, cell-dominated | Sweep Yosys `SYNTH_STRATEGY` (`DELAY 0`..`DELAY 4` vs `AREA 0`..`AREA 3`) across a parallel bracket (`pnr-sweep`). Zero RTL change required. |
   | `LOGIC_DEPTH_WALL` | > 30 combinational levels or deep negative slack on a true datapath | **Stop at a Gate.** Buffers cannot fix logic depth. Present the reported `rtl/*.v:line` cone to the human, insert a pipeline register via `rtl-designer`, and re-prove equivalence with `rtl-verify` before re-hardening. |
   | `HOLD_VIOLATION` | min-path violation or `RSZ-0060` storm on shallow pipelines | Set `HOLD_SLACK_MARGIN = -0.15` (down to `-0.30` if needed) or check inter-domain clock skew. |

## Traps
- **Buffering combinational depth:** if `logic_levels` is 45 and `repair_buffers` is already 20+,
  another resizer pass only bloats utilization and worsens routing congestion. Fix the clock
  domain or pipeline the RTL.
- **Silent clock relaxation:** never increase the clock period in `constraint.sdc` to make WNS
  turn green without explicit human approval and recording the lower frequency in signoff notes
  (enforced by `scripts/verify_signoff.py`).

## Output
Closed setup/hold timing at the declared clock period, or a logged Gate escalation naming the
exact `rtl/*.v:line` cone and measured logic depth.
