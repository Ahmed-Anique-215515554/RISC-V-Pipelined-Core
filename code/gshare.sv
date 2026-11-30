/*
 * Gshare direction predictor.
 * XOR indexing and global history are kept here.
 * The PHT module owns the prediction counters.
 */
module gshare #(
    parameter int INDEX_WIDTH = 8,
    parameter int HISTORY_WIDTH = INDEX_WIDTH
) (
    input logic clk,
    input logic reset,

    input  logic [INDEX_WIDTH-1:0] pc_i,
    output logic                   predict_taken_o,
    output logic [INDEX_WIDTH-1:0] lookup_index_o,

    input logic                   update_enable_i,
    input logic [INDEX_WIDTH-1:0] update_index_i,
    input logic                   actual_taken_i,
    output logic [HISTORY_WIDTH-1:0] history_o
);

    logic [HISTORY_WIDTH-1:0] history_q;
    logic [INDEX_WIDTH-1:0] lookup_index;

`ifndef SYNTHESIS
    initial begin
        if (INDEX_WIDTH < 1 || HISTORY_WIDTH < 1 || HISTORY_WIDTH > INDEX_WIDTH)
            $fatal(1, "gshare requires 1 <= HISTORY_WIDTH <= INDEX_WIDTH");
    end
`endif

    // Short histories occupy the low index bits; high bits are zero-extended.
    // Table size and history length can vary independently without folding.
    assign lookup_index = pc_i ^ INDEX_WIDTH'(history_q);

    // Return the exact lookup index so the pipeline can save it.
    assign lookup_index_o = lookup_index;

    pht #(
        .INDEX_WIDTH(INDEX_WIDTH)
    ) pht_table (
        .clk(clk),
        .reset(reset),
        .lookup_index_i(lookup_index),
        .predict_taken_o(predict_taken_o),
        .update_enable_i(update_enable_i),
        .update_index_i(update_index_i),
        .actual_taken_i(actual_taken_i)
    );

    always_ff @(posedge clk) begin
        if (reset)
            history_q <= '0;
        else if (update_enable_i)
            history_q <=
                (history_q << 1) | HISTORY_WIDTH'(actual_taken_i);
    end

    assign history_o = history_q;

endmodule
