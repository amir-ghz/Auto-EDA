# Auto-EDA Signoff Audit Certificate — `eyeriss_top` (PASS)

- **Timestamp (UTC):** `2026-12-06T18:45:27Z`
- **Platform / Variant:** `nangate45` / `base` (measured at `nangate45`, never scaled)
- **Overall Verdict:** **PASS**

## Gate Checks

| Check | Status | Detail |
|---|---|---|
| `timestamp_chain` | **PASS** | 1_2_yosys.v <= 6_final.odb (5 RTL files checked) |
| `drc_report_freshness` | **PASS** | 5_route_drc.rpt matches 5_2_route.odb window (True) |
| `clock_constraint` | **PASS** | Observed clk=5.0 ns vs limit 5.0 ns |
| `netlist_preservation` | **PASS** | synth_macros=195, final_macros=195 (expected=195), stdcells=23566 |
| `obs_treaty:eyeriss_pe` | **PASS** | eyeriss_pe OBS metal layers: [1, 2, 3, 4, 5, 6] (max allowed metal6) -> CLEAN |
| `zero_routing_drc` | **PASS** | DRC violations = 0 (CONVERGED_0_DRC) |
| `flow_error_log` | **PASS** | 0 [ERROR] lines across stage logs |

## Measured Signoff Summary (Unscaled)

- **Die Area:** `6.102 mm^2` (`nangate45`) — Instance: `4.4284 mm^2` (Macros: `4.4005 mm^2` [99.4%], StdCell: `0.0278 mm^2`)
- **Counts:** `195` macros, `23566` standard cells, utilization `0.7556`
- **Timing (`finish`):** Setup WNS `0.2746 ns`, TNS `0.0 ns`, `fmax = 211.62 MHz`
- **Power (`finish`):** `0.07002 W` (label switching-activity source in paper text)
- **Routing DRC:** `0` violations (`CONVERGED_0_DRC`)

## Artifact Fingerprints (SHA-256)

- `config.mk`: `dda79e30d8ff1355fd7b1451e78e3f1ca01ac6ae36d5c8d26f60c80e076e5c8c`
- `constraint.sdc`: `76193965ea716ba8c19ce47dace5e6d335f192bc737f62c55fe5463a8df503f0`
- `1_2_yosys.v`: `9fcb47671269127c1ff37bbd76bbaf747f083c7d320d93c04878f0ff2a746f43`
- `6_final.odb`: `sampled:b8ed01d9cf49436608d23a0e6a66512f:size=133683518`
- `6_final.gds`: `794f03d8369c540c11d2271234fa3d756501173accda7dc15f9d354f5ecec485`
