# PinForge host protocol

Byte-level protocol between the host (Tiny Tapeout demo board RP2350, or
any Linux SBC) and the chip. Implemented by `src/host_spi.v` on chip and
`host/pinforge.py` on the host; `host/micropython_demo.py` is a minimal
self-contained version for the demo board.

## Physical layer

- SPI slave, mode 0 (CPOL=0, CPHA=0), MSB first, 8-bit words.
- Pins: SCK = `ui_in[0]`, MOSI = `ui_in[1]`, CS_n = `ui_in[2]`,
  MISO = `uo_out[0]`.
- Max SCK 10 MHz. SCK/MOSI/CS_n are synchronized into the core clock
  domain with edge detection there; the host clock is asynchronous to
  the 60 MHz core target. At 10 MHz SCK there are 6 core cycles per SCK
  period. 1 MHz SCK is a safe default for bring-up.
- Transaction: CS_n low, byte 0 = command, following bytes per command,
  CS_n high ends the transaction. One command per CS_n assertion.
- MISO returns `0x00` during the command byte, then response bytes after
  the command's payload bytes. For read commands the host clocks dummy
  bytes (any value, `0x00` by convention) to shift the response out.
- Multi-byte values are big-endian. Instructions are 16-bit big-endian
  words; FIFO data is 32-bit big-endian.

## Commands

| Cmd | Name | Payload after cmd | Response (after payload) | Effect |
|---|---|---|---|---|
| 0x01 | LOAD_PROG | engine[1B], addr[1B], then N x 2B instructions | none | Write program memory from addr, auto-increment, wraps modulo 128 |
| 0x02 | SET_PINBASE | engine[1B], base[1B, low 3 bits] | none | Set engine pin-base register |
| 0x03 | SET_OWNER | pin[1B], engine[1B] | none | Set pin owner field (only owner engine drives the pin) |
| 0x04 | START | engine mask[1B, low 4 bits] | none | Start masked engines from PC=0, clear halted |
| 0x05 | STOP | engine mask[1B, low 4 bits] | none | Halt masked engines |
| 0x06 | STATUS | none | 4 bytes, one per engine (bits below) | Read engine status |
| 0x07 | PUSH_TX | 4 bytes data | none | Push one word to TX FIFO; if full, word dropped, sticky overflow flag set |
| 0x08 | POP_RX | none | 5 bytes: engine ID, then 4 data bytes | Pop one RX FIFO entry; if empty, engine ID = 0xFF, data zero |
<<<<<<< HEAD
| 0x09 | FIFO_LEVELS | none | 2 bytes: TX level, RX level | Levels 0-8 |
=======
| 0x09 | FIFO_LEVELS | none | 2 bytes: TX level, RX level | Levels 0-16 |
>>>>>>> 0b60dd99792f247bac443a879d663785287d1fb4
| 0x0A | RESET_ENGINES | none | none | Halt all, PC=0, X=Y=0, FIFOs flushed, IRQ flags cleared; program memory preserved |
| 0x0B | READ_PROG | engine[1B], addr[1B], count[1B] | count x 2B instructions | Program readback for load verification |
| 0x0C | VERSION | none | 4 bytes: 0x50 0x46 0x01 0x00 ("PF", v1.0) | Identity check |
| 0x0D | SET_CLK_DIV | divider[1B] | none | Engine tick every divider+1 core cycles; 0 = full rate |

STATUS byte bits (one byte per engine, engine 0 first):
bit0 running, bit1 halted, bit2 wait_timeout, bit3 pull_empty,
bit4 push_full. Bits 7:5 reserved, read as 0.

Unknown command: ignored until CS_n rises; MISO returns `0xEE` for the
byte after the unknown command byte. Hosts should treat `0xEE` there as
a protocol error (wrong chip, wrong mode, or a bug), not as data.

## Typical bring-up sequence

1. Hold `rst_n` low at least 4 core cycles, release. Or send
   RESET_ENGINES (`0x0A`) on an already-running chip.
2. VERSION (`0x0C`): expect `50 46 01 00`. If not, stop; wiring, mode,
   or chip selection is wrong. Do not debug programs before this passes.
3. For each engine: LOAD_PROG (`0x01`) the assembled words (<= 128),
   then READ_PROG (`0x0B`) and compare byte-identical. Readback is
   there to be used; a load that was not verified did not happen.
4. SET_OWNER (`0x03`) for every protocol pin the demo uses, SET_PINBASE
   (`0x02`) per engine, SET_CLK_DIV (`0x0D`) if not full rate.
5. START (`0x04`) with the engine mask. Engines run from PC=0.
6. PUSH_TX (`0x07`) traffic words; poll STATUS (`0x06`) /
   FIFO_LEVELS (`0x09`) or the IRQ/RX-nonempty output pins; POP_RX
   (`0x08`) until engine ID reads `0xFF`.
7. STOP (`0x05`) or RESET_ENGINES (`0x0A`) to halt. Program memory
   survives RESET_ENGINES; it does not survive deselect/power cycle,
   so step 3 repeats after every power cycle.

Demo pin/owner assignment: P0 UART TX (engine 0), P1 UART RX (engine 1),
P2-P5 SPI SCK/MOSI/MISO/CS (engine 2), P6 I2C SDA, P7 I2C SCL
(engine 3). Pin-bases: engine 0 -> 0, engine 1 -> 1, engine 2 -> 3
(MOSI; the SPI program switches base to MISO for `IN` phases),
engine 3 -> 6 (SDA). I2C pins need external pull-ups: 4.7 kΩ to 3.3 V
at 100 kHz, 2.2 kΩ at 400 kHz.

## Host library

`host/pinforge.py` wraps every command above behind a transport
abstraction, so the same code runs on real hardware and in tests:

```python
from host.pinforge import PinForge, SpidevTransport, MockTransport

pf = PinForge(SpidevTransport(bus=0, device=0, speed_hz=1_000_000))
pf.version()                     # b'PF\x01\x00'
pf.load_program(0, words)        # LOAD_PROG, chunked if needed
pf.verify_program(0, words)      # READ_PROG compare, raises on mismatch
pf.set_owner(pin=0, engine=0)
pf.set_pinbase(engine=0, base=0)
pf.set_clk_div(0)
pf.start(0b0001)
pf.push_tx(0x41)
pf.pop_rx()                      # (engine_id, word) or None
pf.status()                      # list of 4 dicts
pf.fifo_levels()                 # (tx_level, rx_level)
pf.stop(0b0001)
pf.reset_engines()
```

`MockTransport` is a pure-Python model of the command interface (program
memory, owners, pin-bases, FIFOs, status, version) for tests and for
`host/demo_concurrent.py --mock`. It models the host protocol, not
engine execution: programs do not run in the mock, so RX traffic in mock
mode is only what a test injects. Engine behavior is verified by the
cocotb suites in `test/`, not by the mock.

FIFO contracts (what word formats each program expects in TX and pushes
to RX) are defined per program in `programs/README.md` and each
program's header comment. The host protocol moves 32-bit words; their
meaning belongs to the program.
