`timescale 1ns/1ps
`default_nettype none
module tb ();
    reg clk = 0, rst_n = 0, ena = 1;
    reg [7:0] ui_in = 8'b00000100; // CS_n high
    reg [7:0] uio_in = 8'hFF;
    wire [7:0] uo_out, uio_out, uio_oe;
    tt_um_pinforge dut (
        .ui_in(ui_in), .uo_out(uo_out), .uio_in(uio_in),
        .uio_out(uio_out), .uio_oe(uio_oe), .ena(ena),
        .clk(clk), .rst_n(rst_n)
    );
    initial begin
        $dumpfile("tb.vcd");
        $dumpvars(0, tb);
    end
endmodule
`default_nettype wire
