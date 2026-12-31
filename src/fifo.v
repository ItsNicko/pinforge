// Parameterized synchronous FIFO with level output. PinForge, Apache-2.0.
`default_nettype none
module fifo #(
    parameter WIDTH = 32,
    parameter DEPTH = 16,
    parameter AW = 4
) (
    input  wire             clk,
    input  wire             rst_n,
    input  wire             flush,
    input  wire             push,
    input  wire [WIDTH-1:0] push_data,
    input  wire             pop,
    output wire [WIDTH-1:0] pop_data,
    output wire             empty,
    output wire             full,
    output reg  [AW:0]      level
);
    reg [WIDTH-1:0] mem [0:DEPTH-1];
    reg [AW-1:0] wr_ptr, rd_ptr;
    assign empty = (level == 0);
    assign full  = (level == DEPTH[AW:0]);
    assign pop_data = mem[rd_ptr];
    wire do_push = push && !full;
    wire do_pop  = pop && !empty;
    always @(posedge clk) begin
        if (!rst_n || flush) begin
            wr_ptr <= 0; rd_ptr <= 0; level <= 0;
        end else begin
            if (do_push) begin
                mem[wr_ptr] <= push_data;
                wr_ptr <= wr_ptr + 1'b1;
            end
            if (do_pop) rd_ptr <= rd_ptr + 1'b1;
            case ({do_push, do_pop})
                2'b10: level <= level + 1'b1;
                2'b01: level <= level - 1'b1;
                default: level <= level;
            endcase
        end
    end
endmodule
`default_nettype wire
