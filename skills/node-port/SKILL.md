---
name: node-port
description: >
  Migrate a hardened design to another open PDK (e.g. ASAP7 7nm for a real routed advanced-node
  layout, or sky130 130nm for a real-fab tapeout) — re-harden every block, swap SRAM abstracts,
  re-tune the floorplan — with honest caveats about predictive nodes. Use to strengthen an area
  claim beyond analytic scaling.
---

# Skill: node-port

**Goal:** produce a routed layout at a *different* open node, and know exactly what claim it
does and does not support. The most common use: convert an analytic "≈X mm² @7/16 nm" scaling
into an *actually routed* advanced-node layout (a strictly stronger claim), via ASAP7.

## Choose the target (docs/05_AREA_METHODOLOGY.md#node-choice)
| target | node | why | caveat |
|---|---|---|---|
| **ASAP7** | 7 nm (predictive) | the only open, OpenROAD-supported *denser* node | predictive PDK; ships NO SRAM compiler — SRAM stays a black-box estimate |
| sky130 | 130 nm | **real fab** — an actual tapeout flex | ~8× bigger than 45 nm; not an area win |
| gf180mcu | 180 nm | mature real-fab node | bigger still |

## Procedure

1. **Swap the platform.** New `PLATFORM` in every `config.mk`; point at the target PDK's LEF/lib
   and its standard-cell + routing stack. Metal count differs → re-derive the **layer treaty**
   (which metals the chip PDN owns) for the new stack.

2. **Get SRAM abstracts for the target.** 45 nm used fakeram45; the target needs equivalents:
   - ASAP7: a fakeram7-style generator (no native compiler) — SRAM is an estimate; disclose it.
   - sky130/gf180: OpenRAM supports these with *real* bitcells — better SRAM honesty.

3. **Re-verify RTL** (unchanged function, but re-run [`rtl-verify`](../rtl-verify/SKILL.md) if
   you touched anything for the port).

4. **Re-harden every block** ([`block-harden`](../block-harden/SKILL.md)) at the new node — the
   abstracts are node-specific. Re-check the OBS treaty for the new metal stack.

5. **Re-tune the floorplan + re-assemble** ([`chip-assemble`](../chip-assemble/SKILL.md)). Track
   pitch, density, and channel width — they change with the node. Expect a fresh
   [`pnr-sweep`](../pnr-sweep/SKILL.md) bracket to find the new floorplan.

6. **Re-audit + re-figure** ([`area-audit`](../area-audit/SKILL.md),
   [`die-figure`](../die-figure/SKILL.md)).

## The honest claim it buys (and doesn't)
- **Does:** upgrade "analytically scaled to 7 nm" → "actually placed-and-routed at 7 nm" — a
  real reviewer-defense improvement over pure scaling.
- **Does NOT:** give you a *smaller* number than your existing analytic scale (it reproduces it),
  and on ASAP7 the SRAM is still a black-box estimate on a *predictive* PDK — not silicon.
  State both plainly (honesty doctrine).

## Cost
A full re-harden of every block + new SRAM abstracts + a fresh floorplan sweep + a new figure.
Do it when a reviewer would value "routed at an advanced node" over "analytically scaled";
otherwise the 45 nm result (apples-to-apples with academic baselines) is often the better story.

## Output
A routed layout at the new node + updated comparison table + figure, with the predictive-node
and SRAM-estimate caveats disclosed.
