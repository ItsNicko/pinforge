# PinForge programs

Assembler: `tools/assembler.py`. Programs: this directory. Program memory
is 128 instructions per engine; every program here fits.

```
python3 tools/assembler.py programs/uart_tx.pf -o uart_tx.bin --hex --listing
python3 tools/assembler.py programs/spi_master.pf -D MODE=3 -o spi3.bin
python3 -m pytest tools/test_assembler.py
```

Output `.bin` is raw big-endian 16-bit words. `.hex` is one word per line.
The listing shows address, encoding, static cycle cost, and source.

## Engine semantics the programs assume (RTL contract)

Clock: 60 MHz engine tick unless the host sets the clock divider.
Every instruction costs 1 cycle plus its delay field (DECJ: 1 + delay[3:0]).
WAIT/JMP/LDI/HALT cost 1 plus any stall. Pin inputs are synchronized
(2-3 cycle latency on WAIT/sample).

Shift direction (`SHIFTDIR`, 0 = MSB/left, 1 = LSB/right) controls X and Y:

| Op | MSB mode (0) | LSB mode (1) |
|---|---|---|
| `OUT 1` (pin) | drive pin[pinbase] with X[31], OE on, X <<= 1 | drive pin[pinbase] with X[0], OE on, X >>= 1 |
| `OUT n, discard` | X <<= n | X >>= n |
| `OUT n, y` | Y = (Y<<n) \| X[31:32-n], X <<= n (append) | Y = (Y>>n) \| (X[n-1:0]<<(16-n)), X >>= n (append) |
| `IN 1` (pins) | X = (X<<1) \| pin[pinbase] | X = (X>>1) \| (pin[pinbase]<<31) |
| `IN n, y` | X = (X<<n) \| Y[15:16-n], Y <<= n | X = (X>>n) \| (Y[n-1:0]<<(32-n)), Y >>= n |
| `IN n, zero` | X <<= n | X >>= n |

IN alignment, the classic bug farm, stated plainly:

- MSB mode, 8x `IN 1`: first bit sampled ends at X[7], byte in X[7:0].
- LSB mode, 8x `IN 1`: first bit sampled ends at X[24], byte in X[31:24]
  (b7 at bit 31). `OUT 24, discard` (X >>= 24) brings it to X[7:0].

Other semantics:

- `DECJ target`: if Y != 0 then Y -= 1 and jump, else fall through.
  A loop with Y = n-1 runs its body n times.
- `WAIT pol, pin, timeout`: stall until pin == pol (wait_timeout flag
  cleared) or timeout cycles pass (flag set). Timeout 0 waits forever.
  The flag always reflects the most recent WAIT. Programs also use
  WAIT with the opposite polarity and a timeout as a timed stall
  (it always times out); stretch checks are separate WAITs tested
  immediately with `JMP wait_timeout`.
- `JMP` conditions: 0 always, 1 X==0, 2 Y==0, 3 wait_timeout,
  4 IRQ[Y[2:0]] set, 5 pin[pinbase] high, 6 RX not full, 7 TX not empty.
- `MOV` registers: 0=X, 1=Y, 2=PINS, 3=PC, 4=STATUS, 5=PINBASE.
  `MOV pinbase, y` sets pinbase = Y[2:0]. `MOV pins, x` drives
  pin[pinbase] with X[0], OE on, other pins unchanged (same for Y).
  `MOV x, pins` / `MOV y, pins` read all 8 pin levels.
  `MOV x, status` / `MOV y, status` read STATUS: bit0 running,
  bit1 halted, bit2 wait_timeout, bit3 pull_empty, bit4 push_full,
  bits[15:8] = IRQ flags 7..0. (I2C status word relies on the IRQ byte.)
  MOV to Y truncates to 16 bits; MOV from Y zero-extends.
- `PUSH block` / `PULL block` stall while RX is full / TX is empty.
  PUSH clears X. Non-blocking PULL on empty leaves X unchanged.
- `SET`/`SIDE` drive a pin and enable its output. `CLR_OE` releases it.
  Only the pin's owner engine affects it (host sets owners at load time).
- `delay_cycles N` pseudo-instruction: exactly N cycles (0..100000).
  N=0 emits nothing, 1..32 is one NOP with delay N-1, larger N is an
  LDI/DECJ loop (split into chunks above ~65k). It clobbers Y.
  `delay_nops N`: exactly N cycles of NOP-delay chunks, preserves X
  and Y, emits ceil(N/32) words. Use it inside bit loops whose
  counter lives in Y. The listing reports actual cycles for both.

Assembler syntax: labels `name:`, `;` comments, case-insensitive
mnemonics, `.pin name = index`, `.equ NAME expr`, `.engine N`,
`.i2c_pins 6, 7` (lint: hard error on SET/SIDE 1 to those pins),
`.rept N` / `.endr`, `.if expr` / `.else` / `.endif`, `-D NAME=VALUE`
to override an `.equ`. Hard errors: program over 128 instructions,
jump target over 127 or undefined, delay over 31 (DECJ over 15),
pin over 7, unknown mnemonic, LDI over 4095.

