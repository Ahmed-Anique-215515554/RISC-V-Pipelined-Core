// Check results only after a valid, non-squashed ECALL reaches Writeback.
module core_tb;
    timeunit 1ns;
    timeprecision 1ps;
    logic clk = 0, reset = 1, busy;
    logic ecall_ex = 0, ecall_mem = 0, ecall_wb = 0;
    logic valid_mem = 0, valid_wb = 0;
    logic [31:0] expected;
    int cycles = 0;
    rv_core dut (.clk(clk), .reset(reset), .busy(busy));
    always #5 clk = ~clk;

    initial begin
        if (!$value$plusargs("EXPECTED=%h", expected))
            $fatal(1, "Missing expected result");
        repeat (2) @(negedge clk);
        #1 reset = 0;
    end

    always @(posedge clk) begin
        if (reset) begin
            ecall_ex <= 0;
            ecall_mem <= 0;
            ecall_wb <= 0;
            valid_mem <= 0;
            valid_wb <= 0;
        end else begin
            ecall_ex <= dut.ifid_valid && !dut.stall && !dut.flush &&
                        dut.ifid_insn == 32'h00000073;
            ecall_mem <= ecall_ex;
            ecall_wb <= ecall_mem;
            valid_mem <= dut.idex_valid;
            valid_wb <= valid_mem;
            cycles++;
            #1;
            if (ecall_wb) begin
                if (!valid_wb)
                    $fatal(1, "ECALL monitor lost valid-instruction alignment");
                if (dut.register_file1.x[10] !== expected)
                    $fatal(1, "x10 expected=%h actual=%h", expected, dut.register_file1.x[10]);
                $display("LH6 CORE CHECK PASS x10=%h cycles=%0d", expected, cycles);
                $finish;
            end
            if (cycles >= 200)
                $fatal(1, "TIMEOUT pc=%h", dut.pc);
        end
    end
endmodule
