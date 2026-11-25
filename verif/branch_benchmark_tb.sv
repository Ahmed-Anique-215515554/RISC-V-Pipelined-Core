// Synthetic branch workloads: architectural checks plus cycle/branch counters.
// The baseline override affects only simulation and leaves source RTL unchanged.
module branch_benchmark_tb;
    timeunit 1ns;
    timeprecision 1ps;
    logic clk = 0, reset = 1, busy;
    logic ecall_ex = 0, ecall_mem = 0, ecall_wb = 0;
    logic predicted_taken_d = 0, predicted_taken_e = 0;
    logic [31:0] expected [0:31];
    string expected_path;
    int cycles = 0, stalls = 0, redirects = 0;
    int branches = 0, taken = 0, direction_misses = 0, recoveries = 0;
    int pattern_branches = 0, pattern_misses = 0;
    int expected_branches, expected_taken, expected_pattern_branches;
    localparam logic [31:0] PATTERN_BRANCH_PC = 32'h01000018;
    rv_core dut (.clk(clk), .reset(reset), .busy(busy));
    always #5 clk = ~clk;

    initial begin
        if (!$value$plusargs("EXPECTED=%s", expected_path) ||
            !$value$plusargs("BRANCHES=%d", expected_branches) ||
            !$value$plusargs("TAKEN=%d", expected_taken) ||
            !$value$plusargs("PATTERN_BRANCHES=%d", expected_pattern_branches))
            $fatal(1, "Missing benchmark arguments");
        $readmemh(expected_path, expected);
        // Static not-taken baseline. Training can continue but cannot steer Fetch.
        if ($test$plusargs("PREDICTION_OFF"))
            force dut.gshare_branch_predicted = 1'b0;
        repeat (2) @(negedge clk);
        #1 reset = 0;
    end

    always @(posedge clk) begin
        if (reset) begin
            ecall_ex <= 0;
            ecall_mem <= 0;
            ecall_wb <= 0;
            predicted_taken_d <= 0;
            predicted_taken_e <= 0;
        end
        else begin
            // Shadow the prediction direction through the same holds/bubbles as RTL.
            // Keeping this bit separately also handles targets equal to fall-through.
            if (dut.flush) begin
                predicted_taken_d <= 0;
                predicted_taken_e <= 0;
            end
            else if (dut.stall) begin
                predicted_taken_e <= 0;
            end
            else begin
                predicted_taken_d <= dut.gshare_branch_predicted;
                predicted_taken_e <= predicted_taken_d;
            end
            ecall_ex <= !dut.stall && !dut.flush && (dut.ifid_insn == 32'h73);
            ecall_mem <= ecall_ex;
            ecall_wb <= ecall_mem;
            cycles++;
            if (dut.stall) stalls++;
            if (dut.flush) redirects++;
            if (dut.gshare_update_enable) begin
                if (dut.idex_predicted_next_pc !==
                    (predicted_taken_e ? dut.idex_pc + dut.idex_imm : dut.idex_pc + 32'd4))
                    $fatal(1, "Prediction-direction monitor lost pipeline alignment");
                branches++;
                if (dut.gshare_actual_taken) taken++;
                if (predicted_taken_e != dut.gshare_actual_taken) direction_misses++;
                if (dut.flush) recoveries++;
                if (dut.idex_pc == PATTERN_BRANCH_PC) begin
                    pattern_branches++;
                    if (predicted_taken_e != dut.gshare_actual_taken) pattern_misses++;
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
                // These workloads have only conditional branches, with distinct
                // target and fall-through PCs, so both counters must agree.
                if (recoveries != direction_misses || redirects != recoveries)
                    $fatal(1, "Direction/recovery accounting disagrees");
                $display("RESULT cycles=%0d stalls=%0d redirects=%0d branches=%0d taken=%0d direction_misses=%0d recoveries=%0d pattern_branches=%0d pattern_misses=%0d",
                         cycles, stalls, redirects, branches, taken, direction_misses,
                         recoveries, pattern_branches, pattern_misses);
                $display("BRANCH BENCHMARK PASS");
                $finish;
            end
            if (cycles >= 100000)
                $fatal(1, "Benchmark timeout pc=%h", dut.pc);
        end
    end
endmodule
