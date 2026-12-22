# Worked Replication: MIT Eyeriss (`12 × 14 = 168` PEs, IEEE JSSC 2017)

> **In plain terms:** Eyeriss is a neural-network accelerator chip published by MIT in 2017.
> This example rebuilds it from its paper, written from scratch in Verilog, and carries it
> through to a finished, fully wired chip layout using only free tools, then compares area,
> logic size, clock speed, and power against the published chip. It is the large-scale proof
> that the flow works beyond toy designs.
>
> **Read this if:** you want evidence that Auto-EDA handles a real, paper-scale design, or you
> want a reference for building a large array of repeated blocks. Unfamiliar terms are defined
> in the [glossary](../../docs/GLOSSARY.md).

Agent-driven end-to-end RTL (register-transfer-level Verilog) → 0-DRC GDSII (final layout file with
zero design-rule-check violations) replication of **MIT Eyeriss** (*Y.-H. Chen, T. Krishna,
J. S. Emer, and V. Sze, "Eyeriss: An Energy-Efficient Reconfigurable Accelerator for Deep
Convolutional Neural Networks," IEEE JSSC, vol. 52, no. 1, pp. 127–138, Jan. 2017*,
[DOI: `10.1109/JSSC.2016.2616357`](https://doi.org/10.1109/JSSC.2016.2616357); Row-Stationary
architecture introduced in *ACM/IEEE ISCA 2016*, [DOI: `10.1145/3007787.3001177`](https://doi.org/10.1145/3007787.3001177)) on
FreePDK45/NanGate45 using only free tools (`iverilog`, `Yosys`, `OpenROAD`, `KLayout`).

<p align="center">
  <img src="../../docs/assets/eyeriss_168pe_die_labeled.png" width="760" alt="eyeriss_top 168-PE routed 45nm GDS die plot">
</p>

> **Honesty disclosure:** Composited directly from the routed signoff `6_final.gds` (`2,945 × 2,072 µm`) via [`scripts/render_die_shot.py`](../../scripts/render_die_shot.py). All standard-cell placement, `168` hardened `eyeriss_pe` (processing element, PE) block internals, signal routing, clock tree, power-delivery network, and `195` macro outlines are real routed geometry. Black-box `fakeram45` SRAM (on-chip static RAM) interiors, channel density-fill tiles, and the perimeter seal ring use representative textures.

---

## Head-to-Head Comparison vs. Published Silicon (IEEE JSSC 2017, Table II)

Per Auto-EDA's Honesty Doctrine ([`docs/05_AREA_METHODOLOGY.md`](../../docs/05_AREA_METHODOLOGY.md)),
measured `45 nm` signoff numbers are reported first and kept strictly separate from geometric
$(65/45)^2 = 2.0864\times$ node normalization.

| Metric | MIT Eyeriss (JSSC 2017 Reported) | Auto-EDA (Measured `@ 45 nm`) | `65 nm`-Normalized / High-Freq Point | Delta vs. Published |
|---|---|---|---|---|
| **Process Node** | TSMC `65 nm` LP 1P9M CMOS | FreePDK45 / NanGate45 (`45 nm` 1P10M) | Geometric area factor $(65/45)^2 = 2.0864\times$ | Open `45 nm` PDK |
| **Supply Voltage (`VDD`)** | `1.0 V` nominal (`0.82–1.17 V`) | `1.10 V` (NanGate45 nominal) | — | `+0.10 V` |
| **PE Array Topology** | `12 × 14 = 168` Row-Stationary PEs | **`12 × 14 = 168` Row-Stationary PEs** | `168` hardened leaf macros | **`0.0%` (exact)** |
| **Global Buffer (GLB)** | `108 KB` (`27` SRAM banks) | **`108 KB`** (`27 × fakeram45_1024x32`) | `195` total macros (`168` PE + `27` GLB) | **`0.0%` (exact)** |
| **Per-PE Local Spad** | `520 B` (`224×16b` W + `12×16b` I + `24×16b` P) | **`584 B`** (`256×16b` SRAM + `12×16b` + `24×16b` RF; `520 B` active) | `95.8 KB` physical (`85.3 KB` active) | `+12.3%` (nearest `256×16` cut) |
| **Precision** | `16-bit` fixed-point | **`16-bit` signed fixed-point** (`32b` psum accum) | — | **Exact** |
| **NoC & Sparsity HW** | Hierarchical `GIN`/`GON` + `64b` RLC + zero-gating | **Hierarchical `GIN`/`GON` + `64b` RLC + zero-skipping** | `55.95%` MACs gated, `2.09×` ReLU RLC ratio | **Exact** |
| **Core Area** | **`12.25 mm²`** (`3.50 × 3.50 mm` `@ 65 nm`) | **`5.861 mm²`** (`2.907 × 2.016 mm` `@ 45 nm`) | **`12.23 mm²` (`@ 65 nm`-eq)** | **`-0.18%`** (smallest clean die in a sweep around the published size) |
| **Die Area** | `16.00 mm²` (`4.00 × 4.00 mm`, with I/O pads) | **`6.102 mm²`** (`2.945 × 2.072 mm`, padless block) | `12.73 mm²` (`@ 65 nm`-eq, no pad ring) | Padless core block |
| **Logic Gate Count (NAND2-eq)** | **`1,852k`** all std cells incl. register spads (ISSCC 2016 chip spec); **`1,176k`** logic only (JSSC 2017 Table IV) | **`2,724k`** total std cells (`@ 45 nm`) | `1,880k` with an estimated flop-RF area subtracted | **`+47%`** all cells; **`+60%`** logic only |
| **Core Clock ($f_{\max}$)** | **`200 MHz` nominal** (`100–250 MHz` range) | **`211.62 MHz`** (`WNS = +0.275 ns` @ `200 MHz`) | **`280.0 MHz`** (`+6.7%` area point, `0` DRC) | **`+5.8%` vs. `200 MHz`** (280 MHz point: `+12.0%` vs. `250 MHz` max) |
| **Peak Throughput** | `33.6 GMAC/s` (`67.2 GOPS` @ `200 MHz`) | **`33.6 GMAC/s` @ `200 MHz`** (`35.6 GMAC/s` @ `211.6 MHz`) | **`47.0 GMAC/s`** (`94.1 GOPS` @ `280.0 MHz`) | **`0.0%` @ `200 MHz`** (`+5.8%` @ $f_{\max}$) |
| **Routing DRC & Signoff** | Taped-out silicon (`0` DRC) | **`0` DRC violations**, `0` antenna, `1.22 mV` IR drop | Leaf PE $f_{\max} = 515.2\text{ MHz}$, `0` DRC | **Clean in open-tool checks** (router DRC + antenna; no LVS) |
| **Electrical Rules (DRV)** | Taped-out silicon | **`558`** max-capacitance, **`4`** max-slew violations (`6_report.json`, `finish`) | Not repaired | **Open item**; timing on those nets is extrapolated |
| **Power (`@ 200 MHz`)** | `278 mW` @ `1.0 V` (`236 mW` @ `0.82 V`, AlexNet silicon) | **`70.4 mW`** top `SPEF` + `.lib` (`1.1 V` VCD) | **`3.80 mW` / active PE** full leaf `SPEF` (`6.4%` MAC) | Not comparable: `45 nm` vs. `65 nm` LP; PEs modeled by `.lib` abstracts, which can under-count PE-internal switching |

Reading the table:

- **Process node:** the manufacturing generation (`65 nm`, `45 nm`). `1P9M` / `1P10M` = one
  polysilicon layer and 9 or 10 metal wiring layers; `LP` = low-power process variant; `PDK` =
  process design kit.
- **`65 nm`-normalized:** the measured `45 nm` area multiplied by the geometric factor
  $(65/45)^2$ so it can be compared with the `65 nm` original. It is an analytic conversion,
  not a second layout.
- **GLB** = Global Buffer, the shared on-chip memory; **Spad** = scratchpad; **RF** = register
  file (small flip-flop memory); **NoC** = network-on-chip; **GIN/GON** = global input / output
  network; **RLC** = run-length compression; **MAC** = multiply-accumulate.
- **NAND2-eq:** logic size counted in 2-input NAND gates, a process-independent measure. The
  ISSCC 2016 figure (`1,852k`) includes the register scratchpads; the JSSC 2017 figure (`1,176k`)
  is logic only. An earlier version of this table compared `1,880k` (logic only) with `1,852k`
  (all cells) and reported `+1.51%`.
- **$f_{\max}$ / WNS:** maximum clock frequency, and worst negative slack (how much time the
  slowest path has to spare at the target clock; positive means timing is met). $f_{\max}$ is
  derived from slack at the `5.0 ns` target clock, as 1 / (period − WNS).
- **DRC / antenna / IR drop:** design-rule violations, antenna-rule violations (long wires
  can collect charge during manufacturing and damage transistor gates), and the worst supply-voltage drop across the power
  grid. DRC and antenna counts are from OpenROAD's detailed router on the open FreePDK45 kit,
  which no factory fabricates; a full KLayout DRC deck and LVS are not run.
- **Core area match:** die sizes were swept around the published `12.25 mm²`; `12.23 mm²` is
  the smallest trial that routed with `0` DRC, and the next smaller trial (`−2.2%`) failed on
  congestion ([`ITERATION_LOG.md`](ITERATION_LOG.md), iterations 8–9). It shows the replica fits
  at the published size, not an independent area prediction.
- **SPEF / VCD / `.lib`:** extracted wire resistance and capacitance, simulated switching
  activity, and cell timing/power library, the three inputs to the power estimate.

---

## Architecture (`rtl/`)

- [`rtl/eyeriss_pe.v`](rtl/eyeriss_pe.v): Row-Stationary PE with `224 × 16b` filter SRAM (`fakeram45_256x16`), `12 × 16b` sliding-window ifmap (input feature map) RF, `24 × 16b` saturating psum (partial sum) RF, multiplier-free stride-accumulator AGUs (address-generation units), programmable `(row_tag, col_tag)` multicast GIN comparators + 4-entry decoupling FIFOs, deadlock-free post-MAC North→South `LN` accumulation, registered East→West `GON` packet chain (`{col_id, word_idx, psum}`), and zero-skipping MAC gating (`ce_in = 0` and steady multiplier inputs on zero activations).
- [`rtl/eyeriss_glb.v`](rtl/eyeriss_glb.v): `108 KB` Global Buffer (`27 × fakeram45_1024x32`): `2` weight banks (`8 KB`), `13` ifmap banks (`52 KB`), and `12` dedicated row-aligned psum banks (`48 KB`) supporting `12 × 16-bit/cycle` concurrent GON writeback with zero bank contention.
- [`rtl/eyeriss_rlc.v`](rtl/eyeriss_rlc.v): `64-bit` Run-Length Compression ingress decoder and egress encoder (`3 × (5b run, 16b val) + 1b last_flag`, handling `32`-zero runs and tail padding).
- [`rtl/eyeriss_top.v`](rtl/eyeriss_top.v): `12 × 14` PE array, `12` pipelined Y-bus multicast row controllers, autonomous diagonal `(r_f + e_y)` ifmap & filter GIN streamer, multi-bank RLC egress engine, and pipelined chip-wide MAC/zero-skip telemetry counters.

---

## Convergence History & Distilled Rules

The full 13-iteration log, including every intermediate failure and agent parameter update,
is preserved in [`ITERATION_LOG.md`](ITERATION_LOG.md). Scaling Auto-EDA to `195` macros (`168`
hardened PEs + `27` GLB SRAMs) surfaced three physical-design rules now codified in
[`docs/03_HARD_RULES.md`](../../docs/03_HARD_RULES.md) (**Rules 11–13**):

1. **`[halo, halo + 6 µm]` boundary sliver dead zone (`PDN-0179`, Rule 11):** Placing `u_filt_spad` `5.6 µm` (`> 4 µm` halo) below the PE core top left a `1.98 µm` 1-row sliver unrepairable by `pdngen`. Snapping `< halo` from the top-left core corner eliminated `PDN-0179` across all compact PE sizes (`517–545 MHz`, `0 DRC`).
2. **`tapcell` ignores `MACRO_PLACE_HALO` (`Rule 12`):** ORFS `2_3_floorplan_tapcell` uses a `~2.8 µm` default halo, cutting `23,205` `5.8 µm`-wide vertical row slivers between the `14` PE columns and triggering `metal7` `PDN-0179`. Adding [`orfs_design_chip/tapcell_chip.tcl`](orfs_design_chip/tapcell_chip.tcl) (`-halo_width_x > gap_x/2 -row_min_width 36.0`) cut row fragments `23,205 → 2,466` and cleared 195-macro PDN in `6.8 s`.
3. **Upper-metal horizontal starvation on large 2D block arrays (`M6` leaf treaty, Rule 13):** Stock `M1-M4-M7` leaf PDN (power delivery network) obstructed `metal1, 3, 5, 7` across 75% of the die, leaving only `metal9` (`1` track/GCell, the global router's grid tile) horizontally (`466 KB` global-route (GRT) congestion). Capping leaf routing and PDN pins at `metal6` ([`orfs_design_pe/pdn_pe_m6.tcl`](orfs_design_pe/pdn_pe_m6.tcl), `OBS <= metal6`, i.e. the block's obstructions stay at or below metal6) freed `95%` of horizontal `metal7` + `metal8..metal10`, dropping GRT congestion `210×` (`466 KB → 2.2 KB`) and closing both the **area-matched signoff point (`5.861 mm²` `@ 45 nm` / `12.23 mm²` `@ 65 nm`-eq, `211.6 MHz`, `0 DRC`)** and a **high-frequency point (`280.0 MHz`, `+6.7%` area, `0 DRC`)** in one parallel 128-core bracket.

---

## Reproduce End-to-End

```bash
ORFS_SIF=/path/to/orfs.sif \
IVERILOG_BIN=iverilog VVP_BIN=vvp \
PYTHON_BIN=python3 NUM_CORES=128 \
bash examples/eyeriss_168pe/build_all.sh
```

---

## References

1. Y.-H. Chen, T. Krishna, J. S. Emer, and V. Sze, *"Eyeriss: An Energy-Efficient Reconfigurable Accelerator for Deep Convolutional Neural Networks,"* **IEEE Journal of Solid-State Circuits (JSSC)**, vol. 52, no. 1, pp. 127–138, Jan. 2017. DOI: [`10.1109/JSSC.2016.2616357`](https://doi.org/10.1109/JSSC.2016.2616357)
2. Y.-H. Chen, J. Emer, and V. Sze, *"Eyeriss: A Spatial Architecture for Energy-Efficient Dataflow for Convolutional Neural Networks,"* in **Proc. ACM/IEEE 43rd Annual International Symposium on Computer Architecture (ISCA)**, Jun. 2016, pp. 367–379. DOI: [`10.1145/3007787.3001177`](https://doi.org/10.1145/3007787.3001177)
