// Flop program memory: 4 separate 128x16 arrays (one per engine).
// Separate arrays keep read muxes 128:1 instead of 512:1; generic-cell
// synthesis dropped from ~41k to within budget (docs/area.md).
// Host write, combinational engine reads. Readback shares engine read
// ports (top muxes rb_addr in while engines halted), saving 4 mux trees.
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
    reg [15:0] mem0 [0:127];
    reg [15:0] mem1 [0:127];
    reg [15:0] mem2 [0:127];
    reg [15:0] mem3 [0:127];
    always @(posedge clk) begin
        if (host_wr) begin
            case (host_engine)
                2'd0: mem0[host_addr] <= host_data;
                2'd1: mem1[host_addr] <= host_data;
                2'd2: mem2[host_addr] <= host_data;
                default: mem3[host_addr] <= host_data;
            endcase
        end
    end
    assign rd_data0 = mem0[rd_addr0];
    assign rd_data1 = mem1[rd_addr1];
    assign rd_data2 = mem2[rd_addr2];
    assign rd_data3 = mem3[rd_addr3];
endmodule
`default_nettype wire
