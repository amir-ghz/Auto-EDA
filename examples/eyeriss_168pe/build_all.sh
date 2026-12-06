#!/bin/bash
# build_all.sh — End-to-end RTL -> 168-PE Hierarchical GDS -> Signoff -> Die Shot for Eyeriss.
#
# Usage:
#   ORFS_SIF=/path/to/orfs.sif bash examples/eyeriss_168pe/build_all.sh
#
# Optional overrides:
#   IVERILOG_BIN, VVP_BIN, PYTHON_BIN, ORFS_FLOW_PATCHED, WORK_ROOT, NUM_CORES, MAX_ITERS
set -euo pipefail

EX_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$EX_DIR/../.." && pwd)"

SIF="${ORFS_SIF:-}"
if [[ -z "$SIF" || ! -f "$SIF" ]]; then
  echo "FATAL: set ORFS_SIF=/path/to/orfs.sif (see docs/01_TOOLCHAIN.md)" >&2
  exit 2
fi

IVERILOG="${IVERILOG_BIN:-$(command -v iverilog || true)}"
VVP="${VVP_BIN:-$(command -v vvp || true)}"
PY="${PYTHON_BIN:-python3}"
WORK_ROOT="${WORK_ROOT:-$EX_DIR/work}"
RPT_DIR="$WORK_ROOT/reports"
PATCHED_FLOW="${ORFS_FLOW_PATCHED:-$WORK_ROOT/orfs_flow_patched}"
CORES="${NUM_CORES:-128}"
WAVES="${MAX_WAVES:-3}"

mkdir -p "$WORK_ROOT" "$RPT_DIR"
log() { echo "[$(date '+%H:%M:%S')] $*"; }

# 1. Stage 1 (rtl-verify): Bit-exact PE + RLC unit test & full 168-PE Conv2D+ReLU+RLC test
if [[ -n "$IVERILOG" && -n "$VVP" ]]; then
  log "Stage 1 (rtl-verify): running PE+RLC unit test and full 168-PE Conv2D+RLC simulation"
  "$IVERILOG" -g2012 -Wall -o "$WORK_ROOT/tb_eyeriss_pe.vvp" \
    "$EX_DIR/rtl/eyeriss_srams.v" "$EX_DIR/rtl/eyeriss_rlc.v" \
    "$EX_DIR/rtl/eyeriss_pe.v" "$EX_DIR/sim/tb_eyeriss_pe.v"
  "$VVP" "$WORK_ROOT/tb_eyeriss_pe.vvp" | tee "$RPT_DIR/rtl_verify_pe.log"
  grep -q "^PASS:" "$RPT_DIR/rtl_verify_pe.log"

  "$IVERILOG" -g2012 -Wall -o "$WORK_ROOT/tb_eyeriss_conv2d.vvp" \
    "$EX_DIR/rtl/eyeriss_srams.v" "$EX_DIR/rtl/eyeriss_rlc.v" \
    "$EX_DIR/rtl/eyeriss_pe.v" "$EX_DIR/rtl/eyeriss_glb.v" \
    "$EX_DIR/rtl/eyeriss_top.v" "$EX_DIR/sim/tb_eyeriss_conv2d.v"
  "$VVP" "$WORK_ROOT/tb_eyeriss_conv2d.vvp" "+vcd=$WORK_ROOT/eyeriss_conv2d.vcd" \
    | tee "$RPT_DIR/rtl_verify_conv2d.log"
  grep -q "^PASS:" "$RPT_DIR/rtl_verify_conv2d.log"
else
  log "WARN: iverilog/vvp not found on PATH; skipping Stage 1 simulation"
fi

# 2. Stages 2-5: Autonomous hierarchical block + 195-macro chip convergence loop
log "Stages 2-5: running 128-core parallel Eyeriss convergence loop (max_waves=$WAVES, cores=$CORES)"
"$PY" "$EX_DIR/run_convergence_loop.py" \
  --sif "$SIF" \
  --python "$PY" \
  --work-root "$WORK_ROOT" \
  --patched-flow "$PATCHED_FLOW" \
  --cores "$CORES" \
  --max-waves "$WAVES"

BEST_CHIP="$WORK_ROOT/best_chip"
BEST_PE="$WORK_ROOT/best_pe"
PE_LEF="$BEST_PE/results/nangate45/eyeriss_pe/base/eyeriss_pe.lef"
CHIP_GDS="$BEST_CHIP/results/nangate45/eyeriss_top/base/6_final.gds"

# 3. Stage 6: Out-of-band signoff certificate, VCD+SPEF power, LaTeX table, and GDS die shot
log "Stage 6: running VCD+SPEF power, signoff certificate, area audit, and GDS die shot"
"$PY" "$REPO_ROOT/scripts/orfs_digest.py" "$BEST_CHIP" | tee "$RPT_DIR/best_chip_digest.txt"

if [[ -f "$WORK_ROOT/eyeriss_conv2d.vcd" ]]; then
  "$PY" "$REPO_ROOT/scripts/vcd_power.py" "$BEST_CHIP" "$WORK_ROOT/eyeriss_conv2d.vcd" \
    --scope tb_eyeriss_conv2d/dut --sif "$SIF" --out-rpt "$RPT_DIR/vcd_power.rpt"
fi

"$PY" "$REPO_ROOT/scripts/verify_signoff.py" \
  "$EX_DIR/orfs_design_chip" "$BEST_CHIP" \
  --expected-clock-ns 5.0 --expected-macros 195 \
  --block-lef "eyeriss_pe:$PE_LEF:6" \
  --cert-out "$RPT_DIR/SIGNOFF_CERTIFICATE.md"

"$PY" "$REPO_ROOT/scripts/area_report.py" \
  --workdir "$BEST_CHIP" \
  --memory-kb 193.31 \
  --unit-name "PE" --unit-count 168 \
  --baselines "$EX_DIR/baselines_table.json" \
  --power-method "VCD+SPEF" \
  --scale-to "65 nm:0.47929:geom_65nm" \
  --emit-latex "$RPT_DIR/table_area.tex"

DIE_STR="$("$PY" -c "import json; w,h=json.load(open('$RPT_DIR/convergence_winner.json'))['die_um']; print(f'{w}x{h}')")"
"$PY" "$REPO_ROOT/scripts/render_die_shot.py" \
  "$CHIP_GDS" \
  -o "$RPT_DIR/fig_eyeriss_die.png" \
  --labeled-output "$RPT_DIR/fig_eyeriss_die_labeled.png" \
  --sif "$SIF" \
  --die-um "$DIE_STR" \
  --palette nv-dark \
  --density-fill --seal-ring \
  --labels "$EX_DIR/orfs_design_chip/labels.json"

log "DONE: Eyeriss 0-DRC GDS, SIGNOFF_CERTIFICATE.md, table_area.tex, and fig_eyeriss_die_labeled.png ready under $RPT_DIR"
