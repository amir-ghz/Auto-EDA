---
name: chip-assemble
description: >
  Assemble the full chip from hardened block abstracts: top synth (yosys), packed macro
  placement with per-instance assertions, then ORFS floorplan→PDN→place→CTS→route with the
  bounded-congestion recipe. Use after all blocks pass block-harden's OBS gate.
---

# Skill: chip-assemble

**Goal:** a placed-and-routed full chip from the fabric RTL + block black-boxes, reaching
0 DRC. Owns the floorplan and the top-level route.

## Prerequisites
All blocks passed [`block-harden`](../block-harden/SKILL.md) **and** their OBS treaty check.

## Procedure

1. **Top synth (yosys).** Chip `config.mk` lists the thin fabric RTL (glue, wrappers, top)
   plus the block LEFs/libs as `ADDITIONAL_LEFS/LIBS` and the SRAM LEF/lib. Run the `synth`
   stage to get the top netlist.

2. **Macro placement (assert before you route — Gate G2).** Run the config-driven placement
   generator against the synthesized netlist, with a JSON floorplan spec:
   ```bash
   python scripts/gen_macro_placement.py  <floorplan.json>  <1_2_yosys.v>  <out.tcl> \
          --lef <blockA>=<blockA.lef> --lef <blockB>=<blockB.lef>  --die <W>x<H> \
          --core <x0,y0,x1,y1> --halo <hx,hy> --emit-tapcell-tcl tapcell_chip.tcl
   ```
   The floorplan is **data** (bands of macro-grid regions — see
   [`examples/example_floorplan.json`](../../examples/example_floorplan.json) for a
   worked example spec). The generator automatically:
   - **asserts every region's macro count** from the netlist (catch a rename/count bug now,
     not at route) — verified against a real synthesized netlist,
   - **escapes odb bracket names** (`ROW\[0\].u_row.BANK\[0\].u`; unescaped → `MPL-0020`) and
     handles plain unescaped instance names too,
   - **packs** bands and floats the `anchor:"top"` band **flush to the die top** so the freed
     height becomes one full-width routing escape channel (hard rule 4),
   - **audits boundary slivers, inter-column tapcell channels, and array coverage** (hard rules
     11–13), emitting `tapcell_chip.tcl` (`export TAPCELL_TCL = $(DESIGN_DIR)/tapcell_chip.tcl`)
     so stock `tapcell`'s `2.8 µm` halo never slices inter-column gaps into `PDN-0179` slivers, and
   - **prints the required die and ASSERTS it fits `--die`** (hard rule 8, supporting separate
     `margin_x` / `margin_y`) — a too-small die fails here in seconds, not at detailed route hours later.

   To adapt it to your design: write a floorplan JSON describing your bands/regions (grid
   `layout`s: `index_grid` by generate-loop indices, `linear_grid` by sorted order, `single`).
   The schema is documented in the generator's module docstring.

3. **P&R** through detailed route, with the proven bounded recipe:
   ```bash
   bash templates/flow/run_chip.sh   # floorplan→PDN→place→CTS→GRT→DRT
   # key vars on the make command line (platform overrides win — hard rule 2):
   #   MIN_CLK_ROUTING_LAYER=metal6
   #   GLOBAL_ROUTE_ARGS="-congestion_iterations 8 -allow_congestion -congestion_report_iter_step 2"
   #   DETAILED_ROUTE_ARGS="-droute_end_iter 8"
   #   NUM_CORES=32   (thread the detailed route — hard rule / parallelism)
   #   RECOVER_POWER=0  FLOW_HOME=orfs_flow_patched  (avoid the GRT recover-power trap)
   #   PRE_GLOBAL_ROUTE_TCL=route_layers_chip.tcl  (m2-m3 ~0.30, m4-m10 ~0.10)
   ```

4. **Gate G3: 0 DRC.** If the route doesn't close, hand off to
   [`congestion-doctor`](../congestion-doctor/SKILL.md). If the *floorplan* is uncertain (die
   size, density), don't guess serially — fire a [`pnr-sweep`](../pnr-sweep/SKILL.md) bracket.

5. **GDS merge.** `make gds` (patched flow, `RECOVER_POWER=0`) pulls block internals + SRAM GDS
   into one `6_final.gds` via `ADDITIONAL_GDS`.

## Floorplan doctrine (why "packed + flush-band" works)
Packing the memory stacks flush to one die edge frees a full-width band that becomes a routing
escape channel — this relieves center congestion far better than spreading the macro array
(which *lengthens* fan-out nets and makes congestion worse; hard rule 4). No dead space, and
the escape channel is the congestion release valve.

## Output
A routed, DRC-clean chip database (`6_final.def/.odb/.spef/.v/.gds`), ready for
[`area-audit`](../area-audit/SKILL.md) and [`die-figure`](../die-figure/SKILL.md).
