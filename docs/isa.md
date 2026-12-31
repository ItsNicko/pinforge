# PinForge ISA

16-bit instructions. Bits [15:12] are the opcode, bits [11:0] operands.
All instructions execute in 1 engine tick unless stated. Most carry a
5-bit delay field in bits [4:0]: 0-31 extra cycles after execution, PIO
style. Delay is how baud rates and bus timing are made; it is the single
most important feature of this ISA.

Operand-space rule: because delay uses bits [4:0], operand fields live in
bits [11:5] (7 bits). Instructions that need a full 8-bit target or a
12-bit immediate (`JMP`, `WAIT`, `LDI`) drop the delay field; timing
there is made with an explicit `NOP` delay or a `delay_cycles` expansion.
`DECJ` keeps a reduced 4-bit delay (bits [3:0]) beside its 8-bit target.

Program memory is 128 instructions per engine. Jump targets are 8-bit
fields and wrap modulo 128; the assembler rejects programs over 128
instructions and jump targets over 127, so wrap is a hardware safety
property, not something programs should rely on.

## Instruction table

| Opcode | Mnemonic | Bits [11:5] | Bits [4:0] | Semantics |
|---|---|---|---|---|
| 0x0 | `NOP` | ignored | delay | Do nothing, wait delay cycles |
| 0x1 | `SET` | [11:9] pin 0-7, [8] value, [7:5] ignored | delay | Drive pin to value, enable its output |
| 0x2 | `CLR_OE` | [11:9] pin, rest ignored | delay | Release pin, output enable off. Open-drain release for I2C |
| 0x3 | `OUT` | [11:7] count-1 (count 1-32), [6:5] dest | delay | Shift count bits out of X (see below) |
| 0x4 | `IN` | [11:7] count-1, [6:5] source | delay | Shift count sampled bits into X |
| 0x5 | `MOV` | [11:9] dest, [8:6] source, [5] ignored | delay | Copy between registers (codes below) |
| 0x6 | `WAIT` | [11] polarity, [10:8] pin, [7:5] timeout high | [4:0] timeout low | Stall until pin == polarity or timeout; no delay field |
| 0x7 | `JMP` | [11:9] condition, [8] must be 0, [7:5] target high | [4:0] target low | Conditional jump to 8-bit target; no delay |
| 0x8 | `DECJ` | [11:5] target high 7 bits | [4] target low bit, [3:0] delay | If Y != 0: Y = Y-1, jump to target. Else fall through |
| 0x9 | `PUSH` | [11] block flag, rest ignored | delay | Push X to RX FIFO (tagged with engine ID), clear X |
| 0xA | `PULL` | [11] block flag, rest ignored | delay | Pull TX FIFO word into X |
| 0xB | `IRQ` | [11:9] flag 0-7, [8] set/clear, rest ignored | delay | Set or clear an inter-engine IRQ flag |
| 0xC | `SIDE` | [11:9] pin, [8] value, rest ignored | delay | Same as `SET`; documented for side-set style clock toggling so programs read clearly |
| 0xD | `LDI` | [11:5] immediate high 7 bits | [4:0] immediate low 5 bits | Y = 12-bit immediate, zero-extended. No delay |
| 0xE | `SHIFTDIR` | [11] direction, rest ignored | delay | X shift direction: 0 = MSB first (left), 1 = LSB first (right) |
| 0xF | `HALT` | ignored | ignored | Stop engine, set STATUS.halted, PC freezes |

### OUT destinations and IN sources

<<<<<<< HEAD
`OUT` dest codes (bits [6:5]): `00` pin, `01` Y, `10` unused,
`11` discard. `OUT` shifts one bit per engine tick, so `OUT n` takes
n ticks, then delay applies; `OUT 1` is single-cycle. Pin dest drives
pin[pin-base] with each bit in sequence. Serial programs use `OUT 1`
per bit with delay as the bit period, so protocol timing is unchanged
by the multi-cycle shift (it exists to remove the barrel shifters,
see docs/area.md). Final X/Y values are identical to a one-cycle
shift by n for every count, direction, and dest.

`IN` source codes (bits [6:5]): `00` pin, `01` Y, `11` zero. `IN n`
samples/shifts one bit per tick for n ticks, then delay applies.
Pin source samples pin[pin-base] each tick. Bits shift into X from
the end opposite the shift direction, so a word assembled bit by
bit reads correctly in both `SHIFTDIR` modes.
=======
`OUT` dest codes (bits [6:5]): `00` pin group, `01` Y, `10` unused,
`11` discard. Pin-group `OUT 1` drives pin[pin-base]; count > 1 drives
the pin group in parallel. `OUT` moves all count bits in one cycle, then
delay applies. It does **not** take count cycles. Serial programs use
`OUT 1` per bit with delay as the bit period.

`IN` source codes (bits [6:5]): `00` pins, `01` Y, `11` zero. `IN 1`
samples pin[pin-base]; count > 1 samples the pin group at once (parallel
capture). Bits shift into X from the end opposite the shift direction,
so a word assembled bit by bit reads correctly in both `SHIFTDIR` modes.
>>>>>>> 0b60dd99792f247bac443a879d663785287d1fb4

### MOV register codes

