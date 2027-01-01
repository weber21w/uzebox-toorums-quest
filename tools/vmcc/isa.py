"""Instruction set of the UzeNet coprocessor bytecode VM, standard v1
(uzenet_coproc.h / uzenet_coproc.c, firmware 29caeb65).

Each instruction is one or more 16-bit little-endian words:
  [op:4][rd:4][ra:4][rb:4]  or  [op:4][rd:4][imm8:8]
LDI16, the EXT loads/stores, BR16 and CALL16 take one extra word; LDI32 two.
Registers are 32-bit; r0 reads as 0. Flags are Z/N/V/C.
"""
SYS, LDI8, LDI16, ADD, SUB, MULQ16, DIVQ16, BIT = range(8)
LD8, LD16, LD32, ST8, ST16, ST32, BR, CALL = range(8, 16)
ADDI = SYS            # op 0 with rd != 0: r[rd] += (int8_t)imm8

(B_AND, B_OR, B_XOR, B_NOT, B_SHL, B_SHR, B_ASR, B_MOV, B_CMP,
 B_MUL, B_SDIV, B_UDIV, B_SMOD, B_UMOD, B_SXTB, B_ZXTH) = range(16)

EQ, NE, LT, GE, GT, LE, ALWAYS, LO, HS, HI, LS, MI, PL, VS, VC = range(15)
INV = {EQ: NE, NE: EQ, LT: GE, GE: LT, GT: LE, LE: GT, LO: HS, HS: LO, HI: LS, LS: HI,
       MI: PL, PL: MI, VS: VC, VC: VS}

SYS_HALT, SYS_YIELD, SYS_FB_DRAW, SYS_APU_WRITE = 0, 1, 2, 3

# CALL/EXT sub-ops (the rd field of op 0xF)
CALL_REL, CALL_RET, CALL_REG = 0, 1, 2
(X_LD8, X_LD16, X_LD32, X_ST8, X_ST16, X_ST32, X_LD8S, X_LD16U,
 X_LDI32, X_BR16, X_CALL16) = range(3, 14)

OPNAMES = ['sys', 'ldi8', 'ldi16', 'add', 'sub', 'mulq16', 'divq16', 'bit',
           'ld8', 'ld16', 'ld32', 'st8', 'st16', 'st32', 'br', 'call']
BITNAMES = ['and', 'or', 'xor', 'not', 'shl', 'shr', 'asr', 'mov', 'cmp',
            'mul', 'sdiv', 'udiv', 'smod', 'umod', 'sxtb', 'zxth']
CCNAMES = ['eq', 'ne', 'lt', 'ge', 'gt', 'le', 'always', 'lo', 'hs', 'hi', 'ls',
           'mi', 'pl', 'vs', 'vc']
XNAMES = {X_LD8: 'ld8', X_LD16: 'ld16', X_LD32: 'ld32', X_ST8: 'st8', X_ST16: 'st16',
          X_ST32: 'st32', X_LD8S: 'ld8s', X_LD16U: 'ld16u'}

# loads by (size, signed) -> (short opcode or None, ext sub-op); stores by size
LOAD = {(1, False): (LD8, X_LD8), (1, True): (None, X_LD8S),
        (2, True): (LD16, X_LD16), (2, False): (None, X_LD16U),
        (4, True): (LD32, X_LD32), (4, False): (LD32, X_LD32)}
STORE = {1: (ST8, X_ST8), 2: (ST16, X_ST16), 4: (ST32, X_ST32)}


def enc(op, rd, ra, rb):
    assert 0 <= op < 16 and 0 <= rd < 16 and 0 <= ra < 16 and 0 <= rb < 16
    return (op << 12) | (rd << 8) | (ra << 4) | rb


def enci(op, rd, imm8):
    assert -128 <= imm8 <= 255
    return (op << 12) | (rd << 8) | (imm8 & 0xFF)


def s8(v):
    return v - 256 if v & 0x80 else v


def s16(v):
    return v - 65536 if v & 0x8000 else v


def disasm(words, pc):
    """Disassemble the instruction at words[pc]. Returns (text, length)."""
    w = words[pc]
    op, rd, ra, rb, imm = w >> 12, (w >> 8) & 15, (w >> 4) & 15, w & 15, w & 0xFF

    def nxt(k=1):
        return words[pc + k] if pc + k < len(words) else 0

    if op == SYS:
        if rd:
            return 'addi r%d, %d' % (rd, s8(imm)), 1
        return {0: 'halt', 1: 'yield'}.get(imm, 'sys %d' % imm), 1
    if op == LDI8:
        return 'ldi8 r%d, %d' % (rd, s8(imm)), 1
    if op == LDI16:
        return 'ldi16 r%d, %d' % (rd, s16(nxt())), 2
    if op in (ADD, SUB, MULQ16, DIVQ16):
        return '%s r%d, r%d, r%d' % (OPNAMES[op], rd, ra, rb), 1
    if op == BIT:
        if rb == B_CMP:
            return 'cmp r%d, r%d' % (rd, ra), 1
        return '%s r%d, r%d' % (BITNAMES[rb], rd, ra), 1
    if op in (LD8, LD16, LD32, ST8, ST16, ST32):
        scale = {LD8: 1, ST8: 1, LD16: 2, ST16: 2, LD32: 4, ST32: 4}[op]
        return '%s r%d, [r%d+%d]' % (OPNAMES[op], rd, ra, rb * scale), 1
    if op == BR:
        return 'br.%s %d' % (CCNAMES[rd] if rd < 15 else '?', pc + 1 + s8(imm)), 1
    if rd == CALL_RET:
        return 'ret', 1
    if rd == CALL_REG:
        return 'call r%d' % rb, 1
    if rd == CALL_REL:
        return 'call %d' % (pc + 1 + s8(imm)), 1
    if rd in XNAMES:
        return '%s r%d, [r%d%+d]' % (XNAMES[rd], ra, rb, s16(nxt())), 2
    if rd == X_LDI32:
        v = nxt(1) | (nxt(2) << 16)
        return 'ldi32 r%d, %d' % (rb, v - (1 << 32) if v >> 31 else v), 3
    if rd == X_BR16:
        return 'br16.%s %d' % (CCNAMES[rb] if rb < 15 else '?', pc + 2 + s16(nxt())), 2
    if rd == X_CALL16:
        return 'call16 %d' % (pc + 2 + s16(nxt())), 2
    return 'ext? %04x' % w, 1
