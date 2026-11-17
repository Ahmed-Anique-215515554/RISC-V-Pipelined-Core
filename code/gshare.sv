/*
 * G-share branch predictor.
 *
 * The PHT is indexed by XORing the branch PC's low bits with the current
 * global branch history register (BHR). Each counter is a 2-bit saturating
 * predictor, and the BHR is shifted with the resolved branch outcome.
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

    localparam int ENTRY_COUNT = 2 ** INDEX_WIDTH;

    localparam logic [1:0] STRONGLY_NOT_TAKEN = 2'b00;
    localparam logic [1:0] WEAKLY_NOT_TAKEN   = 2'b01;
    localparam logic [1:0] STRONGLY_TAKEN     = 2'b11;

    logic [1:0] counters [0:ENTRY_COUNT-1];
    logic [INDEX_WIDTH-1:0] history_q;

    always_comb begin
        predict_taken_o = counters[pc_i ^ history_q][1];
    end

    always_ff @(posedge clk) begin
        if (reset) begin
            for (int i = 0; i < ENTRY_COUNT; i++) begin
                counters[i] <= WEAKLY_NOT_TAKEN;
            end
            history_q <= '0;
        end
        else if (update_enable_i) begin
            logic [INDEX_WIDTH-1:0] update_index;
            update_index = update_pc_i ^ history_q;

            if (actual_taken_i) begin
                if (counters[update_index] != STRONGLY_TAKEN) begin
                    counters[update_index] <= counters[update_index] + 2'd1;
                end
            end
            else begin
                if (counters[update_index] != STRONGLY_NOT_TAKEN) begin
                    counters[update_index] <= counters[update_index] - 2'd1;
                end
            end

            if (INDEX_WIDTH > 1) begin
                history_q <= {history_q[INDEX_WIDTH-2:0], actual_taken_i};
            end
            else begin
                history_q <= INDEX_WIDTH'(actual_taken_i);
            end
        end
    end

    assign history_o = history_q;

endmodule
