# Auto-EDA

<p>
  <a href="https://github.com/amir-ghz/Auto-EDA/actions/workflows/ci.yml"><img src="https://github.com/amir-ghz/Auto-EDA/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="https://amir-ghz.github.io/Auto-EDA/"><img src="https://img.shields.io/badge/docs-technical_manual-1f2937?style=flat&logo=readthedocs&logoColor=e5b842" alt="Documentation"></a>
  <a href="https://amir-ghz.github.io/Auto-EDA/viewer/"><img src="https://img.shields.io/badge/GDSII_viewer-14--layer_interactive-0f172a?style=flat&color=b48a28" alt="Interactive 14-Layer Die Explorer"></a>
  <a href="https://codespaces.new/amir-ghz/Auto-EDA?quickstart=1"><img src="https://img.shields.io/badge/Codespaces-1--click_sandbox-181717?style=flat&logo=github" alt="Open in GitHub Codespaces"></a>
  <a href="examples/eyeriss_168pe/"><img src="https://img.shields.io/badge/Eyeriss_168--PE-0_DRC_%C2%B7_--0.18%25_area-1b4332" alt="195-Macro Eyeriss 0 DRC"></a>
  <a href="docs/01_TOOLCHAIN.md"><img src="https://img.shields.io/badge/PDKs-FreePDK45_%C2%B7_ASAP7_%C2%B7_Sky130_%C2%B7_GF180_%C2%B7_IHP-334155" alt="Open PDKs"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-Attribution-475569" alt="Auto-EDA Attribution License"></a>
</p>

<p>
  <a href="https://amir-ghz.github.io/Auto-EDA/"><b>Documentation</b></a> ·
  <a href="https://amir-ghz.github.io/Auto-EDA/viewer/"><b>Live 14-Layer GDSII Die Explorer</b></a> ·
  <a href="docs/07_WORKED_EXAMPLE.md"><b>End-to-End Walkthrough</b></a> ·
  <a href="examples/eyeriss_168pe/"><b>MIT Eyeriss Replication</b></a> ·
  <a href="examples/tiny_systolic_npu/"><b>2.5-Min Starter NPU</b></a> ·
  <a href="docs/03_HARD_RULES.md"><b>13 Hard Rules</b></a> ·
  <a href="#18-related-work--references"><b>Related Work &amp; Citations</b></a>
</p>

**An agentic, fully-open-source workflow for taking any synthesizable RTL design from source
to a DRC-clean GDS layout — driven by an AI coding agent that plans, runs the tools, reads the
logs, fixes its own congestion, and produces publication-grade die figures.**

Auto-EDA is not a new EDA tool. It is a *methodology + a set of AI-agent skills* that wrap the
existing free silicon toolchain (Yosys, OpenROAD, KLayout, Icarus Verilog, OpenRAM) so that a
single researcher — with an LLM agent as the operator — can carry a custom digital design all
the way through physical design without a commercial PDK, a commercial tool license, or a
physical-design team. Point it at your RTL, whatever the design does.

## Why this exists

I built Auto-EDA as a PhD student, for a problem most hardware researchers eventually hit.

You can design something and simulate it cycle-accurately, and it is still not *real* to a
reviewer. The moment someone asks "what is the area, does it close timing, is it DRC-clean?",
a simulator has no answer. Getting a design through actual physical design has traditionally
meant a commercial PDK, a commercial tool license, and a physical-design skill set that is not
what the research is about — so most of us stop at "here is my simulator" and report analytic
estimates instead.

What stands in the way is not intelligence or compute. It is that physical design is a long,
thankless grind: hours of reading tool logs, a single wrong variable quietly poisoning a stage
three hours downstream, multi-hour routes that fail on one knob and have to be run again, and
meticulous bookkeeping so the result reproduces months later. Almost none of it is the
intellectually interesting part, and all of it sits between a good idea and being able to claim
the idea is real.

Two things changed at roughly the same time. The open toolchain became genuinely capable — Yosys
and OpenROAD will take real RTL to a routed, DRC-clean layout, no NDA and no license server. And
LLM agents became good at exactly the kind of work physical design is made of: reading error
output, matching it to a known failure mode, editing a config, re-running, and doing it across
many trials without getting bored or losing the thread.

So the grind is the part an agent can absorb. Auto-EDA packages the tools, the procedures, the
rules that cost days to learn, and the operating model, so a researcher can point an agent at
their RTL and get a real, defensible, DRC-clean layout — and spend their own time on the
design instead of the closure.

<p align="center">
  <img src="docs/assets/eyeriss_168pe_die_labeled.png" width="760" alt="eyeriss_top 168-PE routed 45nm GDS die plot">
</p>

