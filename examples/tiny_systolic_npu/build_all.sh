#!/bin/bash
# build_all.sh — end-to-end one-command RTL->GDS->Signoff->Figure build for tiny_systolic_npu.
#
# Usage:
#   ORFS_SIF=/path/to/orfs.sif bash examples/tiny_systolic_npu/build_all.sh
#
# Optional overrides:
#   IVERILOG_BIN, VVP_BIN, PYTHON_BIN, ORFS_FLOW_PATCHED, WORK_ROOT, NUM_CORES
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
CORES="${NUM_CORES:-16}"

mkdir -p "$WORK_ROOT/pe_tile" "$WORK_ROOT/chip" "$RPT_DIR" "/tmp/xdg_$UID"

log() { echo "[$(date '+%H:%M:%S')] $*"; }

# 0. Prepare patched ORFS flow and binary SRAM GDSII stubs if not already present
if [[ ! -f "$PATCHED_FLOW/Makefile" ]]; then
  log "Extracting and patching ORFS flow -> $PATCHED_FLOW"
  PYTHON_BIN="$PY" bash "$REPO_ROOT/scripts/bootstrap_toolchain.sh" --setup "$PATCHED_FLOW" --sif "$SIF"
fi
if [[ ! -f "$EX_DIR/blocks/fakeram45_256x32.gds" || ! -f "$EX_DIR/blocks/fakeram45_64x32.gds" ]]; then
  "$PY" "$REPO_ROOT/scripts/plan_srams.py" \
    --store act_sram:256x32:banks=4 --store wgt_sram:64x32:banks=1 \
    --emit-gds-dir "$EX_DIR/blocks" >/dev/null
fi

# 1. Stage 1: RTL bit-exact verification + VCD generation (rtl-verify)
if [[ -n "$IVERILOG" && -n "$VVP" ]]; then
  log "Stage 1 (rtl-verify): verifying pe_tile and tiny_systolic_npu bit-exactness"
  "$IVERILOG" -g2012 -Wall -o "$WORK_ROOT/tb_pe_tile.vvp" \
    "$EX_DIR/rtl/sram_macros.v" "$EX_DIR/rtl/pe_tile.v" "$EX_DIR/sim/tb_pe_tile.v"
  "$VVP" "$WORK_ROOT/tb_pe_tile.vvp" | tee "$RPT_DIR/rtl_verify_pe_tile.log"
  grep -q "^PASS " "$RPT_DIR/rtl_verify_pe_tile.log"

  "$IVERILOG" -g2012 -Wall -o "$WORK_ROOT/tb_npu.vvp" \
    "$EX_DIR/rtl/sram_macros.v" "$EX_DIR/rtl/pe_tile.v" \
    "$EX_DIR/rtl/tiny_systolic_npu.v" "$EX_DIR/sim/tb_tiny_systolic_npu.v"
  "$VVP" "$WORK_ROOT/tb_npu.vvp" "+vcd=$WORK_ROOT/tiny_systolic_npu.vcd" \
    | tee "$RPT_DIR/rtl_verify_chip.log"
  grep -q "^PASS " "$RPT_DIR/rtl_verify_chip.log"
else
  log "WARN: iverilog/vvp not found on PATH; skipping Stage 1 simulation"
fi

# 2. Stage 2: Harden pe_tile leaf block + Gate G1 OBS treaty check (block-harden)
log "Stage 2 (block-harden): hardening pe_tile -> LEF/lib/GDS abstract"
apptainer exec "$SIF" bash -c "
  source /OpenROAD-flow-scripts/env.sh >/dev/null 2>&1
  export XDG_RUNTIME_DIR=/tmp/xdg_${UID}_pe QT_QPA_PLATFORM=offscreen
  mkdir -p \$XDG_RUNTIME_DIR
  export FLOW_HOME=/OpenROAD-flow-scripts/flow
  cd '$WORK_ROOT/pe_tile'
  make -f \$FLOW_HOME/Makefile \
    DESIGN_CONFIG='$EX_DIR/orfs_design_pe_tile/config.mk' \
    WORK_HOME='$WORK_ROOT/pe_tile' \
    YOSYS_EXE=/OpenROAD-flow-scripts/tools/install/yosys/bin/yosys \
    OPENROAD_EXE=/OpenROAD-flow-scripts/tools/install/OpenROAD/bin/openroad \
    MAX_ROUTING_LAYER=metal6 MIN_CLK_ROUTING_LAYER=metal4 NUM_CORES=$CORES \
    synth floorplan place cts route finish generate_abstract gds
" > "$RPT_DIR/orfs_pe_tile.log" 2>&1

PE_RES="$WORK_ROOT/pe_tile/results/nangate45/pe_tile/base"
"$PY" "$REPO_ROOT/scripts/verify_obs_treaty.py" "$PE_RES/pe_tile.lef" pe_tile 7 \
  | tee "$RPT_DIR/gate_g1_obs.txt"

# 3. Stage 3: Top-level synthesis + Gate G2 packed macro placement (chip-assemble)
log "Stage 3 (chip-assemble): synthesizing top-level tiny_systolic_npu"
apptainer exec "$SIF" bash -c "
  source /OpenROAD-flow-scripts/env.sh >/dev/null 2>&1
  export XDG_RUNTIME_DIR=/tmp/xdg_${UID}_chip QT_QPA_PLATFORM=offscreen
  mkdir -p \$XDG_RUNTIME_DIR
  export FLOW_HOME='$PATCHED_FLOW' NPU_WORK_ROOT='$WORK_ROOT'
  cd '$WORK_ROOT/chip'
  make -f \$FLOW_HOME/Makefile \
    DESIGN_CONFIG='$EX_DIR/orfs_design_chip/config.mk' \
    WORK_HOME='$WORK_ROOT/chip' \
    YOSYS_EXE=/OpenROAD-flow-scripts/tools/install/yosys/bin/yosys \
    OPENROAD_EXE=/OpenROAD-flow-scripts/tools/install/OpenROAD/bin/openroad \
    synth
