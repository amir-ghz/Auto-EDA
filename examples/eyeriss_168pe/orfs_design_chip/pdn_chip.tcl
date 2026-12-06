# Hierarchical NanGate45 PDN for 195-macro Eyeriss with M6-capped eyeriss_pe blocks:
#   - Leaf eyeriss_pe has vertical metal6 VDD/VSS pins and OBS <= metal6
#   - Sparse horizontal metal7 (56 um pitch) + metal8/metal9 (40 um pitch) preserves
#     95% of horizontal metal7 + 92% of metal8/metal9 + 100% of metal10 over all 168 PEs.
add_global_connection -net {VDD} -inst_pattern {.*} -pin_pattern {^VDD$} -power
add_global_connection -net {VDD} -inst_pattern {.*} -pin_pattern {^VDDPE$}
add_global_connection -net {VDD} -inst_pattern {.*} -pin_pattern {^VDDCE$}
add_global_connection -net {VSS} -inst_pattern {.*} -pin_pattern {^VSS$} -ground
add_global_connection -net {VSS} -inst_pattern {.*} -pin_pattern {^VSSE$}
global_connect

set_voltage_domain -name {CORE} -power {VDD} -ground {VSS}

define_pdn_grid -name {grid} -voltage_domains {CORE} -pins {metal9}
add_pdn_stripe -grid {grid} -layer {metal1} -width {0.17} -pitch {2.4}  -offset {0} -followpins
add_pdn_stripe -grid {grid} -layer {metal4} -width {0.48} -pitch {18.0} -offset {2}
add_pdn_stripe -grid {grid} -layer {metal7} -width {1.40} -pitch {56.0} -offset {4}
add_pdn_stripe -grid {grid} -layer {metal8} -width {1.60} -pitch {40.0} -offset {4}
add_pdn_stripe -grid {grid} -layer {metal9} -width {1.60} -pitch {40.0} -offset {4}
add_pdn_connect -grid {grid} -layers {metal1 metal4}
add_pdn_connect -grid {grid} -layers {metal4 metal7}
add_pdn_connect -grid {grid} -layers {metal7 metal8}
add_pdn_connect -grid {grid} -layers {metal8 metal9}

# Macro grid for 27 x fakeram45_1024x32 GLB banks (vertical metal4 power pins)
define_pdn_grid -name {CORE_fakeram_grid} -voltage_domains {CORE} -macro \
  -cells {fakeram45_.*} -orient {R0 R180 MX MY} -halo {2.0 2.0 2.0 2.0}
add_pdn_stripe -grid {CORE_fakeram_grid} -layer {metal5} -width {0.93} -pitch {16.0} -offset {2}
add_pdn_stripe -grid {CORE_fakeram_grid} -layer {metal6} -width {0.93} -pitch {16.0} -offset {2}
add_pdn_connect -grid {CORE_fakeram_grid} -layers {metal4 metal5}
add_pdn_connect -grid {CORE_fakeram_grid} -layers {metal5 metal6}
add_pdn_connect -grid {CORE_fakeram_grid} -layers {metal6 metal7}

# Macro grid for 168 x M6-capped eyeriss_pe blocks (vertical metal6 power pins -> horizontal metal7)
define_pdn_grid -name {CORE_block_grid} -voltage_domains {CORE} -macro \
  -cells {eyeriss_pe} -orient {R0 R180 MX MY} -halo {2.0 2.0 2.0 2.0}
add_pdn_connect -grid {CORE_block_grid} -layers {metal6 metal7}
