/*
 * Testbench for the Bimodal branch direction predictor.
 *
 * Tests prediction, counter training, saturation, disabled updates,
 * and independence between different table entries.
 */

module bimodal_tb;

    localparam int AWIDTH  = 32;
    localparam int ENTRIES = 256;

    logic clk;
    logic rst;

    logic [AWIDTH-1:0] lookup_pc;
    logic              predict_taken;

    logic              update_en;
    logic [AWIDTH-1:0] update_pc;
    logic              actual_taken;

    integer tests_passed;
    integer tests_failed;

    bimodal #(
        .AWIDTH(AWIDTH),
        .ENTRIES(ENTRIES)
    ) dut (
        .clk(clk),
        .rst(rst),
        .lookup_pc_i(lookup_pc),
        .predict_taken_o(predict_taken),
        .update_en_i(update_en),
        .update_pc_i(update_pc),
        .actual_taken_i(actual_taken)
    );

    // 10 ns clock period
    always #5 clk = ~clk;

    // Check the prediction for a PC.
    task automatic check_prediction(
        input logic [AWIDTH-1:0] pc,
        input logic expected,
        input string test_name
    );
        begin
            lookup_pc = pc;
            #1;

            if (predict_taken === expected) begin
                $display("PASS: %s", test_name);
                tests_passed = tests_passed + 1;
            end
            else begin
                $display(
                    "FAIL: %s (expected %0b, got %0b)",
                    test_name,
                    expected,
                    predict_taken
                );
                tests_failed = tests_failed + 1;
            end
        end
    endtask

    // Train one Bimodal counter with an actual branch result.
    task automatic train_branch(
        input logic [AWIDTH-1:0] pc,
        input logic taken
    );
        begin
            update_en    = 1'b1;
            update_pc    = pc;
            actual_taken = taken;

            @(posedge clk);
            #1;

            update_en = 1'b0;
        end
    endtask

    initial begin
        // Initial values
        clk          = 1'b0;
        rst          = 1'b0;
        lookup_pc    = '0;
        update_en    = 1'b0;
        update_pc    = '0;
        actual_taken = 1'b0;
        tests_passed = 0;
        tests_failed = 0;

        // ---------------------------------------------------------
        // TEST 1: Reset initializes counters to weakly not taken
        // ---------------------------------------------------------

        rst = 1'b1;
        @(posedge clk);
        #1;
        rst = 1'b0;

        check_prediction(
            32'h0100_0100,
            1'b0,
            "Reset predicts not taken"
        );

        // ---------------------------------------------------------
        // TEST 2: One taken result changes 01 to 10
        // ---------------------------------------------------------

        train_branch(
            32'h0100_0100,
            1'b1
        );

        check_prediction(
            32'h0100_0100,
            1'b1,
            "One taken result changes prediction to taken"
        );

        // ---------------------------------------------------------
        // TEST 3: Another taken result changes 10 to 11
        // ---------------------------------------------------------

        train_branch(
            32'h0100_0100,
            1'b1
        );

        check_prediction(
            32'h0100_0100,
            1'b1,
            "Second taken result remains taken"
        );

        // ---------------------------------------------------------
        // TEST 4: Strongly taken saturates at 11
        // ---------------------------------------------------------

        train_branch(
            32'h0100_0100,
            1'b1
        );

        check_prediction(
            32'h0100_0100,
            1'b1,
            "Strongly taken saturates"
        );

        // ---------------------------------------------------------
        // TEST 5: One not-taken result changes 11 to 10
        // ---------------------------------------------------------

        train_branch(
            32'h0100_0100,
            1'b0
        );

        check_prediction(
            32'h0100_0100,
            1'b1,
            "One not-taken result still predicts taken"
        );

        // ---------------------------------------------------------
        // TEST 6: Second not-taken result changes 10 to 01
        // ---------------------------------------------------------

        train_branch(
            32'h0100_0100,
            1'b0
        );

        check_prediction(
            32'h0100_0100,
            1'b0,
            "Second not-taken result changes prediction to not taken"
        );

        // ---------------------------------------------------------
        // TEST 7: Another not-taken result changes 01 to 00
        // ---------------------------------------------------------

        train_branch(
            32'h0100_0100,
            1'b0
        );

        check_prediction(
            32'h0100_0100,
            1'b0,
            "Third not-taken result remains not taken"
        );

        // ---------------------------------------------------------
        // TEST 8: Strongly not taken saturates at 00
        // ---------------------------------------------------------

        train_branch(
            32'h0100_0100,
            1'b0
        );

        check_prediction(
            32'h0100_0100,
            1'b0,
            "Strongly not taken saturates"
        );

        // ---------------------------------------------------------
        // TEST 9: One taken result from 00 changes to 01,
        //         but still predicts not taken
        // ---------------------------------------------------------

        train_branch(
            32'h0100_0100,
            1'b1
        );

        check_prediction(
            32'h0100_0100,
            1'b0,
            "One taken from strongly not taken still predicts not taken"
        );

        // ---------------------------------------------------------
        // TEST 10: Second taken result changes 01 to 10
        // ---------------------------------------------------------

        train_branch(
            32'h0100_0100,
            1'b1
        );

        check_prediction(
            32'h0100_0100,
            1'b1,
            "Second taken result changes prediction back to taken"
        );

        // ---------------------------------------------------------
        // TEST 11: update_en = 0 must not modify a counter
        // ---------------------------------------------------------

        update_en    = 1'b0;
        update_pc    = 32'h0100_0100;
        actual_taken = 1'b0;

        @(posedge clk);
        #1;

        check_prediction(
            32'h0100_0100,
            1'b1,
            "Disabled update does not change prediction"
        );

        // ---------------------------------------------------------
        // TEST 12: Different PC uses an independent table entry
        // ---------------------------------------------------------

        check_prediction(
            32'h0100_0104,
            1'b0,
            "Different PC starts weakly not taken"
        );

        train_branch(
            32'h0100_0104,
            1'b1
        );

        check_prediction(
            32'h0100_0104,
            1'b1,
            "Different PC learns taken independently"
        );

        // Original PC should still retain its own prediction.
        check_prediction(
            32'h0100_0100,
            1'b1,
            "Original PC retains its prediction"
        );

        // ---------------------------------------------------------
        // TEST 13: Reset clears learned prediction state
        // ---------------------------------------------------------

        rst = 1'b1;
        @(posedge clk);
        #1;
        rst = 1'b0;

        check_prediction(
            32'h0100_0100,
            1'b0,
            "Reset clears learned state for first PC"
        );

        check_prediction(
            32'h0100_0104,
            1'b0,
            "Reset clears learned state for second PC"
        );

        // ---------------------------------------------------------
        // Results
        // ---------------------------------------------------------

        $display("");
        $display("========================================");
        $display("BIMODAL TEST RESULTS");
        $display("Passed: %0d", tests_passed);
        $display("Failed: %0d", tests_failed);
        $display("========================================");

        if (tests_failed == 0) begin
            $display("ALL BIMODAL TESTS PASSED");
            $finish;
        end
        else begin
            $fatal(1, "BIMODAL TEST FAILURE");
        end
    end

endmodule : bimodal_tb
