# 09 — How it works: the framework, the agents, and the operating loop

**In plain terms.** Turning hardware design code into a chip layout is a long chain of tool
runs. Each run has dozens of settings, takes minutes to hours, and fails in ways that are only
diagnosable by reading long logs. Auto-EDA splits that chain into small, written-down
procedures (*skills*), assigns them to specialist AI-agent roles (*agents*), backs them with
deterministic helper programs (*scripts*), and stops at five fixed checkpoints (*gates*) where a
human approves the result before the next expensive step. This chapter describes each of those
pieces and how they fit together.

Terms used throughout (full list in [GLOSSARY.md](GLOSSARY.md)):

- **RTL** (Register-Transfer Level): the hardware design code, e.g. Verilog.
- **GDSII / GDS**: the final layout file a chip factory manufactures from.
- **PDK** (process design kit): the rulebook and standard-cell library for one manufacturing
  process, e.g. FreePDK45 / NanGate45 at 45 nm.
- **Place and route (P&R)**: positioning every logic cell on the die and drawing the metal
  wires between them.
- **Macro**: a pre-built block placed as one unit, e.g. an SRAM memory or a hardened processing
  element.
- **Hardening a block**: running one block through P&R by itself and saving a compact
  *abstract* of it (LEF outline + Liberty `.lib` timing model + GDS geometry), so the full chip
  can treat it as a macro.
