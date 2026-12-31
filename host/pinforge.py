"""PinForge host library.

Talks to the PinForge chip over its SPI slave host interface
(mode 0, MSB first, max SCK 10 MHz). Byte-level protocol:
docs/host_protocol.md. Commands 0x01-0x0D are all wrapped here.

Transport abstraction: a transport is any object with

    xfer(tx: bytes) -> bytes

which asserts CS_n, clocks len(tx) bytes full-duplex, deasserts CS_n,
and returns the bytes received on MISO (same length). Read commands are
implemented by appending dummy bytes to clock the response out; MISO is
0x00 during the command byte and the response follows the payload bytes.

Two transports are provided:

- SpidevTransport: real hardware via Linux spidev (imported lazily, so
  this module imports fine on machines without spidev).
- MockTransport: pure-Python model of the command interface (program
  memory, owners, pin-bases, FIFOs, status, version) for tests and
  dry-run demos. It models the host protocol, NOT engine execution:
  loaded programs do not run in the mock.

Example (hardware):

    from host.pinforge import PinForge, SpidevTransport
    pf = PinForge(SpidevTransport(bus=0, device=0, speed_hz=1_000_000))
    assert pf.version() == b"PF\\x01\\x00"
    pf.load_program(0, words)
    pf.verify_program(0, words)
    pf.set_owner(pin=0, engine=0)
    pf.set_pinbase(engine=0, base=0)
    pf.start(0b0001)
    pf.push_tx(0x41)
    print(pf.pop_rx())      # (engine_id, word) or None
    print(pf.status())
"""

from collections import deque

# Command bytes (docs/host_protocol.md)
CMD_LOAD_PROG = 0x01
CMD_SET_PINBASE = 0x02
CMD_SET_OWNER = 0x03
CMD_START = 0x04
CMD_STOP = 0x05
CMD_STATUS = 0x06
CMD_PUSH_TX = 0x07
CMD_POP_RX = 0x08
CMD_FIFO_LEVELS = 0x09
CMD_RESET_ENGINES = 0x0A
CMD_READ_PROG = 0x0B
CMD_VERSION = 0x0C
CMD_SET_CLK_DIV = 0x0D

VERSION_BYTES = bytes([0x50, 0x46, 0x01, 0x00])  # "PF", v1.0
UNKNOWN_CMD_RESPONSE = 0xEE

NUM_ENGINES = 4
NUM_PINS = 8
PROG_DEPTHS = [48, 32, 64, 112]  # words per engine, 256 total
PROG_DEPTH = max(PROG_DEPTHS)
FIFO_DEPTH = 4

# STATUS byte bits
STATUS_RUNNING = 0x01
STATUS_HALTED = 0x02
STATUS_WAIT_TIMEOUT = 0x04
STATUS_PULL_EMPTY = 0x08
STATUS_PUSH_FULL = 0x10


class PinForgeError(Exception):
    """Protocol-level error (bad version, readback mismatch, 0xEE, ...)."""


def _check_engine(engine):
    if not 0 <= engine < NUM_ENGINES:
        raise ValueError("engine must be 0..3, got %r" % (engine,))


def _check_pin(pin):
    if not 0 <= pin < NUM_PINS:
        raise ValueError("pin must be 0..7, got %r" % (pin,))


class SpidevTransport:
    """Real hardware transport via Linux spidev.

    spidev is imported lazily in __init__ so importing this module never
    requires it. Mode 0, MSB first, 8-bit words, per the host protocol.
    """

    def __init__(self, bus=0, device=0, speed_hz=1_000_000):
        try:
            import spidev
        except ImportError as exc:
            raise PinForgeError(
                "spidev is not installed; pip install spidev, or use "
                "MockTransport for a dry run"
            ) from exc
        if speed_hz > 10_000_000:
            raise ValueError("host SPI max SCK is 10 MHz, got %r" % (speed_hz,))
        self._spi = spidev.SpiDev()
        self._spi.open(bus, device)
        self._spi.mode = 0
        self._spi.bits_per_word = 8
        self._spi.max_speed_hz = speed_hz

    def xfer(self, tx):
        return bytes(self._spi.xfer2(list(tx)))

    def close(self):
        self._spi.close()


