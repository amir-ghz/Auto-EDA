# Worked Example: `tiny_systolic_npu` (45 nm Hierarchical RTL → 0-DRC GDS)

> **In plain terms:** A small neural-network accelerator (four compute tiles plus memory) that
> goes from Verilog source to a finished, fully wired chip layout in a few minutes on a Linux
> machine with the ORFS container installed (≈2 min to a routed layout on a large server). Run it
> first: it confirms your tools are installed correctly and shows every file Auto-EDA produces,
> before you spend hours on your own design. GitHub Codespaces can run the RTL simulations (command in
> the [main README](../../README.md#start-here)) but not the layout build.
>
> **Read this if:** you are trying Auto-EDA for the first time. For background on the terms
> below, see [`docs/PRIMER.md`](../../docs/PRIMER.md) and the
> [glossary](../../docs/GLOSSARY.md).

A complete, self-contained multi-macro design (RTL = register-transfer-level Verilog; 0-DRC GDS =
a final layout file with zero design-rule-check violations) that exercises every stage and gate
of Auto-EDA using only free tools (`iverilog`, `Yosys`, `OpenROAD`, `KLayout`). Measured result:
`540 × 720 µm` die, `12` macros, `0` DRC, the `400 MHz` target met with `+1.42 ns` slack
(equivalent to `928.45 MHz`).

## Architecture

- **Leaf block (`rtl/pe_tile.v`):** 4-lane signed INT8 dot-product unit with a local `64 × 32b`
  (`256 B`) weight SRAM (on-chip static RAM, `fakeram45_64x32`), 32-bit saturating accumulator, and configurable
  arithmetic right-shift + ReLU. Hardened hierarchically to `150 × 150 µm` (`pe_tile.lef` +
  `pe_tile_typ.lib` + `6_final.gds`) with routing capped below the top-level PDN (power delivery
  network) metals.
- **Top-level chip (`rtl/tiny_systolic_npu.v`, `540 × 720 µm`):**
  - **Bottom band:** 4 × `fakeram45_256x32` input activation banks (`4 KB`).
  - **Middle band:** 2×2 hardened `pe_tile` systolic array (`16 INT8 MAC/cycle` (multiply-accumulates per cycle), `12.8 GOPS @ 400 MHz`).
  - **Central escape channel:** full-width routing band + crossbar + **100 MHz CSR (control/status register) domain**
    synchronized into the **400 MHz (`2.5 ns`) datapath domain** (Hard Rule 3).
  - **Top band (flush top):** 4 × `fakeram45_256x32` output feature-map banks (`4 KB`).

## One-command build

```bash
ORFS_SIF=/path/to/orfs.sif \
PYTHON_BIN=python3 \
bash examples/tiny_systolic_npu/build_all.sh
```

## Outputs (`examples/tiny_systolic_npu/work/reports/`)

| Artifact | Description |
|---|---|
| `rtl_verify_*.log` | Bit-exact `iverilog` simulation logs (`PASS 64/64`, `PASS 32/32`) |
| `gate_g1_obs.txt` | `verify_obs_treaty.py` check on `pe_tile.lef` |
| `gate_g2_placement.txt` | `gen_macro_placement.py` die-fit assertion (`12` macros) |
| `chip_digest.txt` | Compact `METRICS2.1` + TritonRoute iteration summary (`0 DRC`) |
| `vcd_power.rpt` | Post-route `6_final.spef` + simulation `.vcd` OpenSTA power breakdown |
| `SIGNOFF_CERTIFICATE.md` | Out-of-band gate & SHA-256 provenance audit (`verify_signoff.py`) |
| `table_area.tex` | Ready-to-paste `booktabs` LaTeX signoff comparison table |
| `fig_die.png` / `fig_die_labeled.png` | Die figure rendered from the 14 GDS layers + honesty disclosure caption |

Terms in the table: gate G1 checks the block's obstruction (`OBS`) layers against the layer
treaty; gate G2 checks that all macros fit the die; `METRICS2.1` is the JSON metrics format ORFS
(OpenROAD-Flow-Scripts) writes per stage; SPEF holds extracted wire resistance and capacitance;
VCD is the simulator's record of signal switching; OpenSTA is the static timing analysis (STA)
engine inside OpenROAD.
