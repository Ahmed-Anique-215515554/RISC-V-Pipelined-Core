/*
 * Module: control
 *
 * Description: Control unit for RISC-V RV32 core.
 */

`include "constants.svh"

module control #(
    parameter int DWIDTH = 32
)(
    // inputs
    input logic [DWIDTH-1:0] insn_i,
    input logic [6:0]        opcode_i,
    input logic [6:0]        funct7_i,
    input logic [2:0]        funct3_i,

    // outputs
    output logic       pcsel_o,
    output logic       immsel_o,
    output logic       regwren_o,
    output logic       rs1sel_o,
    output logic       rs2sel_o,
    output logic       memren_o,
    output logic       memwren_o,
    output logic [1:0] wbsel_o,
    output logic [3:0] alusel_o
);

    // Memory controls
    assign memren_o  = (opcode_i == `I_TYPE_L);
    assign memwren_o = (opcode_i == `S_TYPE);

    // Immediate select
    // R-type uses rs2; all other supported instructions use an immediate
    assign immsel_o = (opcode_i != `R_TYPE);

    // Jump instructions
    logic is_jump;
    assign is_jump = (opcode_i == `J_TYPE) ||
                     (opcode_i == `I_TYPE_JALR);

    // Register write enable
    assign regwren_o = (opcode_i == `R_TYPE)      ||
                       (opcode_i == `I_TYPE)      ||
                       (opcode_i == `I_TYPE_L)    ||
                       (opcode_i == `I_TYPE_JALR) ||
                       (opcode_i == `J_TYPE)      ||
                       (opcode_i == `U_TYPE_LUI)  ||
                       (opcode_i == `U_TYPE_AUIPC);

    // PC select
    assign pcsel_o = is_jump;

    // First ALU operand select
    // AUIPC uses PC as its first operand
    assign rs1sel_o = (opcode_i == `U_TYPE_AUIPC);

    // Second ALU operand select
    // R-type uses rs2; other instructions use immediate
    assign rs2sel_o = immsel_o;


    // ALU and writeback control
    always_comb begin

        case (opcode_i)

            // ---------------------------------------------------------
            // R-type and I-type ALU instructions
            // ---------------------------------------------------------
            `R_TYPE, `I_TYPE: begin

                wbsel_o = `WB_ALU;

                case (funct3_i)

                    `F3_ADD_SUB: begin
                        if ((opcode_i == `R_TYPE) && funct7_i[5])
                            alusel_o = `ALU_SUB;
                        else
                            alusel_o = `ALU_ADD;
                    end

                    `F3_SLL:
                        alusel_o = `ALU_SLL;

                    `F3_SLT:
                        alusel_o = `ALU_SLT;

                    `F3_SLTU:
                        alusel_o = `ALU_SLTU;

                    `F3_XOR:
                        alusel_o = `ALU_XOR;

                    `F3_SR: begin
                        if (funct7_i[5])
                            alusel_o = `ALU_SRA;
                        else
                            alusel_o = `ALU_SRL;
                    end

                    `F3_OR:
                        alusel_o = `ALU_OR;

                    `F3_AND:
                        alusel_o = `ALU_AND;

                    default:
                        alusel_o = `ALU_NOP;

                endcase
            end


            // ---------------------------------------------------------
            // Load
            // ---------------------------------------------------------
            `I_TYPE_L: begin
                wbsel_o  = `WB_MEM;
                alusel_o = `ALU_ADD;
            end


            // ---------------------------------------------------------
            // Store
            // ---------------------------------------------------------
            `S_TYPE: begin
                wbsel_o  = `WB_ALU;
                alusel_o = `ALU_ADD;
            end


            // ---------------------------------------------------------
            // Branch
            // ---------------------------------------------------------
            `B_TYPE: begin
                wbsel_o  = `WB_ALU;
                alusel_o = `ALU_NOP;
            end


            // ---------------------------------------------------------
            // JAL / JALR
            // ---------------------------------------------------------
            `J_TYPE, `I_TYPE_JALR: begin
                wbsel_o  = `WB_PC4;
                alusel_o = `ALU_ADD;
            end


            // ---------------------------------------------------------
            // LUI
            // ---------------------------------------------------------
            `U_TYPE_LUI: begin
                wbsel_o  = `WB_ALU;
                alusel_o = `ALU_COPY_B;
            end


            // ---------------------------------------------------------
            // AUIPC
            // ---------------------------------------------------------
            `U_TYPE_AUIPC: begin
                wbsel_o  = `WB_ALU;
                alusel_o = `ALU_ADD;
            end


            // ---------------------------------------------------------
            // Default
            // ---------------------------------------------------------
            default: begin
                wbsel_o  = `WB_ALU;
                alusel_o = `ALU_NOP;
            end

        endcase

    end

endmodule : control
