# SPDX-FileCopyrightText: © 2026 Robutler
# SPDX-License-Identifier: Apache-2.0
#
# Tests for tt_um_robutler_ro_pdm: the ring oscillator and its counter, the 8-bit LFSR and MISR, and the PDM and PWM DAC with
# its serial X load. The same tests run on the RTL (make) and on the hardened gate-level netlist (make GATES=yes).

import os

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, FallingEdge, Timer

GL = os.environ.get("GATES") == "yes"

TAPS = (7, 5, 4, 3)  # LFSR: x^8 + x^6 + x^5 + x^4 + 1
MTAPS = (7, 3, 2, 1)  # MISR: x^8 + x^4 + x^3 + x^2 + 1
SEED = 0xE1
M_RO, M_LFSR, M_MISR, M_DAC = 0, 1, 2, 3   # mode 3: DAC outputs, ID, divided ring; STEP loads X there
M_X = M_LFSR   # X is the LFSR register


def fb(v, taps=TAPS):
    b = 0
    for t in taps:
        b ^= (v >> t) & 1
    return b


def model(steps):
    """Reference LFSR and MISR after `steps` steps from reset."""
    lfsr, misr = SEED, 0
    for _ in range(steps):
        lfsr, misr = ((lfsr << 1) & 0xFF) | fb(lfsr), ((((misr << 1) & 0xFF) | fb(misr, MTAPS)) ^ lfsr)
    return lfsr, misr


def ui(mode=0, ro_en=0, step=0, xin=0):
    return (mode & 3) | (ro_en << 3) | (step << 4) | (xin << 7)


async def read8(dut, mode):
    dut.ui_in.value = ui(mode=mode)
    await Timer(1, unit="ns")
    return int(dut.uo_out.value)


async def reset(dut):
    cocotb.start_soon(Clock(dut.clk, 100, unit="ns").start())  # 10 MHz
    dut.ui_in.value = 0
    dut.rst_n.value = 0
    await ClockCycles(dut.clk, 5)
    dut.rst_n.value = 1
    await ClockCycles(dut.clk, 1)


async def load_x(dut, x):
    """Shift X in MSB first: mode 3, STEP high, XIN the bit, one clock per bit."""
    for i in range(7, -1, -1):
        await FallingEdge(dut.clk)
        dut.ui_in.value = ui(mode=M_DAC, step=1, xin=(x >> i) & 1)
    await FallingEdge(dut.clk)
    dut.ui_in.value = ui(mode=M_DAC)


async def wait_strobe(dut):
    while True:
        await FallingEdge(dut.clk)
        if int(dut.uo_out.value) & 0b100:
            return


@cocotb.test()
async def test_id_and_reset(dut):
    await reset(dut)
    assert (await read8(dut, M_DAC) >> 2) & 0x1F == 0x15, "mode 3 carries the ID 10101 on uo[6:2]"
    assert await read8(dut, M_LFSR) == SEED
    assert await read8(dut, M_MISR) == 0
    assert await read8(dut, M_RO) == 0
    assert await read8(dut, M_DAC) & 3 == 0b10, "PDM low, its inverse high, after reset"


@cocotb.test()
async def test_lfsr_misr(dut):
    await reset(dut)
    done = 0
    for n in (1, 10, 100, 300, 1000):
        assert n < 2 or model(n)[1] != 0, "the MISR must not cancel against the LFSR"
        await FallingEdge(dut.clk)
        dut.ui_in.value = ui(mode=M_LFSR, step=1)
        await ClockCycles(dut.clk, n - done)
        await FallingEdge(dut.clk)
        dut.ui_in.value = ui(mode=M_LFSR, step=0)
        done = n
        lfsr, misr = model(n)
        got_l, got_m = await read8(dut, M_LFSR), await read8(dut, M_MISR)
        dut._log.info(f"after {n} steps: LFSR {got_l:02X} (want {lfsr:02X}), MISR {got_m:02X} (want {misr:02X})")
        assert got_l == lfsr
        assert got_m == misr
    # an 8-bit maximal LFSR visits all 255 non-zero states and returns to the seed
    assert len({model(i)[0] for i in range(255)}) == 255
    assert model(255)[0] == SEED
    # STEP low holds both; STEP in mode 3 shifts XIN into the LFSR (it is X) and leaves the MISR
    await ClockCycles(dut.clk, 20)
    assert await read8(dut, M_LFSR) == model(1000)[0]
    await load_x(dut, 0x5A)
    assert await read8(dut, M_LFSR) == 0x5A
    assert await read8(dut, M_MISR) == model(1000)[1]


@cocotb.test()
async def test_dac_density(dut):
    """Over any 256 consecutive clocks the PDM output is high exactly X times (the accumulator returns to where it was)."""
    await reset(dut)
    for x in (0, 1, 64, 128, 200, 255):
        await load_x(dut, x)
        assert await read8(dut, M_X) == x, "X reads back as loaded"
        dut.ui_in.value = ui(mode=M_DAC)
        await ClockCycles(dut.clk, 3)
        ones = 0
        for _ in range(256):
            await FallingEdge(dut.clk)
            v = int(dut.uo_out.value)
            ones += v & 1
            assert ((v >> 1) & 1) == 1 - (v & 1), "uo_out[1] is the inverse of uo_out[0]"
        dut._log.info(f"x={x}: PDM ones in 256 clocks {ones}")
        assert ones == x


@cocotb.test()
async def test_dac_spreads_pulses(dut):
    """For X = 128 the PDM output alternates every clock; for X = 64 it is high one clock in four."""
    await reset(dut)
    for x, period in ((128, 2), (64, 4)):
        await load_x(dut, x)
        dut.ui_in.value = ui(mode=M_DAC)
        await ClockCycles(dut.clk, 3)
        bits = []
        for _ in range(16):
            await FallingEdge(dut.clk)
            bits.append(int(dut.uo_out.value) & 1)
        assert sum(bits) == 16 // period and all(sum(bits[i:i + period]) == 1 for i in range(0, 16, period)), (x, bits)


@cocotb.test()
async def test_ring_oscillator(dut):
    await reset(dut)
    assert await read8(dut, M_RO) == 0
    if GL:
        # The sky130 gate models give combinational cells zero delay, so an enabled ring is a zero-delay loop that never lets
        # simulated time advance. At gate level, check only that the stopped ring and its counter rest; the running ring is
        # checked in the RTL test (delay model) and measured on silicon.
        await Timer(5, unit="us")
        assert await read8(dut, M_RO) == 0
        assert await read8(dut, M_DAC) >> 7 == 0  # the divided output rests low
        return
    dut.ui_in.value = ui(mode=M_RO, ro_en=1)
    await Timer(20, unit="us")
    dut.ui_in.value = ui(mode=M_RO, ro_en=0)
    await Timer(1, unit="us")
    c1 = await read8(dut, M_RO)
    dut._log.info(f"ring oscillator count after 20 us: {c1} (RTL model)")
    assert c1 > 0
    await Timer(5, unit="us")
    assert await read8(dut, M_RO) == c1, "a stopped oscillator holds its count"
    dut.ui_in.value = ui(mode=M_RO, ro_en=1)
    await Timer(20, unit="us")
    dut.ui_in.value = ui(mode=M_RO, ro_en=0)
    await Timer(1, unit="us")
    c2 = await read8(dut, M_RO)
    dut._log.info(f"after a second 20 us run: {c2}")
    assert c2 > c1
    # loading X with the DAC does not touch the ring's count: the functions are independent
    await load_x(dut, 3)
    assert await read8(dut, M_RO) == c2
