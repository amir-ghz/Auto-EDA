# M1-M4-M5-M6 leaf PDN for eyeriss_pe: emits VDD/VSS pins on vertical metal6 and keeps
# leaf OBS strictly <= metal6 so horizontal metal7 + metal8..metal10 stay 100% open at top.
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

# Connect fakeram45_256x16 vertical metal4 power pins directly to horizontal metal5 straps
define_pdn_grid -name {CORE_macro_grid_1} -voltage_domains {CORE} -macro \
  -orient {R0 R180 MX MY} -halo {2.0 2.0 2.0 2.0} -default
add_pdn_connect -grid {CORE_macro_grid_1} -layers {metal4 metal5}
