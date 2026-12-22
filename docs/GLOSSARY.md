# Glossary

Plain-language definitions of the chip-design and Auto-EDA terms used across this repository.
Each entry is written for a reader who knows software or machine learning but has never designed
a chip. Entries are grouped by topic; within a group they roughly follow the order in which you
meet them in a real flow. For the end-to-end story, read [`PRIMER.md`](PRIMER.md) first.

## The big picture

### EDA — Electronic Design Automation
The software used to design chips: simulators, synthesis tools, placers, routers, and checkers. Commercial EDA tools are licensed and expensive; this repository uses only free ones. In Auto-EDA: the agent operates the open EDA tools for you; it does not replace them.

### ASIC — Application-Specific Integrated Circuit
A custom chip whose transistors and wires are fixed at manufacture for one design. Getting an ASIC built requires a full physical layout, which is what Auto-EDA produces. In Auto-EDA: the physical-design flow targets ASICs only (see [`00_PHILOSOPHY.md`](00_PHILOSOPHY.md)).

### FPGA — Field-Programmable Gate Array
An off-the-shelf chip whose logic can be reconfigured after manufacture by loading a bitstream. FPGAs use vendor place-and-route tools, not the flow in this repo. In Auto-EDA: only the verification, bracket-search, and honesty parts apply to FPGA work.

### HDL — Hardware Description Language
A programming-language-like notation for describing digital hardware; Verilog and VHDL are the common ones. Unlike software, every line describes circuitry that exists and runs in parallel. In Auto-EDA: designs are written in Verilog and simulated with Icarus Verilog (`iverilog`).

### RTL — Register-Transfer Level
The level of abstraction at which most hardware is written: registers that hold state, plus the logic that computes the next value of each register every clock cycle. "The RTL" usually means the Verilog source files of a design. In Auto-EDA: the input to the whole flow lives in `rtl/*.v`.

### PDK — Process Design Kit
The package that describes one manufacturing process: its transistors, wiring layers, design rules, and a library of pre-built logic cells. Every layout is drawn for exactly one PDK. In Auto-EDA: the default is the open FreePDK45 / NanGate45 kit (see [`01_TOOLCHAIN.md`](01_TOOLCHAIN.md)).

### nm — Nanometer (process node)
"45 nm" or "7 nm" names a manufacturing generation, the process node. Smaller nodes pack more transistors into the same area; the name was once tied to the smallest feature size and is now mostly a generation label. In Auto-EDA: area is measured at 45 nm and any other-node number is a separately labeled analytic scaling (see [`05_AREA_METHODOLOGY.md`](05_AREA_METHODOLOGY.md)).

### Standard cell
A small, pre-designed layout of one logic function (a NAND gate, a flip-flop, a buffer) supplied by the PDK. All standard cells share one height so they can be placed side by side in rows, like bricks. A synthesized design is a list of thousands to millions of standard-cell instances.

### Physical design
Everything that turns a gate-level netlist into geometry: floorplanning, placement, clock tree, power grid, routing, and the checks that follow. It is the long, knob-heavy part of chip design. In Auto-EDA: this is the part the agent operates.

### Signoff
The final set of checks a layout must pass before it is considered finished: zero design-rule violations, timing met at the target clock, acceptable power and voltage drop. In Auto-EDA: this is *open-tool* signoff. Numbers come from the OpenROAD reports (router DRC and antenna checks, one typical timing corner) and are re-checked independently by `verify_signoff.py`; a foundry-grade signoff would add a full DRC deck, LVS (layout-versus-schematic), and multi-corner timing.

## Design and verification

### Bit-exact
A verification standard: the hardware produces exactly the same output bits as a trusted reference program (the golden model) on every test vector. "Close enough" is not accepted. In Auto-EDA: every block must pass a bit-exact testbench before synthesis (skill [`rtl-verify`](../skills/rtl-verify/SKILL.md)).

### Synthesis
The step that translates RTL into a netlist of standard cells from the PDK, roughly what a compiler does for software. Yosys (with its ABC optimizer) does this in the open flow.

### Netlist
The output of synthesis: a list of standard-cell instances and the named wires (nets) connecting their pins. It says what is connected to what, not where anything sits on the chip.

### NAND2-eq — NAND2-equivalent gate count
A node-independent measure of logic size: total logic area divided by the area of one 2-input NAND gate. It lets designs built in different processes be compared. In Auto-EDA: the Eyeriss replication measures 2,724k NAND2-eq in all standard cells, against 1,852k published for the same scope (ISSCC 2016); the JSSC 2017 logic-only figure is 1,176k.

