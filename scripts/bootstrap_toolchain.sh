#!/bin/bash
# bootstrap_toolchain.sh — verify the free Auto-EDA stack and materialize orfs_flow_patched.
#
# Modes:
#   bash scripts/bootstrap_toolchain.sh --check [--sif /path/to/orfs.sif]
#   bash scripts/bootstrap_toolchain.sh --setup <dest_flow_dir> --sif /path/to/orfs.sif
#   bash scripts/bootstrap_toolchain.sh --setup <dest_flow_dir> --docker openroad/orfs:26Q2
#
# No root required. Supports Apptainer (.sif) on shared HPC hosts and Docker/Podman on workstations.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PATCH_FILE="$REPO_ROOT/templates/flow/orfs_recover_power.patch"

MODE="--check"
SIF="${ORFS_SIF:-}"
DOCKER_IMG="${ORFS_DOCKER:-}"
DEST_FLOW=""
PY_BIN="${PYTHON_BIN:-python3}"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --check)  MODE="--check"; shift ;;
    --setup)  MODE="--setup"; DEST_FLOW="$2"; shift 2 ;;
    --sif)    SIF="$2"; shift 2 ;;
    --docker) DOCKER_IMG="$2"; shift 2 ;;
    --python) PY_BIN="$2"; shift 2 ;;
    -h|--help)
      sed -n '2,9p' "$0" | sed 's/^# \{0,1\}//'
      exit 0
      ;;
    *)
      echo "FATAL: unknown argument '$1'" >&2
      exit 2
      ;;
  esac
done

run_in_container() {
  local cmd="$1"
  if [[ -n "$SIF" ]]; then
    apptainer exec "$SIF" bash -c "$cmd"
  elif [[ -n "$DOCKER_IMG" ]]; then
    local rt="docker"
    command -v docker >/dev/null 2>&1 || rt="podman"
    "$rt" run --rm -u "$(id -u):$(id -g)" -v "$HOME:$HOME" -v /tmp:/tmp "$DOCKER_IMG" bash -c "$cmd"
  else
    echo "FATAL: specify --sif /path/to/orfs.sif (or ORFS_SIF) or --docker <image>" >&2
    exit 2
  fi
}

check_stack() {
  local fail=0
  echo "=== Auto-EDA Toolchain Check ==="

  if command -v iverilog >/dev/null 2>&1 && command -v vvp >/dev/null 2>&1; then
    echo "[OK]   iverilog      : $(command -v iverilog) ($(iverilog -V 2>&1 | head -n 1))"
  else
    echo "[WARN] iverilog/vvp  : not on PATH (install portable oss-cad-suite for rtl-verify)"
  fi

  if "$PY_BIN" -c "import numpy, PIL" >/dev/null 2>&1; then
    echo "[OK]   python+PIL    : $PY_BIN (numpy + Pillow available for render_die_shot.py)"
  else
    echo "[WARN] python+PIL    : $PY_BIN missing numpy or Pillow (needed for die-figure compositing)"
  fi

  if [[ -n "$SIF" ]]; then
    if [[ ! -f "$SIF" ]]; then
      echo "[FAIL] ORFS .sif     : file not found: $SIF"
      return 1
    fi
    echo "[OK]   Apptainer .sif: $SIF"
  elif [[ -n "$DOCKER_IMG" ]]; then
    echo "[OK]   Container img : $DOCKER_IMG"
  else
    echo "[FAIL] Container     : pass --sif /path/to/orfs.sif or --docker openroad/orfs:<tag>"
    return 1
  fi

  local ver_out
  ver_out="$(run_in_container '
    export XDG_RUNTIME_DIR=/tmp/xdg_'"$UID"' QT_QPA_PLATFORM=offscreen
    mkdir -p "$XDG_RUNTIME_DIR"
    echo "openroad=$(/OpenROAD-flow-scripts/tools/install/OpenROAD/bin/openroad -version | head -n 1)"
    echo "yosys=$(/OpenROAD-flow-scripts/tools/install/yosys/bin/yosys -V | head -n 1)"
    echo "klayout=$(klayout -v | head -n 1)"
  ')" || fail=1

  while IFS= read -r line; do
    [[ -n "$line" ]] && echo "[OK]   container     : $line"
  done <<< "$ver_out"

  return "$fail"
}

setup_patched_flow() {
  check_stack
  local abs_dest
  abs_dest="$(mkdir -p "$(dirname "$DEST_FLOW")" && cd "$(dirname "$DEST_FLOW")" && pwd)/$(basename "$DEST_FLOW")"
  if [[ -e "$abs_dest" ]]; then
    echo "FATAL: destination already exists: $abs_dest (remove first if re-extracting)" >&2
    exit 1
  fi
  echo "Extracting /OpenROAD-flow-scripts/flow -> $abs_dest ..."
  mkdir -p "$abs_dest"
  run_in_container "cp -a /OpenROAD-flow-scripts/flow/. '$abs_dest/'"
  patch -p1 -d "$abs_dest" < "$PATCH_FILE"
  echo "[OK]   Patched global_route.tcl with RECOVER_POWER guard at $abs_dest"
}

if [[ "$MODE" == "--check" ]]; then
  check_stack
else
  setup_patched_flow
fi
