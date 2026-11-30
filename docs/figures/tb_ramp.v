`default_nettype none
`timescale 1ns / 1ps
// tb_ramp.v: REDA's Digital · logic run of MCPU8 DAC at a 400 kHz clock. The bench plays the demo board (reset, then the
// memory over the pins) with the ramp program of the datasheet's test 4: it adds 0x20 to a byte and stores it to 63 (the
// DAC) until it wraps. It prints every change of uo[7] ("UO7 <ns> <level>"), which REDA's SPICE run of the filter reads.
module tb ();
  initial begin
    $dumpfile("tb.fst");
    $dumpvars(0, tb.user_project);
  end
  reg clk = 0, rst_n = 0;
  reg [7:0] ui_in = 0;
  wire [7:0] uo_out;
  tt_um_robutler_mcpu8dac user_project (.ui_in(ui_in), .uo_out(uo_out), .clk(clk), .rst_n(rst_n));
  always #1250 clk = ~clk;
  reg [7:0] mem [0:63];
  reg [5:0] a;
  reg wr;
  reg [6:0] acc_lo;
  reg [7:0] loads [0:15];
  integer i, nl = 0, errors = 0;
  always @(uo_out[7]) if (rst_n) $display("UO7 %0d %0d", $time, uo_out[7]);
  initial begin
    for (i = 0; i < 64; i = i + 1) mem[i] = 8'h00;
    mem[0] = 8'h3E; mem[1] = 8'h60; mem[2] = 8'h61; mem[3] = 8'hA0; mem[4] = 8'hBF; mem[5] = 8'hC0; mem[6] = 8'hC7; mem[7] = 8'hC7;
    mem[8'h20] = 8'h00; mem[8'h21] = 8'h20; mem[8'h3D] = 8'h00; mem[8'h3E] = 8'hFF; mem[8'h3F] = 8'h01;
    repeat (3) @(posedge clk);
    @(negedge clk) rst_n = 1;
    $display("UO7 %0d %0d", $time, uo_out[7]);
    while ($time < 560000) begin
      a = uo_out[5:0]; wr = uo_out[6]; ui_in = mem[a];
      @(negedge clk) acc_lo = uo_out[6:0];
      @(negedge clk) if (wr) begin mem[a] = {uo_out[0], acc_lo}; if (a == 63 && nl < 16) begin loads[nl] = mem[a]; nl = nl + 1; end @(negedge clk); end
    end
    if (nl != 8) errors = errors + 1;
    for (i = 0; i < 8 && i < nl; i = i + 1) if (loads[i] !== ((i + 1) * 32) % 256) errors = errors + 1;
    if (errors == 0) $display("RESULT PASS: the DAC took 20 40 60 80 A0 C0 E0 00 from the ramp program");
    else $display("RESULT FAIL, %0d errors", errors);
    $finish;
  end
endmodule