### VCD — Value Change Dump
A file written by a simulator that records every change of every signal over time. Power tools read it to learn how often each wire actually switches under a real workload. In Auto-EDA: `vcd_power.py` combines a VCD with SPEF for post-route power.

### MAC — Multiply-Accumulate
The operation `acc += a * b`, the core arithmetic of neural-network accelerators. Throughput is often quoted in MACs per second (GMAC/s).

### PE — Processing Element
One small compute unit in an array accelerator, typically a MAC unit plus local storage and control. In Auto-EDA: Eyeriss has 168 PEs, each hardened once as a block and placed 168 times.

### RF — Register File
A small on-chip memory built from flip-flops rather than SRAM, used for tiny, frequently accessed buffers. In Auto-EDA: the Eyeriss PE's input and partial-sum buffers are synthesized as RFs.

### GLB — Global Buffer
The large shared on-chip memory in Eyeriss that feeds data to the PE array. In Auto-EDA: the 108 KB GLB is built from 27 SRAM banks.

### NoC — Network-on-Chip
The on-chip interconnect that moves data between memories and compute units, analogous to a small packet network. In Auto-EDA: Eyeriss uses multicast input and output networks (`GIN` / `GON`).

### RLC — Run-Length Compression
An encoding that replaces runs of repeated values (here, zeros in activations) with a count. It cuts memory traffic for sparse neural-network data. In Auto-EDA: the Eyeriss RTL includes a 64-bit RLC encoder and decoder.

## Physical design

### P&R — Place and Route
The core of physical design: choose a location for every cell (place), then draw every wire between them (route). A full-chip P&R run takes hours on a large design. In Auto-EDA: run through ORFS, one stage at a time.

### Floorplan
The first physical step: fix the chip outline, the core area inside it, where the large blocks (macros) go, and the skeleton of the power grid. Most later failures trace back to floorplan choices. In Auto-EDA: macro positions are generated and checked by `gen_macro_placement.py`.

### Die
The rectangle of silicon that becomes one chip; its size is set by `DIE_AREA`. The core is the inner region (`CORE_AREA`) where cells may be placed, leaving a margin at the edge. Area numbers in this repo say whether they mean die or core.

### Macro
A large, pre-built block placed as one unit rather than as individual standard cells: an SRAM, or a block hardened earlier in the flow. Macros act like fixed buildings the router must work around.

### Halo
A keep-out margin around a macro where no standard cells may be placed, leaving room for wires and power connections. In Auto-EDA: set by `MACRO_PLACE_HALO`; Hard Rules 11 and 12 are about halo side effects.

### Placement
Assigning a legal, non-overlapping location to every standard cell, first roughly (global placement) and then exactly on the rows (detailed placement). Utilization is the fraction of core area occupied by cells; `PLACE_DENSITY` controls how tightly cells are packed.

### CTS — Clock Tree Synthesis
Building the buffered wire tree that delivers the clock signal to every register so all of them see the edge at nearly the same moment. Done after placement, before routing.

### PDN — Power Delivery Network
The grid of metal straps that carries supply voltage (`VDD`) and ground (`VSS`) to every cell. It is built early and occupies tracks on several metal layers, usually the thick upper ones. In Auto-EDA: many hard rules exist because blocks and the chip PDN compete for the same layers.

### Metal layer
Chips are wired on a stack of thin metal layers separated by insulator and connected by vias. NanGate45 has 10: `metal1` is the finest and lowest, upper layers are wider and coarser, and on this PDK odd layers run horizontally and even layers vertically. Think of them as stacked highway levels.

### GRT — Global Route
The first routing pass: the die is divided into a grid of tiles (GCells), and each net is assigned a coarse path through tiles without drawing exact wires. It reveals congestion and is not multi-threaded within one run. In Auto-EDA: the longest and least predictable stage, which is why it is attacked with brackets.

### DRT — Detailed Route
The second routing pass: draws every wire on exact tracks and vias, then repeatedly rips up and reroutes to remove rule violations. In OpenROAD this is TritonRoute, and it scales with threads (`NUM_CORES`).

### Congestion
More wires need to pass through a region than it has routing tracks. Global route reports it as overflow (for example `capacity:1 usage:2`). Severe congestion makes detailed route fail or explode in violations.

### DRC — Design Rule Check
A check that the layout obeys the manufacturing process's geometric rules: minimum wire width, minimum spacing, via overlap, and so on. "DRC-clean" or "0 DRC" means no violations. In Auto-EDA: the reported count is the detailed router's violation count, and 0 is the bar. A full KLayout DRC deck on the merged layout is not yet part of the flow.

