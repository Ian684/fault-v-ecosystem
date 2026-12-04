module cv32e40p_clock_gate(
    input wire clk_i, en_i, scan_cg_en_i,
    output wire clk_o
);
    BUFGCE gate(.I(clk_i), .CE(en_i | scan_cg_en_i), .O(clk_o));
endmodule
