"""Tests for tools/assembler.py. Run: python3 -m pytest tools/test_assembler.py"""
import struct
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from assembler import (AssemblerError, assemble, assemble_with_listing,
                       delay_cycles_expansion, delay_nops_expansion,
                       instr_cycles)

REPO = Path(__file__).resolve().parent.parent


def one(src, defines=None):
    words = assemble(src, defines)
    assert len(words) == 1, words
    return words[0]


# ---------------------------------------------------------------- golden ISA
@pytest.mark.parametrize("src,expected", [
    ("nop delay 31", 0x001F),
    ("nop", 0x0000),
    ("set 3, 1 delay 5", 0x1705),
    ("set 0, 0", 0x1000),
    ("clr_oe 6 delay 2", 0x2C02),
    ("out 1 delay 12", 0x300C),
    ("out 8, y", 0x33A0),
    ("out 24, discard", 0x3BE0),
    ("out 32, discard", 0x3FE0),
    ("in 1", 0x4000),
    ("in 1, y", 0x4020),
    ("in 1, zero", 0x4060),
    ("in 16, y", 0x47A0),
    ("mov pinbase, y", 0x5A40),
    ("mov x, status", 0x5100),
    ("mov y, x", 0x5200),
    ("wait 1, 6, timeout 200", 0x6EC8),
    ("wait 0, 1, timeout 0", 0x6100),
    ("jmp 5", 0x7005),
    ("jmp y_zero, 5", 0x7405),
    ("jmp x_zero, 5", 0x7205),
    ("jmp wait_timeout, 5", 0x7605),
    ("jmp irq, 9", 0x7809),
    ("jmp pin_high, 3", 0x7A03),
    ("jmp rx_not_full, 3", 0x7C03),
    ("jmp tx_not_empty, 3", 0x7E03),
    ("decj 7 delay 3", 0x8073),
    ("push block", 0x9800),
    ("push", 0x9000),
    ("pull block", 0xA800),
    ("pull", 0xA000),
    ("irq set 0", 0xB100),
    ("irq clear 7", 0xBE00),
    ("side 2, 1 delay 1", 0x1501),  # side aliases SET; opcode C is DELAY
    ("delay 521", 0xC208),
    ("delay 1", 0xC000),
    ("delay 4096", 0xCFFF),
    ("mov pinbase, 3", 0x5B98),
    ("irq clear all", 0xB000),
    ("ldi 520", 0xD208),
    ("ldi 4095", 0xDFFF),
    ("ldi 0", 0xD000),
    ("shiftdir lsb", 0xE800),
    ("shiftdir msb", 0xE000),
    ("halt", 0xF000),
])
def test_golden_encoding(src, expected):
    assert one(src) == expected


def test_case_insensitive_and_comments():
    assert assemble("  SET 3, 1 ; drive high\n HaLt\n") == [0x1700, 0xF000]


def test_labels_forward_backward():
    words = assemble("""
        jmp later
loop:   nop
        decj loop
later:  jmp loop
""")
    assert words == [0x7003, 0x0000, 0x8010, 0x7001]


def test_equ_pin_set_pin_expressions():
    words = assemble("""
.pin tx = 0
.equ BIT 521
        set_pin tx, 1
        ldi BIT-1
        nop delay 31
""")
    assert words == [0x1100, 0xD208, 0x001F]


def test_rept_and_if_defines():
    src = """
.equ MODE 0
.if MODE
        nop
.else
        halt
.endif
        .rept 3
        nop delay 1
        .endr
"""
    assert assemble(src) == [0xF000, 1, 1, 1]
    assert assemble(src, {"MODE": 1}) == [0x0000, 1, 1, 1]


def test_i2c_lint():
    ok = ".i2c_pins 6, 7\n set 6, 0\n clr_oe 6\n set 5, 1\n"
    assert len(assemble(ok)) == 3
    with pytest.raises(AssemblerError, match="I2C lint"):
        assemble(".i2c_pins 6, 7\n set 6, 1\n")
    with pytest.raises(AssemblerError, match="I2C lint"):
        assemble(".pin sda = 6\n.i2c_pins 6, 7\n side sda, 1\n")


