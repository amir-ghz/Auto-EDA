// tiny_systolic_npu.v — Hierarchical 2x2 systolic NPU with 8 SRAM banks and dual clocks.
// Exercises Auto-EDA hierarchical hardening, OBS layer treaty, packed flush-band
// floorplan with central escape channel, and slow CSR clock domain separation.
`timescale 1ns / 1ps

module tiny_systolic_npu (
    input  wire        clk,          // 400 MHz datapath clock (2.5 ns)
    input  wire        csr_clk,      // 100 MHz slow CSR clock (10.0 ns, Hard Rule 3)
    input  wire        rst_n,

    // Slow CSR port
    input  wire        csr_we,
    input  wire [1:0]  csr_addr,
    input  wire [31:0] csr_wdata,
    output reg  [31:0] csr_rdata,

    // Activation SRAM host write port (4 banks x 256 x 32b = 4 KB)
    input  wire [3:0]  act_host_we,
    input  wire [7:0]  act_host_addr,
    input  wire [31:0] act_host_wdata,

    // Tile weight SRAM load port (broadcast addr/data, 1-hot tile select)
    input  wire [3:0]  wgt_tile_ce,
    input  wire        wgt_we,
    input  wire [5:0]  wgt_addr,
    input  wire [31:0] wgt_wdata,

    // Compute stream command (datapath clk domain)
    input  wire        run_step,
    input  wire        acc_clear,
    input  wire [7:0]  stream_rd_addr,
    input  wire [5:0]  stream_wgt_addr,
    input  wire        out_wr_en,
    input  wire [7:0]  out_wr_addr,

    // Output SRAM host read port (4 banks x 256 x 32b = 4 KB)
    input  wire        out_host_re,
    input  wire [1:0]  out_host_bank,
    input  wire [7:0]  out_host_addr,
    output reg  [31:0] out_host_rdata,
    output wire        tile_valid_out
);

    // -------------------------------------------------------------------------
    // 1. Slow CSR domain (100 MHz) + 2-FF synchronizer into datapath clk
    // -------------------------------------------------------------------------
    reg        csr_relu_q;
    reg [3:0]  csr_shift_q;
    reg [3:0]  csr_enable_q;
    reg [31:0] csr_scratch_q;

    always @(posedge csr_clk or negedge rst_n) begin
        if (!rst_n) begin
            csr_relu_q    <= 1'b0;
            csr_shift_q   <= 4'd0;
            csr_enable_q  <= 4'b1111;
            csr_scratch_q <= 32'hA070_EDA1;
            csr_rdata     <= 32'd0;
        end else begin
            if (csr_we) begin
                case (csr_addr)
                    2'd0: begin
                        csr_relu_q   <= csr_wdata[0];
                        csr_shift_q  <= csr_wdata[7:4];
                        csr_enable_q <= csr_wdata[11:8];
                    end
                    2'd1: csr_scratch_q <= csr_wdata;
                    default: ;
                endcase
            end
            case (csr_addr)
                2'd0: csr_rdata <= {20'd0, csr_enable_q, csr_shift_q, 3'd0, csr_relu_q};
                2'd1: csr_rdata <= csr_scratch_q;
                default: csr_rdata <= 32'h0002_0002;
            endcase
        end
    end

    reg [8:0] cfg_sync1, cfg_sync2;
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            cfg_sync1 <= 9'b1111_0000_0;
            cfg_sync2 <= 9'b1111_0000_0;
        end else begin
            cfg_sync1 <= {csr_enable_q, csr_shift_q, csr_relu_q};
            cfg_sync2 <= cfg_sync1;
        end
    end
    wire       dp_relu   = cfg_sync2[0];
    wire [3:0] dp_shift  = cfg_sync2[4:1];
    wire [3:0] dp_enable = cfg_sync2[8:5];

    // -------------------------------------------------------------------------
    // 2. Bottom macro band: 4 x fakeram45_256x32 Activation SRAM banks
    // -------------------------------------------------------------------------
    wire [31:0] act_bank_dout [0:3];
    genvar b;
    generate
        for (b = 0; b < 4; b = b + 1) begin : ACT_BANK
            wire        ce = act_host_we[b] | run_step;
            wire        we = act_host_we[b];
            wire [7:0]  ad = act_host_we[b] ? act_host_addr : stream_rd_addr;
            fakeram45_256x32 u_sram (
                .clk       (clk),
                .ce_in     (ce),
                .we_in     (we),
                .addr_in   (ad),
                .wd_in     (act_host_wdata),
                .w_mask_in ({32{we}}),
                .rd_out    (act_bank_dout[b])
            );
        end
    endgenerate

    // Systolic wave delay line: tile (r, c) sits at hop H = 2*(r + c) after SRAM read
    reg       v_pipe   [0:4];
    reg       clr_pipe [0:4];
    reg [5:0] w_pipe   [0:4];
    reg [31:0] act_r1_d1, act_r1_d2;
    integer stg;

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            for (stg = 0; stg < 5; stg = stg + 1) begin
                v_pipe[stg]   <= 1'b0;
                clr_pipe[stg] <= 1'b0;
                w_pipe[stg]   <= 6'd0;
            end
            act_r1_d1 <= 32'd0;
            act_r1_d2 <= 32'd0;
        end else begin
            v_pipe[0]   <= run_step;
            clr_pipe[0] <= acc_clear;
            w_pipe[0]   <= stream_wgt_addr;
            for (stg = 1; stg < 5; stg = stg + 1) begin
                v_pipe[stg]   <= v_pipe[stg - 1];
                clr_pipe[stg] <= clr_pipe[stg - 1];
                w_pipe[stg]   <= w_pipe[stg - 1];
            end
            act_r1_d1 <= act_bank_dout[1];
            act_r1_d2 <= act_r1_d1;
        end
    end

    // -------------------------------------------------------------------------
    // 3. Middle macro band: 2x2 Hardened pe_tile Systolic Array
    // -------------------------------------------------------------------------
    wire        t_vout [0:1][0:1];
    wire [31:0] t_aout [0:1][0:1];
    wire [31:0] t_pout [0:1][0:1];

    genvar r, c;
    generate
        for (r = 0; r < 2; r = r + 1) begin : ROW
            for (c = 0; c < 2; c = c + 1) begin : COL
                localparam integer IDX = r * 2 + c;
                localparam integer HOP = 2 * (r + c);

                wire [31:0] a_in;
                wire [31:0] p_in;
                wire        v_in;
                if (c == 0) begin : WEST_EDGE
                    assign a_in = (r == 0) ? act_bank_dout[0] : act_r1_d2;
                    assign v_in = v_pipe[HOP] & dp_enable[IDX];
                end else begin : INT_COL
                    assign a_in = t_aout[r][c - 1];
                    assign v_in = t_vout[r][c - 1] & dp_enable[IDX];
                end
                if (r == 0) begin : NORTH_EDGE
                    assign p_in = act_bank_dout[2 + c];
                end else begin : INT_ROW
                    assign p_in = t_pout[r - 1][c];
                end

                wire        clr  = clr_pipe[HOP];
                wire [5:0]  w_ad = wgt_tile_ce[IDX] ? wgt_addr : w_pipe[HOP];
                wire        w_ce = wgt_tile_ce[IDX] | v_in;

                pe_tile u_tile (
                    .clk       (clk),
                    .rst_n     (rst_n),
                    .wgt_ce    (w_ce),
                    .wgt_we    (wgt_we & wgt_tile_ce[IDX]),
                    .wgt_addr  (w_ad),
                    .wgt_wdata (wgt_wdata),
                    .valid_in  (v_in),
                    .acc_clear (clr),
                    .cfg_relu  (dp_relu),
                    .cfg_shift (dp_shift),
                    .act_in    (a_in),
                    .psum_in   (p_in),
                    .valid_out (t_vout[r][c]),
                    .act_out   (t_aout[r][c]),
                    .psum_out  (t_pout[r][c])
                );
            end
        end
    endgenerate

    assign tile_valid_out = t_vout[1][1];

    // -------------------------------------------------------------------------
    // 4. Top macro band (flush to die top): 4 x fakeram45_256x32 Output SRAMs
    // -------------------------------------------------------------------------
    wire [31:0] tile_results [0:3];
    assign tile_results[0] = t_pout[0][0];
    assign tile_results[1] = t_pout[0][1];
    assign tile_results[2] = t_pout[1][0];
    assign tile_results[3] = t_pout[1][1];

    wire [31:0] out_bank_dout [0:3];
    genvar ob;
    generate
        for (ob = 0; ob < 4; ob = ob + 1) begin : OUT_BANK
            wire       host_sel = out_host_re && (out_host_bank == ob[1:0]);
            wire       ce       = out_wr_en | host_sel;
            wire       we       = out_wr_en;
            wire [7:0] ad       = out_wr_en ? out_wr_addr : out_host_addr;
            fakeram45_256x32 u_sram (
                .clk       (clk),
                .ce_in     (ce),
                .we_in     (we),
                .addr_in   (ad),
                .wd_in     (tile_results[ob]),
                .w_mask_in ({32{we}}),
                .rd_out    (out_bank_dout[ob])
            );
        end
    endgenerate

    reg [1:0] out_bank_sel_q;
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            out_bank_sel_q <= 2'd0;
            out_host_rdata <= 32'd0;
        end else begin
            out_bank_sel_q <= out_host_bank;
            out_host_rdata <= out_bank_dout[out_bank_sel_q];
        end
    end

endmodule
