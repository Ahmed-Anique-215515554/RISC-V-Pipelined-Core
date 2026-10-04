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
  // To be filled in Stage 2
  always_comb begin
    // Default operation
    pc_en_o = 1'b1; // Allow fetch
    stall_o = 1'b0; // Do not stall
    flush_o = 1'b0; // Do not flush

    if (hazard_i) begin   // Data hazard
      pc_en_o = 1'b0; // Stall fetch
      stall_o = 1'b1; // Stall Fetch/Decode pipeline registers
      flush_o = 1'b1; // Flush Decode/Execute pipeline registers
    end               // Might need seperate flush Signals for hazards vs jumps
    else if (br_jump_i) begin   // Control hazard
      pc_en_o = 1'b1; // Allow fetch for newly calculated branch target
      stall_o = 1'b0; // Do not stall
      flush_o = 1'b1; // Flush Fetch/Decode pipeline registers
    end
  end
  /*
  always_comb begin
    if (hazard_i) begin
      pc_en_o = 0; // Stall fetch
      stall_o = 1; // Stall pipeline
      flush_o = 0; // Do not flush
    end else if (br_jump_i) begin
      pc_en_o = 1; // Allow fetch
      stall_o = 0; // Do not stall
      flush_o = 1; // Flush pipeline
    end else begin
      pc_en_o = 1; // Allow fetch
      stall_o = 0; // Do not stall
      flush_o = 0; // Do not flush
    end
  end
  */
endmodule: stall_flush_logic
