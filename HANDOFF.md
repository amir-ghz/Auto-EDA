# Auto-EDA — Next-Stage Growth & Engineering Handoff

Ordered execution queue for taking Auto-EDA from v0.2 (`d1f8f2f`) through public visibility,
ecosystem adoption, and multi-node benchmark coverage. Execute these **one milestone at a time**,
verifying every artifact locally before advancing.

> **Git push rule:** Commit each verified milestone locally on `main`. Do **not** `git push`
> until explicitly instructed by Amir.

---

## Pre-Queue Milestone (COMPLETED): Agentic Replication of MIT Eyeriss (IEEE JSSC 2017)

Completed under [`examples/eyeriss_168pe/`](examples/eyeriss_168pe/) (`ITERATION_LOG.md`, `SIGNOFF_CERTIFICATE.md: PASS`):
- **Bit-exact RTL (`iverilog -Wall`):** `896/896` Conv2D+ReLU+RLC outputs matched across all `168` PEs (`55.95%` hardware zero-skipping, `2.09×` output RLC compression).
- **Converged Signoff:** **`0` DRC**, **`211.62 MHz`** (`WNS = +0.275 ns` at `5.0 ns`; **`280.0 MHz`** on `+6.7%` area Pareto point), **`5.861 mm²` `@ 45 nm` / `12.23 mm²` `@ 65 nm`-eq core area** (`-0.18%` vs. `12.25 mm²` published), **`1,880k` pure-logic NAND2 gates** (`+60%` vs. JSSC logic-only `1,176k`; total `2,724k` = `+47%` vs. ISSCC `1,852k`); `558` max-cap / `4` max-slew DRVs open, `1.22 mV` VDD IR drop.
- **Distilled Rules:** Added Hard Rules 11–13 to [`docs/03_HARD_RULES.md`](docs/03_HARD_RULES.md). Ready to proceed sequentially through Milestones 1–5 below.

- **Target published specification (TSMC 65 nm LP, 1P9M):**
  - `12 × 14 = 168` Row-Stationary Processing Elements (`16-bit` fixed-point, `200 MHz`, `33.6 GMAC/s`)
  - Per-PE local scratchpads (`520 B` total/PE): `12 × 16b` ifmap RF (`24 B`), `224 × 16b` filter
    weight SRAM (`448 B`), `24 × 16b` psum RF (`48 B`), plus zero-skipping MAC data gating and I/O FIFOs
  - `108 KB` Global Buffer (`27 × 4 KB` banks: `25` ifmap/psum + `2` weight) + `64-bit` Run-Length
    Compression (RLC) codec + hierarchical `(row_tag, col_tag)` multicast GIN/GON NoC
  - Published silicon metrics: `1,852k` NAND2-equivalent gates (ISSCC 2016, all cells; JSSC 2017 Table IV: `1,176k` logic only), `3.5 × 3.5 mm` (`12.25 mm²`) core
    area (`4.0 × 4.0 mm` die with pads), `278 mW` @ `1.0 V, 200 MHz` (`236 mW` @ `0.82 V`)
- **Acceptance bar on FreePDK45/NanGate45 (`0.798 µm²` per `NAND2_X1`):**
  1. Bit-exact `iverilog` verification on multi-channel 2D convolution (`Conv2D`) exercising RLC
     decompression/compression, multicast `(row_id, col_id)` NoC delivery, Row-Stationary reuse,
     and zero-ifmap MAC gating.
  2. Iterative hierarchical closure (`eyeriss_pe` hardened abstract + `195`-macro top-level chip)
     reaching **0 DRC** and **`≥ 200 MHz` (`WNS ≥ 0` at `5.0 ns`)**.
  3. Total hierarchical NAND2-equivalent gate count (`168 × PE stdcells + top stdcells`) and
     $(65/45)^2$-scaled core area reconciled honestly against JSSC 2017 (`1,176k` logic-only gates, `12.25 mm²`
     @ 65 nm), with `SIGNOFF_CERTIFICATE.md` (`PASS`), `VCD+SPEF` Conv2D power, `table_eyeriss.tex`,
     and `fig_eyeriss_die_labeled.png`.
  4. Every new physical/tool failure discovered during the convergence loop distilled into
     `docs/03_HARD_RULES.md` and `examples/eyeriss_168pe/ITERATION_LOG.md`.

---

## Milestone 1 (COMPLETED): Zero-Install Interactive 14-Layer Browser Die Explorer (GitHub Pages)

- **Status:** Shipped in [`scripts/export_web_viewer.py`](scripts/export_web_viewer.py) + [`scripts/build_docs_site.py`](scripts/build_docs_site.py), with pre-packed 14-layer KLayout silicon mask bundles under `docs/viewer_data/` for both `eyeriss_168pe` (`195` macros) and `tiny_systolic_npu` (`12` macros), deployed via [`.github/workflows/pages.yml`](.github/workflows/pages.yml) strictly under `/Auto-EDA/` (isolated from any personal `<user>.github.io` site).

---

## Milestone 2 (COMPLETED): GitHub Actions RTL + Tool CI + Reusable `die-shot` Action

- **Status:** Shipped in [`.github/workflows/ci.yml`](.github/workflows/ci.yml), root [`action.yml`](action.yml), and verified `gf180` + `ihp-sg13g2` layer maps in [`scripts/render_die_shot.py`](scripts/render_die_shot.py).

---

## Milestone 3: Standard RISC-V Core Showcase (`Ibex` + I$/D$ SRAM) at 45 nm & `ASAP7` 7 nm

- **Why:** Validates the `node-port` skill end-to-end on predictive 7 nm (`ASAP7`) and benchmarks
  Auto-EDA on a canonical RISC-V core recognizable across architecture and EDA communities.
- **Deliverables:**
  - `examples/ibex_soc/`: Ibex RV32IMC core + instruction/data SRAM macros closed to **0 DRC** on
    both `nangate45` and `asap7`.
  - Side-by-side measured `45 nm` vs. routed `7 nm` (`ASAP7`) area/timing/wirelength report +
    die figures, marking the `ASAP7` roadmap item complete.
- **Done when:** Both PDK builds pass `verify_signoff.py` (`0 DRC`) from one rebuild script.

---

## Milestone 4: 50-Second Split-Screen Demo Video + Launch Kit

- **Why:** Converts README visits and drives initial traffic on Hacker News (`Show HN`),
  `r/chipdesign`, `r/RISCV`, TinyTapeout, and X.
- **Deliverables:**
  - Deterministic terminal replay / recording script (`scripts/record_demo.sh`) showing prompt →
    parallel block harden → `orfs_digest.py` (`0 DRC`) → `SIGNOFF_CERTIFICATE: PASS` →
    `fig_eyeriss_die_labeled.png` + `fig_die_labeled.png`.
  - Draft plain-engineering launch notes (zero marketing hype, leading with measured numbers and
    the README "Honesty and limitations" section).

---

## Milestone 5: 6-Page Technical Report (`arXiv` + Zenodo DOI)

- **Why:** Gives academic users a formal BibTeX citation (`cs.AR` / `cs.AI`) when using Auto-EDA
  or `render_die_shot.py` in ISCA/MICRO/ASPLOS/DAC submissions.
- **Deliverables:**
  - `paper/` (or standalone repo) reporting controlled ablations on `tiny_systolic_npu`,
    `eyeriss_168pe`, and `ibex_soc`: bare coding agent vs. flat ORFS vs. full Auto-EDA
    (hierarchical abstracts + `03_HARD_RULES.md` + `.odb` branching + ASHA brackets), measuring
    0-DRC completion rate, wall-clock closure time, and token consumption.
