# 06 — The figure pipeline: a photoreal die-shot from the real GDS

> **In plain terms:** A die shot is a picture of the finished chip layout. This chapter explains
> how Auto-EDA renders one directly from the real final layout file, in minutes and without
> re-running the layout flow, and why every figure carries a caption stating exactly which parts
> of the picture are filled in for appearance rather than real geometry.
>
> **Read this if:** you need a chip figure for a paper or talk, or you want to know how to read
> the images in this repo (see also the die-shot section of [`PRIMER.md`](PRIMER.md)).

Auto-EDA produces a photo-style die composite
**from the actual routed GDS** (the final GDSII layout file) — not an illustration — and it is
decoupled from P&R (place and route) so you can
re-render in minutes without re-routing. It is also *honest*: everything structural is real
geometry; only black-box macro interiors and cosmetic fill are representative, and the caption
says so.

## The pipeline (`scripts/render_die_shot.py`)

All four stages ship in [`scripts/render_die_shot.py`](../scripts/render_die_shot.py) (~3 min
cold on a full chip, ~3 sec to recolor or relabel with `--reuse-masks`):

```bash
python3 scripts/render_die_shot.py 6_final.gds -o reports/fig_die.png \
    --sif /path/to/orfs.sif --die-um <W>x<H> \
    --palette nv-dark --density-fill --seal-ring --labels labels.json
```

```
6_final.gds
  │  (1) GDS prep (headless KLayout)
  │      • copy 6_final.gds → temporary render layout (signoff GDS untouched)
  │      • strip all TEXT records (instance-name strings that clutter a render)
  │      • draw a representative woven SRAM bitcell-array pattern inside empty
  │        fakeram/sram black-box cells (auto-sized from bbox or NanGate45 LEF table)
  │      • optional channel density-fill tiles (with instance keep-outs) + seal ring
  │        ⚠ auto-detects ORFS def2stream's 10× internal scale (rule 7)
  ▼
  │  (2) Layer masks (KLayout -z -nc, single session)
  │      • render each layer (active/poly/contact/via1/m1..m10) as a
  │        white-on-black high-res mask PNG → reports/layer_masks/
  ▼
  │  (3) Optical composite (NumPy + Pillow)
  │      • screen-blend masks with per-layer color + alpha + gain (`nv-dark`, `gold`, `blueprint`)
  │      • photo optics: orientation-based iridescence, directional specular,
  │        film grain, crushed blacks, bloom → fig_die.png
  ▼
  │  (4) Edge-clamped halo labels + caption
  │      • optional JSON block callouts → fig_die_labeled.png
  │      • mandatory disclosure caption → fig_die.png.caption.txt
```

## The disclosure caption (mandatory)

Every published figure carries a caption of this form:

> *"Die plot composited from the actual routed GDS. All block internals, routing,
> power-delivery network, and outlines are the real routed geometry. SRAM bank interiors use
> a representative bitcell-array pattern (black-box macro abstracts carry no bitcell GDS —
> standard practice for published die plots); density fill and seal ring are representative. No structure is fabricated to misrepresent the layout."*

This is the honesty doctrine ([`00_PHILOSOPHY.md`](00_PHILOSOPHY.md)) applied to figures. It
costs nothing and it is the difference between a figure a reviewer trusts and one they don't.

## The five rendering pitfalls (do not rediscover)

1. **The 10× GDS-scale quirk (rule 7).** The chip GDS is internally 10× (def2stream units;
   def2stream is the DEF-to-GDS conversion step) —
   a 4 mm die is a 40000-"µm" bbox. Every texture/fill/seal-ring coordinate must be at 10×
   true µm or your drawn geometry lands in the wrong place or the wrong size.
2. **Strip TEXT before rendering.** Instance-name strings in the GDS render as noise; erase
   all TEXT records into the `_render` copy first.
3. **fakeram cells are empty.** Black-box SRAM (on-chip static RAM) macros have an outline but no interior geometry.
   If you render as-is they read as blank rectangles; draw the representative bitcell texture
   in — and disclose it.
4. **Do the masks in one KLayout session.** Rendering each layer as its own headless KLayout
   invocation is slow and can desync scale; render all masks in a single `-z -nc` session.
5. **Keep the composite decoupled from P&R.** The palette/optics live in a python script that
   reads the masks — never re-run P&R to change a color. Cache the masks; a recolor with
   `--reuse-masks` takes seconds.

## Why photoreal-from-real-GDS matters

Two failure modes it avoids: (a) a hand-drawn block diagram that a reviewer can't tie to an
actual layout ("did they really route this?"), and (b) a raw KLayout screenshot that is
unreadable at figure size. The composite is *legible* (labeled, graded) *and* *grounded* (real
geometry), and the caption keeps it honest. That combination — real, legible, disclosed — is
the whole point.
