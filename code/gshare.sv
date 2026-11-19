/*
 * Gshare direction predictor.
 * XOR indexing and global history are kept here.
 * The PHT module owns the prediction counters.
 */
module gshare #(
    parameter int INDEX_WIDTH = 8
) (
    input logic clk,
    input logic reset,

    input  logic [INDEX_WIDTH-1:0] pc_i,
    output logic                   predict_taken_o,

    input logic                   update_enable_i,
    input logic [INDEX_WIDTH-1:0] update_pc_i,
    input logic                   actual_taken_i,
    output logic [INDEX_WIDTH-1:0] history_o
);

    logic [INDEX_WIDTH-1:0] history_q;
    logic [INDEX_WIDTH-1:0] lookup_index;
    logic [INDEX_WIDTH-1:0] update_index;

    assign lookup_index = pc_i ^ history_q;

    // Preserve the existing interface during this refactor.
    // Integration must later supply the saved prediction-time index.
    assign update_index = update_pc_i ^ history_q;

    pht #(
        .INDEX_WIDTH(INDEX_WIDTH)
    ) pht_table (
        .clk(clk),
        .reset(reset),
        .lookup_index_i(lookup_index),
        .predict_taken_o(predict_taken_o),
        .update_enable_i(update_enable_i),
        .update_index_i(update_index),
        .actual_taken_i(actual_taken_i)
    );

    always_ff @(posedge clk) begin
        if (reset)
            history_q <= '0;
        else if (update_enable_i)
            history_q <=
                (history_q << 1) | INDEX_WIDTH'(actual_taken_i);
    end

    assign history_o = history_q;

endmodule
