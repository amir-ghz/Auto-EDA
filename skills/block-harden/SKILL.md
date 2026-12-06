---
name: block-harden
description: >
  Take one block's RTL through ORFS (synth→floorplan→place→CTS→route→abstract) into
  a reusable LEF+lib+GDS macro, enforcing the layer treaty so the chip PDN can own the top
  metals. Use per block before chip assembly; re-run only when that block's RTL/config changes.
---

# Skill: block-harden

**Goal:** turn one block into a hardened abstract (`<block>.lef`, `<block>_typ.lib`,
`6_final.gds`) that the chip can drop in as a black box — and that respects the **layer treaty**
so it doesn't detonate the chip PDN later.

## Prerequisite
The block passed [`rtl-verify`](../rtl-verify/SKILL.md).

## Procedure

1. **Frozen config.** From [`templates/design/`](../../templates/design/), create
   `orfs_design_<block>/config.mk` + `constraint.sdc`. Set `DESIGN_NAME`, `VERILOG_FILES`,
   `SDC_FILE`, a sensible `DIE_AREA`/`CORE_AREA`, `PLACE_DENSITY`, and any SRAM
   `ADDITIONAL_LEFS/LIBS/GDS` the block instantiates.

2. **Layer treaty (the critical part — Rules 1 & 13).** Restrict the block to obstruct only ≤ metalN
   via a `PRE_GLOBAL_ROUTE_TCL` hook (e.g. [`templates/design/route_layers_m6.tcl`](../../templates/design/route_layers_m6.tcl)).
   **Do NOT rely on floorplan-stage `set_routing_layers` — it does not persist to the route stages.**
   - If the block is sparse (`< 50%` of chip area), `metal7` ceiling works well.
   - **If the block tiles `≥ 50%` of the chip (e.g. a 2D PE array — Rule 13):** cap **both** routing
     and leaf PDN pins at **`metal6`** using [`templates/design/pdn_block_m6.tcl`](../../templates/design/pdn_block_m6.tcl).
     Stock `M1-M4-M7` leaf PDN blocks 4 of the 5 horizontal layers (`metal1, 3, 5, 7`), starving
     top-level horizontal multicast buses (`466 KB -> 2.2 KB` GRT congestion when capped at `metal6`).
   - **Embedded SRAM placement inside the block (Rule 11):** never place an internal SRAM in the
     `[halo, halo + 6 µm]` dead zone from a core edge (leaves a 1–3 row sliver triggering `PDN-0179`).
     Snap `< halo` from the corner or leave `≥ 12 µm` clearance.

3. **Run the block flow** through `generate_abstract`:
   ```bash
   bash templates/flow/run_block.sh  orfs_design_<block>  orfs_work_<block>
   # (wraps: apptainer exec ... make ... synth place cts route generate_abstract)
   ```
   Pass any must-win vars (`MAX_ROUTING_LAYER`, `MIN_CLK_ROUTING_LAYER`) on the **make command
   line** — platform plain-`=` defaults beat design exports (hard rule 2).

4. **VERIFY THE OBS (Gate G1).** Before the chip consumes the abstract, check its OBS layers:
   ```bash
   python scripts/verify_obs_treaty.py \
       orfs_work_<block>/results/<pdk>/<block>/base/<block>.lef  <block>  <maxmetal>
   # -> "<block> OBS metal layers: [...] (max allowed N) -> CLEAN"  (or FAIL: [8,9])
   ```
   A FAIL here means the block will throw `PDN-0006` at the chip three hours into a run. Fix the
   treaty and re-harden. **Never skip this gate.**

5. **Confirm the abstract exit code** (`ABSTRACT_EXIT=0` in the block log) and that the LEF is
   non-empty before proceeding.

## Traps → fixes (see docs/03_HARD_RULES.md)
- `PDN-0179 unable to repair all channels` inside a compact block → embedded SRAM sits in `[halo, halo + 6 µm]` dead zone (Rule 11); snap `< halo` or `≥ 12 µm` from the core edge.
- `MPL-0006 macro does not fit` → `MACRO_PLACE_HALO = 2 2` (tight block, default halo too big).
- `RSZ-0060 max buffer count` at CTS → hold storm on a shallow pipeline → `HOLD_SLACK_MARGIN = -0.15`.
- `repair_timing` grinds, WNS pinned deeply negative → logic depth; give the block a slower
  clock domain (rarely-exercised logic doesn't need the datapath clock).

## Output
A verified, treaty-clean block abstract, ready for [`chip-assemble`](../chip-assemble/SKILL.md).
Blocks are independent — harden them in **parallel** (see docs/04_PARALLELISM.md).
