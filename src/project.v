/*
 * SPDX-FileCopyrightText: © 2026 Robutler
 * SPDX-License-Identifier: Apache-2.0
 *
 * tt_um_robutler_mcpu8: an 8-bit accumulator CPU on a Tiny Tapeout micro tile (clk, rst_n, ui_in, uo_out only).
 *
 * The CPU is MCPU by Tim Böscke (cpldcpu): four instructions, NOR, ADD, STA and JCC, an 8-bit accumulator with a carry
 * flag, a 6-bit program counter and 64 bytes of memory that hold both the program and its data. This file is a modified
 * version of mcpu6bit from https://github.com/cpldcpu/tinytapeout_mcpu6bit (Apache-2.0), see NOTICE. Changes made here:
 *   - widths back to the original MCPU's: 8-bit accumulator and data, 6-bit address and program counter;
 *   - a two-phase bus with a phase flip-flop: the outputs are selected by a register, never by the clock, so every path
 *     out of the tile is a flip-flop output. The CPU steps on every second clock edge;
 *   - the carry flag is shown on uo[6] during the address phase.
 *
 * The memory sits outside the chip, in whatever drives the pins (on the Tiny Tapeout demo board, the RP2040). With the
 * clock low after each rising edge:
 *   address phase (ph = 0): uo = {WR, C, A[5:0]}. The host puts mem[A] on ui.
 *   data phase    (ph = 1): uo = accumulator. If WR was 1 in the address phase, the host stores it: mem[A] = uo.
 * After reset the first phase is an address phase with A = 0. Loading a program is writing the host's 64-byte array and
 * pulsing rst_n.
 *
 * Instruction byte: {op[1:0], a[5:0]}
 *   00 NOR a  acc = ~(acc | mem[a])
 *   01 ADD a  {C, acc} = acc + mem[a]
 *   10 STA a  mem[a] = acc
 *   11 JCC a  if C == 0 jump to a, else C = 0
 */

`default_nettype none

module tt_um_robutler_mcpu8 (
    input  wire       clk,
    input  wire       rst_n,
    input  wire [7:0] ui_in,
    output wire [7:0] uo_out
);

  reg [8:0] accumulator;  // [8] is the carry
  reg [5:0] adreg;
  reg [5:0] pc;
  reg [2:0] states;
  reg       ph;           // 0: address phase, 1: data phase

  wire [7:0] data = ui_in;

  always @(posedge clk) begin
    if (!rst_n) begin
      adreg       <= 6'd0;
      states      <= 3'd0;
      accumulator <= 9'd0;
      pc          <= 6'd0;
      ph          <= 1'b0;
    end else begin
      ph <= ~ph;
      if (ph) begin
        // PC and address path
        if (~|states) begin
          pc    <= adreg + 1'b1;
          adreg <= data[5:0];
        end else begin
          adreg <= pc;
        end

        // ALU and data path
        case (states)
          3'b010:  accumulator      <= {1'b0, accumulator[7:0]} + {1'b0, data};  // ADD
          3'b011:  accumulator[7:0] <= ~(accumulator[7:0] | data);               // NOR
          3'b101:  accumulator[8]   <= 1'b0;                                     // JCC not taken: clear carry
          default: ;                                                             // fetch, STA, JCC taken
        endcase

        // State machine
        if (|states) states <= 3'd0;
        else if (&data[7:6] && accumulator[8]) states <= 3'b101;
        else states <= {1'b0, ~data[7:6]};
      end
    end
  end

  wire wr = (states == 3'b001);  // STA: the address phase shows the target with WR set

  assign uo_out = ph ? accumulator[7:0] : {wr, accumulator[8], adreg};

endmodule
