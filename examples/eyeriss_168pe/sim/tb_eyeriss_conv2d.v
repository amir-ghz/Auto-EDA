// tb_eyeriss_conv2d.v — End-to-end 168-PE (12x14) Row-Stationary 2D Convolution Testbench.
//
// Workload (activates all 12 x 14 = 168 PEs simultaneously):
//   - Input tensor : C = 2, H_in = 16, W_in = 10 (320 16-bit words, ~55% ReLU zeros)
//   - Filter bank  : M_tot = 8 (4 row-groups x M=2), C = 2, R = 3, S = 3 (144 weights)
//   - Output tensor: M_tot = 8, H_out = 14 (cols 0..13), E = 8 (896 words, 16,128 MACs)
//   - Full flow    : 64b RLC ingress -> 108 KB GLB -> GIN multicast -> 168-PE RS Conv2D
//                    + zero-skipping + 3-row LN reduction + ReLU + GON -> 64b RLC egress.
`timescale 1ns / 1ps

module tb_eyeriss_conv2d;
    reg clk = 0;
    always #2.5 clk = ~clk; // 200 MHz (5.0 ns, exact Eyeriss JSSC 2017 core clock)

    reg         rst_n;
    reg         host_req;
    reg         host_we;
    reg  [19:0] host_addr;
    reg  [31:0] host_wdata;
    wire [31:0] host_rdata;
    wire        host_ack;

    wire        rlc_in_valid;
    wire        rlc_in_ready;
    wire [63:0] rlc_in_pkt;

    wire        rlc_out_valid;
    wire        rlc_out_ready;
    wire [63:0] rlc_out_pkt;

    wire        busy;
    wire        irq_done;

    eyeriss_top dut (
        .clk           (clk),
        .rst_n         (rst_n),
        .host_req      (host_req),
        .host_we       (host_we),
        .host_addr     (host_addr),
        .host_wdata    (host_wdata),
        .host_rdata    (host_rdata),
        .host_ack      (host_ack),
        .rlc_in_valid  (rlc_in_valid),
        .rlc_in_ready  (rlc_in_ready),
        .rlc_in_pkt    (rlc_in_pkt),
        .rlc_out_valid (rlc_out_valid),
        .rlc_out_ready (rlc_out_ready),
        .rlc_out_pkt   (rlc_out_pkt),
        .busy          (busy),
        .irq_done      (irq_done)
    );

    // Off-chip DRAM-side RLC compressor (feeds dut.rlc_in) and decompressor (checks dut.rlc_out)
    reg         tb_enc_valid, tb_enc_last;
    wire        tb_enc_ready;
    reg  [15:0] tb_enc_data;

    eyeriss_rlc_enc u_tb_enc (
        .clk       (clk),
        .rst_n     (rst_n),
        .in_valid  (tb_enc_valid),
        .in_ready  (tb_enc_ready),
        .in_data   (tb_enc_data),
        .in_last   (tb_enc_last),
        .pkt_valid (rlc_in_valid),
        .pkt_ready (rlc_in_ready),
        .pkt_data  (rlc_in_pkt)
    );

    wire        tb_dec_valid, tb_dec_last;
    wire [15:0] tb_dec_data;

    eyeriss_rlc_dec u_tb_dec (
        .clk       (clk),
        .rst_n     (rst_n),
        .pkt_valid (rlc_out_valid),
        .pkt_ready (rlc_out_ready),
        .pkt_data  (rlc_out_pkt),
        .dec_valid (tb_dec_valid),
        .dec_ready (1'b1),
        .dec_data  (tb_dec_data),
        .dec_last  (tb_dec_last)
    );

    localparam integer C_IN    = 2;
    localparam integer H_IN    = 16;
    localparam integer W_IN    = 10;
    localparam integer R_FILT  = 3;
    localparam integer S_FILT  = 3;
    localparam integer K_GRP   = 4;  // 4 vertical 3-row groups -> 4 * 3 = 12 PE rows
    localparam integer M_PER_G = 2;  // 2 output channels per group -> M_TOT = 8
    localparam integer H_OUT   = 14; // 16 - 3 + 1 = 14 -> all 14 PE columns
    localparam integer E_OUT   = 8;  // 10 - 3 + 1 = 8
    localparam integer TOT_OUT = K_GRP * H_OUT * E_OUT * M_PER_G; // 896 words

    reg signed [15:0] weights [0:K_GRP-1][0:R_FILT-1][0:C_IN-1][0:S_FILT-1][0:M_PER_G-1];
    reg signed [15:0] ifmaps  [0:C_IN-1][0:H_IN-1][0:W_IN-1];
    reg [15:0]        gold_stream [0:TOT_OUT-1];
    reg [15:0]        got_stream  [0:TOT_OUT-1];

    integer rx_out_cnt, rlc_in_pkts, rlc_out_pkts;

    always @(posedge clk) begin
        if (!rst_n) begin
            rx_out_cnt   <= 0;
            rlc_in_pkts  <= 0;
            rlc_out_pkts <= 0;
        end else begin
            if (rlc_in_valid && rlc_in_ready)   rlc_in_pkts  <= rlc_in_pkts + 1;
            if (rlc_out_valid && rlc_out_ready) rlc_out_pkts <= rlc_out_pkts + 1;
            if (tb_dec_valid) begin
                if (rx_out_cnt < TOT_OUT)
                    got_stream[rx_out_cnt] <= tb_dec_data;
                rx_out_cnt <= rx_out_cnt + 1;
            end
        end
    end

    task host_write(input [19:0] addr, input [31:0] wdata);
        begin
            @(negedge clk);
            host_req   = 1'b1;
            host_we    = 1'b1;
            host_addr  = addr;
            host_wdata = wdata;
            @(posedge clk);
            while (!host_ack) @(posedge clk);
            @(negedge clk);
            host_req = 1'b0;
            host_we  = 1'b0;
        end
    endtask

    task host_read(input [19:0] addr, output [31:0] rdata);
        begin
            @(negedge clk);
            host_req   = 1'b1;
            host_we    = 1'b0;
            host_addr  = addr;
            host_wdata = 32'd0;
            @(posedge clk);
            while (!host_ack) @(posedge clk);
            rdata = host_rdata;
            @(negedge clk);
            host_req = 1'b0;
        end
    endtask

    integer g, rf, ic, sf, m, h, w, ey, ex, idx, fails, seed, acc;
    integer pe_r, pe_c;
    reg [31:0] rd_stat, act_cyc, tot_macs, tot_skips;
    reg [1023:0] vcd_path;

    initial begin
        if ($value$plusargs("vcd=%s", vcd_path)) begin
            $dumpfile(vcd_path);
            $dumpvars(0, dut);
        end
    end

    initial begin
        #1500000;
        $display("TIMEOUT: top_state=%0d gon_rx=%0d rx_out=%0d all_idle=%b",
                 dut.top_state, dut.gon_rx_count, rx_out_cnt, dut.all_pe_idle);
        $finish(2);
    end

    initial begin
        seed = 32'h2017_0168;
        fails = 0;
        rst_n = 0;
        host_req = 0; host_we = 0; host_addr = 0; host_wdata = 0;
        tb_enc_valid = 0; tb_enc_last = 0; tb_enc_data = 0;

        repeat (6) @(posedge clk);
        rst_n = 1;
        repeat (2) @(posedge clk);

        // 1. Generate deterministic weights & ~55% sparse ReLU-like input feature maps
        for (g = 0; g < K_GRP; g = g + 1)
            for (rf = 0; rf < R_FILT; rf = rf + 1)
                for (ic = 0; ic < C_IN; ic = ic + 1)
                    for (sf = 0; sf < S_FILT; sf = sf + 1)
                        for (m = 0; m < M_PER_G; m = m + 1)
                            weights[g][rf][ic][sf][m] = ($random(seed) % 13) - 6;

        for (ic = 0; ic < C_IN; ic = ic + 1)
            for (h = 0; h < H_IN; h = h + 1)
                for (w = 0; w < W_IN; w = w + 1)
                    ifmaps[ic][h][w] = (((ic * 7 + h * 3 + w) % 9) < 5) ? 16'sd0 : (($random(seed) % 16) + 1);

        // 2. Compute golden 2D multi-channel Conv2D + ReLU in exact egress bank/col/e/m order
        idx = 0;
        for (g = 0; g < K_GRP; g = g + 1) begin
            for (ey = 0; ey < H_OUT; ey = ey + 1) begin
                for (ex = 0; ex < E_OUT; ex = ex + 1) begin
                    for (m = 0; m < M_PER_G; m = m + 1) begin
                        acc = 0;
                        for (ic = 0; ic < C_IN; ic = ic + 1)
                            for (rf = 0; rf < R_FILT; rf = rf + 1)
                                for (sf = 0; sf < S_FILT; sf = sf + 1)
                                    acc = acc + ifmaps[ic][ey + rf][ex + sf] * weights[g][rf][ic][sf][m];
                        if (acc > 32767)  acc = 32767;
                        if (acc < -32768) acc = -32768;
                        if (acc < 0)      acc = 0; // ReLU enabled on bottom rows
                        gold_stream[idx] = acc[15:0];
                        idx = idx + 1;
                    end
                end
            end
        end

        // 3. Stream 144 weights into GLB Bank 0 (0x0000) via 64-bit RLC ingress
        host_write(20'h0_0001, 32'h0000_0000);
        idx = 0;
        for (g = 0; g < K_GRP; g = g + 1)
            for (rf = 0; rf < R_FILT; rf = rf + 1)
                for (ic = 0; ic < C_IN; ic = ic + 1)
                    for (sf = 0; sf < S_FILT; sf = sf + 1)
                        for (m = 0; m < M_PER_G; m = m + 1) begin
                            @(negedge clk);
                            tb_enc_valid = 1'b1;
                            tb_enc_data  = weights[g][rf][ic][sf][m];
                            tb_enc_last  = (idx == 143);
                            @(posedge clk);
                            while (!tb_enc_ready) @(posedge clk);
                            idx = idx + 1;
                        end
        @(negedge clk);
        tb_enc_valid = 1'b0; tb_enc_last = 1'b0;
        begin : WAIT_WGT_RLC
            rd_stat = 0;
            while (!rd_stat[4]) host_read(20'h0_0000, rd_stat);
        end

        // 4. Stream 320 sparse ifmap words into GLB Bank 2 (0x1000) via 64-bit RLC ingress
        host_write(20'h0_0001, 32'h0000_1000);
        idx = 0;
        for (ic = 0; ic < C_IN; ic = ic + 1)
            for (h = 0; h < H_IN; h = h + 1)
                for (w = 0; w < W_IN; w = w + 1) begin
                    @(negedge clk);
                    tb_enc_valid = 1'b1;
                    tb_enc_data  = ifmaps[ic][h][w];
                    tb_enc_last  = (idx == 319);
                    @(posedge clk);
                    while (!tb_enc_ready) @(posedge clk);
                    idx = idx + 1;
                end
        @(negedge clk);
        tb_enc_valid = 1'b0; tb_enc_last = 1'b0;
        begin : WAIT_IF_RLC
            rd_stat = 0;
            while (!rd_stat[4]) host_read(20'h0_0000, rd_stat);
        end

        // 5. Broadcast common shape (S=3, C=2, M=2, E=8) to all 168 PEs, then set per-PE RS tags
        //    cfg_addr = 1: {5'd0, E=5'd8, M=5'd2, C=5'd2, S=4'd3}
        host_write({2'b01, 8'd0, 8'hFF, 2'd1}, {5'd0, 5'd8, 5'd2, 5'd2, 4'd3});

        for (pe_r = 0; pe_r < 12; pe_r = pe_r + 1) begin
            rf = pe_r % 3;
            for (pe_c = 0; pe_c < 14; pe_c = pe_c + 1) begin
                // cfg_addr = 0: en=1, filt_c=ALL, filt_r=pe_r, ifmap_c=(rf + pe_c), ifmap_r=ALL
                host_write({2'b01, 8'd0, pe_r[3:0], pe_c[3:0], 2'd0},
                           {5'd0, 1'b1, 5'h1F, pe_r[3:0], (rf[4:0] + pe_c[4:0]), 4'hF});
                // cfg_addr = 2: total_out=16, total_wgt=12, shift=0, relu=(rf==2), send_gon=(rf==2), use_ln=(rf!=0)
                host_write({2'b01, 8'd0, pe_r[3:0], pe_c[3:0], 2'd2},
                           {4'd0, 5'd16, 8'd12, 4'd0, (rf == 2), (rf == 2), (rf != 0)});
            end
        end

        // 6. Configure top-level GIN / GON / RLC descriptors & run autonomous Conv2D
        //    CSR 0x02: wgt_base=0x0000, num_wgt_rows=12, wgt_words_per_row=12 (S*C*M)
        host_write(20'h0_0002, {4'd0, 8'd12, 4'd12, 16'h0000});
        //    CSR 0x03: ifmap_base=0x1000, ich_c=2, img_h=16
        host_write(20'h0_0003, {6'd0, 5'd16, 5'd2, 16'h1000});
        //    CSR 0x04: expected_gon=896, gon_col_stride=16 (E*M), img_w=10
        host_write(20'h0_0004, {16'd896, 3'd0, 5'd16, 8'd10});
        //    CSR 0x06: rlc_words_per_bank=224 (14*16), rlc_bank_mask=12'h924 (rows 2, 5, 8, 11)
        host_write(20'h0_0006, {9'd0, 11'd224, 12'h924});

        // Clear telemetry & launch Weight Broadcast across 168 PEs
        host_write(20'h0_0000, 32'h0000_0009);
        @(posedge irq_done);
        @(posedge clk);

        // Launch 168-PE Row-Stationary 2D Convolution + LN + ReLU + GON Writeback
        host_write(20'h0_0000, 32'h0000_0002);
        @(posedge irq_done);
        repeat (4) @(posedge clk);

        host_read(20'h0_0008, act_cyc);
        host_read(20'h0_0009, tot_macs);
        host_read(20'h0_000A, tot_skips);

        // Launch 64-bit RLC Output Egress across Banks 17, 20, 23, 26
        host_write(20'h0_0000, 32'h0000_0004);
        @(posedge irq_done);
        repeat (40) @(posedge clk);

        // 7. Verify output count, bit-exact Conv2D+ReLU values, and MAC conservation
        if (rx_out_cnt !== TOT_OUT) begin
            $display("FAIL output word count: got %0d exp %0d", rx_out_cnt, TOT_OUT);
            fails = fails + 1;
        end

        for (idx = 0; idx < TOT_OUT; idx = idx + 1) begin
            if (got_stream[idx] !== gold_stream[idx]) begin
                if (fails < 10)
                    $display("FAIL out[%0d]: got %0d exp %0d", idx, got_stream[idx], gold_stream[idx]);
                fails = fails + 1;
            end
        end

        if ((tot_macs + tot_skips * M_PER_G) !== 16128) begin
            $display("FAIL MAC conservation: macs=%0d + skips*M=%0d != 16128",
                     tot_macs, tot_skips * M_PER_G);
            fails = fails + 1;
        end

        if (fails == 0) begin
            $display("PASS: 168-PE Eyeriss Conv2D+ReLU+RLC bit-exact (%0d/%0d outputs, macs=%0d, zero_skipped_macs=%0d, active_cycles=%0d, rlc_in_pkts=%0d, rlc_out_pkts=%0d)",
                     TOT_OUT, TOT_OUT, tot_macs, tot_skips * M_PER_G, act_cyc, rlc_in_pkts, rlc_out_pkts);
            $finish(0);
        end else begin
            $display("FAIL: %0d errors", fails);
            $finish(1);
        end
    end
endmodule
