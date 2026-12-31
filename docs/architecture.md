# PinForge architecture

PinForge is four identical programmable pin engines sharing one program
format, one host loader, and one pin fabric. Each engine is a tiny
sequencer in the spirit of RP2040 PIO, simplified hard for area and for
verification. Protocols are programs loaded after fabrication, not fixed
hardware blocks.

Why four engines: concurrency is the point. Four engines run UART TX,
UART RX, SPI master, and I2C master at the same time on different pins,
from programs the hardware has no dedicated logic for. That demo answers
the flexibility question directly.

Why not a general CPU: a real datapath, ALU, and register file cost area
and verification time. Pin engines with shift registers, counters, and a
delay field do protocols natively. That is the whole job.

```
                 host (RP2350 / Linux SBC)
                        |  SPI slave, mode 0, <=10 MHz SCK
                        v
                  +-----------+
                  | host_spi  |  13 commands: load, readback, start/stop,
                  +-----+-----+  status, FIFO push/pop, clock divider
                        |
        +---------------+---------------+----------------+
        v               v               v                v
   +---------+     +---------+     +---------+      +---------+
   | engine0 |     | engine1 |     | engine2 |      | engine3 |
   | PC X Y  |     | PC X Y  |     | PC X Y  |      | PC X Y  |
   +----+----+     +----+----+     +----+----+      +----+----+
        | 128x16       |               |                |
        | prog mem     |               |                |
        +-------+------+-------+-------+--------+-------+
                v              v                v
          RX FIFO 8x34    TX FIFO 8x32    IRQ flags [7:0]
          (eng->host)     (host->eng)      (inter-engine sync)
                        |
                  +-----v-----+
                  | pin fabric|  per pin: value reg, OE reg,
                  +-----+-----+  2-bit owner, 2-flop input sync
                        |
                   P0..P7 (uio)
```

## Fixed parameters

| Parameter            | Value                                                                                |
| -------------------- | ------------------------------------------------------------------------------------ |
| Engines              | 4, truly parallel, same engine tick, no time multiplexing                            |
| Clock target         | 60 MHz core (16.67 ns). Target, not yet a closed result                              |
| Instruction width    | 16 bits                                                                              |
| Program memory       | 128 instructions x 16 bits per engine, flop-based, 512 words total                   |
| PC                   | 8 bits, wraps modulo 128; jump targets above 127 wrap modulo 128                     |
| Registers per engine | X (32-bit shift), Y (16-bit scratch/counter), pin-base (3-bit), shift-direction flag |
| Protocol pins        | 8 bidirectional (P0-P7 on `uio`)                                                     |
| Host interface       | SPI slave, mode 0, MSB first, max SCK 10 MHz                                         |
| Reset                | `rst_n` active low, synchronous release                                              |
| Process / allocation | Tiny Tapeout IHP 130nm CMOS5L, 8x4 tiles                                             |
| Top module           | `tt_um_pinforge`                                                                     |

## Engine datapath

Per engine:

- PC increments unless a jump is taken or the engine is stalled
  (delay counter, `WAIT`, blocking `PUSH`/`PULL`).
- X is the shift register. `OUT` shifts left (MSB first) or right
  (LSB first) per the `SHIFTDIR` flag; `IN` shifts in from the opposite
  end so a full word assembles correctly in both directions. UART needs
  LSB-first, SPI/I2C MSB-first; `SHIFTDIR` is what lets one engine do
  all three cleanly. Bit-order handling is the classic bug farm and is
  unit-tested with known patterns in both directions.
- Y is scratch and the loop counter (`LDI`, `DECJ`).
- Delay counter (5-bit) loads from the instruction delay field; the
  engine stalls PC while it counts down. `WAIT`, `JMP`, and `LDI` have
  no delay field (their low bits carry timeout/target/immediate).
