`timescale 1ns/1ps

module btb_tb;

    localparam int AWIDTH  = 32;
    localparam int ENTRIES = 256;

    logic clk = 0;
    logic rst;

    logic [AWIDTH-1:0] lookup_pc;
    logic              hit;
    logic [AWIDTH-1:0] target;

    logic              update_en;
    logic [AWIDTH-1:0] update_pc;
    logic [AWIDTH-1:0] update_target;

    int tests_passed = 0;
    int tests_failed = 0;

    always #1 clk = ~clk;

    btb #(
        .AWIDTH(AWIDTH),
        .ENTRIES(ENTRIES)
    ) dut (
        .clk(clk),
        .rst(rst),

        .lookup_pc_i(lookup_pc),
        .hit_o(hit),
        .target_o(target),

        .update_en_i(update_en),
        .update_pc_i(update_pc),
        .update_target_i(update_target)
    );

    task automatic check(
        input logic expected_hit,
        input logic [AWIDTH-1:0] expected_target,
        input string test_name
    );
        #1;

        if ((hit === expected_hit) &&
            ((!expected_hit) || (target === expected_target))) begin

            $display("PASS: %s", test_name);
            tests_passed++;

        end
        else begin
            $display(
                "FAIL: %s | hit=%0b expected_hit=%0b target=%h expected_target=%h",
                test_name,
                hit,
                expected_hit,
                target,
                expected_target
            );
            tests_failed++;
        end
    endtask

    initial begin

        rst           = 1'b1;
        lookup_pc     = '0;
        update_en     = 1'b0;
        update_pc     = '0;
        update_target = '0;

        // ---------------------------------------------------------
        // TEST 1: Reset should clear the BTB
        // ---------------------------------------------------------

        repeat (2) @(posedge clk);
        rst = 1'b0;

        lookup_pc = 32'h0100_0100;
        check(1'b0, '0, "Reset leaves BTB empty");

        // ---------------------------------------------------------
        // TEST 2: Write an entry
        // ---------------------------------------------------------

        update_pc     = 32'h0100_0100;
        update_target = 32'h0100_0400;
        update_en     = 1'b1;

        @(posedge clk);
        #1;
        update_en = 1'b0;

        lookup_pc = 32'h0100_0100;
        check(
            1'b1,
            32'h0100_0400,
            "Stored branch PC produces BTB hit"
        );

        // ---------------------------------------------------------
        // TEST 3: Different PC should miss
        // ---------------------------------------------------------

        lookup_pc = 32'h0100_0104;
        check(
            1'b0,
            '0,
            "Unstored PC produces BTB miss"
        );

        // ---------------------------------------------------------
        // TEST 4: Same index, different tag should miss
        //
        // With 256 entries:
        // index = PC[9:2]
        //
        // 0x01000100 and 0x01000500 have the same PC[9:2]
        // but different tags.
        // ---------------------------------------------------------

        lookup_pc = 32'h0100_0500;
        check(
            1'b0,
            '0,
            "Same index with different tag produces miss"
        );

        // ---------------------------------------------------------
        // TEST 5: Collision overwrites previous entry
        // ---------------------------------------------------------

        update_pc     = 32'h0100_0500;
        update_target = 32'h0100_0800;
        update_en     = 1'b1;

        @(posedge clk);
        #1;
        update_en = 1'b0;

        lookup_pc = 32'h0100_0500;
        check(
            1'b1,
            32'h0100_0800,
            "New branch survives index collision"
        );

        // Old PC should now miss because the entry was overwritten.

        lookup_pc = 32'h0100_0100;
        check(
            1'b0,
            '0,
            "Old branch misses after collision overwrite"
        );

        // ---------------------------------------------------------
        // TEST 6: Reset clears previously stored entries
        // ---------------------------------------------------------

        rst = 1'b1;
        @(posedge clk);
        #1;
        rst = 1'b0;

        lookup_pc = 32'h0100_0500;
        check(
            1'b0,
            '0,
            "Reset clears existing BTB entry"
        );

        // ---------------------------------------------------------
        // Results
        // ---------------------------------------------------------

        $display("");
        $display("========================================");
        $display("BTB TEST RESULTS");
        $display("Passed: %0d", tests_passed);
        $display("Failed: %0d", tests_failed);
        $display("========================================");

        if (tests_failed == 0) begin
            $display("ALL BTB TESTS PASSED");
            $finish;
        end
        else begin
            $fatal(1, "BTB TEST FAILURE");
        end
end

endmodule : btb_tb
