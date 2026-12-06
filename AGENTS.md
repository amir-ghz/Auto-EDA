# AGENTS.md — Auto-EDA Operating Instructions (Multi-Harness)

This repository packages an agentic, fully-open-source physical-design workflow (`RTL → 0-DRC GDSII → Signoff Audit → Die Figure`) built on `Icarus Verilog`, `Yosys`, `OpenROAD-Flow-Scripts (ORFS)`, `KLayout`, and `OpenRAM`/`fakeram45`.

It works out of the box across **Claude Code** ([`.claude-plugin/plugin.json`](.claude-plugin/plugin.json)), **Codex CLI**, **Cursor**, **Gemini CLI**, **Antigravity**, and any **MCP-enabled client** ([`scripts/auto_eda_mcp.py`](scripts/auto_eda_mcp.py)).

## Mandatory Reading Before Launching Any P&R Run

1. [`docs/00_PHILOSOPHY.md`](docs/00_PHILOSOPHY.md) — Goals, Gates `G1–G5`, and the non-negotiable **Honesty Doctrine**.
2. [`docs/03_HARD_RULES.md`](docs/03_HARD_RULES.md) — The 13 hard rules and symptom→root-cause→fix table (`PDN-0006`, `PDN-0179` boundary & `tapcell` slivers, `M6` array layer treaty, `MPL-0020`, `RSZ-0060`, `GRT-0118`, router layer-starvation divergence, and the 10× GDS coordinate scale).
3. [`docs/07_WORKED_EXAMPLE.md`](docs/07_WORKED_EXAMPLE.md) — End-to-end operator walkthrough from 3-minute starter NPU to 195-macro JSSC accelerator closure.

## Deterministic CLI Tools (`scripts/`) — Use These Instead of Grepping Raw Logs

Never dump multi-megabyte OpenROAD logs or raw coordinate DRC reports into context. Run the structured tools:

| Script | Purpose |
|---|---|
| `scripts/bootstrap_toolchain.sh` | Verify container/simulator stack (`--check`) and extract patched ORFS (`--setup`) |
| `scripts/plan_srams.py` | Evaluate SRAM banking, halo-aware consolidation, Verilog models, and binary GDSII stubs |
| `scripts/verify_obs_treaty.py` | **Gate G1:** verify hardened block LEF `OBS` stays ≤ `metalN` + Rule-13 horizontal track audit |
| `scripts/gen_macro_placement.py` | **Gate G2:** generate packed `macro_placement.tcl`, audit Rule-11 slivers, emit Rule-12 `tapcell.tcl`, and assert die fit |
| `scripts/orfs_digest.py` | Summarize `METRICS2.1` stage JSONs and TritonRoute per-iteration DRC curves in ~40 lines |
| `scripts/branch_from_odb.py` | Fork an ORFS workdir at `synth`, `floorplan`, `place`, `cts`, or `grt` via hardlinks |
| `scripts/bracket_runner.py` | Run a two-rung ASHA early-stopping P&R bracket across concurrent workdirs |
| `scripts/drc_spatial_digest.py` | Cluster `5_route_drc.rpt` / `congestion.rpt` against macro boundaries + optional 2D PNG heatmap |
| `scripts/sta_to_rtl.py` | Decompose OpenSTA critical paths and map bottlenecks back to Yosys RTL `file:line` |
| `scripts/vcd_power.py` | Compute workload-driven post-route power in OpenSTA using simulation `.vcd` + `6_final.spef` |
| `scripts/verify_signoff.py` | **Gate G3–G4:** out-of-band timestamp, SDC, netlist, and 0-DRC audit + SHA-256 certificate |
| `scripts/area_report.py` | Extract measured PPA and emit `booktabs` LaTeX tables separating measured vs. analytic rows |
| `scripts/render_die_shot.py` | **Gate G5:** render photorealistic GDS die shots (`nv-dark`, `gold`, `blueprint`) + honesty caption |
| `scripts/postmortem_distill.py` | Diff a failed vs. 0-DRC ORFS run into a candidate rule for `docs/03_HARD_RULES.md` |
| `scripts/auto_eda_mcp.py` | Optional zero-dependency stdio MCP server exposing all scripts above as structured tools |

## Skills (`skills/*/SKILL.md`) & Specialist Roles (`agents/*.md`)

- **Skills (11):** [`sram-planner`](skills/sram-planner/SKILL.md), [`rtl-verify`](skills/rtl-verify/SKILL.md), [`block-harden`](skills/block-harden/SKILL.md), [`chip-assemble`](skills/chip-assemble/SKILL.md), [`pnr-sweep`](skills/pnr-sweep/SKILL.md), [`congestion-doctor`](skills/congestion-doctor/SKILL.md), [`timing-doctor`](skills/timing-doctor/SKILL.md), [`area-audit`](skills/area-audit/SKILL.md), [`die-figure`](skills/die-figure/SKILL.md), [`node-port`](skills/node-port/SKILL.md), [`postmortem-distill`](skills/postmortem-distill/SKILL.md).
- **Agents (7):** [`eda-orchestrator`](agents/eda-orchestrator.md), [`rtl-designer`](agents/rtl-designer.md), [`pnr-engineer`](agents/pnr-engineer.md), [`congestion-doctor`](agents/congestion-doctor.md), [`area-analyst`](agents/area-analyst.md), [`baseline-researcher`](agents/baseline-researcher.md), [`figure-artist`](agents/figure-artist.md).

## Non-Negotiable Operating Constraints

1. **Human owns functional architecture:** never change memory capacity, bitwidth, or cycle-visible behavior without explicit human approval + `rtl-verify` bit-exact equivalence.
2. **Honesty Doctrine:** never relax `.sdc` clocks silently, never blend measured open-PDK numbers with analytic node-scaled estimates, and always attach the representative-geometry disclosure caption to rendered die figures.
3. **Kill discipline:** terminate background EDA processes only by explicit tracked PID/PGID after `ps` — never `pkill -f`.
4. **Cache discipline:** clean only modified block workdirs; use `branch_from_odb.py` when sweeping downstream stages.
