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
<<<<<<< HEAD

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
=======
>>>>>>> 0b60dd99792f247bac443a879d663785287d1fb4
