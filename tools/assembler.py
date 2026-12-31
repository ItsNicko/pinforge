#!/usr/bin/env python3
"""PinForge assembler.

16-bit ISA, opcode[15:12].  See programs/README.md for the full engine
semantics contract the programs assume.  In short:

  0 NOP     delay[4:0]
  1 SET     pin[11:9] val[8] delay[4:0]
  2 CLR_OE  pin[11:9] delay[4:0]
  3 OUT     count-1[11:7] dest[6:5] (0 pin, 1 Y, 2 PC unused, 3 discard) delay
  4 IN      count-1[11:7] src[6:5] (0 pins, 1 Y, 3 zero) delay
  5 MOV     dest[11:9] src[8:6] delay   regs 0=X 1=Y 2=PINS 3=PC 4=STATUS 5=PINBASE
  6 WAIT    pol[11] pin[10:8] timeout[7:0]   (timeout 0 = forever)
  7 JMP     cond[11:9] 0[8] target[7:0]
            cond 0 always 1 X==0 2 Y==0 3 wait_timeout 4 IRQ[Y[2:0]]
                 5 pin[pinbase] high 6 RX not full 7 TX not empty
  8 DECJ    target[11:4] delay[3:0]   if Y!=0: Y-=1, jump
  9 PUSH    block[11] delay
  A PULL    block[11] delay
  B IRQ     idx[11:9] set[8] delay
  C DELAY   imm12[11:0]  imm+1 cycles total, preserves X and Y
            (side is a syntax alias that assembles to SET)
  D LDI     imm12[11:0] -> Y         (no delay field)
  E SHIFTDIR dir[11] delay           (0 MSB/left, 1 LSB/right)
  F HALT

Cycle accounting: every instruction costs 1 cycle + its delay field
(OUT/IN cost count cycles + delay, 1 bit per cycle)
(DECJ: 1 + delay[3:0]).  WAIT/JMP/LDI/HALT cost 1 plus any stall.
Program memory depths per engine: [48, 32, 64, 112] words (256
total). The .engine directive selects the limit enforced here;
without it the limit is 112, the largest engine.

Syntax (case-insensitive mnemonics/registers, ';' comments):
  label:  set tx, 1 delay 5
          out 1 delay 12        in 1, y        mov pinbase, y
          jmp y_zero, loop      jmp loop       decj loop delay 3
          wait 1, scl, timeout 200             ldi 520
          push block            pull block     irq set 0 / irq clear 0
          shiftdir lsb          halt           nop delay 31
          delay_cycles 521      delay_nops 519 set_pin tx, 0
Directives: .engine N, .pin name = index, .equ NAME expr, .i2c_pins 6, 7
            .rept N ... .endr  (textual repetition, nestable)

Pseudo-instructions:
  delay_cycles N  exactly N cycles, N in 0..100000.  N=0 emits nothing;
                  otherwise DELAY imm12 words (one word per 4096
                  cycles).  Preserves X and Y.
  delay_nops N    same expansion as delay_cycles (both preserve X/Y
                  since the DELAY opcode); kept for source compat.
  set_pin name, v alias for SET with a .pin name.
"""
import argparse
import ast
import re
import struct
import sys

PROG_DEPTHS = [48, 32, 64, 112]
MAX_PROG = max(PROG_DEPTHS)
MAX_ADDR = MAX_PROG - 1

REGS = {"x": 0, "y": 1, "pins": 2, "pc": 3, "status": 4, "pinbase": 5}
CONDS = {
    "always": 0, "x_zero": 1, "x0": 1, "y_zero": 2, "y0": 2,
    "wait_timeout": 3, "timeout": 3, "irq": 4,
    "pin_high": 5, "pinbase_high": 5, "pin": 5,
    "rx_not_full": 6, "tx_not_empty": 7,
}
OUT_DEST = {"pin": 0, "pins": 0, "y": 1, "pc": 2, "discard": 3}
IN_SRC = {"pins": 0, "pin": 0, "y": 1, "zero": 3}


class AssemblerError(Exception):
    pass


