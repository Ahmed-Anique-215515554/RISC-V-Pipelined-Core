module reset_tb;
    timeunit 1ns;
    timeprecision 1ps;
    localparam logic [31:0] BASE = 32'h01000000;
    localparam int DATA_WORD = 'h400 / 4;
    logic clk = 0, reset = 1, busy;
    rv_core dut (.clk(clk), .reset(reset), .busy(busy));
    always #5 clk = ~clk;

    task automatic check_reset(input logic [31:0] retained_word);
        @(posedge clk);
        #1;
        if (dut.pc !== BASE || dut.exmem_pc !== 0 || dut.exmem_imm !== 0)
            $fatal(1, "Reset did not restore PC and clear EX/MEM metadata");
        if (dut.exmem_memwren || dut.exmem_regwren || dut.memwb_regwren)
            $fatal(1, "Reset did not clear pipeline write controls");
        if (dut.register_file1.x[6] !== 0 || dut.register_file1.x[2] !== 32'h01100000)
            $fatal(1, "Register reset values incorrect");
        if (dut.memory1.ram.main_memory[DATA_WORD] !== retained_word)
            $fatal(1, "Reset changed RAM: expected=%h actual=%h", retained_word,
                   dut.memory1.ram.main_memory[DATA_WORD]);
    endtask

    initial begin
        // Startup reset leaves the program-loaded memory intact.
        check_reset(32'd21);
        @(negedge clk);
        #1 reset = 0;

        // Stop just before a real store would write RAM on the next rising edge.
        begin : wait_store
            bit found;
            found = 0;
            for (int i = 0; i < 40; i++) begin
                @(negedge clk);
                if (dut.exmem_memwren) begin
                    found = 1;
                    break;
                end
            end
            if (!found) $fatal(1, "Timed out waiting for pending store");
        end
        if (dut.exmem_pc !== BASE + 32'd8 || dut.exmem_imm !== 32'h400 ||
            dut.exmem_rs2data !== 32'd99)
            $fatal(1, "Test did not reach the intended nonzero EX/MEM state");
        if (dut.memory1.ram.main_memory[DATA_WORD] !== 32'd21)
            $fatal(1, "Store committed before the reset test");
        #1 reset = 1;
        check_reset(32'd21);
        check_reset(32'd21);
        $display("PASS reset interrupts pending store and preserves RAM");

        // The program restarts; the same store must now complete normally.
        @(negedge clk);
        #1 reset = 0;
        repeat (30) @(negedge clk);
        #1;
        if (dut.memory1.ram.main_memory[DATA_WORD] !== 32'd99 ||
            dut.register_file1.x[7] !== 32'd99 || dut.register_file1.x[8] !== 32'd100)
            $fatal(1, "Store/load execution did not resume after reset");
        $display("PASS store and dependent load resume after reset");

        // A later reset preserves data written during normal execution.
        reset = 1;
        check_reset(32'd99);
        check_reset(32'd99);
        $display("PASS later reset retains previously written RAM data");
        $display("3 reset scenarios passed");
        $finish;
    end
endmodule
