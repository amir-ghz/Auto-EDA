---
name: congestion-doctor
description: >
  Recover a chip route that won't close — diagnose GRT/DRT congestion and DRC storms and apply
  the proven fix, NOT the intuitive-but-wrong one (spreading the array / starving layers both
  make it worse). Use whenever global or detailed route blows up.
---

# Skill: congestion-doctor

**Goal:** get a stuck route to 0 DRC without the two expensive anti-patterns that *feel* right
and make it worse. This skill is almost entirely "do not do the intuitive thing."

## First: localize spatially, then decide bug vs knob
Run [`scripts/drc_spatial_digest.py`](../../scripts/drc_spatial_digest.py) on the workdir (do
not read raw multi-thousand-line coordinate lists in `5_route_drc.rpt` or `congestion.rpt`):
```bash
python3 scripts/drc_spatial_digest.py <orfs_work_dir> --heatmap-png reports/drc_heatmap.png
```
It cross-references every violation bbox against `2_2_floorplan_macro.tcl` + macro LEFs and
groups them into `MACRO_INTERIOR` (OBS treaty leak), `MACRO_EDGE` (pin/halo choke),
`DIE_BOUNDARY` (strap sliver), or `CHANNEL_TILE` (escape-channel saturation), plus an optional
2D PNG hotspot overlay.

- **Bug** (a specific error or localized `MACRO_INTERIOR` / `DIE_BOUNDARY` cluster): match the
  symptom to the table below and apply the fix.
- **Uncertain knob** (die size / density / channel width unclear): STOP diagnosing serially.
  Fire a [`pnr-sweep`](../pnr-sweep/SKILL.md) bracket (`scripts/bracket_runner.py`) across
  variants in parallel and keep the smallest 0-DRC. Racing configs beats hand-tuning one.

## The two anti-patterns (measured, do NOT do these)
1. **Do NOT spread a regular macro array to relieve congestion.** A bigger macro pitch
   *lengthens* the fan-out nets feeding the array → center congestion gets **worse**, and the
   DRC count climbs. The fix is a routing **escape channel** (free one full-width die band) +
   a looser `PLACE_DENSITY`.
2. **Do NOT starve metal layers.** Reserving a large fraction of metal2–3 diverges detailed
   route to six figures of violations. Use the proven layer-adjustment recipe, not starvation.

## The proven recipe
- Escape channel: pack macros to free a full-width routing band (see chip-assemble floorplan
  doctrine).
- Layer adjustment (`PRE_GLOBAL_ROUTE_TCL`): metal2–metal3 ~0.30, metal4–metal10 ~0.10.
- Bounded iterations: `GLOBAL_ROUTE_ARGS="-congestion_iterations 8 -allow_congestion"`,
  `DETAILED_ROUTE_ARGS="-droute_end_iter 8"`.
- `MIN_CLK_ROUTING_LAYER=metal6` (keep the clock off the congested lower metals).
- Patched flow + `RECOVER_POWER=0` (dodge the GRT recover-power crash on `-allow_congestion`).

## Symptom → fix
| symptom | fix |
|---|---|
| `GRT-0118 congestion too high` | escape channel + looser density; if truly out of room, grow die 5–10% |
| horizontal GRT overflow (`capacity:1 usage:2`) over a 2D block array | `M7` leaf PDN blocks 4/5 horizontal metals (`m1,3,5,7`) — re-harden leaf blocks with `M6` ceiling (`templates/design/pdn_block_m6.tcl`, Rule 13) |
| detailed route diverges (100k+ violations) | you starved layers — restore the m2-m3 ~0.30 / m4-m10 ~0.10 recipe |
| `PDN-0006 obstruction on metal8/9` | a block violates the layer treaty — re-harden it ≤ metalN (block-harden Gate G1) |
| `PDN-0179 unable to repair channels` | pitch mismatch (Rule 9), `[halo, halo+6µm]` edge sliver (Rule 11), or `tapcell` `2.8 µm` inter-column slivers — pass `--emit-tapcell-tcl` to `gen_macro_placement.py` (Rule 12) |
| `RSZ-0060 max buffer count` (CTS) | hold storm on a shallow pipeline — `HOLD_SLACK_MARGIN=-0.15` (→ −0.3) |
| `repair_timing` loops, WNS pinned deeply negative | logic depth, not bufferable — put that logic in a slower clock domain |
| GRT crash after power recovery | `RECOVER_POWER=0` + patched `global_route.tcl` |

## Escalation order (cheapest first)
1. Looser `PLACE_DENSITY` (free).
2. Bigger escape channel via the placement generator (re-place, no re-harden).
3. Grow the die 5–10% (accept a little area for closure).
4. Bracket several of the above at once (pnr-sweep) if you can't tell which.

## Kill discipline
Long routes are detached (`setsid`/background). If you must kill one, `ps` first and kill by
**explicit PID** — pattern-kills have matched the operator's own shell (hard rule 5).

## Output
A 0-DRC route, or — if genuinely impossible at the current die — an honest report of the
smallest achieved DRC and the specific reason, handed back to the orchestrator.
