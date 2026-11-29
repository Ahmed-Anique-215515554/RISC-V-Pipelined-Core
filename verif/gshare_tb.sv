module gshare_tb;
    parameter int INDEX_WIDTH = 8;
    parameter int HISTORY_WIDTH = INDEX_WIDTH;
    localparam int ENTRIES = 1 << INDEX_WIDTH;
    timeunit 1ns;
    timeprecision 1ps;
    logic clk = 0, reset = 1, update_enable_i = 0, actual_taken_i = 0;
    logic [INDEX_WIDTH-1:0] pc_i = '0, update_index_i = '0;
    logic [INDEX_WIDTH-1:0] lookup_index_o;
    logic [HISTORY_WIDTH-1:0] history_o;
    logic predict_taken_o;
    logic [1:0] model [0:ENTRIES-1];
    logic [HISTORY_WIDTH-1:0] history_model = '0;
    logic [INDEX_WIDTH-1:0] saved_index;
    logic [31:0] rng = 32'h4101beef;
    int checks = 0;
    gshare #(.INDEX_WIDTH(INDEX_WIDTH), .HISTORY_WIDTH(HISTORY_WIDTH)) dut (.*);
    always #5 clk = ~clk;

    task automatic step(input bit rst, input bit enable,
                        input logic [INDEX_WIDTH-1:0] index_value,
                        input bit taken, input logic [INDEX_WIDTH-1:0] pc_value);
        @(negedge clk);
        reset = rst;
        update_enable_i = enable;
        update_index_i = index_value;
        actual_taken_i = taken;
        pc_i = pc_value;
        #1;
        if (!rst && (lookup_index_o !== (pc_i ^ INDEX_WIDTH'(history_model)) ||
                     predict_taken_o !== model[pc_i ^ INDEX_WIDTH'(history_model)][1]))
            $fatal(1, "Pre-edge lookup mismatch");
        @(posedge clk);
        if (rst) begin
            history_model = '0;
            for (int i = 0; i < ENTRIES; i++) model[i] = 2'b01;
        end
        else if (enable) begin
            if (taken && model[index_value] != 2'b11) model[index_value]++;
            if (!taken && model[index_value] != 2'b00) model[index_value]--;
            history_model = (history_model << 1) | HISTORY_WIDTH'(taken);
        end
        #1;
        if (history_o !== history_model || lookup_index_o !== (pc_i ^ INDEX_WIDTH'(history_model)) ||
            predict_taken_o !== model[pc_i ^ INDEX_WIDTH'(history_model)][1])
            $fatal(1, "Post-edge lookup/history mismatch");
        for (int i = 0; i < ENTRIES; i++) begin
            if (dut.pht_table.counters[i] !== model[i])
                $fatal(1, "Wrong counter trained: index %0d", i);
        end
        checks++;
    endtask

    initial begin
        step(1, 1, '0, 1, '0); // Reset wins over training.
        step(0, 0, '0, 0, INDEX_WIDTH'(9));
        saved_index = lookup_index_o;
        step(0, 1, INDEX_WIDTH'(3), 1, INDEX_WIDTH'(9)); // Another branch changes GHR.
        step(0, 1, saved_index, 1, INDEX_WIDTH'(9)); // Train original saved entry.
        for (int i = 0; i < 5; i++) step(0, 1, saved_index, 1, '0);
        for (int i = 0; i < 7; i++) step(0, 1, saved_index, 0, '0);
        // Force history wraparound and independently check its finite mask,
        // zero-extension into the PC index, disabled update, and reset priority.
        for (int i = 0; i < HISTORY_WIDTH + 2; i++)
            step(0, 1, saved_index, 1, INDEX_WIDTH'(ENTRIES - 1));
        if (history_o !== {HISTORY_WIDTH{1'b1}} ||
            lookup_index_o !== INDEX_WIDTH'((ENTRIES - 1) ^ ((1 << HISTORY_WIDTH) - 1)))
            $fatal(1, "History wraparound/zero-extension mismatch");
        step(0, 0, '0, 0, INDEX_WIDTH'(ENTRIES - 1));
        step(1, 1, '0, 1, '0);
        for (int i = 0; i < 500; i++) begin
            rng ^= rng << 13;
            rng ^= rng >> 17;
            rng ^= rng << 5;
            step(i == 249, rng[0], INDEX_WIDTH'(rng >> 8), rng[1], INDEX_WIDTH'(rng >> 16));
        end
        $display("PASS gshare index_width=%0d history_width=%0d steps=%0d",
                 INDEX_WIDTH, HISTORY_WIDTH, checks);
        $finish;
    end
endmodule
