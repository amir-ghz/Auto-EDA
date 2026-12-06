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
- **Converged Signoff (`iter 9`, `w1_12p23mm2_m6`):** **`0` DRC**, **`211.6 MHz`** (`WNS = +0.275 ns` at `5.0 ns`; `280.0 MHz` on `iter 11`), **`5.861 mm²` `@ 45 nm` / `12.23 mm²` `@ 65 nm`-eq core area** (`-0.18%` vs. `12.25 mm²` published), **`1,880k` pure-logic NAND2 gates** (`+1.51%` vs. `1,852k` published), `1.22 mV` VDD IR drop.
- **Distilled Rules:** Added Hard Rules 11–13 to [`docs/03_HARD_RULES.md`](docs/03_HARD_RULES.md). Ready to proceed sequentially through Milestones 1–5 below.

- **Target published specification (TSMC 65 nm LP, 1P9M):**
  - `12 × 14 = 168` Row-Stationary Processing Elements (`16-bit` fixed-point, `200 MHz`, `33.6 GMAC/s`)
  - Per-PE local scratchpads (`520 B` total/PE): `12 × 16b` ifmap RF (`24 B`), `224 × 16b` filter
    weight SRAM (`448 B`), `24 × 16b` psum RF (`48 B`), plus zero-skipping MAC data gating and I/O FIFOs
  - `108 KB` Global Buffer (`27 × 4 KB` banks: `25` ifmap/psum + `2` weight) + `64-bit` Run-Length
    Compression (RLC) codec + hierarchical `(row_tag, col_tag)` multicast GIN/GON NoC
  - Published silicon metrics: `1,852k` NAND2-equivalent gates, `3.5 × 3.5 mm` (`12.25 mm²`) core
    area (`4.0 × 4.0 mm` die with pads), `278 mW` @ `1.0 V, 200 MHz` (`236 mW` @ `0.82 V`)
- **Acceptance bar on FreePDK45/NanGate45 (`0.798 µm²` per `NAND2_X1`):**
  1. Bit-exact `iverilog` verification on multi-channel 2D convolution (`Conv2D`) exercising RLC
     decompression/compression, multicast `(row_id, col_id)` NoC delivery, Row-Stationary reuse,
     and zero-ifmap MAC gating.
  2. Iterative hierarchical closure (`eyeriss_pe` hardened abstract + `195`-macro top-level chip)
     reaching **0 DRC** and **`≥ 200 MHz` (`WNS ≥ 0` at `5.0 ns`)**.
  3. Total hierarchical NAND2-equivalent gate count (`168 × PE stdcells + top stdcells`) and
     $(65/45)^2$-scaled core area reconciled honestly against JSSC 2017 (`1,852k` gates, `12.25 mm²`
     @ 65 nm), with `SIGNOFF_CERTIFICATE.md` (`PASS`), `VCD+SPEF` Conv2D power, `table_eyeriss.tex`,
     and `fig_eyeriss_die_labeled.png`.
  4. Every new physical/tool failure discovered during the convergence loop distilled into
     `docs/03_HARD_RULES.md` and `examples/eyeriss_168pe/ITERATION_LOG.md`.

---

## Milestone 1: Zero-Install Interactive 14-Layer Browser Die Explorer (GitHub Pages)

- **Why:** Visitors from X, Hacker News, or laptops without a 1.5 GB ORFS container need to
  inspect real routed silicon in one click.
- **Deliverables:**
  - `scripts/export_web_viewer.py`: packs cached KLayout layer masks (`active`, `poly`, `via1`,
    `m1`..`m10`), macro callout boxes, and `SIGNOFF_CERTIFICATE.md` into a self-contained static
    HTML5 Canvas/WebGL viewer (`docs/viewer/index.html`) with pan/zoom, per-metal visibility
    toggles, and measurement ruler.
  - Pre-built interactive demos for `tiny_systolic_npu` and `eyeriss_168pe` ready for GitHub Pages.
- **Done when:** Opening `docs/viewer/index.html` offline renders smooth 60 fps pan/zoom across
  all metal masks with zero external CDN dependencies.

---

## Milestone 2: GitHub Actions RTL→0-DRC CI + Reusable `die-shot` Action

- **Why:** A live green CI badge proves the flow never rots; a reusable die-shot Action turns
  every TinyTapeout / OpenLane / LibreLane repository into a backlink to Auto-EDA.
- **Deliverables:**
  - Add verified `gf180` and `ihp-sg13g2` layer maps to `scripts/render_die_shot.py` alongside
    `nangate45`, `asap7`, and `sky130`, tested on real GDS layouts.
  - `action.yml` at repo root (or `.github/actions/die-shot/action.yml`) rendering any `.gds`
    into a PR artifact + markdown summary with disclosure caption.
  - `.github/workflows/ci.yml` running `auto_eda_mcp.py --self-test`, `iverilog` testbenches,
    and `pe_tile` RTL→0-DRC hardening on stock GitHub Ubuntu runners.
- **Done when:** Workflow syntax passes validation and local container dry-run matches runner steps.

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
    Section 17 limitations).

---

## Milestone 5: 6-Page Technical Report (`arXiv` + Zenodo DOI)

- **Why:** Gives academic users a formal BibTeX citation (`cs.AR` / `cs.AI`) when using Auto-EDA
  or `render_die_shot.py` in ISCA/MICRO/ASPLOS/DAC submissions.
- **Deliverables:**
  - `paper/` (or standalone repo) reporting controlled ablations on `tiny_systolic_npu`,
    `eyeriss_168pe`, and `ibex_soc`: bare coding agent vs. flat ORFS vs. full Auto-EDA
    (hierarchical abstracts + `03_HARD_RULES.md` + `.odb` branching + ASHA brackets), measuring
    0-DRC completion rate, wall-clock closure time, and token consumption.