# ---------------------------------------------------------------- expressions
def eval_expr(expr, symbols, where):
    """Evaluate an integer expression over numbers and symbol names."""
    expr = expr.strip()
    if not expr:
        raise AssemblerError(f"{where}: empty expression")
    try:
        tree = ast.parse(expr, mode="eval")
    except SyntaxError:
        raise AssemblerError(f"{where}: bad expression {expr!r}")

    def ev(node):
        if isinstance(node, ast.Expression):
            return ev(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, int):
            return node.value
        if isinstance(node, ast.Name):
            key = node.id.lower()
            if key in symbols:
                return symbols[key]
            raise AssemblerError(f"{where}: unknown symbol {node.id!r}")
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
            v = ev(node.operand)
            return v if isinstance(node.op, ast.UAdd) else -v
        if isinstance(node, ast.BinOp) and isinstance(
            node.op, (ast.Add, ast.Sub, ast.Mult, ast.FloorDiv, ast.Mod,
                      ast.LShift, ast.RShift, ast.BitOr, ast.BitAnd, ast.BitXor)
        ):
            a, b = ev(node.left), ev(node.right)
            op = node.op
            if isinstance(op, ast.Add): return a + b
            if isinstance(op, ast.Sub): return a - b
            if isinstance(op, ast.Mult): return a * b
            if isinstance(op, ast.FloorDiv):
                if b == 0: raise AssemblerError(f"{where}: division by zero")
                return a // b
            if isinstance(op, ast.Mod):
                if b == 0: raise AssemblerError(f"{where}: division by zero")
                return a % b
            if isinstance(op, ast.LShift): return a << b
            if isinstance(op, ast.RShift): return a >> b
            if isinstance(op, ast.BitOr): return a | b
            if isinstance(op, ast.BitAnd): return a & b
            return a ^ b
        raise AssemblerError(f"{where}: unsupported expression {expr!r}")

    return ev(tree)


# ---------------------------------------------------------------- delay_cycles
def _delay_words(n):
    """DELAY imm12 words for exactly n cycles (n>=1), 4096 max each."""
    words = []
    while n > 4096:
        words.append(0xC000 | 4095)
        n -= 4096
    if n:
        words.append(0xC000 | (n - 1))
    return words


def delay_cycles_expansion(n, addr=0):
    """Return (words, actual_cycles) for delay_cycles n. Exact, X/Y kept."""
    if not isinstance(n, int) or n < 0 or n > 100000:
        raise AssemblerError(f"delay_cycles {n}: out of range 0..100000")
    if n == 0:
        return [], 0
    return _delay_words(n), n


def delay_nops_expansion(n):
    """Exactly n cycles of DELAY words; preserves X and Y."""
    if not isinstance(n, int) or n < 0 or n > 100000:
        raise AssemblerError(f"delay_nops {n}: out of range 0..100000")
    return _delay_words(n) if n else []


def instr_cycles(word):
    """Static cycle cost of one word (excluding WAIT/PUSH/PULL stalls)."""
    op = word >> 12
    if op == 0xC:  # DELAY imm12
        return (word & 0xFFF) + 1
    if op in (0x6, 0x7, 0xD, 0xF):
        return 1
    if op == 0x8:
        return 1 + (word & 0xF)
    if op in (0x3, 0x4):  # OUT/IN: 1 tick per bit shifted, then delay
        return (((word >> 7) & 0x1F) + 1) + (word & 0x1F)
    return 1 + (word & 0x1F)


# ---------------------------------------------------------------- parsing
_LABEL_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)\s*:\s*(.*)$")


def _strip_comment(line):
    return line.split(";", 1)[0].rstrip()


def _prescan_equ(lines, defines=None):
    symbols = dict(defines or {})
    for _, text in lines:
        m = re.match(r"\.equ\s+([A-Za-z_]\w*)\s*=?\s*(.+)$", text.strip(), re.I)
        if m and m.group(1).lower() not in (defines or {}):
            try:
                symbols[m.group(1).lower()] = eval_expr(m.group(2), symbols, ".equ")
            except AssemblerError:
                pass
    return symbols


