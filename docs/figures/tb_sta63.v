`default_nettype none
`timescale 1ns / 1ps
// tb_sta63.v: REDA's Digital · logic run of MCPU8 DAC. The bench plays the demo board: it holds rst_n low for three
// clocks, then serves the 64-byte memory over the pins (address phase: mem[A] onto ui_in; store phase: acc into mem[A]).
// The program is NOR 3E, ADD 20, STA 3F, JCC 04 with mem[0x20] = 0x80: the store to 63 loads the DAC with 0x80, and
// uo[7] then alternates. 10 MHz clock.
module tb ();
  initial begin
    $dumpfile("tb.fst");
    $dumpvars(0, tb.user_project);
  end
  reg clk = 0, rst_n = 0;
  reg [7:0] ui_in = 0;
  wire [7:0] uo_out;
  tt_um_robutler_mcpu8dac user_project (.ui_in(ui_in), .uo_out(uo_out), .clk(clk), .rst_n(rst_n));
  always #50 clk = ~clk;
  reg [7:0] mem [0:63];
  reg [5:0] a;
  reg wr;
  reg [6:0] acc_lo;
  integer i, errors = 0, ones = 0;
  initial begin
    for (i = 0; i < 64; i = i + 1) mem[i] = 8'h00;
    mem[0] = 8'h3E; mem[1] = 8'h60; mem[2] = 8'hBF; mem[3] = 8'hC4; mem[4] = 8'hC4;
    mem[8'h20] = 8'h80; mem[8'h3D] = 8'h00; mem[8'h3E] = 8'hFF; mem[8'h3F] = 8'h01;
    repeat (3) @(posedge clk);
    @(negedge clk) rst_n = 1;
    repeat (8) begin
      a = uo_out[5:0]; wr = uo_out[6]; ui_in = mem[a];
      @(negedge clk) acc_lo = uo_out[6:0];
      @(negedge clk) if (wr) begin mem[a] = {uo_out[0], acc_lo}; @(negedge clk); end
    end
    if (mem[63] !== 8'h80) begin errors = errors + 1; $display("mem[63] = %h, want 80", mem[63]); end
    for (i = 0; i < 8; i = i + 1) begin @(negedge clk) ones = ones + uo_out[7]; end
    if (ones !== 4) begin errors = errors + 1; $display("uo[7] high on %0d of 8 clocks, want 4", ones); end
    if (errors == 0) $display("RESULT PASS: mem[63] = 80 after STA 3F, uo[7] high on 4 of 8 clocks");
    else $display("RESULT FAIL, %0d errors", errors);
    $finish;
  end
endmodule
