module core_tb;
    timeunit 1ns; timeprecision 1ps;
    logic clk=0, reset=1, busy;
    logic [31:0] expected;
    rv_core dut(.clk(clk),.reset(reset),.busy(busy));
    always #5 clk=~clk;
    initial begin
        if(!$value$plusargs("EXPECTED=%h", expected)) $fatal(1,"Missing expected result");
        repeat(2) @(negedge clk);
        reset=0;
        repeat(200) begin
            @(negedge clk);
            if(dut.f_insn == 32'h00000073) begin
                if(dut.register_file1.x[10] !== expected)
                    $fatal(1,"x10 expected=%h actual=%h",expected,dut.register_file1.x[10]);
                $display("PASS core x10=%h",expected);
                $finish;
            end
        end
        $fatal(1,"TIMEOUT pc=%h",dut.pc);
    end
endmodule
