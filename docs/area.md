# PinForge area and physical results

Honest-numbers rule: every measured number here comes from tool output,
recorded with date and commit. **As of Dec 29, 2026, synthesis, PnR,
GDS, and precheck have not been run.** GDS/precheck run in GitHub
Actions (`.github/workflows/gds.yaml`, Tiny Tapeout ttihp27a) once the
repo is pushed by Nick; until then the measured columns stay _pending_
and nothing here should be quoted as a result.

## Budget

32 tiles (8x4), roughly 1K logic cells per tile, about 32,000 cells.
Target utilization after PnR: 55-75%. Above 85% routing gets hard and
timing closure at the 60 MHz target gets unlikely; leave room for clock
tree buffers. Clock target 60 MHz (16.67 ns), fallback ladder 50 MHz
then 40 MHz, with the closed frequency recorded below, never rounded up.

## Pre-synthesis estimates (estimates, not results)

Cell-equivalent estimates from the design plan, to be replaced by real
synthesis numbers at the first synthesis run:

| Block | Estimate | Notes |
|---|---|---|
| Program memory 4x128x16 flops + write decode + read mux | 8,500 | Biggest block; 128:1 x 16 read mux per engine is real area |
| 4x engine datapath (X 32b shifter, Y 16b, PC, delay ctr, decode) | 4 x 900 = 3,600 | Bidirectional variable-count shifter is the fat part |
| Pin fabric (8 pins: value, OE, owner, synchronizer) | 400 | |
| RX FIFO 16x34 + TX FIFO 16x32 + pointers + arbitration | 1,600 | |
| Host SPI slave + command decoder + register writes | 1,200 | Includes synchronizers and edge detect |
| Clock divider, reset sync, IRQ flags, status, glue | 300 | |
| Subtotal | ~15,600 | |
| With routing/clock-tree margin at 1.4x | ~21,800 | About 68% of 32k. Healthy if true |

## Measured results log

One row per synthesis / PnR / GDS run. Empty until the first run exists.

| Date | Commit | Run | Cells | Utilization | Worst slack @ period | Precheck | Evidence |
|---|---|---|---|---|---|---|---|
| _pending_ | | stub GDS (Gate 0) | | | | | _Action run URL_ |
| _pending_ | | first synthesis (Yosys) | | | | n/a | |
| _pending_ | | first full TT flow | | | | | _Action run URL_ |
| _pending_ | | final frozen design (Gate 9) | | | | | _Action run URL + GDS artifact_ |

Final closed clock frequency: _pending_. GDS artifact: _pending_.
Precheck status: _not yet run_.

## Fallback cuts, in order, if over budget or unroutable

1. FIFO depth 16 -> 8 (saves ~800) if the overage is small; cheapest
   story cost.
2. Program depth 128 -> 64 per engine (saves ~4,000); programs rechecked
   against 64, I2C program is the risk.
3. Engines 4 -> 3 (saves ~2,900 including its memory); concurrency demo
   shrinks.
4. X register 32 -> 16 bits (saves ~600); FIFO words and host protocol
   change, only if desperate.

Never cut: delay field, WAIT, CLR_OE, SHIFTDIR, READ_PROG readback,
synchronizers. Those are the flexibility and correctness story.

Stretch, only if utilization is under 55% after PnR and only before the
Jan 12, 2027 design freeze: `PROG_DEPTH` 128 -> 256, one parameter,
re-run all gates, update docs. After Jan 12 the design is frozen.

## SRAM note

No SRAM macro in v1, so the Tiny Tapeout CMOS5L SRAM power pitfalls
(power grid cutting stripes around macros, LEF-only edits leaving the
macro unpowered) do not apply. If a stretch or fallback ever adds SRAM:
follow the TT CMOS5L SRAM example's ExtendPowerStripes step exactly,
never edit LEF alone, verify LVS match and an IR-drop report showing all
VPWR/VGND connected, and record those checks here with report excerpts.
KLayout DRC is the sign-off; Magic DRC markers inside a macro are
non-fatal.

## Measured, Dec 29 2026 (local, pre-push)
- Yosys 0.33 generic synthesis (`synth -top tt_um_pinforge`): **31,979
  generic cells** (9,419 DFFE + ~12.9k mux + logic). Generic cells are
  not IHP-mapped cells; treat as budget proxy vs ~32k plan estimate.
  History: 40,926 first cut -> split prog-mem arrays -> shared readback
  port (32,500) -> IN datapath simplification (29,452) -> OUT/IN
  Y-append semantics required by programs (31,979 final).
- PnR utilization, slack, closed frequency: pending GitHub Actions
  GDS run after Nick pushes. 60 MHz remains target, not a claim.

## Dec 31, 2026: GDS placement failure, diagnosis and shrink

