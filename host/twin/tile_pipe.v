// tile_pipe.v: MCPU8 DAC (RTL, or the gate-level netlist with GL defined) driven one rising clock edge per line of
// standard input: "<rst_n> <ui_in hex>". For each line it sets rst_n and ui_in, raises clk, waits 20 ns and prints
// uo_out in hex, then lowers clk. The twin harness (tilehost.rs) writes a line at each rising edge of GPIO 16.
`timescale 1ns / 1ps
`default_nettype none
module tile_pipe;
  reg clk = 0, rst_n = 0;
  reg [7:0] ui = 0;
  wire [7:0] uo;
`ifdef GL
  wire VPWR = 1'b1, VGND = 1'b0;
`endif
  tt_um_robutler_mcpu8dac dut (
`ifdef GL
      .VPWR(VPWR), .VGND(VGND),
`endif
      .clk(clk), .rst_n(rst_n), .ui_in(ui), .uo_out(uo));
  integer n, rr, uu;
  initial begin
    forever begin
      n = $fscanf(32'h8000_0000, "%d %h", rr, uu);  // no trailing \n: it would wait for the next line
      if (n != 2) $finish;
      rst_n = rr[0];
      ui = uu[7:0];
      #10 clk = 1;
      #20 $display("%h", uo);
      $fflush;
      #10 clk = 0;
      #10;
    end
  end
endmodule
