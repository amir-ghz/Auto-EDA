`timescale 1ns / 1ps

module tb_tiny_systolic_npu;
    reg clk = 0;
    reg csr_clk = 0;
    always #1.25 clk = ~clk;     // 400 MHz datapath
    always #5.00 csr_clk = ~csr_clk; // 100 MHz slow CSR

    reg         rst_n;
    reg         csr_we;
    reg  [1:0]  csr_addr;
    reg  [31:0] csr_wdata;
    wire [31:0] csr_rdata;

    reg  [3:0]  act_host_we;
    reg  [7:0]  act_host_addr;
    reg  [31:0] act_host_wdata;

    reg  [3:0]  wgt_tile_ce;
    reg         wgt_we;
    reg  [5:0]  wgt_addr;
    reg  [31:0] wgt_wdata;

    reg         run_step;
    reg         acc_clear;
    reg  [7:0]  stream_rd_addr;
    reg  [5:0]  stream_wgt_addr;
    reg         out_wr_en;
    reg  [7:0]  out_wr_addr;

    reg         out_host_re;
    reg  [1:0]  out_host_bank;
    reg  [7:0]  out_host_addr;
    wire [31:0] out_host_rdata;
    wire        tile_valid_out;

    tiny_systolic_npu u_dut (
        .clk             (clk),
        .csr_clk         (csr_clk),
        .rst_n           (rst_n),
        .csr_we          (csr_we),
        .csr_addr        (csr_addr),
        .csr_wdata       (csr_wdata),
        .csr_rdata       (csr_rdata),
        .act_host_we     (act_host_we),
        .act_host_addr   (act_host_addr),
        .act_host_wdata  (act_host_wdata),
        .wgt_tile_ce     (wgt_tile_ce),
        .wgt_we          (wgt_we),
        .wgt_addr        (wgt_addr),
        .wgt_wdata       (wgt_wdata),
        .run_step        (run_step),
        .acc_clear       (acc_clear),
        .stream_rd_addr  (stream_rd_addr),
        .stream_wgt_addr (stream_wgt_addr),
        .out_wr_en       (out_wr_en),
        .out_wr_addr     (out_wr_addr),
        .out_host_re     (out_host_re),
        .out_host_bank   (out_host_bank),
        .out_host_addr   (out_host_addr),
        .out_host_rdata  (out_host_rdata),
        .tile_valid_out  (tile_valid_out)
    );

    function signed [31:0] dot4_ref(input [31:0] a, input [31:0] w);
        reg signed [7:0] a0, a1, a2, a3, w0, w1, w2, w3;
        begin
            a0 = a[7:0];   a1 = a[15:8];  a2 = a[23:16]; a3 = a[31:24];
            w0 = w[7:0];   w1 = w[15:8];  w2 = w[23:16]; w3 = w[31:24];
            dot4_ref = (a0 * w0) + (a1 * w1) + (a2 * w2) + (a3 * w3);
        end
    endfunction

    reg [31:0] wgt_mem [0:3][0:15];
    reg [31:0] act_mem [0:3][0:15];
    integer t, k, pass_cnt, fail_cnt, seed;
    reg [8*256-1:0] vcd_path;
    reg signed [31:0] exp_t0, exp_t1, exp_t2, exp_t3;
    reg [31:0] got_b [0:3];

    initial begin
        if ($value$plusargs("vcd=%s", vcd_path)) begin
            $dumpfile(vcd_path);
            $dumpvars(0, tb_tiny_systolic_npu);
        end

        seed = 32'h4500_2026;
        pass_cnt = 0; fail_cnt = 0;
        rst_n = 0;
        csr_we = 0; csr_addr = 0; csr_wdata = 0;
        act_host_we = 0; act_host_addr = 0; act_host_wdata = 0;
        wgt_tile_ce = 0; wgt_we = 0; wgt_addr = 0; wgt_wdata = 0;
        run_step = 0; acc_clear = 0; stream_rd_addr = 0; stream_wgt_addr = 0;
        out_wr_en = 0; out_wr_addr = 0;
        out_host_re = 0; out_host_bank = 0; out_host_addr = 0;

        repeat (6) @(posedge clk);
        rst_n = 1;

        // Configure CSR: relu=0, shift=0, enable=4'b1111
        @(negedge csr_clk);
        csr_we = 1'b1; csr_addr = 2'd0; csr_wdata = 32'h0000_0F00;
        @(negedge csr_clk);
        csr_we = 1'b0;
        repeat (6) @(posedge clk);

        // Initialize 4 tiles' weights and 4 activation SRAM banks (16 entries each)
        for (t = 0; t < 4; t = t + 1) begin
            for (k = 0; k < 16; k = k + 1) begin
                @(negedge clk);
                wgt_mem[t][k] = $random(seed);
                wgt_tile_ce = (4'b0001 << t);
                wgt_we      = 1'b1;
                wgt_addr    = k[5:0];
                wgt_wdata   = wgt_mem[t][k];
            end
        end
        @(negedge clk);
        wgt_tile_ce = 4'b0000; wgt_we = 1'b0;

        for (t = 0; t < 4; t = t + 1) begin
            for (k = 0; k < 16; k = k + 1) begin
                @(negedge clk);
                // Banks 2 and 3 hold initial psum bias (0 for clean MAC test)
                act_mem[t][k] = (t < 2) ? $random(seed) : 32'd0;
                act_host_we    = (4'b0001 << t);
                act_host_addr  = k[7:0];
                act_host_wdata = act_mem[t][k];
            end
        end
        @(negedge clk);
        act_host_we = 4'b0000;

        // Run 8 independent single-shot tile evaluations & store to OUT_BANK[0..3]
        for (k = 0; k < 8; k = k + 1) begin
            @(negedge clk);
            run_step        = 1'b1;
            acc_clear       = 1'b1;
            stream_rd_addr  = k[7:0];
            stream_wgt_addr = k[5:0];
            @(negedge clk);
            run_step  = 1'b0;
            acc_clear = 1'b0;

            // Wait for wave (1,1) (hop=4 + 2-cycle tile latency) to settle
            repeat (8) @(negedge clk);
            out_wr_en   = 1'b1;
            out_wr_addr = k[7:0];
            @(negedge clk);
            out_wr_en   = 1'b0;

            // Compute exact golden outputs for all 4 tiles:
            // Tile(0,0): act_bank[0] . wgt[0] + 0
            // Tile(1,0): act_bank[1] . wgt[2] + Tile(0,0)  (North->South systolic psum chain!)
            // Tile(0,1): act_bank[0] . wgt[1] + 0          (West->East systolic act chain!)
            // Tile(1,1): act_bank[1] . wgt[3] + Tile(0,1)
            exp_t0 = dot4_ref(act_mem[0][k], wgt_mem[0][k]);
            exp_t2 = exp_t0 + dot4_ref(act_mem[1][k], wgt_mem[2][k]);
            exp_t1 = dot4_ref(act_mem[0][k], wgt_mem[1][k]);
            exp_t3 = exp_t1 + dot4_ref(act_mem[1][k], wgt_mem[3][k]);

            // Read back all 4 OUT_BANKs and verify bit-exact match
            for (t = 0; t < 4; t = t + 1) begin
                @(negedge clk);
                out_host_re   = 1'b1;
                out_host_bank = t[1:0];
                out_host_addr = k[7:0];
                @(negedge clk);
                out_host_re   = 1'b0;
                @(posedge clk);
                #0.2;
                got_b[t] = out_host_rdata;
            end

            if (got_b[0] !== exp_t0[31:0]) begin $display("FAIL k=%0d b0: got %h exp %h", k, got_b[0], exp_t0); fail_cnt = fail_cnt + 1; end else pass_cnt = pass_cnt + 1;
            if (got_b[1] !== exp_t1[31:0]) begin $display("FAIL k=%0d b1: got %h exp %h", k, got_b[1], exp_t1); fail_cnt = fail_cnt + 1; end else pass_cnt = pass_cnt + 1;
            if (got_b[2] !== exp_t2[31:0]) begin $display("FAIL k=%0d b2: got %h exp %h", k, got_b[2], exp_t2); fail_cnt = fail_cnt + 1; end else pass_cnt = pass_cnt + 1;
            if (got_b[3] !== exp_t3[31:0]) begin $display("FAIL k=%0d b3: got %h exp %h", k, got_b[3], exp_t3); fail_cnt = fail_cnt + 1; end else pass_cnt = pass_cnt + 1;
        end

        if (fail_cnt == 0 && pass_cnt == 32) begin
            $display("PASS %0d/%0d (tiny_systolic_npu bit-exact vs golden model)", pass_cnt, pass_cnt);
            $finish(0);
        end else begin
            $display("FAIL %0d mismatches (%0d passed)", fail_cnt, pass_cnt);
            $finish(1);
        end
    end
endmodule
