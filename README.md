![](../../workflows/gds/badge.svg) ![](../../workflows/docs/badge.svg) ![](../../workflows/test/badge.svg)

# Ring oscillator, LFSR/MISR and PDM DAC

A Tiny Tapeout micro tile with three functions: an enable-gated 31-stage ring oscillator with a divide-by-64 output and an 8-bit edge counter, an 8-bit LFSR pattern generator with an 8-bit MISR signature, and an 8-bit sigma-delta PDM DAC. Expected values are in the datasheet.

Designed with REDA on Robutler (https://robutler.ai). The layout is REDA's own and is submitted as a custom GDS.

- Datasheet: [docs/info.md](docs/info.md)
- Design: [src/project.v](src/project.v)
- Tests (cocotb, RTL and gate level): [test/](test/)

Tile size: micro (clk, rst_n, ui_in and uo_out only). Shuttle: Tiny Tapeout SKY 26e.

## Running the tests

```sh
cd test
pip install -r requirements.txt
make            # RTL
```

The gate-level test runs locally on REDA's netlist: `cp ../gl/tt_um_robutler_ro_pdm.v gate_level_netlist.v && make GATES=yes` (needs `PDK_ROOT` with sky130A).

## About Tiny Tapeout

Tiny Tapeout makes it easy and cheap to get small digital and analog designs manufactured on a real chip. See https://tinytapeout.com.
