# PinForge: protocols are programs

<<<<<<< HEAD
_Competition writeup. Numbers marked _pending_ are placeholders for
measured results and will be filled from test/tool output before
submission (target Jan 17, 2027, ahead of the Jan 18, 2027 AoE deadline).
Nothing marked pending is claimed._
=======
_Competition writeup. Numbers marked \_pending_ are placeholders for
measured results and will be filled from test/tool output before
submission (target Jan 17, 2027, ahead of the Jan 18, 2027 AoE deadline).
Nothing marked pending is claimed.\_
>>>>>>> 0b60dd99792f247bac443a879d663785287d1fb4

## 1. Pitch

PinForge is four programmable pin engines on one Tiny Tapeout IHP CMOS5L
chip (8x4 tiles). There is no UART block, no SPI block, and no I2C block
in the hardware. There are four identical tiny sequencers, a pin fabric,
two FIFOs, and a host SPI loader, and the protocols are 16-bit programs
the host loads after fabrication. The demo that makes the point runs
UART TX, UART RX, SPI master, and I2C master simultaneously on four
engines and eight pins, then loads a JTAG IDCODE reader onto an engine
that has never heard of JTAG, because the hardware has no JTAG logic
either. Flexibility is not a feature list here; it is the architecture.

## 2. Architecture

Each engine: 128 x 16-bit flop-based program memory, 8-bit PC wrapping
modulo 128, 32-bit shift register X, 16-bit scratch/counter Y, 3-bit
pin-base register, shift-direction flag, 5-bit delay counter. Engines
tick in true parallel on a shared engine clock (60 MHz target, global
divider host-settable). Shared resources have specified arbitration: a
<<<<<<< HEAD
8-entry RX FIFO with engine-tagged entries and round-robin arbitration
on simultaneous push, an 8-entry TX FIFO, 8 inter-engine IRQ flags, and
=======
16-entry RX FIFO with engine-tagged entries and round-robin arbitration
on simultaneous push, a 16-entry TX FIFO, 8 inter-engine IRQ flags, and
>>>>>>> 0b60dd99792f247bac443a879d663785287d1fb4
a pin fabric where each of the 8 protocol pins has a host-set owner
engine and only the owner's writes take effect. Host interface is an SPI
slave (mode 0, MSB first, max 10 MHz SCK, synchronized into the core
domain) with 13 commands: program load, program readback, owner and
pin-base config, start/stop, status, FIFO push/pop/levels, reset,
version, clock divider. Full detail in
[architecture.md](architecture.md) and
[host_protocol.md](host_protocol.md).

Design choices and rejected alternatives:

- **Pin engines, not a CPU.** A datapath, ALU, and register file cost
  area and verification time. Shift registers, counters, a delay field,
  and pin wait do protocols natively. In the spirit of RP2040 PIO,
  simplified hard; the encoding is our own.
- **Four engines, not two or eight.** Four is what the concurrency demo
  needs (UART TX + RX + SPI + I2C at once) and what the area budget
  holds with flop program memory. Eight would not fit; two would not
  make the point.
- **Flop program memory, not SRAM.** 4 x 128 x 16 flops is ~8k
  cell-equivalents, roughly a quarter of the ~32k budget. An SRAM macro
  is denser but carries the documented power-grid failure mode that
  passes simulation and ships dead silicon. On a solo schedule with an
  exam in the middle, flops that cannot be unpowered beat density.
  `PROG_DEPTH` is a parameter; 256 was a pre-freeze stretch only if
  utilization allowed. _Final depth/utilization: pending PnR._
- **Pin ownership over contention rules.** Last-write-wins and OR-of-
  enables are bug sources. One owner per pin, set at load time,
  non-owner writes ignored: a whole contention class deleted before
  silicon, and tested directly.
- **Readback as a first-class command.** READ_PROG lets the host verify
  every load byte-identical. Bring-up and judging both benefit; it was
  on the never-cut list.

## 3. ISA

16 opcodes in 16 bits ([isa.md](isa.md)). Three ideas carry the design:

- **Delay field.** Most instructions carry 5 bits of extra delay cycles.
  Timing is in the instruction stream, so baud rates and bus timing are
  program constants the assembler checks, not hardware dividers.
  `delay_cycles` expands long delays to LDI/DECJ loops with exact cycle
  counts printed in the listing.
- **SHIFTDIR.** UART is LSB-first, SPI/I2C MSB-first. One flag flips X's
  shift direction so one engine does all three cleanly.
- **WAIT with timeout, CLR_OE, DECJ.** WAIT stalls on a pin level with
  an 8-bit timeout and a testable flag (I2C clock stretch, UART start
  bit). CLR_OE releases a pin for open-drain buses. DECJ is the loop
  counter every bit loop uses. MOV to PINBASE lets one engine run
  full-duplex SPI by switching between MOSI and MISO.

Worked mini-example, an 8-bit MSB-first SPI bit loop in six lines:

```asm
        shiftdir msb
        ldi 7
bit_loop:
        out 1 delay 2         ; MOSI = next bit, setup
        set SCK, 1 delay 2    ; slave samples
        set SCK, 0
        decj bit_loop
```

## 4. Protocols demonstrated

Programs in `programs/`, each header stating pins, owners, pin-base,
divider, rate math, and FIFO contract. Sizes and measured results are
filled from assembler listings and test output, not estimated here.

