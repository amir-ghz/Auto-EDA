# Contributing to Auto-EDA

Thanks for your interest. Auto-EDA improves by *accumulating hard-won rules* — the most
valuable contribution is usually a new failure mode + its fix, not a big feature.

## The prime directive: the self-improvement loop
Every time the flow burns real time on a failure not already covered, capture it:
1. add a row to the symptom→fix table in [`docs/03_HARD_RULES.md`](docs/03_HARD_RULES.md),
2. write the generalized rule, and
3. if it's procedural, fold it into the relevant [`skill`](skills/).

That table is the memory of the project; keeping it current is what makes the next design fast.

## Ground rules (from the philosophy)
- **Honesty doctrine.** Never add anything that makes a number look better by silently changing
  what's measured. Measured vs scaled stays separated; representative structures stay disclosed.
- **Reproducibility first.** Contributions must not make the flow non-deterministic. Frozen
  configs, one-command rebuilds, pinned container.
- **Generalize, don't hardcode.** Skills/agents/templates must work for *any* synthesizable
  RTL design. Design-specific bits belong behind clear `<...>` placeholders — never commit a
  particular design's module names, dimensions, or numbers.

## Licensing of contributions
By contributing, you agree your contribution is licensed under the
[Auto-EDA Attribution License](LICENSE) and that the project's copyright and mandatory-
attribution terms (credit to Amir Ghazizadeh + link to the canonical repo) continue to apply.

## How to propose a change
Open an issue describing the failure mode or improvement (with the log line if it's a bug you
hit), then a PR that updates the rules table / skill / template together. Keep the writing in
the existing voice: precise, honest about limitations, and pointed at the trap being avoided.
