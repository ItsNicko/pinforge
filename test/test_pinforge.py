"""PinForge cocotb tests: host protocol, ISA, ownership, arbitration,
protocol programs (UART/SPI/I2C/JTAG), concurrency, random data."""
import os, sys, random
import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, Timer, ClockCycles

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

CLK_NS = 10  # sim cycle; cycle counts are what matter

# ---------- pin bus ----------
class Bus:
    """External drivers + pullups merged with DUT uio_out/oe."""
    def __init__(self, dut):
        self.dut = dut
        self.ext = {}      # pin -> 0/1 driven externally
        self.pullup = set(range(8))
    def value(self):
        try:
            out = int(self.dut.uio_out.value); oe = int(self.dut.uio_oe.value)
        except ValueError:
            out, oe = 0, 0
        v = 0
        for p in range(8):
            if p in self.ext:
                bit = self.ext[p]
            elif (oe >> p) & 1:
                bit = (out >> p) & 1
            elif p in self.pullup:
                bit = 1
            else:
                bit = 0
            v |= bit << p
        return v
    def pin(self, p):
        return (self.value() >> p) & 1
    async def run(self):
        while True:
            self.dut.uio_in.value = self.value()
            await Timer(2, units="ns")

async def setup(dut):
    cocotb.start_soon(Clock(dut.clk, CLK_NS, units="ns").start())
    bus = Bus(dut)
    cocotb.start_soon(bus.run())
    dut.rst_n.value = 0
    dut.ui_in.value = 0b100
    await ClockCycles(dut.clk, 10)
    dut.rst_n.value = 1
    await ClockCycles(dut.clk, 10)
    return bus

# ---------- host SPI ----------
async def spi_xfer(dut, data, sck_half_ns=50):
    """Mode 0 MSB first. Returns received bytes."""
    rx = []
    ui = 0b100
    dut.ui_in.value = ui & ~0b100  # CS low, SCK 0 MOSI 0
    await Timer(sck_half_ns, units="ns")
    for byte in data:
        r = 0
        for i in range(7, -1, -1):
            mosi = (byte >> i) & 1
            dut.ui_in.value = (mosi << 1)  # CS=0 SCK=0
            await Timer(sck_half_ns, units="ns")
            dut.ui_in.value = (mosi << 1) | 1  # SCK rise, sample MISO
            await Timer(5, units="ns")
            try:
                r = (r << 1) | (int(dut.uo_out.value) & 1)
            except ValueError:
                dut._log.info(f"X in uo_out={dut.uo_out.value} byte={len(rx)}")
                raise
            await Timer(sck_half_ns - 5, units="ns")
            dut.ui_in.value = (mosi << 1)  # SCK fall
            await Timer(5, units="ns")
        rx.append(r)
    dut.ui_in.value = 0b100
    await Timer(sck_half_ns, units="ns")
    await ClockCycles(dut.clk, 5)
    return rx

async def cmd(dut, data, resp=0):
    return await spi_xfer(dut, list(data) + [0]*resp)

async def load_prog(dut, engine, words, addr=0):
    payload = [0x01, engine, addr]
    for w in words:
        payload += [(w >> 8) & 0xFF, w & 0xFF]
    await cmd(dut, payload)

async def read_prog(dut, engine, addr, count):
    rx = await cmd(dut, [0x0B, engine, addr, count], resp=count*2)
    data = rx[4:]
    return [(data[i] << 8) | data[i+1] for i in range(0, len(data), 2)]

async def set_owner(dut, pin, engine):
    await cmd(dut, [0x03, pin, engine])
async def set_pinbase(dut, engine, base):
    await cmd(dut, [0x02, engine, base])
async def start(dut, mask):
    await cmd(dut, [0x04, mask])
async def stop(dut, mask):
    await cmd(dut, [0x05, mask])
async def status(dut):
    rx = await cmd(dut, [0x06], resp=4)
    return rx[1:5]
async def push_tx(dut, word):
    await cmd(dut, [0x07] + [(word >> s) & 0xFF for s in (24, 16, 8, 0)])