## Programs

Default pin map (concurrency demo): P0 UART TX, P1 UART RX, P2 SPI SCK,
P3 SPI MOSI, P4 SPI MISO, P5 SPI CS, P6 I2C SDA, P7 I2C SCL.
JTAG uses its own owner config (P0 TCK, P1 TMS, P2 TDI, P3 TDO).

### uart_tx.pf (60 words) — 115200 baud 8N1

Owner P0, host pinbase 0, divider 0. 521 cycles/bit (115163 baud, -0.03%).
Host PUSHes one TX word per byte, byte in bits[7:0]; LSB-first OUT
consumes X[0] first, so no alignment shift is needed. Idle high,
start bit, 8 data bits, stop bit, loop. PULL blocks when starved.

### uart_rx.pf (58 words) — 115200 baud 8N1

Owner P1, host pinbase 1, divider 0. WAIT for start edge, verify at
half-bit (false-start rejection), sample 8 bits LSB-first at bit
centers, check stop bit. PUSHes one RX word per byte: bits[7:0] byte,
bit8 framing-error marker (1 = stop bit was low).

### spi_master.pf (127 words) — SPI master, 1 MHz, modes 0-3

Owner P2-P5, host pinbase 3, divider 0. Assemble per mode:
`-D MODE=0..3` (CPOL = MODE/2, CPHA = MODE%2); host loads the variant.
SCK period 60 cycles. Host PUSHes one TX word per byte (bits[7:0]);
engine PUSHes one RX word per byte (bits[7:0]). CS asserts per byte.
Full duplex on one shift register: TX bits are spread into every other
bit of X so each OUT 1 (MOSI, pinbase 3) / IN 1 (MISO, pinbase 4) pair
consumes one TX bit and inserts one MISO bit; received bits are then
compacted into Y. Bits are unrolled because pinbase switching needs
LDI, which clobbers Y, so no DECJ counter survives the transfer.

### i2c_master.pf (115 words) — I2C master, ~100 kHz

Owner P6/P7, host pinbase 6, divider 0, external pull-ups required
(4.7k to 3.3V). Open-drain only: SET pin,0 to pull low, CLR_OE to
release, never SET 1 (`.i2c_pins` lint enforces it). SCL low ~300
cycles, high ~299, period ~599 cycles = 100.2 kHz; tLOW/tHIGH exceed
standard-mode minimums. Clock stretch: WAIT on SCL high with
255-cycle (4.25 us) timeout after every release; longer stretch
aborts with the timeout status bit. Host RESET_ENGINES before first
start (IRQ flags must start cleared) and waits >= 5 us between
transactions (bus-free time after STOP is the host's job).

FIFO contract, all TX words are byte in bits[31:24], flag in bit23:

- Word 0: byte = (addr7<<1)|rw, flag = rw (1 = read).
- Then one word per data byte, flag = last (1 on the final byte).
  Write: byte = data. Read: byte ignored (dummy), one per byte to
  read. At least one data/dummy word is required.
- RX: read bytes first (one word each, byte in bits[7:0]), then
  exactly one status word (STATUS register): bit14 rw, bit13 stretch
  timeout, bit12 data NACK seen, bit11 address ACK received,
  bit15 last-byte flag, bit2 wait_timeout, bit0 running.
  Write transfers PUSH only the status word.
- Address NACK: STOP + status; remaining TX words are not consumed
  (host flushes TX FIFO). Data NACK: transfer continues to the last
  byte; status bit12 records it. Read bytes are ACKed except the
  last, which is NACKed before STOP.

### jtag_idcode.pf (41 words) — JTAG IDCODE read, 1 MHz TCK

Owner P0-P3 in its own config, host pinbase 3 (TDO), divider 0.
TAP walk: Test-Logic-Reset (TMS=1, 5 clocks) -> Run-Test/Idle ->
Select-DR-Scan -> Capture-DR -> Shift-DR (32 bits, TMS=1 on the
last) -> Exit1-DR -> Update-DR -> Run-Test/Idle -> HALT. TDI held
at 1. TDO sampled during TCK low. PUSHes one RX word: the 32-bit
IDCODE, bit0 = first TDO bit. Host restarts the engine to re-read.

## Verification note

These programs were checked by assembling all five (plus SPI modes
0-3) and by cycle-level Python simulation against protocol models
(UART decode/framing error, SPI slave in all 4 modes, I2C slave
write/read/address-NACK/clock-stretch, JTAG TAP with IDCODE
0x0BA00477). That simulation is a development check, not a substitute
for the cocotb RTL tests in the verification plan.
