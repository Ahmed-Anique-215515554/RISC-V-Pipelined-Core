module instruction_benchmark_tb;
    timeunit 1ns;
    timeprecision 1ps;

    logic clk = 0;
    logic reset = 1;
    logic busy;

    logic ecall_ex = 0;
    logic ecall_mem = 0;
    logic ecall_wb = 0;

    int cycles = 0;
    int stalls = 0;
    int redirects = 0;

    rv_core dut (
        .clk(clk),
        .reset(reset),
        .busy(busy)
    );

    always #5 clk = ~clk;

    initial begin
        repeat (2) @(negedge clk);
        #1 reset = 0;
    end

    // Track an accepted ECALL through Execute, Memory, and Writeback.
    always @(posedge clk) begin
        if (reset) begin
            ecall_ex <= 0;
            ecall_mem <= 0;
            ecall_wb <= 0;
        end
        else begin
            ecall_ex <= !dut.stall &&
                        !dut.flush &&
                        (dut.ifid_insn == 32'h00000073);

            ecall_mem <= ecall_ex;
            ecall_wb <= ecall_mem;

            cycles++;

            if (dut.stall)
                stalls++;

            if (dut.flush)
                redirects++;

            // Allow nonblocking register updates to settle.
            #1;

            if (ecall_wb) begin
                $display(
                    "RESULT cycles=%0d stalls=%0d redirects=%0d x3=%h",
                    cycles,
                    stalls,
                    redirects,
                    dut.register_file1.x[3]
                );

                if (dut.register_file1.x[3] !== 32'd1)
                    $fatal(1, "Instruction benchmark failed");

                $display("BENCHMARK PASS");
                $finish;
            end

            if (cycles >= 100000) begin
                $fatal(
                    1,
                    "Benchmark timeout pc=%h x3=%h",
                    dut.pc,
                    dut.register_file1.x[3]
                );
            end
        end
    end
endmodule