// Pin fabric: per-pin value/OE/owner, 2-flop input synchronizers.
// Only the owner engine's writes affect a pin; non-owner writes ignored.
`default_nettype none
module pin_fabric (
    input  wire        clk,
    input  wire        rst_n,
    input  wire [7:0]  proto_in,
    output wire [7:0]  proto_out,
    output wire [7:0]  proto_oe,
    output wire [7:0]  pin_in_sync,
    // 4 engine write requesters, packed
    input  wire [3:0]  eng_wr,        // strobe per engine
    input  wire [11:0] eng_pin,       // 3 bits per engine
    input  wire [3:0]  eng_value,
    input  wire [3:0]  eng_oe_en,     // set OE on with value
    input  wire [3:0]  eng_oe_clr,    // release OE
    // host owner config
    input  wire        owner_wr,
    input  wire [2:0]  owner_pin,
    input  wire [1:0]  owner_engine
);
    reg [7:0] value_r, oe_r;
    reg [1:0] owner [0:7];
    reg [7:0] sync1, sync2;
    assign proto_out = value_r;
    assign proto_oe = oe_r;
    assign pin_in_sync = sync2;
    integer i, e;
    always @(posedge clk) begin
        if (!rst_n) begin
            value_r <= 0; oe_r <= 0; sync1 <= 0; sync2 <= 0;
            for (i = 0; i < 8; i = i + 1) owner[i] <= i[1:0];
        end else begin
            sync1 <= proto_in;
            sync2 <= sync1;
            if (owner_wr) owner[owner_pin] <= owner_engine;
            for (e = 0; e < 4; e = e + 1) begin
                if (eng_wr[e] && owner[eng_pin[e*3 +: 3]] == e[1:0]) begin
                    if (eng_oe_clr[e]) begin
                        oe_r[eng_pin[e*3 +: 3]] <= 1'b0;
                    end else if (eng_oe_en[e]) begin
                        value_r[eng_pin[e*3 +: 3]] <= eng_value[e];
                        oe_r[eng_pin[e*3 +: 3]] <= 1'b1;
                    end
                end
            end
        end
    end
endmodule
`default_nettype wire