# ---------------------------------------------------------------- delays
def simulate_cycles(words, addr=0):
    """Execute a delay expansion, counting cycles (DECJ loop included)."""
    y, pc, cycles = 0, 0, 0
    for _ in range(10_000_000):
        if pc >= len(words):
            return cycles
        w = words[pc]
        cycles += instr_cycles(w)
        if w >> 12 == 0xD:
            y = w & 0xFFF
            pc += 1
        elif w >> 12 == 0x8:
            if y != 0:
                y -= 1
                pc = ((w >> 4) & 0xFF) - addr
            else:
                pc += 1
        else:
            pc += 1
    raise AssertionError("delay expansion did not terminate")


@pytest.mark.parametrize("n", [0, 1, 2, 31, 32, 33, 100, 521, 1000, 10000,
                               65535, 100000])
def test_delay_cycles_exact(n):
    words, actual = delay_cycles_expansion(n, addr=10)
    assert actual == n
    assert simulate_cycles(words, addr=10) == n
    # Same through the assembler, placed after one instruction.
    assembled = assemble(f"nop\ndelay_cycles {n}\nhalt")
    assert assembled[0] == 0 and assembled[-1] == 0xF000
    assert simulate_cycles(assembled[1:-1], addr=1) == n


@pytest.mark.parametrize("n", [0, 1, 31, 32, 33, 519, 520, 521])
def test_delay_nops_exact(n):
    words = delay_nops_expansion(n)
    assert sum(instr_cycles(w) for w in words) == n
    assert all(w >> 12 == 0xC for w in words)  # DELAY words: preserve X/Y


def test_listing_reports_delay_cycles():
    _, listing = assemble_with_listing("delay_cycles 521\nhalt")
    assert "actual 521 cycles" in listing
    assert "X[31:24]" in listing  # IN alignment note


# ---------------------------------------------------------------- errors
@pytest.mark.parametrize("src", [
    "\n".join(["nop"] * 113),          # program over max depth 112
    ".engine 1\n" + "\n".join(["nop"] * 33),  # over engine 1 depth 32
    "jmp 112",                          # target over max depth-1
    "jmp nowhere",                      # undefined label
    "nop delay 32",                     # delay over 31
    "decj 0 delay 16",                  # DECJ delay over 15
    "set 8, 1",                         # pin over 7
    "wait 1, 8, timeout 1",             # pin over 7 in WAIT
    "frobnicate 1",                     # unknown mnemonic
    "ldi 4096",                         # LDI over 4095
    "ldi -1",
    "out 0",
    "out 33",
    "in 0",
    "wait 1, 6, timeout 256",
    "irq set 8",
    "set 3, 2",
    "delay_cycles 100001",
    "delay_cycles -1",
    "loop: nop\nloop: halt",           # duplicate label
    ".bogus 1",
    "mov x, bogus",
    "jmp bogus_cond, 0",
])
def test_errors(src):
    with pytest.raises(AssemblerError):
        assemble(src)


def test_exactly_max_depth_ok():
    assert len(assemble("\n".join(["nop"] * 112))) == 112
    assert len(assemble(".engine 3\n" + "\n".join(["nop"] * 112))) == 112


# ---------------------------------------------------------------- programs
PROGRAMS = ["uart_tx.pf", "uart_rx.pf", "spi_master.pf",
            "i2c_master.pf", "jtag_idcode.pf"]


@pytest.mark.parametrize("name", PROGRAMS)
def test_programs_fit(name):
    words = assemble((REPO / "programs" / name).read_text())
    assert 0 < len(words) <= 112  # per-engine limit enforced in assembler


@pytest.mark.parametrize("mode", [0, 1, 2, 3])
def test_spi_modes_assemble_and_differ(mode):
    src = (REPO / "programs" / "spi_master.pf").read_text()
    words = assemble(src, {"MODE": mode})
    assert len(words) <= 64  # engine 2 depth
    if mode:
        assert words != assemble(src, {"MODE": 0})


def test_cli_bin_hex_listing(tmp_path):
    src = tmp_path / "prog.pf"
    src.write_text("set 3, 1 delay 5\nhalt\n")
    out = tmp_path / "prog.bin"
    result = subprocess.run(
        [sys.executable, str(REPO / "tools" / "assembler.py"), str(src),
         "-o", str(out), "--hex", "--listing"],
        capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert out.read_bytes() == struct.pack(">2H", 0x1705, 0xF000)
    assert (tmp_path / "prog.hex").read_text() == "1705\nf000\n"
    assert "0x1705" in (tmp_path / "prog.lst").read_text()
