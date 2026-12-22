<div align="center">

# Auto-EDA

**An agentic, fully open-source workflow that takes any synthesizable RTL design to a DRC-clean GDS layout.**<br>
An AI coding agent plans the run, drives Yosys, OpenROAD and KLayout, reads the logs, fixes its own
routing congestion, and produces publication-grade die figures. No commercial PDK, no tool license.

<sub>New to the terms? RTL is hardware design code such as Verilog. A GDS (GDSII) layout is the geometry file a chip
is manufactured from. DRC-clean means the layout breaks none of the process's design rules. The
<a href="docs/PRIMER.md">5-minute primer</a> explains the rest.</sub>

<br>

<a href="https://amir-ghz.github.io/Auto-EDA/"><img src="docs/assets/readme/btn_docs.svg" height="44" alt="Read the docs"></a>
<a href="https://amir-ghz.github.io/Auto-EDA/viewer/"><img src="docs/assets/readme/btn_viewer.svg" height="44" alt="Explore the chip in your browser"></a>
<a href="#quickstart"><img src="docs/assets/readme/btn_quickstart.svg" height="44" alt="Quickstart"></a>
<a href="https://codespaces.new/amir-ghz/Auto-EDA?quickstart=1"><img src="docs/assets/readme/btn_codespaces.svg" height="44" alt="Open in GitHub Codespaces"></a>

<br>

<a href="https://github.com/amir-ghz/Auto-EDA/actions/workflows/ci.yml"><img src="https://github.com/amir-ghz/Auto-EDA/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
<a href="#case-study-mit-eyeriss-jssc-2017"><img src="https://img.shields.io/badge/MIT_Eyeriss_replica-0_DRC_%C2%B7_%E2%88%920.18%25_area-1b4332" alt="MIT Eyeriss replica: 0 DRC, -0.18% area"></a>
<a href=".claude-plugin/plugin.json"><img src="https://img.shields.io/badge/Claude_Code-plugin-b48a28" alt="Claude Code plugin"></a>
<a href="scripts/auto_eda_mcp.py"><img src="https://img.shields.io/badge/MCP-stdio_server-334155" alt="MCP server"></a>
<a href="docs/01_TOOLCHAIN.md"><img src="https://img.shields.io/badge/PDKs-FreePDK45_%C2%B7_Sky130_%C2%B7_GF180_%C2%B7_ASAP7-334155" alt="Open PDKs"></a>

<br><br>

<a href="https://amir-ghz.github.io/Auto-EDA/viewer/"><img src="docs/assets/demo_eyeriss_layers.gif" width="800" alt="The routed MIT Eyeriss replica drawn one layer at a time, from transistors up to metal 10, ending with the labeled global buffer, on-chip network and 12 by 14 processing-element array"></a>

<sub>The MIT Eyeriss replica built with Auto-EDA, drawn one layer at a time from its routed 45 nm layout.
168 processing elements and 27 memory banks on a 2.9 × 2.1 mm die.
<a href="https://amir-ghz.github.io/Auto-EDA/viewer/">Open it in the 14-layer viewer</a>.<br>
Cells, wiring, clock tree, power grid and block outlines are real routed geometry. Memory-bank interiors,
filler tiles and the seal ring are representative textures, because the memory models carry no internal layout.</sub>

</div>

## Why I built this

I built Auto-EDA as a PhD student, for a problem most hardware researchers eventually hit. I could
design an accelerator and simulate it cycle by cycle, but a simulator cannot answer the first
questions a reviewer asks: how much area does it take, does it close timing, is the layout
DRC-clean? Answering them used to mean a commercial PDK, a commercial tool license and
physical-design skills that are not what the research is about, so most of us stop at the
simulator and report analytic estimates. Two things have changed. The open toolchain, Yosys and
OpenROAD in particular, now takes real RTL to a routed layout with no NDA and no license server.
LLM coding agents have become good at the work physical design actually consists of, which is
reading tool logs, matching an error to a known failure, changing one setting and running again,
many times over. Auto-EDA packages the procedures, the rules that took me days to learn, and the
scripts I wrote along the way, so you can point an agent at your RTL, get a layout you can defend,
and spend your own time on the design.

## How it works

Auto-EDA builds a chip from the bottom up. Each block that repeats, such as one of the 168 Eyeriss
processing elements, is laid out once and saved as a macro, and the chip-level run then places
and wires all the copies.

