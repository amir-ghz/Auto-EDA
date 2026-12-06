# Reusable TAPCELL_TCL override for dense 2D macro arrays (Auto-EDA Hard Rule 12).
# Stock ORFS tapcell defaults to ~2.8 um halo, slicing 8-14 um inter-column channels into
# narrow standard-cell slivers that trigger PDN-0179. Set -halo_width_x strictly > gap_x / 2
# (or generate automatically via `gen_macro_placement.py --emit-tapcell-tcl`).
tapcell \
  -distance 120 \
  -halo_width_x 6.50 \
  -halo_width_y 4.20 \
  -row_min_width 36.0 \
  -tapcell_master "$::env(TAP_CELL_NAME)" \
  -endcap_master "$::env(TAP_CELL_NAME)"
