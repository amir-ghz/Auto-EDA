`timescale 1ns / 1ps

module tb_eyeriss_pe;
    reg clk = 0;
    always #2.5 clk = ~clk; // 200 MHz (5.0 ns, exact Eyeriss JSSC 2017 core clock)

    reg         rst_n;
    reg         cfg_we;
    reg  [7:0]  cfg_target_id;
    reg  [1:0]  cfg_addr;
    reg  [23:0] cfg_wdata;
    reg         cmd_load_weights, cmd_start_row;
    wire        pe_idle;

    reg         gin_valid;
    wire        gin_ready;
    reg  [1:0]  gin_dtype;
    reg  [3:0]  gin_rtag;
    reg  [4:0]  gin_ctag;
    reg  [15:0] gin_data;

    reg         ln_in_valid;
    wire        ln_in_ready;
    reg  [15:0] ln_in_data;
    wire        ln_out_valid;
    reg         ln_out_ready = 1'b1;
    wire [15:0] ln_out_data;

    wire        gon_in_ready;
    wire        gon_out_valid;
    reg         gon_out_ready = 1'b1;
    wire [24:0] gon_out_pkt;
    wire        evt_mac, evt_zero_skip;

    eyeriss_pe u_pe (
        .clk              (clk),
        .rst_n            (rst_n),
        .pe_id            (8'h12),
        .cfg_we           (cfg_we),
        .cfg_target_id    (cfg_target_id),
        .cfg_addr         (cfg_addr),
        .cfg_wdata        (cfg_wdata),
        .cmd_load_weights (cmd_load_weights),
        .cmd_start_row    (cmd_start_row),
        .pe_idle          (pe_idle),
        .gin_valid        (gin_valid),
        .gin_ready        (gin_ready),
        .gin_dtype        (gin_dtype),
        .gin_rtag         (gin_rtag),
        .gin_ctag         (gin_ctag),
        .gin_data         (gin_data),
        .ln_in_valid      (ln_in_valid),
        .ln_in_ready      (ln_in_ready),
        .ln_in_data       (ln_in_data),
        .ln_out_valid     (ln_out_valid),
        .ln_out_ready     (ln_out_ready),
        .ln_out_data      (ln_out_data),
        .gon_in_valid     (1'b0),
        .gon_in_ready     (gon_in_ready),
        .gon_in_pkt       (25'd0),
        .gon_out_valid    (gon_out_valid),
        .gon_out_ready    (gon_out_ready),
        .gon_out_pkt      (gon_out_pkt),
        .evt_mac          (evt_mac),
        .evt_zero_skip    (evt_zero_skip)
    );

    // Verify 64-bit RLC encoder -> decoder round-trip in the same unit testbench
    reg         rlc_in_valid, rlc_in_last;
    wire        rlc_in_ready;
    reg  [15:0] rlc_in_data;
    wire        pkt_valid, pkt_ready;
    wire [63:0] pkt_data;
    wire        rlc_dec_valid, rlc_dec_last;
    wire [15:0] rlc_dec_data;

    eyeriss_rlc_enc u_enc (
        .clk       (clk),
        .rst_n     (rst_n),
        .in_valid  (rlc_in_valid),
        .in_ready  (rlc_in_ready),
        .in_data   (rlc_in_data),
        .in_last   (rlc_in_last),
        .pkt_valid (pkt_valid),
        .pkt_ready (pkt_ready),
        .pkt_data  (pkt_data)
    );
    eyeriss_rlc_dec u_dec (
        .clk       (clk),
        .rst_n     (rst_n),
        .pkt_valid (pkt_valid),
        .pkt_ready (pkt_ready),
        .pkt_data  (pkt_data),
        .dec_valid (rlc_dec_valid),
        .dec_ready (1'b1),
        .dec_data  (rlc_dec_data),
        .dec_last  (rlc_dec_last)
    );

    localparam integer S = 3, C = 2, M = 2, E = 6; // W_in = E + S - 1 = 8
    reg signed [15:0] wgt  [0:C-1][0:S-1][0:M-1];
    reg signed [15:0] ifmp [0:C-1][0:7];
    reg signed [15:0] seed_psum [0:E*M-1];
    reg signed [15:0] gold_out  [0:E*M-1];
    reg signed [15:0] got_out   [0:E*M-1];

    reg [15:0] rlc_vec [0:49];
    reg [15:0] rlc_got [0:49];
    integer rlc_rx_cnt, mac_cnt, skip_cnt;

    always @(posedge clk) begin
        if (!rst_n) begin
            mac_cnt  <= 0;
            skip_cnt <= 0;
        end else begin
            if (rlc_dec_valid) begin
                rlc_got[rlc_rx_cnt] <= rlc_dec_data;
                rlc_rx_cnt <= rlc_rx_cnt + 1;
            end
            if (evt_mac)       mac_cnt  <= mac_cnt + 1;
            if (evt_zero_skip) skip_cnt <= skip_cnt + M;
        end
    end

    integer ic, s, m, e, out_cnt, i, ln_i, fails, seed;
    integer acc;

    initial begin
        #50000;
        $display("TIMEOUT: state=%0d rlc_rx=%0d wgt_wr=%0d if_cnt=%0d out_cnt=%0d",
                 u_pe.state, rlc_rx_cnt, u_pe.wgt_wr_cnt, u_pe.if_cnt, out_cnt);
        $finish(2);
    end

    initial begin
        seed = 32'h2017_0168;
        fails = 0;
        rlc_rx_cnt = 0;
        rst_n = 0;
        cfg_we = 0; cfg_target_id = 0; cfg_addr = 0; cfg_wdata = 0;
        cmd_load_weights = 0; cmd_start_row = 0;
        gin_valid = 0; gin_dtype = 0; gin_rtag = 0; gin_ctag = 0; gin_data = 0;
        ln_in_valid = 0; ln_in_data = 0;
        rlc_in_valid = 0; rlc_in_last = 0; rlc_in_data = 0;

        repeat (4) @(posedge clk);
        rst_n = 1;
        @(posedge clk);

        // 1. Test 64-bit RLC round-trip on 50 sparse activation words
        for (i = 0; i < 50; i = i + 1)
            rlc_vec[i] = ((i % 3 == 0) || (i == 49)) ? (16'h0100 + i[15:0]) : 16'h0000;

        i = 0;
        while (i < 50) begin
            @(negedge clk);
            rlc_in_valid = 1'b1;
            rlc_in_data  = rlc_vec[i];
            rlc_in_last  = (i == 49);
            @(posedge clk);
            if (rlc_in_ready) i = i + 1;
        end
        @(negedge clk);
        rlc_in_valid = 1'b0; rlc_in_last = 1'b0;
        repeat (80) @(posedge clk);

        if (rlc_rx_cnt !== 50) begin
            $display("FAIL RLC count: got %0d exp 50", rlc_rx_cnt);
            fails = fails + 1;
        end
        for (i = 0; i < 50; i = i + 1) begin
            if (rlc_got[i] !== rlc_vec[i]) begin
                $display("FAIL RLC[%0d]: got %h exp %h", i, rlc_got[i], rlc_vec[i]);
                fails = fails + 1;
            end
        end

        // 2. Configure PE: pe_id=8'h12 (col=2), S=3, C=2, M=2, E=6 -> total_wgt=12, total_out=12
        @(negedge clk);
        cfg_we = 1; cfg_target_id = 8'h12; cfg_addr = 2'd0;
        cfg_wdata = {5'd0, 1'b1, 5'h1F, 4'd2, 5'd5, 4'd2};
        @(negedge clk);
        cfg_addr = 2'd1;
        cfg_wdata = {5'd0, 5'd6, 5'd2, 5'd2, 4'd3};
        @(negedge clk);
        cfg_addr = 2'd2;
        cfg_wdata = {4'd0, 5'd12, 8'd12, 4'd0, 1'b0, 1'b1, 1'b1};
        @(negedge clk);
        cfg_we = 0;

        for (ic = 0; ic < C; ic = ic + 1) begin
            for (s = 0; s < S; s = s + 1)
                for (m = 0; m < M; m = m + 1)
                    wgt[ic][s][m] = ($random(seed) % 15) - 7;
            for (i = 0; i < 8; i = i + 1)
                ifmp[ic][i] = ((i + ic) % 2 == 0) ? 16'sd0 : (($random(seed) % 25) - 12);
        end
        for (i = 0; i < E * M; i = i + 1)
            seed_psum[i] = ($random(seed) % 40) - 20;

        for (e = 0; e < E; e = e + 1) begin
            for (m = 0; m < M; m = m + 1) begin
                acc = seed_psum[e * M + m];
                for (ic = 0; ic < C; ic = ic + 1)
                    for (s = 0; s < S; s = s + 1)
                        acc = acc + ifmp[ic][e + s] * wgt[ic][s][m];
                gold_out[e * M + m] = acc[15:0];
            end
        end

        @(negedge clk); cmd_load_weights = 1;
        @(negedge clk); cmd_load_weights = 0;
        for (ic = 0; ic < C; ic = ic + 1) begin
            for (s = 0; s < S; s = s + 1) begin
                for (m = 0; m < M; m = m + 1) begin
                    @(negedge clk);
                    gin_valid = 1; gin_dtype = 2'b01; gin_rtag = 4'd7; gin_ctag = 5'd1; gin_data = 16'hDEAD;
                    @(negedge clk);
                    gin_valid = 1; gin_dtype = 2'b01; gin_rtag = 4'd2; gin_ctag = 5'd3; gin_data = wgt[ic][s][m];
                    @(negedge clk);
                    gin_valid = 0;
                    repeat (2) @(posedge clk);
                end
            end
        end
        wait (pe_idle == 1'b1);

        @(negedge clk); cmd_start_row = 1;
        @(negedge clk); cmd_start_row = 0;

        out_cnt = 0;
        fork
            begin
                for (ln_i = 0; ln_i < E * M; ln_i = ln_i + 1) begin
                    @(negedge clk);
                    ln_in_valid = 1; ln_in_data = seed_psum[ln_i];
                    @(posedge clk);
                    while (!ln_in_ready) @(posedge clk);
                    @(negedge clk);
                    ln_in_valid = 0;
                end
            end
            begin
                for (ic = 0; ic < C; ic = ic + 1) begin
                    for (i = 0; i < 8; i = i + 1) begin
                        @(negedge clk);
                        gin_valid = 1; gin_dtype = 2'b10; gin_rtag = 4'd2; gin_ctag = 5'd5;
                        gin_data = ifmp[ic][i];
                        @(posedge clk);
                        while (!gin_ready) @(posedge clk);
                        @(negedge clk);
                        gin_valid = 0;
                    end
                end
            end
            begin
                while (out_cnt < E * M) begin
                    @(posedge clk);
                    if (gon_out_valid && gon_out_ready) begin
                        if (gon_out_pkt[24:21] !== 4'h2 || gon_out_pkt[20:16] !== out_cnt[4:0]) begin
                            $display("FAIL GON tag: col=%0d idx=%0d", gon_out_pkt[24:21], gon_out_pkt[20:16]);
                            fails = fails + 1;
                        end
                        got_out[gon_out_pkt[20:16]] = gon_out_pkt[15:0];
                        out_cnt = out_cnt + 1;
                    end
                end
            end
        join

        for (i = 0; i < E * M; i = i + 1) begin
            if (got_out[i] !== gold_out[i]) begin
                $display("FAIL psum[%0d]: got %0d exp %0d", i, $signed(got_out[i]), $signed(gold_out[i]));
                fails = fails + 1;
            end
        end

        if (skip_cnt == 0) begin
            $display("FAIL zero-skipping counter remained 0 on 50%% sparse input");
            fails = fails + 1;
        end

        if (fails == 0) begin
            $display("PASS: eyeriss_pe + 64b RLC bit-exact (50/50 RLC, %0d/%0d psums, macs=%0d, zero_skips=%0d)",
                     E * M, E * M, mac_cnt, skip_cnt);
            $finish(0);
        end else begin
            $display("FAIL: %0d errors", fails);
            $finish(1);
        end
    end
endmodule
