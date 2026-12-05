---
name: postmortem-distill
description: >
  Turn a solved P&R failure into a permanent Hard Rule — diff the failing ORFS design/workdir
  against the clean 0-DRC design/workdir that fixed it, extract the exact error signature and
  config delta, and emit a row for docs/03_HARD_RULES.md.
---

# Skill: postmortem-distill

**Goal:** make sure no failure mode is ever paid for twice. Every time a route, PDN, macro-fit,
or timing recovery burns an hour and succeeds on a later variant, capture the exact delta into
[`docs/03_HARD_RULES.md`](../../docs/03_HARD_RULES.md).

## When to use
- After `congestion-doctor` or `timing-doctor` recovers a failing workdir into a 0-DRC workdir.
- After `bracket_runner.py` (`pnr-sweep`) finishes with both failed/pruned variants and a 0-DRC
  winner, when the failure exposed a non-obvious tool trap.

## Procedure

1. **Run `scripts/postmortem_distill.py` on the `(failed, clean)` pair:**
   ```bash
   python3 scripts/postmortem_distill.py \
       orfs_design_failed orfs_work_failed \
       orfs_design_clean  orfs_work_clean
   ```

2. **Verify the physical root cause.** The script extracts the observed error signature (or DRC
   trajectory shift) and exact `config.mk` delta, leaving `<fill physical root cause>` for you
   to state *why* the knob mattered physically (e.g., "PDK plain `=` overrode design export" vs
   merely "changed variable X").

3. **Append to `docs/03_HARD_RULES.md`** (and update the corresponding skill's trap list if
   procedural) after human confirmation.

## Output
A verified `| symptom | root cause | fix |` row appended to `docs/03_HARD_RULES.md`.
