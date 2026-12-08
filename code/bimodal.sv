/*
 * Module: bimodal
 *
 * Description:
 * Bimodal branch direction predictor using 2-bit saturating counters.
 * The branch PC selects a counter, which predicts taken or not taken.
 * Resolved branches update the corresponding counter.
 */

module bimodal #(
    parameter int AWIDTH  = 32,
    parameter int ENTRIES = 256
)(
    input  logic              clk,
    input  logic              rst,

    // Fetch-stage prediction
    input  logic [AWIDTH-1:0] lookup_pc_i,
    output logic              predict_taken_o,

    // Execute-stage update
    input  logic              update_en_i,
    input  logic [AWIDTH-1:0] update_pc_i,
    input  logic              actual_taken_i
);
    localparam int INDEX_BITS = $clog2(ENTRIES);

    // 2-bit saturating counter states
    localparam logic [1:0] STRONGLY_NOT_TAKEN = 2'b00;
    localparam logic [1:0] WEAKLY_NOT_TAKEN   = 2'b01;
    localparam logic [1:0] WEAKLY_TAKEN       = 2'b10;
    localparam logic [1:0] STRONGLY_TAKEN     = 2'b11; 
    

    // One 2-bit prediction counter per table entry.
    logic [1:0] counters [0:ENTRIES-1];

    logic [INDEX_BITS-1:0] lookup_index;
    logic [INDEX_BITS-1:0] update_index;
    // Ignore PC[1:0] because RV32I instructions are 4-byte aligned.
    assign lookup_index = lookup_pc_i[INDEX_BITS+1:2];
    assign update_index = update_pc_i[INDEX_BITS+1:2];

    // The most significant counter bit determines the prediction.
    assign predict_taken_o = counters[lookup_index][1];
    integer i;

    // Reset all counters to weakly not taken, then train resolved branches.
    always_ff @(posedge clk) begin
        if (rst) begin
            for (i = 0; i < ENTRIES; i = i + 1) begin
                counters[i] <= WEAKLY_NOT_TAKEN;
            end
        end
        else if (update_en_i) begin
            if (actual_taken_i) begin
                if (counters[update_index] != STRONGLY_TAKEN)
                    counters[update_index] <= counters[update_index] + 2'b01;
            end
            else begin
                if (counters[update_index] != STRONGLY_NOT_TAKEN)
                    counters[update_index] <= counters[update_index] - 2'b01;
            end
        end
    end

endmodule : bimodal
