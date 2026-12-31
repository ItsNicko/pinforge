# AI use disclosure

AI tools are allowed in this competition and their use must be described.
This file is filled truthfully as work happens, dated, not reconstructed
from memory at the end. Specific caught-bug examples are recorded because
vague disclosure reads as hiding.

## Summary

- **What AI generated:** the execution plan, RTL drafts, test suites and
  Python protocol/golden models, the assembler, example programs, host
  library and demos, and documentation including this file.
- **What Nickolas Franco directed and decided:** the decision to enter,
  architecture scope (four programmable pin engines; UART + SPI + I2C
  core, JTAG as the flexibility proof; USB/Ethernet explicitly declined),
  the cut list and kill criteria, protecting his CSWA exam on Jan 9,
  2027, the Jan 17, 2027 submission target ahead of the Jan 18 deadline,
  and the final submission decision itself. Routine execution inside the
  plan (implementation, tests, docs) was delegated to AI agents; major
  decisions (scope changes, cuts, publishing, submitting) go to Nick.
- **How AI output was verified:** simulation and golden-model tests, not
  trust. Assembler golden encodings, cocotb ISA/host/protocol suites
  against Python models written from the ISA spec, constrained-random
  programs compared cycle-by-cycle against a golden engine model,
  gate-level simulation after PnR, and Tiny Tapeout precheck. No claim
  in this repo is stated as measured until a test or tool run produced
  the number; placeholders are marked _pending_.
- **Known AI failure modes to watch** (from the plan, checked by tests):
  shift-direction/bit-order bugs, host SPI clock-domain-crossing bugs,
  multi-engine contention, I2C open-drain/ACK/clock-stretch bugs, and
  subtle RTL bugs that only random testing against an independent model
  catches. Each has a dedicated test layer in
  [verification.md](verification.md).

## Dated log

### 2026-12-29

- Nick reopened the Jane Street Protocol Emulator ASIC entry ("design the
  chip") after dropping it on Dec 22, 2026 to protect CSWA prep. CSWA
  Jan 9, 2027 remains protected; ASIC work Jan 5-9 is capped maintenance
  only.
- AI generated the full execution plan (architecture, ISA, host
  protocol, area budget, verification plan, schedule, gates, cut list)
  under Nick's direction. Key decisions recorded in the plan: 4 engines,
  asymmetric-depth [48,32,64,112]x16 flop program memory (no SRAM macro, schedule-risk
  reasoning in [architecture.md](architecture.md)), 16-bit ISA with
  delay field and SHIFTDIR, host SPI slave with 13 commands, pin
  ownership rule, 60 MHz clock target with 50/40 MHz fallback ladder.
- AI generated this documentation set (README, architecture, ISA, host
  protocol, verification, area, AI use, writeup), `info.yaml`, host
  library and demos, and CI workflows, from the plan. GDS/precheck had
  not been run at this point and the docs say so; area/verification
  numbers are marked placeholders, not invented.
- RTL, tests, assembler, and programs: AI-generated in parallel work
  streams under the same plan. _Update this entry with what landed and
  what the first test runs caught._

### _Add dated entries as work happens_

For each entry: what was generated, what Nick decided, what verification
ran, and any AI bug a test caught (with the failing test named). Entries
to add at minimum: first ISA test run, first synthesis numbers, first
PnR/precheck result, random-test campaign result, design freeze
(Jan 12, 2027), submission (Jan 17, 2027, Nick's explicit go).
