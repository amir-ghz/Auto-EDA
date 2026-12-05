create_clock -name clk     -period 2.5  [get_ports clk]
create_clock -name csr_clk -period 10.0 [get_ports csr_clk]
set_clock_groups -asynchronous -group [get_clocks clk] -group [get_clocks csr_clk]

set csr_ports [get_ports {csr_we csr_addr* csr_wdata* csr_rdata*}]
set_input_delay  2.0 -clock csr_clk [get_ports {csr_we csr_addr* csr_wdata*}]
set_output_delay 2.0 -clock csr_clk [get_ports {csr_rdata*}]

set dp_inputs [get_ports {rst_n act_host_* wgt_* run_step acc_clear stream_* out_wr_* out_host_re out_host_bank* out_host_addr*}]
set_input_delay  0.5 -clock clk $dp_inputs
set_output_delay 0.5 -clock clk [get_ports {out_host_rdata* tile_valid_out}]
set_false_path -from [get_ports rst_n]
