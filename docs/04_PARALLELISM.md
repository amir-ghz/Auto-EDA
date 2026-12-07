# 04 — Parallelism: the big-machine strategy and the research fan-out

> **In plain terms:** A single chip layout run can take hours, so trying settings one at a time
> wastes days. This chapter shows how to run many variants at once on a large machine and keep
> the best one, how to use multiple cores inside one run, and how to have several agents read
> research papers in parallel to build a comparison table.
>
> **Read this if:** you have a many-core machine and want results in an afternoon instead of a
> week, or you need to compare your design against published ones.

Agentic EDA (electronic design automation) is only *fast* if you stop running the flow serially. On a large host (the numbers
below assume something in the 64–128 core range), the strategy here turns a week of serial
trial-and-error into an afternoon of concurrent work. Two kinds of parallelism matter: **P&R
brackets** (across place-and-route runs) and **research fan-out** (across agents/papers). Both are things an
orchestrator agent is well suited to coordinating.

## 1. Blocks harden in parallel

Independent block workdirs have no dependency until the chip consumes their abstracts. Launch
them all at once and `wait`:

```bash
run_block orfs_design_<blockA>  orfs_work_<blockA>  <blockA>  &  P1=$!
run_block orfs_design_<blockB>  orfs_work_<blockB>  <blockB>  &  P2=$!
wait $P1 || exit 1
wait $P2 || exit 1
```

Post-optimization, blocks are cheap (minutes). Keep them off the critical path by *not
touching their RTL* (Verilog source) — ORFS (OpenROAD-Flow-Scripts) stage-caching then skips
them entirely.

## 2. Config brackets, not serial loops — the biggest lever

When a knob is *uncertain* (die W/H, `PLACE_DENSITY`, escape-channel width, macro halo), the
naive flow is: run one config, wait 5 hours, tweak, repeat. That is the trap. Instead:

> **Fire a bracket of N variants into distinct workdirs concurrently, and keep whichever
> routes 0-DRC smallest.** (0-DRC: zero design-rule-check violations.)

Each variant is a self-contained
`(orfs_design_chipN, orfs_work_chipN, run_chipN.sh, reports/_chipN.log)` quadruple so they
never collide. The [`pnr-sweep`](../skills/pnr-sweep/SKILL.md) skill,
[`scripts/bracket_runner.py`](../scripts/bracket_runner.py), and
[`templates/flow/sweep.sh.tmpl`](../templates/flow/sweep.sh.tmpl) codify this.

Two refinements cut bracket compute and token cost substantially:

- **Checkpoint forking (`scripts/branch_from_odb.py`).** When variants share synthesis (or
  placement/CTS, clock tree synthesis) and only vary downstream knobs, hardlink the completed `.odb`/`.sdc` stage
  checkpoint (OpenROAD database and timing-constraint files) into each variant workdir instead of re-running upstream stages. GNU `make` in
  ORFS skips every upstream target immediately.
- **Two-rung ASHA early stopping (`scripts/bracket_runner.py`).** ASHA (Asynchronous
  Successive Halving Algorithm) is the early-stopping scheme used in hyperparameter search,
  applied here to layout runs. Doomed floorplans usually
  reveal themselves at `3_place.odb` (severe setup slack or wirelength blowup) or by iteration 3
  of detailed routing (DRC count failing to decay). `bracket_runner.py` prunes the bottom half
  at `place`, tails `5_2_route.log` on the survivors, and kills diverging routes by explicit
  process-group PID (process ID) rather than burning hours to finish a 100k-DRC run. Summarize each variant
  with [`scripts/orfs_digest.py`](../scripts/orfs_digest.py) (`METRICS2.1` stage JSONs) rather
  than grepping raw logs.

Sizing the bracket on a big host: each chip P&R wants ~8–16 threads for its detailed route,
so on 128 cores you can run **6–8 variants at once** without oversubscribing. That's a whole
sweep in one wall-clock window instead of 6–8 serial windows.

## 3. Thread the detailed route (use many cores inside one run)

Detailed routing (TritonRoute, OpenROAD's detailed router) is the **one stage that scales well with threads** — it partitions
the die into tiles and routes them concurrently. Pass a thread count so it uses your cores:

```bash
make ... NUM_CORES=32 DETAILED_ROUTE_ARGS="-droute_end_iter 8"
```

Scaling is strong to ~16–32 threads on a large die, then flattens (the merge/rip-up phases
serialize). **Global route (GRT) is not parallel within a run** — which is precisely why you
parallelize at the *run* level (brackets) instead. Don't expect threads to speed up GRT;
bracket it.

Runtime reality check for a large multi-macro 45 nm chip on a big host — orders of magnitude,
not a benchmark:

| stage | serial time | parallel lever |
|---|---|---|
| block harden (each) | minutes | run all blocks concurrently |
| chip synth + placement gen | ~15 min | — (fast) |
| floorplan → PDN → place → CTS | ~1 h | — |
| **global route** | **1.5–5 h** | **bracket variants** (not threads) |
| detailed route + finish | 1–2 h | **`NUM_CORES` threads** |

(PDN = power delivery network, the on-chip power grid.)

The last two rows (global and detailed route) are most of your budget. Threads attack the detailed route; brackets attack
the unpredictable global route by racing configs.

## 4. The research fan-out (the highest-leverage agentic move)

Placing your design against the literature is not a serial reading task. It is a **parallel
extraction** the orchestrator fans out — one `baseline-researcher` agent per paper, all at
once, each with the *same structured schema*:

```
EXTRACTION SCHEMA (per design, verbatim + page reference, mark derived vs quoted):
  - design (venue / year)
  - what it does / design class
  - on-chip memory (KB, with banking if stated)
  - chip area     (mm², WITH NODE — never a bare number)
  - node / physical flow (synth-only? modeled? full layout? which tools?)
  - core organization + unit count + datatype
  - clock (MHz/GHz)
  - power (W, and what phase/method — measured? modeled?)
  - off-chip bandwidth / memory model
  - any special-purpose hardware worth calling out
  - page reference for each number; DERIVED numbers flagged explicitly
```

Each agent returns one row. The orchestrator assembles the table; the
[`area-analyst`](../agents/area-analyst.md) does node normalization (area and memory per unit
of whatever your design produces) and the measured-vs-scaled split. Why this pattern wins:

- **Speed:** a day of PDF reading collapses to minutes of concurrent extraction.
- **Traceability:** every number is tied to a page — which is what survives peer review.
- **Consistency:** one schema means the rows are actually comparable, not apples-to-oranges.
- **Honesty:** "derived" vs "quoted" is captured at extraction time, not fudged later.

The same fan-out generalizes to any breadth task: sweeping memory-compiler configs, trying
several synthesis strategies, or exploring alternative microarchitectural mappings — spawn one
agent per independent option, collect structured results, let the orchestrator pick.

## 5. What NOT to parallelize

- **Stages within one workdir.** ORFS is a dependency-serial Makefile; place must finish
  before route. The parallelism is *intra-stage threads* (detailed route) and *inter-run
  brackets* — not "run place and route at the same time."
- **Global route threads past the point of return.** GRT barely threads; don't burn cores
  expecting it to.
- **The whole tree on every change.** Caching is parallelism-in-time; respect it (rule 10).
