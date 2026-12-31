# PinForge verification

Verification is a judging criterion, not overhead, so it is treated as a
second product. This document is written as tests are built, with real
numbers, updated at every gate. **Numbers below marked _pending_ do not
exist yet** (as of Dec 29, 2026) and will be replaced by tool output with
date and commit, never by estimates. A suite counts as passing only with
exit code 0, zero assertion failures, zero cocotb errors, no X/Z in
checked outputs, and its key measurements printed. Silent green is not
green.

## Layers

1. **Assembler unit tests** (`tools/test_assembler.py`, pytest): golden
   encoding for every opcode, label resolution forward and backward,
   `delay_cycles` expansion cycle counts for N in
   {0, 1, 31, 32, 100, 521, 10000}, and every error case raising
   (program > engine depth, jump target out of depth or undefined label, delay > 31,
   pin > 7, unknown mnemonic, LDI > 4095, I2C `SET 1` lint).
   Result: _pending_.
2. **Engine ISA tests** (`test/test_engine.py`, cocotb): every opcode,
   delay field exact cycle counts, DECJ loop counts, WAIT polarity and
   timeout flag, JMP every condition, OUT/IN both shift directions with
   known patterns, PUSH/PULL blocking and non-blocking, IRQ
   set/clear/test, HALT and restart, pin-base switching.
   Target: 100% opcode coverage, delay values {0, 1, 31} checked
   cycle-exact, no X propagation in checked signals.
   Result: _pending_.
3. **Host protocol tests** (`test/test_host.py`): every command
   0x01-0x0D, LOAD then READ_PROG readback byte-identical for a full
   112-word program, unknown command returns 0xEE, VERSION bytes exact,
   FIFO levels after push/pop sequences, STATUS bits in each engine
   state, SCK at 10 MHz and at 100 kHz both pass.
   Result: _pending_.
4. **Protocol tests** (cocotb with Python models in `test/models.py`):
   - UART (`test/test_uart.py`): TX waveform decoded by model at 9600 /
     115200 / 921600 baud, RX fed by model at 3 bauds ±2% offset
     (receiver must still decode), framing-error case, back-to-back
     bytes, 256 random bytes each direction. Printed baud errors must
     be under 1%. Result: _pending_.
   - SPI (`test/test_spi.py`): modes 0-3, 1 and 10 MHz, model slave
     with known MISO pattern, MOSI captured and checked, CS timing
     checked, 64 random bytes per mode. Result: _pending_.
   - I2C (`test/test_i2c.py`): 100 and 400 kHz, model slave ACK, NACK
     on address, NACK mid-write, clock stretch 50 µs, read with ACK
     then NACK, repeated START if the program supports it (else
     documented absence plus STOP+START path tested). Bus timing
     assertions tLOW / tHIGH / tSU;DAT within I2C spec minimums,
     measured from waveform timestamps and printed.
     Measured timings: _pending_.
   - JTAG (`test/test_jtag.py`): IDCODE read exact against a Python TAP
     model, TAP walk checked state by state. IDCODE value used:
     _pending (chosen in test, recorded here when run)_.
5. **Concurrency tests** (`test/test_concurrent.py`): 4-engine demo
   traffic (UART TX/RX + SPI + I2C models on all pins simultaneously),
   RX FIFO arbitration with simultaneous PUSH from 2 engines, pin
   ownership non-owner write ignored, IRQ synchronization pattern, one
   engine halted while others run. Result: _pending_.
6. **Constrained random tests** (`test/test_random.py`): random valid
   programs from a safe instruction subset (no HALT, bounded DECJ loops,
   WAIT with timeout only) run against a Python golden model of the
   engine written from [isa.md](isa.md), not transliterated from the
   Verilog, or it proves nothing. Compare X, Y, PC trace, pin writes,
   and FIFO pushes cycle by cycle, 10,000+ instructions per seed, at
   least 20 seeds in CI, 200 seeds in the final pre-submission run.
   Seeds run / mismatches: _pending_.
7. **Formal** (if time, timeboxed 4 hours total, after protocol tests
   pass): FIFO never overflows/underflows (SymbiYosys, bounded depth
   32), engine PC always in [0, depth), pin OE only changes on owner
   writes. Each result, pass or timeout, reported here with tool and
   depth. Status: _not started; first item on the cut list if schedule
   slips, and its absence will be stated, not hidden_.
