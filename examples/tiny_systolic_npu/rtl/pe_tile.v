// pe_tile.v — Hardened 4-lane INT8 dot-product systolic tile with local weight SRAM.
// Part of Auto-EDA examples/tiny_systolic_npu (public reference design).
`timescale 1ns / 1ps

module pe_tile (
    input  wire        clk,
    input  wire        rst_n,

    // Weight SRAM load port (64 x 32b = 4 INT8 weights per address)
    input  wire        wgt_ce,
    input  wire        wgt_we,
    input  wire [5:0]  wgt_addr,
    input  wire [31:0] wgt_wdata,

    // Datapath control & post-op configuration (synchronized upstream)
    input  wire        valid_in,
    input  wire        acc_clear,
    input  wire        cfg_relu,
    input  wire [3:0]  cfg_shift,

    // Systolic West->East activations (4 x INT8 packed) and North->South partial sums
    input  wire [31:0] act_in,
    input  wire [31:0] psum_in,
    output reg         valid_out,
    output reg  [31:0] act_out,
    output reg  [31:0] psum_out
);

    wire [31:0] wgt_rdata;

    fakeram45_64x32 u_wgt_sram (
        .clk       (clk),
        .ce_in     (wgt_ce),
        .we_in     (wgt_we),
        .addr_in   (wgt_addr),
        .wd_in     (wgt_wdata),
        .w_mask_in ({32{wgt_we}}),
        .rd_out    (wgt_rdata)
    );

    // Stage 1: align activation & partial sum with 1-cycle synchronous SRAM read
    reg        s1_valid;
    reg        s1_clear;
    reg [31:0] s1_act;
    reg [31:0] s1_psum;

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            s1_valid <= 1'b0;
            s1_clear <= 1'b0;
            s1_act   <= 32'd0;
            s1_psum  <= 32'd0;
        end else begin
            s1_valid <= valid_in;
            s1_clear <= acc_clear;
            s1_act   <= act_in;
            s1_psum  <= psum_in;
        end
    end

    // 4-lane signed INT8 products + adder reduction
    wire signed [7:0]  a0 = s1_act[7:0];
    wire signed [7:0]  a1 = s1_act[15:8];
    wire signed [7:0]  a2 = s1_act[23:16];
    wire signed [7:0]  a3 = s1_act[31:24];

    wire signed [7:0]  w0 = wgt_rdata[7:0];
    wire signed [7:0]  w1 = wgt_rdata[15:8];
    wire signed [7:0]  w2 = wgt_rdata[23:16];
    wire signed [7:0]  w3 = wgt_rdata[31:24];

    wire signed [15:0] p0 = a0 * w0;
    wire signed [15:0] p1 = a1 * w1;
    wire signed [15:0] p2 = a2 * w2;
    wire signed [15:0] p3 = a3 * w3;

    wire signed [17:0] dot4 = (p0 + p1) + (p2 + p3);

    // Stage 2: accumulate + optional systolic psum_in + shift/ReLU output
    reg signed [31:0] acc_reg;
    wire signed [31:0] base_val = s1_clear ? $signed(s1_psum) : acc_reg;
    wire signed [32:0] sum_ext  = {base_val[31], base_val} + {{15{dot4[17]}}, dot4};

    // Saturate 33-bit sum to signed 32-bit
    wire signed [31:0] sum_sat = (sum_ext[32] != sum_ext[31])
        ? (sum_ext[32] ? 32'sh8000_0000 : 32'sh7fff_ffff)
        : sum_ext[31:0];

    wire signed [31:0] shifted = sum_sat >>> cfg_shift;
    wire [31:0]        post_op = (cfg_relu && shifted[31]) ? 32'd0 : shifted[31:0];

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            acc_reg   <= 32'sd0;
            valid_out <= 1'b0;
            act_out   <= 32'd0;
            psum_out  <= 32'd0;
        end else begin
            valid_out <= s1_valid;
            act_out   <= s1_act;
            if (s1_valid) begin
                acc_reg  <= sum_sat;
                psum_out <= post_op;
            end
        end
    end

endmodule
