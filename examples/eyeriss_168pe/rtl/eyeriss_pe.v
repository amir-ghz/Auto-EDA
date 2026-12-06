// eyeriss_pe.v — Row-Stationary Processing Element (Chen et al., IEEE JSSC 2017).
//
// Per-PE microarchitecture (16-bit fixed-point, 200 MHz target):
//   - Filter Weight Spad : 224 x 16-bit logical space in fakeram45_256x16 (448 B)
//   - Ifmap Spad         : 12 x 16-bit sliding-window register file (24 B)
//   - Psum Spad          : 24 x 16-bit partial-sum accumulation register file (48 B)
//   - Multicast GIN Port : programmable (row_tag[3:0], col_tag[4:0]) comparators
//                          with ready/valid backpressure + 4-entry decoupling FIFOs
//   - Vertical LN Port   : North -> South registered partial-sum reduction chain
//   - Horizontal GON Port: East -> West registered self-tagged packet chain
//                          carrying {col_id[3:0], word_idx[4:0], data[15:0]}
//   - Zero-Skipping MAC  : detects zero ifmap activations, gates weight-SRAM read
//                          (ce_in=0) and holds 16x16 multiplier inputs steady;
//                          multiplier-free stride-accumulator scratchpad AGUs.
`timescale 1ns / 1ps

module eyeriss_pe (
    input  wire        clk,
    input  wire        rst_n,

    // Static PE coordinate {row[3:0], col[3:0]}
    input  wire [7:0]  pe_id,

    // Row-shared configuration bus (addressed by pe_id or 8'hFF broadcast)
    input  wire        cfg_we,
    input  wire [7:0]  cfg_target_id,
    input  wire [1:0]  cfg_addr,
    input  wire [23:0] cfg_wdata,

    // Row-shared command strobes & status
    input  wire        cmd_load_weights,
    input  wire        cmd_start_row,
    output wire        pe_idle,

    // Global Input Network (GIN) row X-bus
    // gin_dtype: 2'b01 = filter weight, 2'b10 = ifmap activation
    input  wire        gin_valid,
    output wire        gin_ready,
    input  wire [1:0]  gin_dtype,
    input  wire [3:0]  gin_rtag,
    input  wire [4:0]  gin_ctag,
    input  wire [15:0] gin_data,

    // Local Network (LN) vertical North -> South partial-sum chain
    input  wire        ln_in_valid,
    output wire        ln_in_ready,
    input  wire [15:0] ln_in_data,

    output wire        ln_out_valid,
    input  wire        ln_out_ready,
    output wire [15:0] ln_out_data,

    // Global Output Network (GON) horizontal East -> West daisy chain
    // Packet format: {col_id[3:0], word_idx[4:0], psum_data[15:0]} (25 bits)
    input  wire        gon_in_valid,
    output wire        gon_in_ready,
    input  wire [24:0] gon_in_pkt,

    output wire        gon_out_valid,
    input  wire        gon_out_ready,
    output wire [24:0] gon_out_pkt,

    // Single-cycle activity pulses for array-level telemetry counters
    output reg         evt_mac,
    output reg         evt_zero_skip
);

    localparam [3:0] RTAG_ALL = 4'hF;
    localparam [4:0] CTAG_ALL = 5'h1F;

    // -------------------------------------------------------------------------
    // 1. Programmable Configuration & Multicast Tag Registers
    // -------------------------------------------------------------------------
    reg [3:0] tag_ifmap_r, tag_filt_r;
    reg [4:0] tag_ifmap_c, tag_filt_c;
    reg [3:0] cfg_filt_s;        // Filter width S (1..12)
    reg [4:0] cfg_ich_c;         // Input channels C (1..16)
    reg [4:0] cfg_och_m;         // Output channels M (1..16)
    reg [4:0] cfg_out_e;         // Output row width E (1..24, E*M <= 24)
    reg [7:0] cfg_total_wgt;     // Precomputed S*C*M (<= 224)
    reg [4:0] cfg_total_out;     // Precomputed E*M (<= 24)
    reg       cfg_use_ln_in;     // 1 = seed psum from North LN, 0 = seed 0
    reg       cfg_send_gon;      // 1 = drain final psum to GON, 0 = forward South on LN
    reg       cfg_relu;          // Apply ReLU on final row drain
    reg [3:0] cfg_shift;         // Arithmetic right-shift on final row drain
    reg       cfg_pe_en;         // Active in current mapping

    wire cfg_hit = cfg_we && ((cfg_target_id == pe_id) || (cfg_target_id == 8'hFF));

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            tag_ifmap_r   <= 4'd0;
            tag_ifmap_c   <= 5'd0;
            tag_filt_r    <= 4'd0;
            tag_filt_c    <= CTAG_ALL;
            cfg_filt_s    <= 4'd3;
            cfg_ich_c     <= 5'd1;
            cfg_och_m     <= 5'd1;
            cfg_out_e     <= 5'd4;
            cfg_total_wgt <= 8'd3;
            cfg_total_out <= 5'd4;
            cfg_use_ln_in <= 1'b0;
            cfg_send_gon  <= 1'b1;
            cfg_relu      <= 1'b0;
            cfg_shift     <= 4'd0;
            cfg_pe_en     <= 1'b0;
        end else if (cfg_hit) begin
            case (cfg_addr)
                2'd0: begin
                    tag_ifmap_r <= cfg_wdata[3:0];
                    tag_ifmap_c <= cfg_wdata[8:4];
                    tag_filt_r  <= cfg_wdata[12:9];
                    tag_filt_c  <= cfg_wdata[17:13];
                    cfg_pe_en   <= cfg_wdata[18];
                end
                2'd1: begin
                    cfg_filt_s <= cfg_wdata[3:0];
                    cfg_ich_c  <= cfg_wdata[8:4];
                    cfg_och_m  <= cfg_wdata[13:9];
                    cfg_out_e  <= cfg_wdata[18:14];
                end
                2'd2: begin
                    cfg_use_ln_in <= cfg_wdata[0];
                    cfg_send_gon  <= cfg_wdata[1];
                    cfg_relu      <= cfg_wdata[2];
                    cfg_shift     <= cfg_wdata[6:3];
                    cfg_total_wgt <= cfg_wdata[14:7];
                    cfg_total_out <= cfg_wdata[19:15];
                end
                default: ;
            endcase
        end
    end

    // -------------------------------------------------------------------------
    // 2. Multicast Tag Matchers & 4-Entry Input Decoupling FIFOs
    // -------------------------------------------------------------------------
    wire ifmap_addr_hit = cfg_pe_en &&
                          ((gin_rtag == tag_ifmap_r) || (gin_rtag == RTAG_ALL) || (tag_ifmap_r == RTAG_ALL)) &&
                          ((gin_ctag == tag_ifmap_c) || (gin_ctag == CTAG_ALL) || (tag_ifmap_c == CTAG_ALL));

    wire filt_addr_hit  = cfg_pe_en &&
                          ((gin_rtag == tag_filt_r) || (gin_rtag == RTAG_ALL) || (tag_filt_r == RTAG_ALL)) &&
                          ((gin_ctag == tag_filt_c) || (gin_ctag == CTAG_ALL) || (tag_filt_c == CTAG_ALL));

    wire ifmap_tag_hit = gin_valid && (gin_dtype == 2'b10) && ifmap_addr_hit;
    wire filt_tag_hit  = gin_valid && (gin_dtype == 2'b01) && filt_addr_hit;

    // Ifmap 4x16 FIFO (un-reset data array)
    reg [15:0] if_fifo [0:3];
    reg [1:0]  if_wptr, if_rptr;
    reg [2:0]  if_cnt;
    wire       if_pop;
    wire       if_push = ifmap_tag_hit && (if_cnt < 3'd4);

    // Filter 4x16 FIFO (un-reset data array)
    reg [15:0] fl_fifo [0:3];
    reg [1:0]  fl_wptr, fl_rptr;
    reg [2:0]  fl_cnt;
    wire       fl_pop;
    wire       fl_push = filt_tag_hit && (fl_cnt < 3'd4);

    assign gin_ready = (gin_dtype == 2'b10) ? (!ifmap_addr_hit || (if_cnt < 3'd4)) :
                       (gin_dtype == 2'b01) ? (!filt_addr_hit  || (fl_cnt < 3'd4)) : 1'b1;

    // North LN Psum 4x16 FIFO (un-reset data array)
    reg [15:0] ln_fifo [0:3];
    reg [1:0]  ln_wptr, ln_rptr;
    reg [2:0]  ln_cnt;
    wire       ln_pop;
    assign     ln_in_ready = (ln_cnt < 3'd4);
    wire       ln_push = cfg_pe_en && ln_in_valid && ln_in_ready;

    always @(posedge clk) begin
        if (if_push) if_fifo[if_wptr] <= gin_data;
        if (fl_push) fl_fifo[fl_wptr] <= gin_data;
        if (ln_push) ln_fifo[ln_wptr] <= ln_in_data;
    end

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            if_wptr <= 2'd0; if_rptr <= 2'd0; if_cnt <= 3'd0;
            fl_wptr <= 2'd0; fl_rptr <= 2'd0; fl_cnt <= 3'd0;
            ln_wptr <= 2'd0; ln_rptr <= 2'd0; ln_cnt <= 3'd0;
        end else begin
            if (if_push) if_wptr <= if_wptr + 2'd1;
            if (if_pop)  if_rptr <= if_rptr + 2'd1;
            if_cnt <= if_cnt + (if_push ? 3'd1 : 3'd0) - (if_pop ? 3'd1 : 3'd0);

            if (fl_push) fl_wptr <= fl_wptr + 2'd1;
            if (fl_pop)  fl_rptr <= fl_rptr + 2'd1;
            fl_cnt <= fl_cnt + (fl_push ? 3'd1 : 3'd0) - (fl_pop ? 3'd1 : 3'd0);

            if (ln_push) ln_wptr <= ln_wptr + 2'd1;
            if (ln_pop)  ln_rptr <= ln_rptr + 2'd1;
            ln_cnt <= ln_cnt + (ln_push ? 3'd1 : 3'd0) - (ln_pop ? 3'd1 : 3'd0);
        end
    end

    // -------------------------------------------------------------------------
    // 3. Local Scratchpads: 12x16b ifmap RF, 224x16b filter SRAM, 24x16b psum RF
    //    RF bitcells are un-reset (explicitly initialized by FSM before read).
    // -------------------------------------------------------------------------
    reg signed [15:0] ifmap_spad [0:11];
    reg signed [15:0] psum_spad  [0:23];

    reg         wgt_sram_ce;
    reg         wgt_sram_we;
    reg  [7:0]  wgt_sram_addr;
    reg  [15:0] wgt_sram_wdata;
    wire [15:0] wgt_sram_rdata;

    fakeram45_256x16 u_filt_spad (
        .clk       (clk),
        .ce_in     (wgt_sram_ce),
        .we_in     (wgt_sram_we),
        .addr_in   (wgt_sram_addr),
        .wd_in     (wgt_sram_wdata),
        .w_mask_in ({16{wgt_sram_we}}),
        .rd_out    (wgt_sram_rdata)
    );

    // -------------------------------------------------------------------------
    // 4. Row-Stationary 1D Convolution FSM + Stride-Accumulator AGUs + MAC
    // -------------------------------------------------------------------------
    localparam [3:0]
        ST_IDLE       = 4'd0,
        ST_LOAD_WGT   = 4'd1,
        ST_CLEAR_PSUM = 4'd2,
        ST_PRIME_WIN  = 4'd3,
        ST_CONV_MAC   = 4'd4,
        ST_PIPE_FLUSH = 4'd5,
        ST_SHIFT_WIN  = 4'd6,
        ST_ACCUM_LN   = 4'd7,
        ST_DRAIN_OUT  = 4'd8;

    reg [3:0] state;
    reg [7:0] wgt_wr_cnt;

    // Multiplier-free scratchpad AGUs
    reg [7:0] ic_wgt_base;
    reg [7:0] wgt_rd_ptr;
    reg [4:0] e_psum_base;

    reg [3:0] win_fill_idx;    // 0 .. S-1
    reg [4:0] cur_ic;          // 0 .. C-1
    reg [4:0] cur_e;           // 0 .. E-1 (output column step)
    reg [3:0] cur_s;           // 0 .. S-1 (filter tap)
    reg [4:0] cur_m;           // 0 .. M-1 (output channel)
    reg [1:0] flush_cnt;
    reg [4:0] drain_idx;

    // Registered East -> West GON forwarding buffer
    reg        gon_fwd_valid;
    reg [24:0] gon_fwd_pkt;

    assign pe_idle = (state == ST_IDLE) && (fl_cnt == 3'd0) && !gon_fwd_valid;

    // Pop controls
    assign fl_pop = (state == ST_LOAD_WGT) && (fl_cnt != 3'd0) && (wgt_wr_cnt < cfg_total_wgt);
    assign if_pop = ((state == ST_PRIME_WIN) || (state == ST_SHIFT_WIN)) && (if_cnt != 3'd0);
    assign ln_pop = (state == ST_ACCUM_LN) && (ln_cnt != 3'd0) && (drain_idx < cfg_total_out);

    // Current ifmap operand & zero-skipping detector
    wire signed [15:0] cur_ifmap     = ifmap_spad[cur_s];
    wire               ifmap_is_zero = (cur_ifmap == 16'sd0);
    wire [4:0]         psum_slot     = e_psum_base + cur_m;

    // Pipeline stage 1 (aligns with synchronous fakeram45_256x16 read)
    reg                p1_valid;
    reg signed [15:0]  p1_ifmap;
    reg [4:0]          p1_pslot;

    // Pipeline stage 2 (data-gated 16x16 signed multiplier)
    reg                p2_valid;
    reg signed [15:0]  mul_op_a, mul_op_b;
    reg [4:0]          p2_pslot;
    wire signed [31:0] mul_prod = mul_op_a * mul_op_b;

    // Post-processing (shift + ReLU) & local GON/LN drain
    wire signed [15:0] raw_drain  = psum_spad[drain_idx];
    wire signed [15:0] sh_drain   = raw_drain >>> cfg_shift;
    wire [15:0]        post_drain = (cfg_relu && sh_drain[15]) ? 16'd0 : sh_drain[15:0];

    wire local_gon_req = (state == ST_DRAIN_OUT) && cfg_send_gon;
    wire [24:0] local_gon_pkt = {pe_id[3:0], drain_idx, post_drain};

    // East -> West GON mux: gon_fwd_pkt drains when non-empty; otherwise local_gon_req drives gon_out
    assign gon_out_valid = gon_fwd_valid || local_gon_req;
    assign gon_out_pkt   = gon_fwd_valid ? gon_fwd_pkt : local_gon_pkt;
    assign gon_in_ready  = !gon_fwd_valid && !local_gon_req;

    wire local_gon_fire = local_gon_req && !gon_fwd_valid && gon_out_ready;

    assign ln_out_valid = (state == ST_DRAIN_OUT) && !cfg_send_gon;
    assign ln_out_data  = post_drain;
    wire   local_ln_fire = ln_out_valid && ln_out_ready;
    wire   out_fire      = cfg_send_gon ? local_gon_fire : local_ln_fire;

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            gon_fwd_valid <= 1'b0;
            gon_fwd_pkt   <= 25'd0;
        end else begin
            if (gon_fwd_valid && gon_out_ready)
                gon_fwd_valid <= 1'b0;
            if (gon_in_valid && gon_in_ready) begin
                gon_fwd_valid <= 1'b1;
                gon_fwd_pkt   <= gon_in_pkt;
            end
        end
    end

    // Weight SRAM port mux
    wire [15:0] fl_fifo_head = fl_fifo[fl_rptr];
    always @(*) begin
        wgt_sram_ce    = 1'b0;
        wgt_sram_we    = 1'b0;
        wgt_sram_addr  = 8'd0;
        wgt_sram_wdata = fl_fifo_head;

        if (fl_pop) begin
            wgt_sram_ce   = 1'b1;
            wgt_sram_we   = 1'b1;
            wgt_sram_addr = wgt_wr_cnt;
        end else if (state == ST_CONV_MAC && !ifmap_is_zero) begin
            // Zero-skipping: SRAM ce_in stays 0 when cur_ifmap == 0
            wgt_sram_ce   = 1'b1;
            wgt_sram_we   = 1'b0;
            wgt_sram_addr = wgt_rd_ptr;
        end
    end

    integer k;
    wire signed [16:0] acc_sum17 = {psum_spad[p2_pslot][15], psum_spad[p2_pslot]} +
                                   {mul_prod[15], mul_prod[15:0]};
    wire signed [15:0] acc_sat16 = (acc_sum17[16] != acc_sum17[15])
        ? (acc_sum17[16] ? 16'sh8000 : 16'sh7FFF)
        : acc_sum17[15:0];

    // Un-reset RF writes (ifmap_spad & psum_spad)
    wire [15:0] if_fifo_head = if_fifo[if_rptr];
    wire [15:0] ln_fifo_head = ln_fifo[ln_rptr];
    wire signed [16:0] ln_sum17 = {psum_spad[drain_idx][15], psum_spad[drain_idx]} +
                                  {ln_fifo_head[15], ln_fifo_head};
    wire signed [15:0] ln_sat16 = (ln_sum17[16] != ln_sum17[15])
        ? (ln_sum17[16] ? 16'sh8000 : 16'sh7FFF)
        : ln_sum17[15:0];

    always @(posedge clk) begin
        if (state == ST_PRIME_WIN && if_pop) begin
            ifmap_spad[win_fill_idx] <= $signed(if_fifo_head);
        end else if (state == ST_SHIFT_WIN && if_pop) begin
            for (k = 0; k < 11; k = k + 1) begin
                if (k + 1 < cfg_filt_s)
                    ifmap_spad[k] <= ifmap_spad[k + 1];
            end
            ifmap_spad[cfg_filt_s - 4'd1] <= $signed(if_fifo_head);
        end

        if (state == ST_CLEAR_PSUM) begin
            psum_spad[drain_idx] <= 16'sd0;
        end else if (state == ST_ACCUM_LN && ln_pop) begin
            psum_spad[drain_idx] <= ln_sat16;
        end else if (p2_valid) begin
            psum_spad[p2_pslot] <= acc_sat16;
        end
    end

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            state         <= ST_IDLE;
            wgt_wr_cnt    <= 8'd0;
            ic_wgt_base   <= 8'd0;
            wgt_rd_ptr    <= 8'd0;
            e_psum_base   <= 5'd0;
            win_fill_idx  <= 4'd0;
            cur_ic        <= 5'd0;
            cur_e         <= 5'd0;
            cur_s         <= 4'd0;
            cur_m         <= 5'd0;
            flush_cnt     <= 2'd0;
            drain_idx     <= 5'd0;
            p1_valid      <= 1'b0;
            p1_ifmap      <= 16'sd0;
            p1_pslot      <= 5'd0;
            p2_valid      <= 1'b0;
            mul_op_a      <= 16'sd0;
            mul_op_b      <= 16'sd0;
            p2_pslot      <= 5'd0;
            evt_mac       <= 1'b0;
            evt_zero_skip <= 1'b0;
        end else begin
            p1_valid      <= 1'b0;
            p2_valid      <= p1_valid;
            p2_pslot      <= p1_pslot;
            evt_mac       <= 1'b0;
            evt_zero_skip <= 1'b0;

            if (p1_valid) begin
                // Data-gated operand latches: hold steady on zero-skipped cycles
                mul_op_a <= p1_ifmap;
                mul_op_b <= $signed(wgt_sram_rdata);
            end

            case (state)
                ST_IDLE: begin
                    if (cfg_pe_en && cmd_load_weights) begin
                        wgt_wr_cnt <= 8'd0;
                        state      <= ST_LOAD_WGT;
                    end else if (cfg_pe_en && cmd_start_row) begin
                        drain_idx   <= 5'd0;
                        cur_ic      <= 5'd0;
                        ic_wgt_base <= 8'd0;
                        state       <= ST_CLEAR_PSUM;
                    end
                end

                ST_LOAD_WGT: begin
                    if (fl_pop) begin
                        if (wgt_wr_cnt + 8'd1 >= cfg_total_wgt)
                            state <= ST_IDLE;
                        else
                            wgt_wr_cnt <= wgt_wr_cnt + 8'd1;
                    end
                end

                ST_CLEAR_PSUM: begin
                    if (drain_idx + 5'd1 >= cfg_total_out) begin
                        win_fill_idx <= 4'd0;
                        cur_e        <= 5'd0;
                        e_psum_base  <= 5'd0;
                        state        <= ST_PRIME_WIN;
                    end else begin
                        drain_idx <= drain_idx + 5'd1;
                    end
                end

                ST_PRIME_WIN: begin
                    if (if_pop) begin
                        if (win_fill_idx + 4'd1 >= cfg_filt_s) begin
                            cur_s      <= 4'd0;
                            cur_m      <= 5'd0;
                            wgt_rd_ptr <= ic_wgt_base;
                            state      <= ST_CONV_MAC;
                        end else begin
                            win_fill_idx <= win_fill_idx + 4'd1;
                        end
                    end
                end

                ST_CONV_MAC: begin
                    if (ifmap_is_zero) begin
                        // Zero-skipping: advance wgt_rd_ptr by +M in 1 cycle with SRAM ce_in=0
                        evt_zero_skip <= 1'b1;
                        wgt_rd_ptr    <= wgt_rd_ptr + {3'd0, cfg_och_m};
                        cur_m         <= 5'd0;
                        if (cur_s + 4'd1 >= cfg_filt_s) begin
                            flush_cnt <= 2'd0;
                            state     <= ST_PIPE_FLUSH;
                        end else begin
                            cur_s <= cur_s + 4'd1;
                        end
                    end else begin
                        p1_valid   <= 1'b1;
                        p1_ifmap   <= cur_ifmap;
                        p1_pslot   <= psum_slot;
                        evt_mac    <= 1'b1;
                        wgt_rd_ptr <= wgt_rd_ptr + 8'd1;
                        if (cur_m + 5'd1 >= cfg_och_m) begin
                            cur_m <= 5'd0;
                            if (cur_s + 4'd1 >= cfg_filt_s) begin
                                flush_cnt <= 2'd0;
                                state     <= ST_PIPE_FLUSH;
                            end else begin
                                cur_s <= cur_s + 4'd1;
                            end
                        end else begin
                            cur_m <= cur_m + 5'd1;
                        end
                    end
                end

                ST_PIPE_FLUSH: begin
                    if (flush_cnt == 2'd2) begin
                        if (cur_e + 5'd1 >= cfg_out_e) begin
                            if (cur_ic + 5'd1 >= cfg_ich_c) begin
                                drain_idx <= 5'd0;
                                state     <= cfg_use_ln_in ? ST_ACCUM_LN : ST_DRAIN_OUT;
                            end else begin
                                cur_ic       <= cur_ic + 5'd1;
                                ic_wgt_base  <= wgt_rd_ptr;
                                win_fill_idx <= 4'd0;
                                cur_e        <= 5'd0;
                                e_psum_base  <= 5'd0;
                                state        <= ST_PRIME_WIN;
                            end
                        end else begin
                            state <= ST_SHIFT_WIN;
                        end
                    end else begin
                        flush_cnt <= flush_cnt + 2'd1;
                    end
                end

                ST_SHIFT_WIN: begin
                    if (if_pop) begin
                        cur_e       <= cur_e + 5'd1;
                        e_psum_base <= e_psum_base + cfg_och_m;
                        wgt_rd_ptr  <= ic_wgt_base;
                        cur_s       <= 4'd0;
                        cur_m       <= 5'd0;
                        state       <= ST_CONV_MAC;
                    end
                end

                ST_ACCUM_LN: begin
                    if (ln_pop) begin
                        if (drain_idx + 5'd1 >= cfg_total_out) begin
                            drain_idx <= 5'd0;
                            state     <= ST_DRAIN_OUT;
                        end else begin
                            drain_idx <= drain_idx + 5'd1;
                        end
                    end
                end

                ST_DRAIN_OUT: begin
                    if (out_fire) begin
                        if (drain_idx + 5'd1 >= cfg_total_out)
                            state <= ST_IDLE;
                        else
                            drain_idx <= drain_idx + 5'd1;
                    end
                end

                default: state <= ST_IDLE;
            endcase
        end
    end

endmodule
