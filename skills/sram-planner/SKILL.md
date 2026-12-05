---
name: sram-planner
description: >
  Map logical on-chip memories onto open SRAM macros (fakeram45 / OpenRAM), quantify halo and
  routing-channel area overhead across banking options, consolidate over-banked arrays before
  synthesis, and emit matching Verilog wrappers and binary GDSII stubs.
---

# Skill: sram-planner

**Goal:** pick the right SRAM macro and bank count at Stage 0 Intake — before spending hours
routing an over-banked floorplan bloated by macro halos and mux fanout.

## When to use
- Stage 0 Intake on any design with on-chip SRAM buffers, caches, or scratchpads.
- When chip utilization looks low on paper yet `gen_macro_placement.py` requires a huge die.
- Before `make gds`, when ORFS lacks `.gds` stub files for black-box `fakeram45_*` macros.

## Procedure

1. **Run `scripts/plan_srams.py` on every logical memory store:**
   ```bash
   python3 scripts/plan_srams.py \
       --store scratchpad:256x32:banks=8 \
       --store weight_buf:1024x64:banks=4 \
       --halo-um 8 --gap-um 20 \
       --emit-verilog rtl/sram_macros.v \
       --emit-gds-dir blocks/sram_gds
   ```

2. **Compare `effective_pitched_mm2`, not raw macro area.** Every macro pays
   `2 × MACRO_PLACE_HALO` plus routing channel clearance on all four sides. Eight `256x32`
   banks carry >120% halo/channel tax, whereas consolidating to two `1024x32` macros (if
   bandwidth permits; **Gate** any banking change that alters cycle behavior with the human)
   cuts pitched area nearly in half and removes 6× of global-route mux fanout.

3. **Wire the emitted artifacts into your flow:**
   - `rtl/sram_macros.v` provides exact-pinout (`clk`, `ce_in`, `we_in`, `addr_in`, `wd_in`,
     `w_mask_in`, `rd_out`) behavioral arrays under `` `ifndef SYNTHESIS `` for `iverilog` and
     `(* blackbox *)` stubs for Yosys.
   - `blocks/sram_gds/<macro>.gds` provides spec-compliant binary GDSII PR-boundary stubs for
     `ADDITIONAL_GDS` in `config.mk` (ORFS ships NanGate45 `fakeram45` LEF/lib files without
     companion `.gds` files; `die-figure` later fills their interiors with disclosed bitcell
     textures).

4. **Honesty check (area-audit):** `fakeram45` abstracts model physical closure; when reporting
   area against foundry-compiled baselines, cross-check against OpenRAM where possible and
   label the SRAM tier explicitly (`docs/05_AREA_METHODOLOGY.md`).

## Output
Selected SRAM macro mapping, optional human-approved bank consolidation, behavioral/blackbox
Verilog wrappers, and `ADDITIONAL_GDS`-ready `.gds` stubs.
