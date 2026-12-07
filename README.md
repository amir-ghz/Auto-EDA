# Auto-EDA

**Take hardware design code (Verilog) all the way to a fully wired chip layout, the geometry file
a chip factory builds from, using only free tools, with an AI coding agent doing the tedious parts.**

<p>
  <a href="https://github.com/amir-ghz/Auto-EDA/actions/workflows/ci.yml"><img src="https://github.com/amir-ghz/Auto-EDA/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="https://amir-ghz.github.io/Auto-EDA/"><img src="https://img.shields.io/badge/docs-technical_manual-1f2937?style=flat&logo=readthedocs&logoColor=e5b842" alt="Documentation"></a>
  <a href="https://amir-ghz.github.io/Auto-EDA/viewer/"><img src="https://img.shields.io/badge/chip_viewer-14_layers,_in_browser-0f172a?style=flat&color=b48a28" alt="Interactive 14-layer chip viewer"></a>
  <a href="https://codespaces.new/amir-ghz/Auto-EDA?quickstart=1"><img src="https://img.shields.io/badge/Codespaces-1--click_sandbox-181717?style=flat&logo=github" alt="Open in GitHub Codespaces"></a>
  <a href="examples/eyeriss_168pe/"><img src="https://img.shields.io/badge/MIT_Eyeriss_replica-0_rule_violations_%C2%B7_--0.18%25_area-1b4332" alt="Eyeriss replication: 0 design-rule violations, -0.18% area"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-Attribution-475569" alt="Auto-EDA Attribution License"></a>
</p>

<p align="center">
  <a href="https://amir-ghz.github.io/Auto-EDA/viewer/"><img src="docs/assets/eyeriss_168pe_die_labeled.png" width="760" alt="Routed 45 nm layout of the 168-PE Eyeriss replication"></a>
</p>

