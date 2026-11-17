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
  input logic [AWIDTH - 1:0] predicted_target_i,
  input logic pc_en_i,
  input logic jump_branch_i,
  input logic predicted_branch_i,
	// outputs
	output logic [AWIDTH - 1:0] pc_o,
  output logic [DWIDTH - 1:0] insn_o
);

    logic [AWIDTH - 1:0] pc = BASEADDR;
    assign pc_o = pc;

    always_ff @(posedge clk) begin
        if (rst) begin
            pc <= BASEADDR;
        end
        else if (pc_en_i) begin
            if (jump_branch_i) begin
                pc <= next_pc_i;
            end
            else if (predicted_branch_i) begin
                pc <= predicted_target_i;
            end
            else begin
                pc <= next_pc_i + 32'd4;
            end
        end
    end

endmodule : fetch
