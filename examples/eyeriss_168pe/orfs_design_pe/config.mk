export DESIGN_NAME   = eyeriss_pe
export PLATFORM      = nangate45

export VERILOG_FILES = $(DESIGN_DIR)/../rtl/eyeriss_srams.v \
                       $(DESIGN_DIR)/../rtl/eyeriss_pe.v
export SDC_FILE      = $(DESIGN_DIR)/constraint.sdc

export ADDITIONAL_LEFS = $(PLATFORM_DIR)/lef/fakeram45_256x16.lef
export ADDITIONAL_LIBS = $(PLATFORM_DIR)/lib/fakeram45_256x16.lib
export ADDITIONAL_GDS  = $(DESIGN_DIR)/../blocks/fakeram45_256x16.gds

export DIE_AREA         = 0 0 155.80 151.20
export CORE_AREA        = 3.80 4.20 152.00 147.00
export PLACE_DENSITY    = 0.66
export MACRO_PLACE_HALO = 4 4
export IO_PLACER_H      = metal5
export IO_PLACER_V      = metal6
export MACRO_PLACEMENT_TCL  = $(DESIGN_DIR)/macro_placement.tcl
export PDN_TCL              = $(DESIGN_DIR)/pdn_pe_m6.tcl
export FASTROUTE_TCL        = $(DESIGN_DIR)/route_layers_m6.tcl
export SKIP_ANTENNA_REPAIR  = 1
export PRE_GLOBAL_ROUTE_TCL = $(DESIGN_DIR)/route_layers_m6.tcl