### OBS — Obstruction
A section in a block's LEF file that lists the areas, per metal layer, that the block's internal wiring occupies. The chip-level router and power grid may not use those areas. In Auto-EDA: the layer treaty is checked by reading OBS (`verify_obs_treaty.py`).

### Tapcell
A tiny cell inserted at intervals along every standard-cell row to tie the silicon underneath to power and ground. The `tapcell` step also cuts rows around macros, and can leave narrow slivers of rows that the power grid cannot serve. In Auto-EDA: see Hard Rules 11 and 12.

## Timing and power

### STA — Static Timing Analysis
Checking that every signal path finishes within one clock period by adding up gate and wire delays, without running a simulation. It covers all paths at once. OpenROAD uses OpenSTA.

### Clock domain
A group of registers driven by the same clock. Slow, rarely used logic can be given its own slower clock so it does not have to meet the fast datapath clock. In Auto-EDA: Hard Rule 3.

### WNS — Worst Negative Slack
Slack is the time a signal arrives before it is needed; negative slack means the path is too slow for the clock. WNS is the slack of the single worst path: positive or zero means timing is met. In Auto-EDA: Eyeriss closes with WNS = +0.275 ns at a 5.0 ns clock.

### TNS — Total Negative Slack
The sum of negative slack over every failing path endpoint. It is 0 when all paths meet timing, and it shows whether a failure is one bad path or thousands.

### Hold violation
A path that is too fast: new data reaches a register so soon after the clock edge that it overwrites the value being captured. Tools fix it by inserting delay buffers; a "hold storm" is when so many fixes are needed that the buffer budget runs out (`RSZ-0060`).

### fmax — Maximum clock frequency
The highest clock frequency at which the routed design meets timing, estimated from slack as 1 / (clock period − WNS). For example, a 5.0 ns clock with +0.275 ns WNS gives about 211.6 MHz. This is an estimate from one run at the target clock, not a separate run at the higher frequency.

### IR drop — Supply voltage drop
The voltage lost across the resistance of the power grid when current flows (voltage = current × resistance, hence "IR"). Too much drop slows or breaks cells far from the supply. In Auto-EDA: Eyeriss reports 1.22 mV.

### SPEF — Standard Parasitic Exchange Format
A file listing the resistance and capacitance of every routed wire, extracted from the real layout. Timing and power numbers computed with SPEF reflect actual wires instead of estimates.

## Memory

### SRAM — Static Random-Access Memory
The standard on-chip memory, built from dense arrays of bitcells and supplied as macros. On memory-heavy designs SRAM commonly takes 80–95% of the die area. In Auto-EDA: memory mapping is planned by the [`sram-planner`](../skills/sram-planner/SKILL.md) skill.

### Bitcell
The circuit that stores one bit inside an SRAM array. A memory macro is mostly a large grid of identical bitcells plus row and column circuitry.

### fakeram45
Placeholder SRAM macros shipped with the open 45 nm flow. They have a correct outline, pins, and timing, but no internal bitcell geometry, which makes P&R fast. In Auto-EDA: die shots draw a representative texture inside them, and the caption says so.

### OpenRAM
An open-source memory compiler that generates real SRAM layouts with bitcells. It is slower to use than fakeram and its density is conservative. In Auto-EDA: optional, used for an honest real-SRAM area estimate.

## Files and formats

### GDSII — Graphic Data System II
The binary file format that describes every polygon on every layer of a chip; it is what is sent to the factory (tapeout). In Auto-EDA: the final output is `6_final.gds`. With the default FreePDK45 kit it is a measurement artifact, not something a factory will accept, because no factory runs that kit.

### GDS — GDSII file
Short for a GDSII file; the two names are used interchangeably in this repo.

### LEF — Library Exchange Format
A text file describing a cell or macro from the outside: its size, pin locations, and obstructed areas (OBS). It hides the internals so the chip-level tools can treat the block as a black box.

### DEF — Design Exchange Format
A text file describing a placed and routed design: where every instance sits and where every wire runs. ORFS converts DEF to GDS at the end (`def2stream`).

### lib — Liberty timing library
A `.lib` file giving the delay, power, and pin data of a cell or block, used by synthesis and STA. A hardened block emits one (`<block>_typ.lib`) so the chip can time paths through it.

### SDC — Synopsys Design Constraints
A text file stating the timing targets: clock period, input and output delays. Every block and the chip have a `constraint.sdc`.

### ODB — OpenDB database
OpenROAD's binary design database. ORFS saves one `.odb` checkpoint after each stage (for example `3_place.odb`), so later stages can restart from it.