<<<<<<< HEAD
| Protocol | Program | Rates | Size (instr) | Pins |
|---|---|---|---|---|
| UART TX | `uart_tx.pf` | 9600 / 115200 / 921600 baud | _pending_ | P0 |
| UART RX | `uart_rx.pf` | 9600 / 115200 / 921600, ±2% offset tested | _pending_ | P1 |
| SPI master | `spi_master.pf` | modes 0-3, 1 / 10 MHz | _pending_ | P2-P5 |
| I2C master | `i2c_master.pf` | 100 / 400 kHz, ACK/NACK, clock stretch | _pending_ | P6-P7 |
| JTAG IDCODE | `jtag_idcode.pf` | 1 MHz TCK | _pending_ | _per program header_ |
=======
| Protocol    | Program          | Rates                                     | Size (instr) | Pins                 |
| ----------- | ---------------- | ----------------------------------------- | ------------ | -------------------- |
| UART TX     | `uart_tx.pf`     | 9600 / 115200 / 921600 baud               | _pending_    | P0                   |
| UART RX     | `uart_rx.pf`     | 9600 / 115200 / 921600, ±2% offset tested | _pending_    | P1                   |
| SPI master  | `spi_master.pf`  | modes 0-3, 1 / 10 MHz                     | _pending_    | P2-P5                |
| I2C master  | `i2c_master.pf`  | 100 / 400 kHz, ACK/NACK, clock stretch    | _pending_    | P6-P7                |
| JTAG IDCODE | `jtag_idcode.pf` | 1 MHz TCK                                 | _pending_    | _per program header_ |
>>>>>>> 0b60dd99792f247bac443a879d663785287d1fb4

Concurrency demo: `host/demo_concurrent.py` loads the first four onto
engines 0-3, sets owners/pin-bases, starts all four, pushes traffic, and
reads back the RX FIFO; `test/test_concurrent.py` runs the same traffic
against Python protocol models on all pins at once. JTAG is the
flexibility proof: a TAP state machine with TMS choreography and a
32-bit shift, on hardware with no JTAG logic, loaded like everything
else.

## 5. Verification

Layers, each with printed measurements, in
[verification.md](verification.md): assembler golden-encoding unit
tests; cocotb ISA tests (every opcode, delay cycle-exact, both shift
directions, blocking/non-blocking FIFO ops); host protocol tests (all
13 commands, full 128-word readback, unknown command, SCK at 10 MHz and
100 kHz); protocol tests against Python models (UART baud sweep and
±2% RX offset, SPI modes 0-3, I2C ACK/NACK/stretch with measured bus
timings, JTAG IDCODE); concurrency and arbitration tests;
constrained-random programs compared cycle-by-cycle against a golden
engine model written from the ISA spec, not from the Verilog; formal
properties if the timebox allowed; gate-level simulation after PnR.

Results: _pending. Seed counts, coverage mapping, measured I2C timings,
formal results or their honest absence, and gate-level status will be
filled from [verification.md](verification.md) before submission.
Numbers, not adjectives, is the rule for this section._

## 6. Physical results

_Pending GDS/precheck run in GitHub Actions; not yet run as of
Dec 29, 2026._ To fill from [area.md](area.md): cell count, utilization
in 8x4 tiles, worst slack and closed clock frequency (60 MHz is the
target; the closed number is what gets printed), precheck status, GDS
artifact link.

## 7. Limitations and cuts

- No USB, Ethernet, or CAN, declined on purpose: they eat the whole
  schedule, and a broken stretch goal scores worse than a finished,
  verified core. Fewer protocols with strong architecture and
  verification was the bet.
- Program depth 128 per engine. Enough for the demonstrated protocols
  with headroom; a bigger protocol splits across engines or loads in
  phases. SRAM-backed depth is the v2 change.
- Full-duplex SPI switches pin-base between phases rather than having
  dedicated MOSI/MISO paths; that is the generality trade, and it works
  in one engine.
- Programs must be reloaded after deselect/power cycle (Tiny Tapeout
  platform fact). Host library makes reload-plus-verify one call.
- I2C needs external pull-ups (4.7 kΩ at 100 kHz, 2.2 kΩ at 400 kHz);
  open-drain is done by releasing pins, never driving them high, and
  the assembler lints I2C programs for exactly that.
- WAIT latency is 2-3 core cycles through the input synchronizers.
  Standard-rate timing margins absorb it; it is documented, not hidden.
- v2 would change: SRAM program memory with proper power integration,
  more engines if area allowed, proper side-set, deeper FIFOs.

## 8. AI use

Plan, RTL, tests, programs, and docs were AI-generated under Nickolas
<<<<<<< HEAD
Franco's direction starting Dec 29, 2026. Nick decided scope, cuts,
CSWA protection (exam Jan 9, 2027), and submission; AI output was
=======
Franco's direction starting Dec 29, 2026. Nickolas decided scope, cuts, and submission; AI output was
>>>>>>> 0b60dd99792f247bac443a879d663785287d1fb4
verified by simulation, golden-model randomized tests, gate-level sim,
and precheck rather than trusted. Full dated disclosure, including bugs
the tests caught: [ai_use.md](ai_use.md).

## 9. Reproduce

```sh
git clone <this repo> && cd pinforge-asic
pip install cocotb pytest        # plus Icarus Verilog
pytest tools/test_assembler.py   # assembler golden tests
cd test && make                  # cocotb RTL suites
python3 host/demo_concurrent.py --mock   # host library, no hardware
```

On hardware: `host/pinforge.py` from a Linux host with spidev, or
`host/micropython_demo.py` on the Tiny Tapeout demo board. GDS and
precheck run in GitHub Actions on push. _Fresh-clone reproduction
(Gate 10) status: pending._
