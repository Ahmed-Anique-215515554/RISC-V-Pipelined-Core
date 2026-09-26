/*
 * Module: igen
 *
 * Description: Immediate value generator
 */
/*
 * Module: igen
 *
 * Description: Immediate value generator
 *
 * Inputs:
 * 1) opcode opcode_i
 * 2) input instruction insn_i
 * Outputs:
 * 2) 32-bit immediate value imm_o
 */
`include "constants.svh"
module igen #(
    parameter int DWIDTH=32
    )(
    input logic [6:0] opcode_i,
    input logic [DWIDTH-1:0] insn_i,
    output logic [DWIDTH-1:0] imm_o
);

  // Logic hole 3: Complete the immediate value generator
  always_comb begin
    case (opcode_i)
      `I_TYPE_L: begin
          /* LH3??? */ //[31:20]
          imm_o= {{20{insn_i[31]}}, insn_i[31:20]};
      end
      `I_TYPE_JALR: begin
          /* LH3??? */ 
           imm_o= {{20{insn_i[31]}}, insn_i[31:20]};
      end
      `I_TYPE: begin
      /* LH3??? */
           imm_o= {{20{insn_i[31]}}, insn_i[31:20]};
      end
      `S_TYPE: begin
          /* LH3??? */ // [31:25] & [11:7]
          imm_o= {{20{insn_i[31]}}, insn_i[31:25], insn_i[11:7]};
      end
      `B_TYPE: begin
      /* LH3??? */
          imm_o= {{19{insn_i[31]}}, insn_i[31] ,insn_i[7] ,insn_i[30:25], insn_i[11:8] , 1'b0};
      end
      `U_TYPE_LUI, `U_TYPE_AUIPC: begin
      /* LH3??? */
          imm_o = {insn_i[31:12], 12'b0};
      end
      //`U_TYPE_AUIPC: begin
      /* LH3??? */
      //end
      `J_TYPE: begin
      /* LH3??? */
          imm_o = {{11{insn_i[31]}}, insn_i[31], insn_i[19:12], insn_i[20], insn_i[30:21], 1'b0};
      end
      /* LH3??? */
    endcase
  end

endmodule : igen
