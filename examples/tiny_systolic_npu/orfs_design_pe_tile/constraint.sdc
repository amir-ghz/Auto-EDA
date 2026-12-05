set clk_period 2.5
create_clock -name clk -period $clk_period [get_ports clk]
set non_clk_inputs [lsearch -inline -all -not -exact [all_inputs] [get_ports clk]]
set_input_delay  [expr $clk_period * 0.2] -clock clk $non_clk_inputs
set_output_delay [expr $clk_period * 0.2] -clock clk [all_outputs]