<p align="center">
  <img src="docs/assets/flow.svg" width="900" alt="The five stages: simulate, harden blocks, assemble, route, sign off. Approval gates G1 to G5 sit between stages. When a run fails, the agent reads the log, matches one of 13 hard rules, applies the written fix and re-runs as parallel trials.">
</p>

1. **Simulate** (RTL verification). Testbenches check every block against a reference model, bit
   for bit, before any layout work starts.
2. **Harden blocks** (block hardening). Yosys and OpenROAD lay out each repeated block on its own
   and save a compact abstract: outline, timing model and geometry.
3. **Assemble** (floorplan and macro placement). A placement script packs the blocks and memories
   onto the die and asserts that they fit before any multi-hour run starts.
4. **Route** (place and route). OpenROAD draws every wire. When a region runs out of routing tracks,
   the agent matches the log to one of the [13 hard rules](docs/03_HARD_RULES.md), applies the
   written fix, and re-runs, usually as several parallel trials.
5. **Sign off** (signoff and die figure). An independent script re-checks timing, design rules
   and macro count, reports area and power, and renders the die figure from the real layout.

The agent stops for your approval at five gates. G1 checks that each block stays within its metal
layers, G2 that the placement fits, G3 that routing has zero design-rule violations, G4 that area
is in line with published designs, and G5 that the figure discloses anything representative.

Auto-EDA does not replace any EDA tool. It wraps the existing free toolchain (Yosys, OpenROAD,
KLayout, Icarus Verilog, OpenRAM) with 11 agent skills, 7 agent roles, 13 hard rules and a set of
deterministic command-line scripts. It ships as a Claude Code plugin, a stdio MCP server and an
[AGENTS.md](AGENTS.md) file that Codex, Cursor, Gemini CLI and Antigravity read. The full
architecture and operating loop are in [docs/09_HOW_IT_WORKS.md](docs/09_HOW_IT_WORKS.md).

## Quickstart

