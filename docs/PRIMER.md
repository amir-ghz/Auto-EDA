# Chip design in 5 minutes

> **In plain terms:** This page walks through how a piece of hardware goes from an idea to a file
> a chip factory can manufacture, and which parts of that path Auto-EDA automates. No prior chip
> knowledge is assumed. Every term in bold is defined in the [glossary](GLOSSARY.md).
>
> **Read this if:** you write software or train models, and the rest of these docs read like a
> wall of acronyms.

A chip is a flat slab of silicon with billions of transistors on the bottom and a stack of thin
metal wiring layers on top. Designing one has two halves. The first half is *logical*: decide
what the circuit computes and write it down. The second half is *physical*: decide where every
one of those transistors and wires actually goes, in a way the factory can build and that runs at
the speed you want. Auto-EDA is about the second half.

A loose analogy used on this page: designing the physical chip is like planning a dense city.
Logic gates are buildings, wires are streets, the metal layers are stacked highway levels, and
the factory's design rules are the building code.

## The path from idea to factory

### 1. Idea and architecture

You decide what the hardware does and how it is organized: for an ML accelerator, how many
multiply-accumulate units, how much on-chip memory, how data flows between them. This is the
research. It stays with you.

### 2. RTL: write the hardware in Verilog

The design is written in a hardware description language (**HDL**), usually Verilog, at the
register-transfer level (**RTL**). RTL describes registers that hold state and the logic that
computes their next values on each clock tick. It looks like code, but every line becomes
physical circuitry, and everything runs in parallel.

### 3. Simulation: prove it computes the right thing

A simulator (here, Icarus Verilog) runs the RTL against a testbench. Auto-EDA requires each block
to be **bit-exact**: identical output bits to a trusted reference model on every test vector.
The simulator can also dump a **VCD** file recording every signal change, which is later used
to estimate power under a real workload.

### 4. Synthesis: turn code into logic gates

A synthesis tool (Yosys) translates the RTL into a **netlist**: a list of **standard cells**
(small pre-designed gates such as NAND, flip-flop, buffer) and the wires between them. The cells
come from a process design kit (**PDK**) that describes one specific manufacturing process.
This is the closest step to a software compiler. The netlist says what connects to what, but
nothing yet has a location.

### 5. Floorplan: decide the shape of the chip and where the big blocks go

Pick the outline of the chip (the **die**) and place the large pre-built blocks, called
**macros**: SRAM memories and any blocks laid out earlier. Lay down the skeleton of the power
delivery network (**PDN**), a grid of metal straps that carries supply and ground to every cell.
In city terms: zoning, plus the large buildings and the utility grid, before any houses go in.

### 6. Placement: put every gate somewhere legal

Every standard cell gets a position in rows inside the core area, with no overlaps, close to the
cells it talks to. A medium design has tens of thousands to millions of cells. Packing too
tightly leaves no room for wires; packing too loosely wastes area.

### 7. Clock tree: deliver the clock to every register at the same time

Clock tree synthesis (**CTS**) builds a buffered tree of wires so the clock edge reaches every
register at nearly the same instant. A design at 200 MHz has 5 ns per cycle; differences of a
fraction of a nanosecond matter.

### 8. Routing: draw the wires on about 10 metal layers

The router connects every pin. The open 45 nm kit used here has 10 **metal layers**: the lowest
are fine and dense, the upper ones wide and coarse, and they alternate between horizontal and
vertical. Routing happens in two passes: global route (**GRT**) plans coarse paths through a grid
of tiles, then detailed route (**DRT**) draws exact wires and repairs conflicts. If too many wires
need the same region, you get **congestion**, the chip-design version of a traffic jam.

### 9. Design-rule check: obey the factory's building code

The factory can only print shapes that obey its geometric rules: minimum wire width, minimum
spacing, via overlaps, and hundreds more. A design-rule check (**DRC**) counts violations.
"DRC-clean" or "0 DRC" means none. A layout with violations cannot be manufactured as drawn.

### 10. Timing and power signoff

Static timing analysis (**STA**) adds up gate and wire delays on every path and checks that each
finishes within one clock period. The headline numbers are worst negative slack (**WNS**: how
late the worst path is; positive means it is early, which is good) and the resulting maximum
clock frequency (**fmax**). Power is estimated from the real wire capacitances (**SPEF**) and,
ideally, real switching activity (VCD). The voltage drop across the power grid (**IR drop**) is
checked too.

### 11. GDSII: the file you send to the factory

