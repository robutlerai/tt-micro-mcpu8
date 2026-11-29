/*
 * SPDX-FileCopyrightText: © 2026 Robutler
 * SPDX-License-Identifier: Apache-2.0
 *
 * tt_um_robutler_mcpu8dac: an 8-bit accumulator CPU with a sigma-delta DAC on a Tiny Tapeout micro tile (clk, rst_n, ui_in,
 * uo_out only).
 *
 * The CPU is MCPU by Tim Böscke (cpldcpu): four instructions, NOR, ADD, STA and JCC, an 8-bit accumulator with a carry
 * flag, a 6-bit program counter and 64 bytes of memory that hold both the program and its data. This file is a modified
 * version of mcpu6bit from https://github.com/cpldcpu/tinytapeout_mcpu6bit (Apache-2.0), see NOTICE. Changes made here:
 *   - widths back to the original MCPU's: 8-bit accumulator and data, 6-bit address and program counter;
 *   - a two-phase bus with a phase flip-flop: the outputs are selected by a register, never by the clock, so every path
 *     out of the tile is a flip-flop output. The CPU steps on every second clock edge (every third for a store);
 *   - a first-order sigma-delta DAC: STA 63 also loads its 8-bit value, and its pulse-density output has a pin of its
 *     own, uo[7], in every phase. The bus moves to uo[6:0]; the carry flag is no longer on a pin, and a store takes one
 *     more phase to show acc[7].
 *
 * The memory sits outside the chip, in whatever drives the pins (on the Tiny Tapeout demo board, the RP2040). With the
 * clock low after each rising edge, uo[7] is the DAC output and uo[6:0] is the bus:
 *   address phase: uo[6:0] = {WR, A[5:0]}. The host puts mem[A] on ui.
 *   data phase:    uo[6:0] = acc[6:0].
 *   store phase, only when WR was 1: uo[0] = acc[7]. The host stores mem[A] = acc.
 * The CPU steps on the clock edge that ends the data phase, or the store phase of a store. After reset the first phase is
 * an address phase with A = 0. Loading a program is writing the host's 64-byte array and pulsing rst_n.
 *
 * Instruction byte: {op[1:0], a[5:0]}
 *   00 NOR a  acc = ~(acc | mem[a])
 *   01 ADD a  {C, acc} = acc + mem[a]
 *   10 STA a  mem[a] = acc; for a = 63 the DAC's value is also set to acc
 *   11 JCC a  if C == 0 jump to a, else C = 0
 *
 * DAC: every clock, {pdm, sig} <= sig + dac (9-bit sum; the carry is the output), so any 256 consecutive clocks hold
 * exactly dac ones on uo[7]. Reset clears dac, sig and pdm.
 */

`default_nettype none

module tt_um_robutler_mcpu8dac (
    input  wire       clk,
    input  wire       rst_n,
    input  wire [7:0] ui_in,
    output wire [7:0] uo_out
);

  reg [8:0] accumulator;  // [8] is the carry
  reg [5:0] adreg;
  reg [5:0] pc;
  reg [2:0] states;
  reg       ph;           // 0: address phase, 1: data phase (or store phase)
  reg       hi;           // store phase: shows acc[7] after the data phase of a store
  reg [7:0] dac;          // the DAC's value
  reg [7:0] sig;          // the sigma-delta accumulator
  reg       pdm;          // its carry: the output on uo[7]

  wire [7:0] data = ui_in;
  wire       wr = (states == 3'b001);  // STA: the address phase shows the target with WR set

  always @(posedge clk) begin
    if (!rst_n) begin
      adreg       <= 6'd0;
      states      <= 3'd0;
      accumulator <= 9'd0;
      pc          <= 6'd0;
      ph          <= 1'b0;
      hi          <= 1'b0;
      dac         <= 8'd0;
      sig         <= 8'd0;
      pdm         <= 1'b0;
    end else begin
      {pdm, sig} <= {1'b0, sig} + {1'b0, dac};   // the DAC runs on every clock
      if (!ph) ph <= 1'b1;
      else if (wr && !hi) hi <= 1'b1;            // a store: one more phase, for acc[7]
      else begin
        ph <= 1'b0;
        hi <= 1'b0;
        if (wr && &adreg) dac <= accumulator[7:0];  // STA 63 loads the DAC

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

  assign uo_out = {pdm, !ph ? {wr, adreg} : hi ? {6'd0, accumulator[7]} : accumulator[6:0]};

endmodule