- **DRC** (design-rule check): the process's geometric rules (minimum widths, spacings). Here,
  "0 violations" is the count from OpenROAD's detailed router for the open 45 nm kit; see the
  [README limitations](../README.md#honesty-and-limitations) for what is and is not checked.
- **ORFS** (OpenROAD-Flow-Scripts): the Makefile pipeline that drives the open-source OpenROAD
  P&R tool through its stages.
- **Congestion**: more wires wanting to pass through a region than there are routing tracks.
  The main reason large P&R runs fail.
- **WNS** (worst negative slack): how far the slowest path misses (negative) or beats
  (positive) the target clock period.

---

## 1. Why this exists

A cycle-accurate simulator cannot answer the questions a hardware reviewer asks first: what is
the area, does it meet the clock, could it be built? Answering them requires physical design,
which has traditionally needed a commercial PDK, a commercial tool licence, and a
physical-design skill set that is not what the research is about. So most researchers stop at
"here is my simulator" and report analytic estimates.

What stands in the way is not compute. It is that physical design is a long grind: hours of
reading tool logs, a single wrong variable quietly breaking a stage three hours downstream,
multi-hour routes that fail on one setting and must be re-run, and bookkeeping so the result
reproduces months later.

Two things changed at roughly the same time. The open toolchain (Yosys for synthesis, OpenROAD
for P&R, KLayout for layout viewing and checks) became capable of taking real RTL to a routed,
0-violation layout with no NDA and no licence server. And LLM coding agents became good at the
work physical design consists of: reading error output, matching it to a known failure mode,
editing a config, re-running, and doing that across many trials without losing the thread.

## 2. The thesis

Getting a custom digital design to a real layout is gated by **operator bandwidth**, not by
compute or secret tool knowledge. The flow is long-latency, log-heavy, setting-dense,
failure-mode-repetitive, and parallelizable across trials. An LLM agent handles that profile
well if it is given:

- **the tools** (one reproducible container image),
- **the procedures** (skills: "how to harden a block", "how to diagnose congestion"),
- **the hard-won rules** (the traps that cost days the first time; [03_HARD_RULES.md](03_HARD_RULES.md)), and
- **a machine big enough to run trials in parallel** instead of one after another.

The claim is not "AI designs chips." The claim is: **an AI agent can operate the open
physical-design flow end to end, recover from its own failures using a written troubleshooting
map, and use parallelism to turn a week of serial trial-and-error into an afternoon of
concurrent trials**, while a human reviews at a small number of defined gates.

The agent is not trying to be creative about the design. It is trying to be persistent and
correct about physical closure and honest about measurement. The design is the human's;
execution, recovery, and bookkeeping are the agent's.

## 3. What "done" looks like

A finished run produces, for your design:

| artifact | what it is |
|---|---|
| `*_final.gds` | the merged, routed layout with 0 design-rule violations (real geometry, block internals included) |
| `*_final.def / .odb / .spef` | placed-and-routed database plus extracted wire parasitics (SPEF) for final timing analysis |
| signoff reports | area, timing (WNS / TNS, worst and total negative slack), power, design-rule violation count, wirelength, utilization |
| area/memory comparison table | your design vs published designs in its class, same node, measured and scaled numbers kept apart |
| publication die figure | photoreal die-shot composite rendered from the real GDS, with a disclosure caption |
| reproducibility bundle | frozen configs, one-command rebuild scripts, build log |

The target: **0 design-rule violations, a fully routed 45 nm die, free tools only, rebuildable
from RTL with one command.**

## 4. The human states intent, the agent runs the loop

The human does not touch tool settings directly. The interaction is:

```
HUMAN: "Here is my RTL. Target 45 nm, minimize area. These modules should
        become hard macros; here is the memory hierarchy and the clocking."
   │
   ▼
AGENT plans → verifies RTL (iverilog) → hardens each block (ORFS) →
       assembles the chip → routes it → when congestion blows up, it
       reads the global/detailed-route logs, matches the symptom to the rule
       table, applies the fix, and re-runs → measures area/timing → renders the figure.
   │
   ▼  (agent pauses at GATES for human sign-off)
HUMAN reviews: "block abstracts keep to their metal layers ✓", "die fits ✓",
       "0 design-rule violations ✓", "area is in-family with the baselines ✓" → ship.
```

The agent's autonomy is bounded by the gates (§9) and by the honesty doctrine
([05_AREA_METHODOLOGY.md](05_AREA_METHODOLOGY.md)): it must never silently improve a number, and
it must disclose anything representative, such as black-box SRAM interiors in a figure.

## 5. Architecture of the framework

Auto-EDA has five layers. Each is a directory in the repo.

```
┌──────────────────────────────────────────────────────────────────────┐
│  AGENTS  (agents/*.md)                                                 │
│  Roles the orchestrator spawns: rtl-designer, pnr-engineer,           │
│  congestion-doctor, area-analyst, baseline-researcher, figure-artist. │
│  Each is a system prompt + tool set + when-to-use.                    │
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
│  TEMPLATES + EXAMPLES  (templates/*, examples/*)                       │
│  Parameterized config.mk, constraint.sdc, run_block.sh, run_chip.sh,   │
│  orfs_recover_power.patch, plus runnable 45 nm reference designs.      │
├──────────────────────────────────────────────────────────────────────┤
│  RULES + DOCS  (docs/*, AGENTS.md)                                     │
│  Philosophy, toolchain, flow, the hard rules, parallelism strategy,    │
│  area methodology, and the figure pipeline.                            │
└──────────────────────────────────────────────────────────────────────┘
```

**Why this shape.** Skills and agents are portable across LLM coding harnesses. The skills use
the `SKILL.md` format read by **Claude Code** ([plugin manifest](../.claude-plugin/plugin.json)),
and by **Codex**, **Cursor**, **Gemini CLI**, and **Antigravity** via [AGENTS.md](../AGENTS.md).
Every helper in `scripts/` is also exposed as a tool over MCP (Model Context Protocol, the
standard way coding agents call external tools) by [auto_eda_mcp.py](../scripts/auto_eda_mcp.py),
with zero pip dependencies. Everything remains plain Markdown, shell, Tcl, and Python, so a
human can follow the same procedures by hand.

## 6. The flow: hierarchical block → chip

The flow is **hierarchical**: harden each repeated block on its own, save its abstract, then
assemble the chip from those abstracts. This is the largest runtime and closure win: a block's
internals are never re-routed when the floorplan changes, and blocks harden in parallel.

```
 RTL (rtl/*.v)
   │  ── rtl-verify skill: iverilog testbenches, bit-exact vs a golden model
   ▼
 BLOCK HARDEN  (block-harden skill → ORFS synth→place→CTS→route→generate_abstract)
   │  one workdir per block; each emits  block.lef + block_typ.lib + 6_final.gds
   │  ⚠ LAYER TREATY GATE: block obstructions must stay ≤ metalN so the chip power grid owns the top metals
   ▼
 CHIP ASSEMBLE  (chip-assemble skill → run_chip.sh)
   │  yosys synth of the top (fabric + block black-boxes)
   │  macro-placement generator → packed, asserted placement
   │  ORFS floorplan → PDN → global place → CTS → global route → detailed route
   │  ⚠ CONGESTION GATE: if global/detailed routing blows up, congestion-doctor takes over
   ▼
 GDS MERGE  (patched ORFS `make gds`) → full-chip 6_final.gds with block internals pulled in
   ▼
 SIGNOFF + FIGURE  (area-audit skill + die-figure skill)
      area/timing/power/DRC reports → comparison table → photoreal die figure + labels
```

CTS = clock-tree synthesis (building the clock distribution network). PDN = power-delivery
network (the metal grid carrying supply voltage). Each arrow is a skill; each ⚠ is a gate where
the agent stops for review, or in autonomous mode applies the written rule and logs it. Full
stage-by-stage detail: [02_FLOW.md](02_FLOW.md).

## 7. The agent roster

Auto-EDA uses an **orchestrator + specialists** pattern. The orchestrator owns the plan and the
gates; it spawns specialists for bounded, parallelizable work that report back structured
results. Definitions live in [agents/](../agents/).

| agent | file | mandate | spawned |
|---|---|---|---|
| **eda-orchestrator** | [eda-orchestrator.md](../agents/eda-orchestrator.md) | owns the plan, the gates, the honesty doctrine; never routes itself | the top-level agent you talk to |
| **rtl-designer** | [rtl-designer.md](../agents/rtl-designer.md) | writes/edits RTL, builds iverilog testbenches, proves bit-exactness | per block, when RTL changes |
| **pnr-engineer** | [pnr-engineer.md](../agents/pnr-engineer.md) | runs ORFS block/chip flows, reads stage logs, owns `config.mk` / `.sdc` | per block and per chip trial |
| **congestion-doctor** | [congestion-doctor.md](../agents/congestion-doctor.md) | only job is routing/congestion recovery via the symptom→fix table | on global/detailed route failure |
| **area-analyst** | [area-analyst.md](../agents/area-analyst.md) | parses signoff reports, builds the comparison table, node-scales | at signoff |
| **baseline-researcher** | [baseline-researcher.md](../agents/baseline-researcher.md) | reads related-work papers, extracts verbatim area/memory/frequency/power | once, up front |
| **figure-artist** | [figure-artist.md](../agents/figure-artist.md) | runs the GDS → die-photo pipeline, writes the disclosure caption | at the end |

### The research fan-out

The most useful fan-out in the flow is the **parallel research fan-out** for
baselines. To place a design against the literature, do not read six papers serially. Spawn
`baseline-researcher` once per paper, in parallel, each with the same extraction schema: "pull
on-chip memory in KB, chip area in mm² *with node*, core/unit count, datatype, clock, power,
verbatim, with a page reference, and mark anything *derived* vs *quoted*." Each returns a row;
the orchestrator assembles the table and `area-analyst` does the node normalization. A day of
PDF reading becomes minutes, and every number is traceable to a page.

The same fan-out applies to P&R trials (§10): spawn N `pnr-engineer` instances on N floorplan
variants concurrently and keep whichever routes with 0 violations in the smallest area. Exact
schema: [04_PARALLELISM.md](04_PARALLELISM.md) and
[baseline-researcher.md](../agents/baseline-researcher.md).

## 8. The skills

Skills are the reusable procedures. Each is a directory under [skills/](../skills/) with a
`SKILL.md` (frontmatter + body). An agent can load one and execute it on a fresh design; a
human can read it as a runbook.

| skill | what it does | key traps it encodes |
|---|---|---|
| [sram-planner](../skills/sram-planner/SKILL.md) | map logical memories to SRAM macros (`plan_srams.py`) | halo + channel overhead of over-banking; binary GDSII stubs for `make gds` |
| [rtl-verify](../skills/rtl-verify/SKILL.md) | iverilog testbench harness + VCD waveform dump, bit-exact vs golden model | folded/pipelined variants must be proven equivalent to their reference |
| [block-harden](../skills/block-harden/SKILL.md) | take one block's RTL → LEF + lib + GDS abstract | the layer treaty; obstruction verification; `MACRO_PLACE_HALO` |
| [chip-assemble](../skills/chip-assemble/SKILL.md) | top-level synthesis + macro placement + full P&R | platform `=` overrides win; escaped odb names; packed flush-band floorplan |
| [congestion-doctor](../skills/congestion-doctor/SKILL.md) | spatial clustering of violations/congestion + route recovery | spreading a macro array *worsens* congestion; don't starve layers; escape channels |
| [timing-doctor](../skills/timing-doctor/SKILL.md) | OpenSTA (open static timing analysis) path breakdown → RTL `file:line` (`sta_to_rtl.py`) | macro setup arcs vs wire RC vs Yosys `SYNTH_STRATEGY` vs true logic depth |
| [area-audit](../skills/area-audit/SKILL.md) | independent signoff audit + VCD + SPEF power + `booktabs` LaTeX | timestamp/SDC/macro integrity (`verify_signoff.py`); measured vs scaled split |
| [pnr-sweep](../skills/pnr-sweep/SKILL.md) | `.odb` checkpoint branching + two-rung ASHA (asynchronous successive halving) early-stopping brackets | prune bad floorplans at `3_place`; kill diverging detailed routes early by explicit process group |
| [die-figure](../skills/die-figure/SKILL.md) | standalone GDS → photoreal die shot (`render_die_shot.py`) | auto-detects 10× GDS scale; cached layer masks; mandatory disclosure caption |
| [node-port](../skills/node-port/SKILL.md) | migrate the design to another open PDK (e.g. ASAP7) | re-harden every block; new SRAM abstracts; predictive-node caveat |
| [postmortem-distill](../skills/postmortem-distill/SKILL.md) | diff a failed run against a clean run into a new hard rule | capture physical root causes so no failure mode is paid for twice |

### The scripts behind the skills

Deterministic command-line tools in [scripts/](../scripts/), each also exposed over MCP:

- `orfs_digest.py`: compact METRICS2.1 + router-iteration digest of an ORFS workdir.
- `branch_from_odb.py`: branch a new trial from a saved `.odb` checkpoint instead of re-running upstream stages.
- `bracket_runner.py`: two-rung ASHA (asynchronous successive halving) early-stopping brackets of P&R variants.
- `drc_spatial_digest.py`: spatial clustering of design-rule violations / congestion + 2D heatmaps.
- `sta_to_rtl.py`: map OpenSTA critical paths back to RTL source lines.
- `plan_srams.py`: SRAM banking/consolidation, Verilog wrappers, binary GDSII stubs.
- `verify_obs_treaty.py`: check a block abstract's obstruction layers (Gate G1).
- `gen_macro_placement.py`: packed, asserted macro placement + tapcell Tcl (Gate G2).
- `vcd_power.py`: workload-driven post-route power from VCD + SPEF.
- `verify_signoff.py`: independent signoff audit (timestamps, SDC, macro count, 0 violations) + SHA-256 certificate.
- `area_report.py`: measured area/timing/power extraction, `--emit-latex` for `booktabs` tables.
- `render_die_shot.py`: photoreal die figure from any routed GDS (`nv-dark`, `gold`, `blueprint` palettes).
- `postmortem_distill.py`: diff a failed vs clean run into a candidate hard rule.
- `bootstrap_toolchain.sh`: verify the container + simulator stack and extract the patched ORFS flow.
- `export_web_viewer.py`, `build_docs_site.py`: the browser layer viewer and the documentation site.
- `auto_eda_mcp.py`: zero-dependency stdio MCP server exposing all of the above.

A reusable GitHub Action ([action.yml](../action.yml)) renders a die figure and disclosure
summary from any routed GDS in a pull request (TinyTapeout, OpenLane, LibreLane, ORFS):

```yaml
- uses: amir-ghz/Auto-EDA@main
  with:
    gds: results/6_final.gds
    pdk: sky130
    palette: nv-dark
```

## 9. The agent's operating loop

The orchestrator runs this loop ([eda-orchestrator.md](../agents/eda-orchestrator.md) is the full
spec):

```
GOAL: a routed GDS of <design> at <node> with 0 design-rule violations, minimizing
      <objective>, with a defensible area/power comparison and a publication figure,
      all reproducible from RTL with one command, using only free tools.

PLAN (the standing plan; the agent re-derives the next action from this each turn):
  0. INTAKE   — read the RTL, identify blocks, the memory hierarchy, the clock(s),
                the objective, and the target node. Write a frozen-config skeleton.
  1. VERIFY   — rtl-verify every functional block bit-exact vs a golden model.
  2. HARDEN   — block-harden each block in PARALLEL; gate on the layer treaty.
  3. ASSEMBLE — chip-assemble: top synth, macro placement (assert it fits the die).
  4. ROUTE    — run P&R. On congestion, HAND OFF to congestion-doctor. If a setting
                is uncertain, BRACKET (pnr-sweep) instead of guessing serially.
  5. SIGNOFF  — area-audit: reports → comparison table (baseline-researcher feeds it).
  6. FIGURE   — die-figure: photoreal render + disclosure caption.
  7. FREEZE   — write the one-command rebuild + build log; record the final numbers.

LOOPS (nested):
  • inner  (minutes): edit config → run one stage → read log → fix → re-run.
  • trial  (hours):   bracket of N P&R variants in parallel → pick smallest 0-violation result.
  • design (days):    a design change (refold a block, re-bank memory) → re-verify
                       → re-harden affected blocks → re-assemble. Gated on approval
                       because it can change functional behavior (reproducibility rule).

GATES (where the agent STOPS for a human, or logs a codified decision in autonomous mode):
  G1 block abstracts pass the layer-treaty obstruction check
  G2 macro placement asserts all instances and fits the die
  G3 route reaches 0 design-rule violations (or the agent reports the best achieved + why)
  G4 area lands in-family with the baselines (or explains the honest difference)
  G5 figure caption discloses every representative structure

NON-NEGOTIABLES:
  • Reproducibility first — never change functional behavior without approval + a
    regression check. Results must be stable across runs.
  • Honesty doctrine — never silently improve a number; disclose the representative.
  • Kill discipline — terminate jobs by explicit process ID only.
```

Why gates rather than full autonomy: [00_PHILOSOPHY.md](00_PHILOSOPHY.md).

## 10. Parallelism

On a large host (64–128 cores assumed), four rules make the flow fast:

- **Blocks harden in parallel.** Independent block workdirs run at once.
- **Config brackets, not serial loops.** When a setting is uncertain (die size, placement
  density, escape-channel width), do not run one config, wait five hours, tweak, repeat. Launch
  a bracket of N variants into separate workdirs concurrently and keep whichever routes with 0
  violations in the smallest area. This is the largest wall-clock lever in the flow.
- **Thread the detailed route.** Detailed routing (TritonRoute) is the one stage that scales
  with cores; pass `NUM_CORES` / `-threads`. Global routing does not parallelize within a run,
  which is why bracketing happens at the run level.
- **Use ORFS stage caching.** Unchanged blocks are skipped. Change one block's RTL, clean only
  that block's workdir; never delete the whole tree.

Scripts, thread counts where scaling stops, and the fan-out schema:
[04_PARALLELISM.md](04_PARALLELISM.md) and [pnr-sweep/SKILL.md](../skills/pnr-sweep/SKILL.md).

## 11. Where the rest lives

| topic | chapter |
|---|---|
| the 13 hard rules and the symptom → fix table (`PDN-0006`, `PDN-0179` slivers, `tapcell` ignoring `MACRO_PLACE_HALO`, the `metal6` leaf-layer cap on large arrays, `MPL-0020`, `GRT-0118`, silent platform variable overrides, router divergence, the 10× GDS scale quirk) | [03_HARD_RULES.md](03_HARD_RULES.md) |
| tool versions, the container image, the one flow patch | [01_TOOLCHAIN.md](01_TOOLCHAIN.md) |
| area/memory/power comparison method, node scaling, honesty doctrine | [05_AREA_METHODOLOGY.md](05_AREA_METHODOLOGY.md) |
| die-figure pipeline and disclosure caption | [06_FIGURES.md](06_FIGURES.md) |
| step-by-step operator walkthrough (tiny NPU, then Eyeriss) | [07_WORKED_EXAMPLE.md](07_WORKED_EXAMPLE.md) |

The five hard rules that matter most, in one line each:

1. **Layer treaty.** Blocks obstruct only up to metalN; the chip power grid owns the top metals.
   Enforce it with a `PRE_GLOBAL_ROUTE_TCL` hook and verify every abstract before the chip uses it.
2. **Platform plain-`=` variables beat design exports.** Anything that must win goes on the
   `make` command line, not in the design config.
3. **Give slow logic its own clock domain.** Buffers cannot fix logic depth.
4. **Fight congestion with an escape channel and looser density**, never by spreading the macro
   array or starving metal layers.
5. **Kill jobs by explicit PID only, after `ps`.** Pattern-kills match the operator's own shell.

## 12. Scope

The physical-design half targets **ASIC** flows through ORFS and open PDKs (FreePDK45 /
NanGate45 by default; sky130, gf180, ASAP7 via the `node-port` skill). There is no FPGA
implementation flow; vendor place and route is a different toolchain. The toolchain-agnostic
parts apply to any synthesizable RTL, including FPGA work: the RTL equivalence discipline
(`rtl-verify`), the parallel-bracket search strategy, the measurement honesty doctrine, and the
agent/gate operating model.

The rules were derived from carrying a real design end to end (RTL through synthesis,
hierarchical block hardening, full-chip assembly, and routing to 0 violations at 45 nm) on free
tools only. That design is not part of this repository and none of its results are reported
here. What generalizes is the method.

## 13. Roadmap and the self-improvement loop

Every time the flow hits a new failure mode,
[postmortem-distill](../skills/postmortem-distill/SKILL.md) diffs the failing and clean
workdirs into [03_HARD_RULES.md](03_HARD_RULES.md) and the relevant skill, so the next design
does not rediscover it.

- [x] Fully open worked example: [tiny_systolic_npu](../examples/tiny_systolic_npu/) (RTL,
  bit-exact testbenches, hierarchical hardening, one-command build to 0 violations).
- [x] Literature-scale replication: [eyeriss_168pe](../examples/eyeriss_168pe/) (MIT Eyeriss,
  12 × 14 = 168 PEs, 108 KB global buffer, 0 violations, −0.18 % of published 65 nm-equivalent
  core area, +1.51 % of published logic gate count; produced hard rules 11–13).
- [x] SRAM banking and consolidation planner ([plan_srams.py](../scripts/plan_srams.py)).
- [x] Two-rung ASHA bracket orchestrator + `.odb` branching
  ([bracket_runner.py](../scripts/bracket_runner.py), [branch_from_odb.py](../scripts/branch_from_odb.py)).
- [x] Workload-driven VCD + SPEF power and independent signoff audit
  ([vcd_power.py](../scripts/vcd_power.py), [verify_signoff.py](../scripts/verify_signoff.py)).
- [ ] ASAP7 node-port validated end to end on `tiny_systolic_npu`.
- [ ] More PDKs: sky130 (real fab) and gf180.
