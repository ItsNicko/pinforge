// PinForge integration: 4 engines, prog mem, pin fabric, FIFOs, host SPI.
`default_nettype none
module pinforge_top (
    input  wire       clk,
    input  wire       rst_n,
    input  wire       spi_sck,
    input  wire       spi_mosi,
    input  wire       spi_cs_n,
    output wire       spi_miso,
    input  wire [7:0] proto_in,
    output wire [7:0] proto_out,
    output wire [7:0] proto_oe,
    output wire       irq_out,
    output wire       rx_nonempty,
    output wire       tx_full_out,
    output wire [3:0] eng_running
);
    wire prog_wr; wire [1:0] prog_engine; wire [6:0] prog_addr;
    wire [15:0] prog_data_w;
    wire [1:0] rb_engine; wire [6:0] rb_addr;
    wire all_halted = !(|eng_running);
    wire [15:0] rb_data = instr[rb_engine];
    wire pinbase_wr; wire [1:0] pinbase_engine; wire [2:0] pinbase_val;
    wire owner_wr; wire [2:0] owner_pin; wire [1:0] owner_engine;
    wire [3:0] start_mask, stop_mask;
    wire start_strobe, stop_strobe, reset_strobe;
    wire [7:0] clk_div;
    wire host_tx_push; wire [31:0] host_tx_data;
    wire host_rx_pop; wire [33:0] rx_pop_data; wire rx_empty;
<<<<<<< HEAD
    wire [4:0] tx_level, rx_level; // FIFO depth 8, level[4] tied 0
    assign tx_level[4] = 1'b0; assign rx_level[4] = 1'b0;
=======
    wire [4:0] tx_level, rx_level;
>>>>>>> 0b60dd99792f247bac443a879d663785287d1fb4
    wire tx_full, rx_full;

    // engine clock divider
    reg [7:0] div_cnt;
    wire tick_en = (div_cnt == 0);
    always @(posedge clk) begin
        if (!rst_n) div_cnt <= 0;
        else div_cnt <= (div_cnt >= clk_div) ? 8'd0 : div_cnt + 8'd1;
    end

    wire [6:0] pc_addr [0:3];
    wire [15:0] instr [0:3];
    wire [7:0] pin_in_sync;
    wire [3:0] eng_pin_wr, eng_pin_value, eng_oe_en, eng_oe_clr;
    wire [11:0] eng_pin_idx;
    wire [3:0] tx_req, rx_req;
    wire [31:0] rx_data [0:3];
    wire [31:0] tx_fifo_data;
    wire tx_empty;
    reg [7:0] irq_flags;
    wire [3:0] irq_wr, irq_set;
    wire [11:0] irq_idx;
    wire [19:0] eng_status;
    wire [3:0] rx_grant, tx_grant;

    // round-robin arbitration, one grant per cycle
    reg [1:0] rx_rr, tx_rr;
    function [3:0] rr_grant;
        input [3:0] req; input [1:0] rr;
        begin
            case (rr)
            2'd0: rr_grant = req[0] ? 4'b0001 : req[1] ? 4'b0010 :
                             req[2] ? 4'b0100 : req[3] ? 4'b1000 : 4'b0000;
            2'd1: rr_grant = req[1] ? 4'b0010 : req[2] ? 4'b0100 :
                             req[3] ? 4'b1000 : req[0] ? 4'b0001 : 4'b0000;
            2'd2: rr_grant = req[2] ? 4'b0100 : req[3] ? 4'b1000 :
                             req[0] ? 4'b0001 : req[1] ? 4'b0010 : 4'b0000;
            default: rr_grant = req[3] ? 4'b1000 : req[0] ? 4'b0001 :
                                req[1] ? 4'b0010 : req[2] ? 4'b0100 : 4'b0000;
            endcase
        end
    endfunction
    assign rx_grant = tick_en ? rr_grant(rx_req & {4{!rx_full}}, rx_rr) : 4'b0;
    assign tx_grant = tick_en ? rr_grant(tx_req & {4{!tx_empty}}, tx_rr) : 4'b0;
    wire rx_push_any = |rx_grant;
    wire tx_pop_any = |tx_grant;
    wire [1:0] rx_grant_id = rx_grant[1] ? 2'd1 : rx_grant[2] ? 2'd2 :
                             rx_grant[3] ? 2'd3 : 2'd0;
    wire [31:0] rx_push_data = rx_data[rx_grant_id];

    integer e;
    always @(posedge clk) begin
        if (!rst_n || reset_strobe) begin
            irq_flags <= 0; rx_rr <= 0; tx_rr <= 0;
        end else begin
            if (rx_push_any) rx_rr <= rx_grant_id + 2'd1;
            if (tx_pop_any) tx_rr <= tx_rr + 2'd1;
            for (e = 0; e < 4; e = e + 1)
                if (irq_wr[e]) irq_flags[irq_idx[e*3 +: 3]] <= irq_set[e];
        end
    end

    prog_mem u_mem (
        .clk(clk), .host_wr(prog_wr), .host_engine(prog_engine),
        .host_addr(prog_addr), .host_data(prog_data_w),
        .rd_addr0(all_halted ? rb_addr : pc_addr[0]),
        .rd_addr1(all_halted ? rb_addr : pc_addr[1]),
        .rd_addr2(all_halted ? rb_addr : pc_addr[2]),
        .rd_addr3(all_halted ? rb_addr : pc_addr[3]),
        .rd_data0(instr[0]), .rd_data1(instr[1]),
        .rd_data2(instr[2]), .rd_data3(instr[3])
    );

    pin_fabric u_pins (
        .clk(clk), .rst_n(rst_n), .proto_in(proto_in),
        .proto_out(proto_out), .proto_oe(proto_oe),
        .pin_in_sync(pin_in_sync),
        .eng_wr(eng_pin_wr), .eng_pin(eng_pin_idx),
        .eng_value(eng_pin_value), .eng_oe_en(eng_oe_en),
        .eng_oe_clr(eng_oe_clr),
        .owner_wr(owner_wr), .owner_pin(owner_pin),
        .owner_engine(owner_engine)
    );

<<<<<<< HEAD
    fifo #(.WIDTH(34), .DEPTH(8), .AW(3)) u_rx_fifo (
        .clk(clk), .rst_n(rst_n), .flush(reset_strobe),
        .push(rx_push_any), .push_data({rx_grant_id, rx_push_data}),
        .pop(host_rx_pop), .pop_data(rx_pop_data),
        .empty(rx_empty), .full(rx_full), .level(rx_level[3:0])
    );
    fifo #(.WIDTH(32), .DEPTH(8), .AW(3)) u_tx_fifo (
        .clk(clk), .rst_n(rst_n), .flush(reset_strobe),
        .push(host_tx_push), .push_data(host_tx_data),
        .pop(tx_pop_any), .pop_data(tx_fifo_data),
        .empty(tx_empty), .full(tx_full), .level(tx_level[3:0])
=======
    fifo #(.WIDTH(34), .DEPTH(16), .AW(4)) u_rx_fifo (
        .clk(clk), .rst_n(rst_n), .flush(reset_strobe),
        .push(rx_push_any), .push_data({rx_grant_id, rx_push_data}),
        .pop(host_rx_pop), .pop_data(rx_pop_data),
        .empty(rx_empty), .full(rx_full), .level(rx_level)
    );
    fifo #(.WIDTH(32), .DEPTH(16), .AW(4)) u_tx_fifo (
        .clk(clk), .rst_n(rst_n), .flush(reset_strobe),
        .push(host_tx_push), .push_data(host_tx_data),
        .pop(tx_pop_any), .pop_data(tx_fifo_data),
        .empty(tx_empty), .full(tx_full), .level(tx_level)
>>>>>>> 0b60dd99792f247bac443a879d663785287d1fb4
    );

    genvar g;
    generate
        for (g = 0; g < 4; g = g + 1) begin : engines
            engine #(.ENGINE_ID(g)) u_eng (
                .clk(clk), .rst_n(rst_n), .tick_en(tick_en),
                .start_pulse(start_strobe && start_mask[g]),
                .stop_pulse(stop_strobe && stop_mask[g]),
                .reset_pulse(reset_strobe),
                .prog_addr(pc_addr[g]), .prog_data(instr[g]),
                .pin_in(pin_in_sync),
                .pin_wr(eng_pin_wr[g]),
                .pin_index(eng_pin_idx[g*3 +: 3]),
                .pin_value(eng_pin_value[g]),
                .pin_oe_en(eng_oe_en[g]), .pin_oe_clr(eng_oe_clr[g]),
                .pinbase_wr(pinbase_wr && pinbase_engine == g[1:0]),
                .pinbase_in(pinbase_val),
                .tx_data(tx_fifo_data), .tx_empty(tx_empty),
                .tx_req(tx_req[g]), .tx_grant(tx_grant[g]),
                .rx_req(rx_req[g]), .rx_data(rx_data[g]),
                .rx_grant(rx_grant[g]), .rx_full(rx_full),
                .irq_flags(irq_flags),
                .irq_wr(irq_wr[g]), .irq_index(irq_idx[g*3 +: 3]),
                .irq_set(irq_set[g]),
                .status(eng_status[g*5 +: 5]),
                .dbg_x(), .dbg_y(), .dbg_pc()
            );
        end
    endgenerate

    host_spi u_host (
        .clk(clk), .rst_n(rst_n),
        .spi_sck(spi_sck), .spi_mosi(spi_mosi), .spi_cs_n(spi_cs_n),
        .spi_miso(spi_miso),
        .prog_wr(prog_wr), .prog_engine(prog_engine),
        .prog_addr(prog_addr), .prog_data(prog_data_w),
        .rb_engine(rb_engine), .rb_addr(rb_addr), .rb_data(rb_data),
        .pinbase_wr(pinbase_wr), .pinbase_engine(pinbase_engine),
        .pinbase_val(pinbase_val),
        .owner_wr(owner_wr), .owner_pin(owner_pin),
        .owner_engine(owner_engine),
        .start_mask(start_mask), .start_strobe(start_strobe),
        .stop_mask(stop_mask), .stop_strobe(stop_strobe),
        .reset_strobe(reset_strobe), .clk_div(clk_div),
        .tx_push(host_tx_push), .tx_push_data(host_tx_data),
        .tx_full(tx_full),
        .rx_pop(host_rx_pop), .rx_pop_data(rx_pop_data),
        .rx_empty(rx_empty), .tx_level(tx_level), .rx_level(rx_level),
        .eng_status(eng_status)
    );

    assign eng_running = {eng_status[15], eng_status[10],
                          eng_status[5], eng_status[0]};
    assign rx_nonempty = !rx_empty;
    assign tx_full_out = tx_full;
    assign irq_out = (!rx_empty) || eng_status[1] || eng_status[6] ||
                     eng_status[11] || eng_status[16];
endmodule
`default_nettype wire
