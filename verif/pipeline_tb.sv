// Per-program architectural checks. Complete only when a non-squashed ECALL
// reaches Writeback, after all older register/memory updates have settled.
module pipeline_tb;
    timeunit 1ns;
    timeprecision 1ps;
    logic clk = 0, reset = 1, busy;
    logic ecall_ex = 0, ecall_mem = 0, ecall_wb = 0;
    logic [31:0] expected [0:31];
    logic [31:0] expected_memory [0:31]; // Up to 16 word-index/value pairs.
    string expected_path, memory_path;
    int memory_count, cycles = 0, stalls = 0, redirects = 0;
    rv_core dut (.clk(clk), .reset(reset), .busy(busy));
    always #5 clk = ~clk;

    initial begin
        if (!$value$plusargs("EXPECTED=%s", expected_path) ||
            !$value$plusargs("MEMORY_EXPECTED=%s", memory_path) ||
            !$value$plusargs("MEMORY_COUNT=%d", memory_count))
            $fatal(1, "Missing expected results");
        if (memory_count < 0 || memory_count > 16)
            $fatal(1, "Invalid expected memory count");
        $readmemh(expected_path, expected);
        $readmemh(memory_path, expected_memory);
        repeat (2) @(negedge clk);
        #1 reset = 0;
    end

    always @(posedge clk) begin
        if (reset) begin
            ecall_ex <= 0;
            ecall_mem <= 0;
            ecall_wb <= 0;
        end
        else begin
            ecall_ex <= dut.ifid_valid && !dut.stall && !dut.flush &&
                        (dut.ifid_insn == 32'h00000073);
            ecall_mem <= ecall_ex;
            ecall_wb <= ecall_mem;
            cycles++;
            if (dut.stall) stalls++;
            if (dut.flush) redirects++;
            #1;
            if (ecall_wb) begin
                for (int i = 0; i < 32; i++) begin
                    if (dut.register_file1.x[i] !== expected[i])
                        $fatal(1, "x%0d expected=%h actual=%h", i,
                               expected[i], dut.register_file1.x[i]);
                end
                for (int i = 0; i < memory_count; i++) begin
                    if (expected_memory[2*i] >= `MEM_DEPTH/4)
                        $fatal(1, "Expected memory index outside RAM");
                    if (dut.memory1.ram.main_memory[expected_memory[2*i]] !== expected_memory[2*i+1])
                        $fatal(1, "RAM word %0d expected=%h actual=%h", expected_memory[2*i],
                               expected_memory[2*i+1], dut.memory1.ram.main_memory[expected_memory[2*i]]);
                end
                $display("PIPELINE PASS cycles=%0d stalls=%0d redirects=%0d", cycles, stalls, redirects);
                $finish;
            end
            if (cycles >= 10000) $fatal(1, "Pipeline test timed out pc=%h", dut.pc);
        end
    end
endmodule
