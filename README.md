# PinForge

Four programmable pin engines on one Tiny Tapeout chip. Protocols are
programs, not fixed hardware blocks: the host loads a 16-bit program into
each engine over SPI after fabrication, and the same engine that runs UART
today runs SPI, I2C, or JTAG tomorrow. The headline demo runs all four at
once: UART TX on engine 0, UART RX on engine 1, SPI master on engine 2, and
I2C master on engine 3, on eight protocol pins, concurrently.

Entry for the Jane Street Protocol Emulator ASIC competition (Tiny Tapeout
IHP 130nm CMOS5L, 8x4 tiles). Deadline Jan 18, 2027, 11:59 PM AoE; target
submission Jan 17, 2027.

## Status (honest, as of Dec 29, 2026)

- Architecture, ISA, host protocol, and this documentation: written.
- RTL, tests, assembler, and example programs: in development in `src/`,
  `test/`, `tools/`, and `programs/`.
- **GDS and precheck have NOT been run yet.** They run in GitHub Actions
  (`.github/workflows/gds.yaml`) once this repo is pushed; results will be
  recorded in [docs/area.md](docs/area.md) with the run URL. No area,
  utilization, slack, or closed-frequency number in this repo is measured
  until that run exists. Estimates are labeled as estimates.
- Clock target is 60 MHz. That is a target, not a closed result. If timing
  closes lower, this README will say so with the measured number.

## How it works

Each of the four identical engines is a tiny sequencer in the spirit of
RP2040 PIO, simplified for area and verification:

- 128 x 16-bit flop-based program memory per engine (512 words total).
  No SRAM macro in v1, deliberately: flop memory cannot be left unpowered
  by a power-grid generator, which is the SRAM failure mode that passes
  simulation and ships dead silicon.
- 16-bit ISA, 16 opcodes. Most instructions carry a 5-bit delay field
  (0-31 extra cycles); delay is how baud rates and bus timing are made.
  Longer delays expand to `LDI`/`DECJ` loops via the assembler's
  `delay_cycles` pseudo-instruction.
- Per engine: 8-bit PC (wraps modulo 128), 32-bit shift register X,
  16-bit scratch/counter Y, 3-bit pin-base register, shift-direction flag
  (`SHIFTDIR`: UART is LSB-first, SPI/I2C MSB-first).
- Shared: 8 IRQ flags for inter-engine synchronization, an 8-entry RX FIFO
  (engines `PUSH`, host reads, entries tagged with engine ID), and a
  8-entry TX FIFO (host writes, engines `PULL`).
- Pin fabric: 8 bidirectional protocol pins. Each pin has a host-set
  2-bit owner field; only the owner engine's writes affect the pin.
  Non-owner writes are ignored by design, which removes multi-engine
  contention as a bug class.
- Host interface: SPI slave, mode 0, MSB first, max SCK 10 MHz, 13
  commands (`0x01`-`0x0D`) for loading programs, readback verification,
  start/stop, status, FIFO traffic, and a global engine clock divider.

Full detail: [docs/architecture.md](docs/architecture.md),
[docs/isa.md](docs/isa.md), [docs/host_protocol.md](docs/host_protocol.md),
[docs/verification.md](docs/verification.md),
[docs/writeup.md](docs/writeup.md).

## Pin map

| TT pin        | Direction | Function                                           |
| ------------- | --------- | -------------------------------------------------- |
| `ui_in[0]`    | in        | Host SPI SCK                                       |
| `ui_in[1]`    | in        | Host SPI MOSI                                      |
| `ui_in[2]`    | in        | Host SPI CS_n                                      |
| `ui_in[3]`    | in        | Host IRQ acknowledge / spare (tie low if unused)   |
| `ui_in[7:4]`  | in        | Reserved, must be 0, ignored                       |
| `uo_out[0]`   | out       | Host SPI MISO                                      |
| `uo_out[1]`   | out       | IRQ: any engine halted or RX FIFO nonempty (level) |
| `uo_out[2]`   | out       | RX FIFO nonempty                                   |
| `uo_out[3]`   | out       | TX FIFO full                                       |
| `uo_out[7:4]` | out       | Engine running bits, one per engine (debug)        |
| `uio[7:0]`    | bidir     | Protocol pins P0-P7                                |

Default demo assignment (changeable by owner config and programs):

| Pin | Demo function | Owner engine |
| --- | ------------- | ------------ |
| P0  | UART TX       | 0            |
| P1  | UART RX       | 1            |
| P2  | SPI SCK       | 2            |
| P3  | SPI MOSI      | 2            |
| P4  | SPI MISO      | 2            |
| P5  | SPI CS        | 2            |
| P6  | I2C SDA       | 3            |
| P7  | I2C SCL       | 3            |