0 = X, 1 = Y, 2 = PINS (sampled pin group), 3 = PC, 4 = STATUS,
5 = PINBASE. `MOV PINBASE, Y` takes Y[2:0]; it is what lets one engine
run full-duplex SPI, switching pin-base between MOSI `OUT` and MISO
`IN` phases.

### WAIT

`WAIT polarity, pin, timeout`: timeout is 8 bits (bits [7:0]), 0 means
wait forever. On timeout expiry the engine proceeds and sets
STATUS.wait_timeout; `JMP` condition 3 tests that flag. `WAIT` samples
the synchronized pin input, so reaction latency is 2-3 core cycles.
Clock-stretch tolerance in I2C is `WAIT 1, SCL, timeout` after releasing
SCL.

### JMP conditions

Bits [11:9] condition, bit [8] must be 0, bits [7:0] target. No delay.

| Cond | Meaning |
|---|---|
| 0 | always |
| 1 | X == 0 |
| 2 | Y == 0 |
| 3 | wait_timeout flag set (last `WAIT` timed out) |
| 4 | IRQ flag Y[2:0] is set |
| 5 | pin[pin-base] reads high |
| 6 | RX FIFO not full |
| 7 | TX FIFO not empty |

### DECJ

Bits [11:4] target address, bits [3:0] delay 0-15. If Y != 0 before the
instruction: Y = Y - 1 and jump to target. Else fall through with Y
unchanged. This is the loop counter; every protocol bit loop uses it.
Note the exact semantics: a loop entered with Y = N executes its body
N+1 times if the body runs before the first `DECJ`... programs should
load Y = count-1 for a count-iteration body-then-`DECJ` loop, and the
assembler listing plus ISA tests pin this down cycle-exactly. When in
doubt, count from the listing, not from intuition.

### PUSH / PULL blocking

Block flag (bit [11]): with block = 1, `PUSH` stalls while the RX FIFO
is full and `PULL` stalls while the TX FIFO is empty. With block = 0:
`PULL` on empty leaves X unchanged and sets STATUS.pull_empty; `PUSH`
on full sets STATUS.push_full. Simultaneous `PUSH` from two engines is
arbitrated round-robin; the loser stalls one cycle.

## Timing model

- 1 instruction = 1 engine tick + delay-field cycles (where present).
- Engine tick = core clock / (divider + 1), divider set by host command
  `0x0D`, default 0. At the 60 MHz target, divider 0 gives a 16.67 ns
  tick.
- `delay_cycles N` pseudo-instruction (assembler): N <= 31 expands to a
  delay-field `NOP`; larger N expands to an `LDI`/`DECJ` loop. The
  assembler prints the exact cycle count of the expansion and errors if
  it cannot hit N within 1 cycle. Program timing math uses the
  assembler's printed numbers, never hand counts.

Standard rates at 60 MHz, divider 0:

| Protocol | Rate | Cycles/bit |
|---|---|---|
| UART | 9600 baud | 6250 |
| UART | 115200 baud | 521 (520.8 exact, 0.04% error) |
| UART | 921600 baud | 65 |
| SPI master | 1 MHz SCK | 60 per SCK period |
| SPI master | 10 MHz SCK | 6 per SCK period |
| I2C master | 100 kHz | 600 per SCL period |
| I2C master | 400 kHz | 150 per SCL period |
| JTAG | 1 MHz TCK | 60 |

## Worked example: SPI bit loop

MSB-first, mode 0 style, pin-base = MOSI, SCK toggled explicitly. Six
instructions move 8 bits, which is the whole ISA story in miniature:
shift, delay as timing, `DECJ` as loop.

```asm
        shiftdir msb          ; X shifts left, MSB first
        ldi 7                 ; DECJ loop: 8 iterations, Y = count-1
bit_loop:
        out 1 delay 2         ; MOSI = next bit of X, setup time
        set SCK, 1 delay 2    ; SCK high, slave samples
        set SCK, 0            ; SCK low
        decj bit_loop         ; next bit, or fall through after 8
```

Cycle count per bit comes from the assembler listing (instruction +
delay fields); the program header states the resulting SCK rate and
error. Full programs are in `programs/`, each with pins, owner config,
pin-base, divider, rate math, register use, and FIFO contract in its
header comment.

## Assembler syntax (summary)

One instruction per line, `label:` at line start, `;` comments,
case-insensitive mnemonics. Directives: `.engine N`, `.pin name = index`,
`.equ NAME value`. Examples: `set 3, 1 delay 5`, `out 1 delay 12`,
`jmp y_zero, loop`, `decj loop delay 3`, `wait 1, 6, timeout 200`,
`ldi 520`, `mov pinbase, y`, `push`, `pull block`, `irq set 0`,
`shiftdir lsb`, `halt`, `nop delay 31`, `delay_cycles 521`.

Hard assembler errors: program over 128 instructions, jump target over
127 or undefined label, delay over 31 on a delay-field instruction
(over 15 on `DECJ`), pin index over 7, unknown mnemonic, `LDI` over
4095. Programs declaring `.i2c_pins` are also linted: no `SET 1` may
target an I2C pin, because I2C release is `CLR_OE`, never drive high.
