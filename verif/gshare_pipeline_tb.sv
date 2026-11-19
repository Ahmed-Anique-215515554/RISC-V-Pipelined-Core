module gshare_pipeline_tb;
    timeunit 1ns;
    timeprecision 1ps;
    logic clk = 0, reset = 1, busy;
    logic [31:0] expected [0:31];
    string expected_path;
    int trains = 0, nt_recoveries = 0, correct_taken = 0, stalls = 0;
    int expected_trains, seed_taken, require_nt_recovery, require_correct_taken, expected_stalls;
    rv_core dut (.clk(clk), .reset(reset), .busy(busy));
    always #5 clk = ~clk;

    // Check metadata movement, recovery PC, and training at every clock edge.
    always @(posedge clk) begin : check_edge
        logic was_reset, was_stall, was_flush, train, taken;
        logic [7:0] train_index, lookup_index, decode_index, history_before;
        logic [1:0] counter_after;
        logic [31:0] predicted_pc, decode_pc, hold_pc, target;
        was_reset = reset;
        was_stall = dut.stall;
        was_flush = dut.flush;
        train = dut.gshare_update_enable;
        taken = dut.gshare_actual_taken;
        train_index = dut.idex_prediction_index;
        lookup_index = dut.gshare_lookup_index;
        decode_index = dut.ifid_prediction_index;
        history_before = dut.gshare_history;
        counter_after = dut.gshare_predictor.pht_table.counters[train_index];
        predicted_pc = dut.f_predicted_next_pc;
        decode_pc = dut.ifid_predicted_next_pc;
        hold_pc = dut.pc;
        target = dut.e_actual_next_pc;
        if (!was_reset) begin
            if (lookup_index !== (dut.pc[9:2] ^ history_before))
                $fatal(1, "Fetch index mismatch");
            if (was_stall) stalls++;
            if (train) begin
                trains++;
                if (taken && counter_after != 2'b11) counter_after++;
                if (!taken && counter_after != 2'b00) counter_after--;
                if (!taken && was_flush) nt_recoveries++;
                if (taken && !was_flush) correct_taken++;
            end
        end
        #1;
        if (!was_reset) begin
            if (dut.gshare_history !== (train ? ((history_before << 1) | 8'(taken)) : history_before))
                $fatal(1, "GHR training mismatch");
            if (train && dut.gshare_predictor.pht_table.counters[train_index] !== counter_after)
                $fatal(1, "Saved PHT index was not trained");
            if (was_flush) begin
                if (dut.pc !== target || dut.ifid_prediction_index !== 0 ||
                    dut.idex_prediction_index !== 0 || dut.ifid_insn !== 32'h13)
                    $fatal(1, "Recovery did not clear metadata/redirect");
            end
            else if (was_stall) begin
                if (dut.pc !== hold_pc || dut.ifid_prediction_index !== decode_index ||
                    dut.ifid_predicted_next_pc !== decode_pc || dut.idex_opcode !== 0)
                    $fatal(1, "Stall metadata hold/bubble failed");
            end
            else if (dut.ifid_prediction_index !== lookup_index ||
                     dut.ifid_predicted_next_pc !== predicted_pc ||
                     dut.idex_prediction_index !== decode_index ||
                     dut.idex_predicted_next_pc !== decode_pc)
                $fatal(1, "Prediction metadata lost instruction alignment");
        end
    end

    initial begin
        if (!$value$plusargs("EXPECTED=%s", expected_path) ||
            !$value$plusargs("TRAINS=%d", expected_trains) ||
            !$value$plusargs("SEED_TAKEN=%d", seed_taken) ||
            !$value$plusargs("NT_RECOVERY=%d", require_nt_recovery) ||
            !$value$plusargs("CORRECT_TAKEN=%d", require_correct_taken) ||
            !$value$plusargs("STALLS=%d", expected_stalls))
            $fatal(1, "Missing test arguments");
        $readmemh(expected_path, expected);
        repeat (2) @(negedge clk);
        #1;
        // Seed a legal trained PHT state to exercise recovery without long warmup.
        if (seed_taken != 0) begin
            for (int i = 0; i < 256; i++)
                dut.gshare_predictor.pht_table.counters[i] = 2'b11;
        end
        reset = 0;
        repeat (180) @(negedge clk);
        #1;
        for (int i = 0; i < 32; i++) begin
            if (dut.register_file1.x[i] !== expected[i])
                $fatal(1, "x%0d expected=%h actual=%h", i, expected[i], dut.register_file1.x[i]);
        end
        if (trains != expected_trains || stalls != expected_stalls ||
            (require_nt_recovery != 0 && nt_recoveries == 0) ||
            (require_correct_taken != 0 && correct_taken == 0))
            $fatal(1, "Coverage/count mismatch: trains=%0d stalls=%0d NT recovery=%0d correct T=%0d",
                   trains, stalls, nt_recoveries, correct_taken);
        $display("PASS pipeline trains=%0d stalls=%0d NT_recovery=%0d correct_taken=%0d",
                 trains, stalls, nt_recoveries, correct_taken);
        $finish;
    end
endmodule
