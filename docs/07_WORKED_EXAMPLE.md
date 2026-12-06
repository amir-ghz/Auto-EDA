# 07 — Worked example: how an operator and agent close a chip end-to-end

The earlier chapters describe the toolchain, the five stages, and the thirteen rules in isolation.
This chapter shows **how you actually work with Auto-EDA in practice** — first on the 2.5-minute
starter accelerator ([`examples/tiny_systolic_npu/`](../examples/tiny_systolic_npu/)), and then on
a full literature-scale architecture replication: taking **MIT Eyeriss** (*Chen, Krishna, Emer,
Sze — IEEE JSSC, Jan. 2017*, [`10.1109/JSSC.2016.2616357`](https://doi.org/10.1109/JSSC.2016.2616357);
*ISCA 2016*, [`10.1145/3007787.3001177`](https://doi.org/10.1145/3007787.3001177), `12 × 14 = 168`
Row-Stationary PEs + `108 KB` Global Buffer = `195` macros) from scratch RTL to a **0-DRC routed
45 nm GDSII layout** matching the published core area within **`-0.18%`** (`12.23 mm²` `@ 65 nm`-eq
vs. `12.25 mm²`) and logic gate count within **`+1.51%`** (`1,880k` vs. `1,852k`).

---

## Part 1: The 3-minute sanity run (`tiny_systolic_npu`)

Before touching your own RTL, run the starter design once so you know your container, `iverilog`,
and `KLayout` stack are wired properly and you have seen every artifact Auto-EDA produces:

```bash
# 1. Verify container + simulators and extract the patched ORFS Makefile tree
bash scripts/bootstrap_toolchain.sh --check --sif /path/to/orfs.sif

# 2. Run RTL verification -> pe_tile block hardening -> 12-macro chip P&R -> signoff -> die shot
ORFS_SIF=/path/to/orfs.sif bash examples/tiny_systolic_npu/build_all.sh
```

In ~2.5 minutes on a desktop or workstation, `build_all.sh` walks all five gates (`G1`–`G5`):

1. **Bit-exact simulation (`rtl-verify`):** `iverilog` verifies `pe_tile` and the `2 × 2` systolic
   top against an integer golden check and writes `tiny_systolic_npu.vcd`.
2. **Leaf hardening (`block-harden` + Gate G1):** ORFS hardens `pe_tile` (`115 × 115 µm`, `0 DRC`)
   into `pe_tile.lef` + `pe_tile_typ.lib` + `6_final.gds`; `verify_obs_treaty.py` confirms
   `OBS <= metal7` (safe here because the `4` sparse `pe_tile` macros cover `< 30%` of the die).
3. **Top-level assembly (`chip-assemble` + Gate G2):** `gen_macro_placement.py` places `4` `pe_tile`
   blocks + `8` `fakeram45_256x32` SRAM macros inside `540 × 720 µm` and asserts die fit before
   floorplanning starts.
4. **Routing & signoff (`area-audit` + Gate G3–G4):** TritonRoute closes to **`0` DRC** at
   **`928.5 MHz`**; `verify_signoff.py` verifies timestamps, `.sdc` integrity, macro preservation,
   and emits `SIGNOFF_CERTIFICATE.md` (`PASS`); `vcd_power.py` computes post-route `VCD + SPEF`
   power.
5. **Photoreal die shot (`die-figure` + Gate G5):** `render_die_shot.py` composites the 14 GDS
   masks into `fig_die_labeled.png` plus `fig_die_labeled.png.caption.txt`.

---

## Part 2: Closing a 195-macro JSSC accelerator (`eyeriss_168pe`)

Scaling from `12` macros to `195` macros (`168` hardened PEs tiling ~75% of the die + `27` SRAM
banks + hierarchical multicast networks) exposes physical interactions that never appear on small
designs. Here is the exact workflow used in [`examples/eyeriss_168pe/`](../examples/eyeriss_168pe/)
and how Auto-EDA's skills, deterministic scripts, and self-improvement loop handled each stage.

### Step 0 — Structured baseline intake (`baseline-researcher`)

Before writing a line of Verilog, lock the published specification into a machine-readable file
([`eyeriss_jssc2017_baseline.json`](../examples/eyeriss_168pe/eyeriss_jssc2017_baseline.json)) so
every downstream audit compares against verbatim numbers rather than memory:

- **Spatial array:** `12 × 14 = 168` Row-Stationary PEs, `16-bit` fixed-point, `200.0 MHz` (`5.0 ns`)
- **Memory hierarchy:** `108 KB` Global Buffer (`27 × 4 KB` banks) + `520 B` local storage per PE
  (`224 × 16b` filter spad, `12 × 16b` ifmap RF, `24 × 16b` psum RF)
- **Dataflow & compression:** `(row_tag, col_tag)` multicast `GIN`/`GON` NoC, vertical `LN` psum
  chain, `64-bit` Run-Length Compression (RLC) codec, zero-ifmap MAC operand gating
- **Published 65 nm silicon (Table II):** `3.5 × 3.5 mm = 12.25 mm²` core (`16.0 mm²` die with
  pads), `1,852k` NAND2-eq logic gates (excluding SRAM and custom RFs), `278 mW` @ `1.0 V`

### Step 1 — Memory mapping & bit-exact RTL (`sram-planner` + `rtl-verify`)

1. **SRAM macro selection (`scripts/plan_srams.py`):**
   - `108 KB` GLB maps cleanly to **`27 × fakeram45_1024x32`** (`2` weight + `13` ifmap + `12`
     dedicated row-aligned psum banks so all `12` PE rows write back concurrently with zero bank
     contention).
   - Per-PE `224 × 16b` filter scratchpad maps to **`1 × fakeram45_256x16`** per PE (nearest open
     cut, `+64 B`/PE physical capacity; `224` words active), while the small `12 × 16b` ifmap
     sliding window and `24 × 16b` saturating psum store synthesize as clock-gated flip-flop RFs.
2. **Physical-aware RTL choices (`rtl/eyeriss_pe.v`):**
   - **Multiplier-free AGU:** replacing combinational `cur_ic * cfg_filt_s * cfg_och_m` address
     multiplies with stride-accumulator registers cut PE standard-cell area by ~17% and lifted
     leaf `eyeriss_pe` post-route $f_{\max}$ above **`515 MHz`**.
   - **Deadlock-free post-MAC `LN` accumulation:** accumulating North `LN` partial sums *after*
     local `ST_CONV_MAC` (`ST_ACCUM_LN`) instead of stalling prior to `ST_PRIME_WIN` breaks the
     cyclic `GIN -> Row 0 -> LN -> Row 1 -> GIN` dependency on 4-deep input FIFOs.
3. **Bit-exact regression (`sim/tb_eyeriss_pe.v`, `sim/tb_eyeriss_conv2d.v`):**
   ```bash
   iverilog -g2012 -Wall -o work/tb_conv rtl/eyeriss_*.v sim/tb_eyeriss_conv2d.v
   vvp work/tb_conv
   # PASS: 168-PE Eyeriss Conv2D+ReLU+RLC bit-exact (896/896 outputs,
   #       macs=7104, zero_skipped_macs=9024 [55.95%], rlc_out_ratio=2.09x)
   ```

### Step 2 — Hardening `eyeriss_pe` & discovering Hard Rule 11 (`block-harden`)

Attempting to pack `eyeriss_pe` into a tight `163.4 × 156.8 µm` footprint initially failed in
`2_4_floorplan_pdn` with `[ERROR PDN-0179] Unable to repair all channels` — and relaxing the PE
die three times (`167 µm`, `171 µm`, `174 µm`) kept failing at the top edge until the sliver was
inspected spatially (`drc_spatial_digest.py`):

- **Root cause (now Hard Rule 11):** `u_filt_spad` was placed `5.6 µm` below the upper core edge
  — just outside `MACRO_PLACE_HALO = 4 4`. That left a **`1.98 µm` 1-row standard-cell sliver**
  that `tapcell` preserved, too narrow for `pdngen` to drop a legal `VDD` + `VSS` `metal4` repair
  pair.
- **Fix:** Snap `u_filt_spad` flush inside the halo (`offset < 4 µm` from the core corner), cutting
  zero orphan rows. `eyeriss_pe` immediately closed **`0` DRC at `515.2 MHz`** even down to
  `155.8 × 151.2 µm` (`75.3%` utilization). `gen_macro_placement.py --core ... --halo ...` now
  audits this `[halo, halo + 6 µm]` dead zone before P&R starts.

### Step 3 — 195-macro assembly & discovering Hard Rule 12 (`chip-assemble`)

With `168` `eyeriss_pe` abstracts + `27` GLB banks placed on the top-level die, stage
`2_4_floorplan_pdn` hit `PDN-0179` on `metal7` inside a `5.80 µm` vertical channel between PE
columns (`x = 2180.34..2186.14`):

- **Root cause (now Hard Rule 12):** `MACRO_PLACE_HALO` in `config.mk` only configures automatic
  macro placement; ORFS stage `2_3_floorplan_tapcell` runs `tapcell` with a hardcoded `~2.8 µm`
  halo, slicing the `11.4 µm` inter-column gaps across all `14` PE columns into **`23,205` tiny
  row fragments** (`5.8 µm` wide).
- **Fix:** Override `TAPCELL_TCL` (`gen_macro_placement.py --emit-tapcell-tcl tapcell_chip.tcl`,
  setting `-halo_width_x 6.50 -row_min_width 36.0`). Row fragments dropped **`23,205 -> 2,466`**,
  and 195-macro PDN finished cleanly in **`6.8 s`**.

### Step 4 — Horizontal layer starvation & 128-core bracket closure (`congestion-doctor` + `pnr-sweep`)

Global placement (`150 s`) and CTS (`19 s`, **`0` setup/hold violations at `200 MHz`**) passed on
the first PDN-clean run, but `5_1_grt` reported `1,700` horizontal GCell overflows (`capacity:1
usage:2`, `466 KB` `congestion.rpt`) across the PE array:

- **Root cause (now Hard Rule 13):** On NanGate45 (odd metals horizontal, even vertical), stock
  `M1-M4-M7` leaf PDN emits power pins on `metal7`. `write_abstract_lef -bloat_occupied_layers`
  therefore obstructed `metal1, 3, 5, 7` — **4 of the 5 horizontal layers in the 10-metal stack** —
  across 75% of the chip, leaving only coarse `metal9` (`1.6 µm` pitch = `1` track/GCell) for all
  `12` horizontal `GIN`/`GON` multicast buses.
- **Fix:** Switch leaf `eyeriss_pe` to [`templates/design/pdn_block_m6.tcl`](../templates/design/pdn_block_m6.tcl)
  and [`templates/design/route_layers_m6.tcl`](../templates/design/route_layers_m6.tcl), keeping
  leaf `OBS <= metal6` (`verify_obs_treaty.py ... 6 --array-coverage 0.65`). Horizontal `metal7`
  stayed 95% open over all `168` PEs, dropping global-route congestion **`210×` (`466 KB -> 2.2 KB`)**.
- **Parallel bracket across 128 cores (`run_convergence_loop.py`):** Instead of tuning die pitch
  serially, 4 concurrent `32`-thread ORFS workers bracketed the `12.25 mm²` (`65 nm`-eq) target in
  one wave, closing both:
  - **Area-matched signoff:** `2,945 × 2,072 µm` die (`5.861 mm²` core `@ 45 nm` = **`12.23 mm²`
    `@ 65 nm`-eq, `-0.18%` vs. JSSC 2017**), **`211.62 MHz`**, **`0` DRC**, `1.22 mV` IR drop.
  - **High-frequency Pareto point:** `3,040 × 2,142 µm` die (`+6.7%` area), **`280.0 MHz`**, **`0` DRC**.

### Step 5 — Out-of-band signoff, VCD+SPEF power, & die figure (`area-audit` + `die-figure`)

```bash
# 1. Independent signoff verification (timestamps, SDC=5.0ns, 195 macros, OBS<=m6, 0 DRC)
python3 scripts/verify_signoff.py examples/eyeriss_168pe/work/best_chip \
    --design eyeriss_top --max-clock-ns 5.0 --min-macros 195 \
    --obs-check eyeriss_pe=examples/eyeriss_168pe/work/best_pe/results/nangate45/eyeriss_pe/base/eyeriss_pe.lef:6 \
    --cert-out examples/eyeriss_168pe/SIGNOFF_CERTIFICATE.md

# 2. Workload-driven post-route power (top SPEF + leaf SPEF reported side-by-side)
python3 scripts/vcd_power.py examples/eyeriss_168pe/work/best_chip \
    --vcd examples/eyeriss_168pe/work/eyeriss_conv2d.vcd --scope tb_eyeriss_conv2d/u_dut

# 3. Photorealistic 14-mask GDSII die figure + mandatory disclosure caption
python3 scripts/render_die_shot.py \
    examples/eyeriss_168pe/work/best_chip/results/nangate45/eyeriss_top/base/6_final.gds \
    -o docs/assets/eyeriss_168pe_die_labeled.png --sif /path/to/orfs.sif \
    --palette nv-dark --density-fill --seal-ring \
    --labels examples/eyeriss_168pe/orfs_design_chip/labels.json
```

---

## Part 3: Starting your own chip with an AI agent

Drop Auto-EDA into your workspace (or load `.claude-plugin/plugin.json` / `AGENTS.md` /
`scripts/auto_eda_mcp.py`) and give your coding agent a bounded, gate-explicit prompt:

```text
Read AGENTS.md, docs/00_PHILOSOPHY.md, and docs/03_HARD_RULES.md.
Target: FreePDK45/NanGate45 at <CLOCK_MHZ> MHz (<PERIOD_NS> ns), minimizing core area at 0 DRC.

1. Run sram-planner on the logical memories in rtl/ and propose the macro mapping (pause for approval).
2. Run rtl-verify to build/run bit-exact iverilog testbenches and dump a workload VCD.
3. Harden <LEAF_BLOCK> via block-harden (use templates/design/pdn_block_m6.tcl if the array covers >=50%
   of the die) and pass Gate G1 (verify_obs_treaty.py).
4. Assemble <TOP_MODULE> via chip-assemble using gen_macro_placement.py --emit-tapcell-tcl (Gate G2).
5. Close to 0 DRC using parallel brackets (bracket_runner.py) across <NUM_CORES> cores if floorplan
   density/pitch is uncertain; diagnose any GRT/DRT hotspot with drc_spatial_digest.py.
6. Run verify_signoff.py, vcd_power.py, area_report.py --emit-latex, and render_die_shot.py.
```

The human owns the architecture and signs off at the gates; the agent absorbs the logs, the
floorplan geometry checks, the parallel brackets, and the signoff bookkeeping.
