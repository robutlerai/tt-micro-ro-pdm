/*
 * Copyright (c) 2026 Robutler
 * SPDX-License-Identifier: Apache-2.0
 *
 * Test-structure and DAC micro tile, three functions in one tile:
 *   - an enable-gated ring oscillator (one NAND2 plus 30 inverters, 31 inverting stages), divided by 64 and counted by a
 *     14-flop ripple chain: the upper 8 flops are the count of (oscillator / 64) edges, read on uo_out after the oscillator
 *     is stopped;
 *   - an 8-bit LFSR pattern generator (x^8 + x^6 + x^5 + x^4 + 1, seed 0xE1) and an 8-bit MISR (x^8 + x^4 + x^3 + x^2 + 1, a
 *     different polynomial: on the LFSR's own polynomial the MISR cancels to 0 every second step) that compacts the LFSR byte
 *     every step, so a known number of steps gives a known signature;
 *   - a first-order sigma-delta (pulse-density) DAC: each clock an 8-bit accumulator adds X and its carry is the PDM output,
 *     whose average is X / 256 of VDD.
 *
 * X IS THE LFSR REGISTER. Both shift left one bit per step; in mode 3 the bit shifted in is ui_in[7] instead of the LFSR
 * feedback, so eight steps in mode 3 load X, MSB first. Sharing the register is what fits the three functions and an 8-bit
 * DAC into one micro tile: a separate X register with its own load path did not fit (130 % utilisation).
 *
 * ui_in[1:0] select the mode, ui_in[3] runs the oscillator, ui_in[4] is STEP (one step per clock while high), ui_in[7] is the
 * serial data for X. The DAC runs on every clock whatever the mode. docs/info.md lists the modes and the expected values.
 */

`default_nettype none

module tt_um_robutler_ro_pdm (
    input  wire [7:0] ui_in,   // Dedicated inputs
    output wire [7:0] uo_out,  // Dedicated outputs
    input  wire       clk,     // clock
    input  wire       rst_n    // reset_n - low to reset
);

  wire [1:0] mode  = ui_in[1:0];
  wire       ro_en = ui_in[3];
  wire       step  = ui_in[4];
  wire       xin   = ui_in[7];

  // ---------------------------------------------------------------- ring oscillator and its ripple counter
  wire ro_clk;
  ring_osc #(.INVERTERS(30)) u_ro (
      .en (ro_en),
      .out(ro_clk)
  );

  // 14 toggle flops: q[5:0] divide by 64 (only q[0] sees the full oscillator frequency), q[13:6] count rising edges of q[5].
  // Read the count after ro_en is low again: the chain is not synchronised to clk.
  // Each flop is its own register (one vector driven from 14 clock domains is refused by the linter).
  wire [13:0] q;
  genvar k;
  generate
    for (k = 0; k < 14; k = k + 1) begin : g_rip
      reg r;
      assign q[k] = r;
      if (k == 0) begin : g_osc         // the first flop toggles on every rising edge of the oscillator
        always @(posedge ro_clk or negedge rst_n)
          if (!rst_n) r <= 1'b0;
          else        r <= ~r;
      end else if (k == 6) begin : g_up // the counter's first bit toggles on the RISING edge of the divided output
        always @(posedge q[k-1] or negedge rst_n)
          if (!rst_n) r <= 1'b0;
          else        r <= ~r;
      end else begin : g_dn
        always @(negedge q[k-1] or negedge rst_n)
          if (!rst_n) r <= 1'b0;
          else        r <= ~r;
      end
    end
  endgenerate
  wire       ro_div = q[5];
  wire [7:0] ro_cnt = q[13:6];

  // ---------------------------------------------------------------- LFSR (= X) and MISR
  reg [7:0] lfsr, misr;
  wire lfsr_fb = lfsr[7] ^ lfsr[5] ^ lfsr[4] ^ lfsr[3];
  wire misr_fb = misr[7] ^ misr[3] ^ misr[2] ^ misr[1];
  wire load    = (mode == 2'd3);

  always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      lfsr <= 8'hE1;
      misr <= 8'h00;
    end else if (step) begin
      lfsr <= {lfsr[6:0], load ? xin : lfsr_fb};
      if (!load) misr <= {misr[6:0], misr_fb} ^ lfsr;
    end
  end

  // ---------------------------------------------------------------- DAC
  reg [7:0] acc;
  reg       pdm;
  wire [8:0] sum = {1'b0, acc} + {1'b0, lfsr};

  always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      acc <= 8'd0;
      pdm <= 1'b0;
    end else begin
      acc <= sum[7:0];
      pdm <= sum[8];
    end
  end

  // ---------------------------------------------------------------- readout
  reg [7:0] out;
  always @(*) begin
    case (mode)
      2'd0:    out = ro_cnt;
      2'd1:    out = lfsr;
      2'd2:    out = misr;
      default: out = {ro_div, 5'b10101, ~pdm, pdm};
    endcase
  end
  assign uo_out = out;

endmodule

// Enable-gated ring oscillator. In silicon: a NAND2 (the enable) and INVERTERS inverters from the sky130
// library, instantiated by name so synthesis cannot fold the loop. In the RTL testbench (test/Makefile
// defines RO_SIM_MODEL) a delay model stands in, since a zero-delay loop cannot be simulated. The gate-level test
// runs the real cells.
module ring_osc #(
    parameter INVERTERS = 30   // even, so NAND2 plus INVERTERS is an odd number of inversions
) (
    input  wire en,
    output wire out
);
`ifdef RO_SIM_MODEL
  reg q = 1'b1;
  always begin
    #3.1;
    q = en ? ~q : 1'b1;
  end
  assign out = q;
`else
  wire [INVERTERS:0] n;
  (* keep *) sky130_fd_sc_hd__nand2_1 u_nand (
      .A(en),
      .B(n[INVERTERS]),
      .Y(n[0])
  );
  genvar i;
  generate
    for (i = 1; i <= INVERTERS; i = i + 1) begin : g_inv
      (* keep *) sky130_fd_sc_hd__inv_1 u_inv (
          .A(n[i-1]),
          .Y(n[i])
      );
    end
  endgenerate
  assign out = n[INVERTERS];
`endif
endmodule