def _filter_if(lines, defines=None):
    """Handle .if expr / .else / .endif using .equ + defines (nestable)."""
    symbols = _prescan_equ(lines, defines)
    out, stack = [], []  # stack entries: [parent_active, cond_true, seen_else]
    active = True
    for lineno, text in lines:
        t = text.strip()
        low = t.lower()
        if low.startswith(".if ") or low == ".if":
            cond = eval_expr(t[3:].strip(), symbols, f"line {lineno}") != 0
            stack.append([active, cond, False])
            active = active and cond
        elif low.startswith(".else"):
            if not stack or stack[-1][2]:
                raise AssemblerError(f"line {lineno}: .else without .if")
            stack[-1][2] = True
            active = stack[-1][0] and not stack[-1][1]
        elif low.startswith(".endif"):
            if not stack:
                raise AssemblerError(f"line {lineno}: .endif without .if")
            active = stack.pop()[0]
        elif active:
            out.append((lineno, text))
    if stack:
        raise AssemblerError(".if without .endif")
    return out


def _expand_rept(lines, defines=None):
    """Expand .rept N ... .endr (nestable). lines: [(lineno, text)]."""
    symbols = _prescan_equ(lines, defines)
    for _, text in lines:
        m = re.match(r"\.equ\s+([A-Za-z_]\w*)\s*=?\s*(.+)$", text.strip(), re.I)
        if m:
            try:
                symbols[m.group(1).lower()] = eval_expr(m.group(2), symbols, ".equ")
            except AssemblerError:
                pass  # real pass will report it
    out = []
    i = 0
    while i < len(lines):
        lineno, text = lines[i]
        m = re.match(r"\.rept\s+(.+)$", text.strip(), re.I)
        if m:
            count = eval_expr(m.group(1), symbols, f"line {lineno}")
            if count < 0:
                raise AssemblerError(f"line {lineno}: .rept count negative")
            depth, j, body = 1, i + 1, []
            while j < len(lines):
                t = lines[j][1].strip().lower()
                if t.startswith(".rept"):
                    depth += 1
                elif t.startswith(".endr"):
                    depth -= 1
                    if depth == 0:
                        break
                body.append(lines[j])
                j += 1
            if depth != 0:
                raise AssemblerError(f"line {lineno}: .rept without .endr")
            for _ in range(count):
                out.extend(_expand_rept(body, defines))
            i = j + 1
        elif text.strip().lower().startswith(".endr"):
            raise AssemblerError(f"line {lineno}: .endr without .rept")
        else:
            out.append((lineno, text))
            i += 1
    return out


class _Item:
    __slots__ = ("lineno", "source", "addr", "size", "encode")

    def __init__(self, lineno, source, addr, size, encode):
        self.lineno, self.source, self.addr = lineno, source, addr
        self.size, self.encode = size, encode  # encode(symbols) -> [words]


def _split_operands(rest):
    if not rest.strip():
        return []
    return [p.strip() for p in rest.split(",") if p.strip() != ""]


def _parse_delay(operands, where, max_delay=31):
    """Extract trailing 'delay N' (own operand or suffix). Returns (ops, delay_expr)."""
    delay_expr = None
    ops = []
    for op in operands:
        m = re.match(r"^(.*?)\s*\bdelay\s+(.+)$", op, re.I)
        if m and m.group(1).strip() == "":
            delay_expr = m.group(2).strip()
        elif m:
            ops.append(m.group(1).strip())
            delay_expr = m.group(2).strip()
        else:
            ops.append(op)
    return ops, delay_expr


