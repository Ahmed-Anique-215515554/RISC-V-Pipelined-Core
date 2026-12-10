/*
 * Module: rv_core
 *
 * Description: Top level module that will contain sub-module instantiations.
 *
 * Inputs:
 * 1) clk
 * 2) reset signal
 */

`include "constants.svh"

module rv_core #(
  parameter int AWIDTH = 32,
  parameter int DWIDTH = 32,
  parameter int GSHARE_INDEX_WIDTH = 8,//8
  parameter int GSHARE_HISTORY_WIDTH = GSHARE_INDEX_WIDTH,
  parameter int BTB_ENTRIES = 256//256
)(
  input logic clk,
  input logic reset,
  output logic busy
);

    // ---------- FETCH STAGE ----------- //
    // Logic hole 1 (LH1) : In fetch, determining next PC on a jump/branch
    //               that will feed into jump_branch_i port in fetch module.
    //               No changes are necessary in fetch logic (fetch.sv)
    // fetch signals
`ifndef SYNTHESIS
    initial begin
        if (GSHARE_INDEX_WIDTH < 1 || GSHARE_INDEX_WIDTH > AWIDTH - 2)
            $fatal(1, "GSHARE_INDEX_WIDTH must fit the aligned PC index");
    end
`endif

    logic [AWIDTH-1:0] f_pc, pc;
    logic [DWIDTH-1:0] f_insn;
    logic pc_en;
    logic stall, flush;
    logic jump_branch, recover;
    logic [AWIDTH-1:0] actual_next_pc;
    logic idex_valid;
    logic hazard;
    logic [GSHARE_HISTORY_WIDTH-1:0] gshare_history;
    logic gshare_predicted_taken;
    logic bimodal_predicted_taken;
    logic tournament_predicted_taken;
    logic tournament_branch_predicted;
    logic btb_hit;
    logic [AWIDTH-1:0] btb_target;
    logic btb_update_enable;
    logic gshare_update_enable;
    logic gshare_actual_taken;
    logic [GSHARE_INDEX_WIDTH-1:0] gshare_lookup_index;
    logic [GSHARE_INDEX_WIDTH-1:0] ifid_prediction_index;
    logic [GSHARE_INDEX_WIDTH-1:0] idex_prediction_index;
    logic ifid_bimodal_taken, ifid_gshare_taken;
    logic idex_bimodal_taken, idex_gshare_taken;
    logic [AWIDTH-1:0] ifid_predicted_next_pc;
    logic [AWIDTH-1:0] idex_predicted_next_pc;
    logic [AWIDTH-1:0] f_predicted_next_pc;
    logic [DWIDTH-1:0] f_imm;
    logic [AWIDTH-1:0] f_branch_target;
    logic [AWIDTH-1:0] e_actual_next_pc;
    logic [4:0] d_rs1, d_rs2;
    logic [6:0] d_opcode;
    logic [4:0] idex_rd;
    logic       idex_regwren;
    logic [4:0] exmem_rd;
    logic       exmem_regwren;
    logic [4:0] memwb_rd;
    logic       memwb_regwren;
    logic [DWIDTH-1:0] e_res;
    logic [DWIDTH-1:0] r_rs1data, r_rs2data;

    logic idex_memren;
    logic [DWIDTH-1:0] wb_data;

    logic [AWIDTH-1:0] exmem_pc;
    logic [DWIDTH-1:0] exmem_res;
    logic [DWIDTH-1:0] exmem_imm;
    logic [1:0] exmem_wbsel;
    logic exmem_memren;


// Loads stall consumers that need the result in Execute. A store's rs2
// value is consumed in Memory and can arrive through the WM bypass;
// its rs1 address still has to be ready in Execute.
assign hazard = idex_memren && idex_regwren && (idex_rd != 5'd0) &&
                ((idex_rd == d_rs1) ||
                 ((idex_rd == d_rs2) && (d_opcode != `S_TYPE)));

    // stall and flush logic instantiation
    // For stage 1, you do not need to modify this
    stall_flush_logic stall_flush (
        .hazard_i(hazard),
        .br_jump_i(recover),
        .pc_en_o(pc_en),
        .stall_o(stall),
        .flush_o(flush)
    );

assign f_pc = pc;

    // Predict the instruction currently in Fetch, using its own PC and immediate.
    igen #(.DWIDTH(DWIDTH)) fetch_igen (
        .opcode_i(f_insn[6:0]),
        .insn_i(f_insn),
        .imm_o(f_imm)
    );
    assign f_branch_target = f_pc + f_imm;

    // ---------- DECODE STAGE ---------- //
    // IF/ID pipeline registers
