// Host SPI slave, mode 0, MSB first. Command protocol docs/host_protocol.md.
// SCK/MOSI/CS_n synchronized to clk domain, edge detected. Apache-2.0.
`default_nettype none
module host_spi (
    input  wire        clk,
    input  wire        rst_n,
    input  wire        spi_sck,
    input  wire        spi_mosi,
    input  wire        spi_cs_n,
    output reg         spi_miso,
    // prog mem write / readback
    output reg         prog_wr,
    output reg  [1:0]  prog_engine,
    output reg  [6:0]  prog_addr,
    output reg  [15:0] prog_data,
    output reg  [1:0]  rb_engine,
    output reg  [6:0]  rb_addr,
    input  wire [15:0] rb_data,
    // config / control strobes
    output reg         pinbase_wr,
    output reg  [1:0]  pinbase_engine,
    output reg  [2:0]  pinbase_val,
    output reg         owner_wr,
    output reg  [2:0]  owner_pin,
    output reg  [1:0]  owner_engine,
    output reg  [3:0]  start_mask,
    output reg         start_strobe,
    output reg  [3:0]  stop_mask,
    output reg         stop_strobe,
    output reg         reset_strobe,
    output reg  [7:0]  clk_div,
    // fifos
    output reg         tx_push,
    output reg  [31:0] tx_push_data,
    input  wire        tx_full,
    output reg         rx_pop,
    input  wire [33:0] rx_pop_data,   // {engine[1:0], data[31:0]}
    input  wire        rx_empty,
    input  wire [4:0]  tx_level,
    input  wire [4:0]  rx_level,
    input  wire [19:0] eng_status     // 4 x 5 bits
);
    reg [2:0] sck_sync, cs_sync;
    reg [1:0] mosi_sync;
    always @(posedge clk) begin
        if (!rst_n) begin sck_sync <= 0; cs_sync <= 3'b111; mosi_sync <= 0; end
        else begin
            sck_sync <= {sck_sync[1:0], spi_sck};
            cs_sync <= {cs_sync[1:0], spi_cs_n};
            mosi_sync <= {mosi_sync[0], spi_mosi};
        end
    end
    wire sck_rise = (sck_sync[2:1] == 2'b01);
    wire sck_fall = (sck_sync[2:1] == 2'b10);
    wire cs_active = !cs_sync[1];
    wire cs_fall = (cs_sync[2:1] == 2'b10);

    reg [7:0] rx_shift, tx_shift, cmd;
    reg [2:0] bit_cnt;
    reg [8:0] byte_idx;      // bytes completed in transaction
    reg [7:0] arg0, arg1;
    reg [31:0] word_buf;
    reg [6:0] load_addr;
    reg [7:0] rb_count;
    reg [33:0] rx_latch;
    reg rx_latch_empty;
    reg overflow_f;

    // next MISO byte after byte_idx completes (computed in byte_done logic)
    reg [7:0] next_tx;

    wire byte_done = cs_active && sck_rise && (bit_cnt == 3'd7);
    wire [7:0] rx_byte = {rx_shift[6:0], mosi_sync[1]};

    always @(posedge clk) begin
        prog_wr <= 0; pinbase_wr <= 0; owner_wr <= 0;
        start_strobe <= 0; stop_strobe <= 0; reset_strobe <= 0;
        tx_push <= 0; rx_pop <= 0;
        if (!rst_n) begin
            bit_cnt <= 0; byte_idx <= 0; cmd <= 0; spi_miso <= 0;
            tx_shift <= 0; rx_shift <= 0; clk_div <= 0; overflow_f <= 0;
            rb_engine <= 0; rb_addr <= 0;
        end else if (cs_fall) begin
            bit_cnt <= 0; byte_idx <= 0; tx_shift <= 8'h00;
            spi_miso <= 0;
        end else if (cs_active) begin
            if (sck_rise) begin
                rx_shift <= {rx_shift[6:0], mosi_sync[1]};
                bit_cnt <= bit_cnt + 3'd1;
                if (bit_cnt == 3'd7) begin
                    byte_idx <= byte_idx + 9'd1;
                    tx_shift <= next_tx;
                    // ---- command state machine on rx_byte ----
                    if (byte_idx == 0) begin
                        cmd <= rx_byte;
                        if (rx_byte == 8'h08) begin // POP_RX latch+pop now
                            rx_latch <= rx_pop_data;
                            rx_latch_empty <= rx_empty;
                            if (!rx_empty) rx_pop <= 1;
                        end
                        if (rx_byte == 8'h0A) reset_strobe <= 1;
                    end else begin
                        case (cmd)
                        8'h01: begin // LOAD_PROG eng, addr, words BE
                            if (byte_idx == 1) prog_engine <= rx_byte[1:0];
                            else if (byte_idx == 2) load_addr <= rx_byte[6:0];
                            else if (byte_idx[0]) word_buf[15:8] <= rx_byte;
                            else begin
                                prog_wr <= 1;
                                prog_addr <= load_addr;
                                prog_data <= {word_buf[15:8], rx_byte};
                                load_addr <= load_addr + 7'd1;
                            end
                        end
                        8'h02: begin // SET_PINBASE
                            if (byte_idx == 1) pinbase_engine <= rx_byte[1:0];
                            else if (byte_idx == 2) begin
                                pinbase_wr <= 1; pinbase_val <= rx_byte[2:0];
                            end
                        end
                        8'h03: begin // SET_OWNER pin, engine
                            if (byte_idx == 1) owner_pin <= rx_byte[2:0];
                            else if (byte_idx == 2) begin
                                owner_wr <= 1; owner_engine <= rx_byte[1:0];
                            end
                        end
                        8'h04: if (byte_idx == 1) begin
                            start_mask <= rx_byte[3:0]; start_strobe <= 1;
                        end
                        8'h05: if (byte_idx == 1) begin
                            stop_mask <= rx_byte[3:0]; stop_strobe <= 1;
                        end
                        8'h07: begin // PUSH_TX 4 bytes BE
                            word_buf <= {word_buf[23:0], rx_byte};
                            if (byte_idx == 4) begin
                                if (!tx_full) begin
                                    tx_push <= 1;
                                    tx_push_data <= {word_buf[23:0], rx_byte};
                                end else overflow_f <= 1;
                            end
                        end
                        8'h0B: begin // READ_PROG eng, addr, count
                            if (byte_idx == 1) rb_engine <= rx_byte[1:0];
                            else if (byte_idx == 2) rb_addr <= rx_byte[6:0];
                            else if (byte_idx == 3) rb_count <= rx_byte;
                            else if (byte_idx[0] == 1'b0 && byte_idx >= 4) begin
                                // finished a word's low byte; advance
                                rb_addr <= rb_addr + 7'd1;
                            end
                        end
                        8'h0D: if (byte_idx == 1) clk_div <= rx_byte;
                        default: ;
                        endcase
                        if (byte_idx == 1) arg0 <= rx_byte;
                        if (byte_idx == 2) arg1 <= rx_byte;
                    end
                end
            end
            if (sck_fall) begin
                spi_miso <= tx_shift[7];
                tx_shift <= {tx_shift[6:0], 1'b0};
            end
        end else begin
            bit_cnt <= 0; spi_miso <= 0;
        end
    end

    // MISO byte to send during the byte AFTER the one completing now.
    // byte_idx is index of byte completing; next byte index = byte_idx+1.
    always @* begin
        next_tx = 8'h00;
        if (byte_idx == 0) begin
            case (rx_byte)
                8'h06: next_tx = {3'd0, eng_status[4:0]};
                8'h08: next_tx = rx_empty ? 8'hFF : {6'd0, rx_pop_data[33:32]};
                8'h09: next_tx = {3'd0, tx_level};
                8'h0C: next_tx = 8'h50;
                8'h01,8'h02,8'h03,8'h04,8'h05,8'h07,8'h0A,8'h0B,8'h0D:
                    next_tx = 8'h00;
                default: next_tx = 8'hEE;
            endcase
        end else begin
            case (cmd)
            8'h06: case (byte_idx)
                8'd1: next_tx = {3'd0, eng_status[9:5]};
                8'd2: next_tx = {3'd0, eng_status[14:10]};
                8'd3: next_tx = {3'd0, eng_status[19:15]};
                default: next_tx = 8'h00;
            endcase
            8'h08: case (byte_idx)
                8'd1: next_tx = rx_latch_empty ? 8'h00 : rx_latch[31:24];
                8'd2: next_tx = rx_latch_empty ? 8'h00 : rx_latch[23:16];
                8'd3: next_tx = rx_latch_empty ? 8'h00 : rx_latch[15:8];
                8'd4: next_tx = rx_latch_empty ? 8'h00 : rx_latch[7:0];
                default: next_tx = 8'h00;
            endcase
            8'h09: next_tx = (byte_idx == 1) ? {3'd0, rx_level} : 8'h00;
            8'h0C: case (byte_idx)
                8'd1: next_tx = 8'h46;
                8'd2: next_tx = 8'h01;
                8'd3: next_tx = 8'h00;
                default: next_tx = 8'h00;
            endcase
            8'h0B: begin
                if (byte_idx == 3) next_tx = rb_data[15:8];
                else if (byte_idx >= 4)
                    next_tx = byte_idx[0] ? rb_data[15:8] : rb_data[7:0];
            end
            default: next_tx = 8'h00;
            endcase
        end
    end
endmodule
`default_nettype wire
