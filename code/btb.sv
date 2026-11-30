/*
 * Module: btb
 *
 * Description:
 * Branch Target Buffer (BTB).
 *
 * The BTB is accessed using the PC in the Fetch stage.
 * If the indexed entry is valid and its tag matches the fetch PC,
 * the BTB reports a hit and returns the stored branch target.
 *
 * Resolved taken branches can update the BTB with their actual
 * branch PC and actual target address.
 */

module btb #(
    parameter int AWIDTH  = 32,
    parameter int ENTRIES = 256
)(
    input  logic              clk,
    input  logic              rst,

    // Fetch-stage lookup
    input  logic [AWIDTH-1:0] lookup_pc_i,
    output logic              hit_o,
    output logic [AWIDTH-1:0] target_o,

    // Execute-stage update
    input  logic              update_en_i,
    input  logic [AWIDTH-1:0] update_pc_i,
    input  logic [AWIDTH-1:0] update_target_i
);

    localparam int INDEX_BITS = $clog2(ENTRIES);
    localparam int TAG_BITS   = AWIDTH - INDEX_BITS - 2;

`ifndef SYNTHESIS
    initial begin
        if (ENTRIES < 2 || (ENTRIES & (ENTRIES - 1)) != 0 || TAG_BITS < 1)
            $fatal(1, "BTB ENTRIES must be a power of two >= 2 with at least one tag bit");
    end
`endif

    logic [ENTRIES-1:0] valid;
    logic [TAG_BITS-1:0] tags [0:ENTRIES-1];
    logic [AWIDTH-1:0] targets [0:ENTRIES-1];

    logic [INDEX_BITS-1:0] lookup_index;
    logic [TAG_BITS-1:0]   lookup_tag;

    logic [INDEX_BITS-1:0] update_index;
    logic [TAG_BITS-1:0]   update_tag;

    integer i;

    // Ignore PC[1:0] because RV32I instructions are 4-byte aligned.
    assign lookup_index = lookup_pc_i[INDEX_BITS+1:2];
    assign lookup_tag   = lookup_pc_i[AWIDTH-1:INDEX_BITS+2];

    assign update_index = update_pc_i[INDEX_BITS+1:2];
    assign update_tag   = update_pc_i[AWIDTH-1:INDEX_BITS+2];

    // Combinational lookup used by Fetch.
    always_comb begin
        hit_o    = 1'b0;
        target_o = '0;

        if (valid[lookup_index] &&
            (tags[lookup_index] == lookup_tag)) begin
            hit_o    = 1'b1;
            target_o = targets[lookup_index];
        end
    end

    // Update BTB after a branch has been resolved.
    always_ff @(posedge clk) begin
        if (rst) begin
            valid <= '0;

            for (i = 0; i < ENTRIES; i = i + 1) begin
                tags[i]    <= '0;
                targets[i] <= '0;
            end
        end
        else if (update_en_i) begin
            // One way per index: a different tag replaces this slot. There is
            // no choice among ways, so an LRU policy is not applicable here.
            valid[update_index]   <= 1'b1;
            tags[update_index]    <= update_tag;
            targets[update_index] <= update_target_i;
        end
    end

endmodule : btb
