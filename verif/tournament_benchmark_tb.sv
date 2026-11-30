// Compare direction predictors with the same pipeline and BTB.
// Mode selection affects simulation only; all predictors still train normally.
module tournament_benchmark_tb #(
    parameter int GSHARE_INDEX_WIDTH = 8,
    parameter int GSHARE_HISTORY_WIDTH = GSHARE_INDEX_WIDTH,
    parameter int BTB_ENTRIES = 256
);
    timeunit 1ns;
    timeprecision 1ps;
    logic clk = 0, reset = 1, busy;
    logic ecall_ex = 0, ecall_mem = 0, ecall_wb = 0;
    logic raw_taken_d = 0, raw_taken_e = 0;
    logic effective_taken_d = 0, effective_taken_e = 0;
    logic btb_hit_d = 0, btb_hit_e = 0;
    logic btb_entry_valid_d = 0, btb_entry_valid_e = 0;
    logic [31:0] target_d = 0, target_e = 0;
    logic selected_taken, expected_fetch_taken;
    // Count real instructions entering Writeback, including program NOPs and
    // the terminal ECALL. Pipeline bubbles and flushed instructions do not count.
    typedef enum logic [1:0] {INSTRUCTION, FILL, STALL, FLUSH} bubble_kind_t;
    bubble_kind_t bubble_d = FILL, bubble_e = FILL, bubble_mem = FILL, bubble_wb = FILL;
    logic valid_mem = 0, valid_wb = 0;
    int retired_instructions = 0;
    int fill_bubble_cycles = 0, stall_bubble_cycles = 0, flush_bubble_cycles = 0;
    logic [31:0] expected [0:31];
    string expected_path;
    int mode = 3; // 0: static NT, 1: bimodal, 2: gshare, 3: tournament
    int cycles = 0, stalls = 0, redirects = 0;
    int branches = 0, taken = 0, direction_misses = 0, recoveries = 0;
    int effective_misses = 0, btb_misses = 0;
    int btb_empty_misses = 0, btb_conflict_misses = 0, btb_replacements = 0;
    int direction_not_taken_recoveries = 0, target_miss_recoveries = 0;
    int target_empty_recoveries = 0, target_conflict_recoveries = 0;
    int false_taken_recoveries = 0, false_not_taken_recoveries = 0;
    int pattern_branches = 0, pattern_misses = 0, pattern_recoveries = 0;
    int pattern_false_taken_recoveries = 0, pattern_false_not_taken_recoveries = 0;
    int expected_branches, expected_taken, expected_pattern_branches, expected_retired;
    logic [31:0] pattern_first_pc = 32'h01000018, pattern_last_pc = 32'h01000018;
    int unsigned pattern_pc_stride = 16;
    rv_core #(.GSHARE_INDEX_WIDTH(GSHARE_INDEX_WIDTH),
              .GSHARE_HISTORY_WIDTH(GSHARE_HISTORY_WIDTH),
              .BTB_ENTRIES(BTB_ENTRIES)) dut (
        .clk(clk), .reset(reset), .busy(busy));
    // Independent direct-mapped reference: store the complete aligned PC,
    // rather than reproducing the implementation's separate tag slices.
    logic [BTB_ENTRIES-1:0] target_model_valid = '0;
    logic [31:0] target_model_pc [0:BTB_ENTRIES-1];
    logic [31:0] target_model_target [0:BTB_ENTRIES-1];
    int unsigned target_model_fetch_index, target_model_update_index;
    logic target_model_hit;
    assign target_model_fetch_index = (dut.pc / 4) % BTB_ENTRIES;
    assign target_model_update_index = (dut.idex_pc / 4) % BTB_ENTRIES;
    assign target_model_hit = target_model_valid[target_model_fetch_index] &&
                             target_model_pc[target_model_fetch_index] == (dut.pc & 32'hfffffffc);
    always #5 clk = ~clk;

    always_comb begin
        case (mode)
            0: selected_taken = 1'b0;
            1: selected_taken = dut.bimodal_predicted_taken;
            2: selected_taken = dut.gshare_predicted_taken;
            default: selected_taken = dut.tournament_predicted_taken;
        endcase
    end
    assign expected_fetch_taken = (dut.f_insn[6:0] == 7'h63) &&
                                  selected_taken && dut.btb_hit;

    initial begin
        if (!$value$plusargs("EXPECTED=%s", expected_path) ||
            !$value$plusargs("MODE=%d", mode) ||
            !$value$plusargs("BRANCHES=%d", expected_branches) ||
            !$value$plusargs("TAKEN=%d", expected_taken) ||
            !$value$plusargs("PATTERN_BRANCHES=%d", expected_pattern_branches) ||
            !$value$plusargs("RETIRED=%d", expected_retired))
            $fatal(1, "Missing benchmark arguments");
        if (mode < 0 || mode > 3) $fatal(1, "Unknown prediction mode");
        // Defaults preserve the original single pattern branch. Unrolled stress
        // programs supply an inclusive range and stride for their pattern sites.
        void'($value$plusargs("PATTERN_FIRST=%h", pattern_first_pc));
        void'($value$plusargs("PATTERN_LAST=%h", pattern_last_pc));
        void'($value$plusargs("PATTERN_STRIDE=%d", pattern_pc_stride));
        if (pattern_pc_stride == 0 || pattern_first_pc > pattern_last_pc)
            $fatal(1, "Invalid pattern-branch PC range");
        $readmemh(expected_path, expected);
        $display("CONFIG gshare_index_width=%0d gshare_entries=%0d ghr_bits=%0d bimodal_entries=%0d btb_entries=%0d chooser_entries=%0d gshare_state_bits=%0d btb_tag_bits=%0d btb_state_bits=%0d",
                 $bits(dut.gshare_lookup_index), 2**$bits(dut.gshare_lookup_index),
                 $bits(dut.gshare_history), $size(dut.bimodal_predictor.counters),
                 $bits(dut.branch_target_buffer.valid), $size(dut.tournament_chooser.preference),
                 $bits(dut.gshare_predictor.pht_table.counters) + $bits(dut.gshare_history),
                 $bits(dut.branch_target_buffer.tags[0]),
                 $bits(dut.branch_target_buffer.valid) + $bits(dut.branch_target_buffer.tags) +
                 $bits(dut.branch_target_buffer.targets));
        // Keep the native tournament connection untouched in mode 3.
        // Other modes select a different direction but retain BTB-hit gating.
        if (mode != 3)
            force dut.tournament_branch_predicted = expected_fetch_taken;
        repeat (2) @(negedge clk);
        #1 reset = 0;
    end

    always @(posedge clk) begin
        if (reset) begin
            ecall_ex <= 0;
            ecall_mem <= 0;
            ecall_wb <= 0;
            raw_taken_d <= 0;
            raw_taken_e <= 0;
            effective_taken_d <= 0;
            effective_taken_e <= 0;
            btb_hit_d <= 0;
            btb_hit_e <= 0;
            btb_entry_valid_d <= 0;
            btb_entry_valid_e <= 0;
            target_model_valid <= '0;
            for (int i = 0; i < BTB_ENTRIES; i++) begin
                target_model_pc[i] <= '0;
                target_model_target[i] <= '0;
            end
            target_d <= 0;
            target_e <= 0;
            valid_mem <= 0;
            valid_wb <= 0;
            bubble_d <= FILL;
            bubble_e <= FILL;
            bubble_mem <= FILL;
            bubble_wb <= FILL;
        end else begin
            if (dut.btb_hit !== target_model_hit || dut.btb_target !==
                (target_model_hit ? target_model_target[target_model_fetch_index] : 32'd0))
                $fatal(1, "BTB lookup disagrees with the replacement-policy reference");
            if (dut.btb_update_enable !== (dut.gshare_update_enable && dut.gshare_actual_taken))
                $fatal(1, "Unexpected BTB training enable");
            if (dut.btb_update_enable) begin
                if (target_model_valid[target_model_update_index] &&
                    target_model_pc[target_model_update_index] != (dut.idex_pc & 32'hfffffffc))
                    btb_replacements++;
                target_model_valid[target_model_update_index] <= 1'b1;
                target_model_pc[target_model_update_index] <= dut.idex_pc & 32'hfffffffc;
                target_model_target[target_model_update_index] <= dut.idex_pc + dut.idex_imm;
            end
            // Memory and Writeback always advance. Decode holds on a stall;
            // Execute receives a stall bubble. Recovery clears Decode and Execute.
            valid_mem <= dut.idex_valid;
            valid_wb <= valid_mem;
            bubble_mem <= bubble_e;
            bubble_wb <= bubble_mem;
            // Check the override continuously, including after predictor updates.
            if (dut.tournament_branch_predicted !== expected_fetch_taken ||
                dut.f_predicted_next_pc !==
                (expected_fetch_taken ? dut.btb_target : dut.pc + 32'd4))
                $fatal(1, "Prediction mode did not steer Fetch correctly");
            // Shadow lookup metadata with the same holds and bubbles as the core.
            if (dut.flush) begin
                bubble_d <= FLUSH;
                bubble_e <= FLUSH;
                raw_taken_d <= 0;
                raw_taken_e <= 0;
                effective_taken_d <= 0;
                effective_taken_e <= 0;
                btb_hit_d <= 0;
                btb_hit_e <= 0;
                btb_entry_valid_d <= 0;
                btb_entry_valid_e <= 0;
                target_d <= 0;
                target_e <= 0;
            end else if (dut.stall) begin
                bubble_e <= STALL;
                raw_taken_e <= 0;
                effective_taken_e <= 0;
                btb_hit_e <= 0;
                btb_entry_valid_e <= 0;
                target_e <= 0;
            end else begin
                bubble_d <= INSTRUCTION;
                bubble_e <= bubble_d;
                raw_taken_d <= selected_taken;
                raw_taken_e <= raw_taken_d;
                effective_taken_d <= dut.tournament_branch_predicted;
                effective_taken_e <= effective_taken_d;
                btb_hit_d <= dut.btb_hit;
                btb_hit_e <= btb_hit_d;
                btb_entry_valid_d <= target_model_valid[target_model_fetch_index];
                btb_entry_valid_e <= btb_entry_valid_d;
                target_d <= dut.btb_target;
                target_e <= target_d;
            end
            ecall_ex <= !dut.stall && !dut.flush && dut.ifid_valid &&
                        (dut.ifid_insn == 32'h73);
            ecall_mem <= ecall_ex;
            ecall_wb <= ecall_mem;
            cycles++;
            if (dut.stall) stalls++;
            if (dut.flush) redirects++;
            if (dut.gshare_update_enable) begin
                if (dut.idex_predicted_next_pc !==
                    (effective_taken_e ? target_e : dut.idex_pc + 32'd4) ||
                    effective_taken_e !== (raw_taken_e && btb_hit_e))
                    $fatal(1, "Prediction monitor lost pipeline alignment");
                if ((mode == 0 && raw_taken_e !== 1'b0) ||
                    (mode == 1 && raw_taken_e !== dut.idex_bimodal_taken) ||
                    (mode == 2 && raw_taken_e !== dut.idex_gshare_taken))
                    $fatal(1, "Wrong component prediction was saved");
                // These fixed-PC branches have immutable targets. A BTB hit
                // must therefore contain this branch's actual target address.
                if (btb_hit_e && target_e !== dut.idex_pc + dut.idex_imm)
                    $fatal(1, "Unexpected BTB target");
                branches++;
                if (dut.gshare_actual_taken) taken++;
                if (raw_taken_e != dut.gshare_actual_taken) direction_misses++;
                if (effective_taken_e != dut.gshare_actual_taken) effective_misses++;
                if (!btb_hit_e) begin
                    btb_misses++;
                    if (btb_entry_valid_e) btb_conflict_misses++;
                    else btb_empty_misses++;
                end
                if (dut.recover) begin
                    recoveries++;
                    if (dut.gshare_actual_taken) begin
                        false_not_taken_recoveries++;
                        if (!raw_taken_e) direction_not_taken_recoveries++;
                        else if (!btb_hit_e) begin
                            target_miss_recoveries++;
                            if (btb_entry_valid_e) target_conflict_recoveries++;
                            else target_empty_recoveries++;
                        end else $fatal(1, "Unexpected taken-branch recovery with correct direction and target");
                    end
                    else false_taken_recoveries++;
                end
                if (dut.idex_pc >= pattern_first_pc && dut.idex_pc <= pattern_last_pc &&
                    (dut.idex_pc - pattern_first_pc) % pattern_pc_stride == 0) begin
                    pattern_branches++;
                    if (raw_taken_e != dut.gshare_actual_taken) pattern_misses++;
                    if (dut.recover) begin
                        pattern_recoveries++;
                        if (dut.gshare_actual_taken) pattern_false_not_taken_recoveries++;
                        else pattern_false_taken_recoveries++;
                    end
                end
            end
            #1;
            if (dut.ifid_valid !== (bubble_d == INSTRUCTION) ||
                dut.idex_valid !== (bubble_e == INSTRUCTION) ||
                valid_wb !== (bubble_wb == INSTRUCTION))
                $fatal(1, "Performance monitor lost instruction/bubble alignment");
            if (valid_wb) retired_instructions++;
            else begin
                case (bubble_wb)
                    FILL: fill_bubble_cycles++;
                    STALL: stall_bubble_cycles++;
                    FLUSH: flush_bubble_cycles++;
                    default: $fatal(1, "Invalid Writeback slot has no bubble reason");
                endcase
            end
            if (ecall_wb) begin
                if (!valid_wb || retired_instructions != expected_retired)
                    $fatal(1, "Retired instruction count expected=%0d actual=%0d",
                           expected_retired, retired_instructions);
                for (int i = 0; i < 32; i++) begin
                    if (dut.register_file1.x[i] !== expected[i])
                        $fatal(1, "x%0d expected=%h actual=%h", i,
                               expected[i], dut.register_file1.x[i]);
                end
                if (branches != expected_branches || taken != expected_taken ||
                    pattern_branches != expected_pattern_branches)
                    $fatal(1, "Unexpected branch execution counts");
                if (recoveries != effective_misses || redirects != recoveries)
                    $fatal(1, "Effective-direction/recovery accounting disagrees");
                if (recoveries != false_taken_recoveries + false_not_taken_recoveries ||
                    pattern_recoveries != pattern_false_taken_recoveries +
                                          pattern_false_not_taken_recoveries)
                    $fatal(1, "Recovery-cause accounting disagrees");
                if (btb_misses != btb_empty_misses + btb_conflict_misses ||
                    target_miss_recoveries != target_empty_recoveries + target_conflict_recoveries ||
                    false_not_taken_recoveries != direction_not_taken_recoveries + target_miss_recoveries)
                    $fatal(1, "Direction/BTB recovery attribution disagrees");
                // These programs have only NOPs after their final ECALL, so no
                // younger stall/recovery can extend beyond the measurement window.
                if (cycles != retired_instructions + fill_bubble_cycles +
                              stall_bubble_cycles + flush_bubble_cycles ||
                    fill_bubble_cycles != 3 || stall_bubble_cycles != stalls ||
                    flush_bubble_cycles != 2 * redirects)
                    $fatal(1, "Cycle accounting mismatch: cycles=%0d retired=%0d fill=%0d stall=%0d flush=%0d",
                           cycles, retired_instructions, fill_bubble_cycles,
                           stall_bubble_cycles, flush_bubble_cycles);
                $display("RESULT cycles=%0d retired_instructions=%0d stalls=%0d stall_bubble_cycles=%0d flush_cycles=%0d flush_bubble_cycles=%0d fill_bubble_cycles=%0d redirects=%0d branches=%0d taken=%0d direction_misses=%0d recoveries=%0d effective_misses=%0d btb_misses=%0d pattern_branches=%0d pattern_misses=%0d pattern_recoveries=%0d false_taken_recoveries=%0d false_not_taken_recoveries=%0d pattern_false_taken_recoveries=%0d pattern_false_not_taken_recoveries=%0d btb_empty_misses=%0d btb_conflict_misses=%0d btb_replacements=%0d direction_not_taken_recoveries=%0d target_miss_recoveries=%0d target_empty_recoveries=%0d target_conflict_recoveries=%0d",
                         cycles, retired_instructions, stalls, stall_bubble_cycles,
                         redirects, flush_bubble_cycles, fill_bubble_cycles,
                         redirects, branches, taken, direction_misses,
                         recoveries, effective_misses, btb_misses, pattern_branches,
                         pattern_misses, pattern_recoveries, false_taken_recoveries,
                         false_not_taken_recoveries, pattern_false_taken_recoveries,
                         pattern_false_not_taken_recoveries, btb_empty_misses, btb_conflict_misses,
                         btb_replacements, direction_not_taken_recoveries, target_miss_recoveries,
                         target_empty_recoveries, target_conflict_recoveries);
                $display("TOURNAMENT BENCHMARK PASS");
                $finish;
            end
            if (cycles >= 100000)
                $fatal(1, "Benchmark timeout pc=%h", dut.pc);
        end
    end
endmodule
