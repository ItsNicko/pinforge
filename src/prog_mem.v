// Flop program memory, asymmetric depths per engine (v3 area cut):
// engine 0: 48 words, engine 1: 32, engine 2: 64, engine 3: 112.
// 256 words total, half the original 4x128. Depths are sized to the
// demo programs (UART TX/JTAG, UART RX, SPI, I2C); the assembler
// enforces the per-engine limit from the .engine directive.
// Host write, combinational engine reads. Addresses wrap modulo the
// engine's depth. Readback shares engine read ports (top muxes
// rb_addr in while engines halted), saving 4 mux trees.
`default_nettype none
module prog_mem (
    input  wire        clk,
    input  wire        host_wr,
    input  wire [1:0]  host_engine,
    input  wire [6:0]  host_addr,
    input  wire [15:0] host_data,
    input  wire [6:0]  rd_addr0, input wire [6:0] rd_addr1,
    input  wire [6:0]  rd_addr2, input wire [6:0] rd_addr3,
    output wire [15:0] rd_data0, output wire [15:0] rd_data1,
    output wire [15:0] rd_data2, output wire [15:0] rd_data3
);
    reg [15:0] mem0 [0:47];
    reg [15:0] mem1 [0:31];
    reg [15:0] mem2 [0:63];
    reg [15:0] mem3 [0:111];
    // Wrap modulo depth: 48 needs two subtracts (addr up to 127),
    // 112 one, 32/64 are bit truncations.
    wire [6:0] w0 = (host_addr >= 7'd96) ? host_addr - 7'd96 :
                    (host_addr >= 7'd48) ? host_addr - 7'd48 : host_addr;
    wire [6:0] w3 = (host_addr >= 7'd112) ? host_addr - 7'd112 : host_addr;
    wire [6:0] r0 = (rd_addr0 >= 7'd96) ? rd_addr0 - 7'd96 :
                    (rd_addr0 >= 7'd48) ? rd_addr0 - 7'd48 : rd_addr0;
    wire [6:0] r3 = (rd_addr3 >= 7'd112) ? rd_addr3 - 7'd112 : rd_addr3;
    always @(posedge clk) begin
        if (host_wr) begin
            case (host_engine)
                2'd0: mem0[w0] <= host_data;
                2'd1: mem1[host_addr[4:0]] <= host_data;
                2'd2: mem2[host_addr[5:0]] <= host_data;
                default: mem3[w3] <= host_data;
            endcase
        end
    end
    assign rd_data0 = mem0[r0];
    assign rd_data1 = mem1[rd_addr1[4:0]];
    assign rd_data2 = mem2[rd_addr2[5:0]];
    assign rd_data3 = mem3[r3];
endmodule
`default_nettype wire