class MockTransport:
    """Pure-Python model of the PinForge host command interface.

    Implements program memory (depths [48,32,64,112], wrap modulo
    depth), owners,
    pin-bases, clock divider, TX/RX FIFOs, status bytes, version, and
    the 0xEE unknown-command response, at the byte level, so host code
    and demos run unchanged without hardware.

    It does NOT execute engine programs. RX FIFO entries appear only if
    a test injects them with inject_rx(). Status reflects start/stop/
    reset commands only.
    """

    def __init__(self):
        self.prog_mem = [[0] * PROG_DEPTHS[e] for e in range(NUM_ENGINES)]
        self.owners = [0] * NUM_PINS
        self.pinbases = [0] * NUM_ENGINES
        self.clk_div = 0
        self.tx_fifo = deque()
        self.rx_fifo = deque()  # entries: (engine_id, word)
        self.tx_overflow = False
        self._status = [STATUS_HALTED] * NUM_ENGINES
        self.history = []  # every tx frame, for test assertions

    # -- test helpers -------------------------------------------------
    def inject_rx(self, engine, word):
        """Queue an RX FIFO entry as if an engine had PUSHed it."""
        _check_engine(engine)
        if len(self.rx_fifo) >= FIFO_DEPTH:
            raise PinForgeError("mock RX FIFO full")
        self.rx_fifo.append((engine, word & 0xFFFFFFFF))

    # -- transport interface ------------------------------------------
    def xfer(self, tx):
        tx = bytes(tx)
        self.history.append(tx)
        if not tx:
            return b""
        cmd, payload = tx[0], tx[1:]
        rx = bytearray(len(tx))  # MISO 0x00 during command byte

        def respond(data):
            # Response bytes follow the payload bytes.
            start = 1 + _payload_len(cmd, payload)
            for i, b in enumerate(data):
                if start + i < len(rx):
                    rx[start + i] = b

        if cmd == CMD_LOAD_PROG:
            engine = payload[0] & 0x03
            addr = payload[1] % PROG_DEPTHS[engine]
            body = payload[2:]
            for i in range(0, len(body) - 1, 2):
                word = (body[i] << 8) | body[i + 1]
                self.prog_mem[engine][(addr + i // 2) % PROG_DEPTHS[engine]] = word
        elif cmd == CMD_SET_PINBASE:
            self.pinbases[payload[0] & 0x03] = payload[1] & 0x07
        elif cmd == CMD_SET_OWNER:
            self.owners[payload[0] & 0x07] = payload[1] & 0x03
        elif cmd == CMD_START:
            for e in range(NUM_ENGINES):
                if payload[0] & (1 << e):
                    self._status[e] = STATUS_RUNNING
        elif cmd == CMD_STOP:
            for e in range(NUM_ENGINES):
                if payload[0] & (1 << e):
                    self._status[e] = STATUS_HALTED
        elif cmd == CMD_STATUS:
            respond(bytes(self._status))
        elif cmd == CMD_PUSH_TX:
            word = int.from_bytes(payload[:4], "big")
            if len(self.tx_fifo) >= FIFO_DEPTH:
                self.tx_overflow = True  # dropped, sticky flag
            else:
                self.tx_fifo.append(word)
        elif cmd == CMD_POP_RX:
            if self.rx_fifo:
                engine, word = self.rx_fifo.popleft()
                respond(bytes([engine]) + word.to_bytes(4, "big"))
            else:
                respond(bytes([0xFF]) + b"\x00\x00\x00\x00")
        elif cmd == CMD_FIFO_LEVELS:
            respond(bytes([len(self.tx_fifo), len(self.rx_fifo)]))
        elif cmd == CMD_RESET_ENGINES:
            self._status = [STATUS_HALTED] * NUM_ENGINES
            self.tx_fifo.clear()
            self.rx_fifo.clear()
            self.tx_overflow = False
            # program memory preserved
        elif cmd == CMD_READ_PROG:
            engine, addr, count = payload[0] & 0x03, payload[1], payload[2]
            out = bytearray()
            for i in range(count):
                word = self.prog_mem[engine][(addr + i) % PROG_DEPTHS[engine]]
                out += word.to_bytes(2, "big")
            respond(bytes(out))
        elif cmd == CMD_VERSION:
            respond(VERSION_BYTES)
        elif cmd == CMD_SET_CLK_DIV:
            self.clk_div = payload[0]
        else:
            if len(rx) > 1:
                rx[1] = UNKNOWN_CMD_RESPONSE
        return bytes(rx)


def _payload_len(cmd, payload):
    """Payload byte count for a command, used to locate the response."""
    fixed = {
        CMD_SET_PINBASE: 2,
        CMD_SET_OWNER: 2,
        CMD_START: 1,
        CMD_STOP: 1,
        CMD_STATUS: 0,
        CMD_PUSH_TX: 4,
        CMD_POP_RX: 0,
        CMD_FIFO_LEVELS: 0,
        CMD_RESET_ENGINES: 0,
        CMD_READ_PROG: 3,
        CMD_VERSION: 0,
        CMD_SET_CLK_DIV: 1,
    }
    if cmd == CMD_LOAD_PROG:
        return len(payload)
    return fixed.get(cmd, 0)


class PinForge:
    """Host-side driver. One method per command 0x01-0x0D, plus helpers."""

    def __init__(self, transport):
        self.transport = transport

    def _cmd(self, cmd, payload=b"", response_len=0):
        """Send one command frame; return the response bytes."""
        tx = bytes([cmd]) + bytes(payload) + b"\x00" * response_len
        rx = self.transport.xfer(tx)
        if len(rx) != len(tx):
            raise PinForgeError(
                "transport returned %d bytes for %d sent" % (len(rx), len(tx))
            )
        if response_len:
            return rx[1 + len(payload):1 + len(payload) + response_len]
        return b""

    # 0x01 LOAD_PROG ---------------------------------------------------
    def load_program(self, engine, words, addr=0):
        """Load 16-bit instruction words into an engine's program memory.

        Wraps modulo the engine depth in hardware; this driver refuses
        programs that would wrap, because a wrapped load is a bug.
        """
        _check_engine(engine)
        depth = PROG_DEPTHS[engine]
        words = list(words)
        if len(words) > depth:
            raise ValueError(
                "program is %d words, max is %d for engine %d"
                % (len(words), depth, engine)
            )
        if not 0 <= addr < depth or addr + len(words) > depth:
            raise ValueError(
                "load of %d words at addr %d would wrap past %d"
                % (len(words), addr, depth)
            )
        payload = bytearray([engine, addr])
        for w in words:
            if not 0 <= w <= 0xFFFF:
                raise ValueError("instruction word out of range: %r" % (w,))
            payload += w.to_bytes(2, "big")
        self._cmd(CMD_LOAD_PROG, payload)

    # 0x0B READ_PROG ---------------------------------------------------
    def read_program(self, engine, addr=0, count=None):
        """Read back count instruction words starting at addr.

        Default count is the engine's full program depth."""
        _check_engine(engine)
        if count is None:
            count = PROG_DEPTHS[engine]
        if not 0 <= addr < PROG_DEPTHS[engine]:
            raise ValueError(
                "addr must be 0..%d, got %r" % (PROG_DEPTHS[engine] - 1, addr))
        if not 1 <= count <= 255:
            raise ValueError("count must be 1..255, got %r" % (count,))
        resp = self._cmd(
            CMD_READ_PROG, bytes([engine, addr, count]), response_len=2 * count
        )
        return [
            (resp[i] << 8) | resp[i + 1] for i in range(0, len(resp), 2)
        ]

    def verify_program(self, engine, words, addr=0):
        """Read back and compare; raise PinForgeError on any mismatch."""
        words = list(words)
        got = self.read_program(engine, addr, len(words))
        if got != words:
            for i, (want, have) in enumerate(zip(words, got)):
                if want != have:
                    raise PinForgeError(
                        "engine %d readback mismatch at addr %d: "
                        "loaded 0x%04X, read 0x%04X"
                        % (engine, addr + i, want, have)
                    )
            raise PinForgeError("engine %d readback length mismatch" % engine)
        return True

    def load_and_verify(self, engine, words, addr=0):
        self.load_program(engine, words, addr)
        return self.verify_program(engine, words, addr)

    # 0x02 SET_PINBASE -------------------------------------------------
    def set_pinbase(self, engine, base):
        _check_engine(engine)
        _check_pin(base)
        self._cmd(CMD_SET_PINBASE, bytes([engine, base & 0x07]))

    # 0x03 SET_OWNER ---------------------------------------------------
    def set_owner(self, pin, engine):
        _check_pin(pin)
        _check_engine(engine)
        self._cmd(CMD_SET_OWNER, bytes([pin, engine]))

    def set_owners(self, pin_to_engine):
        """Set owners from a {pin: engine} mapping."""
        for pin, engine in sorted(pin_to_engine.items()):
            self.set_owner(pin, engine)

    # 0x04 START / 0x05 STOP -------------------------------------------
    def start(self, mask):
        """Start engines in mask (low 4 bits) from PC=0."""
        self._cmd(CMD_START, bytes([mask & 0x0F]))

    def stop(self, mask):
        """Halt engines in mask (low 4 bits)."""
        self._cmd(CMD_STOP, bytes([mask & 0x0F]))

    # 0x06 STATUS --------------------------------------------------------
    def status_raw(self):
        """4 status bytes, one per engine."""
        return self._cmd(CMD_STATUS, response_len=NUM_ENGINES)

    def status(self):
        """List of 4 dicts: running/halted/wait_timeout/pull_empty/push_full."""
        out = []
        for b in self.status_raw():
            out.append({
                "running": bool(b & STATUS_RUNNING),
                "halted": bool(b & STATUS_HALTED),
                "wait_timeout": bool(b & STATUS_WAIT_TIMEOUT),
                "pull_empty": bool(b & STATUS_PULL_EMPTY),
                "push_full": bool(b & STATUS_PUSH_FULL),
                "raw": b,
            })
        return out

    # 0x07 PUSH_TX -------------------------------------------------------
    def push_tx(self, word):
        """Push one 32-bit word to the TX FIFO (dropped + sticky flag if full)."""
        self._cmd(CMD_PUSH_TX, (word & 0xFFFFFFFF).to_bytes(4, "big"))

    # 0x08 POP_RX --------------------------------------------------------
    def pop_rx(self):
        """Pop one RX entry: (engine_id, word), or None if empty."""
        resp = self._cmd(CMD_POP_RX, response_len=5)
        if resp[0] == 0xFF:
            return None
        return resp[0], int.from_bytes(resp[1:5], "big")

    def drain_rx(self, max_entries=FIFO_DEPTH):
        """Pop RX entries until empty (bounded); returns list of tuples."""
        out = []
        for _ in range(max_entries):
            entry = self.pop_rx()
            if entry is None:
                break
            out.append(entry)
        return out

    # 0x09 FIFO_LEVELS ---------------------------------------------------
    def fifo_levels(self):
        """(tx_level, rx_level), each 0..16."""
        resp = self._cmd(CMD_FIFO_LEVELS, response_len=2)
        return resp[0], resp[1]

    # 0x0A RESET_ENGINES -------------------------------------------------
    def reset_engines(self):
        """Halt all engines, clear PC/X/Y, flush FIFOs + IRQ flags.

        Program memory is preserved.
        """
        self._cmd(CMD_RESET_ENGINES)

    # 0x0C VERSION -------------------------------------------------------
    def version(self):
        """4 version bytes; expect b'PF\\x01\\x00' on PinForge v1.0."""
        return self._cmd(CMD_VERSION, response_len=4)

    def check_version(self):
        """Raise PinForgeError unless the chip identifies as PinForge v1.0."""
        got = self.version()
        if got != VERSION_BYTES:
            raise PinForgeError(
                "unexpected VERSION response %r, expected %r "
                "(wrong chip, wiring, or SPI mode?)" % (got, VERSION_BYTES)
            )
        return got

    # 0x0D SET_CLK_DIV ---------------------------------------------------
    def set_clk_div(self, divider):
        """Engine tick every divider+1 core cycles; 0 = full rate."""
        if not 0 <= divider <= 255:
            raise ValueError("divider must be 0..255, got %r" % (divider,))
        self._cmd(CMD_SET_CLK_DIV, bytes([divider]))

    # Raw escape hatch ---------------------------------------------------
    def raw_command(self, cmd, payload=b"", response_len=0):
        """Send an arbitrary command byte. Unknown commands answer 0xEE
        in the byte after the command byte; that byte is included in the
        returned response when response_len covers it."""
        return self._cmd(cmd, payload, response_len)
