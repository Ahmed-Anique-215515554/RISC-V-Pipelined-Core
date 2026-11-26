// Compare direction predictors with the same pipeline and BTB.
// Mode selection affects simulation only; all predictors still train normally.
module tournament_benchmark_tb;
    timeunit 1ns;
    timeprecision 1ps;
    logic clk = 0, reset = 1, busy;
    logic ecall_ex = 0, ecall_mem = 0, ecall_wb = 0;
    logic raw_taken_d = 0, raw_taken_e = 0;
    logic effective_taken_d = 0, effective_taken_e = 0;
    logic btb_hit_d = 0, btb_hit_e = 0;
    logic [31:0] target_d = 0, target_e = 0;
    logic selected_taken, expected_fetch_taken;
    logic [31:0] expected [0:31];
    string expected_path;
    int mode = 3; // 0: static NT, 1: bimodal, 2: gshare, 3: tournament
    int cycles = 0, stalls = 0, redirects = 0;
    int branches = 0, taken = 0, direction_misses = 0, recoveries = 0;
    int effective_misses = 0, btb_misses = 0;
    int pattern_branches = 0, pattern_misses = 0, pattern_recoveries = 0;
    int expected_branches, expected_taken, expected_pattern_branches;
    localparam logic [31:0] PATTERN_BRANCH_PC = 32'h01000018;
    rv_core dut (.clk(clk), .reset(reset), .busy(busy));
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
            !$value$plusargs("PATTERN_BRANCHES=%d", expected_pattern_branches))
            $fatal(1, "Missing benchmark arguments");
        if (mode < 0 || mode > 3) $fatal(1, "Unknown prediction mode");
        $readmemh(expected_path, expected);
        $display("CONFIG gshare_index_width=%0d gshare_entries=%0d ghr_bits=%0d bimodal_entries=%0d btb_entries=%0d chooser_entries=%0d",
                 $bits(dut.gshare_lookup_index), 2**$bits(dut.gshare_lookup_index),
                 $bits(dut.gshare_history), $size(dut.bimodal_predictor.counters),
                 $bits(dut.branch_target_buffer.valid), $size(dut.tournament_chooser.preference));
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
            target_d <= 0;
            target_e <= 0;
        end else begin
            // Check the override continuously, including after predictor updates.
            if (dut.tournament_branch_predicted !== expected_fetch_taken ||
                dut.f_predicted_next_pc !==
                (expected_fetch_taken ? dut.btb_target : dut.pc + 32'd4))
                $fatal(1, "Prediction mode did not steer Fetch correctly");
            // Shadow lookup metadata with the same holds and bubbles as the core.
            if (dut.flush) begin
                raw_taken_d <= 0;
                raw_taken_e <= 0;
                effective_taken_d <= 0;
                effective_taken_e <= 0;
                btb_hit_d <= 0;
                btb_hit_e <= 0;
                target_d <= 0;
                target_e <= 0;
            end else if (dut.stall) begin
                raw_taken_e <= 0;
                effective_taken_e <= 0;
                btb_hit_e <= 0;
                target_e <= 0;
            end else begin
                raw_taken_d <= selected_taken;
                raw_taken_e <= raw_taken_d;
                effective_taken_d <= dut.tournament_branch_predicted;
                effective_taken_e <= effective_taken_d;
                btb_hit_d <= dut.btb_hit;
                btb_hit_e <= btb_hit_d;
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
                if (!btb_hit_e) btb_misses++;
                if (dut.recover) recoveries++;
                if (dut.idex_pc == PATTERN_BRANCH_PC) begin
                    pattern_branches++;
                    if (raw_taken_e != dut.gshare_actual_taken) pattern_misses++;
                    if (dut.recover) pattern_recoveries++;
                end
            end
            #1;
            if (ecall_wb) begin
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
                $display("RESULT cycles=%0d stalls=%0d redirects=%0d branches=%0d taken=%0d direction_misses=%0d recoveries=%0d effective_misses=%0d btb_misses=%0d pattern_branches=%0d pattern_misses=%0d pattern_recoveries=%0d",
                         cycles, stalls, redirects, branches, taken, direction_misses,
                         recoveries, effective_misses, btb_misses, pattern_branches,
                         pattern_misses, pattern_recoveries);
                $display("TOURNAMENT BENCHMARK PASS");
                $finish;
            end
            if (cycles >= 100000)
                $fatal(1, "Benchmark timeout pc=%h", dut.pc);
        end
    end
endmodule