def assemble_with_listing(text, defines=None):
    """Assemble source text. Returns (words, listing_string)."""
    raw = [(i + 1, _strip_comment(l)) for i, l in enumerate(text.splitlines())]
    raw = [(n, l) for n, l in raw if l.strip()]
    defines = {k.lower(): int(v) for k, v in (defines or {}).items()}
    lines = _expand_rept(_filter_if(raw, defines), defines)

    symbols = dict(defines)      # .equ + .pin + labels (lowercase keys), labels added pass 1
    prog_limit = MAX_PROG        # narrowed by .engine directive
    labels = {}
    i2c_pins = set()
    items = []
    addr = 0

    def err(lineno, msg):
        return AssemblerError(f"line {lineno}: {msg}")

    for lineno, line in lines:
        rest = line.strip()
        # Labels (possibly several, possibly alone on the line).
        while True:
            m = _LABEL_RE.match(rest)
            if not m:
                break
            name = m.group(1).lower()
            if name in labels:
                raise err(lineno, f"duplicate label {name!r}")
            labels[name] = addr
            symbols[name] = addr
            rest = m.group(2).strip()
            if not rest:
                break
        if not rest:
            continue

        low = rest.lower()
        # Directives ------------------------------------------------------
        if low.startswith("."):
            parts = rest.split(None, 1)
            directive = parts[0].lower()
            arg = parts[1] if len(parts) > 1 else ""
            if directive == ".engine":
                eng = eval_expr(arg, symbols, f"line {lineno}")
                if not 0 <= eng <= 3:
                    raise err(lineno, f"engine {eng} out of range 0..3")
                prog_limit = PROG_DEPTHS[eng]
            elif directive == ".pin":
                m = re.match(r"([A-Za-z_]\w*)\s*=?\s*(.+)$", arg)
                if not m:
                    raise err(lineno, f"bad .pin {rest!r}")
                idx = eval_expr(m.group(2), symbols, f"line {lineno}")
                if not 0 <= idx <= 7:
                    raise err(lineno, f"pin index {idx} out of range 0..7")
                symbols[m.group(1).lower()] = idx
            elif directive == ".equ":
                m = re.match(r"([A-Za-z_]\w*)\s*=?\s*(.+)$", arg)
                if not m:
                    raise err(lineno, f"bad .equ {rest!r}")
                if m.group(1).lower() not in defines:
                    symbols[m.group(1).lower()] = eval_expr(
                        m.group(2), symbols, f"line {lineno}")
            elif directive == ".i2c_pins":
                for p in _split_operands(arg):
                    idx = eval_expr(p, symbols, f"line {lineno}")
                    if not 0 <= idx <= 7:
                        raise err(lineno, f"pin index {idx} out of range 0..7")
                    i2c_pins.add(idx)
            else:
                raise err(lineno, f"unknown directive {directive!r}")
            continue

        # Instructions ----------------------------------------------------
        m = re.match(r"([A-Za-z_][A-Za-z0-9_]*)\s*(.*)$", rest)
        mnemonic = m.group(1).lower().replace("-", "_")
        operands = _split_operands(m.group(2))
        where = f"line {lineno}"
        cur_addr = addr

        def make(size, fn):
            return _Item(lineno, rest, cur_addr, size, fn)

        def delay_of(ops, max_delay=31):
            ops2, dexpr = _parse_delay(ops, where)
            return ops2, dexpr

        def check_delay(dexpr, syms, max_delay=31):
            if dexpr is None:
                return 0
            d = eval_expr(dexpr, syms, where)
            if not 0 <= d <= max_delay:
                raise err(lineno, f"delay {d} out of range 0..{max_delay}")
            return d

        def pin_of(expr, syms):
            p = eval_expr(expr, syms, where)
            if not 0 <= p <= 7:
                raise err(lineno, f"pin index {p} out of range 0..7")
            return p

        def target_of(expr, syms):
            t = eval_expr(expr, syms, where)
            if not 0 <= t < prog_limit:
                raise err(lineno,
                          f"jump target {t} out of range 0..{prog_limit - 1}")
            return t

        if mnemonic in ("delay_cycles", "delay_nops"):
            if len(operands) != 1:
                raise err(lineno, f"{mnemonic} takes one operand")
            n = eval_expr(operands[0], symbols, where)
            if mnemonic == "delay_cycles":
                words, actual = delay_cycles_expansion(n, cur_addr)
                assert actual == n
            else:
                words = delay_nops_expansion(n)
            items.append(make(len(words), lambda syms, w=words: list(w)))
            addr += len(words)
            continue

        if mnemonic == "set_pin":
            mnemonic = "set"

        # Every remaining mnemonic emits exactly one word; encoding is
        # deferred to pass 2 so forward labels resolve.
        def encode(syms, mnemonic=mnemonic, operands=operands, lineno=lineno):
            where2 = f"line {lineno}"
            ops, dexpr = _parse_delay(operands, where2)

            def delay(max_delay=31):
                return check_delay(dexpr, syms, max_delay)

            def no_delay():
                if dexpr is not None:
                    raise err(lineno, f"{mnemonic} has no delay field")

            if mnemonic == "nop":
                if ops:
                    raise err(lineno, "nop takes no operands")
                return [0x0000 | delay()]
            if mnemonic in ("set", "side"):
                if len(ops) != 2:
                    raise err(lineno, f"{mnemonic} pin, value")
                pin = pin_of(ops[0], syms)
                val = eval_expr(ops[1], syms, where2)
                if val not in (0, 1):
                    raise err(lineno, f"{mnemonic} value {val} must be 0 or 1")
                if val == 1 and pin in i2c_pins:
                    raise err(lineno,
                              f"I2C lint: {mnemonic} 1 on open-drain pin {pin} "
                              f"(use clr_oe to release)")
                op = 0x1  # side is a syntax alias for SET (opcode C is DELAY)
                return [(op << 12) | (pin << 9) | (val << 8) | delay()]
            if mnemonic in ("clr_oe", "clroe"):
                if len(ops) != 1:
                    raise err(lineno, "clr_oe pin")
                return [0x2000 | (pin_of(ops[0], syms) << 9) | delay()]
            if mnemonic == "out":
                if not 1 <= len(ops) <= 2:
                    raise err(lineno, "out count [, dest]")
                count = eval_expr(ops[0], syms, where2)
                if not 1 <= count <= 32:
                    raise err(lineno, f"out count {count} out of range 1..32")
                dest_name = ops[1].lower() if len(ops) == 2 else "pin"
                if dest_name not in OUT_DEST:
                    raise err(lineno, f"unknown out dest {dest_name!r}")
                return [0x3000 | ((count - 1) << 7) | (OUT_DEST[dest_name] << 5)
                        | delay()]
            if mnemonic == "in":
                if not 1 <= len(ops) <= 2:
                    raise err(lineno, "in count [, src]")
                count = eval_expr(ops[0], syms, where2)
                if not 1 <= count <= 32:
                    raise err(lineno, f"in count {count} out of range 1..32")
                src_name = ops[1].lower() if len(ops) == 2 else "pins"
                if src_name not in IN_SRC:
                    raise err(lineno, f"unknown in src {src_name!r} "
                                      f"(pins, y, zero)")
                return [0x4000 | ((count - 1) << 7) | (IN_SRC[src_name] << 5)
                        | delay()]
            if mnemonic == "mov":
                if len(ops) != 2:
                    raise err(lineno, "mov dest, src")
                d, s = ops[0].lower(), ops[1].lower()
                if d not in REGS:
                    raise err(lineno, f"unknown register in mov {ops}")
                if s not in REGS:
                    # mov pinbase, N: immediate source code 6, imm3 in
                    # bits [5:3]; no delay field (hardware forces 0).
                    if d != "pinbase":
                        raise err(lineno, f"unknown register in mov {ops}")
                    no_delay()
                    imm = eval_expr(ops[1], syms, where2)
                    if not 0 <= imm <= 7:
                        raise err(lineno, f"mov pinbase imm {imm} out of range 0..7")
                    return [0x5000 | (REGS[d] << 9) | (6 << 6) | (imm << 3)]
                return [0x5000 | (REGS[d] << 9) | (REGS[s] << 6) | delay()]
            if mnemonic == "delay":
                no_delay()
                if len(ops) != 1:
                    raise err(lineno, "delay cycles")
                n = eval_expr(ops[0], syms, where2)
                if not 1 <= n <= 4096:
                    raise err(lineno, f"delay {n} out of range 1..4096")
                return [0xC000 | (n - 1)]
            if mnemonic == "wait":
                no_delay()
                timeout = 0
                ops2 = []
                for op in ops:
                    mm = re.match(r"^timeout\s+(.+)$", op, re.I)
                    if mm:
                        timeout = eval_expr(mm.group(1), syms, where2)
                    else:
                        ops2.append(op)
                if len(ops2) == 3:  # wait pol, pin, timeout_value
                    timeout = eval_expr(ops2[2], syms, where2)
                    ops2 = ops2[:2]
                if len(ops2) != 2:
                    raise err(lineno, "wait polarity, pin [, timeout N]")
                pol = eval_expr(ops2[0], syms, where2)
                if pol not in (0, 1):
                    raise err(lineno, f"wait polarity {pol} must be 0 or 1")
                pin = pin_of(ops2[1], syms)
                if not 0 <= timeout <= 255:
                    raise err(lineno, f"wait timeout {timeout} out of range 0..255")
                return [0x6000 | (pol << 11) | (pin << 8) | timeout]
            if mnemonic == "jmp":
                no_delay()
                if len(ops) == 1:
                    cond, target_expr = 0, ops[0]
                elif len(ops) == 2:
                    cname = ops[0].lower()
                    if cname in CONDS:
                        cond = CONDS[cname]
                    else:
                        cond = eval_expr(ops[0], syms, where2)
                        if not 0 <= cond <= 7:
                            raise err(lineno, f"jmp condition {cond} out of range 0..7")
                    target_expr = ops[1]
                else:
                    raise err(lineno, "jmp [condition,] target")
                return [0x7000 | (cond << 9) | target_of(target_expr, syms)]
            if mnemonic == "decj":
                if len(ops) != 1:
                    raise err(lineno, "decj target [delay d]")
                return [0x8000 | (target_of(ops[0], syms) << 4) | delay(15)]
            if mnemonic in ("push", "pull"):
                block = 0
                for op in ops:
                    if op.lower() == "block":
                        block = 1
                    elif op.lower() in ("noblock", "nonblock"):
                        block = 0
                    else:
                        raise err(lineno, f"unknown {mnemonic} operand {op!r}")
                op = 0x9 if mnemonic == "push" else 0xA
                return [(op << 12) | (block << 11) | delay()]
            if mnemonic == "irq":
                if len(ops) == 1:
                    mm = re.match(r"^(set|clear)\s+(.+)$", ops[0], re.I)
                    if not mm:
                        raise err(lineno, "irq set|clear index")
                    action, idx_expr = mm.group(1).lower(), mm.group(2)
                elif len(ops) == 2 and ops[0].lower() in ("set", "clear"):
                    action, idx_expr = ops[0].lower(), ops[1]
                elif len(ops) == 2 and ops[1].lower() in ("set", "clear"):
                    action, idx_expr = ops[1].lower(), ops[0]
                else:
                    raise err(lineno, "irq set|clear index")
                if idx_expr.strip().lower() == "all":
                    if action != "clear":
                        raise err(lineno, "only irq clear all is supported")
                    return [0xB000 | delay()]  # idx 0 + clear = clear all
                idx = eval_expr(idx_expr, syms, where2)
                if not 0 <= idx <= 7:
                    raise err(lineno, f"irq index {idx} out of range 0..7")
                return [0xB000 | (idx << 9) | ((1 if action == "set" else 0) << 8)
                        | delay()]
            if mnemonic == "ldi":
                no_delay()
                if len(ops) != 1:
                    raise err(lineno, "ldi immediate")
                imm = eval_expr(ops[0], syms, where2)
                if not 0 <= imm <= 4095:
                    raise err(lineno, f"ldi immediate {imm} out of range 0..4095")
                return [0xD000 | imm]
            if mnemonic == "shiftdir":
                if len(ops) != 1:
                    raise err(lineno, "shiftdir msb|lsb")
                name = ops[0].lower()
                if name in ("msb", "left", "0"):
                    direction = 0
                elif name in ("lsb", "right", "1"):
                    direction = 1
                else:
                    direction = eval_expr(ops[0], syms, where2)
                    if direction not in (0, 1):
                        raise err(lineno, "shiftdir direction must be msb or lsb")
                return [0xE000 | (direction << 11) | delay()]
            if mnemonic == "halt":
                if ops:
                    raise err(lineno, "halt takes no operands")
                return [0xF000 | delay()]
            raise err(lineno, f"unknown mnemonic {mnemonic!r}")

        items.append(make(1, encode))
        addr += 1

    if addr > prog_limit:
        raise AssemblerError(
            f"program is {addr} instructions, limit is {prog_limit} "
            f"for this engine (depths {PROG_DEPTHS})")

    words = []
    listing_lines = [
        "; PinForge listing: addr  word  cycles  source",
        "; cycles = 1 + delay field (WAIT/PUSH/PULL stalls excluded).",
        "; IN alignment: MSB mode X=(X<<n)|bits (byte ends in X[7:0] after",
        ";   8x IN 1); LSB mode X=(X>>n)|(bits<<(32-n)) (byte ends in",
        ";   X[31:24] after 8x IN 1, OUT 24 discard brings it to X[7:0]).",
    ]
    for item in items:
        encoded = item.encode(symbols)
        assert len(encoded) == item.size, (item.source, encoded)
        for k, word in enumerate(encoded):
            src = item.source if k == 0 else f"  ; ({item.source} expansion)"
            extra = ""
            if item.source.lower().startswith("delay_") and k == 0:
                n = eval_expr(item.source.split(None, 1)[1], symbols, "listing")
                extra = f"  ; actual {n} cycles, {len(encoded)} word(s)"
            listing_lines.append(
                f"{item.addr + k:3d}  0x{word:04X}  {instr_cycles(word):3d}  {src}{extra}")
            words.append(word)
    listing_lines.append(f"; total {len(words)} instruction(s), limit {prog_limit}")
    return words, "\n".join(listing_lines) + "\n"


