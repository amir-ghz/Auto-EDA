# 00 — Philosophy: why agentic EDA, and what the agent is actually for

> **In plain terms:** Turning chip design code into a finished, fully wired layout takes days of
> running slow tools, reading logs, and retrying. This chapter explains why that work can be
> handed to an AI agent using free electronic design automation (EDA) tools, what the agent is
> allowed to decide on its own, and the honesty rules that make its output trustworthy.
>
> **Read this if:** you are new to Auto-EDA and want to know what it does, what it does not do,
> and why it is built around human checkpoints. New to chip design entirely? Start with
> [`PRIMER.md`](PRIMER.md).

This document is the "why." If you only read one doc before using Auto-EDA, read this and
[`03_HARD_RULES.md`](03_HARD_RULES.md).

## What Auto-EDA is

Auto-EDA is a methodology plus a set of agent skills for taking **any synthesizable RTL
design** (register-transfer level: hardware written in Verilog) from source to a routed,
DRC-clean GDS on the open toolchain — a fully wired layout file (GDSII, the format chip
factories accept) with zero design-rule-check (DRC) violations — with measurement and
figures a reviewer can check. It assumes no commercial process design kit (PDK), no tool
license, and no physical-design team — only free tools and a machine you can run trials on.

It was built by a PhD student, for a problem PhD students have: you can design and simulate
something, and it is still not *real* to a reviewer who asks about area, timing, and DRC.
Designing and simulating is the intellectually interesting part; taking a design through
*physical design* — synthesis, floorplanning, place, route, closing timing, chasing DRC to
zero — is a long, repetitive grind. It is hours of log-reading, single wrong variables
poisoning a stage three hours downstream, multi-hour routes that fail on one knob, and
meticulous bookkeeping so the result reproduces. Most research projects, reasonably, stop at
"here is the simulator" and report analytic area estimates.

The premise here is that **the grind is the part an agent can absorb.** The design work stays
with the human; the repetitive, parallelizable execution is delegated. This
document states that premise precisely enough to act on.

## The gap Auto-EDA fills

Two things became true at roughly the same time:

1. **The open silicon toolchain became capable.** OpenROAD + Yosys + KLayout can take
   real RTL to a routed, DRC-clean layout at 45 nm. This is not a toy anymore — it is the
   same *tier* as the academic-signoff flows behind published research chips (typically
   FreePDK45 + Yosys + an analytic memory model).

2. **Large language model (LLM) agents got good at operating long, log-heavy, knob-dense tool pipelines** — reading
   error output, matching it to a known failure mode, editing a config, and re-running,
   across many trials, without getting bored or losing the thread.

The bottleneck in academic physical design was never raw compute. It was **one person's
serial attention** stretched across a multi-hour, multi-stage flow where the feedback loop is
glacial and the failure modes are repetitive but non-obvious. That is the exact shape of work
an agent can absorb.

**Auto-EDA is the claim that these two facts compose:** give an agent the open toolchain, the
codified procedures, the hard-won rules, and a parallel machine, and it can carry a design
through physical design — recovering from its own failures — while the human supervises at a
handful of gates.

## What the agent is *for* (and what it is not for)

**For:**
- Running the flow: synth, floorplan, PDN (power delivery network), place, CTS (clock tree
  synthesis), route, signoff — via ORFS (OpenROAD-Flow-Scripts).
- Reading logs and *recovering*: congestion, hold storms, PDN obstruction, macro-fit.
- Bookkeeping: frozen configs, one-command rebuilds, build logs, provenance.
- Measurement and comparison: parsing reports, node-normalizing, building the table.
- Parallel search: brackets of place-and-route (P&R) trials; fan-out research over baseline papers.
- Rendering: the die-photo figure and its honest caption.

**Not for:**
- Inventing your architecture. That is the research; it is yours.
- Deciding the trade-offs that change *functional behavior* (memory capacity, bank counts,
  unit organization) without your explicit approval — those change your results, and
  reproducibility is a hard constraint.
- Fudging numbers to look better. The honesty doctrine (below) is non-negotiable.

The mental model: **the human is the designer; the agent is the persistent, honest
physical-design operator and lab notebook.**

## The three goals, in priority order

1. **Correctness of closure.** A routed, DRC-clean GDS that actually corresponds to the RTL.
   Everything else is worthless if the layout is wrong. 0 DRC is the bar.
