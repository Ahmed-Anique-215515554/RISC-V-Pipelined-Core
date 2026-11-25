/*
 * Module: fetch
 *
 * Description: Fetch stage
 *
 */
`include "constants.svh"

module fetch #(
    parameter int DWIDTH=32,
    parameter int AWIDTH=32,
    parameter int BASEADDR=32'h01000000
    )(
	// inputs
	input logic clk,
	input logic rst,
  input logic [AWIDTH - 1:0] next_pc_i,
  input logic pc_en_i,
	// outputs
	output logic [AWIDTH - 1:0] pc_o,
  output logic [AWIDTH - 1:0] predicted_next_pc_o,
  output logic [DWIDTH - 1:0] insn_o
);

    logic [AWIDTH - 1:0] pc = BASEADDR;
    assign pc_o = pc;

    // Predict sequential fetch until the BTB supplies targets
    assign predicted_next_pc_o = pc + 32'd4;

    // The component predictors will supply directions here,
    // and EX feedback will enable training when those predictions exist
    logic predicted_taken;
    predictor #(.AWIDTH(AWIDTH)) predictor1 (
        .clk(clk),
        .rst(rst),
        .lookup_pc_i(pc),
        .bimodal_taken_i(1'b0),
        .gshare_taken_i(1'b0),
        .predicted_taken_o(predicted_taken),
        .update_valid_i(1'b0),
        .update_pc_i({AWIDTH{1'b0}}),
        .update_bimodal_taken_i(1'b0),
        .update_gshare_taken_i(1'b0),
        .actual_taken_i(1'b0)
    );

    always_ff @(posedge clk) begin
        if (rst) begin
            pc <= BASEADDR;
        end
        else if (pc_en_i) begin
            pc <= next_pc_i;
        end
    end

endmodule : fetch