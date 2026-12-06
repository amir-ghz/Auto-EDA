set clk_period 4.6
create_clock -name clk -period $clk_period [get_ports clk]
set non_clk_inputs [lsearch -inline -all -not -exact [all_inputs] [get_ports clk]]
set_input_delay  0.6 -clock clk $non_clk_inputs
set_output_delay 0.6 -clock clk [all_outputs]
set_false_path -from [get_ports {rst_n pe_id\[*\]}]
