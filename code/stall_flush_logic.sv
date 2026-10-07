/*
 * Module: stall_flush_logic
 *
 * Description: Stall and flush logic
 *
 * Inputs:
 * 1) hazard_i
 * 2) br_jump_i
 * Outputs:
 * 1) pc_en_o -- Signal to determine whether to stall fetch
 * 2) stall_o -- Signal to determine whether to stall pipeline
 * 3) flush_o -- Signal to determine whether to flush pipeline
 */


// Stall Logic Module
module stall_flush_logic (
   input logic hazard_i,
   input logic br_jump_i,
   output logic pc_en_o,
   output logic stall_o,
   output logic flush_o
);
  always_comb begin
    if (br_jump_i) begin
        pc_en_o = 1'b1;
        stall_o = 1'b0;
        flush_o = 1'b1;
    end
    else if (hazard_i) begin
        pc_en_o = 1'b0;
        stall_o = 1'b1;
        flush_o = 1'b0;
    end
    else begin
        pc_en_o = 1'b1;
        stall_o = 1'b0;
        flush_o = 1'b0;
    end
end

endmodule : stall_flush_logic
