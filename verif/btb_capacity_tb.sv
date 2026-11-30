module btb_capacity_tb #(
    parameter int ENTRIES = 256
);
    timeunit 1ns;
    timeprecision 1ps;
    localparam int INDEX_BITS = $clog2(ENTRIES);
    localparam int TAG_BITS = 32 - INDEX_BITS - 2;
    localparam logic [31:0] BASE = 32'h01000000;
    logic clk = 0, rst = 1, update_en = 0;
    logic [31:0] lookup_pc = 0, update_pc = 0, update_target = 0;
    logic hit;
    logic [31:0] target;
    logic [ENTRIES-1:0] model_valid = '0;
    logic [31:0] model_pc [0:ENTRIES-1];
    logic [31:0] model_target [0:ENTRIES-1];
    logic [31:0] rng = 32'h4201beef;
    int steps = 0;
    btb #(.AWIDTH(32), .ENTRIES(ENTRIES)) dut (
        .clk(clk), .rst(rst), .lookup_pc_i(lookup_pc),
        .hit_o(hit), .target_o(target), .update_en_i(update_en),
        .update_pc_i(update_pc), .update_target_i(update_target)
    );
    always #5 clk = ~clk;

    task automatic check_lookup;
        int unsigned index_value;
        bit expected_hit;
        index_value = (lookup_pc / 4) % ENTRIES;
        expected_hit = model_valid[index_value] &&
                       model_pc[index_value] == (lookup_pc & 32'hfffffffc);
        if (hit !== expected_hit ||
            target !== (expected_hit ? model_target[index_value] : 32'd0))
            $fatal(1, "BTB lookup mismatch at step %0d PC=%h", steps, lookup_pc);
    endtask

    task automatic step(input bit reset_value, input bit enable_value,
                        input logic [31:0] write_pc, write_target, read_pc);
        int unsigned index_value;
        @(negedge clk);
        rst = reset_value;
        update_en = enable_value;
        update_pc = write_pc;
        update_target = write_target;
        lookup_pc = read_pc;
        #1;
        if (!reset_value) check_lookup();
        @(posedge clk);
        if (reset_value) begin
            model_valid = '0;
            for (int i = 0; i < ENTRIES; i++) begin
                model_pc[i] = 0;
                model_target[i] = 0;
            end
        end else if (enable_value) begin
            index_value = (write_pc / 4) % ENTRIES;
            model_valid[index_value] = 1;
            model_pc[index_value] = write_pc & 32'hfffffffc;
            model_target[index_value] = write_target;
        end
        #1;
        check_lookup();
        for (int i = 0; i < ENTRIES; i++) begin
            if (dut.valid[i] !== model_valid[i] ||
                dut.tags[i] !== TAG_BITS'(model_pc[i] / (4 * ENTRIES)) ||
                dut.targets[i] !== model_target[i])
                $fatal(1, "BTB entry mismatch: step=%0d entry=%0d", steps, i);
        end
        steps++;
    endtask

    initial begin
        // Same-index/different-tag PCs; an independent entry is one word away.
        step(1, 1, BASE + 256, BASE + 2048, BASE + 256);
        step(0, 0, BASE + 256, BASE + 2048, BASE + 256);
        step(0, 1, BASE + 256, BASE + 2048, BASE + 256);
        step(0, 0, BASE + 256 + 4 * ENTRIES, BASE + 2304, BASE + 256);
        step(0, 0, 0, 0, BASE + 256 + 4 * ENTRIES);
        step(0, 1, BASE + 256 + 4 * ENTRIES, BASE + 2304, BASE + 256);
        step(0, 0, 0, 0, BASE + 256 + 4 * ENTRIES);
        step(0, 1, BASE + 256 + 4 * ENTRIES, BASE + 2308, BASE + 256 + 4 * ENTRIES);
        step(0, 1, BASE + 260, BASE + 2560, BASE + 256 + 4 * ENTRIES);
        step(0, 0, 0, 0, BASE + 260);
        step(1, 0, 0, 0, BASE + 256 + 4 * ENTRIES);
        step(0, 0, 0, 0, BASE + 260);
        // Exercise every slot, then replace every slot with a new tag.
        for (int i = 0; i < ENTRIES; i++)
            step(0, 1, BASE + 4 * i, BASE + 8192 + 8 * i, BASE + 4 * i);
        for (int i = 0; i < ENTRIES; i++) begin
            step(0, 1, BASE + 4 * (i + ENTRIES), BASE + 16384 + 8 * i, BASE + 4 * i);
            step(0, 0, 0, 0, BASE + 4 * (i + ENTRIES));
        end
        // Mixed lookup/update PCs, disabled writes, collisions and reset.
        for (int i = 0; i < 512; i++) begin
            rng ^= rng << 13;
            rng ^= rng >> 17;
            rng ^= rng << 5;
            step(i == 255, rng[0],
                 BASE + 4 * ((rng >> 3) % (4 * ENTRIES)),
                 BASE + (rng & 32'h00000ffc),
                 BASE + 4 * ((rng >> 16) % (4 * ENTRIES)));
        end
        $display("PASS BTB entries=%0d index_bits=%0d tag_bits=%0d steps=%0d",
                 ENTRIES, INDEX_BITS, TAG_BITS, steps);
        $finish;
    end
endmodule
