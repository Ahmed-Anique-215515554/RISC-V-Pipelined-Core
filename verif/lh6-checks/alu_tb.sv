`include "constants.svh"
module alu_tb;
    timeunit 1ns; timeprecision 1ps;
    logic [31:0] a, b, branch_a, branch_b, result;
    logic [6:0] opcode;
    logic [2:0] f3;
    logic [3:0] op;
    logic taken;
    int checks=0, errors=0;
    alu dut(.pc_i(32'h01000000), .rs1_i(a), .rs2_i(b),
        .br_rs1_i(branch_a), .br_rs2_i(branch_b),
        .funct3_i(f3), .funct7_i(7'd0), .opcode_i(opcode),
        .imm_i(32'd12), .alusel_i(op), .res_o(result), .brtaken_o(taken));
    task automatic arithmetic(input logic [3:0] operation,
        input logic [31:0] x,y,expected);
        opcode=`R_TYPE; f3=0; op=operation; a=x; b=y;
        branch_a=0; branch_b=0; #1;
        checks++;
        if(result !== expected || taken !== 0) begin
            errors++; $display("FAIL ALU op=%h a=%h b=%h expected=%h actual=%h",op,a,b,expected,result);
        end
    endtask
    task automatic branch(input logic [2:0] fn,
        input logic [31:0] x,y, input logic expected);
        // Branch comparison uses register values, while the ALU computes PC+offset.
        opcode=`B_TYPE; f3=fn; op=`ALU_ADD;
        a=32'h01000000; b=12; branch_a=x; branch_b=y; #1;
        checks++;
        if(taken !== expected || result !== 32'h0100000c) begin
            errors++; $display("FAIL branch f3=%h a=%h b=%h expected=%b actual=%b target=%h",
                             f3,branch_a,branch_b,expected,taken,result);
        end
    endtask
    initial begin
        arithmetic(`ALU_ADD,32'hffffffff,1,0);
        arithmetic(`ALU_ADD,32'h7fffffff,1,32'h80000000);
        arithmetic(`ALU_SUB,0,1,32'hffffffff);
        arithmetic(`ALU_SUB,32'h80000000,1,32'h7fffffff);
        arithmetic(`ALU_AND,32'hff00ff00,32'h0ff00ff0,32'h0f000f00);
        arithmetic(`ALU_OR,32'hff00ff00,32'h0ff00ff0,32'hfff0fff0);
        arithmetic(`ALU_XOR,32'hff00ff00,32'h0ff00ff0,32'hf0f0f0f0);
        arithmetic(`ALU_SLL,1,31,32'h80000000);
        arithmetic(`ALU_SLL,1,32,1);
        arithmetic(`ALU_SLL,1,33,2);
        arithmetic(`ALU_SRL,32'h80000000,31,1);
        arithmetic(`ALU_SRL,32'h80000000,32,32'h80000000);
        arithmetic(`ALU_SRA,32'h80000000,31,32'hffffffff);
        arithmetic(`ALU_SRA,32'h80000000,1,32'hc0000000);
        arithmetic(`ALU_SRA,32'h7fffffff,1,32'h3fffffff);
        arithmetic(`ALU_SLT,32'hffffffff,0,1);
        arithmetic(`ALU_SLT,0,32'hffffffff,0);
        arithmetic(`ALU_SLT,32'h80000000,32'h7fffffff,1);
        arithmetic(`ALU_SLT,7,7,0);
        arithmetic(`ALU_SLTU,32'hffffffff,0,0);
        arithmetic(`ALU_SLTU,0,32'hffffffff,1);
        arithmetic(`ALU_SLTU,7,7,0);
        arithmetic(`ALU_NOP,32'hffffffff,32'hffffffff,0);
        branch(`F3_BEQ,5,5,1); branch(`F3_BEQ,5,6,0);
        branch(`F3_BNE,5,5,0); branch(`F3_BNE,5,6,1);
        branch(`F3_BLT,32'hffffffff,0,1); branch(`F3_BLT,0,32'hffffffff,0);
        branch(`F3_BLT,5,5,0); branch(`F3_BLT,32'h80000000,32'hffffffff,1);
        branch(`F3_BGE,32'hffffffff,0,0); branch(`F3_BGE,0,32'hffffffff,1);
        branch(`F3_BGE,5,5,1); branch(`F3_BGE,32'h80000000,32'hffffffff,0);
        branch(`F3_BLTU,32'hffffffff,0,0); branch(`F3_BLTU,0,32'hffffffff,1);
        branch(`F3_BLTU,5,5,0);
        branch(`F3_BGEU,32'hffffffff,0,1); branch(`F3_BGEU,0,32'hffffffff,0);
        branch(`F3_BGEU,5,5,1);
        branch(3'b010,5,5,0); branch(3'b011,5,5,0);
        // brtaken_o now means conditional-branch direction. rv_core separately
        // recognizes JAL/JALR and masks the JALR target's low bit.
        a=32'h01000000; b=12; op=`ALU_ADD;
        opcode=`J_TYPE; #1; checks++;
        if(taken !== 0 || result !== 32'h0100000c) errors++;
        a=32'h01000100; b=13;
        opcode=`I_TYPE_JALR; #1; checks++;
        if(taken !== 0 || result !== 32'h0100010d) errors++;
        opcode=`I_TYPE; #1; checks++; if(taken !== 0) errors++;
        $display("ALU: %0d checks, %0d failures",checks,errors);
        if(errors != 0) $fatal(1,"ALU failures");
        $display("LH6 ALU CHECKS PASS");
        $finish;
    end
endmodule
