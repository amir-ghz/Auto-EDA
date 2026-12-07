# 01 — Toolchain: every tool, how to get it, and the one patch this repo carries

> **In plain terms:** Auto-EDA runs on free, open-source chip-design tools. This chapter lists
> each tool and what it does, explains why they all run inside one container image, and
> describes the single bug-workaround patch the repo applies. It also covers which open
> manufacturing process to target.
>
> **Read this if:** you are setting up a machine to run the flow, or a tool version error is
> blocking you.

Everything here is free, installs without root, and needs no NDA (non-disclosure agreement) or foundry account. The
governing principle: **pin the entire physical-design stack in one container image.** Version
drift between Yosys and OpenROAD is a top source of irreproducible place-and-route (P&R)
failures; the container eliminates it and makes the flow portable to any Linux box.

## The stack

| tool | version (reference) | what it does | how it's delivered |
|---|---|---|---|
| **Icarus Verilog** (`iverilog`/`vvp`) | 14.0 (devel) | compile + simulate RTL testbenches, bit-exact block verification | native binary (oss-cad-suite) |
| **Yosys + ABC** | 0.64+ | RTL → gate-level netlist (open stand-in for Design Compiler) | inside ORFS container |
| **OpenROAD** | 26Q2 | floorplan, PDN, global placement, CTS, global + detailed route, STA, GDS stream | inside ORFS container |
| **OpenROAD-Flow-Scripts (ORFS)** | 26Q2 | the Makefile pipeline stitching the OpenROAD stages together | the container |
| **KLayout** | 0.30.7 | GDS merge, layer rendering, DRC, scripting (`-zz -b`) | inside ORFS container |
| **OpenRAM** | current | real bitcell SRAM → area/LEF/lib (conservative, honest) | native python, optional |
| **fakeram45** | — | black-box SRAM abstracts for fast P&R (no bitcell GDS) | ships with ORFS/NanGate45 |
| **FreePDK45 / NanGate45** | — | 45 nm open standard cells + 10-metal routing stack | ships with ORFS |

Abbreviations in the table: RTL = register-transfer level (the Verilog source); PDN = power
delivery network (the on-chip power grid); CTS = clock tree synthesis; STA = static timing
analysis; GDS = GDSII layout file; DRC = design-rule check; SRAM = static RAM (on-chip memory);
LEF / lib = the outline-and-pins file and the timing library of a block; P&R = place and route;
PDK = process design kit; ORFS = OpenROAD-Flow-Scripts. Design Compiler is the standard commercial (Synopsys) synthesis tool.
Full definitions are in the [glossary](GLOSSARY.md).

## Why one container image

Run *all* synthesis/P&R/layout work through one Apptainer (Singularity) image:

```bash
# the image pins OpenROAD + Yosys + KLayout, version-matched
SIF=/path/to/orfs.sif

# every flow invocation looks like this — source env, set headless, run make
apptainer exec "$SIF" bash -c '
  source /OpenROAD-flow-scripts/env.sh >/dev/null 2>&1
  export XDG_RUNTIME_DIR=/tmp/xdg_$UID QT_QPA_PLATFORM=offscreen   # headless KLayout/GUI
  cd <workdir>
  make -f $FLOW_HOME/Makefile DESIGN_CONFIG=<design>/config.mk WORK_HOME=$(pwd) \
       YOSYS_EXE=/OpenROAD-flow-scripts/tools/install/yosys/bin/yosys \
       OPENROAD_EXE=/OpenROAD-flow-scripts/tools/install/OpenROAD/bin/openroad \
       <stage or vars>
'
```

Why Apptainer (not Docker): no daemon, no root, runs on shared HPC (high-performance computing) nodes, binds the host
filesystem transparently. If you have Docker instead, the `openroad/orfs` image is the same
content; adjust the `exec` wrapper.

**Headless note:** in a container with no display you *must* set
`XDG_RUNTIME_DIR` to a writable dir and `QT_QPA_PLATFORM=offscreen`, or KLayout/the OpenROAD
GUI throws `GUI-0077 QStandardPaths`. Bake it into every wrapper.

## Getting the tools

- **ORFS container:** build from the official
  [`OpenROAD-flow-scripts`](https://github.com/The-OpenROAD-Project/OpenROAD-flow-scripts)
  Docker/Apptainer recipe, or pull `openroad/orfs` and convert:
  `apptainer build orfs.sif docker://openroad/orfs:latest`. Pin a tag; don't float `latest`
  in a paper flow.
- **Icarus Verilog:** from [oss-cad-suite](https://github.com/YosysHQ/oss-cad-suite-build)
  (a portable tarball with iverilog + yosys + tools, no root) — used here just for
  `iverilog`/`vvp` RTL simulation.
- **OpenRAM:** [`OpenRAM`](https://github.com/VLSIDA/OpenRAM) — optional; only needed when you
  want a *real* SRAM area estimate rather than the fakeram black boxes. Slower to characterize;
  use fakeram for closure and OpenRAM for the honest area sanity number.

## The one patch this repo carries (`orfs_recover_power.patch`)

Keep a host copy of ORFS (`orfs_flow_patched/`) with exactly **one** change:
`scripts/global_route.tcl` wraps the recover-power incremental-route block in
`if { ![info exists ::env(RECOVER_POWER)] || $::env(RECOVER_POWER) != 0 }`. This dodges a global-route (GRT)
trap that fires on `-allow_congestion` runs (the incremental route after power recovery can crash
on a congested-but-legal route). All chip P&R then runs with `FLOW_HOME=orfs_flow_patched` and
`RECOVER_POWER=0`.

The diff is checked in at [`templates/flow/orfs_recover_power.patch`](../templates/flow/orfs_recover_power.patch),
and [`scripts/bootstrap_toolchain.sh`](../scripts/bootstrap_toolchain.sh) extracts and patches
the flow in one command:

```bash
bash scripts/bootstrap_toolchain.sh --check --sif /path/to/orfs.sif
bash scripts/bootstrap_toolchain.sh --setup ./orfs_flow_patched --sif /path/to/orfs.sif
```

## PDK / node choice — which manufacturing process to target

Default is **FreePDK45 / NanGate45** (45 nm): open, mature OpenROAD support, 10-metal stack,
ships with fakeram45 macros, and it is the *same kit* as many published academic hardware
papers, so your area lands apples-to-apples with theirs. It is an academic kit: no factory
fabricates it. If you want chips you can actually order, use sky130 or gf180 below.

Other open nodes and when to use them (full discussion in
[`05_AREA_METHODOLOGY.md`](05_AREA_METHODOLOGY.md#node-choice)):

| PDK | node | area vs 45 nm | OpenROAD support | SRAM | use it when |
|---|---|---|---|---|---|
| **FreePDK45/NanGate45** | 45 nm | baseline | first-class | fakeram45 / OpenRAM | default; apples-to-apples with academic baselines |
| **sky130** | 130 nm | ~8× bigger | first-class, **real fab** | OpenRAM (real) | you want an actual tapeout, not a small number |
| **gf180mcu** | 180 nm | bigger still | good | OpenRAM | mature-node real fab |
| **ASAP7** | 7 nm (predictive) | ~5–8× smaller | first-class | none native (fakeram7-style) | a *routed* advanced-node layout instead of analytic scaling |

The [`node-port`](../skills/node-port/SKILL.md) skill automates a migration (re-harden every
block, swap the SRAM abstracts, re-tune the floorplan) and documents the caveats — especially
that ASAP7 is *predictive* and ships no SRAM compiler, so SRAM stays a black-box estimate
there.
