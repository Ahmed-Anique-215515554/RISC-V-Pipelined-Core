module pht_tb #(
    parameter int INDEX_WIDTH = 8
);
    timeunit 1ns;
    timeprecision 1ps;

    localparam int ENTRY_COUNT = 2 ** INDEX_WIDTH;
    localparam logic [INDEX_WIDTH-1:0] LAST_INDEX =
        INDEX_WIDTH'(ENTRY_COUNT - 1);

    logic clk = 0;
    logic reset = 0;

    logic [INDEX_WIDTH-1:0] lookup_index = '0;
    logic predict_taken;

    logic update_enable = 0;
    logic [INDEX_WIDTH-1:0] update_index = '0;
    logic actual_taken = 0;

    int checks = 0;

    pht #(
        .INDEX_WIDTH(INDEX_WIDTH)
    ) dut (
        .clk(clk),
        .reset(reset),
        .lookup_index_i(lookup_index),
        .predict_taken_o(predict_taken),
        .update_enable_i(update_enable),
        .update_index_i(update_index),
        .actual_taken_i(actual_taken)
    );

    always #5 clk = ~clk;

    task automatic check_prediction(
        input logic expected,
        input string description
    );
        if (predict_taken !== expected) begin
            $fatal(
                1,
                "%s: index=%0d expected=%b actual=%b",
                description,
                lookup_index,
                expected,
                predict_taken
            );
        end

        checks++;
    endtask

    task automatic lookup(
        input logic [INDEX_WIDTH-1:0] index,
        input logic expected,
        input string description
    );
        lookup_index = index;
        #1;
        check_prediction(expected, description);
    endtask

    task automatic train(
        input logic [INDEX_WIDTH-1:0] index,
        input logic taken
    );
        @(negedge clk);
        update_index = index;
        actual_taken = taken;
        update_enable = 1;

        @(posedge clk);
        #1;

        @(negedge clk);
        update_enable = 0;
    endtask

    // Reset and training are asserted together to verify reset priority.
    task automatic reset_table;
        @(negedge clk);
        reset = 1;
        update_enable = 1;
        update_index = LAST_INDEX;
        actual_taken = 1;

        @(posedge clk);
        #1;

        @(negedge clk);
        reset = 0;
        update_enable = 0;
    endtask

    task automatic check_all_not_taken;
        for (int i = 0; i < ENTRY_COUNT; i++) begin
            lookup(
                INDEX_WIDTH'(i),
                1'b0,
                "Reset predicts not taken"
            );
        end
    endtask

    initial begin
        reset_table();
        check_all_not_taken();

        // Starting from 01, one taken update must reach 10.
        train('0, 1);
        lookup('0, 1, "01 to 10");

        train('0, 1);
        lookup('0, 1, "10 to 11");

        // Repeated taken updates must saturate at 11.
        repeat (4)
            train('0, 1);

        train('0, 0);
        lookup('0, 1, "11 to 10 after upper saturation");

        train('0, 0);
        lookup('0, 0, "10 to 01");

        train('0, 0);
        lookup('0, 0, "01 to 00");

        // Repeated not-taken updates must saturate at 00.
        repeat (4)
            train('0, 0);

        train('0, 1);
        lookup('0, 0, "00 to 01 after lower saturation");

        train('0, 1);
        lookup('0, 1, "01 to 10 after lower saturation");

        // Train a different entry while looking up entry zero.
        lookup('0, 1, "Entry zero before independent update");
        train(LAST_INDEX, 0);
        check_prediction(1, "Unrelated update preserves lookup");
        lookup(LAST_INDEX, 0, "Last entry trained independently");

        // Confirm every other entry is still weakly not taken.
        // One taken update should make each predict taken.
        for (int i = 1; i < ENTRY_COUNT - 1; i++) begin
            train(INDEX_WIDTH'(i), 1);
            lookup(INDEX_WIDTH'(i), 1, "Independent entry update");
        end

        // Updates must be ignored while update_enable is zero.
        @(negedge clk);
        lookup_index = LAST_INDEX;
        update_index = LAST_INDEX;
        actual_taken = 1;
        update_enable = 0;

        repeat (3) @(posedge clk);
        #1;
        check_prediction(0, "Disabled updates hold at 00");

        train(LAST_INDEX, 1);
        lookup(LAST_INDEX, 0, "First enabled update reaches 01");

        // Same-entry lookup observes old state before the edge,
        // then the new state after the update settles.
        @(negedge clk);
        update_index = LAST_INDEX;
        actual_taken = 1;
        update_enable = 1;

        #1;
        check_prediction(0, "Prediction before update edge");

        @(posedge clk);
        #1;
        check_prediction(1, "Prediction after update edge");

        @(negedge clk);
        update_enable = 0;

        // Reset must restore trained entries, not just initialize once.
        reset_table();
        check_all_not_taken();

        train(LAST_INDEX, 1);
        lookup(LAST_INDEX, 1, "Reset restored 01");

        $display(
            "PASS PHT: INDEX_WIDTH=%0d entries=%0d checks=%0d",
            INDEX_WIDTH,
            ENTRY_COUNT,
            checks
        );

        $finish;
    end

    initial begin
        #100000;
        $fatal(1, "PHT testbench timeout");
    end

endmodule