> **Disclosure ([`examples/eyeriss_168pe/`](examples/eyeriss_168pe/)):** Composited directly from the routed `6_final.gds` (`2,945 × 2,072 µm`) via [`scripts/render_die_shot.py`](scripts/render_die_shot.py) — or inspect individual metal masks live in the [**14-Layer Browser GDSII Explorer**](https://amir-ghz.github.io/Auto-EDA/viewer/). Standard-cell placement, `168` hardened `eyeriss_pe` block internals, signal routing, clock tree, PDN, and `195` macro outlines are real routed geometry; black-box `fakeram45` SRAM interiors, channel density fill, and the perimeter seal ring use representative textures.

### Benchmark Replication: MIT Eyeriss (IEEE JSSC 2017, Table II)

To verify that Auto-EDA closes literature-scale spatial accelerators — not only toy blocks — [`examples/eyeriss_168pe/`](examples/eyeriss_168pe/) takes a clean-room RTL implementation of **MIT Eyeriss** (*Chen, Krishna, Emer, Sze — IEEE JSSC, Jan. 2017*) end-to-end to a **195-macro, 0-DRC GDSII layout** on FreePDK45/NanGate45. Measured `45 nm` numbers are reported separately from geometric $(65/45)^2 = 2.0864\times$ `65 nm` normalization per [`docs/05_AREA_METHODOLOGY.md`](docs/05_AREA_METHODOLOGY.md):

| Metric | MIT Eyeriss (JSSC 2017 Reported) | Auto-EDA (Measured `@ 45 nm`) | `65 nm`-Normalized / High-Freq Point | Delta vs. Published |
|---|---|---|---|---|
| **Process Node** | TSMC `65 nm` LP 1P9M CMOS | FreePDK45 / NanGate45 (`45 nm` 1P10M) | Geometric area factor $(65/45)^2 = 2.0864\times$ | Open `45 nm` PDK |
| **PE Array Topology** | `12 × 14 = 168` Row-Stationary PEs | **`12 × 14 = 168` Row-Stationary PEs** | `168` hardened leaf macros | **`0.0%` (exact)** |
| **Global Buffer (GLB)** | `108 KB` (`27` SRAM banks) | **`108 KB`** (`27 × fakeram45_1024x32`) | `195` total macros (`168` PE + `27` GLB) | **`0.0%` (exact)** |
| **Per-PE Local Spad** | `520 B` (`224×16b` W + `12×16b` I + `24×16b` P) | **`584 B`** (`256×16b` SRAM + `12×16b` + `24×16b` RF; `520 B` active) | `95.8 KB` physical (`85.3 KB` active) | `+12.3%` (nearest `256×16` cut) |
| **NoC & Sparsity HW** | Hierarchical `GIN`/`GON` + `64b` RLC + zero-gating | **Hierarchical `GIN`/`GON` + `64b` RLC + zero-skipping** | `55.95%` MACs gated, `2.09×` ReLU RLC ratio | **Exact** |
| **Core Area** | **`12.25 mm²`** (`3.50 × 3.50 mm` `@ 65 nm`) | **`5.861 mm²`** (`2.907 × 2.016 mm` `@ 45 nm`) | **`12.23 mm²` (`@ 65 nm`-eq)** | **`-0.18%`** |
| **Die Area** | `16.00 mm²` (`4.00 × 4.00 mm`, with I/O pads) | **`6.102 mm²`** (`2.945 × 2.072 mm`, padless block) | `12.73 mm²` (`@ 65 nm`-eq, no pad ring) | Padless core block |
| **Logic Gate Count (NAND2-eq)** | **`1,852k` gates** (excl. SRAM & custom RFs) | **`1,880k` pure-logic gates** (`@ 45 nm`) | `2,724k` total stdcells incl. synthesized flop-RFs | **`+1.51%`** |
| **Core Clock ($f_{\max}$)** | **`200 MHz` nominal** (`100–250 MHz` range) | **`211.62 MHz`** (`WNS = +0.275 ns` @ `200 MHz`) | **`280.0 MHz`** (`+6.7%` area Pareto point, `0` DRC) | **`+5.8%` vs. `200 MHz`** (`+12.0%` vs. `250 MHz` max) |
| **Peak Throughput** | `33.6 GMAC/s` (`67.2 GOPS` @ `200 MHz`) | **`33.6 GMAC/s` @ `200 MHz`** (`35.6 GMAC/s` @ `211.6 MHz`) | **`47.0 GMAC/s`** (`94.1 GOPS` @ `280.0 MHz`) | **`0.0%` @ `200 MHz`** (`+5.8%` @ $f_{\max}$) |
| **Routing DRC & Signoff** | Taped-out silicon (`0` DRC) | **`0` DRC violations**, `0` antenna, `1.22 mV` IR drop | Leaf PE $f_{\max} = 515.2\text{ MHz}$, `0` DRC | **Signoff-clean GDSII** |
| **Power (`@ 200 MHz`)** | `278 mW` @ `1.0 V` (`236 mW` @ `0.82 V`, AlexNet silicon) | **`70.4 mW`** top `SPEF` + `.lib` (`1.1 V` VCD) | **`3.80 mW` / active PE** full leaf `SPEF` (`6.4%` MAC) | `45 nm` vs. `65 nm` LP; `.lib` abstract vs. silicon |

> **Reference baseline:** Y.-H. Chen, T. Krishna, J. S. Emer, and V. Sze, *"Eyeriss: An Energy-Efficient Reconfigurable Accelerator for Deep Convolutional Neural Networks,"* **IEEE Journal of Solid-State Circuits (JSSC)**, vol. 52, no. 1, pp. 127–138, Jan. 2017 ([DOI: `10.1109/JSSC.2016.2616357`](https://doi.org/10.1109/JSSC.2016.2616357)); Row-Stationary dataflow introduced in **ACM/IEEE ISCA 2016**, pp. 367–379 ([DOI: `10.1145/3007787.3001177`](https://doi.org/10.1145/3007787.3001177)).

For a fast ~2.5-minute end-to-end check on a laptop or workstation, start with [`examples/tiny_systolic_npu/`](examples/tiny_systolic_npu/) (`540 × 720 µm`, `12` macros, `928 MHz`, `0 DRC`). For the complete operator walkthrough showing how human prompts, agent gates, and autonomous recovery work step-by-step, read [`docs/07_WORKED_EXAMPLE.md`](docs/07_WORKED_EXAMPLE.md).

## What you get

- **A flow that closes — from a 3-minute starter NPU to a 195-macro JSSC accelerator.** Hierarchical
  block→chip physical design on OpenROAD-Flow-Scripts: each block hardened to a LEF/lib/GDS abstract,
  then assembled and routed to 0 DRC — verified on both [`examples/tiny_systolic_npu/`](examples/tiny_systolic_npu/)
  (`12` macros) and [`examples/eyeriss_168pe/`](examples/eyeriss_168pe/) (`168` PEs + `27` SRAM banks = `195` macros).
- **A troubleshooting map.** Thirteen hard rules and a symptom→fix table covering the failure modes
  that cost days to diagnose the first time (`PDN-0006`, `PDN-0179` boundary/inter-column slivers,
  `tapcell` ignoring `MACRO_PLACE_HALO`, `M6` leaf layer treaty on large 2D arrays, `MPL-0020`,
  `GRT-0118`, silent platform variable overrides, router divergence, the 10× GDS scale quirk).
- **Agent roles, skills, and multi-harness support.** Seven specialist roles and eleven
  procedures, shipping as a Claude Code plugin ([`.claude-plugin/plugin.json`](.claude-plugin/plugin.json)),
  a universal [`AGENTS.md`](AGENTS.md) (Codex, Cursor, Gemini CLI, Antigravity), a zero-dependency
  stdio MCP server ([`scripts/auto_eda_mcp.py`](scripts/auto_eda_mcp.py)), and a plain human runbook.
- **Deterministic CLI tools (`scripts/`).** Structured `METRICS2.1` workdir digests
  (`orfs_digest.py`), `.odb` checkpoint branching (`branch_from_odb.py`), two-rung ASHA
  early-stopping brackets (`bracket_runner.py`), spatial DRC/congestion clustering + 2D heatmaps
  (`drc_spatial_digest.py`), OpenSTA critical-path-to-RTL mapping (`sta_to_rtl.py`), SRAM
  banking/consolidation + binary GDSII stub generation (`plan_srams.py`), `VCD + SPEF` post-route
  power (`vcd_power.py`), out-of-band signoff auditing (`verify_signoff.py`), and `booktabs`
  LaTeX table export (`area_report.py --emit-latex`).
- **A measurement methodology.** A defensible, node-labeled area/memory/power comparison, with
  an honesty doctrine — enforced in code by `verify_signoff.py` — that keeps measured and scaled
  numbers separate.
- **A standalone figure pipeline.** [`scripts/render_die_shot.py`](scripts/render_die_shot.py)
  composites a photoreal die shot directly from any routed GDS (`nv-dark`, `gold`, `blueprint`),
  paired with the mandatory disclosure caption.

## Scope

The physical-design half targets **ASIC** flows through OpenROAD-Flow-Scripts and open PDKs
(FreePDK45/NanGate45 by default; sky130, gf180, ASAP7 supported via the `node-port` skill).
There is no FPGA implementation flow here — vendor place and route is a different toolchain.
The toolchain-agnostic parts, which apply to any synthesizable RTL including FPGA work, are the
RTL equivalence discipline (`rtl-verify`), the parallel-bracket search strategy, the
measurement honesty doctrine, and the agent/gate operating model.

The rules in this repo were derived from carrying a real design end to end — RTL through
synthesis, hierarchical block hardening, full-chip assembly, and routing to zero DRC at 45 nm,
on nothing but free tools. That design is not part of this repository and none of its results
are reported here. What generalizes is the method, and the method is what ships.

---

## Table of contents

1. [The thesis](#1-the-thesis)
2. [What "done" looks like](#2-what-done-looks-like)
3. [How it works: the human states intent, the agent runs the loop](#3-how-it-works)
4. [Architecture of the framework](#4-architecture-of-the-framework)
5. [The toolchain (all free, no root, no NDA)](#5-the-toolchain)
6. [The flow: hierarchical block → chip, 5 stages](#6-the-flow)
7. [The agent roster — who does what, and how to spawn them](#7-the-agent-roster)
8. [The skills — the reusable procedures](#8-the-skills)
9. [The hard rules — lessons that cost days](#9-the-hard-rules)
10. [Parallelism: the big-machine strategy](#10-parallelism)
11. [Area & measurement methodology (and the honesty doctrine)](#11-area--measurement-methodology)
12. [The figure pipeline](#12-the-figure-pipeline)
13. [The agent's operating loop, plans, and goals](#13-the-agents-operating-loop)
14. [Quickstart](#14-quickstart)
15. [Repository layout](#15-repository-layout)
16. [Roadmap & the self-improvement loop](#16-roadmap)
17. [Honesty, limitations, and what this is *not*](#17-honesty--limitations)
18. [Related work & references](#18-related-work--references)
19. [License & citing](#19-license--citing)

---

## 1. The thesis

Getting a custom digital design to a real layout is no longer gated by compute or by secret
tool knowledge. The open toolchain (OpenROAD + Yosys + KLayout) is genuinely capable of a routed,
DRC-clean layout at 45 nm. What it *is* gated by is **operator bandwidth**: the flow is a long
chain of stages, each with dozens of knobs, where a single wrong variable silently poisons a
stage three hours downstream, and where the feedback loop ("did that congestion fix work?") is
measured in hours, not seconds.

That profile — long-latency, log-heavy, knob-dense, failure-mode-repetitive, and highly
*parallelizable across trials* — is exactly what an LLM agent is good at, **if** you give it:

- **the tools** (a reproducible container),
- **the procedures** (skills: "how to harden a block", "how to diagnose congestion"),
- **the hard-won rules** (the traps that cost days the first time), and
- **a machine big enough to run trials in parallel** instead of serially.

Auto-EDA is that package. The claim is not "AI designs chips." The claim is: **an AI agent can
operate the open physical-design flow end-to-end, recover from its own failures using a
codified troubleshooting map, and use parallelism to turn a week of serial trial-and-error into
an afternoon of concurrent brackets** — while a human reviews at a small number of well-defined
gates.

## 2. What "done" looks like

A finished Auto-EDA run produces, for *your* design:

| artifact | what it is |
|---|---|
| `*_final.gds` | the merged, routed, DRC-clean layout (real geometry, block internals included) |
| `*_final.def / .odb / .spef` | placed+routed database, parasitics for signoff STA |
| signoff reports | area, timing (WNS/TNS), power, DRC count, wirelength, utilization |
| an area/memory comparison table | your design vs the published designs in your class, same node |
| a publication die figure | photoreal "die-shot" composite from the real GDS + honest disclosure caption |
| a reproducibility bundle | frozen configs + one-command rebuild scripts + a build log |

The bar Auto-EDA is tuned to hit: **0 DRC violations, a fully routed 45 nm die, all with free
tools, rebuildable from RTL with one command.**

## 3. How it works

The human never touches a tool knob directly. The interaction is:

```
HUMAN: "Here is my RTL. Target 45 nm, minimize area. These modules should
        become hard macros; here is the memory hierarchy and the clocking."
   │
   ▼
AGENT plans → verifies RTL (iverilog) → hardens each block (ORFS) →
       assembles the chip → routes it → when congestion blows up, it
       reads the GRT/DRT logs, matches the symptom to the rule table,
       applies the fix, and re-runs → measures area/timing → renders the figure.
   │
   ▼  (agent pauses at GATES for human sign-off)
HUMAN reviews: "block abstracts pass the layer treaty ✓", "die fits ✓",
       "0 DRC ✓", "area is in-family with the baselines ✓" → ship.
```

The agent's autonomy is bounded by **gates** (§13) and by the **honesty doctrine** (§11):
it must never silently fudge a number, and it must disclose anything representative
(e.g. black-box SRAM interiors in the figure).

## 4. Architecture of the framework

Auto-EDA has four layers. Each is a directory in this repo you can read and modify.

```
┌──────────────────────────────────────────────────────────────────────┐
│  AGENTS  (agents/*.md)                                                 │
│  Roles the orchestrator spawns: rtl-designer, pnr-engineer,           │
│  congestion-doctor, area-analyst, baseline-researcher, figure-artist. │
│  Each is a system-prompt + tool set + when-to-use.                    │
├──────────────────────────────────────────────────────────────────────┤
│  SKILLS  (skills/*/SKILL.md)                                           │
│  Reusable procedures the agents invoke: sram-planner, rtl-verify,      │
│  block-harden, chip-assemble, congestion-doctor, timing-doctor,        │
│  area-audit, pnr-sweep, die-figure, node-port, postmortem-distill.     │
├──────────────────────────────────────────────────────────────────────┤
│  SCRIPTS + MCP  (scripts/*)                                            │
│  Deterministic helpers: orfs_digest, branch_from_odb, bracket_runner,  │
│  drc_spatial_digest, sta_to_rtl, plan_srams, verify_obs_treaty,        │
│  gen_macro_placement, vcd_power, verify_signoff, area_report,          │
│  render_die_shot, postmortem_distill, bootstrap_toolchain, auto_eda_mcp│
├──────────────────────────────────────────────────────────────────────┤
│  TEMPLATES + EXAMPLES  (templates/*, examples/tiny_systolic_npu/*)     │
│  Parameterized config.mk, constraint.sdc, run_block.sh, run_chip.sh,   │
│  orfs_recover_power.patch, plus a runnable 0-DRC 45nm reference NPU.   │
├──────────────────────────────────────────────────────────────────────┤
│  RULES + DOCS  (docs/*, AGENTS.md)                                     │
│  Philosophy, toolchain, flow, the hard rules, parallelism strategy,    │
│  area methodology, and the figure pipeline.                            │
└──────────────────────────────────────────────────────────────────────┘
```

**Why this shape?** Skills and agents are *portable across LLM harnesses*. The skills ship in
the `SKILL.md` format used by **Claude Code** ([`.claude-plugin/plugin.json`](.claude-plugin/plugin.json)),
**Codex**, **Cursor**, and **Antigravity** (via [`AGENTS.md`](AGENTS.md)), and every helper in
`scripts/` is also exposed over stdio JSON-RPC by [`scripts/auto_eda_mcp.py`](scripts/auto_eda_mcp.py)
with zero pip dependencies — while remaining plain Markdown, shell, Tcl, and Python for a human
operator.

## 5. The toolchain

Everything here is free, installable without root, and needs no NDA or foundry account.
Versions below are the ones this flow is validated against.

| stage | tool | version (reference) | role |
|---|---|---|---|
| RTL simulation | **Icarus Verilog** | 14.0 (devel) | bit-exact block verification before synthesis |
| synthesis | **Yosys + ABC** | 0.64+ | RTL → gate netlist (stand-in for Design Compiler) |
| place & route | **OpenROAD** | 26Q2 | floorplan, PDN, global place, CTS, global+detailed route, STA |
| flow harness | **OpenROAD-Flow-Scripts (ORFS)** | 26Q2 | the Makefile pipeline that stitches the OpenROAD stages |
| layout view / GDS | **KLayout** | 0.30.7 | GDS merge, mask rendering, DRC |
| SRAM (real) | **OpenRAM** | — | real bitcell SRAM area/LEF/lib (conservative but honest) |
| SRAM (P&R macro) | **fakeram45** | — | black-box SRAM abstracts for fast P&R closure |
| PDK | **FreePDK45 / NanGate45** | — | 45 nm open standard-cell + routing stack (10 metals) |
| container | **Apptainer/Singularity** | — | one image pins *all* of the above, version-matched |

**The single most important toolchain decision: pin everything in one container image.**
Run the entire OpenROAD/Yosys/KLayout stack from one Apptainer `.sif`.
This is *the* unlock — version drift between Yosys and OpenROAD is a top source of
"works-on-my-machine" P&R failures, and the container makes the flow byte-reproducible and
portable to any Linux box without root. See [`docs/01_TOOLCHAIN.md`](docs/01_TOOLCHAIN.md)
for install, the container recipe, and the one flow patch this repo carries.

**Other open nodes** (and why 45 nm is the default): see
[`docs/05_AREA_METHODOLOGY.md`](docs/05_AREA_METHODOLOGY.md#node-choice). Short version:
`sky130` (130 nm, real fab) and `gf180` (180 nm) are *bigger*; `ASAP7` (7 nm predictive) is
the only open *denser* node with first-class OpenROAD support and is the right target if you
want a routed advanced-node layout instead of an analytic scale — the `node-port` skill
(§8) automates that migration.

## 6. The flow

The flow is **hierarchical**: harden each hard macro/block on its own, emit a LEF+lib+GDS
*abstract*, then assemble the chip from those abstracts. This is the single biggest
runtime and closure win — you never re-route a block's internals when you tweak the
floorplan, and blocks harden in parallel.

```
 RTL (rtl/*.v)
   │  ── rtl-verify skill: iverilog testbenches, bit-exact vs a golden model
   ▼
 BLOCK HARDEN  (block-harden skill → ORFS synth→place→CTS→route→generate_abstract)
   │  one workdir per block; each emits  block.lef + block_typ.lib + 6_final.gds
   │  ⚠ LAYER TREATY GATE: block OBS must stay ≤ metalN so the chip PDN owns the top metals
   ▼
 CHIP ASSEMBLE  (chip-assemble skill → run_chip.sh)
   │  yosys synth of the top (fabric + block black-boxes)
   │  macro-placement generator → packed, asserted placement
   │  ORFS floorplan → PDN → global place → CTS → global route → detailed route
   │  ⚠ CONGESTION GATE: if GRT/DRT blows up, congestion-doctor skill takes over
   ▼
 GDS MERGE  (patched ORFS `make gds`) → full-chip 6_final.gds with block internals pulled in
   ▼
 SIGNOFF + FIGURE  (area-audit skill + die-figure skill)
      area/timing/power/DRC reports → comparison table → photoreal die figure + labels
```

Each arrow is a skill; each ⚠ is a **gate** where the agent stops for review (or, in
autonomous mode, applies the codified rule and logs it). Full detail:
[`docs/02_FLOW.md`](docs/02_FLOW.md).

## 7. The agent roster

Auto-EDA is designed for an **orchestrator + specialists** pattern. The orchestrator owns the
plan and the gates; it *spawns* specialists to do bounded, parallelizable work and report
back structured results. All roster definitions live in [`agents/`](agents/).

| agent | file | mandate | spawned how |
|---|---|---|---|
| **eda-orchestrator** | [eda-orchestrator.md](agents/eda-orchestrator.md) | owns the plan, the gates, the honesty doctrine; never routes itself | the top-level agent you talk to |
| **rtl-designer** | [rtl-designer.md](agents/rtl-designer.md) | writes/edits RTL, builds iverilog testbenches, proves bit-exactness | per block, when RTL changes |
| **pnr-engineer** | [pnr-engineer.md](agents/pnr-engineer.md) | runs ORFS block/chip flows, reads stage logs, owns config.mk/sdc | per block + per chip trial |
| **congestion-doctor** | [congestion-doctor.md](agents/congestion-doctor.md) | *only* job is routing/congestion recovery via the symptom→fix table | on GRT/DRT failure |
| **area-analyst** | [area-analyst.md](agents/area-analyst.md) | parses signoff reports, builds the comparison table, node-scales | at signoff |
| **baseline-researcher** | [baseline-researcher.md](agents/baseline-researcher.md) | reads related-work papers, extracts verbatim area/memory/freq/power | once, up front |
| **figure-artist** | [figure-artist.md](agents/figure-artist.md) | runs the GDS→die-photo pipeline, writes the disclosure caption | at the end |

**How to spawn agents for research (the pattern that matters most).** The single highest-
leverage agentic move in this flow is the **parallel research fan-out** for baselines. When
you need to place your design against the literature, you do *not* read six papers serially.
You spawn `baseline-researcher` once per paper, in parallel, each with the same structured
extraction schema ("pull on-chip memory in KB, chip area in mm² *with node*, core/unit count,
datatype, clock, power — verbatim, with a page reference, and mark anything you *derived* vs
*quoted*"). Each returns a row; the orchestrator assembles the table and the
`area-analyst` does the node normalization. This turns a day of PDF-reading into minutes and
— crucially — makes every number *traceable to a page*, which is what survives peer review.
The same fan-out pattern applies to **P&R trials** (§10): spawn N `pnr-engineer` instances on
N floorplan variants concurrently, and keep whichever routes 0-DRC smallest.
Details and the exact extraction schema: [`docs/04_PARALLELISM.md`](docs/04_PARALLELISM.md)
and [`agents/baseline-researcher.md`](agents/baseline-researcher.md).

## 8. The skills

Skills are the reusable procedures. Each is a directory under [`skills/`](skills/) with a
`SKILL.md` (frontmatter + body). They are written so an agent can load one and execute it
against a fresh design, but they read fine as human runbooks too.

| skill | what it does | key traps it encodes |
|---|---|---|
| [sram-planner](skills/sram-planner/SKILL.md) | map logical stores to SRAM macros (`plan_srams.py`) | halo + channel overhead of over-banking; binary GDSII stubs for `make gds` |
| [rtl-verify](skills/rtl-verify/SKILL.md) | iverilog testbench harness + VCD dump, bit-exact vs golden | folded/pipelined variants must be proven equivalent to their reference |
| [block-harden](skills/block-harden/SKILL.md) | take one block RTL → LEF+lib+GDS abstract | the layer treaty; obstruction verification; `MACRO_PLACE_HALO` |
| [chip-assemble](skills/chip-assemble/SKILL.md) | top synth + macro placement + full P&R | platform `=` overrides win; escaped odb names; packed flush-band floorplan |
| [congestion-doctor](skills/congestion-doctor/SKILL.md) | spatial DRC/congestion clustering + route recovery | spreading a macro array *worsens* congestion; don't starve layers; escape channels |
| [timing-doctor](skills/timing-doctor/SKILL.md) | OpenSTA path decomposition → Yosys RTL `file:line` (`sta_to_rtl.py`) | macro setup arcs vs wire RC vs Yosys `SYNTH_STRATEGY` vs true logic depth |
| [area-audit](skills/area-audit/SKILL.md) | out-of-band signoff audit + `VCD+SPEF` power + `booktabs` LaTeX | timestamp/SDC/macro integrity (`verify_signoff.py`); measured vs scaled split |
| [pnr-sweep](skills/pnr-sweep/SKILL.md) | `.odb` checkpoint branching + two-rung ASHA brackets | prune bad floorplans at `3_place`; kill diverging DRT early by explicit PGID |
| [die-figure](skills/die-figure/SKILL.md) | standalone GDS → photoreal die-shot (`render_die_shot.py`) | auto-detects 10× GDS scale; cached layer masks; mandatory disclosure caption |
| [node-port](skills/node-port/SKILL.md) | migrate the design to another open PDK (e.g. ASAP7) | re-harden every block; new SRAM abstracts; predictive-node caveat |
| [postmortem-distill](skills/postmortem-distill/SKILL.md) | diff failed vs 0-DRC runs into a new Hard Rule | capture physical root causes so no failure mode is paid for twice |

## 9. The hard rules

These are the traps that cost *days* the first time through. They are generalized and
collected in [`docs/03_HARD_RULES.md`](docs/03_HARD_RULES.md), with a symptom→fix
troubleshooting table. The five that matter most:

1. **Layer treaty.** Blocks obstruct only up to metalN; the chip PDN owns the top metals.
   Enforce it with a `PRE_GLOBAL_ROUTE_TCL` hook — floorplan-stage `set_routing_layers`
   does **not** persist to the route stages. Verify every block abstract's OBS layers
   *before* the chip consumes it.
2. **Platform plain-`=` variables beat design exports.** The PDK `config.mk` sets things
   like `MAX_ROUTING_LAYER` with a plain `=`, silently overriding your design config.
   Anything that *must* win goes on the **make command line**, not in the design config.
3. **Give slow logic its own clock domain.** Rarely-exercised logic — configuration, setup, a
   once-per-workload transform — does not need to close at the datapath clock. Trying to
   buffer-repair an unpipelined datapath whose logic depth exceeds the period grinds forever;
   buffers cannot fix depth. Put it in a slow domain and move on.
4. **Fight congestion with an escape channel + looser density, never by spreading the macro
   array or starving metal layers.** Spreading a regular array *lengthens* its fan-out nets and
   makes center congestion worse, measurably. Layer starvation diverges the detailed router
   into six figures of violations. Use the proven recipe + bounded iterations.
5. **Kill jobs by explicit PID only, after `ps`.** Pattern-kills match the operator's own
   shell or monitor. Detach long P&R with `setsid` / background tasks.

## 10. Parallelism

On a large host (the numbers here assume 64–128 cores), the strategy that makes agentic EDA
*fast*:

- **Blocks harden in parallel.** Independent block workdirs → all at once.
- **Config brackets, not serial loops.** When a knob is uncertain (die size, place density,
  escape-channel width), do **not** run one config, wait 5 hours, tweak, repeat. Launch a
  *bracket* of N variants into distinct workdirs concurrently and keep whichever routes
  0-DRC smallest. This is the single biggest wall-clock lever in the whole flow.
- **Thread the detailed route.** Detailed routing (TritonRoute) is the one embarrassingly
  parallel stage — pass `NUM_CORES`/`-threads` so it uses the cores you have. Global route
  is *not* parallel within a run; that is exactly why you bracket at the run level instead.
- **ORFS stage caching.** Unchanged blocks are skipped entirely. Change one block's RTL →
  clean only that block's workdir. Never blow away the whole tree.

Concrete scripts, the thread counts that stop scaling, and the fan-out schema:
[`docs/04_PARALLELISM.md`](docs/04_PARALLELISM.md) and
[`skills/pnr-sweep/SKILL.md`](skills/pnr-sweep/SKILL.md).

## 11. Area & measurement methodology

Hardware papers live and die on the area/memory/power comparison. Auto-EDA bakes in a
methodology *and* an honesty doctrine:

- **Report what you measured, at the node you measured it.** A FreePDK45 signoff gives you
  "X mm² @45 nm", not a scaled fantasy. Scaling to a finer node is reported *separately* and
  labeled as analytic, exactly as academic-signoff baselines do.
- **Normalize before you compare.** Area and on-chip memory per unit of compute are the
  numbers that transfer across designs of different sizes. Absolute mm² across weight classes
  (a small embedded part vs a datacenter one) is misleading.
- **Memory dominance is usually the class norm, not your weakness.** Memory-heavy dies commonly
  run 80–95% SRAM by area. Say so, and point at the comparable papers saying the same.
- **The honesty doctrine (non-negotiable).** Never silently improve a number. If SRAM is a
  conservative open estimate (OpenRAM) vs a foundry compiler, say so. If a figure uses a
  representative texture for black-box macro interiors, the caption discloses it. If the
  clock is below the baselines' at a finer node, state the gap and why.
  The credibility of the *whole* result rests on the numbers you *don't* fudge.

Full methodology, the comparison-table template, and node-scaling factors:
[`docs/05_AREA_METHODOLOGY.md`](docs/05_AREA_METHODOLOGY.md).

## 12. The figure pipeline

Reviewers remember the die shot. Auto-EDA produces a photoreal "die-photograph" composite
**from the real routed GDS** — not an illustration. The pipeline:

```
6_final.gds → strip TEXT + draw representative SRAM interiors → render 14 per-layer masks
   (KLayout) → screen-blend with per-layer color/alpha + photo optics (iridescence,
   specular, grain, crushed blacks) → halo labels → fig_die.png
```

It is fully decoupled from P&R (re-render in minutes, no re-route), and it is **honest**:
all logic, routing, PDN, and outlines are the real routed geometry; only black-box macro
interiors, density fill, and the seal ring are representative — and the caption says so.
The 10×-GDS-coordinate quirk and the five rendering pitfalls are documented so you don't
rediscover them. See [`docs/06_FIGURES.md`](docs/06_FIGURES.md) and
[`skills/die-figure/SKILL.md`](skills/die-figure/SKILL.md).

## 13. The agent's operating loop

**What the agent is actually doing** — its plan, its loops, and its goals. The orchestrator
runs this loop ([`agents/eda-orchestrator.md`](agents/eda-orchestrator.md) is the full spec):

```
GOAL: a DRC-clean, routed GDS of <design> at <node>, minimizing <objective>,
      with a defensible area/power comparison and a publication figure — all
      reproducible from RTL with one command, using only free tools.

PLAN (the standing plan; the agent re-derives the next action from this each turn):
  0. INTAKE   — read the RTL, identify blocks, the memory hierarchy, the clock(s),
                the objective, and the target node. Write a frozen-config skeleton.
  1. VERIFY   — rtl-verify every functional block bit-exact vs a golden model.
  2. HARDEN   — block-harden each block in PARALLEL; gate on the layer treaty.
  3. ASSEMBLE — chip-assemble: top synth, macro placement (assert it fits the die).
  4. ROUTE    — run P&R. On congestion, HAND OFF to congestion-doctor. If a knob
                is uncertain, BRACKET (pnr-sweep) instead of guessing serially.
  5. SIGNOFF  — area-audit: reports → comparison table (baseline-researcher feeds it).
  6. FIGURE   — die-figure: photoreal render + disclosure caption.
  7. FREEZE   — write the one-command rebuild + build log; record the final numbers.

LOOPS (nested):
  • inner  (minutes): edit config → run one stage → read log → fix → re-run.
  • trial  (hours):   bracket of N P&R variants in parallel → pick smallest 0-DRC.
  • design (days):    a design change (refold a block, re-bank memory) → re-verify
                       → re-harden affected blocks → re-assemble. Gated on approval
                       because it can change functional behavior (reproducibility rule).

GATES (where the agent STOPS for a human, or logs a codified decision in autonomous mode):
  G1 block abstracts pass the layer-treaty OBS check
  G2 macro placement asserts all instances and fits the die
  G3 route reaches 0 DRC (or the agent reports the smallest achieved + why)
  G4 area lands in-family with the baselines (or explains the honest difference)
  G5 figure caption discloses every representative structure

NON-NEGOTIABLES:
  • Reproducibility first — never change functional behavior without approval + a
    regression check. Results must be stable across runs.
  • Honesty doctrine (§11) — never silently fudge a number; disclose the representative.
  • Kill discipline — explicit PID only.
```

The agent is **not** trying to be creative about the design; it is trying to be *relentless and
correct* about physical closure and *honest* about measurement. The design is the human's;
execution, recovery, and bookkeeping are the agent's.

## 14. Quickstart

### Zero-install browser & cloud entry points

- **Inspect real 14-layer routed silicon in 1 click (no install):** [**Open the WebGL GDSII Mask Explorer**](https://amir-ghz.github.io/Auto-EDA/viewer/) (`eyeriss_168pe` 195-macro array + `tiny_systolic_npu` 12-macro starter NPU).
- **Launch a pre-configured cloud terminal in 1 click:** [**Open in GitHub Codespaces**](https://codespaces.new/amir-ghz/Auto-EDA?quickstart=1) (`.devcontainer/devcontainer.json` pre-installs `iverilog`, `yosys`, `klayout`, `numpy`, `Pillow`, and verifies `auto_eda_mcp.py`).

### Local CLI & coding-agent setup

```bash
git clone https://github.com/amir-ghz/Auto-EDA.git
cd Auto-EDA

# 1. Verify your container + simulator stack and extract the patched ORFS flow:
bash scripts/bootstrap_toolchain.sh --check --sif /path/to/orfs.sif

# 2. Run the complete 45 nm worked example end-to-end (~2.5 min -> 0-DRC GDS + die shot):
ORFS_SIF=/path/to/orfs.sif bash examples/tiny_systolic_npu/build_all.sh

# 3. Reproduce the 195-macro 168-PE MIT Eyeriss replication:
ORFS_SIF=/path/to/orfs.sif NUM_CORES=128 bash examples/eyeriss_168pe/build_all.sh

# 4. Render a photorealistic die shot standalone from ANY routed GDSII (NanGate45/ASAP7/Sky130/GF180/IHP):
python3 scripts/render_die_shot.py my_chip.gds -o fig_die.png --pdk sky130 --palette nv-dark

# 5. Connect your coding agent in one command (zero pip dependencies):
claude mcp add auto-eda -- python3 "$(pwd)/scripts/auto_eda_mcp.py"
#    • Claude Code skills/agents: .claude-plugin/plugin.json
#    • Codex / Cursor / Gemini CLI / Antigravity: AGENTS.md + skills/*/SKILL.md auto-load
```

### Reusable GitHub Action (`action.yml`)

Render a GDSII die figure + Honesty Disclosure summary automatically in any TinyTapeout, OpenLane, LibreLane, or ORFS pull request:

```yaml
- uses: amir-ghz/Auto-EDA@main
  with:
    gds: results/6_final.gds
    pdk: sky130
    palette: nv-dark
```

## 15. Repository layout

```
Auto-EDA/
├── README.md                      ← you are here
├── AGENTS.md                      operating instructions for Codex / Cursor / Antigravity
├── LICENSE                        Auto-EDA Attribution License (credit + copyright required)
├── CITATION.cff                   how to cite Auto-EDA
├── CONTRIBUTING.md
├── action.yml                     reusable GitHub Action for GDSII die-shot rendering
├── .github/workflows/             CI regression suite (ci.yml) + Project Pages deploy (pages.yml)
├── .claude-plugin/plugin.json     installable Claude Code plugin manifest
├── docs/                          philosophy, toolchain, flow, 13 hard rules, parallelism, area, figures, worked guide
├── skills/                        11 reusable procedures (SKILL.md each)
├── agents/                        7 specialist role definitions spawned by eda-orchestrator
├── templates/                     parameterized config.mk / sdc / M6 leaf PDN / tapcell / run_*.sh / patch
├── scripts/                       17 deterministic CLI tools (incl. WebGL viewer & docs builder) + stdio MCP server
└── examples/
    ├── example_floorplan.json     generic 3-band floorplan spec
    ├── example_bracket.json       ASHA early-stopping bracket spec for bracket_runner.py
    ├── tiny_systolic_npu/         fast ~2.5-min 45 nm hierarchical NPU (12 macros → 0-DRC GDS)
    └── eyeriss_168pe/             195-macro MIT Eyeriss (JSSC 2017) replication (168 PEs, 108 KB GLB, 0 DRC)
```

## 16. Roadmap

Auto-EDA is meant to *improve itself* as it is used. The self-improvement loop: every time
the flow hits a new failure mode, [`postmortem-distill`](skills/postmortem-distill/SKILL.md)
diffs the failing and clean workdirs into `docs/03_HARD_RULES.md` and the relevant skill — so
the next design never rediscovers it. Concrete status & next steps:

- **[x] A fully open worked example** — [`examples/tiny_systolic_npu/`](examples/tiny_systolic_npu/)
  ships complete RTL, bit-exact testbenches, hierarchical hardening, and 1-command 0-DRC closure.
- **[x] Literature-scale accelerator replication** — [`examples/eyeriss_168pe/`](examples/eyeriss_168pe/)
  replicates MIT Eyeriss (`12×14 = 168` PEs, `108 KB` GLB, `64b` RLC) to **0 DRC** within `-0.18%` of
  published `65 nm`-equivalent core area and `+1.51%` of published logic gate count, distilling
  Hard Rules 11–13.
- **[x] SRAM banking & consolidation planner** — [`scripts/plan_srams.py`](scripts/plan_srams.py)
  quantifies halo/channel overhead, generates Verilog wrappers, and writes binary GDSII stubs.
- **[x] Two-rung ASHA bracket orchestrator + `.odb` branching** — [`scripts/bracket_runner.py`](scripts/bracket_runner.py)
  and [`scripts/branch_from_odb.py`](scripts/branch_from_odb.py).
- **[x] Workload-driven `VCD + SPEF` power & out-of-band signoff audit** — [`scripts/vcd_power.py`](scripts/vcd_power.py)
  and [`scripts/verify_signoff.py`](scripts/verify_signoff.py).
- **[ ] ASAP7 node-port validated end-to-end** — turn the analytic advanced-node scaling
  into a real routed layout on `tiny_systolic_npu`.
- **[ ] More PDKs** — sky130 real-fab target for a tapeout flex; gf180.

## 17. Honesty & limitations

Read this before you cite anything Auto-EDA produces.

- **Open-tool signoff ≠ commercial silicon.** FreePDK45 + OpenROAD + OpenRAM is an
  *academic-signoff* tier — the same tier as most academic hardware papers — not a taped-out
  foundry part. OpenRAM's SRAM density is conservative vs a foundry compiler — say so every time.
- **Predictive nodes are predictive.** ASAP7 (7 nm) is a *predictive* PDK, and it ships no
  SRAM compiler — SRAM stays a black-box estimate there. A routed ASAP7 layout upgrades your
  claim from "analytically scaled" to "routed at a scaled node," but the SRAM is still an
  estimate. Don't oversell it.
- **No FPGA implementation flow.** Vendor synthesis and place-and-route are out of scope; see
  the scope note above for which parts still apply to FPGA work.
- **Figures disclose the representative.** Black-box macro interiors, density fill, and seal
  rings in the die shot are representative textures; all logic/routing/PDN/outline is real.
- **The agent is an operator, not a designer.** Auto-EDA closes and measures *your* design.
  It does not invent it. The interesting research is still yours.
- **Reproducibility is a hard constraint, not a nice-to-have.** The flow refuses to change
  functional behavior without an explicit regression check, because a paper's results have to
  be stable across runs.

## 18. Related work & references

Auto-EDA builds on the open-source VLSI ecosystem and complements recent research on modular
physical-design generators and LLM-driven EDA workflows (full comparison table in
[`docs/08_RELATED_WORK.md`](docs/08_RELATED_WORK.md)):

- **Benchmark architecture replicated in [`examples/eyeriss_168pe/`](examples/eyeriss_168pe/):**
  - Y.-H. Chen, T. Krishna, J. S. Emer, and V. Sze, *"Eyeriss: An Energy-Efficient Reconfigurable Accelerator for Deep Convolutional Neural Networks,"* **IEEE JSSC**, vol. 52, no. 1, pp. 127–138, Jan. 2017 ([`10.1109/JSSC.2016.2616357`](https://doi.org/10.1109/JSSC.2016.2616357)).
  - Y.-H. Chen, J. Emer, and V. Sze, *"Eyeriss: A Spatial Architecture for Energy-Efficient Dataflow for Convolutional Neural Networks,"* **ACM/IEEE ISCA**, 2016, pp. 367–379 ([`10.1145/3007787.3001177`](https://doi.org/10.1145/3007787.3001177)).
- **Open-source silicon stack & PDKs:**
  - **OpenROAD:** T. Ajayi *et al.*, *"Toward an Open-Source Digital Flow: First Learnings from the OpenROAD Project,"* **ACM/IEEE DAC**, 2019 ([`10.1145/3316781.3326334`](https://doi.org/10.1145/3316781.3326334)).
  - **Yosys:** C. Wolf, J. Glaser, and J. Kepler, *"Yosys — A Free Verilog Synthesis Suite,"* **Austrochip**, 2013.
  - **OpenRAM:** M. R. Guthaus *et al.*, *"OpenRAM: An Open-Source Memory Compiler,"* **IEEE/ACM ICCAD**, 2016 ([`10.1145/2966986.2980098`](https://doi.org/10.1145/2966986.2980098)).
  - **FreePDK45 & ASAP7:** J. E. Stine *et al.*, *"FreePDK: An Open-Source Variation-Aware Design Kit,"* **IEEE MSE**, 2007 ([`10.1109/MSE.2007.44`](https://doi.org/10.1109/MSE.2007.44)); L. T. Clark *et al.*, *"ASAP7: A 7-nm FinFET Predictive Process Design Kit,"* **Microelectronics Journal**, vol. 53, pp. 105–115, 2016 ([`10.1016/j.mejo.2016.04.006`](https://doi.org/10.1016/j.mejo.2016.04.006)).
- **Modular physical-design flows & agentic EDA systems:**
  - **mflowgen (Stanford) & Hammer (UC Berkeley):** C. Torng *et al.*, **DAC 2022** ([`10.1145/3489517.3530633`](https://doi.org/10.1145/3489517.3530633)); H. Liew *et al.*, **DAC 2022** ([`10.1145/3489517.3530672`](https://doi.org/10.1145/3489517.3530672)).
  - **ChatEDA (CUHK):** H. Wu, Z. He *et al.*, *"ChatEDA: A Large Language Model Powered Autonomous Agent for EDA,"* **IEEE TCAD**, vol. 43, no. 10, pp. 3184–3197, Oct. 2024 ([`10.1109/TCAD.2024.3383347`](https://doi.org/10.1109/TCAD.2024.3383347)).
  - **ORFS-agent & AuDoPEDA (UC San Diego):** A. Ghose, A. B. Kahng, S. Kundu, and Z. Wang, **arXiv:2506.08332** ([link](https://arxiv.org/abs/2506.08332)); A. Ghose, J. Jang, A. B. Kahng, and J. Lee, **arXiv:2601.06268** ([link](https://arxiv.org/abs/2601.06268)).
  - **MCP4EDA & ASIC-Agent:** Y. Wang *et al.*, **arXiv:2507.19570** ([link](https://arxiv.org/abs/2507.19570)); A. Allam *et al.*, **arXiv:2508.15940** ([link](https://arxiv.org/abs/2508.15940)).
  - **CHIA (UC Berkeley) & FluxEDA / FluxBench:** E. Cui *et al.*, **arXiv:2606.27350** ([link](https://arxiv.org/abs/2606.27350)); J. Deng *et al.*, **arXiv:2607.17528** ([link](https://arxiv.org/abs/2607.17528)).

## 19. License & citing

**Copyright © 2026 Amir Ghazizadeh. All rights reserved.**

Auto-EDA is released under the **Auto-EDA Attribution License** (see [`LICENSE`](LICENSE)) — a
permissive, source-available license modeled on BSD-3-Clause with a **mandatory attribution
clause**. In plain terms:

- You may use, copy, modify, and redistribute it, including in research and commercial work.
- **You must give visible credit** to Amir Ghazizadeh and link back to this repository
  (`https://github.com/amir-ghz/Auto-EDA`) in any use, derivative, publication, or product
  that incorporates Auto-EDA or a substantial part of it.
- **You must retain the copyright notice** and this license in all copies and derivatives.
- Academic use must cite it (see the citation block in [`LICENSE`](LICENSE) / `CITATION.cff`).

The copyright and authorship of Auto-EDA are mine; the attribution requirement is not optional.
The methodology and its provenance are documented in
[`docs/00_PHILOSOPHY.md`](docs/00_PHILOSOPHY.md).

---

*Auto-EDA turns a real, DRC-clean, open-tool RTL→GDS build into a reusable agentic workflow.
It exists so a researcher can spend their time on the design — and let the agent grind the
physical implementation.*
