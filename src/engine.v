// PinForge pin engine: 16-bit PIO-style ISA, 1 instr/tick + delay.
<<<<<<< HEAD
// OUT/IN with count N take N ticks (1 bit/tick, S_SHIFT); count=1 is
// single-cycle so protocol bit timing is unchanged. Multi-cycle shift
// removes the per-engine barrel shifters (area, docs/area.md).
=======
>>>>>>> 0b60dd99792f247bac443a879d663785287d1fb4
// See docs/isa.md for encoding. Apache-2.0.
`default_nettype none
module engine #(
    parameter ENGINE_ID = 0
) (
    input  wire        clk,
    input  wire        rst_n,
    input  wire        tick_en,
    input  wire        start_pulse,
    input  wire        stop_pulse,
    input  wire        reset_pulse,
    output wire [6:0]  prog_addr,
    input  wire [15:0] prog_data,
    input  wire [7:0]  pin_in,
    output reg         pin_wr,
    output reg  [2:0]  pin_index,
    output reg         pin_value,
    output reg         pin_oe_en,
    output reg         pin_oe_clr,
    input  wire        pinbase_wr,
    input  wire [2:0]  pinbase_in,
    // TX FIFO (host -> engine)
    input  wire [31:0] tx_data,
    input  wire        tx_empty,
    output wire        tx_req,
    input  wire        tx_grant,
    // RX FIFO (engine -> host)
    output wire        rx_req,
    output wire [31:0] rx_data,
    input  wire        rx_grant,
    input  wire        rx_full,
    input  wire [7:0]  irq_flags,
    output reg         irq_wr,
    output reg  [2:0]  irq_index,
    output reg         irq_set,
    output wire [4:0]  status,   // running,halted,wait_timeout,pull_empty,push_full
    output wire [31:0] dbg_x,
    output wire [15:0] dbg_y,
    output wire [7:0]  dbg_pc
);
<<<<<<< HEAD
    localparam S_HALTED = 3'd0, S_EXEC = 3'd1, S_DELAY = 3'd2, S_WAIT = 3'd3,
               S_SHIFT = 3'd4;
    reg [2:0] state;
    reg [4:0] shift_left; // bits remaining in S_SHIFT
=======
    localparam S_HALTED = 2'd0, S_EXEC = 2'd1, S_DELAY = 2'd2, S_WAIT = 2'd3;
    reg [1:0] state;
>>>>>>> 0b60dd99792f247bac443a879d663785287d1fb4
    reg [7:0] pc;
    reg [31:0] x;
    reg [15:0] y;
    reg [4:0] delay_cnt;
    reg [2:0] pinbase;
    reg shiftdir; // 0 MSB/left, 1 LSB/right
    reg wait_timeout_f, pull_empty_f, push_full_f;
    reg [7:0] wait_cnt;

    assign prog_addr = pc[6:0];
    assign dbg_x = x; assign dbg_y = y; assign dbg_pc = pc;
    wire running = (state != S_HALTED);
    assign status = {push_full_f, pull_empty_f, wait_timeout_f, ~running, running};

    wire [3:0] op = prog_data[15:12];
    wire [4:0] delay_f = prog_data[4:0];
    wire is_push = (op == 4'h9);
    wire is_pull = (op == 4'hA);
    assign rx_req = running && (state == S_EXEC) && is_push && (!rx_full || prog_data[11]);
    assign rx_data = x;
    assign tx_req = running && (state == S_EXEC) && is_pull && !tx_empty;

<<<<<<< HEAD
    // One-bit shift helpers. OUT/IN count N iterates these N times
    // (first bit in S_EXEC, rest in S_SHIFT), which is bit-identical
    // to the old barrel-shift semantics for every count/direction.
    wire [4:0] cnt_m1 = prog_data[11:7]; // count-1, 0..31
    wire out_bit = shiftdir ? x[0] : x[31];
    wire [31:0] x_shift1 = shiftdir ? {1'b0, x[31:1]} : {x[30:0], 1'b0};
    wire in_bit = pin_in[pinbase];
    wire [31:0] x_in_pin1 = shiftdir ? {in_bit, x[31:1]}
                                     : {x[30:0], in_bit};
    wire [31:0] x_in_y1 = shiftdir ? {y[0], x[31:1]} : {x[30:0], y[15]};
    wire [15:0] y_shift1 = shiftdir ? {1'b0, y[15:1]} : {y[14:0], 1'b0};
    wire [15:0] y_append1 = shiftdir ? {out_bit, y[15:1]}
                                     : {y[14:0], out_bit};
=======
    // shifted X helpers
    wire [4:0] cnt_m1 = prog_data[11:7];
    wire [5:0] cnt = {1'b0, cnt_m1} + 6'd1; // 1..32
    reg [31:0] x_shifted_out;
    reg out_bit;
    always @* begin
        if (!shiftdir) begin
            out_bit = x[31];
            x_shifted_out = (cnt >= 32) ? 32'd0 : (x << cnt);
        end else begin
            out_bit = x[0];
            x_shifted_out = (cnt >= 32) ? 32'd0 : (x >> cnt);
        end
    end
    wire in_bit = pin_in[pinbase];
    // IN pins: 1 bit at pinbase (serial). IN Y: insert 16 bits.
    // IN zero: shift by count, reuses OUT shifter. (docs/isa.md)
    wire [31:0] x_shifted_in_pin = shiftdir ? {in_bit, x[31:1]}
                                            : {x[30:0], in_bit};
    wire [31:0] x_shifted_in_y = shiftdir ?
        ((x >> cnt) | ({16'd0, y} << (32 - cnt))) :
        ((x << cnt) | ({16'd0, y} >> (16 - cnt[4:0])));
    wire [31:0] x_shifted_in_zero = x_shifted_out;
>>>>>>> 0b60dd99792f247bac443a879d663785287d1fb4

    wire [2:0] jmp_cond = prog_data[11:9];
    reg jmp_take;
    always @* begin
        case (jmp_cond)
            3'd0: jmp_take = 1'b1;
            3'd1: jmp_take = (x == 0);
            3'd2: jmp_take = (y == 0);
            3'd3: jmp_take = wait_timeout_f;
            3'd4: jmp_take = irq_flags[y[2:0]];
            3'd5: jmp_take = pin_in[pinbase];
            3'd6: jmp_take = !rx_full;
            default: jmp_take = !tx_empty;
        endcase
    end

    wire [15:0] mov_src_val = (prog_data[8:6] == 3'd0) ? x[15:0] :
                              (prog_data[8:6] == 3'd1) ? y :
                              (prog_data[8:6] == 3'd2) ? {8'd0, pin_in} :
                              (prog_data[8:6] == 3'd3) ? {8'd0, pc} :
                              (prog_data[8:6] == 3'd4) ? {irq_flags, 3'd0, status} :
                              {13'd0, pinbase};
    wire [31:0] mov_src_val32 = (prog_data[8:6] == 3'd0) ? x :
                                (prog_data[8:6] == 3'd1) ? {16'd0, y} :
                                {16'd0, mov_src_val};

    task advance;
        input [4:0] d;
        begin
            pc <= pc + 8'd1;
            if (d != 0) begin delay_cnt <= d; state <= S_DELAY; end
        end
    endtask

    always @(posedge clk) begin
        pin_wr <= 0; pin_oe_en <= 0; pin_oe_clr <= 0; irq_wr <= 0;
        if (!rst_n || reset_pulse) begin
            state <= S_HALTED; pc <= 0; x <= 0; y <= 0; delay_cnt <= 0;
            pinbase <= 0; shiftdir <= 0;
            wait_timeout_f <= 0; pull_empty_f <= 0; push_full_f <= 0;
<<<<<<< HEAD
            wait_cnt <= 0; shift_left <= 0;
=======
            wait_cnt <= 0;
>>>>>>> 0b60dd99792f247bac443a879d663785287d1fb4
        end else if (start_pulse) begin
            state <= S_EXEC; pc <= 0;
            wait_timeout_f <= 0; pull_empty_f <= 0; push_full_f <= 0;
        end else if (stop_pulse) begin
            state <= S_HALTED;
        end else begin
            if (pinbase_wr) pinbase <= pinbase_in;
            if (tick_en) begin
                case (state)
                S_HALTED: ;
                S_DELAY: begin
                    if (delay_cnt <= 1) state <= S_EXEC;
                    delay_cnt <= delay_cnt - 5'd1;
                end
                S_WAIT: begin
                    if (pin_in[prog_data[10:8]] == prog_data[11]) begin
                        wait_timeout_f <= 0;
                        pc <= pc + 8'd1; state <= S_EXEC;
                    end else if (prog_data[7:0] != 0) begin
                        if (wait_cnt >= prog_data[7:0]) begin
                            wait_timeout_f <= 1;
                            pc <= pc + 8'd1; state <= S_EXEC;
                        end else wait_cnt <= wait_cnt + 8'd1;
                    end
                end
<<<<<<< HEAD
                S_SHIFT: begin
                    // prog_data still points at the OUT/IN being run.
                    if (op == 4'h3) begin // OUT, one more bit
                        x <= x_shift1;
                        if (prog_data[6:5] == 2'd0) begin
                            pin_wr <= 1; pin_index <= pinbase;
                            pin_value <= out_bit; pin_oe_en <= 1;
                        end else if (prog_data[6:5] == 2'd1) begin
                            y <= y_append1;
                        end
                    end else begin // IN, one more bit
                        if (prog_data[6:5] == 2'd1) begin
                            x <= x_in_y1; y <= y_shift1;
                        end else if (prog_data[6:5] == 2'd0) begin
                            x <= x_in_pin1;
                        end else begin
                            x <= x_shift1;
                        end
                    end
                    if (shift_left <= 5'd1) begin
                        state <= S_EXEC;
                        advance(delay_f);
                    end else begin
                        shift_left <= shift_left - 5'd1;
                    end
                end
=======
>>>>>>> 0b60dd99792f247bac443a879d663785287d1fb4
                S_EXEC: begin
                    case (op)
                    4'h0: advance(delay_f); // NOP
                    4'h1, 4'hC: begin // SET / SIDE
                        pin_wr <= 1; pin_index <= prog_data[11:9];
                        pin_value <= prog_data[8]; pin_oe_en <= 1;
                        advance(delay_f);
                    end
                    4'h2: begin // CLR_OE
                        pin_wr <= 1; pin_index <= prog_data[11:9];
                        pin_oe_clr <= 1;
                        advance(delay_f);
                    end
<<<<<<< HEAD
                    4'h3: begin // OUT, first bit now, rest in S_SHIFT
                        x <= x_shift1;
=======
                    4'h3: begin // OUT
                        x <= x_shifted_out;
>>>>>>> 0b60dd99792f247bac443a879d663785287d1fb4
                        if (prog_data[6:5] == 2'd0) begin
                            pin_wr <= 1; pin_index <= pinbase;
                            pin_value <= out_bit; pin_oe_en <= 1;
                        end else if (prog_data[6:5] == 2'd1) begin
<<<<<<< HEAD
                            y <= y_append1;
                        end
                        if (cnt_m1 != 0) begin
                            shift_left <= cnt_m1; state <= S_SHIFT;
                        end else advance(delay_f);
                    end
                    4'h4: begin // IN, first bit now, rest in S_SHIFT
                        if (prog_data[6:5] == 2'd1) begin
                            x <= x_in_y1; y <= y_shift1;
                        end else if (prog_data[6:5] == 2'd0) begin
                            x <= x_in_pin1;
                        end else begin
                            x <= x_shift1;
                        end
                        if (cnt_m1 != 0) begin
                            shift_left <= cnt_m1; state <= S_SHIFT;
                        end else advance(delay_f);
=======
                            // OUT n,y appends shifted bits into Y
                            y <= shiftdir ?
                                ((y >> cnt) | (x[15:0] << (16 - cnt[4:0]))) :
                                ((y << cnt) | (x[31:16] >> (16 - cnt[4:0])));
                        end
                        advance(delay_f);
                    end
                    4'h4: begin // IN
                        if (prog_data[6:5] == 2'd1)
                            y <= shiftdir ? (y >> cnt) : (y << cnt);
                        case (prog_data[6:5])
                            2'd0: x <= x_shifted_in_pin;
                            2'd1: x <= x_shifted_in_y;
                            default: x <= x_shifted_in_zero;
                        endcase
                        advance(delay_f);
>>>>>>> 0b60dd99792f247bac443a879d663785287d1fb4
                    end
                    4'h5: begin // MOV
                        if (prog_data[11:9] == 3'd2) begin
                            pin_wr <= 1; pin_index <= pinbase;
                            pin_value <= mov_src_val[0]; pin_oe_en <= 1;
                        end
                        case (prog_data[11:9])
                            3'd0: x <= mov_src_val32;
                            3'd1: y <= mov_src_val;
                            3'd3: pc <= mov_src_val[7:0];
                            3'd5: pinbase <= mov_src_val[2:0];
                            default: ;
                        endcase
                        if (prog_data[11:9] != 3'd3) advance(delay_f);
                        else if (delay_f != 0) begin
                            delay_cnt <= delay_f; state <= S_DELAY;
                        end
                    end
                    4'h6: begin // WAIT
                        if (pin_in[prog_data[10:8]] == prog_data[11]) begin
                            wait_timeout_f <= 0; pc <= pc + 8'd1;
                        end else begin
                            wait_cnt <= 0; state <= S_WAIT;
                        end
                    end
                    4'h7: pc <= jmp_take ? prog_data[7:0] : pc + 8'd1; // JMP
                    4'h8: begin // DECJ
                        if (y != 0) begin
                            y <= y - 16'd1;
                            pc <= prog_data[11:4];
                        end else pc <= pc + 8'd1;
                        if (prog_data[3:0] != 0) begin
                            delay_cnt <= {1'b0, prog_data[3:0]};
                            state <= S_DELAY;
                        end
                    end
                    4'h9: begin // PUSH
                        if (rx_full) begin
                            push_full_f <= 1;
                            if (!prog_data[11]) begin x <= 0; advance(delay_f); end
                            // blocking: stall in EXEC until grant
                        end else if (rx_grant) begin
                            push_full_f <= 0; x <= 0; advance(delay_f);
                        end
                        // else arbitration stall
                    end
                    4'hA: begin // PULL
                        if (tx_empty) begin
                            pull_empty_f <= 1;
                            if (!prog_data[11]) advance(delay_f);
                        end else if (tx_grant) begin
                            pull_empty_f <= 0; x <= tx_data; advance(delay_f);
                        end
                    end
                    4'hB: begin // IRQ
                        irq_wr <= 1; irq_index <= prog_data[11:9];
                        irq_set <= prog_data[8];
                        advance(delay_f);
                    end
                    4'hD: begin // LDI
                        y <= {4'd0, prog_data[11:0]};
                        pc <= pc + 8'd1;
                    end
                    4'hE: begin // SHIFTDIR
                        shiftdir <= prog_data[11];
                        advance(delay_f);
                    end
                    default: state <= S_HALTED; // HALT
                    endcase
                end
                default: state <= S_HALTED;
                endcase
            end
        end
    end
endmodule
`default_nettype wire
