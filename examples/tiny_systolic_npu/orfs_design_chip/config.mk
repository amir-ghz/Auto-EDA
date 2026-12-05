export DESIGN_NAME   = tiny_systolic_npu
export PLATFORM      = nangate45
export NPU_WORK_ROOT ?= $(DESIGN_DIR)/../work

export VERILOG_FILES = $(DESIGN_DIR)/../rtl/sram_macros.v \
                       $(DESIGN_DIR)/../rtl/tiny_systolic_npu.v
export SDC_FILE      = $(DESIGN_DIR)/constraint.sdc

export ADDITIONAL_LEFS = $(PLATFORM_DIR)/lef/fakeram45_256x32.lef \
                         $(NPU_WORK_ROOT)/pe_tile/results/nangate45/pe_tile/base/pe_tile.lef
export ADDITIONAL_LIBS = $(PLATFORM_DIR)/lib/fakeram45_256x32.lib \
                         $(NPU_WORK_ROOT)/pe_tile/results/nangate45/pe_tile/base/pe_tile_typ.lib
export ADDITIONAL_GDS  = $(NPU_WORK_ROOT)/pe_tile/results/nangate45/pe_tile/base/6_final.gds \
                         $(DESIGN_DIR)/../blocks/fakeram45_256x32.gds

export DIE_AREA         = 0 0 540 720
export CORE_AREA        = 24 24 516 696
export PLACE_DENSITY    = 0.38
export MACRO_PLACE_HALO = 6 6
export MACRO_PLACEMENT_TCL  = $(DESIGN_DIR)/macro_placement.tcl
export PDN_TCL              = $(DESIGN_DIR)/pdn_chip.tcl
export PRE_GLOBAL_ROUTE_TCL = $(DESIGN_DIR)/route_layers_chip.tcl