8. **Gate-level simulation**: after first full PnR, cocotb UART and host
   tests against the gate-level netlist (SDF if the flow provides it,
   else zero-delay). Same assertions as RTL. Gate-level failures that
   RTL passes mean reset, X-propagation, or timing assumptions are
   wrong; fix root cause, never weaken the test. Status: _pending PnR_.

## Coverage targets and mapping

Functional coverage is reported as a mapping table (item -> test name),
which beats a percentage with no provenance. Fill in as suites land;
an item with no test name is a gap, stated as a gap.

| Coverage item | Test | Status |
|---|---|---|
| Opcodes executed 16/16 | _pending_ | _pending_ |
| JMP conditions 8/8 | _pending_ | _pending_ |
| WAIT timeout, both paths | _pending_ | _pending_ |
| Delay values {0, 1, 31} cycle-exact | _pending_ | _pending_ |
| OUT/IN both shift directions | _pending_ | _pending_ |
| PUSH/PULL blocking + non-blocking | _pending_ | _pending_ |
| FIFO full / empty / boundary | _pending_ | _pending_ |
| RX FIFO simultaneous-PUSH arbitration | _pending_ | _pending_ |
| Pin ownership, non-owner write ignored | _pending_ | _pending_ |
| Host commands 13/13 | _pending_ | _pending_ |
| Unknown command -> 0xEE | _pending_ | _pending_ |
| READ_PROG full 112-word readback | _pending_ | _pending_ |
| Host SCK 10 MHz and 100 kHz | _pending_ | _pending_ |
| UART 3 bauds, ±2% RX offset, framing error | _pending_ | _pending_ |
| SPI modes 0-3, 1 + 10 MHz | _pending_ | _pending_ |
| I2C ACK/NACK/stretch/read, timing assertions | _pending_ | _pending_ |
| JTAG IDCODE + TAP walk | _pending_ | _pending_ |
| 4-engine concurrent demo traffic | _pending_ | _pending_ |
| Random programs vs golden model | _pending_ | _pending_ |
| Gate-level UART + host | _pending_ | _pending_ |

## Results log

One row per gate run: date, commit, command, result, key measurements.
Empty until the first suite runs.

| Date | Commit | Suite / command | Result | Measurements |
|---|---|---|---|---|
| _pending_ | | | | |

## How to run

```sh
pip install cocotb pytest   # plus Icarus Verilog from your package manager
pytest tools/test_assembler.py
cd test && make
```

CI runs the same commands on push (`.github/workflows/test.yaml`).

## Measured results, Dec 29 2026 (local)
- Assembler: `pytest tools/test_assembler.py` **99 passed**.
- cocotb (Icarus Verilog 12, cocotb 2.1): **12/12 tests pass**
  (`cd test && make`): host version/unknown-0xEE/112-word readback,
  ISA basic, shift/PUSH/PULL, WAIT timeout+IRQ, pin ownership,
  4-engine PUSH arbitration, UART TX/RX (4+3 bytes, 521 cycles/bit),
  SPI modes 0-3 (MOSI 0xA6, MISO 0x59 each), I2C write (captured
  0xA0/0xC3, address-ACK status bit), JTAG IDCODE 0x0BA00477,
  16 random UART TX bytes (seed 1234), 4-engine concurrent demo.
- Program sizes: uart_tx 60, uart_rx 58, spi_master 127 (all modes),
  i2c_master 108, jtag_idcode 41; all within engine depths [48,32,64,112].
- Bugs caught by tests: LOAD_PROG hi/lo byte parity inverted;
  host byte counter 8-bit wrapped during 259-byte load (widened to 9).
- Not yet done: golden-model random program test (plan layer 6),
  formal, gate-level sim, I2C read/NACK/stretch cocotb cases
  (program-level Python sim covered them; RTL cocotb covers write+ACK),
  baud sweep beyond 115200, 64-byte SPI random per mode.
- Known limitation: shared TX FIFO; host must sequence pushes so the
  intended engine pulls each word (stagger start/push). Documented in
  concurrent demo test.
