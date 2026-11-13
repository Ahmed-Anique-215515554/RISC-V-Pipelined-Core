/*
 * Pattern History Table for gshare.
 *
 * Combinational lookup returns a taken/not-taken prediction.
 * Training updates the saved prediction-time entry on a rising edge.
 */
module pht #(
    parameter int INDEX_WIDTH = 8
) (
    input logic clk,
    input logic reset,

    input  logic [INDEX_WIDTH-1:0] lookup_index_i,
    output logic                   predict_taken_o,

    input logic                   update_enable_i,
    input logic [INDEX_WIDTH-1:0] update_index_i,
    input logic                   actual_taken_i
);

    localparam int ENTRY_COUNT = 2 ** INDEX_WIDTH;

    localparam logic [1:0] STRONGLY_NOT_TAKEN = 2'b00;
    localparam logic [1:0] WEAKLY_NOT_TAKEN   = 2'b01;
    localparam logic [1:0] STRONGLY_TAKEN     = 2'b11;

    logic [1:0] counters [0:ENTRY_COUNT-1];

    // States 10 and 11 predict taken.
    assign predict_taken_o = counters[lookup_index_i][1];

    // Synchronous reset has priority over training.
    always_ff @(posedge clk) begin
        if (reset) begin
            for (int i = 0; i < ENTRY_COUNT; i++) begin
                counters[i] <= WEAKLY_NOT_TAKEN;
            end
        end
        else if (update_enable_i) begin
            if (actual_taken_i) begin
                if (counters[update_index_i] != STRONGLY_TAKEN) begin
                    counters[update_index_i] <=
                        counters[update_index_i] + 2'd1;
                end
            end
            else begin
                if (counters[update_index_i] != STRONGLY_NOT_TAKEN) begin
                    counters[update_index_i] <=
                        counters[update_index_i] - 2'd1;
                end
            end
        end
    end

endmodule