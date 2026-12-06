// eyeriss_rlc.v — 64-bit Run-Length Compression (RLC) Decoder & Encoder.
// Implements the Eyeriss JSSC 2017 Fig. 7 64-bit packet format:
//   [63]    : last_flag (1 = final packet of stream)
//   [62:42] : slot 2 {run2[4:0], val2[15:0]}
//   [41:21] : slot 1 {run1[4:0], val1[15:0]}
//   [20:0]  : slot 0 {run0[4:0], val0[15:0]}
// Encoding rules per 21-bit slot:
//   - {5'd31, 16'hFFFF} : unused padding slot at tail of a final packet (SLOT_NOP)
//   - {5'd31, 16'h0000} : 32 consecutive zeros (run of 31 zeros + 1 zero value)
//   - {run,   val}      : `run` (0..30) consecutive zeros followed by `val`
`timescale 1ns / 1ps

module eyeriss_rlc_dec (
    input  wire        clk,
    input  wire        rst_n,

    input  wire        pkt_valid,
    output wire        pkt_ready,
    input  wire [63:0] pkt_data,

    output reg         dec_valid,
    input  wire        dec_ready,
    output reg  [15:0] dec_data,
    output reg         dec_last
);
    localparam [20:0] SLOT_NOP = 21'h1F_FFFF;

    reg        busy;
    reg        pkt_last_q;
    reg [1:0]  slot_idx;
    reg [4:0]  zeros_rem;
    reg [20:0] slots_q [0:2];

    assign pkt_ready = !busy;

    wire [20:0] cur_slot = slots_q[slot_idx];
    wire [15:0] cur_val  = cur_slot[15:0];
    wire        s1_nop   = (slots_q[1] == SLOT_NOP);
    wire        s2_nop   = (slots_q[2] == SLOT_NOP);
    wire        is_final_slot_in_pkt =
        (slot_idx == 2'd2) ||
        (slot_idx == 2'd0 && s1_nop) ||
        (slot_idx == 2'd1 && s2_nop);

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            busy       <= 1'b0;
            pkt_last_q <= 1'b0;
            slot_idx   <= 2'd0;
            zeros_rem  <= 5'd0;
            slots_q[0] <= SLOT_NOP;
            slots_q[1] <= SLOT_NOP;
            slots_q[2] <= SLOT_NOP;
            dec_valid  <= 1'b0;
            dec_data   <= 16'd0;
            dec_last   <= 1'b0;
        end else begin
            if (!busy) begin
                if (dec_valid && dec_ready) begin
                    dec_valid <= 1'b0;
                    dec_last  <= 1'b0;
                end
                if (pkt_valid && (!dec_valid || dec_ready)) begin
                    dec_valid  <= 1'b0;
                    dec_last   <= 1'b0;
                    busy       <= 1'b1;
                    pkt_last_q <= pkt_data[63];
                    slots_q[0] <= pkt_data[20:0];
                    slots_q[1] <= pkt_data[41:21];
                    slots_q[2] <= pkt_data[62:42];
                    slot_idx   <= 2'd0;
                    zeros_rem  <= pkt_data[20:16];
                end
            end else if (!dec_valid || dec_ready) begin
                dec_valid <= 1'b1;
                if (zeros_rem != 5'd0) begin
                    dec_data  <= 16'd0;
                    dec_last  <= 1'b0;
                    zeros_rem <= zeros_rem - 5'd1;
                end else begin
                    dec_data <= cur_val;
                    if (is_final_slot_in_pkt) begin
                        dec_last <= pkt_last_q;
                        busy     <= 1'b0;
                    end else begin
                        dec_last  <= 1'b0;
                        slot_idx  <= slot_idx + 2'd1;
                        zeros_rem <= slots_q[slot_idx + 2'd1][20:16];
                    end
                end
            end
        end
    end
endmodule


module eyeriss_rlc_enc (
    input  wire        clk,
    input  wire        rst_n,

    input  wire        in_valid,
    output wire        in_ready,
    input  wire [15:0] in_data,
    input  wire        in_last,

    output reg         pkt_valid,
    input  wire        pkt_ready,
    output reg  [63:0] pkt_data
);
    localparam [20:0] SLOT_NOP = 21'h1F_FFFF;

    reg [1:0]  slot_cnt;
    reg [4:0]  zero_cnt;
    reg [20:0] buf_slot [0:1];

    assign in_ready = !pkt_valid || pkt_ready;

    wire hit_z32     = (in_data == 16'd0) && (zero_cnt == 5'd31);
    wire absorb_zero = (in_data == 16'd0) && (zero_cnt < 5'd31) && !in_last;
    wire [20:0] committed_slot = hit_z32 ? {5'd31, 16'd0} : {zero_cnt, in_data};

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            slot_cnt    <= 2'd0;
            zero_cnt    <= 5'd0;
            buf_slot[0] <= SLOT_NOP;
            buf_slot[1] <= SLOT_NOP;
            pkt_valid   <= 1'b0;
            pkt_data    <= 64'd0;
        end else begin
            if (pkt_valid && pkt_ready)
                pkt_valid <= 1'b0;

            if (in_valid && in_ready) begin
                if (absorb_zero) begin
                    zero_cnt <= zero_cnt + 5'd1;
                end else begin
                    zero_cnt <= 5'd0;
                    if (slot_cnt == 2'd2 || in_last) begin
                        pkt_valid <= 1'b1;
                        pkt_data  <= {
                            in_last,
                            (slot_cnt == 2'd2) ? committed_slot : SLOT_NOP,
                            (slot_cnt == 2'd1) ? committed_slot : ((slot_cnt == 2'd2) ? buf_slot[1] : SLOT_NOP),
                            (slot_cnt == 2'd0) ? committed_slot : buf_slot[0]
                        };
                        slot_cnt    <= 2'd0;
                        buf_slot[0] <= SLOT_NOP;
                        buf_slot[1] <= SLOT_NOP;
                    end else begin
                        buf_slot[slot_cnt[0]] <= committed_slot;
                        slot_cnt <= slot_cnt + 2'd1;
                    end
                end
            end
        end
    end
endmodule