The finished layout is written as a **GDSII** file: every polygon on every layer. Handing it to
the factory is called tapeout. In this repo the file is `6_final.gds`. "A routed, DRC-clean GDS"
means: every wire is drawn, and the geometry passes the design-rule check. (In this repo that
check is the one built into OpenROAD's router; a foundry would also run its own full rule deck.)

### 12. The factory

The factory turns each layer of the GDSII into a photomask and builds the layers up on a silicon
wafer, a process that takes weeks to months. Note that the default 45 nm kit in this repo
(FreePDK45 / NanGate45) is an open academic kit, not a production process: its layouts are used
to measure area, timing, and power credibly, not to fabricate. Open kits with real fabrication
behind them, such as sky130, are listed in [`01_TOOLCHAIN.md`](01_TOOLCHAIN.md).

## Building in pieces: blocks first, then the chip

Large designs are not laid out in one pass. Each repeated or large block (for example one
processing element of an accelerator) is laid out completely on its own; this is called
**block hardening**. The result is an **abstract**: a LEF file (outline, pins, and which metal
areas are occupied), a timing library (`.lib`), and the block's GDS. The chip is then assembled
from these abstracts as if they were fixed buildings (**chip assembly**). A block hardened once
can be placed 168 times, as in the Eyeriss example, without ever being re-routed.

The catch: the block and the chip must agree on who owns which metal layers. Auto-EDA calls this
the **layer treaty**: blocks stay on the lower layers, the chip's power grid gets the top ones.
Break it and the chip's power grid fails hours later.

## Why this is hard

None of the steps above is conceptually deep. The difficulty is operational:

- **Each run is slow.** On the 195-macro Eyeriss example, global routing alone takes 1.5 to
  5 hours. A full chip run takes an afternoon or longer.
- **Failures show up late.** A setting chosen at floorplan time can cause a power-grid or
  routing failure three hours downstream, in a stage that seems unrelated.
- **There are hundreds of knobs, and they interact.** Die size, placement density, macro halos,
  layer limits, routing iteration counts. The right value often depends on the design.
- **Logs are long and cryptic.** A failure looks like `[ERROR PDN-0179] Unable to repair all
  channels`, and the cause can be a 2 µm strip of leftover cells near the die edge
  (see [Hard Rule 11](03_HARD_RULES.md)).
- **Bookkeeping is unforgiving.** A result is only worth reporting if someone else can rebuild
  it from the same files with one command.

This is why most research projects stop at simulation and report estimated area.

## What Auto-EDA automates and what stays human

| Step | Who does it | Notes |
|---|---|---|
| Architecture and RTL | human | the research; the agent does not invent your design |
| Bit-exact simulation | agent, human approves | skill [`rtl-verify`](../skills/rtl-verify/SKILL.md) |
| Memory mapping to SRAM macros | agent proposes, human approves | changes to capacity alter results, so they need approval |
| Synthesis, floorplan, placement, CTS, routing | agent | run through OpenROAD-Flow-Scripts in a pinned container |
| Reading logs and fixing failures | agent | matches errors to the [hard rules](03_HARD_RULES.md) table |
| Trying several settings at once | agent | parallel bracket sweeps, see [`04_PARALLELISM.md`](04_PARALLELISM.md) |
| Checkpoints G1 to G5 | agent stops, human signs off | or logs its decision for later audit in autonomous mode |
| Measurement, comparison table, die figure | agent | under the honesty doctrine: measured and scaled numbers kept separate |
| Deciding whether the result is good enough to publish | human | |

The short version: you own the design and the decisions that change what it computes; the agent
owns running the tools, recovering from failures, and keeping the records.

## How to read a die shot

![Eyeriss 168-PE die, routed at 45 nm](assets/eyeriss_168pe_die_labeled.png)

This is the Eyeriss replication from [`examples/eyeriss_168pe/`](../examples/eyeriss_168pe/README.md),
rendered from its real routed GDS. The die is 2,945 × 2,072 µm, about 6.1 mm², smaller than
a fingernail.

- **Left column: the 108 KB Global Buffer.** 27 SRAM banks stacked along the left edge. Memory
  macros are placed flush against an edge so the space next to them stays open for wiring.
- **Narrow column next to it: control and data-movement logic.** Run-length compression and the
  multicast network controllers, built from ordinary standard cells.
- **Right side: the 12 × 14 grid of processing elements.** Each tile is one hardened PE block,
  laid out once and placed 168 times. The darker rectangle near the top of each tile is that PE's
  small filter-weight SRAM.
- **The fine grid over everything** is mostly the power delivery network: straps on the upper
  metal layers carrying supply and ground across the die.
- **Colors are assigned per metal layer by the renderer.** A real die photo would look
  different; the colors exist to make layers distinguishable.
- **What is representative, not real:** the interiors of the SRAM macros (the placeholder
  macros carry no bitcell geometry, so a texture is drawn in), the density fill, and the seal
  ring. Everything else is the actual routed geometry. The caption of every published figure
  says this (see [`06_FIGURES.md`](06_FIGURES.md)).

To look at individual layers, open the live viewer at
https://amir-ghz.github.io/Auto-EDA/viewer/ and toggle metal layers on and off. Turning off the
upper layers exposes the cells and short wires underneath; turning off the lower ones leaves the
power grid and long-distance wiring.

## Where to go next

- [`07_WORKED_EXAMPLE.md`](07_WORKED_EXAMPLE.md): what an actual run looks like, from the
  few-minute starter design to the 195-macro Eyeriss chip.
- [`GLOSSARY.md`](GLOSSARY.md): every term on this page and the rest of the docs.
- [`../examples/tiny_systolic_npu/README.md`](../examples/tiny_systolic_npu/README.md): the
  small starter design to run first on your own machine.
- [`00_PHILOSOPHY.md`](00_PHILOSOPHY.md): why the agent is set up the way it is, and the rules
  it must not break.
