#!/usr/bin/env python3
"""PinForge concurrency demo: four protocols at once.

Loads UART TX (engine 0, P0), UART RX (engine 1, P1), SPI master
(engine 2, P2-P5), and I2C master (engine 3, P6-P7) from programs/,
sets pin owners and pin-bases per the default demo pin map, starts all
four engines, pushes traffic, and reads back the RX FIFO.

Usage:
    python3 host/demo_concurrent.py --mock          # no hardware
    python3 host/demo_concurrent.py --bus 0 --device 0 --speed 1000000

--mock runs against MockTransport (host-protocol model). Programs load
and verify, engines "start", traffic is pushed, but no engine executes,
so the RX FIFO stays empty unless a test injected entries. That is the
mock being honest, not a failure. On hardware, RX entries are whatever
the four programs PUSH back; their word formats are defined per program
in programs/README.md and each program header, so adjust TRAFFIC below
to match the programs you load.

Programs are assembled with tools/assembler.py when available. The
assembler API is discovered defensively (assemble_file / assemble /
assemble_source returning words, bytes, or a tuple containing words);
if no assembler is importable, a sibling .bin (big-endian 16-bit words)
or .hex (one word per line) next to the .pf file is used instead.
"""

import argparse
import os
import sys
import time

# Make `host.pinforge` and `tools.assembler` importable whether this is
# run as `python3 host/demo_concurrent.py` or `python3 -m host...`.
REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (REPO_ROOT, os.path.join(REPO_ROOT, "host"),
           os.path.join(REPO_ROOT, "tools")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

try:
    from host.pinforge import PinForge, SpidevTransport, MockTransport
except ImportError:  # run from inside host/
    from pinforge import PinForge, SpidevTransport, MockTransport

PROGRAMS_DIR = os.path.join(REPO_ROOT, "programs")

# engine -> (program file, pin-base)
DEMO = {
    0: ("uart_tx.pf", 0),      # P0 UART TX, pin-base = TX pin
    1: ("uart_rx.pf", 1),      # P1 UART RX, pin-base = RX pin
    2: ("spi_master.pf", 3),   # P2 SCK, P3 MOSI, P4 MISO, P5 CS; base=MOSI
    3: ("i2c_master.pf", 6),   # P6 SDA, P7 SCL; pin-base = SDA
}

# pin -> owner engine, default demo map (docs/architecture.md)
OWNERS = {0: 0, 1: 1, 2: 2, 3: 2, 4: 2, 5: 2, 6: 3, 7: 3}

# Example traffic words for the TX FIFO. Meaning is per-program
# (programs/README.md): UART TX takes bytes in the low 8 bits; SPI/I2C
# command-word formats belong to those programs. Edit to match.
TRAFFIC = [
    0x48,  # 'H' for UART TX
    0x69,  # 'i'
    0x0A,  # '\n'
]


def _normalize_words(result):
    """Coerce an assembler return value into a list of 16-bit ints."""
    if result is None:
        raise ValueError("assembler returned None")
    if isinstance(result, (bytes, bytearray)):
        if len(result) % 2:
            raise ValueError("assembler returned odd byte count")
        return [(result[i] << 8) | result[i + 1]
                for i in range(0, len(result), 2)]
    if isinstance(result, tuple):
        # Common shapes: (words, listing), (words, symbols), ...
        for item in result:
            try:
                return _normalize_words(item)
            except (ValueError, TypeError):
                continue
        raise ValueError("no word list found in assembler result %r"
                         % (result,))
    words = [int(w) & 0xFFFF for w in result]
    if not words:
        raise ValueError("assembler returned zero words")
    return words


def load_program_words(path):
    """Assemble a .pf file, or fall back to sibling .bin/.hex."""
    try:
        import assembler  # tools/assembler.py, on sys.path above
    except ImportError:
        try:
            from tools import assembler
        except ImportError:
            assembler = None

    if assembler is not None:
        with open(path, "r", encoding="utf-8") as fh:
            source = fh.read()
        attempts = []
        if hasattr(assembler, "assemble_file"):
            attempts.append(lambda: assembler.assemble_file(path))
        for name in ("assemble", "assemble_source", "assemble_text"):
            if hasattr(assembler, name):
                fn = getattr(assembler, name)
                attempts.append(lambda fn=fn: fn(source))
                attempts.append(lambda fn=fn: fn(path))
        last_err = None
        for attempt in attempts:
            try:
                return _normalize_words(attempt())
            except Exception as exc:  # try next API shape
                last_err = exc
        if attempts:
            raise RuntimeError(
                "assembler importable but no known API worked for %s: %s"
                % (path, last_err))

    base, _ = os.path.splitext(path)
    bin_path, hex_path = base + ".bin", base + ".hex"
    if os.path.exists(bin_path):
        with open(bin_path, "rb") as fh:
            return _normalize_words(fh.read())
    if os.path.exists(hex_path):
        words = []
        with open(hex_path, "r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if line:
                    words.append(int(line, 16) & 0xFFFF)
        return words
    raise FileNotFoundError(
        "cannot assemble %s: tools/assembler.py not importable and no "
        "%s or %s found" % (path, bin_path, hex_path))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--mock", action="store_true",
                    help="run against MockTransport, no hardware")
    ap.add_argument("--bus", type=int, default=0, help="spidev bus")
    ap.add_argument("--device", type=int, default=0, help="spidev device")
    ap.add_argument("--speed", type=int, default=1_000_000,
                    help="host SPI SCK in Hz (max 10 MHz)")
    ap.add_argument("--clk-div", type=int, default=0,
                    help="engine clock divider, 0 = full rate")
    ap.add_argument("--wait", type=float, default=0.5,
                    help="seconds to let engines run before reading RX")
    args = ap.parse_args(argv)

    if args.mock:
        transport = MockTransport()
        print("mock transport: host protocol modeled, engines do not "
              "execute; RX will be empty")
    else:
        transport = SpidevTransport(bus=args.bus, device=args.device,
                                    speed_hz=args.speed)
    pf = PinForge(transport)

    version = pf.check_version()
    print("VERSION ok: %s" % version.hex(" "))

    pf.reset_engines()
    pf.set_clk_div(args.clk_div)

    for engine, (filename, pinbase) in sorted(DEMO.items()):
        path = os.path.join(PROGRAMS_DIR, filename)
        words = load_program_words(path)
        pf.load_and_verify(engine, words)
        pf.set_pinbase(engine, pinbase)
        print("engine %d: %s loaded+verified (%d words), pin-base %d"
              % (engine, filename, len(words), pinbase))

    pf.set_owners(OWNERS)
    print("owners set: %s" % OWNERS)

    pf.start(0b1111)
    print("all 4 engines started")

    for word in TRAFFIC:
        pf.push_tx(word)
    print("pushed %d TX words: %s"
          % (len(TRAFFIC), [hex(w) for w in TRAFFIC]))

    if args.wait > 0 and not args.mock:
        time.sleep(args.wait)

    print("status: %s" % pf.status())
    print("fifo levels (tx, rx): %s" % (pf.fifo_levels(),))

    entries = pf.drain_rx()
    if entries:
        for engine, word in entries:
            print("RX from engine %d: 0x%08X" % (engine, word))
    else:
        print("RX FIFO empty%s"
              % (" (expected in mock mode)" if args.mock else ""))

    pf.stop(0b1111)
    print("engines stopped")
    return 0


if __name__ == "__main__":
    sys.exit(main())
