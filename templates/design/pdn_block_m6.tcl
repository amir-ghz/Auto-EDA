# Reusable M6-capped leaf PDN grid (Auto-EDA Hard Rule 13, FreePDK45/NanGate45).
# Use when hardened blocks tile >= 50% of the top-level die: emits VDD/VSS pins on vertical
# metal6 so leaf OBS stays <= metal6 and horizontal metal7 + metal8..metal10 remain open.
add_global_connection -net {VDD} -inst_pattern {.*} -pin_pattern {^VDD$} -power
add_global_connection -net {VDD} -inst_pattern {.*} -pin_pattern {^VDDPE$}
add_global_connection -net {VDD} -inst_pattern {.*} -pin_pattern {^VDDCE$}
add_global_connection -net {VSS} -inst_pattern {.*} -pin_pattern {^VSS$} -ground
add_global_connection -net {VSS} -inst_pattern {.*} -pin_pattern {^VSSE$}
global_connect

set_voltage_domain -name {CORE} -power {VDD} -ground {VSS}

define_pdn_grid -name {grid} -voltage_domains {CORE} -pins {metal6}
add_pdn_stripe -grid {grid} -layer {metal1} -width {0.17} -pitch {2.4}  -offset {0} -followpins
add_pdn_stripe -grid {grid} -layer {metal4} -width {0.48} -pitch {28.0} -offset {2}
add_pdn_stripe -grid {grid} -layer {metal5} -width {0.93} -pitch {24.0} -offset {2}
add_pdn_stripe -grid {grid} -layer {metal6} -width {0.93} -pitch {28.0} -offset {2}
add_pdn_connect -grid {grid} -layers {metal1 metal4}
add_pdn_connect -grid {grid} -layers {metal4 metal5}
add_pdn_connect -grid {grid} -layers {metal5 metal6}

# Optional: connect embedded SRAM macros with vertical metal4 power pins up to metal5 straps.
define_pdn_grid -name {CORE_macro_grid_1} -voltage_domains {CORE} -macro \
  -orient {R0 R180 MX MY} -halo {2.0 2.0 2.0 2.0} -default
add_pdn_connect -grid {CORE_macro_grid_1} -layers {metal4 metal5}
