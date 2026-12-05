export DESIGN_NAME   = pe_tile
export PLATFORM      = nangate45

export VERILOG_FILES = $(DESIGN_DIR)/../rtl/sram_macros.v \
                       $(DESIGN_DIR)/../rtl/pe_tile.v
export SDC_FILE      = $(DESIGN_DIR)/constraint.sdc

export ADDITIONAL_LEFS = $(PLATFORM_DIR)/lef/fakeram45_64x32.lef
export ADDITIONAL_LIBS = $(PLATFORM_DIR)/lib/fakeram45_64x32.lib
export ADDITIONAL_GDS  = $(DESIGN_DIR)/../blocks/fakeram45_64x32.gds

export DIE_AREA         = 0 0 150 150
export CORE_AREA        = 12 12 138 138
export PLACE_DENSITY    = 0.50
export MACRO_PLACE_HALO = 4 4
export MACRO_PLACEMENT_TCL = $(DESIGN_DIR)/macro_placement.tcl
export SKIP_ANTENNA_REPAIR = 1
export PRE_GLOBAL_ROUTE_TCL = $(DESIGN_DIR)/route_layers_m6.tcl
