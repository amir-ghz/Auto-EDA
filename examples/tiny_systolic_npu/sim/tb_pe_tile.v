`timescale 1ns / 1ps

module tb_pe_tile;
    reg         clk = 0;
    always #1.25 clk = ~clk; // 400 MHz

    reg         rst_n;
    reg         wgt_ce, wgt_we;
    reg  [5:0]  wgt_addr;
    reg  [31:0] wgt_wdata;
    reg         valid_in, acc_clear, cfg_relu;
    reg  [3:0]  cfg_shift;
    reg  [31:0] act_in, psum_in;
    wire        valid_out;
    wire [31:0] act_out, psum_out;

    pe_tile u_dut (
        .clk       (clk),
        .rst_n     (rst_n),
        .wgt_ce    (wgt_ce),
        .wgt_we    (wgt_we),
        .wgt_addr  (wgt_addr),
        .wgt_wdata (wgt_wdata),
        .valid_in  (valid_in),
        .acc_clear (acc_clear),
        .cfg_relu  (cfg_relu),
        .cfg_shift (cfg_shift),
        .act_in    (act_in),
        .psum_in   (psum_in),
        .valid_out (valid_out),
        .act_out   (act_out),
        .psum_out  (psum_out)
    );

    reg [31:0] gold_wgt [0:63];
    reg signed [31:0] gold_acc;

    function signed [31:0] dot4_ref(input [31:0] a, input [31:0] w);
        reg signed [7:0] a0, a1, a2, a3, w0, w1, w2, w3;
        begin
            a0 = a[7:0];   a1 = a[15:8];  a2 = a[23:16]; a3 = a[31:24];
            w0 = w[7:0];   w1 = w[15:8];  w2 = w[23:16]; w3 = w[31:24];
            dot4_ref = (a0 * w0) + (a1 * w1) + (a2 * w2) + (a3 * w3);
        end
    endfunction

    integer i, pass_cnt, fail_cnt;
    reg [31:0] exp_q0, exp_q1;
    reg [31:0] act_q0, act_q1;
    reg        val_q0, val_q1;
    reg signed [32:0] sum33;
    reg signed [31:0] sat32, sh32;
    reg [31:0] post32;
    integer seed;

    initial begin
        seed = 32'h2026_0EDA;
        pass_cnt = 0;
        fail_cnt = 0;
        rst_n = 0;
        wgt_ce = 0; wgt_we = 0; wgt_addr = 0; wgt_wdata = 0;
        valid_in = 0; acc_clear = 0; cfg_relu = 1; cfg_shift = 4'd2;
        act_in = 0; psum_in = 0;
        gold_acc = 0;
        exp_q0 = 0; exp_q1 = 0; act_q0 = 0; act_q1 = 0; val_q0 = 0; val_q1 = 0;

        repeat (4) @(posedge clk);
        rst_n = 1;
        @(posedge clk);

        // Load 64 weight vectors into local SRAM
        for (i = 0; i < 64; i = i + 1) begin
            @(negedge clk);
            gold_wgt[i] = $random(seed);
            wgt_ce = 1'b1;
            wgt_we = 1'b1;
            wgt_addr = i[5:0];
            wgt_wdata = gold_wgt[i];
        end
        @(negedge clk);
        wgt_we = 1'b0;
        wgt_ce = 1'b0;

        // Stream 64 MAC vectors back-to-back and check 2-cycle delayed output
        for (i = 0; i < 66; i = i + 1) begin
            @(negedge clk);
            if (i < 64) begin
                valid_in  = 1'b1;
                wgt_ce    = 1'b1;
                wgt_addr  = i[5:0];
                acc_clear = (i % 8 == 0);
                act_in    = (i == 0) ? 32'h7f7f_7f7f : ((i == 1) ? 32'h8080_8080 : $random(seed));
                psum_in   = (i % 8 == 0) ? {{20{act_in[11]}}, act_in[11:0]} : 32'd0;

                sum33 = (acc_clear ? $signed(psum_in) : gold_acc) + dot4_ref(act_in, gold_wgt[i]);
                if (sum33[32] != sum33[31])
                    sat32 = sum33[32] ? 32'sh8000_0000 : 32'sh7fff_ffff;
                else
                    sat32 = sum33[31:0];
                gold_acc = sat32;
                sh32 = sat32 >>> cfg_shift;
                post32 = (cfg_relu && sh32[31]) ? 32'd0 : sh32[31:0];
            end else begin
                valid_in = 1'b0;
                wgt_ce   = 1'b0;
                post32   = 32'd0;
            end

            @(posedge clk);
            #0.2;
            if (val_q0) begin
                if (valid_out !== 1'b1 || psum_out !== exp_q0 || act_out !== act_q0) begin
                    $display("FAIL vec %0d: got psum=%h act=%h, exp psum=%h act=%h",
                             i - 1, psum_out, act_out, exp_q0, act_q0);
                    fail_cnt = fail_cnt + 1;
                end else begin
                    pass_cnt = pass_cnt + 1;
                end
            end
            val_q0 = valid_in; exp_q0 = post32; act_q0 = act_in;
        end

        if (fail_cnt == 0 && pass_cnt == 64) begin
            $display("PASS %0d/%0d (pe_tile bit-exact vs golden model)", pass_cnt, pass_cnt);
            $finish(0);
        end else begin
            $display("FAIL %0d mismatches (%0d passed)", fail_cnt, pass_cnt);
            $finish(1);
        end
    end
endmodule