| I want to… | Time | Go |
|---|---|---|
| **Look** at a real routed chip, layer by layer | 1 click, no install | [Open the 14-layer chip viewer](https://amir-ghz.github.io/Auto-EDA/viewer/) |
| **Run the full flow** on the small starter design | a few minutes (about 2 min to a routed layout on a large server) | Linux and the ORFS container ([setup](docs/01_TOOLCHAIN.md)), then `examples/tiny_systolic_npu/build_all.sh` |
| **Use it on my own design** with a coding agent | hours for a small design, days for a large one | [Connect your agent](#connecting-a-coding-agent), then follow the [worked example](docs/07_WORKED_EXAMPLE.md) |

```bash
# Codespaces or any machine with iverilog: simulate the starter design's compute tile (prints PASS)
iverilog -g2012 -o /tmp/tb examples/tiny_systolic_npu/rtl/sram_macros.v \
  examples/tiny_systolic_npu/rtl/pe_tile.v examples/tiny_systolic_npu/sim/tb_pe_tile.v && vvp /tmp/tb

# Linux + ORFS container: full RTL-to-GDS build of the starter design (a few minutes)
ORFS_SIF=/path/to/orfs.sif bash examples/tiny_systolic_npu/build_all.sh

# The full Eyeriss replication (many hours; use many cores)
ORFS_SIF=/path/to/orfs.sif NUM_CORES=128 bash examples/eyeriss_168pe/build_all.sh
```

[GitHub Codespaces](https://codespaces.new/amir-ghz/Auto-EDA?quickstart=1) installs Icarus Verilog,
Yosys and KLayout, so simulation and the helper scripts run in the browser. Place and route needs
the OpenROAD-Flow-Scripts (ORFS) container on a Linux machine ([how to get it](docs/01_TOOLCHAIN.md)).

The starter design ([examples/tiny_systolic_npu/](examples/tiny_systolic_npu/)) is a small
neural-network accelerator with 12 macros on a 540 × 720 µm die. It meets its 400 MHz clock target
with slack to spare (about 928 MHz implied by that slack) and routes with 0 design-rule violations.

### Connecting a coding agent

| Agent | How |
|---|---|
| Claude Code | Install as a plugin from [.claude-plugin/plugin.json](.claude-plugin/plugin.json) (skills and agent roles) |
| Any MCP-capable agent | Register `python3 scripts/auto_eda_mcp.py` as a stdio MCP server (Model Context Protocol, no pip dependencies). For Claude Code: `claude mcp add auto-eda -- python3 scripts/auto_eda_mcp.py` |
| Codex, Cursor, Gemini CLI, Antigravity | Open the repo. They read [AGENTS.md](AGENTS.md) and `skills/*/SKILL.md` |

## Case study: MIT Eyeriss (JSSC 2017)

[examples/eyeriss_168pe/](examples/eyeriss_168pe/) re-implements the MIT Eyeriss accelerator from
its papers (clean-room RTL) and takes it to a routed layout on the open 45 nm FreePDK45 / NanGate45
process design kit. The chip has 195 macros, 168 processing elements and 27 memory banks.
Simulation matches the reference model on all 896 outputs bit for bit, and 55.95 % of
multiply-accumulates are skipped on zero inputs, as in the original.

Eyeriss was fabricated in 65 nm and this replica is at 45 nm. The table reports measured 45 nm
numbers as measured. For the area comparison only, the 45 nm area is scaled by (65/45)² = 2.0864×,
and the scaled value is labeled as such ([method](docs/05_AREA_METHODOLOGY.md)).

| Metric | Published Eyeriss (65 nm silicon) | Auto-EDA, measured at 45 nm | Comparison |
|---|---|---|---|
| Processing-element array | 12 × 14 = 168 | 12 × 14 = 168 | exact |
| On-chip global buffer (SRAM) | 108 KB in 27 banks | 108 KB in 27 banks | exact |
| Core area | 12.25 mm² | 5.861 mm² (2.907 × 2.016 mm) | 12.23 mm² 65 nm-equivalent: **−0.18 %**³ |
| Logic size (NAND2-equivalent gates¹) | 1,852k all standard cells (ISSCC 2016); 1,176k logic only (JSSC 2017) | 2,724k all standard cells; 1,880k with the register-file area (an estimate) subtracted | **+47 %** all cells, **+60 %** logic only⁵ |
| Clock frequency after routing | 200 MHz | 211.62 MHz (200 MHz target, +0.275 ns slack) | a separate, 6.7 % larger build reaches 280.0 MHz, also 0 violations |
| Design-rule violations² | taped-out silicon | **0**, plus 0 antenna violations; 1.22 mV worst supply-voltage drop | clean in the open-tool checks |
| Electrical-rule violations (max capacitance / max slew) | taped-out silicon | **558 / 4** after routing | open: not repaired; timing on those nets is extrapolated |
| Power | 278 mW at 1.0 V (measured silicon) | 70.4 mW at 1.1 V (post-route estimate from simulation activity) | **not comparable**: different node, voltage and method; indicative only⁴ |

¹ Logic size expressed as the number of 2-input NAND gates of the same total area, a
node-independent way to count logic. ² DRC (design-rule check) covers the process's geometric
rules, such as minimum widths and spacings. The count here is the one OpenROAD's detailed router
reports for the open FreePDK45 kit, an academic kit that no factory fabricates; see
[limitations](#limitations). ³ Not an independent prediction. Die sizes were swept around the
published area, and 12.23 mm² is the smallest trial that routed cleanly (the next smaller trial,
−2.2 %, failed on wiring congestion). It shows that the replica fits and meets 200 MHz at the
published size. ⁴ The 168 processing elements enter the chip-level power run through their compact
block models, which can under-count switching inside each element. Local storage per processing
element is 584 B physical (520 B active) because the nearest available SRAM size is 256 × 16. Die
area is 6.102 mm². ⁵ The two published gate counts use different definitions: the ISSCC 2016 chip
specification counts all standard cells, including the register scratchpads; Table IV of the JSSC 2017
paper counts logic only. An earlier version of this table compared the logic-only build count with
the all-cells published count and reported +1.51 %. The full 15-row comparison, signoff certificate and iteration log are in
[examples/eyeriss_168pe/README.md](examples/eyeriss_168pe/README.md).

> Y.-H. Chen, T. Krishna, J. S. Emer, V. Sze, "Eyeriss: An Energy-Efficient Reconfigurable
> Accelerator for Deep Convolutional Neural Networks," *IEEE JSSC*, vol. 52, no. 1, pp. 127–138,
> Jan. 2017, [doi:10.1109/JSSC.2016.2616357](https://doi.org/10.1109/JSSC.2016.2616357).
> Row-stationary dataflow introduced at *ACM/IEEE ISCA 2016*, pp. 367–379,
> [doi:10.1145/3007787.3001177](https://doi.org/10.1145/3007787.3001177).

## What's in the repo

| Path | What it holds |
|---|---|
| [skills/](skills/) | 11 step-by-step procedures (`SKILL.md` each): plan memories, verify RTL, harden a block, assemble the chip, fix congestion, fix timing, audit, sweep settings, draw the die, port to another process, turn a failure into a rule |
| [agents/](agents/) | 7 specialist roles (orchestrator, RTL designer, P&R engineer, congestion doctor, area analyst, baseline researcher, figure artist) |
| [scripts/](scripts/) | deterministic command-line tools, including the MCP server, the signoff auditor and the die-figure renderer |
| [templates/](templates/) | parameterized flow configs, timing constraints and build scripts for a new design |
| [examples/](examples/) | `tiny_systolic_npu` (starter, a few minutes) and `eyeriss_168pe` (full replication) |
| [docs/](docs/) | the manual, chapters below |
| [AGENTS.md](AGENTS.md) | operating instructions for Codex, Cursor, Gemini CLI and Antigravity |
| [action.yml](action.yml) | GitHub Action that renders a die figure from any routed GDSII layout in a pull request |

## Documentation

Every chapter is published on the documentation site, with search, glossary tooltips and the
chip viewer: **[amir-ghz.github.io/Auto-EDA](https://amir-ghz.github.io/Auto-EDA/)**.

| Chapter | Read this when… |
|---|---|
| [Primer](docs/PRIMER.md) | you have never done chip design and want the 5-minute version |
| [Glossary](docs/GLOSSARY.md) | a term in any chapter is unfamiliar |
| [00 Philosophy](docs/00_PHILOSOPHY.md) | you want to know what the agent is for, and why it stops at gates |
| [01 Toolchain](docs/01_TOOLCHAIN.md) | you are installing the tools or the ORFS container |
| [02 Flow](docs/02_FLOW.md) | you want each stage of the RTL-to-GDS flow in detail |
| [03 Hard rules](docs/03_HARD_RULES.md) | a run failed and you want the symptom → fix table |
| [04 Parallelism](docs/04_PARALLELISM.md) | you have a large machine and want to run trials concurrently |
| [05 Area methodology](docs/05_AREA_METHODOLOGY.md) | you are comparing your numbers against published designs |
| [06 Figures](docs/06_FIGURES.md) | you need a die figure for a paper, with an honest caption |
| [07 Worked example](docs/07_WORKED_EXAMPLE.md) | you are about to run your own design and want to see an agent session step by step |
| [08 Related work](docs/08_RELATED_WORK.md) | you are positioning this against other flows and agentic EDA papers |
| [09 How it works](docs/09_HOW_IT_WORKS.md) | you want the architecture, agent roster, skills and operating loop |

<details>
<summary><b>Glossary of the terms you will see most</b></summary>

- **RTL** (Register-Transfer Level): hardware design code, such as Verilog.
- **Synthesis**: translating RTL into a netlist of standard cells (Yosys does this here).
- **Standard cell**: a small pre-designed logic gate or flip-flop from the PDK's library.
- **PDK** (process design kit): the rulebook and cell library for one manufacturing process.
- **45 nm**: the manufacturing process generation; smaller numbers mean denser chips.
- **Macro**: a pre-built block placed as one unit, such as an SRAM memory or a hardened processing element.
- **SRAM**: fast on-chip memory, placed as macros.
- **Hardening**: laying out one block by itself and saving it as a reusable macro.
- **Place and route (P&R)**: positioning every cell on the die and drawing the metal wires between them.
- **Congestion**: more wires needing a region than it has routing tracks, the main reason large runs fail.
- **DRC** (design-rule check): the process's geometric rules, such as minimum widths and spacings. "0 DRC" means the checker found no violations.
- **GDSII**: the final layout file a chip is manufactured from.
- **fmax / slack**: slack is the timing margin left at the target clock; fmax is the highest clock frequency that margin implies.
- **Signoff**: the final independent checks (timing, rules, power) before a layout is declared done. Here this means open-tool signoff, not foundry signoff.

Full list: [docs/GLOSSARY.md](docs/GLOSSARY.md).
</details>

## Related work and citing

Auto-EDA builds on the open-source silicon stack and sits next to modular physical-design
generators and LLM-driven EDA research. The full comparison table and references are in
[docs/08_RELATED_WORK.md](docs/08_RELATED_WORK.md).

- **Replicated benchmark:** Eyeriss, *IEEE JSSC* 2017
  ([doi](https://doi.org/10.1109/JSSC.2016.2616357)) and *ISCA* 2016
  ([doi](https://doi.org/10.1145/3007787.3001177)).
- **Open tools and PDKs:** OpenROAD, *DAC* 2019 ([doi](https://doi.org/10.1145/3316781.3326334));
  Yosys, *Austrochip* 2013; OpenRAM, *ICCAD* 2016 ([doi](https://doi.org/10.1145/2966986.2980098));
  FreePDK, *MSE* 2007 ([doi](https://doi.org/10.1109/MSE.2007.44)); ASAP7, *Microelectronics
  Journal* 2016 ([doi](https://doi.org/10.1016/j.mejo.2016.04.006)).
- **Physical-design flows and agentic EDA:** mflowgen ([doi](https://doi.org/10.1145/3489517.3530633))
  and Hammer ([doi](https://doi.org/10.1145/3489517.3530672)), *DAC* 2022;
  ChatEDA, *IEEE TCAD* 2024 ([doi](https://doi.org/10.1109/TCAD.2024.3383347));
  ORFS-agent ([arXiv](https://arxiv.org/abs/2506.08332)); AuDoPEDA ([arXiv](https://arxiv.org/abs/2601.06268));
  MCP4EDA ([arXiv](https://arxiv.org/abs/2507.19570)); ASIC-Agent ([arXiv](https://arxiv.org/abs/2508.15940));
  CHIA ([arXiv](https://arxiv.org/abs/2606.27350)); FluxEDA / FluxBench ([arXiv](https://arxiv.org/abs/2607.17528)).

To cite Auto-EDA, use [CITATION.cff](CITATION.cff) (GitHub's "Cite this repository" button reads
it). Academic use requires a citation; see [License](#license).

## Limitations

Read this before citing anything Auto-EDA produces.

- **Open-tool signoff is not commercial silicon.** FreePDK45, OpenROAD and OpenRAM give
  academic-signoff results, the same tier as most academic hardware papers, not a taped-out part.
  FreePDK45 is an academic kit that no factory fabricates. For a real tapeout, port to an open
  kit with a factory behind it (sky130 or gf180, see [docs/01_TOOLCHAIN.md](docs/01_TOOLCHAIN.md)).
  OpenRAM memory density is conservative compared with a foundry memory compiler.
- **What "0 DRC" covers.** The count is OpenROAD's detailed-router design-rule check plus its
  antenna check. The flow does not yet run a full KLayout DRC deck on the merged layout or a
  layout-versus-schematic (LVS) check, and timing is analyzed at one typical corner. The Eyeriss
  chip still has 558 max-capacitance and 4 max-slew violations after routing. fmax figures
  are derived from slack at the target clock (1 / (period − slack)).
- **Area matches are in-family, not predictions.** The Eyeriss die was sized by sweeping around
  the published area. Its logic is about 1.5× the published gate count. The comparison also relies on placeholder memory sizes (fakeram45) and
  ideal (65/45)² scaling, which is optimistic for SRAM.
- **Measured and scaled numbers are never mixed.** 45 nm results are reported at 45 nm, and any
  65 nm or finer-node figure is labeled as analytic scaling. `verify_signoff.py` enforces this.
- **Predictive processes are predictive.** ASAP7 (7 nm) is a predictive PDK with no memory
  compiler, so memory stays a black-box estimate there.
- **No FPGA implementation flow.** Vendor FPGA place and route is out of scope. RTL verification,
  parallel trial search, the measurement rules and the gate model still apply to FPGA work.
- **Figures disclose what is representative.** In the die figures, the chip viewer and the
  animation above, black-box memory interiors, filler and seal rings are textures. All logic,
  wiring, power grid and outlines are real.
- **The agent is an operator, not a designer.** It closes and measures your design. It does not
  invent it, and it does not change functional behavior without your approval and a regression
  check.

## License

Copyright © 2026 Amir Ghazizadeh. Released under the **Auto-EDA Attribution License**
([LICENSE](LICENSE)), a permissive, source-available license modeled on BSD-3-Clause with a
mandatory attribution clause:

- You may use, copy, modify and redistribute it, including in research and commercial work.
- You must give visible credit to Amir Ghazizadeh and link to https://github.com/amir-ghz/Auto-EDA
  in any use, derivative, publication or product that incorporates Auto-EDA or a substantial part
  of it.
- You must retain the copyright notice and the license in all copies and derivatives.
- Academic use must cite it ([CITATION.cff](CITATION.cff)).

Provenance of the methodology: [docs/00_PHILOSOPHY.md](docs/00_PHILOSOPHY.md).
Contributions: [CONTRIBUTING.md](CONTRIBUTING.md).

## Acknowledgments

Built with Claude Code (Anthropic) and Antigravity (Google) as AI pair-engineers.

<div align="center">
<br>
<b>If Auto-EDA saved you a week of physical design, a star helps other researchers find it.</b>
</div>
