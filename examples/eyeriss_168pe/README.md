# Worked Replication: MIT Eyeriss (`12 × 14 = 168` PEs, IEEE JSSC 2017)

Autonomous end-to-end RTL → 0-DRC GDSII replication of **MIT Eyeriss** (*Y.-H. Chen, T. Krishna,
J. S. Emer, and V. Sze, "Eyeriss: An Energy-Efficient Reconfigurable Accelerator for Deep
Convolutional Neural Networks," IEEE JSSC, vol. 52, no. 1, pp. 127–138, Jan. 2017*) on
FreePDK45/NanGate45 using only free tools (`iverilog`, `Yosys`, `OpenROAD`, `KLayout`).

<p align="center">
  <img src="../../docs/assets/eyeriss_168pe_die_labeled.png" width="760" alt="eyeriss_top 168-PE routed 45nm GDS die plot">
</p>

> **Honesty disclosure:** Composited directly from the routed signoff `6_final.gds` (`2,945 × 2,072 µm`) via [`scripts/render_die_shot.py`](../../scripts/render_die_shot.py). All standard-cell placement, `168` hardened `eyeriss_pe` block internals, signal routing, clock tree, power-delivery network, and `195` macro outlines are real routed geometry. Black-box `fakeram45` SRAM interiors, channel density-fill tiles, and the perimeter seal ring use representative textures.

---

## Head-to-Head Comparison vs. Published Silicon (JSSC 2017, Table I)

Per Auto-EDA's Honesty Doctrine ([`docs/05_AREA_METHODOLOGY.md`](../../docs/05_AREA_METHODOLOGY.md)),
measured `45 nm` signoff numbers are reported first and kept strictly separate from geometric
$(65/45)^2 = 2.0864\times$ node normalization.

| Metric | MIT Eyeriss (JSSC 2017) | `eyeriss_168pe` (Measured `@ 45 nm`) | `eyeriss_168pe` (`65 nm`-eq / Normalized) | Delta vs. JSSC |
|---|---|---|---|---|
| **Process / Flow** | TSMC `65 nm` LP 1P9M (Tapeout) | FreePDK45 / NanGate45, ORFS | Analytic $\times (65/45)^2$ | — |
| **Spatial PE Array** | `12 × 14 = 168` Row-Stationary PEs | `12 × 14 = 168` Row-Stationary PEs | `168` PEs (`16-bit` fixed-point) | **Exact (`0%`)** |
| **Global Buffer (GLB)** | `108 KB` (`27` banks) | `108 KB` (`27 × fakeram45_1024x32`) | `27 × 4 KB = 108.0 KB` | **Exact (`0%`)** |
| **Per-PE Local Spad** | `520 B` (`12×16b` ifmap, `224×16b` filt, `24×16b` psum) | `520 B` logical (`fakeram45_256x16` + `12×16b` & `24×16b` RFs) | `520 B` / PE (`85.31 KB` total) | **Exact (`0%`)** |
| **NoC & Off-Chip I/O** | Multicast GIN + LN + GON + `64b` RLC | `12` Y-buses + `168` `(rtag, ctag)` X-switches + LN + `12`-port GON + `64b` RLC | Bit-exact (`2.09×` ReLU RLC ratio) | **Exact** |
| **Core Clock / $f_{\max}$** | `200.0 MHz` (`5.0 ns`) | **`211.6 MHz`** (`WNS = +0.275 ns` at `5.0 ns`) | **`280.0 MHz`** on `+6.7%` area point (`iter 11`) | **`+5.8%`** (`≥ 200 MHz`) |
| **Core Area** | **`12.25 mm²`** (`3.5 × 3.5 mm`) | **`5.861 mm²`** (`2,907 × 2,016 µm` core; `6.102 mm²` die) | **`12.23 mm²`** `@ 65 nm`-eq (`12.73 mm²` die) | **`-0.18%`** |
| **NAND2-eq Logic Gates** | **`1,852k`** (memory excluded) | `2,724k` total stdcells (incl. `168 × 72 B` DFF RFs) | **`1,880k`** pure-logic gates (excl. `72 B`/PE RFs) | **`+1.51%`** |
| **Routing DRC / IR Drop** | Tapeout clean | **`0` DRC violations** (`1.22 mV` VDD / `1.33 mV` VSS drop) | `SIGNOFF_CERTIFICATE.md`: **PASS** | **`0` DRC** |
| **Post-Route Power** | `278 mW` (`1.0 V`) / `236 mW` (`0.82 V`) | `70.4 mW` top `SPEF+VCD` (`3.80 mW`/PE leaf `SPEF+VCD` @ `1.1 V` HP) | `55.95%` MACs hardware zero-skipped | Measured `VCD+SPEF` |

---

## Architecture (`rtl/`)

- [`rtl/eyeriss_pe.v`](rtl/eyeriss_pe.v): Row-Stationary PE with `224 × 16b` filter SRAM (`fakeram45_256x16`), `12 × 16b` sliding-window ifmap RF, `24 × 16b` saturating psum RF, multiplier-free stride-accumulator AGUs, programmable `(row_tag, col_tag)` multicast GIN comparators + 4-entry decoupling FIFOs, deadlock-free post-MAC North→South `LN` accumulation, registered East→West `GON` packet chain (`{col_id, word_idx, psum}`), and zero-skipping MAC gating (`ce_in = 0` and steady multiplier inputs on zero activations).
- [`rtl/eyeriss_glb.v`](rtl/eyeriss_glb.v): `108 KB` Global Buffer (`27 × fakeram45_1024x32`): `2` weight banks (`8 KB`), `13` ifmap banks (`52 KB`), and `12` dedicated row-aligned psum banks (`48 KB`) supporting `12 × 16-bit/cycle` concurrent GON writeback with zero bank contention.
- [`rtl/eyeriss_rlc.v`](rtl/eyeriss_rlc.v): `64-bit` Run-Length Compression ingress decoder and egress encoder (`3 × (5b run, 16b val) + 1b last_flag`, handling `32`-zero runs and tail padding).
- [`rtl/eyeriss_top.v`](rtl/eyeriss_top.v): `12 × 14` PE array, `12` pipelined Y-bus multicast row controllers, autonomous diagonal `(r_f + e_y)` ifmap & filter GIN streamer, multi-bank RLC egress engine, and pipelined chip-wide MAC/zero-skip telemetry counters.

---

## Autonomous Convergence Trajectory & Distilled Rules

The full 13-iteration log — including every intermediate failure and autonomous parameter update —
is preserved in [`ITERATION_LOG.md`](ITERATION_LOG.md). Scaling Auto-EDA to `195` macros (`168`
hardened PEs + `27` GLB SRAMs) surfaced three physical-design rules now codified in
[`docs/03_HARD_RULES.md`](../../docs/03_HARD_RULES.md) (**Rules 11–13**):

1. **`[halo, halo + 6 µm]` boundary sliver dead zone (`PDN-0179`, Rule 11):** Placing `u_filt_spad` `5.6 µm` (`> 4 µm` halo) below the PE core top left a `1.98 µm` 1-row sliver unrepairable by `pdngen`. Snapping `< halo` from the top-left core corner eliminated `PDN-0179` across all compact PE sizes (`517–545 MHz`, `0 DRC`).
2. **`tapcell` ignores `MACRO_PLACE_HALO` (`Rule 12`):** ORFS `2_3_floorplan_tapcell` uses a `~2.8 µm` default halo, cutting `23,205` `5.8 µm`-wide vertical row slivers between the `14` PE columns and triggering `metal7` `PDN-0179`. Adding [`orfs_design_chip/tapcell_chip.tcl`](orfs_design_chip/tapcell_chip.tcl) (`-halo_width_x > gap_x/2 -row_min_width 36.0`) cut row fragments `23,205 → 2,466` and cleared 195-macro PDN in `6.8 s`.
3. **Upper-metal horizontal starvation on large 2D block arrays (`M6` leaf treaty, Rule 13):** Stock `M1-M4-M7` leaf PDN obstructed `metal1, 3, 5, 7` across 75% of the die, leaving only `metal9` (`1` track/GCell) horizontally (`466 KB` GRT congestion). Capping leaf routing and PDN pins at `metal6` ([`orfs_design_pe/pdn_pe_m6.tcl`](orfs_design_pe/pdn_pe_m6.tcl), `OBS <= metal6`) freed `95%` of horizontal `metal7` + `metal8..metal10`, dropping GRT congestion `210×` (`466 KB → 2.2 KB`) and closing both the **`12.23 mm²` (`-0.18%`) bullseye (`211.6 MHz`, `0 DRC`)** and a **`280.0 MHz` (`0 DRC`)** speed point in one parallel 128-core wave.

---

## Reproduce End-to-End

```bash
ORFS_SIF=/path/to/orfs.sif \
IVERILOG_BIN=iverilog VVP_BIN=vvp \
PYTHON_BIN=python3 NUM_CORES=128 \
bash examples/eyeriss_168pe/build_all.sh
```
