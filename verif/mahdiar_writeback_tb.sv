module mahdiar_writeback_tb;
    timeunit 1ns;
    timeprecision 1ps;

    logic [31:0] pc, alu_result, memory_data, immediate;
    logic [1:0] select;
    logic [31:0] result;
    int checks = 0;

    writeback dut (
        .pc_i(pc),
        .alu_res_i(alu_result),
        .memory_data_i(memory_data),
        .wbsel_i(select),
        .imm_i(immediate),
        .writeback_data_o(result)
    );

    task automatic check(
        input logic [1:0] selection,
        input logic [31:0] expected
    );
        select = selection;
        #1;
        if (result !== expected)
            $fatal(1, "select=%b expected=%h actual=%h",
                   selection, expected, result);
        checks++;
    endtask

    initial begin
        // Distinct inputs detect incorrect source selection.
        pc          = 32'h01000000;
        alu_result  = 32'h12345678;
        memory_data = 32'h89ABCDEF;
        immediate   = 32'hABCDE000;

        check(2'b00, 32'h12345678);
        check(2'b01, 32'h89ABCDEF);
        check(2'b10, 32'h01000004);
        check(2'b11, 32'hABCDE000);

        // Change the selected input without changing the selector.
        immediate = 32'h80000000;
        check(2'b11, 32'h80000000);

        // Check zero, all-one bits, and the highest bit.
        alu_result  = 32'h00000000;
        memory_data = 32'hFFFFFFFF;
        check(2'b00, 32'h00000000);
        check(2'b01, 32'hFFFFFFFF);

        alu_result  = 32'hFFFFFFFF;
        memory_data = 32'h80000000;
        immediate   = 32'h00000000;
        check(2'b00, 32'hFFFFFFFF);
        check(2'b01, 32'h80000000);
        check(2'b11, 32'h00000000);

        // PC + 4: zero address, highest aligned sum, and overflow.
        pc = 32'h00000000;
        check(2'b10, 32'h00000004);

        pc = 32'hFFFFFFF8;
        check(2'b10, 32'hFFFFFFFC);

        pc = 32'hFFFFFFFC;
        check(2'b10, 32'h00000000);

        $display("PASS: all %0d writeback checks passed.", checks);
        $finish;
    end
endmodule