### Abstract
The three files a hardened block hands to the chip: a LEF (outline, pins, OBS), a `.lib` (timing), and a GDS (full internal layout for the final merge). The chip is placed and routed using only the abstracts.

## Tools

### ORFS — OpenROAD-Flow-Scripts
The open Makefile pipeline that chains synthesis, floorplan, placement, CTS, routing, and GDS export into numbered stages. In Auto-EDA: every block and chip run goes through ORFS inside one pinned container (see [`01_TOOLCHAIN.md`](01_TOOLCHAIN.md)).

### OpenROAD
The open-source physical-design engine that performs floorplanning, power grid, placement, CTS, routing, and timing analysis.

### Yosys
The open-source synthesis tool that turns Verilog RTL into a gate-level netlist.

### KLayout
An open-source layout viewer and editor. Auto-EDA uses it headless to merge GDS files, render layer masks, and script geometry.

## Auto-EDA specific

### Block hardening
Taking one block (for example a PE) through the complete P&R flow on its own and producing its abstract. Hardened blocks are then reused as fixed macros, so their internals are never re-routed when the chip changes. Skill: [`block-harden`](../skills/block-harden/SKILL.md).

### Chip assembly
Building the top-level chip from hardened block abstracts, SRAM macros, and the remaining glue logic: top-level synthesis, macro placement, then full P&R. Skill: [`chip-assemble`](../skills/chip-assemble/SKILL.md).

### Layer treaty
The agreement that hardened blocks keep their wiring and obstructions on the lower metal layers (up to some `metalN`), leaving the top layers free for the chip's power grid and long wires. A violation surfaces hours later as a PDN failure. In Auto-EDA: Hard Rules 1 and 13, enforced at gate G1.

### Gates G1–G5
The five checkpoints where the agent stops for a human or logs its decision: G1 block abstracts pass the layer-treaty check; G2 macro placement fits the die; G3 routing reaches 0 DRC; G4 area is in line with published baselines or the difference is explained; G5 the figure caption discloses everything representative. See [`00_PHILOSOPHY.md`](00_PHILOSOPHY.md).

### Hard rules
Numbered lessons in [`03_HARD_RULES.md`](03_HARD_RULES.md), each learned from a failure that cost hours or days, plus a symptom-to-fix table keyed by tool error message. New failure modes are added as they are found.

### Escape channel
A full-width band of the die deliberately left free of macros so wires have room to get out of a dense macro array. It is the recommended fix for congestion instead of spreading macros apart. In Auto-EDA: Hard Rule 4.

### Bracket sweep
Running several P&R variants with different settings (die size, placement density, channel width) at the same time in separate directories, then keeping the smallest one that reaches 0 DRC. It replaces serial trial and error. Skill: [`pnr-sweep`](../skills/pnr-sweep/SKILL.md); see [`04_PARALLELISM.md`](04_PARALLELISM.md).

### ASHA — Asynchronous Successive Halving Algorithm
An early-stopping scheme from hyperparameter search: start many trials, and at fixed checkpoints kill the worse-performing half. In Auto-EDA: `bracket_runner.py` prunes P&R variants after placement and again during detailed routing.

### Honesty doctrine
Auto-EDA's measurement rules: never quietly change what is being measured, keep measured and scaled numbers separate, label the tool tier, and disclose anything representative. See [`00_PHILOSOPHY.md`](00_PHILOSOPHY.md) and [`05_AREA_METHODOLOGY.md`](05_AREA_METHODOLOGY.md).

### Die shot
An image of the finished chip layout. In Auto-EDA it is rendered from the real routed GDS by `render_die_shot.py`, with a mandatory caption stating which parts (SRAM interiors, fill, seal ring) are representative. See [`06_FIGURES.md`](06_FIGURES.md).

### Signoff certificate
A Markdown report (`SIGNOFF_CERTIFICATE.md`) written by `verify_signoff.py` after re-checking the results independently of the flow: file timestamps, clock constraint, macro count, layer treaty, 0 DRC, plus SHA-256 hashes of the key files. Example: [`SIGNOFF_CERTIFICATE.md`](../examples/eyeriss_168pe/SIGNOFF_CERTIFICATE.md).

### Skill
A written, reusable procedure (`skills/*/SKILL.md`) that a coding agent loads and follows for one task, such as hardening a block or diagnosing congestion. Skills are plain Markdown so they work across agent harnesses.

### MCP — Model Context Protocol
An open protocol that lets an AI agent call external tools through a standard interface. In Auto-EDA: `scripts/auto_eda_mcp.py` exposes the repo's scripts as MCP tools with no extra dependencies.
