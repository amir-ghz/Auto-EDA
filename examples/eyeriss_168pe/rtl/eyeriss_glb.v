// eyeriss_glb.v — 108 KB Global Buffer (Chen et al., IEEE JSSC 2017).
//
// Exact Eyeriss JSSC 2017 memory organization:
//   - 27 x 4 KB SRAM banks = 108 KB (110,592 bytes)
//   - Mapped 1:1 to 27 x fakeram45_1024x32 macros (1024 x 32b = 4 KB/bank)
//   - Banks  0.. 1 (  8 KB): Filter weight double-buffer banks
//   - Banks  2..14 ( 52 KB): Input activation (ifmap) banks
//   - Banks 15..26 ( 48 KB): Partial-sum / output activation banks (1 per PE row 0..11)
`timescale 1ns / 1ps

module eyeriss_glb (
    input  wire         clk,
    input  wire         rst_n,

    // Unified system 16-bit read/write port
    input  wire         sys_req,
    input  wire         sys_we,
    input  wire [15:0]  sys_addr,
    input  wire [15:0]  sys_wdata,
    output reg          sys_rvalid,
    output wire [15:0]  sys_rdata,

    // Stride configuration for contiguous GON column packing in Banks 15..26
    input  wire [4:0]   gon_col_stride,

    // 12 parallel row GON writeback ports (from ROW[0..11].COL[0].gon_out)
    input  wire [11:0]  gon_wr_valid,
    output wire [11:0]  gon_wr_ready,
    input  wire [299:0] gon_wr_pkt
);

    wire [4:0] sys_bank = sys_addr[15:11];
    wire [9:0] sys_word = sys_addr[10:1];
    wire       sys_half = sys_addr[0];

    reg  [4:0] rd_bank_q;
    reg        rd_half_q;

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            sys_rvalid <= 1'b0;
            rd_bank_q  <= 5'd0;
            rd_half_q  <= 1'b0;
        end else begin
            sys_rvalid <= sys_req && !sys_we && (sys_bank < 5'd27);
            if (sys_req && !sys_we) begin
                rd_bank_q <= sys_bank;
                rd_half_q <= sys_half;
            end
        end
    end

    wire [31:0] bank_rdata [0:26];
    wire [31:0] sel_bank_word = (rd_bank_q < 5'd27) ? bank_rdata[rd_bank_q] : 32'd0;
    assign sys_rdata = rd_half_q ? sel_bank_word[31:16] : sel_bank_word[15:0];

    wire [11:0] row_sys_hit;
    genvar r;
    generate
        for (r = 0; r < 12; r = r + 1) begin : GEN_GON_RDY
            assign row_sys_hit[r]  = sys_req && (sys_bank == (5'd15 + r[4:0]));
            assign gon_wr_ready[r] = !row_sys_hit[r];
        end
    endgenerate

    genvar b;
    generate
        for (b = 0; b < 27; b = b + 1) begin : GEN_BANK
            wire is_sys_hit = sys_req && (sys_bank == b[4:0]);
            wire is_gon_bank = (b >= 15);
            localparam integer R_IDX = (b >= 15) ? (b - 15) : 0;

            wire [24:0] pkt       = is_gon_bank ? gon_wr_pkt[R_IDX * 25 +: 25] : 25'd0;
            wire [3:0]  col_id    = pkt[24:21];
            wire [4:0]  word_idx  = pkt[20:16];
            wire [15:0] psum_val  = pkt[15:0];
            wire [10:0] gon_haddr = (col_id * gon_col_stride) + {6'd0, word_idx};
            wire        gon_fire  = is_gon_bank && gon_wr_valid[R_IDX] && !is_sys_hit;

            wire        b_ce    = is_sys_hit || gon_fire;
            wire        b_we    = is_sys_hit ? sys_we : gon_fire;
            wire [9:0]  b_addr  = is_sys_hit ? sys_word : gon_haddr[10:1];
            wire        b_half  = is_sys_hit ? sys_half : gon_haddr[0];
            wire [15:0] b_val16 = is_sys_hit ? sys_wdata : psum_val;
            wire [31:0] b_wdata = {b_val16, b_val16};
            wire [31:0] b_wmask = b_half ? 32'hFFFF_0000 : 32'h0000_FFFF;

            fakeram45_1024x32 u_bank (
                .clk       (clk),
                .ce_in     (b_ce),
                .we_in     (b_we),
                .addr_in   (b_addr),
                .wd_in     (b_wdata),
                .w_mask_in (b_wmask),
                .rd_out    (bank_rdata[b])
            );
        end
    endgenerate

endmodule
