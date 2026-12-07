# 02 — The flow: hierarchical block → chip, in full

> **In plain terms:** This is the step-by-step pipeline Auto-EDA follows, from Verilog source to
> the final layout file. Large blocks are laid out one at a time first, then the chip is
> assembled from them, which saves hours on every re-run. Each stage lists what it produces and
> the checkpoint (gate) a human can review.
>
> **Read this if:** you want to know what happens, in what order, when you hand Auto-EDA a
> design, or you need to know which stage an error came from.

![The five Auto-EDA stages from Verilog to a routed GDSII layout, with the approval gates and the agent's fix loop](assets/flow.svg)

Auto-EDA's flow is **hierarchical**. You harden each hard macro/block on its own (take it
through the complete layout flow by itself) into an *abstract* (LEF + timing lib + GDS: the
block's outline-and-pins file, its timing library, and its full layout), then assemble the chip
from those abstracts. This is the single biggest closure and runtime win in the whole
methodology:

- You never re-route a block's internals when you tweak the top floorplan.
- Blocks harden **in parallel**.
- ORFS (OpenROAD-Flow-Scripts) stage-caching skips unchanged blocks entirely.
- Congestion (too many wires competing for the same area) at the top is fought at the top,
  not tangled up with block-internal routing.

```
 RTL (rtl/*.v)
   │  rtl-verify ── iverilog testbenches, bit-exact vs a golden model
   ▼
 BLOCK HARDEN (per block, parallel)
   │  ORFS: synth → floorplan → place → CTS → route → generate_abstract
   │  emits: <block>.lef  <block>_typ.lib  6_final.gds
   │  ⚠ GATE G1: OBS layers ≤ metalN  (layer treaty; verify before the chip consumes it)
   ▼
 CHIP ASSEMBLE
   │  yosys synth of the top (fabric RTL + block black-boxes)
   │  macro-placement generator → packed placement TCL  (asserts every instance; prints required die)
   │  ⚠ GATE G2: placement fits DIE_AREA, all N macros asserted
   │  ORFS: floorplan → PDN → global place → CTS → global route → detailed route
   │  ⚠ GATE G3: 0 DRC  (else congestion-doctor)
   ▼
 GDS MERGE  (patched ORFS `make gds`, RECOVER_POWER=0)
   │  pulls block internals + SRAM GDS into one full-chip 6_final.gds
   ▼
 SIGNOFF + FIGURE
      area-audit → reports + comparison table (baseline-researcher feeds baselines)
      die-figure → photoreal composite + disclosure caption
   ▼
 FREEZE  one-command rebuild + build log; record the final numbers
```

## Stage 0 — Intake

Before any tool runs, the agent reads the RTL (register-transfer level: the Verilog source) and
writes down:

- **the blocks** — which modules become hard macros (anything large, regular, or repeated),
  and which stay as top-level fabric (thin glue: feeders, wrappers, control).
- **the memory hierarchy** — capacity, banking, and which SRAM (on-chip static RAM) tile maps
  to each store. On
  most designs this dominates area, so get it right first.
- **the clocks** — the main datapath clock and any slow, rarely-exercised domains (rule 3).
- **the objective** — minimize area? hit a frequency? Both scope the floorplan.
- **the node** — default 45 nm.

Output: a frozen-config skeleton (one `config.mk` + `constraint.sdc` per block and for the
chip), from the [`templates/`](../templates/). (`constraint.sdc` is the SDC timing-constraints
file: clock period and I/O delays.)

## Stage 1 — RTL verify

Every functional block is proven **bit-exact against a golden model** with iverilog before it
is allowed near synthesis. This matters most for *optimized* variants: if you refold a spatial
datapath into a recirculating one, or pipeline a combinational one, you must prove the new RTL
computes the same function as the reference across a vector suite. A folded/pipelined block
that is 10× smaller is worthless if it is wrong. Skill: [`rtl-verify`](../skills/rtl-verify/SKILL.md).

## Stage 2 — Block harden (lay out each block on its own)

For each block, one ORFS run: `synth → floorplan → place → CTS → route → generate_abstract`
(CTS = clock tree synthesis),
in its own `orfs_design_<block>/` (config) + `orfs_work_<block>/` (build) pair. Emits the LEF,
the `_typ.lib`, and `6_final.gds`.

**The layer treaty (Gate G1).** A block must obstruct only up to some metalN (keep its own
wiring on the lower metal layers); the chip's power grid needs the top metals free to lay its
straps. Enforce it with a `PRE_GLOBAL_ROUTE_TCL`
hook that restricts the block's routing layers — the floorplan-stage `set_routing_layers`
does **not** persist to the route stages, so setting it there silently fails. Then *verify*
the emitted abstract's `OBS` (obstruction) section actually respects the ceiling before the chip consumes
it. A block that sneaks an obstruction onto metal8 will blow up the chip power delivery network
(PDN) three hours later
with `PDN-0006`. Skill: [`block-harden`](../skills/block-harden/SKILL.md).

## Stage 3 — Chip assemble

1. **Top synth (yosys):** the fabric RTL plus the block abstracts as black boxes.
2. **Macro placement:** a generator script reads the synthesized netlist + the block LEFs and
   emits a `macro_placement.tcl` that packs the macros (e.g. memory bank stacks flush to one
   die edge so the freed area becomes a routing escape channel). Critically, the generator
   **asserts every macro instance exists** and **prints the required die size** so you catch a
   too-small die *before* a long run, not during it.
   - odb (OpenROAD database) instance names have escaped brackets — `ROW\[0\].u_row.BANK\[0\].u` — the generator
     handles the escaping (rule: `MPL-0020 couldn't find macro` = unescaped name).
3. **P&R (place and route):** ORFS floorplan → PDN → global place → CTS → global route → detailed route, with
   the bounded-congestion recipe (see [`03_HARD_RULES.md`](03_HARD_RULES.md) and
   [`congestion-doctor`](../skills/congestion-doctor/SKILL.md)).

Skill: [`chip-assemble`](../skills/chip-assemble/SKILL.md).

## Stage 4 — Route & recover (Gate G3)

Global route (GRT) then detailed route (DRT/TritonRoute). If congestion blows up, the
`congestion-doctor` skill owns recovery: match the symptom (`GRT-0118 congestion too high`,
`PDN-0179`, `RSZ-0060` hold storm, …) to the fix table, apply, re-run. If a *knob* is
uncertain rather than a bug (how much escape channel? what place density?), do **not** guess
serially — fire a `pnr-sweep` bracket of variants in parallel and keep the smallest 0-DRC
(zero design-rule-check violations) result.

## Stage 5 — GDS merge

`make gds` in the patched flow (`RECOVER_POWER=0`) streams the full chip, pulling block
internals and SRAM GDS in via `ADDITIONAL_GDS`. Output: one `6_final.gds`.

> **The 10× coordinate quirk:** the streamed chip GDS is internally 10× scale (a def2stream
> units artifact; def2stream is the step that converts the routed DEF design file to GDS) — a 4 mm die has a 40000-"µm" bbox. Anything you draw into it later (figure
> textures) must be drawn at 10× true µm. This trips up everyone once; it's rule-tabled.

## Stage 6 — Signoff + figure

- **area-audit:** parse the OpenROAD/yosys reports (area, WNS/TNS — worst and total negative
  timing slack — power, DRC, wirelength,
  utilization), then build the comparison table against the baselines the
  `baseline-researcher` extracted. Node-normalize; report measured and scaled separately.
- **die-figure:** the GDS→photoreal pipeline ([`06_FIGURES.md`](06_FIGURES.md)) + the
  disclosure caption.

## Stage 7 — Freeze

Write the one-command rebuild (`build_all.sh`-style), the build log, and the record of final
numbers. The design is done when someone else can run one command and get the same GDS.

## The cache rule (how re-runs stay fast)

ORFS skips completed stages per work dir. So:

- change a block's RTL/config → delete **only that block's** `orfs_work_*/{results,logs,objects,reports}`.
- the chip auto-recleans when a block abstract changes.
- unchanged blocks are skipped entirely.

Never blow away the whole tree to "be safe" — you'll pay hours re-hardening blocks that
didn't change.