- STATUS bits: running, halted, wait_timeout, pull_empty, push_full.
- State machine: FETCH/EXECUTE (combinational program-memory read),
  DELAY, WAIT_PIN, HALTED. One instruction per engine tick plus delay
  ticks, no pipeline. Simplicity beats speed: at 60 MHz every standard
  protocol rate is reachable, with long bit periods (e.g. UART 115200
  baud = 521 cycles/bit) made by `delay_cycles` expansions to
  `LDI`/`DECJ` loops, not the 5-bit delay field alone.

`OUT` with count N moves N bits in one cycle, then delay applies. Serial
programs use `OUT 1` per bit with delay setting the bit period and
`SET`/`SIDE` toggling the clock pin between bits, exactly like PIO
programs. `IN 1` samples one pin bit; `IN` count > 1 is parallel capture
of the pin group.

Pin selection: `OUT 1` drives pin[pin-base], `IN 1` samples
pin[pin-base]. `SET`/`CLR_OE`/`WAIT` take an explicit pin index, so clock
and data pins are both reachable. Pin-base is host-writable and also
settable from a program (`MOV PINBASE, Y`), so one engine does
full-duplex SPI by switching base between MOSI `OUT` and MISO `IN`
phases. That instruction exists for exactly that demo.

## Program memory: flops, not SRAM

Decision: flip-flop program memory, 4 x 128 x 16 bits, parameterized as
`PROG_DEPTH`. No SRAM macro in v1.

- 4 x 256 x 16 flop memory is 16,384 storage bits, on the order of half
  the ~32k-cell budget before any logic. Too much with four engines.
- An IHP SRAM macro is far denser, but macro integration carries the
  documented power-grid failure mode: stripes cut around the macro,
  macro left unpowered, LEF-only edits that pass checks and ship dead
  silicon. Manageable, but real schedule risk on a solo build.
- 4 x 128 x 16 is 8,192 bits, roughly a quarter of budget, and the
  programs fit: UART TX ~20 instructions, SPI master ~30, I2C master
  ~60 with ACK handling, all inside 128 with headroom. The assembler
  enforces length <= 128 and errors loudly above it.
- Flops cannot be unpowered by a grid generator. If PnR area comes in
  comfortable, `PROG_DEPTH` 128 -> 256 is a one-parameter stretch,
  decided before the Jan 12, 2027 design freeze or not at all.

FIFO storage is also flop-based: RX 8 x 34 bits (2-bit engine tag +
32-bit data), TX 8 x 32 bits.

## Shared resources and arbitration

- **RX FIFO** (8 entries): engines `PUSH`, host pops. If two engines
  push in the same cycle, round-robin arbitration picks one; the loser
  stalls one cycle. Entries carry the pushing engine's ID.
- **TX FIFO** (8 entries): host pushes, engines `PULL`. Single host
  writer, so no write arbitration; pull requests are per-engine.
- **IRQ flags** (8 bits): any engine sets/clears with `IRQ`; others test
  with `JMP` condition 4 (flag index in Y[2:0]). Plus `WAIT` on pins.
  Example pattern: SPI TX engine sets IRQ 0 when a byte is done, RX
  engine jumps on IRQ 0 to sample the MISO byte.
- **Pin ownership**: each pin has a 2-bit owner field, set by the host at
  load time. Only the owner engine's `SET`/`CLR_OE`/`OUT` affects the
  pin; non-owner writes are ignored. Two engines writing different pins
  in the same cycle both succeed. This kills multi-engine contention as
  a bug class before silicon, and it is tested directly.

## Pin fabric

Per pin: output value register, output-enable register, owner field, and
a 2-flop input synchronizer. `CLR_OE` releases a pin (output enable off),
which is the open-drain release I2C needs: pull low with `SET pin, 0`,
release with `CLR_OE`, never drive an I2C pin high. External pull-ups
required: 4.7 kΩ to 3.3 V at 100 kHz, 2.2 kΩ at 400 kHz.

## Clock, reset, synchronization

