export DESIGN_NAME   = eyeriss_top
export PLATFORM      = nangate45
export EYERISS_PE_RES ?= $(DESIGN_DIR)/../work/best_pe/results/nangate45/eyeriss_pe/base

export VERILOG_FILES = $(DESIGN_DIR)/../rtl/eyeriss_srams.v \
                       $(DESIGN_DIR)/../rtl/eyeriss_rlc.v \
                       $(DESIGN_DIR)/../rtl/eyeriss_pe.v \
                       $(DESIGN_DIR)/../rtl/eyeriss_glb.v \
                       $(DESIGN_DIR)/../rtl/eyeriss_top.v
export SDC_FILE      = $(DESIGN_DIR)/constraint.sdc

export ADDITIONAL_LEFS = $(PLATFORM_DIR)/lef/fakeram45_1024x32.lef \
                         $(EYERISS_PE_RES)/eyeriss_pe.lef
export ADDITIONAL_LIBS = $(PLATFORM_DIR)/lib/fakeram45_1024x32.lib \
                         $(EYERISS_PE_RES)/eyeriss_pe_typ.lib
export ADDITIONAL_GDS  = $(EYERISS_PE_RES)/6_final.gds \
                         $(DESIGN_DIR)/../blocks/fakeram45_1024x32.gds

export DIE_AREA         = 0 0 2945 2072
export CORE_AREA        = 19 28 2926 2044
export PLACE_DENSITY    = 0.42
export MACRO_PLACE_HALO = 5 4
export MACRO_PLACEMENT_TCL  = $(DESIGN_DIR)/macro_placement.tcl
export TAPCELL_TCL          = $(DESIGN_DIR)/tapcell_chip.tcl
export PDN_TCL              = $(DESIGN_DIR)/pdn_chip.tcl
export FASTROUTE_TCL        = $(DESIGN_DIR)/route_layers_chip.tcl
export PRE_GLOBAL_ROUTE_TCL = $(DESIGN_DIR)/route_layers_chip.tcl