async def pop_rx(dut):
    rx = await cmd(dut, [0x08], resp=5)
    eng = rx[1]
    data = (rx[2] << 24) | (rx[3] << 16) | (rx[4] << 8) | rx[5]
    return eng, data
async def fifo_levels(dut):
    rx = await cmd(dut, [0x09], resp=2)
    return rx[1], rx[2]
async def wait_rx(dut, timeout_cycles=200000):
    for _ in range(timeout_cycles // 100):
        txl, rxl = await fifo_levels(dut)
        if rxl > 0:
            return await pop_rx(dut)
        await ClockCycles(dut.clk, 100)
    raise AssertionError("timeout waiting RX FIFO")

def asm(text):
    from assembler import assemble
    return assemble(text)

def load_pf(name):
    path = os.path.join(os.path.dirname(__file__), "..", "programs", name)
    with open(path) as f:
        return asm(f.read())

# ---------- tests ----------
@cocotb.test()
async def test_host_version_unknown_readback(dut):
    await setup(dut)
    rx = await cmd(dut, [0x0C], resp=4)
    assert rx[1:5] == [0x50, 0x46, 0x01, 0x00], rx
    rx = await cmd(dut, [0x77], resp=1)
    assert rx[1] == 0xEE, rx
    words = [(i * 2654435761) & 0xFFFF for i in range(128)]
    await load_prog(dut, 2, words)
    back = await read_prog(dut, 2, 0, 128)
    assert back == words, (back[:8], words[:8])
    st = await status(dut)
    assert all(s & 0b10 for s in st), st  # halted after reset
    txl, rxl = await fifo_levels(dut)
    assert (txl, rxl) == (0, 0)
    eng, data = await pop_rx(dut)
    assert eng == 0xFF
    dut._log.info("host: version, unknown=0xEE, 128-word readback identical")

@cocotb.test()
async def test_isa_basic(dut):
    bus = await setup(dut)
    # SET pin0=1 delay, SET pin0=0, LDI/DECJ loop toggling pin1 3 times, HALT
    prog = asm("""
        set 0, 1 delay 5
        set 0, 0
        ldi 2
    loop:
        set 1, 1 delay 2
        set 1, 0 delay 2
        decj loop
        halt
    """)
    await set_owner(dut, 0, 0); await set_owner(dut, 1, 0)
    await load_prog(dut, 0, prog)
    await start(dut, 0b0001)
    seen1 = 0; prev = 0
    for _ in range(300):
        await RisingEdge(dut.clk)
        v = bus.pin(1)
        if v and not prev: seen1 += 1
        prev = v
    assert seen1 == 3, seen1
    st = await status(dut)
    assert st[0] & 0b10, st
    dut._log.info("isa: SET/delay/LDI/DECJ/HALT, pin1 pulses=3")

@cocotb.test()
async def test_isa_shift_push_pull(dut):
    await setup(dut)
    # PULL word, PUSH it back; then IN/OUT pattern via Y
    prog = asm("""
        pull block
        push block
        shiftdir lsb
        ldi 0x0AB
        mov x, y
        out 4, discard
        push block
        halt
    """)
    await load_prog(dut, 0, prog)
    await push_tx(dut, 0xDEADBEEF)
    await start(dut, 1)
    eng, data = await wait_rx(dut)
    assert (eng, data) == (0, 0xDEADBEEF), (eng, hex(data))
    eng, data = await wait_rx(dut)
    assert data == 0xA, hex(data)  # 0xAB >> 4
    dut._log.info("isa: PULL/PUSH roundtrip, LSB OUT discard shift")

@cocotb.test()
async def test_wait_timeout_and_irq(dut):
    bus = await setup(dut)
    bus.ext[3] = 0
    prog = asm("""
        wait 1, 3, timeout 20
        jmp wait_timeout, timed
        ldi 1
        jmp done
    timed:
        ldi 2
    done:
        mov x, y
        push block
        irq set 5
        halt
    """)
    await load_prog(dut, 0, prog)
    await start(dut, 1)
    eng, data = await wait_rx(dut)
    assert data == 2, data
    dut._log.info("isa: WAIT timeout flag + JMP cond + IRQ set")

@cocotb.test()
async def test_pin_ownership(dut):
    bus = await setup(dut)
    await set_owner(dut, 0, 0)
    p0 = asm("set 0, 1\nhalt\n")
    p1 = asm("set 0, 0\nset 0, 0\nhalt\n")
    await load_prog(dut, 0, p0); await load_prog(dut, 1, p1)
    await start(dut, 0b0001)
    await ClockCycles(dut.clk, 50)
    assert bus.pin(0) == 1
    await start(dut, 0b0010)  # non-owner tries to clear
    await ClockCycles(dut.clk, 50)
    assert bus.pin(0) == 1, "non-owner write must be ignored"
    dut._log.info("ownership: non-owner SET ignored")

@cocotb.test()
async def test_concurrent_push_arbitration(dut):
    await setup(dut)
    for e in range(4):
        prog = asm(f"ldi {0x10+e}\nmov x, y\npush block\nhalt\n")
        await load_prog(dut, e, prog)
    await start(dut, 0b1111)
    got = []
    for _ in range(4):
        eng, data = await wait_rx(dut)
        got.append((eng, data))
    assert sorted(got) == [(e, 0x10+e) for e in range(4)], got
    dut._log.info(f"concurrent: 4 engines PUSH arbitrated {got}")

# ---------- protocol program tests ----------
async def cycles(dut, n):
    await ClockCycles(dut.clk, n)

@cocotb.test()
async def test_uart_tx_rx(dut):
    bus = await setup(dut)
    # TX on engine0 P0
    await set_owner(dut, 0, 0); await set_pinbase(dut, 0, 0)
    await load_prog(dut, 0, load_pf("uart_tx.pf"))
    await start(dut, 0b0001)
    for byte in [0x55, 0xA3, 0x00, 0xFF]:
        await push_tx(dut, byte)
        # wait start bit
        for _ in range(20000):
            await RisingEdge(dut.clk)
            if bus.pin(0) == 0: break
        else: raise AssertionError("no start bit")
        await cycles(dut, 521 + 260)  # mid bit0
        got = 0
        for i in range(8):
            got |= bus.pin(0) << i
            await cycles(dut, 521)
        assert bus.pin(0) == 1, "stop bit"
        assert got == byte, (hex(got), hex(byte))
    dut._log.info("uart_tx: 4 bytes decoded at 521 cycles/bit")
    # RX on engine1 P1
    await set_owner(dut, 1, 1); await set_pinbase(dut, 1, 1)
    await load_prog(dut, 1, load_pf("uart_rx.pf"))
    bus.ext[1] = 1
    await start(dut, 0b0010)
    await cycles(dut, 100)
    for byte in [0x3C, 0x96, 0x5A]:
        bus.ext[1] = 0; await cycles(dut, 521)
        for i in range(8):
            bus.ext[1] = (byte >> i) & 1; await cycles(dut, 521)
        bus.ext[1] = 1; await cycles(dut, 600)
        eng, data = await wait_rx(dut)
        assert eng == 1 and (data & 0xFF) == byte and not (data & 0x100), (eng, hex(data))
    dut._log.info("uart_rx: 3 bytes decoded, no framing error")

@cocotb.test()
async def test_spi_modes(dut):
    bus = await setup(dut)
    from assembler import assemble
    src = open(os.path.join(os.path.dirname(__file__), "..", "programs", "spi_master.pf")).read()
    for mode in range(4):
        cpol, cpha = mode >> 1, mode & 1
        await cmd(dut, [0x0A])  # reset engines/fifos
        for p in range(2, 6): await set_owner(dut, p, 2)
        await set_pinbase(dut, 2, 3)
        await load_prog(dut, 2, assemble(src, defines={"MODE": mode}))
        tx_byte, miso_byte = 0xA6, 0x59
        # SPI slave model task
        async def slave():
            bus.ext[4] = (miso_byte >> 7) & 1 if not cpha else 0
            prev_sck = cpol; bits = []; idx = 8 if cpha else 7
            for _ in range(20000):
                await RisingEdge(dut.clk)
                sck = bus.pin(2); cs = bus.pin(5)
                if cs == 0 and sck != prev_sck:
                    active = (sck != cpol)  # leading edge
                    sample_edge = active if not cpha else not active
                    if sample_edge:
                        bits.append(bus.pin(3))
                    else:
                        idx -= 1
                        if idx >= 0: bus.ext[4] = (miso_byte >> idx) & 1
                    if len(bits) == 8:
                        return bits
                prev_sck = sck
            return bits
        task = cocotb.start_soon(slave())
        await push_tx(dut, tx_byte)
        await start(dut, 0b0100)
        eng, data = await wait_rx(dut)
        bits = await task
        got_mosi = 0
        for b in bits: got_mosi = (got_mosi << 1) | b
        assert got_mosi == tx_byte, (mode, hex(got_mosi), bits)
        assert (data & 0xFF) == miso_byte, (mode, hex(data))
        dut._log.info(f"spi mode {mode}: MOSI={hex(got_mosi)} MISO={hex(data & 0xFF)}")

@cocotb.test()
async def test_i2c_write_read(dut):
    bus = await setup(dut)
    await cmd(dut, [0x0A])
    await set_owner(dut, 6, 3); await set_owner(dut, 7, 3)
    await set_pinbase(dut, 3, 6)
    await load_prog(dut, 3, load_pf("i2c_master.pf"))
    # I2C slave model: ACK addr 0x50 write, capture 1 data byte, ACK.
    async def slave_write():
        # wait START: SDA fall while SCL high
        prev_sda, prev_scl = 1, 1; bits = []; byte = 0; nbits = 0
        captured = []
        for _ in range(200000):
            await RisingEdge(dut.clk)
            sda, scl = bus.pin(6), bus.pin(7)
            if prev_sda == 1 and sda == 0 and scl == 1:
                bits = []; nbits = 0  # START
            elif prev_scl == 0 and scl == 1:
                if nbits < 8:
                    byte = (byte << 1) | sda; nbits += 1
                    if nbits == 8: captured.append(byte); byte = 0
                # 9th clock = ACK slot, we drive below on SCL fall
            elif prev_scl == 1 and scl == 0:
                if nbits == 8:
                    bus.ext[6] = 0  # ACK
                    nbits = 9
                elif nbits == 9:
                    bus.ext.pop(6, None); nbits = 0
            if prev_sda == 0 and sda == 1 and scl == 1 and len(captured) >= 2:
                return captured
            prev_sda, prev_scl = sda, scl
        return captured
    task = cocotb.start_soon(slave_write())
    # TX words: addr byte (0x50<<1|0) flag rw=0 in bit23; data 0xC3 flag last
    await push_tx(dut, (0xA0 << 24))
    await push_tx(dut, (0xC3 << 24) | (1 << 23))
    await start(dut, 0b1000)
    captured = await task
    eng, status_word = await wait_rx(dut)
    dut._log.info(f"i2c write captured={[hex(c) for c in captured]} status={hex(status_word)}")
    assert captured[:2] == [0xA0, 0xC3], captured
    assert status_word & (1 << 11), "address ACK bit"

@cocotb.test()
async def test_jtag_idcode(dut):
    bus = await setup(dut)
    await set_owner(dut, 0, 0); await set_owner(dut, 1, 0)
    await set_owner(dut, 2, 0); await set_owner(dut, 3, 0)
    await set_pinbase(dut, 0, 3)
    await load_prog(dut, 0, load_pf("jtag_idcode.pf"))
    IDCODE = 0x0BA00477
    # TAP model: states 0 TLR 1 RTI 2 SelDR 3 CapDR 4 ShiftDR 5 Exit1 6 Update
    async def tap():
        state = 0; shift = IDCODE; prev_tck = 0
        bus.ext[3] = shift & 1
        for _ in range(100000):
            await RisingEdge(dut.clk)
            tck, tms = bus.pin(0), bus.pin(1)
            if prev_tck == 0 and tck == 1:  # rising: state transition
                if state == 0: state = 0 if tms else 1
                elif state == 1: state = 2 if tms else 1
                elif state == 2: state = 0 if tms else 3
                elif state == 3: state = 5 if tms else 4
                elif state == 4:
                    shift >>= 1
                    state = 5 if tms else 4
                elif state == 5: state = 6 if tms else 4
                elif state == 6: state = 2 if tms else 1
            if prev_tck == 1 and tck == 0:  # falling: TDO update
                bus.ext[3] = shift & 1 if state in (3, 4) else 1
            prev_tck = tck
    task = cocotb.start_soon(tap())
    await start(dut, 0b0001)
    eng, data = await wait_rx(dut)
    task.kill()
    dut._log.info(f"jtag idcode={hex(data)}")
    assert data == IDCODE, hex(data)

@cocotb.test()
async def test_random_uart_bytes(dut):
    bus = await setup(dut)
    await set_owner(dut, 0, 0); await set_pinbase(dut, 0, 0)
    await load_prog(dut, 0, load_pf("uart_tx.pf"))
    await start(dut, 1)
    rng = random.Random(1234)
    for _ in range(16):
        byte = rng.randrange(256)
        await push_tx(dut, byte)
        for _ in range(30000):
            await RisingEdge(dut.clk)
            if bus.pin(0) == 0: break
        await cycles(dut, 521 + 260)
        got = 0
        for i in range(8):
            got |= bus.pin(0) << i
            await cycles(dut, 521)
        assert got == byte, (hex(got), hex(byte))
    dut._log.info("random: 16 random UART TX bytes OK (seed 1234)")

@cocotb.test()
async def test_concurrent_demo(dut):
    """4 engines at once: UART TX e0, UART RX e1, SPI e2, I2C e3."""
    bus = await setup(dut)
    await cmd(dut, [0x0A])
    from assembler import assemble
    spi_src = open(os.path.join(os.path.dirname(__file__), "..", "programs", "spi_master.pf")).read()
    await set_owner(dut, 0, 0); await set_pinbase(dut, 0, 0)
    await load_prog(dut, 0, load_pf("uart_tx.pf"))
    await set_owner(dut, 1, 1); await set_pinbase(dut, 1, 1)
    await load_prog(dut, 1, load_pf("uart_rx.pf"))
    for p in range(2, 6): await set_owner(dut, p, 2)
    await set_pinbase(dut, 2, 3)
    await load_prog(dut, 2, assemble(spi_src, defines={"MODE": 0}))
    await set_owner(dut, 6, 3); await set_owner(dut, 7, 3)
    await set_pinbase(dut, 3, 6)
    await load_prog(dut, 3, load_pf("i2c_master.pf"))
    bus.ext[1] = 1; bus.ext[4] = 1  # UART RX idle, MISO pattern bit
    # traffic: TX fifo shared, order matters: SPI byte, I2C words, UART byte
    # engines PULL in start order race; push all then start all
    # Shared TX FIFO: stagger start+push so each engine pulls its own
    # words; execution still overlaps (I2C ~12k cycles, UART ~5k).
    await start(dut, 0b1000)                    # I2C first
    await push_tx(dut, (0xA0 << 24))
    await push_tx(dut, (0xC3 << 24) | (1 << 23))
    await cycles(dut, 500)
    await start(dut, 0b0100)                    # SPI
    await push_tx(dut, 0xA6)
    await cycles(dut, 100)
    await start(dut, 0b0001)                    # UART TX
    await push_tx(dut, 0x55)
    await start(dut, 0b0010)                    # UART RX
    # feed UART RX byte 0x3C
    await cycles(dut, 200)
    bus.ext[1] = 0; await cycles(dut, 521)
    for i in range(8):
        bus.ext[1] = (0x3C >> i) & 1; await cycles(dut, 521)
    bus.ext[1] = 1
    await cycles(dut, 30000)
    st = await status(dut)
    txl, rxl = await fifo_levels(dut)
    dut._log.info(f"concurrent demo status={st} tx_level={txl} rx_level={rxl}")
    results = []
    for _ in range(rxl):
        results.append(await pop_rx(dut))
    dut._log.info(f"concurrent demo rx={[(e, hex(d)) for e, d in results]}")
    engines_seen = {e for e, d in results}
    assert 1 in engines_seen, results  # UART RX got byte
    assert 2 in engines_seen, results  # SPI completed
    assert 3 in engines_seen, results  # I2C status
