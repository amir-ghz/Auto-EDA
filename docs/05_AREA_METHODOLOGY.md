# 05 — Area & measurement methodology (and the honesty doctrine in practice)

> **In plain terms:** Hardware research is judged on how much silicon area, memory, and power a
> design needs compared with published designs. This chapter explains how to report those
> numbers so they hold up: measure at the manufacturing process you actually used, normalize
> before comparing, and keep any converted-to-another-process estimate clearly labeled.
>
> **Read this if:** you are writing up results, building a comparison table, or someone asks
> "can't you make it smaller with a different process?"

Hardware papers are won or lost on the area/memory/power comparison. This doc is the
methodology Auto-EDA bakes in so that comparison is *defensible*, plus the node-scaling
mechanics and the honesty rules applied to numbers.

## The four methodology rules

### 1. Report what you measured, at the node you measured it
The headline is "X mm² @45 nm" — the number that came out of your FreePDK45 signoff (the final
checked layout in the open 45 nm process). Not a
scaled fantasy, not a best-case. If you also want a finer-node figure, it is reported
*separately and labeled analytic* (see node scaling below). This is how academic-signoff
baselines report: the measured number at its own node, with any scaled number called out as
scaled.

### 2. Normalize before you compare
Absolute mm² across designs of different sizes and weight classes is misleading. Pick the unit
your design class compares on — a multiplier, a core, a lane, a channel, a port — and report:

- **area per unit** (mm² / unit) — how expensive is a unit of capability?
- **on-chip memory per unit** (KB / unit) — how memory-heavy is the design point?
- **overhead logic per unit** — the specialization story (what does each unit carry that a
  general-purpose one wouldn't?).

A small embedded part and a datacenter part are not comparable on absolute area; they are
comparable on these normalized ratios.

### 3. If memory dominates your die, say so
Memory-heavy dies commonly run 80–95% SRAM (on-chip static RAM) by area. Where that is the norm for your class, it
is context, not a weakness — and the comparable papers usually say the same about their own
dies. State your SRAM fraction plainly and cite them. Your interesting *logic* story then
stands out precisely because the memory context is honest.

### 4. Two independent builds at the same node landing close together is a strong external check
If your open-tool area lands near that of a published design in your class at the same node
(built independently, with different tools), that agreement is about as strong a sanity check
as an area methodology can offer. Don't chase a *smaller* number than the in-family baseline —
being in-family is the credibility, not a smaller headline.

## The comparison table (template)

Build one row per design, columns:

| design (venue) | class | on-chip memory | chip area (with node) | node / flow | freq | power (+ method) |
|---|---|---|---|---|---|---|

Then a **normalized** block:

| metric | ours | baseline A | baseline B |
|---|---|---|---|
| on-chip memory per unit | … | … | … |
| area per unit @node-equiv | … | … | … |
| overhead logic per unit | … | … | … |

Every cell is either quoted-with-page-reference (from the `baseline-researcher` fan-out,
[`04_PARALLELISM.md`](04_PARALLELISM.md#4-the-research-fan-out-the-highest-leverage-agentic-move)) or explicitly marked derived.

## Node choice

Default **FreePDK45 / NanGate45** (45 nm) process design kit (PDK): apples-to-apples with
academic-signoff baselines, mature OpenROAD support, ships fakeram45 (placeholder SRAM macros). When people ask "can't you make it smaller with a different
open node?", the honest table:

| open PDK | node | area vs 45 nm | denser? | OpenROAD | SRAM | verdict |
|---|---|---|---|---|---|---|
| FreePDK45/NanGate45 | 45 nm | baseline | — | first-class | fakeram45 / OpenRAM | **default** |
| sky130 | 130 nm | ~8× bigger | ✗ | first-class, real fab | OpenRAM (real) | tapeout flex, not area |
| gf180mcu | 180 nm | bigger | ✗ | good | OpenRAM | mature-node real fab |
| **ASAP7** | 7 nm (predictive) | ~5–8× smaller | ✓ | first-class | none native | the only open denser lever |
| FreePDK15 / Nangate15 | 15 nm | ~3× smaller | ✓ | weaker | thin | worse-supported ASAP7 |

**The key insight for "reduce the area more":** if your die is memory-bound, then at a fixed
node its area is essentially set by capacity — logic squeezing buys single-digit percent.
The only *large* area lever is a denser node, and the only open, OpenROAD-supported denser
node is **ASAP7**. But ASAP7 is *predictive* (a research model of a 7 nm process, not a
process any factory runs) and ships no SRAM compiler, so a routed ASAP7
layout reproduces the number you already get by *analytic* scaling — it upgrades your **claim**
from "analytically scaled to 7/16 nm" to "actually routed at a scaled node," without inventing
a smaller number. Use the [`node-port`](../skills/node-port/SKILL.md) skill to do it, and be
honest that the SRAM there is still a black-box estimate.

## Node scaling (analytic)

When you must state a finer-node number, scale analytically and *label it*. The simplest factor
is geometric: area scales with the square of the node ratio, e.g. 45 nm → 28 nm ≈ (45/28)² ≈
2.6× smaller, and 45 nm → 65 nm ≈ (65/45)² ≈ 2.09× larger (the factor used for Eyeriss). Real
processes deviate from this, and SRAM usually shrinks less than logic, so geometric scaling is
optimistic for memory-heavy dies. Use the factor the baselines in your class use, and cite it.
Always: measured number first, scaled number second, factor and source cited.

## Applying the honesty doctrine to numbers

- **SRAM tier:** OpenRAM's open density is conservative vs a foundry compiler. Report both the
  fakeram-closure area and, where you can, the OpenRAM real-SRAM estimate — and say which is
  which.
- **Power:** if power is bottom-up from per-block signoff at default switching activity (not a
  chip-level activity vector), say so. Cross-paper power is indicative, not calibrated —
  analytically modeled baselines are a different method entirely.
- **Frequency:** if your signoff clock is well below the baselines', at a finer commercial node,
  state the gap and the reasons (open library, first pass, datatype cost).
- **Off-chip BW (bandwidth):** if it's a simulator model with no PHY (physical-layer interface
  circuitry) on die, that is the same status as
  most baselines — say it, don't imply a PHY you didn't build.

The rule underneath all of these: **a reviewer must be able to reconstruct exactly what you
measured and how.** That reconstructability is the product.
