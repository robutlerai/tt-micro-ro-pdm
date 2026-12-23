## How it works

Three small functions share this micro tile: a ring oscillator, a pattern generator with a signature register, and a DAC (digital-to-analog converter).

**Ring oscillator.** A NAND2 gate and 30 inverters form a 31-stage ring. `RO_EN` (ui[3]) is the NAND's second input, so the ring runs only while it is high and rests with its output high. The ring drives a chain of 14 toggle flip-flops: the first six divide its frequency by 64, and the next eight count the rising edges of the divided output. The count is not synchronised to `clk`, so stop the ring before reading it. The count over a known enable time gives the ring frequency, which tracks process, voltage and temperature on this die.

**Pattern generator and signature.** An 8-bit LFSR (polynomial x^8 + x^6 + x^5 + x^4 + 1, reset value 0xE1) steps once per clock while `STEP` (ui[4]) is high in modes 0 to 2. It visits all 255 non-zero values before it repeats. Each step, an 8-bit MISR (polynomial x^8 + x^4 + x^3 + x^2 + 1, reset value 0x00) shifts and XORs in the LFSR value. After a known number of steps from reset, both registers hold known values, which checks the logic and the clock.

**DAC.** A first-order sigma-delta modulator turns the 8-bit value X into a 1-bit stream whose density of ones is X / 256: on every clock an 8-bit accumulator adds X, and its carry is the PDM (pulse-density modulation) output. Over any 256 consecutive clocks there are exactly X ones, spread as evenly as possible, so an RC low-pass filter turns the stream into a voltage of about X / 256 of the output high level. The DAC runs on every clock whatever the mode.

**X is the LFSR register.** Both shift left one bit per step. In mode 3, each clock with `STEP` high shifts `XIN` (ui[7]) into the register instead of the LFSR feedback, so eight such clocks load X, most significant bit first. Mode 1 reads X back. Sharing one register is what fits the three functions and an 8-bit DAC into one micro tile. While the LFSR steps in modes 0 to 2, the DAC converts the changing LFSR value.

`MODE` (ui[1:0]) selects what `uo_out` shows and what `STEP` does:

| MODE | uo_out | STEP (each clock while high) |
|---|---|---|
| 0 | ring oscillator count | steps the LFSR and MISR |
| 1 | LFSR, which is also X | steps the LFSR and MISR |
| 2 | MISR | steps the LFSR and MISR |
| 3 | uo[0] PDM, uo[1] PDM inverted, uo[6:2] = 10101, uo[7] divided ring output (frequency / 64) | shifts XIN into X; the MISR holds |

## How to test

1. Hold `rst_n` low for a few clocks, then release it. Set mode 3: uo[6:2] reads 10101, and uo[1] is always the inverse of uo[0] (the DAC already runs on the reset value of X, 0xE1). In mode 0 and mode 2 `uo_out` reads 0; in mode 1 it reads 0xE1.
2. **Signature.** In mode 1, set `STEP` high for exactly N clocks, then low, and read the LFSR (mode 1) and MISR (mode 2). Expected values from reset:

   | Steps | LFSR | MISR |
   |---|---|---|
   | 1 | 0xC2 | 0xE1 |
   | 10 | 0xE3 | 0x28 |
   | 100 | 0xF6 | 0x33 |
   | 300 | 0x03 | 0x79 |
   | 1000 | 0xE5 | 0x63 |

   The values do not depend on the clock frequency.
3. **Ring frequency.** Reset, set mode 0, raise `RO_EN` for a measured time T, lower it, and read the count C. The ring frequency is about 64 x C / T. Keep T short enough that C stays below 256 (the count wraps). As a starting point, try T = 10 us and adjust. Alternatively, set mode 3 with `RO_EN` high and measure uo[7] with a frequency counter or oscilloscope: it runs at the ring frequency / 64.
4. **DAC.** Set mode 3, then for each bit of X from the most significant: put the bit on ui[7] and hold `STEP` high for one clock. After eight bits, set `STEP` low (mode 1 shows X). Count the clocks with uo[0] high over any 256 consecutive clocks: the count equals X. As a DAC, connect a resistor from uo[0] to a capacitor to ground and measure the capacitor voltage with a high-impedance meter. It settles at about V_OH x X / 256, where V_OH is the output high level of the pin (3.3 V on the Tiny Tapeout demo board). With 10 kOhm and 100 nF at a 10 MHz clock the ripple is about 0.3 mV at worst (X = 1 or 255, one pulse per 25.6 us); values near X = 128 toggle every clock and give almost no ripple. Stay in mode 3 while converting: stepping the LFSR in modes 0 to 2 changes X.