External parts: I2C needs pull-ups on SDA and SCL (open-drain via
`CLR_OE` release; the chip never drives I2C pins high in the I2C program).
Use 4.7 kΩ to 3.3 V for 100 kHz, 2.2 kΩ for 400 kHz. Everything else is
push-pull and needs no external parts beyond the host.

## Loading a program

From a Linux host or SBC with `spidev`, using `host/pinforge.py`:

```python
from host.pinforge import PinForge, SpidevTransport

pf = PinForge(SpidevTransport(bus=0, device=0, speed_hz=1_000_000))
print(pf.version())              # expect b'PF\x01\x00'
pf.load_program(0, words)        # words: list of 16-bit ints, <= 128
assert pf.read_program(0, 0, len(words)) == words   # readback verify
pf.set_owner(pin=0, engine=0)
pf.set_pinbase(engine=0, base=0)
pf.start(0b0001)                 # start engine 0 from PC=0
pf.push_tx(0x41)                 # host -> TX FIFO
print(pf.pop_rx())               # (engine_id, word) or None if empty
print(pf.status())               # per-engine status dicts
```

`host/demo_concurrent.py` loads the four demo programs, sets owners and
pin-bases per the table above, starts all four engines, pushes traffic,
and reads the RX FIFO. It also runs with `--mock` against an in-Python
device model, no hardware needed, which exercises the host library end to
end. `host/micropython_demo.py` is a self-contained minimal version for
the Tiny Tapeout demo board (RP2350, MicroPython `machine.SPI`); check the
pin constants at the top of that file against your board before running.

## Reset and reload behavior

`rst_n` active low, held at least 4 clock cycles, resets engines, FIFOs,
IRQ flags, and pin fabric. Program memory contents are undefined after
power-on and are **not** guaranteed across deselect/power cycle: after
the design is deselected or power cycles, programs must be reloaded over
host SPI. That is a Tiny Tapeout platform fact, not a bug. `RESET_ENGINES`
(command `0x0A`) halts all engines, clears PC/X/Y, flushes FIFOs and IRQ
flags, and preserves program memory.

## Protocols and timing targets

At a 60 MHz engine tick (divider 0). These are design targets with timing
math in the program headers; measured test results go in
[docs/verification.md](docs/verification.md), not here, until they exist.

| Protocol   | Rates                         | Cycles/bit at 60 MHz     |
| ---------- | ----------------------------- | ------------------------ |
| UART       | 9600 / 115200 / 921600 baud   | 6250 / 521 / 65          |
| SPI master | 1 MHz / 10 MHz SCK, modes 0-3 | 60 / 6 per SCK period    |
| I2C master | 100 kHz / 400 kHz             | 600 / 150 per SCL period |
| JTAG       | 1 MHz TCK, IDCODE read        | 60                       |

JTAG is the flexibility proof: there is no JTAG logic in the hardware.
It is a program, loaded the same way as the others.

Deliberately out of scope: USB, Ethernet, CAN, analog, PLL, DMA,
self-modifying code. See [docs/writeup.md](docs/writeup.md) for why.

## Results

| Item                             | Result                                                         |
| -------------------------------- | -------------------------------------------------------------- |
| Synthesis cell count             | 31,979 generic cells, Yosys 0.33, Dec 29 2026 (not IHP-mapped) |
| PnR utilization (8x4 tiles)      | _pending GDS run_                                              |
| Worst slack at 60 MHz            | _pending GDS run_                                              |
| Closed clock frequency           | _pending; 60 MHz is the target_                                |
| Precheck (DRC/LVS/pinout)        | _not yet run_                                                  |
| GDS Action run                   | _not yet run; needs push to GitHub_                            |
| Protocol test suites             | _see docs/verification.md_                                     |
| Randomized tests vs golden model | _see docs/verification.md_                                     |

## Reproduce

```sh
git clone <this repo> && cd pinforge-asic
pip install cocotb pytest
# assembler tests
pytest tools/test_assembler.py
# RTL simulation tests (needs Icarus Verilog)
cd test && make
# host library dry run, no hardware
python3 host/demo_concurrent.py --mock
```

GDS and precheck run in GitHub Actions on push
(`.github/workflows/gds.yaml`); cocotb and assembler tests run in
`.github/workflows/test.yaml`.

## AI use

Plan, RTL, tests, programs, and docs were AI-generated under Nickolas
Franco's direction starting Dec 29, 2026, and verified by simulation and
golden-model tests. Scope, cuts, and the submission decision are Nick's.
Full disclosure, including bugs the tests caught:
[docs/ai_use.md](docs/ai_use.md).

## License

Apache-2.0. See [LICENSE](LICENSE).
