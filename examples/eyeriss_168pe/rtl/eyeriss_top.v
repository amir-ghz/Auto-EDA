// eyeriss_top.v — Full 12x14 (168-PE) Row-Stationary Spatial DNN Accelerator
//                 Replicating MIT Eyeriss (Chen, Krishna, Emer, Sze — JSSC 2017).
//
// Top-level architecture:
//   - 12 x 14 = 168 Row-Stationary PEs (each with 224x16b SRAM + 12x16b & 24x16b RFs,
//     multicast GIN tag switch, vertical LN adder chain, horizontal GON packet chain,
//     and zero-skipping data-gated 16-bit MAC)
//   - 108 KB Global Buffer (27 x 4 KB fakeram45_1024x32 SRAM banks)
//   - Hierarchical Multicast GIN: top streamer -> 12 Y-bus row controllers -> 14-PE X-buses
//   - Parallel 12-row GON writeback directly into GLB Banks 15..26
//   - 64-bit Run-Length Compression (RLC) off-chip ingress decoder & egress encoder
//   - Pipelined chip-wide telemetry counters (active cycles, executed MACs, zero-skips)
`timescale 1ns / 1ps

module eyeriss_top (
    input  wire        clk,
    input  wire        rst_n,

    // Host control / configuration / direct GLB access bus
    //   host_addr[19:18] == 2'b00 : Top-level CSRs (word offset host_addr[5:0])
    //   host_addr[19:18] == 2'b01 : PE Config ({target_id[7:0], cfg_addr[1:0]} = host_addr[9:0])
    //   host_addr[19:18] == 2'b10 : Direct 16-bit GLB read/write (glb_addr = host_addr[15:0])
    input  wire        host_req,
    input  wire        host_we,
    input  wire [19:0] host_addr,
    input  wire [31:0] host_wdata,
    output reg  [31:0] host_rdata,
    output reg         host_ack,

    // Off-chip 64-bit RLC compressed input stream (DRAM -> RLC Decoder -> GLB)
    input  wire        rlc_in_valid,
    output wire        rlc_in_ready,
    input  wire [63:0] rlc_in_pkt,

    // Off-chip 64-bit RLC compressed output stream (GLB -> RLC Encoder -> DRAM)
    output wire        rlc_out_valid,
    input  wire        rlc_out_ready,
    output wire [63:0] rlc_out_pkt,

    // Accelerator status
    output wire        busy,
    output reg         irq_done
);

    // =========================================================================
    // 1. Top-Level CSRs & Sequencer State
    // =========================================================================
    localparam [2:0]
        TOP_IDLE       = 3'd0,
        TOP_LOAD_WGT   = 3'd1,
        TOP_WGT_WAIT   = 3'd2,
        TOP_RUN_CONV   = 3'd3,
        TOP_CONV_WAIT  = 3'd4,
        TOP_RLC_EGRESS = 3'd5,
        TOP_RLC_WAIT   = 3'd6;

    reg [2:0]  top_state;

    reg [15:0] csr_rlc_wr_ptr;
    reg        status_rlc_in_done;

    reg [15:0] csr_wgt_base;
    reg [3:0]  csr_num_wgt_rows;
    reg [7:0]  csr_wgt_words_per_row;

    reg [15:0] csr_ifmap_base;
    reg [4:0]  csr_ich_c;
    reg [4:0]  csr_img_h;
    reg [7:0]  csr_img_w;
    reg [15:0] csr_expected_gon;
    reg [4:0]  csr_gon_col_stride;

    reg [15:0] csr_rlc_rd_base;
    reg [15:0] csr_rlc_rd_len;
    reg [11:0] csr_rlc_bank_mask;
    reg [10:0] csr_rlc_words_per_bank;

    // Telemetry counters
    reg [31:0] stat_active_cycles;
    reg [31:0] stat_total_macs;
    reg [31:0] stat_total_zero_skips;
    reg [15:0] gon_rx_count;

    assign busy = (top_state != TOP_IDLE);

    // =========================================================================
    // 2. 64-bit RLC Ingress Decoder & Egress Encoder
    // =========================================================================
    wire        rlc_dec_valid;
    wire        rlc_dec_ready;
    wire [15:0] rlc_dec_data;
    wire        rlc_dec_last;

    eyeriss_rlc_dec u_rlc_dec (
        .clk       (clk),
        .rst_n     (rst_n),
        .pkt_valid (rlc_in_valid),
        .pkt_ready (rlc_in_ready),
        .pkt_data  (rlc_in_pkt),
        .dec_valid (rlc_dec_valid),
        .dec_ready (rlc_dec_ready),
        .dec_data  (rlc_dec_data),
        .dec_last  (rlc_dec_last)
    );

    wire        rlc_enc_in_valid;
    wire        rlc_enc_in_ready;
    wire [15:0] rlc_enc_in_data;
    wire        rlc_enc_in_last;

    eyeriss_rlc_enc u_rlc_enc (
        .clk       (clk),
        .rst_n     (rst_n),
        .in_valid  (rlc_enc_in_valid),
        .in_ready  (rlc_enc_in_ready),
        .in_data   (rlc_enc_in_data),
        .in_last   (rlc_enc_in_last),
        .pkt_valid (rlc_out_valid),
        .pkt_ready (rlc_out_ready),
        .pkt_data  (rlc_out_pkt)
    );

    // =========================================================================
    // 3. Per-Row Buffered Config/Command & Y-Bus Multicast Controllers (12 Rows)
    // =========================================================================
    reg         top_cfg_we;
    reg  [7:0]  top_cfg_target;
    reg  [1:0]  top_cfg_addr;
    reg  [23:0] top_cfg_wdata;
    reg         top_cmd_load;
    reg         top_cmd_start;

    reg         row_cfg_we     [0:11];
    reg  [7:0]  row_cfg_target [0:11];
    reg  [1:0]  row_cfg_addr   [0:11];
    reg  [23:0] row_cfg_wdata  [0:11];
    reg         row_cmd_load   [0:11];
    reg         row_cmd_start  [0:11];

    integer ri;
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            for (ri = 0; ri < 12; ri = ri + 1) begin
                row_cfg_we[ri]     <= 1'b0;
                row_cfg_target[ri] <= 8'd0;
                row_cfg_addr[ri]   <= 2'd0;
                row_cfg_wdata[ri]  <= 24'd0;
                row_cmd_load[ri]   <= 1'b0;
                row_cmd_start[ri]  <= 1'b0;
            end
        end else begin
            for (ri = 0; ri < 12; ri = ri + 1) begin
                row_cfg_we[ri]     <= top_cfg_we;
                row_cfg_target[ri] <= top_cfg_target;
                row_cfg_addr[ri]   <= top_cfg_addr;
                row_cfg_wdata[ri]  <= top_cfg_wdata;
                row_cmd_load[ri]   <= top_cmd_load;
                row_cmd_start[ri]  <= top_cmd_start;
            end
        end
    end

    // 4-entry GIN synchronous-SRAM-to-multicast FIFO
    // Entry format: {dtype[1:0], rtag[3:0], ctag[4:0], data[15:0]} = 27 bits
    reg  [26:0] gin_fifo [0:3];
    reg  [1:0]  gin_wptr, gin_rptr;
    reg  [2:0]  gin_cnt;
    reg         gin_rd_pend;
    reg  [10:0] gin_pend_meta; // {dtype[1:0], rtag[3:0], ctag[4:0]}

    wire [11:0] y_row_ready;
    wire        all_y_ready = &y_row_ready;
    wire        gin_fifo_pop = (gin_cnt != 3'd0) && all_y_ready;
    wire [26:0] gin_fifo_head = gin_fifo[gin_rptr];

    reg  [11:0] y_valid;
    reg  [1:0]  y_dtype [0:11];
    reg  [3:0]  y_rtag  [0:11];
    reg  [4:0]  y_ctag  [0:11];
    reg  [15:0] y_data  [0:11];
    wire [11:0] x_row_ready;
    wire [11:0] y_valid_vec = y_valid;

    genvar yr;
    generate
        for (yr = 0; yr < 12; yr = yr + 1) begin : GEN_YBUS
            assign y_row_ready[yr] = !y_valid[yr] || x_row_ready[yr];
        end
    endgenerate

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            for (ri = 0; ri < 12; ri = ri + 1) begin
                y_valid[ri] <= 1'b0;
                y_dtype[ri] <= 2'd0;
                y_rtag[ri]  <= 4'd0;
                y_ctag[ri]  <= 5'd0;
                y_data[ri]  <= 16'd0;
            end
        end else begin
            for (ri = 0; ri < 12; ri = ri + 1) begin
                if (gin_fifo_pop) begin
                    y_valid[ri] <= 1'b1;
                    y_dtype[ri] <= gin_fifo_head[26:25];
                    y_rtag[ri]  <= gin_fifo_head[24:21];
                    y_ctag[ri]  <= gin_fifo_head[20:16];
                    y_data[ri]  <= gin_fifo_head[15:0];
                end else if (y_valid[ri] && x_row_ready[ri]) begin
                    y_valid[ri] <= 1'b0;
                end
            end
        end
    end

    // =========================================================================
    // 4. 12 x 14 = 168 Row-Stationary PE Spatial Array
    // =========================================================================
    wire [13:0] pe_idle_mat      [0:11];
    wire [13:0] pe_gin_ready_mat [0:11];
    wire [13:0] pe_evt_mac_mat   [0:11];
    wire [13:0] pe_evt_skip_mat  [0:11];

    // Vertical LN interconnect: row r -> row r+1
    wire        ln_v [0:11][0:13];
    wire        ln_r [0:11][0:13];
    wire [15:0] ln_d [0:11][0:13];

    // Horizontal GON interconnect: col c+1 -> col c (West edge col 0 -> GLB)
    wire        gon_v [0:11][0:13];
    wire        gon_r [0:11][0:13];
    wire [24:0] gon_p [0:11][0:13];

    wire [11:0]  glb_gon_valid;
    wire [11:0]  glb_gon_ready;
    wire [299:0] glb_gon_pkt;
    wire [11:0]  row_idle_vec;

    genvar gr, gc;
    generate
        for (gr = 0; gr < 12; gr = gr + 1) begin : ROW
            assign x_row_ready[gr]  = &pe_gin_ready_mat[gr];
            assign row_idle_vec[gr] = &pe_idle_mat[gr];
            wire   row_gin_fire     = y_valid[gr] && x_row_ready[gr];

            assign glb_gon_valid[gr]            = gon_v[gr][0];
            assign glb_gon_pkt[gr * 25 +: 25]   = gon_p[gr][0];

            for (gc = 0; gc < 14; gc = gc + 1) begin : COL
                wire        pe_ln_in_v;
                wire [15:0] pe_ln_in_d;
                wire        pe_ln_in_r;
                wire        pe_ln_out_r;
                if (gr == 0) begin : GEN_LN_TOP
                    assign pe_ln_in_v = 1'b0;
                    assign pe_ln_in_d = 16'd0;
                end else begin : GEN_LN_UP
                    assign pe_ln_in_v       = ln_v[gr - 1][gc];
                    assign pe_ln_in_d       = ln_d[gr - 1][gc];
                    assign ln_r[gr - 1][gc] = pe_ln_in_r;
                end
                if (gr == 11) begin : GEN_LN_BOT
                    assign pe_ln_out_r = 1'b1;
                end else begin : GEN_LN_DN
                    assign pe_ln_out_r = ln_r[gr][gc];
                end

                wire        pe_gon_in_v;
                wire [24:0] pe_gon_in_p;
                wire        pe_gon_in_r;
                wire        pe_gon_out_r;
                if (gc == 13) begin : GEN_GON_END
                    assign pe_gon_in_v = 1'b0;
                    assign pe_gon_in_p = 25'd0;
                end else begin : GEN_GON_EAST
                    assign pe_gon_in_v       = gon_v[gr][gc + 1];
                    assign pe_gon_in_p       = gon_p[gr][gc + 1];
                    assign gon_r[gr][gc + 1] = pe_gon_in_r;
                end
                if (gc == 0) begin : GEN_GON_WEST
                    assign pe_gon_out_r = glb_gon_ready[gr];
                end else begin : GEN_GON_MID
                    assign pe_gon_out_r = gon_r[gr][gc];
                end

                eyeriss_pe u_pe (
                    .clk              (clk),
                    .rst_n            (rst_n),
                    .pe_id            ({gr[3:0], gc[3:0]}),
                    .cfg_we           (row_cfg_we[gr]),
                    .cfg_target_id    (row_cfg_target[gr]),
                    .cfg_addr         (row_cfg_addr[gr]),
                    .cfg_wdata        (row_cfg_wdata[gr]),
                    .cmd_load_weights (row_cmd_load[gr]),
                    .cmd_start_row    (row_cmd_start[gr]),
                    .pe_idle          (pe_idle_mat[gr][gc]),
                    .gin_valid        (row_gin_fire),
                    .gin_ready        (pe_gin_ready_mat[gr][gc]),
                    .gin_dtype        (y_dtype[gr]),
                    .gin_rtag         (y_rtag[gr]),
                    .gin_ctag         (y_ctag[gr]),
                    .gin_data         (y_data[gr]),
                    .ln_in_valid      (pe_ln_in_v),
                    .ln_in_ready      (pe_ln_in_r),
                    .ln_in_data       (pe_ln_in_d),
                    .ln_out_valid     (ln_v[gr][gc]),
                    .ln_out_ready     (pe_ln_out_r),
                    .ln_out_data      (ln_d[gr][gc]),
                    .gon_in_valid     (pe_gon_in_v),
                    .gon_in_ready     (pe_gon_in_r),
                    .gon_in_pkt       (pe_gon_in_p),
                    .gon_out_valid    (gon_v[gr][gc]),
                    .gon_out_ready    (pe_gon_out_r),
                    .gon_out_pkt      (gon_p[gr][gc]),
                    .evt_mac          (pe_evt_mac_mat[gr][gc]),
                    .evt_zero_skip    (pe_evt_skip_mat[gr][gc])
                );
            end
        end
    endgenerate

    wire all_pe_idle = &row_idle_vec;

    // =========================================================================
    // 5. 108 KB Global Buffer + System Port Arbiter + Egress FIFO
    // =========================================================================
    reg         glb_sys_req;
    reg         glb_sys_we;
    reg  [15:0] glb_sys_addr;
    reg  [15:0] glb_sys_wdata;
    wire        glb_sys_rvalid;
    wire [15:0] glb_sys_rdata;

    eyeriss_glb u_glb (
        .clk            (clk),
        .rst_n          (rst_n),
        .sys_req        (glb_sys_req),
        .sys_we         (glb_sys_we),
        .sys_addr       (glb_sys_addr),
        .sys_wdata      (glb_sys_wdata),
        .sys_rvalid     (glb_sys_rvalid),
        .sys_rdata      (glb_sys_rdata),
        .gon_col_stride (csr_gon_col_stride),
        .gon_wr_valid   (glb_gon_valid),
        .gon_wr_ready   (glb_gon_ready),
        .gon_wr_pkt     (glb_gon_pkt)
    );

    // 4-entry RLC Egress FIFO: {is_last[16], data[15:0]}
    reg  [16:0] eg_fifo [0:3];
    reg  [1:0]  eg_wptr, eg_rptr;
    reg  [2:0]  eg_cnt;
    reg         eg_rd_pend;
    reg         eg_pend_last;

    assign rlc_enc_in_valid = (eg_cnt != 3'd0);
    assign rlc_enc_in_data  = eg_fifo[eg_rptr][15:0];
    assign rlc_enc_in_last  = eg_fifo[eg_rptr][16];
    wire   eg_fifo_pop      = rlc_enc_in_valid && rlc_enc_in_ready;

    // Streamer iteration registers
    reg [15:0] stream_ptr;
    reg [3:0]  wgt_row_idx;
    reg [7:0]  wgt_word_idx;
    reg [4:0]  conv_ic_idx;
    reg [4:0]  conv_h_idx;
    reg [7:0]  conv_w_idx;

    reg [3:0]  eg_bank_idx;
    reg [10:0] eg_word_idx;
    reg [15:0] eg_lin_rem;

    // Helper: find whether any higher bank remains in csr_rlc_bank_mask above eg_bank_idx
    reg        eg_more_banks;
    reg [3:0]  eg_next_bank;
    integer    bi;
    always @(*) begin
        eg_more_banks = 1'b0;
        eg_next_bank  = 4'd0;
        for (bi = 11; bi >= 0; bi = bi - 1) begin
            if (bi > eg_bank_idx && csr_rlc_bank_mask[bi]) begin
                eg_more_banks = 1'b1;
                eg_next_bank  = bi[3:0];
            end
        end
    end

    reg [3:0] eg_first_bank;
    always @(*) begin
        eg_first_bank = 4'd0;
        for (bi = 11; bi >= 0; bi = bi - 1) begin
            if (csr_rlc_bank_mask[bi])
                eg_first_bank = bi[3:0];
        end
    end

    // Host direct GLB read tracking
    reg host_glb_rd_pend;

    // Combinational GLB sys_req arbiter
    wire rlc_ing_can_write = (top_state == TOP_IDLE) && rlc_dec_valid;
    assign rlc_dec_ready   = (top_state == TOP_IDLE);

    wire gin_can_issue = ((top_state == TOP_LOAD_WGT) || (top_state == TOP_RUN_CONV)) &&
                         ((gin_cnt + (gin_rd_pend ? 3'd1 : 3'd0)) < 3'd4);

    wire eg_can_issue  = (top_state == TOP_RLC_EGRESS) &&
                         ((eg_cnt + (eg_rd_pend ? 3'd1 : 3'd0)) < 3'd4);

    wire host_glb_hit  = (top_state == TOP_IDLE) && !rlc_dec_valid &&
                         host_req && (host_addr[19:18] == 2'b10) && !host_ack && !host_glb_rd_pend;

    wire [4:0] eg_phys_bank = 5'd15 + {1'b0, eg_bank_idx};
    wire [15:0] eg_cur_addr = (csr_rlc_bank_mask != 12'd0)
        ? {eg_phys_bank, eg_word_idx}
        : stream_ptr;

    always @(*) begin
        glb_sys_req   = 1'b0;
        glb_sys_we    = 1'b0;
        glb_sys_addr  = 16'd0;
        glb_sys_wdata = 16'd0;

        if (rlc_ing_can_write) begin
            glb_sys_req   = 1'b1;
            glb_sys_we    = 1'b1;
            glb_sys_addr  = csr_rlc_wr_ptr;
            glb_sys_wdata = rlc_dec_data;
        end else if (gin_can_issue) begin
            glb_sys_req   = 1'b1;
            glb_sys_we    = 1'b0;
            glb_sys_addr  = stream_ptr;
        end else if (eg_can_issue) begin
            glb_sys_req   = 1'b1;
            glb_sys_we    = 1'b0;
            glb_sys_addr  = eg_cur_addr;
        end else if (host_glb_hit) begin
            glb_sys_req   = 1'b1;
            glb_sys_we    = host_we;
            glb_sys_addr  = host_addr[15:0];
            glb_sys_wdata = host_wdata[15:0];
        end
    end

    // Un-reset data arrays for gin_fifo and eg_fifo
    wire gin_fifo_push = gin_rd_pend && glb_sys_rvalid;
    wire eg_fifo_push  = eg_rd_pend  && glb_sys_rvalid;

    always @(posedge clk) begin
        if (gin_fifo_push) gin_fifo[gin_wptr] <= {gin_pend_meta, glb_sys_rdata};
        if (eg_fifo_push)  eg_fifo[eg_wptr]   <= {eg_pend_last,  glb_sys_rdata};
    end

    // =========================================================================
    // 6. Pipelined 168-PE Telemetry Popcount Tree
    // =========================================================================
    reg [47:0] row_mac_pop_flat;
    reg [47:0] row_skip_pop_flat;
    integer pc, pr;
    reg [3:0] tmp_m, tmp_s;

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            row_mac_pop_flat  <= 48'd0;
            row_skip_pop_flat <= 48'd0;
        end else begin
            for (pr = 0; pr < 12; pr = pr + 1) begin
                tmp_m = 4'd0;
                tmp_s = 4'd0;
                for (pc = 0; pc < 14; pc = pc + 1) begin
                    tmp_m = tmp_m + {3'd0, pe_evt_mac_mat[pr][pc]};
                    tmp_s = tmp_s + {3'd0, pe_evt_skip_mat[pr][pc]};
                end
                row_mac_pop_flat[pr * 4 +: 4]  <= tmp_m;
                row_skip_pop_flat[pr * 4 +: 4] <= tmp_s;
            end
        end
    end

    reg [7:0] tot_mac_step, tot_skip_step;
    reg [3:0] gon_fire_step;
    always @(*) begin
        tot_mac_step  = 8'd0;
        tot_skip_step = 8'd0;
        gon_fire_step = 4'd0;
        for (pr = 0; pr < 12; pr = pr + 1) begin
            tot_mac_step  = tot_mac_step  + {4'd0, row_mac_pop_flat[pr * 4 +: 4]};
            tot_skip_step = tot_skip_step + {4'd0, row_skip_pop_flat[pr * 4 +: 4]};
            gon_fire_step = gon_fire_step + {3'd0, (glb_gon_valid[pr] && glb_gon_ready[pr])};
        end
    end

    // =========================================================================
    // 7. Main Sequencer, Host Bus & FIFO Pointers
    // =========================================================================
    wire is_eg_last_word = (csr_rlc_bank_mask != 12'd0)
        ? (!eg_more_banks && (eg_word_idx + 11'd1 >= csr_rlc_words_per_bank))
        : (eg_lin_rem <= 16'd1);

    reg [1:0] cmd_pipe_wait;

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            top_state              <= TOP_IDLE;
            csr_rlc_wr_ptr         <= 16'd0;
            status_rlc_in_done     <= 1'b0;
            csr_wgt_base           <= 16'h0000;
            csr_num_wgt_rows       <= 4'd3;
            csr_wgt_words_per_row  <= 8'd3;
            csr_ifmap_base         <= 16'h1000;
            csr_ich_c              <= 5'd1;
            csr_img_h              <= 5'd16;
            csr_img_w              <= 8'd16;
            csr_expected_gon       <= 16'd14;
            csr_gon_col_stride     <= 5'd1;
            csr_rlc_rd_base        <= 16'h7800;
            csr_rlc_rd_len         <= 16'd14;
            csr_rlc_bank_mask      <= 12'd0;
            csr_rlc_words_per_bank <= 11'd14;
            stat_active_cycles     <= 32'd0;
            stat_total_macs        <= 32'd0;
            stat_total_zero_skips  <= 32'd0;
            gon_rx_count           <= 16'd0;

            top_cfg_we             <= 1'b0;
            top_cfg_target         <= 8'd0;
            top_cfg_addr           <= 2'd0;
            top_cfg_wdata          <= 24'd0;
            top_cmd_load           <= 1'b0;
            top_cmd_start          <= 1'b0;

            gin_wptr               <= 2'd0;
            gin_rptr               <= 2'd0;
            gin_cnt                <= 3'd0;
            gin_rd_pend            <= 1'b0;
            gin_pend_meta          <= 11'd0;

            eg_wptr                <= 2'd0;
            eg_rptr                <= 2'd0;
            eg_cnt                 <= 3'd0;
            eg_rd_pend             <= 1'b0;
            eg_pend_last           <= 1'b0;

            stream_ptr             <= 16'd0;
            wgt_row_idx            <= 4'd0;
            wgt_word_idx           <= 8'd0;
            conv_ic_idx            <= 5'd0;
            conv_h_idx             <= 5'd0;
            conv_w_idx             <= 8'd0;
            eg_bank_idx            <= 4'd0;
            eg_word_idx            <= 11'd0;
            eg_lin_rem             <= 16'd0;
            cmd_pipe_wait          <= 2'd0;

            host_rdata             <= 32'd0;
            host_ack               <= 1'b0;
            host_glb_rd_pend       <= 1'b0;
            irq_done               <= 1'b0;
        end else begin
            top_cfg_we    <= 1'b0;
            top_cmd_load  <= 1'b0;
            top_cmd_start <= 1'b0;
            host_ack      <= 1'b0;
            irq_done      <= 1'b0;

            // Telemetry accumulation
            if (busy)
                stat_active_cycles <= stat_active_cycles + 32'd1;
            stat_total_macs       <= stat_total_macs       + {24'd0, tot_mac_step};
            stat_total_zero_skips <= stat_total_zero_skips + {24'd0, tot_skip_step};
            gon_rx_count          <= gon_rx_count          + {12'd0, gon_fire_step};

            // RLC Ingress pointer update
            if (rlc_ing_can_write) begin
                csr_rlc_wr_ptr <= csr_rlc_wr_ptr + 16'd1;
                if (rlc_dec_last)
                    status_rlc_in_done <= 1'b1;
            end

            // GIN FIFO pointer maintenance
            if (gin_fifo_push) gin_wptr <= gin_wptr + 2'd1;
            if (gin_fifo_pop)  gin_rptr <= gin_rptr + 2'd1;
            gin_cnt     <= gin_cnt + (gin_fifo_push ? 3'd1 : 3'd0) - (gin_fifo_pop ? 3'd1 : 3'd0);
            gin_rd_pend <= gin_can_issue;

            // Egress FIFO pointer maintenance
            if (eg_fifo_push) eg_wptr <= eg_wptr + 2'd1;
            if (eg_fifo_pop)  eg_rptr <= eg_rptr + 2'd1;
            eg_cnt     <= eg_cnt + (eg_fifo_push ? 3'd1 : 3'd0) - (eg_fifo_pop ? 3'd1 : 3'd0);
            eg_rd_pend <= eg_can_issue;

            // Host GLB read completion
            if (host_glb_rd_pend && glb_sys_rvalid) begin
                host_glb_rd_pend <= 1'b0;
                host_rdata       <= {16'd0, glb_sys_rdata};
                host_ack         <= 1'b1;
            end

            // Host bus decode
            if (host_req && !host_ack && !host_glb_rd_pend) begin
                case (host_addr[19:18])
                    2'b00: begin
                        host_ack <= 1'b1;
                        if (host_we) begin
                            case (host_addr[5:0])
                                6'h00: begin
                                    if (host_wdata[3]) begin
                                        stat_active_cycles    <= 32'd0;
                                        stat_total_macs       <= 32'd0;
                                        stat_total_zero_skips <= 32'd0;
                                    end
                                    if (top_state == TOP_IDLE) begin
                                        if (host_wdata[0]) begin
                                            top_cmd_load  <= 1'b1;
                                            stream_ptr    <= csr_wgt_base;
                                            wgt_row_idx   <= 4'd0;
                                            wgt_word_idx  <= 8'd0;
                                            cmd_pipe_wait <= 2'd2;
                                            top_state     <= TOP_LOAD_WGT;
                                        end else if (host_wdata[1]) begin
                                            top_cmd_start <= 1'b1;
                                            gon_rx_count  <= 16'd0;
                                            stream_ptr    <= csr_ifmap_base;
                                            conv_ic_idx   <= 5'd0;
                                            conv_h_idx    <= 5'd0;
                                            conv_w_idx    <= 8'd0;
                                            cmd_pipe_wait <= 2'd2;
                                            top_state     <= TOP_RUN_CONV;
                                        end else if (host_wdata[2]) begin
                                            stream_ptr    <= csr_rlc_rd_base;
                                            eg_lin_rem    <= csr_rlc_rd_len;
                                            eg_bank_idx   <= eg_first_bank;
                                            eg_word_idx   <= 11'd0;
                                            top_state     <= TOP_RLC_EGRESS;
                                        end
                                    end
                                end
                                6'h01: begin
                                    csr_rlc_wr_ptr     <= host_wdata[15:0];
                                    status_rlc_in_done <= 1'b0;
                                end
                                6'h02: begin
                                    csr_wgt_base          <= host_wdata[15:0];
                                    csr_num_wgt_rows      <= host_wdata[19:16];
                                    csr_wgt_words_per_row <= host_wdata[27:20];
                                end
                                6'h03: begin
                                    csr_ifmap_base <= host_wdata[15:0];
                                    csr_ich_c      <= host_wdata[20:16];
                                    csr_img_h      <= host_wdata[25:21];
                                end
                                6'h04: begin
                                    csr_img_w          <= host_wdata[7:0];
                                    csr_gon_col_stride <= host_wdata[12:8];
                                    csr_expected_gon   <= host_wdata[31:16];
                                end
                                6'h05: begin
                                    csr_rlc_rd_base <= host_wdata[15:0];
                                    csr_rlc_rd_len  <= host_wdata[31:16];
                                end
                                6'h06: begin
                                    csr_rlc_bank_mask      <= host_wdata[11:0];
                                    csr_rlc_words_per_bank <= host_wdata[22:12];
                                end
                                default: ;
                            endcase
                        end else begin
                            case (host_addr[5:0])
                                6'h00: host_rdata <= {27'd0, status_rlc_in_done, all_pe_idle, top_state};
                                6'h01: host_rdata <= {16'd0, csr_rlc_wr_ptr};
                                6'h07: host_rdata <= {16'd0, gon_rx_count};
                                6'h08: host_rdata <= stat_active_cycles;
                                6'h09: host_rdata <= stat_total_macs;
                                6'h0A: host_rdata <= stat_total_zero_skips;
                                default: host_rdata <= 32'd0;
                            endcase
                        end
                    end

                    2'b01: begin
                        host_ack       <= 1'b1;
                        top_cfg_we     <= host_we;
                        top_cfg_target <= host_addr[9:2];
                        top_cfg_addr   <= host_addr[1:0];
                        top_cfg_wdata  <= host_wdata[23:0];
                    end

                    2'b10: begin
                        if (host_glb_hit) begin
                            if (host_we)
                                host_ack <= 1'b1;
                            else
                                host_glb_rd_pend <= 1'b1;
                        end
                    end

                    default: host_ack <= 1'b1;
                endcase
            end

            // Main Accelerator Sequencer
            case (top_state)
                TOP_IDLE: ;

                TOP_LOAD_WGT: begin
                    if (cmd_pipe_wait != 2'd0)
                        cmd_pipe_wait <= cmd_pipe_wait - 2'd1;
                    if (gin_can_issue) begin
                        gin_pend_meta <= {2'b01, wgt_row_idx, 5'h1F};
                        stream_ptr    <= stream_ptr + 16'd1;
                        if (wgt_word_idx + 8'd1 >= csr_wgt_words_per_row) begin
                            wgt_word_idx <= 8'd0;
                            if (wgt_row_idx + 4'd1 >= csr_num_wgt_rows)
                                top_state <= TOP_WGT_WAIT;
                            else
                                wgt_row_idx <= wgt_row_idx + 4'd1;
                        end else begin
                            wgt_word_idx <= wgt_word_idx + 8'd1;
                        end
                    end
                end

                TOP_WGT_WAIT: begin
                    if (cmd_pipe_wait != 2'd0)
                        cmd_pipe_wait <= cmd_pipe_wait - 2'd1;
                    else if (!gin_rd_pend && (gin_cnt == 3'd0) && (y_valid_vec == 12'd0) && all_pe_idle) begin
                        top_state <= TOP_IDLE;
                        irq_done  <= 1'b1;
                    end
                end

                TOP_RUN_CONV: begin
                    if (cmd_pipe_wait != 2'd0)
                        cmd_pipe_wait <= cmd_pipe_wait - 2'd1;
                    if (gin_can_issue) begin
                        // Row-Stationary diagonal multicast: broadcast row h once to all matching PEs!
                        gin_pend_meta <= {2'b10, 4'hF, conv_h_idx};
                        stream_ptr    <= stream_ptr + 16'd1;
                        if (conv_w_idx + 8'd1 >= csr_img_w) begin
                            conv_w_idx <= 8'd0;
                            if (conv_h_idx + 5'd1 >= csr_img_h) begin
                                conv_h_idx <= 5'd0;
                                if (conv_ic_idx + 5'd1 >= csr_ich_c)
                                    top_state <= TOP_CONV_WAIT;
                                else
                                    conv_ic_idx <= conv_ic_idx + 5'd1;
                            end else begin
                                conv_h_idx <= conv_h_idx + 5'd1;
                            end
                        end else begin
                            conv_w_idx <= conv_w_idx + 8'd1;
                        end
                    end
                end

                TOP_CONV_WAIT: begin
                    if (cmd_pipe_wait != 2'd0)
                        cmd_pipe_wait <= cmd_pipe_wait - 2'd1;
                    else if (!gin_rd_pend && (gin_cnt == 3'd0) && (y_valid_vec == 12'd0) &&
                             (gon_rx_count >= csr_expected_gon) && all_pe_idle) begin
                        top_state <= TOP_IDLE;
                        irq_done  <= 1'b1;
                    end
                end

                TOP_RLC_EGRESS: begin
                    if (eg_can_issue) begin
                        eg_pend_last <= is_eg_last_word;
                        if (csr_rlc_bank_mask != 12'd0) begin
                            if (eg_word_idx + 11'd1 >= csr_rlc_words_per_bank) begin
                                eg_word_idx <= 11'd0;
                                if (!eg_more_banks)
                                    top_state <= TOP_RLC_WAIT;
                                else
                                    eg_bank_idx <= eg_next_bank;
                            end else begin
                                eg_word_idx <= eg_word_idx + 11'd1;
                            end
                        end else begin
                            stream_ptr <= stream_ptr + 16'd1;
                            if (eg_lin_rem <= 16'd1)
                                top_state <= TOP_RLC_WAIT;
                            else
                                eg_lin_rem <= eg_lin_rem - 16'd1;
                        end
                    end
                end

                TOP_RLC_WAIT: begin
                    if (!eg_rd_pend && (eg_cnt == 3'd0) && !rlc_out_valid) begin
                        top_state <= TOP_IDLE;
                        irq_done  <= 1'b1;
                    end
                end

                default: top_state <= TOP_IDLE;
            endcase
        end
    end

endmodule
