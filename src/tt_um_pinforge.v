// Tiny Tapeout top wrapper for PinForge. Pin mapping only, no logic.
// ui_in[0]=SPI SCK, [1]=MOSI, [2]=CS_n, [3]=spare, [7:4] reserved
// uo_out[0]=MISO, [1]=IRQ, [2]=RX nonempty, [3]=TX full, [7:4]=running
// uio[7:0]=protocol pins P0-P7
`default_nettype none
module tt_um_pinforge (
    input  wire [7:0] ui_in,
    output wire [7:0] uo_out,
    input  wire [7:0] uio_in,
    output wire [7:0] uio_out,
    output wire [7:0] uio_oe,
    input  wire       ena,
    input  wire       clk,
    input  wire       rst_n
);
    wire miso, irq, rxne, txfull;
    wire [3:0] running;
    pinforge_top u_top (
        .clk(clk), .rst_n(rst_n),
        .spi_sck(ui_in[0]), .spi_mosi(ui_in[1]), .spi_cs_n(ui_in[2]),
        .spi_miso(miso),
        .proto_in(uio_in), .proto_out(uio_out), .proto_oe(uio_oe),
        .irq_out(irq), .rx_nonempty(rxne), .tx_full_out(txfull),
        .eng_running(running)
    );
    assign uo_out = {running, txfull, rxne, irq, miso};
    wire _unused = &{ena, ui_in[7:3], 1'b0};
endmodule
`default_nettype wire