logic [AWIDTH-1:0] ifid_pc;
logic [DWIDTH-1:0] ifid_insn;
logic ifid_valid;

always_ff @(posedge clk) begin
    if (reset) begin
        ifid_valid <= 1'b0;
        ifid_pc   <= '0;
        ifid_insn <= `NOP;
        ifid_predicted_next_pc <= '0;
        ifid_prediction_index <= '0;
        ifid_bimodal_taken <= 1'b0;
        ifid_gshare_taken <= 1'b0;
    end
    else if (flush) begin
        // Throw away instruction fetched on wrong path
        ifid_valid <= 1'b0;
        ifid_pc   <= '0;
        ifid_insn <= `NOP;
        ifid_predicted_next_pc <= '0;
        ifid_prediction_index <= '0;
        ifid_bimodal_taken <= 1'b0;
        ifid_gshare_taken <= 1'b0;
    end
    else if (!stall) begin
        // Normal pipeline advance
        ifid_valid <= 1'b1;
        ifid_pc   <= pc;
        ifid_insn <= f_insn;
        ifid_predicted_next_pc <= f_predicted_next_pc;
        ifid_prediction_index <= gshare_lookup_index;
        ifid_bimodal_taken <= bimodal_predicted_taken;
        ifid_gshare_taken <= gshare_predicted_taken;
    end
    // If stall == 1, keep the existing IF/ID values