- Core clock target 60 MHz. Fallback ladder if timing fails at PnR:
  50 MHz, then 40 MHz; every standard rate is still reachable at 40 MHz
  with assembler constants redone. The final closed frequency will be
  recorded in the README and [area.md](area.md); 60 MHz is never claimed
  if it closed lower.
- Global engine clock divider (host command `0x0D`): engine tick every
  divider+1 core cycles. Divider 0 = full rate. Effective engine rate =
  60 MHz / (divider + 1) at target clock. This makes slow protocols and
  debugging easy and timing math clean.
- Host SPI is asynchronous to the core: SCK, MOSI, and CS_n are
  synchronized into the core domain with edge detection there. At 10 MHz
  max SCK and 60 MHz core there are 6 core cycles per SCK period.
- 2-flop synchronizers on all protocol pin inputs and host inputs except
  clk/rst_n. `WAIT` samples the synchronized pin, so WAIT latency is
  2-3 core cycles. Standard protocol timing margins absorb this.
- `rst_n` low for at least 4 clock cycles resets everything except
  program memory contents, which are undefined after power-on and not
  guaranteed across deselect/power cycle. After deselect or power cycle,
  reload programs over host SPI. `RESET_ENGINES` preserves program
  memory while clearing engine/FIFO/IRQ state.

## Pin map

| TT pin        | Direction | Function                                          |
| ------------- | --------- | ------------------------------------------------- |
| `ui_in[0]`    | in        | SPI SCK                                           |
| `ui_in[1]`    | in        | SPI MOSI                                          |
| `ui_in[2]`    | in        | SPI CS_n                                          |
| `ui_in[3]`    | in        | Host IRQ acknowledge / spare, tie low if unused   |
| `ui_in[7:4]`  | in        | Reserved, must be 0, ignored                      |
| `uo_out[0]`   | out       | SPI MISO                                          |
| `uo_out[1]`   | out       | IRQ: any engine halted or RX FIFO nonempty, level |
| `uo_out[2]`   | out       | RX FIFO nonempty                                  |
| `uo_out[3]`   | out       | TX FIFO full                                      |
| `uo_out[7:4]` | out       | Engine running bits, one per engine               |
| `uio[7:0]`    | bidir     | Protocol pins P0-P7, `uio_oe` from pin fabric     |

Default demo assignment: P0 UART TX, P1 UART RX, P2 SPI SCK, P3 SPI
MOSI, P4 SPI MISO, P5 SPI CS, P6 I2C SDA, P7 I2C SCL. The concurrency
demo uses all 8 pins exactly as above. Assignment is configuration, not
hardware: owners and programs can remap pins freely.

## RTL structure

Verilog-2001 subset accepted by both Icarus Verilog and Yosys; no
SystemVerilog-only constructs in synthesizable code.

| File                   | Role                                                                    |
| ---------------------- | ----------------------------------------------------------------------- |
| `src/tt_um_pinforge.v` | TT top wrapper, pin mapping only, no logic                              |
| `src/pinforge_top.v`   | Integration: engines, memory, FIFOs, host, pin fabric, FIFO arbitration |
| `src/engine.v`         | One pin engine, parameterized `PROG_DEPTH`                              |
| `src/prog_mem.v`       | 4x128x16 flop memory, host write, engine read, readback                 |
| `src/pin_fabric.v`     | Pin value/OE/owner registers, input synchronizers                       |
| `src/fifo.v`           | Parameterized synchronous FIFO with level output                        |
| `src/host_spi.v`       | SPI slave (mode 0) + command decoder                                    |
| `src/config.json`      | LibreLane config, 16.67 ns clock period target                          |

## Deliberately not done

No USB, Ethernet, or CAN. No analog, no PLL. No DMA, no interrupts into
engines beyond IRQ flags and FIFO-status jumps. No self-modifying code;
program memory is host-write only. No floating point, no multiply.
Protocols do not need them, and the schedule does not have room for them.
Scope discipline is a design decision, stated here so it reads as one.
