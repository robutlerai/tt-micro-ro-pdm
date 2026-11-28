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

Designed on Robutler (https://robutler.ai). The layout is made by Tiny Tapeout's standard flow (LibreLane 3.0.14, sky130A,
sky130_fd_sc_hd cells).

| Check | Result |
|---|---|
| cocotb tests, RTL | 5 of 5 pass (reset values; LFSR and MISR after 1, 10, 100, 300 and 1000 steps; ones per 256 clocks equal X for X = 0, 1, 64, 128, 200, 255; pulse spread at X = 128 and 64; ring count) |
| cocotb tests, gate-level netlist after layout | 5 of 5 pass (the running ring oscillator is checked at RTL only, see below) |
| Tiny Tapeout precheck (tt-support-tools, local run) | pass, 17 checks, 0 failures, 0 errors |
| Magic DRC / LVS / antenna | 0 / 0 / 0 errors |
| Setup slack, 20 ns clock constraint | +7.64 ns worst (ss, 100 C, 1.60 V); +9.67 ns (tt, 25 C, 1.80 V); +10.47 ns (ff, -40 C, 1.95 V) |
| Hold slack | +0.108 ns worst (ff, -40 C, 1.95 V); +0.32 ns (tt, 25 C, 1.80 V); +0.88 ns (ss, 100 C, 1.60 V) |

| Area | Value |
|---|---|
| Die (micro tile) | 70.38 x 51.68 um (3,637 um2), core 2,999 um2 |
| Standard cells | 259 placed, 2,650 um2, 88.4 % of the core |
| Flip-flops | 39 (6 divider, 8 ring count, 8 LFSR and X, 8 MISR, 8 accumulator, 1 PDM) |
| Ring oscillator | 1 nand2_1 and 30 inv_1 cells, kept as instantiated |

The gate-level simulation cannot run the ring oscillator: the cell models give logic cells zero delay, so an enabled ring
never lets simulated time advance. The gate-level test checks the stopped ring and the readout; the RTL test checks the
running ring with a delay model. The ring frequency is known only from a measurement on the chip. The DAC ripple figures
are calculated from the pulse spacing at a 10 MHz clock, not measured.

## Figures

![ro pdm layout](images/ro-pdm-layout.png)

*Layout of the micro tile (70.38 x 51.68 um), rendered by Tiny Tapeout's flow (LibreLane 3.0.14) on a local run of the same sources.*
