// Tournament direction predictor
// INDEX_BITS selects 2**INDEX_BITS entries; 1 <= INDEX_BITS <= AWIDTH-2
module predictor #(
    parameter int AWIDTH = 32,
    parameter int INDEX_BITS = 6
) (
    input  logic              clk,
    input  logic              rst,
    input  logic [AWIDTH-1:0] lookup_pc_i,
    input  logic              bimodal_taken_i,
    input  logic              gshare_taken_i,
    output logic              predicted_taken_o,

    // Feedback from one resolved conditional branch. Both component
    // predictions must be the ones originally made for update_pc_i
    input  logic              update_valid_i,
    input  logic [AWIDTH-1:0] update_pc_i,
    input  logic              update_bimodal_taken_i,
    input  logic              update_gshare_taken_i,
    input  logic              actual_taken_i
);
    localparam int ENTRIES = 2**INDEX_BITS;
    logic [1:0] preference [0:ENTRIES-1];
    logic [INDEX_BITS-1:0] lookup_index, update_index;

    assign lookup_index = lookup_pc_i[INDEX_BITS+1:2];
    assign update_index = update_pc_i[INDEX_BITS+1:2];
    assign predicted_taken_o = preference[lookup_index][1]
                             ? gshare_taken_i : bimodal_taken_i;

    always_ff @(posedge clk) begin
        if (rst) begin
            for (int i = 0; i < ENTRIES; i++)
                preference[i] <= 2'b01;  // weakly prefer bimodal
        end else if (update_valid_i && (update_bimodal_taken_i != update_gshare_taken_i)) begin
            if (update_gshare_taken_i == actual_taken_i) begin
                if (preference[update_index] != 2'b11)
                    preference[update_index] <= preference[update_index] + 2'd1;
            end else if (preference[update_index] != 2'b00) begin
                preference[update_index] <= preference[update_index] - 2'd1;
            end
        end
    end
endmodule