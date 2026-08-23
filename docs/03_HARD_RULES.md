# 03 — Hard rules: the lessons that cost days (and the symptom→fix map)

Every rule here was earned on a real RTL→GDS build and then generalized. They apply to any
hierarchical P&R on the open stack. **Read this before your first long run.** The
self-improvement loop (see [`00_PHILOSOPHY.md`](00_PHILOSOPHY.md)) means new failure modes get
appended here — so the next design never rediscovers them.

## The rules

### 1. Layer treaty — blocks obstruct low, the chip PDN owns high
Blocks obstruct only up to some metalN; the chip power-delivery network needs the top metals
(e.g. metal8–10) free for its straps. Enforce the block ceiling with a `PRE_GLOBAL_ROUTE_TCL`
hook — **the floorplan-stage `set_routing_layers` does not persist to the route stages.** Then
*verify* each emitted abstract's `OBS` layers before the chip consumes it (a tiny regex check;
see [`scripts/verify_obs_treaty.py`](../scripts/verify_obs_treaty.py)). A block that sneaks an
obstruction onto metal8 detonates the chip PDN hours later.

### 2. Platform plain-`=` variables beat design exports
The PDK `config.mk` (e.g. nangate45) sets things like `MAX_ROUTING_LAYER = metal10` with a
plain `=`, which **silently overrides** the same variable exported from your design config.
Anything that *must* win — `MAX_ROUTING_LAYER`, `MIN_CLK_ROUTING_LAYER` — goes on the **make
command line**, not in the design `config.mk`. When a variable "isn't taking," this is why.

### 3. Give slow logic its own clock domain
Logic that runs rarely — configuration, setup, a once-per-workload transform — does **not**
need to close at the main datapath clock. Trying to buffer-repair an unpipelined datapath
whose logic depth far exceeds the datapath period makes `repair_timing` grind forever (WNS
pinned at the logic depth is the tell — that is depth, not something buffers can fix). Put it
in a slow domain and move on. Bound the resulting hold storm on shallow pipelines with
`HOLD_SLACK_MARGIN = -0.15` (→ −0.3 if needed).

### 4. Fight congestion with an escape channel + looser density — never by spreading the macro array or starving layers
Two expensive anti-patterns, both measured the hard way:
- **Spreading a regular macro array makes center congestion worse, not better.** A bigger
  macro pitch *lengthens* the fan-out nets that feed the array, and the DRC count goes up.
  The fix is a routing **escape channel** (free up one full-width band of the die) + a looser
  `PLACE_DENSITY`, not more spread.
- **Layer-adjustment starvation diverges the router.** Reserving a large fraction of
  metal2–3 sent detailed route to six figures of violations. Use the proven recipe
  (`route_layers`: m2–m3 ~0.30, m4–m10 ~0.10) + **bounded** congestion iterations (e.g.
  `-congestion_iterations 8`), not starvation.

### 5. Kill jobs by explicit PID only, after `ps`
Pattern-kills (`pkill -f make`, etc.) have repeatedly matched the operator's own shell,
monitors, or the agent's own process. Always `ps`, read, then `kill <pid>`. Detach long P&R
with `setsid` or a background task so a disconnect doesn't orphan a 5-hour run.

### 6. odb macro instance names have escaped brackets
`place_macro` needs `place_macro -macro_name {ROW\[0\].u_row.BANK\[0\].u} ...` — the generate-loop
brackets must be escaped. The placement generator handles this; if you hand-write placement
and get `MPL-0020 couldn't find macro`, this is why.

### 7. The chip GDS is internally 10× scale
def2stream emits the chip GDS at 10× (a 4 mm die → 40000-"µm" bbox). Any geometry you draw
into it afterward (figure textures, fill, seal ring) must be at 10× true µm. Costs everyone
one confused afternoon; now it's a rule.

### 8. Assert the placement fits *before* the long run
The macro-placement generator asserts every macro instance exists and prints the *required*
die size. Check it fits `DIE_AREA` before launching a 5-hour P&R — catching a too-small die at
placement time is free; catching it at detailed route is 3 hours wasted.

### 9. Use pitch-friendly die/core dimensions
`PDN-0179 unable to repair channels` is usually a die-edge sliver that doesn't divide evenly
into the PDN strap pitch. Snap DIE/CORE dims to pitch-friendly values (e.g. multiples of the
strap pitch, like 900) instead of arbitrary numbers.

### 10. Don't blow away the whole work tree
ORFS caches per stage per workdir. Re-cleaning everything to "be safe" re-hardens unchanged
blocks for hours. Clean only what changed (rule detail in [`02_FLOW.md`](02_FLOW.md#the-cache-rule)).

## Symptom → root cause → fix

| symptom (log message) | root cause | fix |
|---|---|---|
| `PDN-0006 blocked by obstructions on metal8/9` | block abstract obstructs a top metal | layer treaty (rule 1); verify OBS before consuming |
| `PDN-0179 unable to repair channels` | die-edge sliver vs strap pitch | pitch-friendly DIE/CORE dims (rule 9) |
| `MPL-0020 couldn't find macro` | unescaped odb instance name | escape brackets (rule 6); use the generator |
| `MPL-0006 macro does not fit` | default halo too big for a tight block | `MACRO_PLACE_HALO = 2 2` |
| `RSZ-0060 max buffer count` at CTS | hold storm on a shallow pipeline | `HOLD_SLACK_MARGIN = -0.15` (→ −0.3) |
| `repair_timing` loops forever, WNS pinned at a large negative value | logic depth, not bufferable | slower clock domain (rule 3) |
| `GRT-0118 congestion too high` | die too small / nets too long | escape channel + looser density (rule 4); or grow die 5–10% |
| detailed route diverges to 100k+ violations | layer starvation | proven route-layer recipe + bounded iterations (rule 4) |
| `GUI-0077 QStandardPaths` | headless container, no XDG dir | `XDG_RUNTIME_DIR=/tmp/xdg_$UID`, `QT_QPA_PLATFORM=offscreen` |
| a variable "isn't taking" | platform plain-`=` override | pass it on the make command line (rule 2) |
| GRT crash on `-allow_congestion` after power recovery | recover-power incremental route | patched flow with `RECOVER_POWER=0` (see [`01_TOOLCHAIN.md`](01_TOOLCHAIN.md)) |
| figure geometry is 10× off | GDS internal scale | draw at 10× true µm (rule 7) |

## How to add a rule

When the flow burns an hour on something not in this table: add a row to the symptom→fix map,
write the generalized rule above, and — if it's procedural — fold it into the relevant
[`skill`](../skills/). That is the entire maintenance model. The table is the memory of the
project.
