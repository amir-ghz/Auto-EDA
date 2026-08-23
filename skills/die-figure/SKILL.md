---
name: die-figure
description: >
  Render a publication-grade, photoreal "die-photograph" from the REAL routed GDS (strip TEXT →
  per-layer masks → screen-blend with photo optics → halo labels), decoupled from P&R, with a
  mandatory disclosure caption. Use at the end of a run to make the paper figure.
---

# Skill: die-figure

**Goal:** a die-shot figure that is *real* (composited from the actual routed GDS), *legible*
(labeled + graded), and *honest* (a caption disclosing every representative structure). Fully
decoupled from P&R — re-render in minutes, never re-route to change a color.

## Procedure (four scripted steps; ~25–35 min, ~3 min if masks cached)

1. **Texture + photoreal prep** (KLayout `-zz -b`):
   - copy `6_final.gds → 6_final_render.gds`,
   - **strip all TEXT records** (instance-name strings render as noise),
   - draw a **representative** SRAM bitcell-array pattern inside the empty fakeram black-box
     cells (they carry no bitcell GDS — standard for macros),
   - add fine woven SRAM texture, density-fill tiles across channels (with macro keep-outs),
     and a seal ring.
   - ⚠ **Draw everything at 10× true µm** — the chip GDS is internally 10× (def2stream quirk;
     a 4 mm die is a 40000-"µm" bbox). This is hard rule 7.

2. **Layer masks** (KLayout `-z -nc`, ONE session): render each layer
   (active/poly/contact/metal1..metal10) as a white-on-black high-res mask PNG →
   `reports/layer_masks/`.

3. **Composite** (python/PIL): screen-blend the masks with a per-layer color+alpha+gain palette,
   then photo optics (orientation iridescence, directional specular, film grain, crushed blacks,
   bloom) → `fig_die.png`. The palette is a plain hex list — a recolor is a 1-line edit + 3-min
   re-run, no KLayout.

4. **Labels** (python/PIL): edge-clamped halo labels for the blocks → `fig_die_labeled.png`.
   Optional zoom-hero crops of individual blocks.

## The mandatory disclosure caption
Every published figure carries (adapt to your design):

> *"Die plot composited from the actual routed GDS. All block internals, routing, power-delivery
> network, and outlines are real routed geometry. SRAM bank interiors use a representative
> bitcell-array pattern (black-box macro abstracts carry no bitcell GDS — standard practice for
> published die plots); density fill and seal ring are representative."*

This is the honesty doctrine applied to figures. It is not optional.

## The five pitfalls (docs/06_FIGURES.md)
1. 10× GDS scale — draw at 10× true µm.
2. Strip TEXT before rendering.
3. fakeram cells are empty — draw + disclose the interior texture.
4. Do all masks in one KLayout session (speed + scale consistency).
5. Keep the composite decoupled from P&R — cache masks; recolor is 3 min.

## Output
`fig_die.png` + `fig_die_labeled.png` (+ optional zoom heroes) and the disclosure caption text.