First two GDS runs (density 60, then 85) failed identically:
`OpenROAD.GlobalPlacement` / `[GRT-0010] Instance _117874_ is not
placed`, same instance both times. Density having no effect points
away from raw area and at floorplan config: `src/config.json` was
hand-written and lacked the template's `FP_SIZING: "absolute"` (plus
margins/PDN/CTS keys). The tt-gds-action merges a generated
`user_config.json` carrying `DIE_AREA` for 8x4
(1724.16 x 710.64 um, tt-support-tools ihp-sg13cmos5l tile_sizes)
over `src/config.json`; without absolute sizing that DIE_AREA is
not expected to take effect. Config is now the
ttihp-verilog-template config with density 75 and clock 20 ns.
This is a diagnosis, not a proven fix, until the next Actions run.

Generic Yosys 0.33 synthesis, measured Dec 31 (`synth -top
tt_um_pinforge`, hierarchy cell count):
- Before: 31,967 cells (prog_mem 17,007 = 8,192 DFFE + 8,128 read
  muxes; engine 2,586 each; FIFOs ~1,100 each). Reproduces the
  Dec 29 31,979 claim within tool-version noise.
- After: 27,249 cells (-4,718, -14.8%). Changes: OUT/IN shift
  1 bit/tick (engine 2,586 -> 1,675 each, barrel shifters gone,
  count=1 timing unchanged) and FIFO depth 16 -> 8.
- Program depth stays 128: SPI (127) and I2C (115) programs need
  it, and prog_mem is the remaining dominant block. If placement
  still fails with the template config, next cuts are program
  depth (requires SPI/I2C program rewrites) or an SRAM macro
  (power-integration risk, see SRAM note above).
- Tests after shrink: assembler 99/99, cocotb 12/12 (UART, SPI
  modes 0-3, I2C, JTAG, concurrency all pass).

## Dec 31, 2026 v3: placement still failed, aggressive shrink

Third GDS run (template config, density 75) still failed
GlobalPlacement GRT-0010, instance count down 117,874 -> 87,707,
and GPL-0302 reported target density 0.75 too low for the available
free area. So the template config helped but raw area is still the
blocker. v3 changes:

- `PL_TARGET_DENSITY_PCT` 75 -> 90 (not 95: routing congestion
  headroom), `SYNTH_STRATEGY: "AREA 0"` explicit (LibreLane default).
- Program memory 4x128 -> asymmetric depths [48, 32, 64, 112]
  (256 words total, half). Sized to demo programs; assembler
  enforces per-engine depth via `.engine`.
- New DELAY imm12 opcode (0xC, was SIDE alias of SET; `side` still
  assembles, to SET). delay_cycles/delay_nops expand to DELAY words,
  preserving X/Y. UART TX 60 -> 12 words, UART RX 58 -> 18.
- MOV immediate source (src 6, `mov pinbase, N`): SPI transfer is
  now a DECJ loop instead of 8x unrolled, 127 -> 57 words, SCK
  period still 60 cycles, all 4 modes.
- `irq clear all` (idx 0 + clear): I2C 115 -> 108 words.
- FIFO depth 8 -> 4. Host must drain RX / not queue >4 TX words.
- Program sizes now: uart_tx 12/48, uart_rx 18/32, spi 57/64,
  i2c 108/112, jtag 41/48. Demo concurrency unchanged.

Generic Yosys synthesis, same method both sides (YoWASP Yosys 0.72,
`synth -top tt_um_pinforge`, hierarchy count; counts run higher
than the 0.33 numbers above, compare within this pair only):
- v2 code remeasured: 31,512 cells (prog_mem 22,834).
- v3: 20,397 cells (-11,115, -35.3%; prog_mem 11,428, FIFOs
  1,126 -> 546, engines ~1,400 -> ~1,600 each from the 12-bit
  delay counter and immediate MOV).
- Tests after v3: assembler 105/105, cocotb 12/12 (icarus; UART,
  SPI modes 0-3, I2C write, JTAG, concurrency). Concurrent demo
  RX level hits 4, i.e. the depth-4 FIFO exactly full; host drain
  discipline matters now.

## Dec 31, 2026: timing failure at 50 MHz, fallback to 40 MHz

v3 (density 90, clock 20 ns) completed placement, routing, and LVS
(circuits match uniquely, no hold violations) but failed the deferred
setup checker in nom_slow_1p08V_125C, with max slew/cap warnings.
Likely critical path: pc register -> prog_mem modulo wrap ->
112:1 async read mux (engine 3) -> engine decode/MOV/JMP logic ->
x/y/pc registers. Pipelining fetch would change instruction timing
semantics across branches/stalls, so the honest fallback is taken:
CLOCK_PERIOD 25 ns (40 MHz), info.yaml clock_hz 40000000,
PL/GRT resizer setup slack margins 0.3 ns, post-GRT resizer timing
on, design-repair slew/cap margins 40% (placement and GRT),
MAX_FANOUT_CONSTRAINT 16. 60 and 50 MHz are not claimed; protocol
rates computed at 60 MHz scale by 2/3 at 40 MHz unless retuned.
Closure still unproven until the next Actions run.
