`timescale 1ns/1ps
module tb_predictor;
    localparam logic [31:0] A = 32'h01000000, B = A + 4;
    logic clk = 0, rst;
    logic [31:0] lookup_pc, update_pc;
    logic bimodal, gshare, predicted, valid, saved_bimodal, saved_gshare, actual;
    always #5 clk = ~clk;

    predictor #(.INDEX_BITS(2)) dut (
        .clk(clk), .rst(rst), .lookup_pc_i(lookup_pc),
        .bimodal_taken_i(bimodal), .gshare_taken_i(gshare),
        .predicted_taken_o(predicted), .update_valid_i(valid),
        .update_pc_i(update_pc), .update_bimodal_taken_i(saved_bimodal),
        .update_gshare_taken_i(saved_gshare), .actual_taken_i(actual)
    );

    task automatic tick;
        @(posedge clk);
        @(negedge clk);
    endtask

    task automatic check(input bit expected, input string label);
        #1;
        if (predicted !== expected)
            $fatal(1, "%s: expected %b, got %b", label, expected, predicted);
    endtask

    initial begin
        rst = 1;
        lookup_pc = B;
        update_pc = A;
        bimodal = 0;
        gshare = 1;
        valid = 1;
        saved_bimodal = 1;
        saved_gshare = 0;
        actual = 0;
        tick();
        check(0, "reset prefers bimodal");
        rst = 0;
        tick();                         // A moves 01 -> 10
        check(0, "updating A leaves B alone");
        lookup_pc = A;
        check(1, "saved gshare prediction wins");
        repeat (3) tick();              // saturate at 11
        actual = 1;
        tick();
        check(1, "one loss from 11 still selects gshare");
        tick();
        check(0, "second loss selects bimodal");
        repeat (3) tick();              // saturate at 00
        actual = 0;
        tick();
        check(0, "one win from 00 still selects bimodal");
        valid = 0;
        tick();
        check(0, "invalid feedback ignored");
        valid = 1;
        saved_bimodal = 0;              // both correct
        tick();
        check(0, "agreement holds preference");
        saved_bimodal = 1;
        tick();
        check(1, "agreement preserved weak bimodal state");
        lookup_pc = A + 16;             // four-entry table wraps here
        check(1, "same word index shares preference");
        gshare = 0;
        bimodal = 1;
        check(0, "selected gshare predicts not taken");
        rst = 1;
        tick();
        check(1, "reset restores bimodal after training");
        $display("PASS: tournament chooser");
        $finish;
    end
endmodule