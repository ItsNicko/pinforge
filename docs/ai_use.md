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