" > "$RPT_DIR/orfs_chip_synth.log" 2>&1

CHIP_RES="$WORK_ROOT/chip/results/nangate45/tiny_systolic_npu/base"
log "Gate G2: generating packed 3-band macro placement and asserting die fit"
"$PY" "$REPO_ROOT/scripts/gen_macro_placement.py" \
  "$EX_DIR/orfs_design_chip/floorplan.json" \
  "$CHIP_RES/1_2_yosys.v" \
  "$WORK_ROOT/macro_placement.tcl.tmp" \
  --lef "pe_tile=$PE_RES/pe_tile.lef" \
  --die 540x720 | tee "$RPT_DIR/gate_g2_placement.txt"
if ! cmp -s "$WORK_ROOT/macro_placement.tcl.tmp" "$EX_DIR/orfs_design_chip/macro_placement.tcl"; then
  mv "$WORK_ROOT/macro_placement.tcl.tmp" "$EX_DIR/orfs_design_chip/macro_placement.tcl"
else
  rm -f "$WORK_ROOT/macro_placement.tcl.tmp"
fi

# 4. Stage 4 & 5: Full-chip P&R to 0 DRC + merged GDS stream
log "Stage 4-5 (route + gds): running full-chip P&R to 0 DRC and merging GDS"
apptainer exec "$SIF" bash -c "
  source /OpenROAD-flow-scripts/env.sh >/dev/null 2>&1
  export XDG_RUNTIME_DIR=/tmp/xdg_${UID}_chip QT_QPA_PLATFORM=offscreen
  export FLOW_HOME='$PATCHED_FLOW' NPU_WORK_ROOT='$WORK_ROOT'
  cd '$WORK_ROOT/chip'
  make -f \$FLOW_HOME/Makefile \
    DESIGN_CONFIG='$EX_DIR/orfs_design_chip/config.mk' \
    WORK_HOME='$WORK_ROOT/chip' \
    YOSYS_EXE=/OpenROAD-flow-scripts/tools/install/yosys/bin/yosys \
    OPENROAD_EXE=/OpenROAD-flow-scripts/tools/install/OpenROAD/bin/openroad \
    MIN_CLK_ROUTING_LAYER=metal6 \
    GLOBAL_ROUTE_ARGS='-congestion_iterations 8 -allow_congestion -congestion_report_iter_step 2' \
    DETAILED_ROUTE_ARGS='-droute_end_iter 12' \
    NUM_CORES=$CORES \
    SKIP_INCREMENTAL_REPAIR=1 SKIP_ANTENNA_REPAIR=1 RECOVER_POWER=0 GENERATE_ARTIFACTS_ON_FAILURE=1 \
    finish gds
" > "$RPT_DIR/orfs_chip_pnr.log" 2>&1

# 5. Stage 6: Out-of-band signoff audit, VCD+SPEF power, LaTeX table, and photoreal die shot
log "Stage 6 (signoff + figure): auditing gates, VCD power, LaTeX table, and die shot"
"$PY" "$REPO_ROOT/scripts/orfs_digest.py" "$WORK_ROOT/chip" | tee "$RPT_DIR/chip_digest.txt"

if [[ -f "$WORK_ROOT/tiny_systolic_npu.vcd" ]]; then
  "$PY" "$REPO_ROOT/scripts/vcd_power.py" "$WORK_ROOT/chip" "$WORK_ROOT/tiny_systolic_npu.vcd" \
    --scope tb_tiny_systolic_npu/u_dut --sif "$SIF" --out-rpt "$RPT_DIR/vcd_power.rpt"
fi

"$PY" "$REPO_ROOT/scripts/verify_signoff.py" \
  "$EX_DIR/orfs_design_chip" "$WORK_ROOT/chip" \
  --expected-clock-ns 2.5 --expected-macros 12 \
  --block-lef "pe_tile:$PE_RES/pe_tile.lef:7" \
  --cert-out "$RPT_DIR/SIGNOFF_CERTIFICATE.md"

"$PY" "$REPO_ROOT/scripts/area_report.py" \
  --workdir "$WORK_ROOT/chip" \
  --memory-kb 9.0 \
  --unit-name "PE tile" --unit-count 4 \
  --power-method "VCD+SPEF" \
  --scale-to "28 nm:5.0:stillmaker2017" \
  --emit-latex "$RPT_DIR/table_area.tex"

"$PY" "$REPO_ROOT/scripts/render_die_shot.py" \
  "$CHIP_RES/6_final.gds" \
  -o "$RPT_DIR/fig_die.png" \
  --labeled-output "$RPT_DIR/fig_die_labeled.png" \
  --sif "$SIF" \
  --die-um 540x720 \
  --palette nv-dark \
  --density-fill --seal-ring \
  --labels "$EX_DIR/orfs_design_chip/labels.json"

log "DONE: 0-DRC GDS, SIGNOFF_CERTIFICATE.md, table_area.tex, and fig_die_labeled.png ready under $RPT_DIR"
