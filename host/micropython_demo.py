"""PinForge minimal demo for the Tiny Tapeout demo board (RP2350).

Self-contained MicroPython: no imports beyond `machine` and `time`.
Copy this file to the board and run it. It checks VERSION, loads a tiny
hand-assembled program onto engine 0 (drive P0 high, then HALT), sets
owner/pin-base, starts the engine, and prints STATUS and FIFO levels.

BEFORE RUNNING: set the pin constants below to the actual RP2350 pins
wired to the chip's ui_in[0..2] / uo_out[0] on your demo board / Pmod
setup. The values here are placeholders, not verified board pinout.
Host SPI is mode 0, MSB first; keep SCK <= 10 MHz (1 MHz here).

Hand-assembled program (docs/isa.md):
    SET P0, 1     opcode 0x1, pin 0 in [11:9], value 1 in [8] -> 0x1100
    HALT          opcode 0xF                                  -> 0xF000
Swap in real assembled words (tools/assembler.py output) for UART/SPI/
I2C programs; the loading sequence is identical.
"""

from machine import Pin, SPI
import time

# TODO: verify against your TT demo board / Pmod wiring.
PIN_SCK = 2     # -> ui_in[0]
PIN_MOSI = 3    # -> ui_in[1]
PIN_MISO = 4    # <- uo_out[0]
PIN_CS = 5      # -> ui_in[2]

# Commands (docs/host_protocol.md)
CMD_LOAD_PROG = 0x01
CMD_SET_PINBASE = 0x02
CMD_SET_OWNER = 0x03
CMD_START = 0x04
CMD_STOP = 0x05
CMD_STATUS = 0x06
CMD_PUSH_TX = 0x07
CMD_POP_RX = 0x08
CMD_FIFO_LEVELS = 0x09
CMD_RESET_ENGINES = 0x0A
CMD_READ_PROG = 0x0B
CMD_VERSION = 0x0C
CMD_SET_CLK_DIV = 0x0D

spi = SPI(
    0,
    baudrate=1_000_000,
    polarity=0,          # mode 0
    phase=0,
    bits=8,
    firstbit=SPI.MSB,
    sck=Pin(PIN_SCK),
    mosi=Pin(PIN_MOSI),
    miso=Pin(PIN_MISO),
)
cs = Pin(PIN_CS, Pin.OUT, value=1)


def xfer(tx):
    """One CS_n-framed full-duplex transfer; returns received bytes."""
    rx = bytearray(len(tx))
    cs.value(0)
    spi.write_readinto(bytes(tx), rx)
    cs.value(1)
    return bytes(rx)


def command(cmd, payload=b"", response_len=0):
    """Send a command; response follows the payload bytes on MISO."""
    tx = bytes([cmd]) + bytes(payload) + bytes(response_len)
    rx = xfer(tx)
    start = 1 + len(payload)
    return rx[start:start + response_len]


def version():
    return command(CMD_VERSION, response_len=4)


def load_program(engine, words, addr=0):
    payload = bytearray([engine, addr])
    for w in words:
        payload.append((w >> 8) & 0xFF)
        payload.append(w & 0xFF)
    command(CMD_LOAD_PROG, payload)


def read_program(engine, addr, count):
    resp = command(CMD_READ_PROG, bytes([engine, addr, count]),
                   response_len=2 * count)
    return [(resp[i] << 8) | resp[i + 1] for i in range(0, len(resp), 2)]


def main():
    v = version()
    print("VERSION:", v.hex(" "))
    if v != b"PF\x01\x00":
        print("unexpected version; check wiring, SPI mode, chip select")
        return

    command(CMD_RESET_ENGINES)
    command(CMD_SET_CLK_DIV, bytes([0]))          # full engine rate

    program = [0x1100, 0xF000]                    # SET P0,1 ; HALT
    load_program(0, program)
    back = read_program(0, 0, len(program))
    print("readback:", [hex(w) for w in back],
          "ok" if back == program else "MISMATCH")

    command(CMD_SET_OWNER, bytes([0, 0]))         # pin 0 -> engine 0
    command(CMD_SET_PINBASE, bytes([0, 0]))       # engine 0 base = P0
    command(CMD_START, bytes([0b0001]))           # start engine 0

    time.sleep_ms(10)
    status = command(CMD_STATUS, response_len=4)
    print("STATUS (engines 0-3):", status.hex(" "))
    # bit0 running, bit1 halted: engine 0 should read halted (0x02)

    levels = command(CMD_FIFO_LEVELS, response_len=2)
    print("FIFO levels tx/rx:", levels[0], levels[1])

    rx = command(CMD_POP_RX, response_len=5)
    if rx[0] == 0xFF:
        print("RX FIFO empty")
    else:
        print("RX engine", rx[0], "word", rx[1:].hex(" "))

    command(CMD_STOP, bytes([0b0001]))
    print("done: P0 driven high by engine 0 program")


main()
