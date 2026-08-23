# 06 — The figure pipeline: a photoreal die-shot from the real GDS

Reviewers remember the die photo. Auto-EDA produces a photoreal "die-photograph" composite
**from the actual routed GDS** — not an illustration — and it is decoupled from P&R so you can
re-render in minutes without re-routing. It is also *honest*: everything structural is real
geometry; only black-box macro interiors and cosmetic fill are representative, and the caption
says so.

## The pipeline (four scripted steps, ~25–35 min; ~3 min if masks cached)

```
6_final.gds
  │  (1) gds_texture_fix + gds_photoreal  (KLayout -zz -b)
  │      • copy 6_final.gds → 6_final_render.gds
  │      • strip all TEXT records (instance-name strings that clutter a render)
  │      • draw a representative SRAM bitcell-array pattern inside the empty
  │        fakeram black-box cells (they carry no bitcell GDS — standard for macros)
  │      • add fine-pitch woven SRAM texture, density-fill tiles across channels
  │        (with macro keep-outs), and a seal ring   ⚠ all at 10× true µm (rule 7)
  ▼
  │  (2) klayout_layer_masks  (KLayout -z -nc)
  │      • render each layer (active/poly/contact/metal1..metal10) as a
  │        white-on-black high-res mask PNG → reports/layer_masks/   (one session)
  ▼
  │  (3) composite_nv_dark  (python/PIL)
  │      • screen-blend the masks with per-layer color + alpha + gain
  │      • photo optics: orientation-based iridescence, directional specular,
  │        film grain, crushed blacks, bloom → fig_die.png
  │      • palette is a plain hex list — a recolor is a 1-line edit + 3-min re-run
  ▼
  │  (4) label_only  (python/PIL)
  │      • edge-clamped halo labels for the blocks
  ▼
fig_die.png  +  fig_die_labeled.png   (+ optional zoom-hero crops of individual blocks)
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

1. **The 10× GDS-scale quirk (rule 7).** The chip GDS is internally 10× (def2stream units) —
   a 4 mm die is a 40000-"µm" bbox. Every texture/fill/seal-ring coordinate must be at 10×
   true µm or your drawn geometry lands in the wrong place or the wrong size.
2. **Strip TEXT before rendering.** Instance-name strings in the GDS render as noise; erase
   all TEXT records into the `_render` copy first.
3. **fakeram cells are empty.** Black-box SRAM macros have an outline but no interior geometry.
   If you render as-is they read as blank rectangles; draw the representative bitcell texture
   in — and disclose it.
4. **Do the masks in one KLayout session.** Rendering each layer as its own headless KLayout
   invocation is slow and can desync scale; render all masks in a single `-z -nc` session.
5. **Keep the composite decoupled from P&R.** The palette/optics live in a python script that
   reads the masks — never re-run P&R to change a color. Cache the masks; a recolor is 3 min.

## Why photoreal-from-real-GDS matters

Two failure modes it avoids: (a) a hand-drawn block diagram that a reviewer can't tie to an
actual layout ("did they really route this?"), and (b) a raw KLayout screenshot that is
unreadable at figure size. The composite is *legible* (labeled, graded) *and* *grounded* (real
geometry), and the caption keeps it honest. That combination — real, legible, disclosed — is
the whole point.
