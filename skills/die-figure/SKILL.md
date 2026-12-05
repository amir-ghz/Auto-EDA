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

## Procedure (`scripts/render_die_shot.py`; ~3 min cold, ~3 sec if masks cached)

Run the standalone renderer directly on `6_final.gds` (never mutates the signoff GDS):

```bash
python3 scripts/render_die_shot.py <path/to/6_final.gds> \
    -o reports/fig_die.png \
    --sif /path/to/orfs.sif \
    --die-um <W>x<H> \
    --palette nv-dark \
    --density-fill --seal-ring \
    --labels labels.json
```

To recolor or tweak labels in ~3 seconds without re-running KLayout, pass `--reuse-masks`
(`--palette nv-dark | gold | blueprint`).

Under the hood, `scripts/render_die_shot.py` executes four steps:

1. **Texture + photoreal prep** (headless KLayout):
   - copies `6_final.gds` into a temporary render layout,
   - **strips all TEXT records** (instance-name strings render as noise),
   - auto-detects empty `fakeram*` / `sram*` black-box cells and draws a **representative**
     woven subarray + decoder + sense-amp + IO texture scaled to each cell's bounding box,
   - optionally adds channel density-fill tiles (respecting macro instance keep-outs) and a
     perimeter seal ring,
   - **auto-detects ORFS `def2stream`'s 10× internal coordinate scale** when `--die-um` is given
     (Hard Rule 7).

2. **Layer masks** (KLayout `-z -nc`, ONE session): renders each layer
   (`active`, `poly`, `contact`, `via1`, `m1`..`m10`) as a white-on-black high-res PNG mask in
   `reports/layer_masks/` + `render_meta.json`.

3. **Optical composite** (NumPy + Pillow): screen-blends the masks with per-layer color, alpha,
   and gain, then applies orientation-dependent diffraction iridescence, directional metallic
   specular, micro film grain, crushed blacks, and highlight bloom → `fig_die.png`.

4. **Labels + caption** (Pillow): draws edge-clamped halo labels (`--labels labels.json`) →
   `fig_die_labeled.png` and emits `fig_die.png.caption.txt` with the mandatory honesty
   disclosure.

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
