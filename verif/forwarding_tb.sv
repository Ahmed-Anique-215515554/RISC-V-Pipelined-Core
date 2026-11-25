module forwarding_tb;
    timeunit 1ns;
    timeprecision 1ps;
    logic clk = 0, reset = 1, busy;
    logic [31:0] expected [0:31];
    string expected_path;
    int stalls = 0, flushes = 0;
    rv_core dut (.clk(clk), .reset(reset), .busy(busy));
    always #5 clk = ~clk;

    // Sample stable controls before the next rising edge.
    always @(negedge clk) begin
        if (!reset) begin
            if (dut.stall) stalls++;
            if (dut.flush) flushes++;
        end
    end

    // Check the actual register transition, after nonblocking updates settle.
    always @(posedge clk) begin : pipeline_control_check
        logic [31:0] saved_pc, saved_insn, saved_ifid_pc, target;
        logic was_stall, was_flush, was_reset;
        saved_pc = dut.pc;
        saved_insn = dut.ifid_insn;
        saved_ifid_pc = dut.ifid_pc;
        target = dut.e_actual_next_pc;
        was_stall = dut.stall;
        was_flush = dut.flush;
        was_reset = reset;
        #1;
        if (!was_reset && (was_stall || was_flush)) begin
            if (dut.idex_regwren || dut.idex_memren || dut.idex_memwren)
                $fatal(1, "Stall/flush did not insert a bubble");
            if (was_flush) begin
                if (dut.pc !== target || dut.ifid_insn !== 32'h00000013)
                    $fatal(1, "Redirect/flush transition failed");
            end
            else if (dut.pc !== saved_pc || dut.ifid_insn !== saved_insn ||
                     dut.ifid_pc !== saved_ifid_pc)
                $fatal(1, "Stall failed to hold PC and IF/ID");
        end
    end

    initial begin
        if (!$value$plusargs("EXPECTED=%s", expected_path))
            $fatal(1, "Missing expected register image");
        $readmemh(expected_path, expected);
        repeat (2) @(negedge clk);
        #1 reset = 0;
        repeat (80) @(negedge clk);
        #1;
        for (int i = 0; i < 32; i++) begin
            if (dut.register_file1.x[i] !== expected[i])
                $fatal(1, "x%0d expected=%h actual=%h", i,
                       expected[i], dut.register_file1.x[i]);
        end
        $display("PASS stalls=%0d flushes=%0d", stalls, flushes);
        $finish;
    end
endmodule