end
    // decode signals
    logic [4:0] d_rd;

    logic [6:0] d_funct7;
    logic [2:0] d_funct3;
    logic [4:0] d_shamt;
    logic [DWIDTH-1:0] d_imm;
    logic [DWIDTH-1:0] d_insn;
    logic [AWIDTH-1:0] d_pc;

    assign d_insn = ifid_insn;
    assign d_pc   = ifid_pc;

    // Logic hole 2 (LH2): Please see decode.sv for details on LH2
    // decode instantiation
    decode #(
        .AWIDTH(32),
        .DWIDTH(32)
    ) decode1 (
        .clk(clk),
        .rst(reset),
        .insn_i(d_insn),
        .pc_i(d_pc),
        .pc_o(),
        .insn_o(),
        .opcode_o(d_opcode),
        .rd_o(d_rd),
        .rs1_o(d_rs1),
        .rs2_o(d_rs2),
        .funct7_o(d_funct7),
        .funct3_o(d_funct3),
        .shamt_o(d_shamt),
        .imm_o(d_imm)
    );

    // immediate generator signals
    logic [DWIDTH - 1:0] igen_imm;
    assign d_imm = igen_imm;
    assign d_shamt = igen_imm[4:0];

    // Logic hole 3 (LH3): Please see igen.sv for details on LH3
    // immediate generator instantiation
    igen #(
        .DWIDTH(32)
    ) igen1 (
        .opcode_i(d_opcode),
        .insn_i(d_insn),
        .imm_o(igen_imm)
    );

    // ---------- CONTROL --------------- //
    // Logic hole 4 (LH4): Please see control.sv for details on LH4
    // control signals
    wire c_pcsel;
    wire c_immsel;
    wire c_regwren;
    wire c_rs1sel;
    wire c_rs2sel;
    wire c_memren;
    wire c_memwren;
    wire [1:0] c_wbsel;
    wire [3:0] c_alusel;
    // control instantiation
    control #(
        .DWIDTH(32)
    ) control1 (
        .insn_i(d_insn),
        .opcode_i(d_opcode),
        .funct7_i(d_funct7),
        .funct3_i(d_funct3),
        .pcsel_o(c_pcsel),
        .immsel_o(c_immsel),
        .regwren_o(c_regwren),
        .rs1sel_o(c_rs1sel),
        .rs2sel_o(c_rs2sel),
        .memren_o(c_memren),
        .memwren_o(c_memwren),
        .wbsel_o(c_wbsel),
        .alusel_o(c_alusel)
    );

    // fetch instantiation
    fetch #(
    .AWIDTH(32),
    .DWIDTH(32),
    .BASEADDR(32'h01000000)
) fetch1 (
    .clk(clk),
    .rst(reset),
    .next_pc_i(recover ? actual_next_pc : f_predicted_next_pc),
    .predicted_target_i(btb_target),
    .pc_en_i(pc_en),
    .predicted_branch_i(tournament_branch_predicted),
    .pc_o(pc),
    .predicted_next_pc_o(f_predicted_next_pc),
    .insn_o()
);
	// ID/EX pipeline registers
	logic [AWIDTH-1:0] idex_pc;
	logic [DWIDTH-1:0] idex_imm;
	logic [DWIDTH-1:0] idex_rs1data, idex_rs2data;
    logic [4:0] idex_rs1, idex_rs2;
    logic [DWIDTH-1:0] d_rs1data, d_rs2data;

    // Capture a write occurring on this edge instead of stale register data.
    assign d_rs1data = (memwb_regwren && (memwb_rd != 0) &&
                           (memwb_rd == d_rs1)) ? wb_data : r_rs1data;
    assign d_rs2data = (memwb_regwren && (memwb_rd != 0) &&
                           (memwb_rd == d_rs2)) ? wb_data : r_rs2data;
	logic [6:0] idex_opcode;
	logic [6:0] idex_funct7;
	logic [2:0] idex_funct3;


	logic idex_rs1sel;
	logic idex_rs2sel;

	logic idex_memwren;
	logic [1:0] idex_wbsel;
	logic [3:0] idex_alusel;

    // gshare predictor: use the lower PC bits XORed with the global history to
    // index a 2-bit saturating counter table, while updating on resolved branches.
    gshare #(
        .INDEX_WIDTH(GSHARE_INDEX_WIDTH),
        .HISTORY_WIDTH(GSHARE_HISTORY_WIDTH)
    ) gshare_predictor (
        .clk(clk),
        .reset(reset),
        .pc_i(pc[GSHARE_INDEX_WIDTH+1:2]),
        .predict_taken_o(gshare_predicted_taken),
        .lookup_index_o(gshare_lookup_index),
        .update_enable_i(gshare_update_enable),
        .update_index_i(idex_prediction_index),
        .actual_taken_i(gshare_actual_taken),
        .history_o(gshare_history)
    );

    // Bimodal direction predictor.
    bimodal #(
        .AWIDTH(AWIDTH),
        .ENTRIES(256)//256
    ) bimodal_predictor (
        .clk(clk),
        .rst(reset),
        .lookup_pc_i(pc),
        .predict_taken_o(bimodal_predicted_taken),
        .update_en_i(gshare_update_enable),
        .update_pc_i(idex_pc),
        .actual_taken_i(gshare_actual_taken)
    );

    // Direct-mapped Branch Target Buffer.
    assign btb_update_enable =
        gshare_update_enable && gshare_actual_taken;

    btb #(
        .AWIDTH(AWIDTH),
        .ENTRIES(BTB_ENTRIES)
    ) branch_target_buffer (
        .clk(clk),
        .rst(reset),
        .lookup_pc_i(pc),
        .hit_o(btb_hit),
        .target_o(btb_target),
        .update_en_i(btb_update_enable),
        .update_pc_i(idex_pc),
        .update_target_i(e_res)
    );

    // Tournament chooser selects Bimodal or Gshare direction.
    predictor #(
        .AWIDTH(AWIDTH)
    ) tournament_chooser (
        .clk(clk),
        .rst(reset),
        .lookup_pc_i(pc),
        .bimodal_taken_i(bimodal_predicted_taken),
        .gshare_taken_i(gshare_predicted_taken),
        .predicted_taken_o(tournament_predicted_taken),
        .update_valid_i(gshare_update_enable),
        .update_pc_i(idex_pc),
        .update_bimodal_taken_i(idex_bimodal_taken),
        .update_gshare_taken_i(idex_gshare_taken),
        .actual_taken_i(gshare_actual_taken)
    );

	always_ff @(posedge clk) begin
    if (reset || stall || flush) begin
        idex_valid   <= 1'b0;
        idex_pc      <= '0;
        idex_predicted_next_pc <= '0;
        idex_prediction_index <= '0;
        idex_bimodal_taken <= 1'b0;
        idex_gshare_taken <= 1'b0;
        idex_imm     <= '0;
        idex_rs1 <= '0;
        idex_rs2 <= '0;
        idex_rs1data <= '0;
        idex_rs2data <= '0;
        idex_opcode  <= '0;
        idex_funct7  <= '0;
        idex_funct3  <= '0;
        idex_rd      <= '0;

        idex_rs1sel  <= 1'b0;
        idex_rs2sel  <= 1'b0;
        idex_regwren <= 1'b0;
        idex_memren  <= 1'b0;
        idex_memwren <= 1'b0;
        idex_wbsel   <= '0;
        idex_alusel  <= `ALU_NOP;
    end
    else begin
        idex_valid   <= ifid_valid;
        idex_pc      <= d_pc;
        idex_predicted_next_pc <= ifid_predicted_next_pc;
        idex_prediction_index <= ifid_prediction_index;
        idex_bimodal_taken <= ifid_bimodal_taken;
        idex_gshare_taken <= ifid_gshare_taken;
        idex_imm     <= d_imm;
        idex_rs1 <= d_rs1;
        idex_rs2 <= d_rs2;
        idex_rs1data <= d_rs1data;
        idex_rs2data <= d_rs2data;
        idex_opcode  <= d_opcode;
        idex_funct7  <= d_funct7;
        idex_funct3  <= d_funct3;
        idex_rd      <= d_rd;

        idex_rs1sel  <= c_rs1sel;
        idex_rs2sel  <= c_rs2sel;
        idex_regwren <= c_regwren;
        idex_memren  <= c_memren;
        idex_memwren <= c_memwren;
        idex_wbsel   <= c_wbsel;
        idex_alusel  <= c_alusel;
    end
end
    // ---------- EXECUTE STAGE --------- //
    // execute signals
    logic [DWIDTH - 1:0] alu_A, alu_B, mux_B;
    logic e_brtaken;
    assign gshare_update_enable =
        idex_valid && (idex_opcode == `B_TYPE) && !reset;

    assign gshare_actual_taken = e_brtaken;

    assign tournament_branch_predicted =
        (f_insn[6:0] == `B_TYPE) &&
        tournament_predicted_taken &&
        btb_hit;
    // Determine whether the resolved instruction actually changes control flow.
    assign jump_branch =
        (idex_opcode == `J_TYPE) ||
        (idex_opcode == `I_TYPE_JALR) ||
        ((idex_opcode == `B_TYPE) && e_brtaken);

    // JALR requires bit zero of its resolved target to be cleared.
    logic [AWIDTH-1:0] resolved_target;
    assign resolved_target = (idex_opcode == `I_TYPE_JALR) ?
                             {e_res[AWIDTH-1:1], 1'b0} : e_res;

    // Compare the prediction made in Fetch against the result resolved in EX.
    assign actual_next_pc = jump_branch ? resolved_target : idex_pc + 32'd4;
    assign recover = idex_valid &&
                     (idex_predicted_next_pc != actual_next_pc);

    // Logic hole 5 (LH5): Complete the logic to determine the inputs to the ALU
//                         alu_A, mux_B, alu_B

    logic [DWIDTH-1:0] forwarded_rs1, forwarded_rs2;
    logic [DWIDTH-1:0] exmem_forward_data;

    // Reuse the writeback selection for ALU, LUI, and jump-link values.
    // Loads are excluded from EX/MEM forwarding: their result is not ready.
    writeback #(.DWIDTH(DWIDTH), .AWIDTH(AWIDTH)) forward_value (
        .pc_i(exmem_pc),
        .alu_res_i(exmem_res),
        .memory_data_i({DWIDTH{1'b0}}),
        .wbsel_i(exmem_wbsel),
        .imm_i(exmem_imm),
        .writeback_data_o(exmem_forward_data)
    );

    always_comb begin
        forwarded_rs1 = idex_rs1data;
        forwarded_rs2 = idex_rs2data;
        // The nearer producer wins when both stages name the same register.
        if (exmem_regwren && (exmem_rd != 0) && (exmem_rd == idex_rs1)) begin
            if (!exmem_memren) forwarded_rs1 = exmem_forward_data;
        end
        else if (memwb_regwren && (memwb_rd != 0) && (memwb_rd == idex_rs1))
            forwarded_rs1 = wb_data;
        if (exmem_regwren && (exmem_rd != 0) && (exmem_rd == idex_rs2)) begin
            if (!exmem_memren) forwarded_rs2 = exmem_forward_data;
        end
        else if (memwb_regwren && (memwb_rd != 0) && (memwb_rd == idex_rs2))
            forwarded_rs2 = wb_data;
    end

assign alu_A = idex_rs1sel ? idex_pc : forwarded_rs1;
assign mux_B = forwarded_rs2;
assign alu_B = idex_rs2sel ? idex_imm : mux_B;

    // Logic hole 6 (LH6): Please see execute.sv for details on LH6
    // Execute instantiation
    alu #(
      .DWIDTH(DWIDTH),
      .AWIDTH(AWIDTH)
    ) e_alu1 (
    .pc_i(idex_pc),
    .rs1_i(alu_A),
    .rs2_i(alu_B),
    .br_rs1_i(forwarded_rs1),
    .br_rs2_i(forwarded_rs2),
    .funct3_i(idex_funct3),
    .funct7_i(idex_funct7),
    .opcode_i(idex_opcode),
    .imm_i(idex_imm),
    .alusel_i(idex_alusel),
    .res_o(e_res),
    .brtaken_o(e_brtaken)
);
	// EX/MEM pipeline registers
    logic [DWIDTH-1:0] exmem_rs2data;
    logic [4:0] exmem_rs2;
    logic [2:0] exmem_funct3;
    logic exmem_memwren;

	always_ff @(posedge clk) begin
	    if (reset) begin
        exmem_pc      <= '0;
        exmem_imm     <= '0;
		exmem_res     <= '0;
		exmem_rs2data <= '0;
        exmem_rs2     <= '0;
		exmem_funct3  <= '0;
		exmem_rd      <= '0;

		exmem_regwren <= 1'b0;
		exmem_memren  <= 1'b0;
		exmem_memwren <= 1'b0;
		exmem_wbsel   <= '0;
	    end
	    else begin
		exmem_res     <= e_res;
		exmem_rs2data <= forwarded_rs2;
        exmem_rs2     <= idex_rs2;
		exmem_pc      <= idex_pc;
		exmem_imm     <= idex_imm;
		exmem_funct3  <= idex_funct3;
		exmem_rd      <= idex_rd;

		exmem_regwren <= idex_regwren;
		exmem_memren  <= idex_memren;
		exmem_memwren <= idex_memwren;
		exmem_wbsel   <= idex_wbsel;
	    end
	end
    // ---------- MEMORY STAGE ---------- //
    logic insn_en;
    logic [DWIDTH-1:0] m_data_o;
    logic [DWIDTH-1:0] mem_data;

    // Read instruction from memory only if no reset.
    assign insn_en = 1'b1;
    // A load immediately before a store can deliver its data here without
    // a stall. Keep the saved value when Writeback is not the store's source.
    assign mem_data = (exmem_memwren && memwb_regwren &&
                       (memwb_rd != 5'd0) && (memwb_rd == exmem_rs2)) ?
                      wb_data : exmem_rs2data;

    // Memory instantiation
    memory #(
        .AWIDTH(32),
        .DWIDTH(32),
        .OWIDTH(2),
        .BASE_ADDR(32'h01000000)
        ) memory1 (
        .clk(clk),
        .rst(reset),
        .pc_i(pc),
        .addr_i(exmem_res),
        .data_i(mem_data),
        .funct3_i(exmem_funct3),
        .memren_i(exmem_memren),
        .memwren_i(exmem_memwren),
        .insnen_i(insn_en),
        .insn_o(f_insn),
        .data_o(m_data_o)
    );
	// MEM/WB pipeline registers
	logic [DWIDTH-1:0] memwb_res;
	logic [DWIDTH-1:0] memwb_data;
	logic [DWIDTH-1:0] memwb_imm;
	logic [AWIDTH-1:0] memwb_pc;



	logic [1:0] memwb_wbsel;

always_ff @(posedge clk) begin
    if (reset) begin
        memwb_res     <= '0;
        memwb_data    <= '0;
        memwb_imm     <= '0;
        memwb_pc      <= '0;
        memwb_rd      <= '0;

        memwb_regwren <= 1'b0;
        memwb_wbsel   <= '0;
    end
    else begin
        memwb_res     <= exmem_res;
        memwb_data    <= m_data_o;
        memwb_imm <= exmem_imm;
        memwb_pc  <= exmem_pc;
        memwb_rd      <= exmem_rd;

        memwb_regwren <= exmem_regwren;
        memwb_wbsel   <= exmem_wbsel;
    end
end
    // ---------- WRITEBACK STAGE ------- //
    // Logic hole 7 (LH7): Please see writeback.sv for details on LH7
    // write back signals
    // write back instantiation
    writeback #(
      .DWIDTH(DWIDTH),
      .AWIDTH(AWIDTH)
    ) wb_wb1 (
      .pc_i(memwb_pc),
      .alu_res_i(memwb_res),
      .memory_data_i(memwb_data),
      .wbsel_i(memwb_wbsel),
      .imm_i(memwb_imm),
      .writeback_data_o(wb_data)
    );

    // ---------- REGISTER FILE ------- //
    // register file signals

    // Register file instantiation
    register_file #(
    .DWIDTH(DWIDTH)
    ) register_file1 (
    .clk(clk),
    .rst(reset),
    .rs1_i(d_rs1),
    .rs2_i(d_rs2),
    .rd_i(memwb_rd),
    .datawb_i(wb_data),
    .regwren_i(memwb_regwren),
    .rs1data_o(r_rs1data),
    .rs2data_o(r_rs2data)
);

    // This is to get yosys to synthesize the design
    assign busy = (c_regwren || c_memren || c_memwren);

endmodule : rv_core