2. **Honesty of measurement.** Every number traceable to a report or a paper page; every
   representative structure disclosed; every node-scaling labeled analytic. A reviewer must
   be able to reconstruct your claim.
3. **Reproducibility.** One command from RTL to GDS to figure. Frozen configs. Stable across
   runs. If it only worked once, it didn't work.

Area, speed, and power come *after* these three. A smaller die that you can't reproduce or
can't defend is a liability, not a result.

## The honesty doctrine (the reason anyone should trust the output)

Agentic tooling has an obvious failure mode: it is very easy for an agent (or a human under
deadline) to make a number look better by quietly changing what is being measured. Auto-EDA
treats this as the cardinal sin. The rules:

- **Never silently change the thing being measured.** Dropping memory capacity to shrink the
  die is a design change requiring approval and a regression note — not a stealth area win.
- **Label the tier.** Open-tool signoff (FreePDK45 + OpenROAD + OpenRAM) is academic-signoff,
  not foundry silicon: FreePDK45 is not fabricated by any factory, and the flow's "0 DRC" is the
  router's own rule check, not a foundry DRC deck plus LVS. Say so.
- **Separate measured from scaled.** "X mm² @45 nm" is measured. "≈Y mm² @16 nm" is
  analytic scaling — always reported as a separate, labeled number.
- **Disclose the representative.** If the die figure uses a representative texture for
  black-box SRAM (on-chip static RAM) interiors (standard practice — abstracts carry no bitcell GDS), the caption
  says exactly that, and names what *is* real (all logic, routing, PDN, outline).
- **State the gaps.** If your signoff clock is well below a baseline's at a finer commercial
  node, write that down and explain why (open library, first pass, datatype cost).

The doctrine is not modesty for its own sake. It is that **the credibility of the whole
result rests on the numbers you refuse to fudge.** One caught overclaim poisons everything.

## Why "gates," not full autonomy — human checkpoints at the expensive decisions

The agent runs long autonomous stretches, but it stops at **gates** — points where a wrong
call is expensive and a human glance is cheap:

- after block hardening (did the abstracts respect the layer treaty — i.e., leave the top
  metal layers free for the chip's power grid?),
- after macro placement (does it actually fit the die, all instances asserted?),
- after routing (0 DRC, or an honest report of the smallest achieved and why),
- at signoff (is the area in-family, or is there an honest reason it isn't?),
- at the figure (does the caption disclose everything representative?).

In fully-autonomous mode the agent doesn't *skip* these — it applies the codified rule and
**logs the decision** so the human can audit it after. A gate is a checkpoint, not
necessarily a stop.

## Why reproducibility is load-bearing

A paper's results have to be stable across runs, or the reviewers (and your future self)
can't trust them. So Auto-EDA freezes everything: configs are checked-in artifacts, the
toolchain is one pinned container, the flow is one command, and the agent refuses to change
functional behavior without an explicit regression check. "It closed once, back in July"
is not a result. "Here is the one command; run it yourself" is.

## The self-improvement loop

Auto-EDA is designed to get better every time it is used. The mechanism is deliberately
low-tech: **every new failure mode becomes a permanent rule.** When the flow hits something
that costs an hour to diagnose, the fix goes into [`03_HARD_RULES.md`](03_HARD_RULES.md)'s
symptom→fix table and into the relevant skill. The next design — yours or someone else's —
never pays that hour again. The value of the repo compounds with use. That is the whole
point of open-sourcing it.

## Provenance and scope

The rules in [`03_HARD_RULES.md`](03_HARD_RULES.md) are not hypothetical. They were derived
from carrying a real design end to end — RTL through synthesis, hierarchical block hardening,
full-chip assembly, and routing to zero DRC at 45 nm — on nothing but the free toolchain. That
design is not part of this repository and none of its results are reported here; what
generalizes is the method, and only the method is shipped.

**Scope.** The physical-design half of Auto-EDA targets **ASIC** (application-specific
integrated circuit, i.e., custom-manufactured chip) flows through OpenROAD-Flow-Scripts and
open PDKs. There is no FPGA (field-programmable gate array) implementation flow here — vendor place
and route is a different toolchain. The parts that *are* toolchain-agnostic and apply to any
synthesizable RTL, FPGA work included, are the RTL equivalence discipline
([`rtl-verify`](../skills/rtl-verify/SKILL.md)), the parallel-bracket search strategy
([`04_PARALLELISM.md`](04_PARALLELISM.md)), the measurement honesty doctrine, and the
agent/gate operating model.
