// Original C benchmark images: count valid instructions entering Writeback.
// The terminal main return retires; its younger flush bubbles lie outside this
// measurement window. Compare the full architectural trace and final 1 MiB RAM.
module competition_benchmark_tb #(
    parameter int GSHARE_INDEX_WIDTH = 8,
    parameter int GSHARE_HISTORY_WIDTH = GSHARE_INDEX_WIDTH,
    parameter int BTB_ENTRIES = 256
);
    timeunit 1ns;
    timeprecision 1ps;
    localparam int MEM_WORDS = 1048576/4;
    localparam int MAX_TRACE = 20000;
    logic clk = 0, reset = 1, busy;
    int mode = 3;
    int expected_retired, expected_branches, expected_taken;
    int expected_jal, expected_jalr, expected_loads, expected_stores;
    logic [31:0] expected_stop_pc;
    logic [127:0] expected_trace [0:MAX_TRACE-1];
    logic [31:0] expected_registers [0:31];
    logic [31:0] expected_memory [0:MEM_WORDS-1];
    string trace_path, registers_path, memory_path;
    rv_core #(.GSHARE_INDEX_WIDTH(GSHARE_INDEX_WIDTH),
              .GSHARE_HISTORY_WIDTH(GSHARE_HISTORY_WIDTH),
              .BTB_ENTRIES(BTB_ENTRIES)) dut (.clk(clk), .reset(reset), .busy(busy));
    always #5 clk = ~clk;

    logic selected_taken, expected_fetch_taken;
    logic raw_d = 0, raw_e = 0, effective_d = 0, effective_e = 0;
    logic hit_d = 0, hit_e = 0;
    logic [31:0] target_d = 0, target_e = 0;
    logic valid_mem = 0, valid_wb = 0, terminal_mem = 0, terminal_wb = 0;
    logic [31:0] instruction_e = 0, instruction_mem = 0, instruction_wb = 0;
    typedef enum logic [1:0] {INSTRUCTION, FILL, STALL, FLUSH} bubble_t;
    bubble_t bubble_d = FILL, bubble_e = FILL, bubble_mem = FILL, bubble_wb = FILL;
    int cycles = 0, retired = 0, stalls = 0, redirects = 0;
    int fill_bubbles = 0, stall_bubbles = 0, flush_bubbles = 0;
    int branches = 0, taken = 0, direction_misses = 0, effective_misses = 0;
    int conditional_recoveries = 0, false_taken = 0, false_not_taken = 0, btb_misses = 0;
    int jal_count = 0, jalr_count = 0, jal_recoveries = 0, jalr_recoveries = 0;
    int terminal_redirects = 0, loads = 0, stores = 0;
    logic terminal_ex;
    assign terminal_ex = dut.idex_valid && dut.idex_pc == expected_stop_pc &&
                         instruction_e == 32'h00008067 && dut.actual_next_pc == 0;
    always_comb begin
        case (mode)
            0: selected_taken = 0;
            1: selected_taken = dut.bimodal_predicted_taken;
            2: selected_taken = dut.gshare_predicted_taken;
            default: selected_taken = dut.tournament_predicted_taken;
        endcase
    end
    assign expected_fetch_taken = dut.f_insn[6:0] == 7'h63 && selected_taken && dut.btb_hit;

    initial begin
        if (!$value$plusargs("MODE=%d", mode) ||
            !$value$plusargs("TRACE=%s", trace_path) ||
            !$value$plusargs("REGISTERS=%s", registers_path) ||
            !$value$plusargs("MEMORY=%s", memory_path) ||
            !$value$plusargs("RETIRED=%d", expected_retired) ||
            !$value$plusargs("BRANCHES=%d", expected_branches) ||
            !$value$plusargs("TAKEN=%d", expected_taken) ||
            !$value$plusargs("JAL=%d", expected_jal) ||
            !$value$plusargs("JALR=%d", expected_jalr) ||
            !$value$plusargs("LOADS=%d", expected_loads) ||
            !$value$plusargs("STORES=%d", expected_stores) ||
            !$value$plusargs("STOP_PC=%h", expected_stop_pc))
            $fatal(1, "Missing competition benchmark arguments");
        if (mode < 0 || mode > 3 || expected_retired < 1 || expected_retired > MAX_TRACE)
            $fatal(1, "Invalid mode or reference instruction count");
        $readmemh(trace_path, expected_trace, 0, expected_retired-1);
        $readmemh(registers_path, expected_registers);
        $readmemh(memory_path, expected_memory);
        $display("CONFIG gshare_index_width=%0d gshare_entries=%0d ghr_bits=%0d bimodal_entries=%0d btb_entries=%0d chooser_entries=%0d memory_bytes=%0d",
                 $bits(dut.gshare_lookup_index), 2**$bits(dut.gshare_lookup_index),
                 $bits(dut.gshare_history), $size(dut.bimodal_predictor.counters),
                 $bits(dut.branch_target_buffer.valid), $size(dut.tournament_chooser.preference),
                 $bits(dut.memory1.ram.main_memory)/8);
        if (mode != 3) force dut.tournament_branch_predicted = expected_fetch_taken;
        repeat (2) @(negedge clk);
        #1 reset = 0;
    end

    always @(posedge clk) begin
        if (reset) begin
            valid_mem <= 0;
            valid_wb <= 0;
            terminal_mem <= 0;
            terminal_wb <= 0;
            instruction_e <= 0;
            instruction_mem <= 0;
            instruction_wb <= 0;
            bubble_d <= FILL;
            bubble_e <= FILL;
            bubble_mem <= FILL;
            bubble_wb <= FILL;
            raw_d <= 0;
            raw_e <= 0;
            effective_d <= 0;
            effective_e <= 0;
            hit_d <= 0;
            hit_e <= 0;
            target_d <= 0;
            target_e <= 0;
        end else begin
            valid_mem <= dut.idex_valid;
            valid_wb <= valid_mem;
            terminal_mem <= terminal_ex;
            terminal_wb <= terminal_mem;
            instruction_mem <= instruction_e;
            instruction_wb <= instruction_mem;
            bubble_mem <= bubble_e;
            bubble_wb <= bubble_mem;
            if (dut.flush) begin
                instruction_e <= 0;
                bubble_d <= FLUSH;
                bubble_e <= FLUSH;
                raw_d <= 0; raw_e <= 0;
                effective_d <= 0; effective_e <= 0;
                hit_d <= 0; hit_e <= 0;
                target_d <= 0; target_e <= 0;
            end else if (dut.stall) begin
                instruction_e <= 0;
                bubble_e <= STALL;
                raw_e <= 0;
                effective_e <= 0;
                hit_e <= 0;
                target_e <= 0;
            end else begin
                instruction_e <= dut.ifid_insn;
                bubble_d <= INSTRUCTION;
                bubble_e <= bubble_d;
                raw_d <= selected_taken; raw_e <= raw_d;
                effective_d <= dut.tournament_branch_predicted; effective_e <= effective_d;
                hit_d <= dut.btb_hit; hit_e <= hit_d;
                target_d <= dut.btb_target; target_e <= target_d;
            end
            if (dut.tournament_branch_predicted !== expected_fetch_taken ||
                dut.f_predicted_next_pc !== (expected_fetch_taken ? dut.btb_target : dut.pc+32'd4))
                $fatal(1, "Prediction mode did not steer Fetch correctly");
            if (dut.flush !== dut.recover)
                $fatal(1, "Flush/recovery signals disagree");
            cycles++;
            if (dut.stall) stalls++;
            if (dut.flush) redirects++;
            if (dut.idex_valid) begin
                if (dut.actual_next_pc == 0 && !terminal_ex)
                    $fatal(1, "Unexpected early return to zero at PC=%h", dut.idex_pc);
                if (dut.idex_opcode == 7'h03) loads++;
                if (dut.idex_opcode == 7'h23) stores++;
                if (dut.idex_opcode == 7'h63) begin
                    if (!dut.gshare_update_enable || dut.idex_predicted_next_pc !==
                        (effective_e ? target_e : dut.idex_pc+32'd4) ||
                        effective_e !== (raw_e && hit_e))
                        $fatal(1, "Conditional prediction metadata lost alignment");
                    if ((mode == 0 && raw_e !== 1'b0) ||
                        (mode == 1 && raw_e !== dut.idex_bimodal_taken) ||
                        (mode == 2 && raw_e !== dut.idex_gshare_taken))
                        $fatal(1, "Wrong component prediction saved");
                    branches++;
                    if (dut.gshare_actual_taken) taken++;
                    if (raw_e != dut.gshare_actual_taken) direction_misses++;
                    if (effective_e != dut.gshare_actual_taken) effective_misses++;
                    if (!hit_e) btb_misses++;
                    if (dut.recover) begin
                        conditional_recoveries++;
                        if (dut.gshare_actual_taken) false_not_taken++;
                        else false_taken++;
                    end
                end
                if (dut.idex_opcode == 7'h6f) begin
                    jal_count++;
                    if (dut.recover) jal_recoveries++;
                end
                if (dut.idex_opcode == 7'h67) begin
                    jalr_count++;
                    if (dut.recover) jalr_recoveries++;
                end
                if (terminal_ex && dut.recover) terminal_redirects++;
            end
            #1;
            if (dut.ifid_valid !== (bubble_d == INSTRUCTION) ||
                dut.idex_valid !== (bubble_e == INSTRUCTION) ||
                valid_wb !== (bubble_wb == INSTRUCTION))
                $fatal(1, "Instruction/bubble monitor lost alignment");
            if (valid_wb) begin
                if (retired >= expected_retired || dut.memwb_pc !== expected_trace[retired][127:96] ||
                    instruction_wb !== expected_trace[retired][95:64])
                    $fatal(1, "Retired trace mismatch at instruction %0d: PC=%h instruction=%h expected=%h",
                           retired, dut.memwb_pc, instruction_wb, expected_trace[retired]);
                if (expected_trace[retired][63:32] != 0) begin
                    if (!dut.memwb_regwren || 32'(dut.memwb_rd) !== expected_trace[retired][63:32] ||
                        dut.wb_data !== expected_trace[retired][31:0])
                        $fatal(1, "Writeback mismatch at instruction %0d PC=%h", retired, dut.memwb_pc);
                end else if (dut.memwb_regwren && dut.memwb_rd != 0)
                    $fatal(1, "Unexpected architectural register write");
                retired++;
            end else begin
                case (bubble_wb)
                    FILL: fill_bubbles++;
                    STALL: stall_bubbles++;
                    FLUSH: flush_bubbles++;
                    default: $fatal(1, "Invalid slot has no bubble reason");
                endcase
            end
            if (terminal_wb) begin
                if (!valid_wb || retired != expected_retired || branches != expected_branches ||
                    taken != expected_taken || jal_count != expected_jal || jalr_count != expected_jalr ||
                    loads != expected_loads || stores != expected_stores)
                    $fatal(1, "Final instruction/control/memory counts disagree with reference");
                for (int i = 0; i < 32; i++)
                    if (dut.register_file1.x[i] !== expected_registers[i])
                        $fatal(1, "Final register mismatch x%0d", i);
                for (int i = 0; i < MEM_WORDS; i++)
                    if (dut.memory1.ram.main_memory[i] !== expected_memory[i])
                        $fatal(1, "Final RAM mismatch at word %0d", i);
                if (dut.register_file1.x[10] !== 32'd1)
                    $fatal(1, "Program returned a failing result");
                if (conditional_recoveries != effective_misses ||
                    conditional_recoveries != false_taken+false_not_taken ||
                    redirects != conditional_recoveries+jal_recoveries+jalr_recoveries ||
                    terminal_redirects != 1)
                    $fatal(1, "Recovery accounting mismatch");
                if (cycles != retired+fill_bubbles+stall_bubbles+flush_bubbles || fill_bubbles != 3 ||
                    stall_bubbles != stalls || flush_bubbles != 2*(redirects-terminal_redirects))
                    $fatal(1, "Cycle accounting mismatch");
                $display("RESULT cycles=%0d retired_instructions=%0d stalls=%0d stall_bubble_cycles=%0d flush_cycles=%0d flush_bubble_cycles=%0d fill_bubble_cycles=%0d branches=%0d taken=%0d direction_misses=%0d conditional_recoveries=%0d jal=%0d jal_recoveries=%0d jalr=%0d jalr_recoveries=%0d terminal_return_redirects=%0d btb_misses=%0d false_taken_recoveries=%0d false_not_taken_recoveries=%0d loads=%0d stores=%0d a0=%0d",
                         cycles, retired, stalls, stall_bubbles, redirects, flush_bubbles, fill_bubbles,
                         branches, taken, direction_misses, conditional_recoveries, jal_count, jal_recoveries,
                         jalr_count, jalr_recoveries, terminal_redirects, btb_misses, false_taken, false_not_taken,
                         loads, stores, dut.register_file1.x[10]);
                $display("COMPETITION BENCHMARK PASS");
                $finish;
            end
            if (cycles > 1000000) $fatal(1, "Competition benchmark timeout");
        end
    end
endmodule