## External hardware

None required for the ring oscillator and the signature. A frequency counter or oscilloscope on uo[7] is optional. For the DAC: one resistor and one capacitor (values above) and a voltmeter or oscilloscope.

## Results

Designed with REDA on Robutler (https://robutler.ai). Yosys reads the Verilog and turns it into logic; from there on, logic
optimisation and mapping, floorplan, power grid, placement, clock tree, routing and DRC are REDA's own (sky130A,
sky130_fd_sc_hd cells), and the GDS is as it came out of REDA. Tiny Tapeout's precheck is Tiny Tapeout's own.

| Check | Result |
|---|---|
| cocotb tests, RTL | 5 of 5 pass (reset values; LFSR and MISR after 1, 10, 100, 300 and 1000 steps; ones per 256 clocks equal X for X = 0, 1, 64, 128, 200, 255; pulse spread at X = 128 and 64; ring count) |
| cocotb tests, gate-level netlist of REDA's layout | 5 of 5 pass (the running ring oscillator is checked at RTL only, see below) |
| Tiny Tapeout precheck (tt-support-tools 21568ef7, local run) | pass, 17 checks, 0 failures, 0 errors; Magic DRC count 0 |
| DRC (REDA) | No findings: all 436 checks of our rule set that apply were evaluated on the published layout. 292 of them had nothing to judge there, and two are judged by our own reading of the manual (difftap.2a and licon.16). 45 rules of the manual have no check in our set; guidelines and rules for other processes are not counted |
| LVS (magic, netgen) | The published layout matches the published netlist, compared down to transistors. Well taps and fill cells have no transistor and are not part of this comparison |
| Routing | 228 of 228 nets, top layer met3, antenna clean |
| Timing (REDA), typical corner, extracted parasitics with crosstalk | not proven: we have found no record of the run. Crosstalk from the running ring oscillator was not judged |

Timing was run at the typical corner only. With the inputs changing exactly at the clock edge, 25 paths from the input pins
(the reset input among them) miss hold by up to 0.206 ns in the same run, of which we have found no record; Tiny Tapeout's
standard flow assumes an input delay of 20 % of the clock period, under which they pass. The ring oscillator is cut at one gate input for timing and is not timed as an
oscillator.

| Area | Value |
|---|---|
| Die (micro tile) | 70.38 x 51.68 um (3,637 um2), core 64.86 x 46.24 um (2,999 um2), 17 rows |
| Standard cells | 212 after synthesis; 444 placed instances with taps, decaps and fill; logic, flops and clock buffers 1,984 um2, 66.2 % of the core |
| Flip-flops | 39 (6 divider, 8 ring count, 8 LFSR and X, 8 MISR, 8 accumulator, 1 PDM) |
| Ring oscillator | 1 nand2_1 and 30 inv_1 cells, kept as instantiated |
| Power grid | met2 VPWR and VGND pairs at each end of the core, four met3 stripes as the power pins |

The gate-level simulation cannot run the ring oscillator: the cell models give logic cells zero delay, so an enabled ring
never lets simulated time advance. The gate-level test checks the stopped ring and the readout; the RTL test checks the
running ring with a delay model. The ring frequency is known only from a measurement on the chip. The DAC ripple figures
are calculated from the pulse spacing at a 10 MHz clock, not measured.

## Figures

![ro pdm layout](images/ro-pdm-layout.png)

*Layout of the micro tile (70.38 x 51.68 um) as REDA made it, all layers, rendered with KLayout from gds/tt_um_robutler_ro_pdm.gds.*