def assemble(text, defines=None):
    """Assemble source text -> list of 16-bit instruction words.

    defines: optional {NAME: int} overriding .equ values (e.g. MODE)."""
    words, _ = assemble_with_listing(text, defines)
    return words


def main(argv=None):
    ap = argparse.ArgumentParser(description="PinForge assembler")
    ap.add_argument("source", help="input .pf file")
    ap.add_argument("-o", "--output", help="output .bin (big-endian words)")
    ap.add_argument("--hex", nargs="?", const=True, default=None,
                    help="also write .hex text (optional path)")
    ap.add_argument("-D", "--define", action="append", default=[],
                    metavar="NAME=VALUE", help="override an .equ (repeatable)")
    ap.add_argument("--listing", nargs="?", const=True, default=None,
                    help="also write listing (optional path); '-' for stdout")
    args = ap.parse_args(argv)

    with open(args.source) as f:
        text = f.read()
    try:
        defines = {}
        for d in args.define:
            name, _, value = d.partition("=")
            defines[name.strip()] = int(value.strip(), 0)
        words, listing = assemble_with_listing(text, defines)
    except AssemblerError as e:
        print(f"{args.source}: error: {e}", file=sys.stderr)
        return 1

    base = args.source.rsplit(".", 1)[0]
    out_bin = args.output or (base + ".bin")
    with open(out_bin, "wb") as f:
        f.write(struct.pack(f">{len(words)}H", *words))
    print(f"{args.source}: {len(words)} instruction(s) -> {out_bin}")
    if args.hex is not None:
        hex_path = base + ".hex" if args.hex is True else args.hex
        with open(hex_path, "w") as f:
            for w in words:
                f.write(f"{w:04x}\n")
        print(f"  hex -> {hex_path}")
    if args.listing is not None:
        if args.listing == "-":
            print(listing, end="")
        else:
            lst_path = base + ".lst" if args.listing is True else args.listing
            with open(lst_path, "w") as f:
                f.write(listing)
            print(f"  listing -> {lst_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