*A replica of the MIT Eyeriss neural-network accelerator chip, built with this repo: 168
processing elements and 27 on-chip memory banks, fully wired on a 2.9 × 2.1 mm die at 45 nm.
[Explore every layer in your browser.](https://amir-ghz.github.io/Auto-EDA/viewer/)*
<sub>Disclosure: rendered from the final routed layout file. Logic cells, block internals, wiring,
clock and power networks, and all 195 block outlines are real geometry; the inside of the
black-box memory blocks, filler tiles, and the edge seal ring are representative textures.</sub>

## What is this?

- **The gap.** Hardware researchers write RTL (Register-Transfer Level: the hardware design code,
  e.g. Verilog) and simulate it. Few take it further to a GDSII file (the final layout a chip
  factory manufactures from), so questions like "how big is it, how fast does it clock, could it
  be built?" get answered with estimates.
- **Why they stop.** Physical design (turning RTL into that layout) is a long grind: multi-hour
  tool runs with dozens of settings, failures that only show up in long logs, and traps that cost
  days to learn. Commercial tools and process kits also require licenses and non-disclosure
  agreements.
- **What Auto-EDA is.** Not a new chip-design (EDA, electronic design automation) tool. It is a
  set of written procedures, hard-won rules, helper scripts, and AI-agent role definitions that
  wrap the existing free toolchain
  (Yosys, OpenROAD, KLayout, Icarus Verilog, OpenRAM), so a coding agent can run the flow,
  read the logs, fix its own failures, and stop for human approval at fixed checkpoints.
- **What you get.** A routed layout with 0 design-rule violations (as checked by the open
  router; see [limitations](#honesty-and-limitations)), area/timing/power reports with measured
  and scaled numbers kept apart, a die figure, and a one-command rebuild.

## Start here

| I want to… | Time | Go |
|---|---|---|
| **Just look** at a real routed chip, layer by layer | 1 click, no install | [Open the live 14-layer chip viewer](https://amir-ghz.github.io/Auto-EDA/viewer/) |
| **Run the full flow** on the small starter design | a few minutes (≈2 min to a routed layout on a large server) | Linux + the ORFS container ([setup](docs/01_TOOLCHAIN.md)), then `examples/tiny_systolic_npu/build_all.sh` |
| **Use it on my own design** with a coding agent | hours for a small design, days for a large one | Point your agent at this repo ([setup below](#connecting-a-coding-agent)), then follow the [worked example](docs/07_WORKED_EXAMPLE.md) |

Nothing installed yet? [Open in GitHub Codespaces](https://codespaces.new/amir-ghz/Auto-EDA?quickstart=1)
to run the simulations and helper scripts in the browser. **Codespaces does not run place and
route:** it installs only the simulator (Icarus Verilog), Yosys, and KLayout. The full layout
flow needs the OpenROAD-Flow-Scripts (ORFS) container image, run with Apptainer
([how to get it](docs/01_TOOLCHAIN.md)).

**New to chip design?** Read the [5-minute primer](docs/PRIMER.md) and keep the
[glossary](docs/GLOSSARY.md) open.

```bash
# Codespaces or any machine with iverilog: simulate the starter design's compute tile (prints PASS)
iverilog -g2012 -o /tmp/tb examples/tiny_systolic_npu/rtl/sram_macros.v \
  examples/tiny_systolic_npu/rtl/pe_tile.v examples/tiny_systolic_npu/sim/tb_pe_tile.v && vvp /tmp/tb

# Linux + ORFS container: full Verilog-to-layout build of the starter design (a few minutes)
ORFS_SIF=/path/to/orfs.sif bash examples/tiny_systolic_npu/build_all.sh

# The full Eyeriss replication (many hours; use many cores)
ORFS_SIF=/path/to/orfs.sif NUM_CORES=128 bash examples/eyeriss_168pe/build_all.sh
```

The starter design ([examples/tiny_systolic_npu/](examples/tiny_systolic_npu/)) is a small
neural-network accelerator: 540 × 720 µm, 12 macros (pre-built blocks placed as one unit, such as
memories), meets its 400 MHz clock target with slack to spare (≈928 MHz implied by that slack),
0 design-rule violations.

### Connecting a coding agent

| Agent | How |
|---|---|
| Claude Code | Install as a plugin from [.claude-plugin/plugin.json](.claude-plugin/plugin.json) (skills + agent roles) |
| Any MCP-capable agent | Register `python3 scripts/auto_eda_mcp.py` as a stdio MCP server (MCP: Model Context Protocol, the standard way agents call tools; no pip dependencies). Claude Code example: `claude mcp add auto-eda -- python3 scripts/auto_eda_mcp.py` |
| Codex, Cursor, Gemini CLI, Antigravity | Open the repo; they read [AGENTS.md](AGENTS.md) and `skills/*/SKILL.md` |

## Proof it works: replicating MIT Eyeriss

To show the flow handles a published, full-size accelerator and not just toy blocks,
[examples/eyeriss_168pe/](examples/eyeriss_168pe/) re-implements MIT Eyeriss from the paper
(clean-room RTL) and takes it to a finished layout on the open 45 nm FreePDK45 / NanGate45 process
design kit (PDK: the rulebook and cell library for a manufacturing process). The design has
195 macros (168 processing elements + 27 memory banks). Simulation matches the reference model on
896/896 outputs bit for bit, and 55.95 % of multiply-accumulates are skipped on zero inputs, as in
the original.

Eyeriss was built in a 65 nm process; this replica is at 45 nm. Measured 45 nm numbers are shown
as measured. Where a 65 nm comparison is needed, area is scaled geometrically by
(65/45)² = 2.0864×, and that scaled figure is labeled as such
([method](docs/05_AREA_METHODOLOGY.md)).

| Metric | Published Eyeriss (65 nm silicon) | Auto-EDA, measured at 45 nm | Comparison |
|---|---|---|---|
| Processing-element array | 12 × 14 = 168 | 12 × 14 = 168 | exact |
| On-chip global buffer (SRAM: fast on-chip memory) | 108 KB in 27 banks | 108 KB in 27 banks | exact |
| Core area | 12.25 mm² | 5.861 mm² (2.907 × 2.016 mm) | 12.23 mm² 65 nm-equivalent: **−0.18 %**³ |
| Logic size (NAND2-equivalent gates¹) | 1,852k | 1,880k (2,724k incl. flip-flop register files) | **+1.51 %** |
| Clock frequency after routing | 200 MHz | 211.62 MHz (200 MHz target, +0.275 ns slack) | a separate, 6.7 % larger build reaches 280.0 MHz, also 0 violations |
| Design-rule violations² | taped-out silicon | **0**, plus 0 antenna violations; 1.22 mV worst supply-voltage drop | clean in the open-tool checks |
| Power | 278 mW at 1.0 V (measured silicon) | 70.4 mW at 1.1 V (post-route estimate from simulation activity) | **not comparable**: different node, voltage, and method; indicative only⁴ |

¹ Logic size expressed as the number of 2-input NAND gates of the same total area, a
node-independent way to count logic. ² DRC (design-rule check): the process's geometric rules
(minimum widths, spacings). The count here is the one OpenROAD's detailed router reports for the
open FreePDK45 kit, which is an academic kit that no factory fabricates; see
[limitations](#honesty-and-limitations). ³ Not an independent prediction: die sizes were swept
around the published area, and 12.23 mm² is the smallest trial that routed cleanly (the next
smaller trial, −2.2 %, failed on wiring congestion). What it shows is that the replica fits and
meets 200 MHz at the published size. ⁴ The 168 processing elements enter the chip-level power
run through their compact block models, which can under-count switching inside each element.
Local storage per processing element is 584 B physical (520 B active) because the nearest
available SRAM size is 256 × 16. Die area is 6.102 mm². Full 14-row comparison, signoff
certificate, and iteration log: [examples/eyeriss_168pe/README.md](examples/eyeriss_168pe/README.md).

> Reference: Y.-H. Chen, T. Krishna, J. S. Emer, V. Sze, "Eyeriss: An Energy-Efficient
> Reconfigurable Accelerator for Deep Convolutional Neural Networks," *IEEE JSSC*, vol. 52, no. 1,
> pp. 127–138, Jan. 2017, [doi:10.1109/JSSC.2016.2616357](https://doi.org/10.1109/JSSC.2016.2616357).
> Dataflow introduced at *ACM/IEEE ISCA 2016*, pp. 367–379,
> [doi:10.1145/3007787.3001177](https://doi.org/10.1145/3007787.3001177).

## How it works

The flow is hierarchical: repeated blocks are finished once and reused as sealed units, which is
what makes 168 identical processing elements tractable.

```mermaid
flowchart LR
  S1["1. Check the design in simulation (RTL verification)"]
  S2["2. Build each repeated block once (block hardening)"]
  S3["3. Place blocks on the chip (chip assembly)"]
  S4["4. Wire it up and fix routing problems (place and route, congestion recovery)"]
  S5["5. Audit and draw it (signoff and die figure)"]
  S1 --> S2
  S2 -->|"G1"| S3
  S3 -->|"G2"| S4
  S4 -->|"G3"| S5
  S5 -->|"G4, G5"| D["Layout file + reports + figure"]
```

1. **Check the design in simulation.** Testbenches prove each block matches a reference model bit
   for bit before any layout work starts.
2. **Build each repeated block once.** Each block is laid out on its own and saved as a compact
   abstract (outline, timing model, geometry) the chip can drop in as a macro.
3. **Place blocks on the chip.** A placement generator packs the macros and asserts they fit the
   die before any multi-hour run.
4. **Wire it up and fix routing problems.** OpenROAD routes the chip. When wires do not fit
   (congestion), the agent matches the log symptom to a written rule, applies the fix, and
   re-runs, often as parallel trials.
5. **Audit and draw it.** An independent script re-checks timing, macro count, and violations;
   area and power are reported; the die figure is rendered from the real layout.

The agent stops at five human-approval gates: G1 blocks stay within their allotted metal layers,
G2 placement fits, G3 0 design-rule violations, G4 area is in line with published designs, G5 the
figure discloses anything representative. Agent roles, skills, and the full operating loop:
[docs/09_HOW_IT_WORKS.md](docs/09_HOW_IT_WORKS.md).

## What's in the repo

| Path | What it holds |
|---|---|
| [skills/](skills/) | 11 step-by-step procedures (`SKILL.md` each): plan memories, verify RTL, harden a block, assemble the chip, fix congestion, fix timing, audit, sweep settings, draw the die, port to another process, turn a failure into a rule |
| [agents/](agents/) | 7 specialist roles (orchestrator, RTL designer, P&R engineer, congestion doctor, area analyst, baseline researcher, figure artist) |
| [scripts/](scripts/) | 17 deterministic command-line tools, including the MCP server, the signoff auditor, and the die-figure renderer |
| [templates/](templates/) | parameterized flow configs, timing constraints, and build scripts for a new design |
| [examples/](examples/) | `tiny_systolic_npu` (starter, a few minutes) and `eyeriss_168pe` (full replication) |
| [docs/](docs/) | the manual, chapters below |
| [AGENTS.md](AGENTS.md) | operating instructions for Codex, Cursor, Gemini CLI, Antigravity |
| [action.yml](action.yml) | GitHub Action that renders a die figure from any routed GDSII layout in a pull request |

## Documentation map

The same chapters are published as a site: [amir-ghz.github.io/Auto-EDA](https://amir-ghz.github.io/Auto-EDA/).

| Chapter | Read this when… |
|---|---|
| [PRIMER](docs/PRIMER.md) | you have never done chip design and want the 5-minute version |
| [GLOSSARY](docs/GLOSSARY.md) | a term in any chapter is unfamiliar |
| [00 Philosophy](docs/00_PHILOSOPHY.md) | you want to know what the agent is for, and why gates instead of full autonomy |
| [01 Toolchain](docs/01_TOOLCHAIN.md) | you are installing the tools or the ORFS container |
| [02 Flow](docs/02_FLOW.md) | you want each stage of the RTL-to-layout flow in detail |
| [03 Hard rules](docs/03_HARD_RULES.md) | a run failed and you want the symptom → fix table |
| [04 Parallelism](docs/04_PARALLELISM.md) | you have a large machine and want to run trials concurrently |
| [05 Area methodology](docs/05_AREA_METHODOLOGY.md) | you are comparing your numbers against published designs |
| [06 Figures](docs/06_FIGURES.md) | you need a die figure for a paper, with an honest caption |
| [07 Worked example](docs/07_WORKED_EXAMPLE.md) | you are about to run your own design and want to see the agent session step by step |
| [08 Related work](docs/08_RELATED_WORK.md) | you are positioning this against other flows and agentic EDA papers |
| [09 How it works](docs/09_HOW_IT_WORKS.md) | you want the architecture, agent roster, skills, and operating loop |

<details>
<summary><b>Glossary: the terms you will see most</b></summary>

- **RTL** (Register-Transfer Level): the hardware design code, e.g. Verilog.
- **Synthesis**: translating RTL into a netlist of standard cells (Yosys does this here).
- **Standard cell**: a small pre-designed logic gate or flip-flop from the PDK's library.
- **PDK** (process design kit): the rulebook and cell library for one manufacturing process.
- **45 nm**: the manufacturing process generation; smaller numbers mean denser chips.
- **Macro**: a pre-built block placed as one unit, e.g. an SRAM memory or a hardened processing element.
- **SRAM**: fast on-chip memory, placed as macros.
- **Hardening**: laying out one block by itself and saving it as a reusable macro.
- **Place and route (P&R)**: positioning every cell on the die and drawing the metal wires between them.
- **Congestion**: more wires needing a region than it has routing tracks; the main reason large runs fail.
- **DRC** (design-rule check): the process's geometric rules (minimum widths, spacings); "0 DRC" means the checker found no violations.
- **GDSII**: the final layout file a chip factory manufactures from.
- **fmax / slack**: slack is the timing margin left at the target clock; fmax is the highest clock frequency that margin implies.
- **Signoff**: the final independent checks (timing, rules, power) before a layout is declared done. Here: open-tool signoff, not foundry signoff.

Full list: [docs/GLOSSARY.md](docs/GLOSSARY.md).
</details>

## Related work and citing

Auto-EDA builds on the open-source silicon stack and sits next to modular physical-design
generators and LLM-driven EDA research. Full comparison table and
references: [docs/08_RELATED_WORK.md](docs/08_RELATED_WORK.md).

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
it). Citation is required for academic use; see [License](#license).

## Honesty and limitations

Read this before citing anything Auto-EDA produces.

- **Open-tool signoff is not commercial silicon.** FreePDK45 + OpenROAD + OpenRAM is
  academic-signoff tier, the same tier as most academic hardware papers, not a taped-out part.
  FreePDK45 is an academic kit that no factory fabricates; for a real tapeout, port to an open
  kit with a real factory behind it (sky130 or gf180, see [docs/01_TOOLCHAIN.md](docs/01_TOOLCHAIN.md)).
  OpenRAM memory density is conservative compared with a foundry memory compiler.
- **What "0 DRC" covers.** The count is OpenROAD's detailed-router design-rule check plus its
  antenna check. The flow does not yet run a full KLayout DRC deck on the merged layout or a
  layout-versus-schematic (LVS) check, and timing is analyzed at one typical corner. fmax figures
  are derived from slack at the target clock (1 / (period − slack)).
- **Area matches are in-family, not predictions.** The Eyeriss die was sized by sweeping around
  the published area; the comparison also relies on placeholder memory sizes (fakeram45) and
  ideal (65/45)² scaling, which is optimistic for SRAM.
- **Measured and scaled numbers are never mixed.** 45 nm results are reported at 45 nm; any
  65 nm or finer-node figure is labeled as analytic scaling. `verify_signoff.py` enforces this.
- **Predictive processes are predictive.** ASAP7 (7 nm) is a predictive PDK with no memory
  compiler, so memory stays a black-box estimate there.
- **No FPGA implementation flow.** Vendor FPGA place and route is out of scope. RTL verification,
  parallel trial search, the measurement rules, and the gate model still apply to FPGA work.
- **Figures disclose what is representative.** Black-box memory interiors, filler, and seal rings
  are textures; all logic, wiring, power grid, and outlines are real.
- **The agent is an operator, not a designer.** It closes and measures your design. It does not
  invent it, and it does not change functional behavior without your approval and a regression
  check.

## License

Copyright © 2026 Amir Ghazizadeh. Released under the **Auto-EDA Attribution License**
([LICENSE](LICENSE)), a permissive, source-available license modeled on BSD-3-Clause with a
mandatory attribution clause:

- You may use, copy, modify, and redistribute it, including in research and commercial work.
- You must give visible credit to Amir Ghazizadeh and link to https://github.com/amir-ghz/Auto-EDA
  in any use, derivative, publication, or product that incorporates Auto-EDA or a substantial part
  of it.
- You must retain the copyright notice and the license in all copies and derivatives.
- Academic use must cite it ([CITATION.cff](CITATION.cff)).

Provenance of the methodology: [docs/00_PHILOSOPHY.md](docs/00_PHILOSOPHY.md).
Contributions: [CONTRIBUTING.md](CONTRIBUTING.md).

## Acknowledgments

Built with Claude Code (Anthropic) and Antigravity (Google) as AI pair-engineers.
