"""Code generator for vmcc: AST -> assembly items for the coprocessor VM.

Register use:
  r0       always zero
  r1..r7   expression temporaries (caller-saved); r1 holds return values
  r8..r11  register variables (callee-saved)
  r12      frame pointer
  r13      stack pointer (byte address in the data slot, grows down)
  r14      scratch for small constants (shift counts, compare operands);
           never live across another instruction sequence
  r15      program counter

Calls: the caller stores argument i at [sp + 4*i], then CALL pushes a 2-byte
return address. The callee saves r12 and the register variables it uses.
"""
from lex import CompileError
from front import LVar, GVar, Func, T_INT, T_UINT, T_SHORT, T_CHAR, is_int
import isa as I

TEMPS = (1, 2, 3, 4, 5, 6, 7)
RVARS = (8, 9, 10, 11)
FP, SP, SCR = 12, 13, 14

INV = I.INV
SIGNED_CC = {'==': I.EQ, '!=': I.NE, '<': I.LT, '>=': I.GE, '>': I.GT, '<=': I.LE}
UNSIGNED_CC = {'==': I.EQ, '!=': I.NE, '<': I.LO, '>=': I.HS, '>': I.HI, '<=': I.LS}


def fits8(v):
    return -128 <= v <= 127


def fits16(v):
    return -32768 <= v <= 32767


def s32(v):
    v &= 0xFFFFFFFF
    return v - (1 << 32) if v >> 31 else v


def log2(v):
    if v > 0 and v & (v - 1) == 0:
        return v.bit_length() - 1
    return None


class FuncGen:
    def __init__(self, cg, f):
        self.cg = cg
        self.f = f
        self.items = []
        self.used = set()
        self.refs = set()
        self.loops = []          # (break_label, continue_label or None)
        self.ret_label = cg.label('ret')
        self.user_labels = {}

    # ---- emit ------------------------------------------------------------
    def emit(self, *item):
        self.items.append(item)

    def ins(self, op, rd, ra, rb):
        self.emit('ins', I.enc(op, rd, ra, rb))

    def insi(self, op, rd, imm):
        self.emit('ins', I.enci(op, rd, imm))

    def label(self, name):
        self.emit('label', name)

    def br(self, cc, label):
        self.emit('br', cc, label)

    def mov(self, rd, ra):
        if rd != ra:
            self.ins(I.BIT, rd, ra, I.B_MOV)

    def bit(self, sub, rd, ra):
        self.ins(I.BIT, rd, ra, sub)

    def cmp(self, a, b):
        self.ins(I.BIT, a, b, I.B_CMP)

    def ldc(self, rd, v):
        """Load a 32-bit constant into rd (1, 2 or 3 words, one instruction)."""
        v = s32(v)
        if fits8(v):
            self.insi(I.LDI8, rd, v)
        elif fits16(v):
            self.emit('ldi16', rd, v)
        else:
            u = v & 0xFFFFFFFF
            self.emit('words', [I.enc(I.CALL, I.X_LDI32, 0, rd), u & 0xFFFF, u >> 16])

    def addi(self, rd, ra, c):
        """rd = ra + c."""
        c = s32(c)
        if c == 0:
            self.mov(rd, ra)
        elif rd == ra and fits8(c):
            self.insi(I.ADDI, rd, c)
        else:
            assert rd != 0
            self.ldc(SCR, c)
            self.ins(I.ADD, rd, ra, SCR)

    def ldsym(self, rd, label, addend=0):
        self.refs.add(label)
        self.emit('ldsym', rd, label, addend)

    # ---- registers ---------------------------------------------------------
    def alloc(self, tok=None):
        for r in TEMPS:
            if r not in self.used:
                self.used.add(r)
                return r
        raise CompileError('expression too complex (out of registers)', tok)

    def free(self, r):
        if r in TEMPS:
            self.used.discard(r)

    def owned(self, v):
        """v is (reg, owned). Returns an owned register holding the value."""
        r, own = v
        if own:
            return r
        t = self.alloc()
        self.mov(t, r)
        return t

    def release(self, v):
        if v[1]:
            self.free(v[0])

    # ---- memory -------------------------------------------------------------
    def memop(self, short, xsub, size, r, base, off):
        """One load or store of r at base+off. base is a register, or
        ('sym', label) for an absolute data address (EXT form off r0)."""
        if isinstance(base, tuple):
            self.refs.add(base[1])
            self.emit('extsym', xsub, r, base[1], off)
            return
        if short is not None and off % size == 0 and 0 <= off // size <= 15:
            self.ins(short, r, base, off // size)
        elif fits16(off):
            self.emit('words', [I.enc(I.CALL, xsub, r, base), off & 0xFFFF])
        else:
            assert r != SCR
            self.ldc(SCR, off)
            self.ins(I.ADD, SCR, base, SCR)
            self.emit('words', [I.enc(I.CALL, xsub, r, SCR), 0])

    def load(self, ty, rd, base, off):
        short, xsub = I.LOAD[(ty.size, bool(ty.signed) or ty.size == 4)]
        self.memop(short, xsub, ty.size, rd, base, off)

    def store(self, size, rs, base, off):
        short, xsub = I.STORE[size]
        self.memop(short, xsub, size, rs, base, off)

    def norm(self, r, ty):
        """Truncate/extend register r to integer type ty (in place)."""
        if ty.kind != 'int' or ty.size == 4:
            return
        if ty.size == 1:
            if ty.signed:
                self.bit(I.B_SXTB, r, r)
            else:
                self.emit('ldi16', SCR, 255)
                self.bit(I.B_AND, r, SCR)
        elif ty.signed:
            self.insi(I.LDI8, SCR, 16)
            self.bit(I.B_SHL, r, SCR)
            self.bit(I.B_ASR, r, SCR)
        else:
            self.bit(I.B_ZXTH, r, r)

    # ---- addresses ------------------------------------------------------
    def gen_addr(self, e):
        """Returns ('sym', label, off) or ('reg', reg, owned, off)."""
        k = e.kind
        if k == 'var':
            s = e.sym
            if isinstance(s, LVar):
                assert s.reg is None
                return ('reg', FP, False, s.offset)
            return ('sym', s.label, 0)
        if k == 'str':
            return ('sym', e.sym.label, 0)
        if k == 'member':
            a = self.gen_addr(e.a)
            off = e.mem.offset
            if a[0] == 'sym':
                return ('sym', a[1], a[2] + off)
            return ('reg', a[1], a[2], a[3] + off)
        if k == 'deref':
            p = e.a
            if p.kind == 'bin' and p.op in ('+', '-') and p.r.kind == 'num' and p.ty.kind == 'ptr':
                off = p.r.val if p.op == '+' else -p.r.val
                if fits16(off):
                    inner = self.gen_addr_of_ptr(p.l)
                    if inner[0] == 'sym':
                        return ('sym', inner[1], inner[2] + off)
                    return ('reg', inner[1], inner[2], inner[3] + off)
            return self.gen_addr_of_ptr(p)
        raise CompileError('not an lvalue', e.tok)

    def gen_addr_of_ptr(self, p):
        if p.kind == 'addr' and p.a.kind in ('var', 'str', 'member') and \
                not (p.a.kind == 'var' and isinstance(p.a.sym, Func)):
            return self.gen_addr(p.a)
        r, own = self.gen_operand(p)
        return ('reg', r, own, 0)

    def materialize(self, a):
        """Turn an address into ('reg', r, owned, 0) with an owned register."""
        if a[0] == 'sym':
            r = self.alloc()
            self.ldsym(r, a[1], a[2])
            return r
        _, base, own, off = a
        if off == 0:
            return self.owned((base, own))
        r = base if own else self.alloc()
        self.addi(r, base, off)
        return r

    def addr_parts(self, a):
        """Address -> (base, owned, off). A symbol stays symbolic: base is
        ('sym', label) and loads/stores use the absolute EXT form."""
        if a[0] == 'sym':
            return ('sym', a[1]), False, a[2]
        return a[1], a[2], a[3]

    def load_from(self, ty, a, rd=None):
        base, own, off = self.addr_parts(a)
        if rd is None:
            rd = base if own else self.alloc()
        self.load(ty, rd, base, off)
        if own and base != rd:
            self.free(base)
        return rd

    # ---- register pressure ----------------------------------------------
    def need(self, e):
        """Conservative count of temporaries needed to evaluate e."""
        n = getattr(e, '_need', None)
        if n is None:
            n = self._need(e)
            try:
                e._need = n
            except AttributeError:
                pass
        return n

    def need_addr(self, e):
        k = e.kind
        if k == 'var':
            return 0 if isinstance(e.sym, LVar) else 1
        if k == 'str':
            return 1
        if k == 'member':
            return self.need_addr(e.a)
        if k == 'deref':
            return self.need(e.a)
        return self.need(e)

    def need_cond(self, e):
        k = e.kind
        if k in ('and', 'or'):
            return max(self.need_cond(e.l), self.need_cond(e.r))
        if k == 'lognot':
            return self.need_cond(e.a)
        if k == 'bin' and e.op in SIGNED_CC:
            return max(self.need(e.l), self.need(e.r) + 1)
        return self.need(e)

    def _need(self, e):
        k = e.kind
        nd = self.need
        if k in ('num', 'str', 'reg'):
            return 1
        if k == 'var':
            return 1
        if k in ('member', 'deref'):
            return max(1, self.need_addr(e))
        if k == 'addr':
            return max(1, self.need_addr(e.a))
        if k in ('cast', 'neg', 'bitnot'):
            return max(1, nd(e.a))
        if k in ('lognot', 'and', 'or'):
            return 1 + self.need_cond(e)
        if k == 'bin':
            if e.op in SIGNED_CC:
                return 1 + self.need_cond(e)
            return max(nd(e.l), nd(e.r) + 1)
        if k == 'cond':
            return max(self.need_cond(e.c), nd(e.a), nd(e.b), 1)
        if k == 'comma':
            return max(nd(e.a), nd(e.b))
        if k == 'assign':
            if e.l.ty.kind == 'struct':
                return 3
            return self.need_addr(e.l) + nd(e.r)
        if k == 'opassign':
            return self.need_addr(e.l) + 1 + nd(e.r)
        if k == 'incdec':
            return self.need_addr(e.a) + 2
        if k == 'call':
            return 1 + max([nd(a) for a in e.args] + [nd(e.fn), 0])
        if k == 'intrin':
            if not e.args:
                return 1
            return max(nd(e.args[0]), nd(e.args[1]) + 1)
        return 4

    def hold(self, held, e, fn):
        """Run fn() (which evaluates e) while keeping the (reg, owned) values in
        held. If e needs more temporaries than are free, the owned ones are
        pushed to the stack first and reloaded afterwards, possibly into other
        registers. Returns (fn result, updated held list)."""
        free = len(TEMPS) - len(self.used)
        spill = [r for r, o in held if o]
        if self.need(e) <= free or not spill:
            return fn(), held
        k = len(spill)
        self.addi(SP, SP, -4 * k)
        for j, r in enumerate(spill):
            self.store(4, r, SP, 4 * j)
            self.free(r)
        res = fn()
        remap = {}
        for j, r in enumerate(spill):
            nr = self.alloc()
            self.load(T_INT, nr, SP, 4 * j)
            remap[r] = nr
        self.addi(SP, SP, 4 * k)
        return res, [(remap[r], o) if o else (r, o) for r, o in held]

    # ---- expressions ------------------------------------------------------
    def gen_operand(self, e):
        if e.kind == 'var' and isinstance(e.sym, LVar) and e.sym.reg is not None:
            return (e.sym.reg, False)
        return (self.gen_expr(e), True)

    def gen_expr(self, e):
        """Evaluate e into a newly owned temp register (None for void)."""
        k = e.kind
        m = getattr(self, 'x_' + k, None)
        if m is None:
            raise CompileError('cannot generate code for %s' % k, e.tok)
        return m(e)

    def x_num(self, e):
        r = self.alloc(e.tok)
        self.ldc(r, e.val)
        return r

    def x_var(self, e):
        s = e.sym
        if isinstance(s, LVar) and s.reg is not None:
            r = self.alloc(e.tok)
            self.mov(r, s.reg)
            return r
        if e.ty.kind in ('array', 'func', 'struct'):
            return self.materialize(self.gen_addr(e))
        return self.load_from(e.ty, self.gen_addr(e))

    def x_str(self, e):
        return self.materialize(self.gen_addr(e))

    def x_member(self, e):
        if e.ty.kind in ('array', 'struct'):
            return self.materialize(self.gen_addr(e))
        return self.load_from(e.ty, self.gen_addr(e))

    x_deref = x_member

    def x_addr(self, e):
        a = e.a
        if a.kind == 'var' and isinstance(a.sym, Func):
            r = self.alloc(e.tok)
            self.ldsym(r, a.sym.label)
            return r
        return self.materialize(self.gen_addr(a))

    def x_cast(self, e):
        if e.ty.kind == 'void':
            self.gen_discard(e.a)
            return None
        r = self.gen_expr(e.a)
        src, dst = e.a.ty, e.ty
        if dst.kind == 'int' and dst.size < 4:
            if src.kind != 'int' or src.size > dst.size or src.signed != dst.signed:
                self.norm(r, dst)
        return r

    def x_neg(self, e):
        a = self.gen_operand(e.a)
        r = self.owned(a) if a[1] else self.alloc(e.tok)
        self.ins(I.SUB, r, 0, a[0])
        return r

    def x_bitnot(self, e):
        a = self.gen_operand(e.a)
        r = a[0] if a[1] else self.alloc(e.tok)
        self.bit(I.B_NOT, r, a[0])
        return r

    def x_lognot(self, e):
        return self.gen_bool(e)

    x_and = x_or = x_lognot

    def x_comma(self, e):
        self.gen_discard(e.a)
        return self.gen_expr(e.b)

    def x_cond(self, e):
        lelse = self.cg.label('else')
        lend = self.cg.label('endc')
        self.gen_branch(e.c, lelse, False)
        if e.ty.kind == 'void':
            self.gen_discard(e.a)
            self.br(I.ALWAYS, lend)
            self.label(lelse)
            self.gen_discard(e.b)
            self.label(lend)
            return None
        r = self.gen_expr(e.a)
        self.free(r)                # the second arm may reuse it until the join
        self.br(I.ALWAYS, lend)
        self.label(lelse)
        v = self.gen_expr(e.b)
        self.mov(r, v)
        self.free(v)
        self.used.add(r)
        self.label(lend)
        return r

    def x_bin(self, e):
        op = e.op
        if op in SIGNED_CC:
            return self.gen_bool(e)
        if op == '*':
            return self.gen_mul(e)
        if op in ('/', '%'):
            return self.gen_div(e)
        l = self.gen_operand(e.l)
        rc = e.r.val if e.r.kind == 'num' else None
        if op in ('+', '-'):
            if rc is not None:
                d = l[0] if l[1] else self.alloc(e.tok)
                self.addi(d, l[0], rc if op == '+' else -rc)
                return d
            r, (l,) = self.hold([l], e.r, lambda: self.gen_operand(e.r))
            d = l[0] if l[1] else (r[0] if r[1] else self.alloc(e.tok))
            self.ins(I.ADD if op == '+' else I.SUB, d, l[0], r[0])
            if r[1] and r[0] != d:
                self.free(r[0])
            if l[1] and l[0] != d:
                self.free(l[0])
            return d
        sub = {'&': I.B_AND, '|': I.B_OR, '^': I.B_XOR, '<<': I.B_SHL}.get(op)
        if op == '>>':
            sub = I.B_ASR if e.ty.signed else I.B_SHR
        d = self.owned(l)
        if rc is not None:
            if op in ('<<', '>>'):
                rc &= 31
                if rc == 0:
                    return d
            self.ldc(SCR, rc)
            self.bit(sub, d, SCR)
            return d
        r, ((d, _),) = self.hold([(d, True)], e.r, lambda: self.gen_operand(e.r))
        self.bit(sub, d, r[0])
        self.release(r)
        return d

    def gen_mul(self, e):
        l, r = e.l, e.r
        if l.kind == 'num':
            l, r = r, l
        if r.kind == 'num':
            c = s32(r.val)
            a = self.gen_operand(l)
            if c == 0:
                self.release(a)
                rr = self.alloc(e.tok)
                self.insi(I.LDI8, rr, 0)
                return rr
            if c == 1:
                return self.owned(a)
            if c == -1:
                d = a[0] if a[1] else self.alloc(e.tok)
                self.ins(I.SUB, d, 0, a[0])
                return d
            d = self.owned(a)
            sh = log2(c & 0xFFFFFFFF)
            self.ldc(SCR, sh if sh is not None else c)
            self.bit(I.B_SHL if sh is not None else I.B_MUL, d, SCR)
            return d
        d = self.owned(self.gen_operand(l))
        b, ((d, _),) = self.hold([(d, True)], r, lambda: self.gen_operand(r))
        self.bit(I.B_MUL, d, b[0])
        self.release(b)
        return d

    def gen_div(self, e):
        signed = e.ty.signed
        sub = {('/', True): I.B_SDIV, ('%', True): I.B_SMOD,
               ('/', False): I.B_UDIV, ('%', False): I.B_UMOD}[(e.op, signed)]
        if e.r.kind == 'num':
            c = e.r.val & 0xFFFFFFFF
            sh = log2(c)
            d = self.owned(self.gen_operand(e.l))
            if sh == 0:
                if e.op == '%':
                    self.insi(I.LDI8, d, 0)
                return d
            if sh is not None and not signed:
                if e.op == '/':
                    self.insi(I.LDI8, SCR, sh)
                    self.bit(I.B_SHR, d, SCR)
                else:
                    self.ldc(SCR, c - 1)
                    self.bit(I.B_AND, d, SCR)
                return d
            if c == 0:
                raise CompileError('division by zero', e.tok)
            self.ldc(SCR, c)
            self.bit(sub, d, SCR)
            return d
        d = self.owned(self.gen_operand(e.l))
        b, ((d, _),) = self.hold([(d, True)], e.r, lambda: self.gen_operand(e.r))
        self.bit(sub, d, b[0])
        self.release(b)
        return d

    def x_intrin(self, e):
        n = e.name
        if n == '__yield':
            self.insi(I.SYS, 0, I.SYS_YIELD)
            return None
        if n == '__halt':
            self.insi(I.SYS, 0, I.SYS_HALT)
            return None
        if n == '__fb_draw':
            return self.fb_draw(e, I.SYS_FB_DRAW)
        if n == '__apu_write':
            return self.fb_draw(e, I.SYS_APU_WRITE)
        a = self.gen_operand(e.args[0])
        b, (a,) = self.hold([a], e.args[1], lambda: self.gen_operand(e.args[1]))
        d = a[0] if a[1] else (b[0] if b[1] else self.alloc(e.tok))
        self.ins(I.MULQ16 if n == '__mulq' else I.DIVQ16, d, a[0], b[0])
        if a[1] and a[0] != d:
            self.free(a[0])
        if b[1] and b[0] != d:
            self.free(b[0])
        return d

    def fb_draw(self, e, sys_op=I.SYS_FB_DRAW):
        """SYS FB_DRAW takes r1 = data offset, r2 = length and returns r1.
        Same register discipline as a call: live temporaries go to the stack
        while r1/r2 are in use."""
        live = sorted(self.used)
        size = 4 * (2 + len(live))
        self.addi(SP, SP, -size)
        for j, r in enumerate(live):
            self.store(4, r, SP, 4 * (2 + j))
            self.used.discard(r)
        for i, a in enumerate(e.args):
            r = self.gen_expr(a)
            self.store(4, r, SP, 4 * i)
            self.free(r)
        self.load(T_INT, 1, SP, 0)
        self.load(T_INT, 2, SP, 4)
        self.insi(I.SYS, 0, sys_op)
        self.used.update(live)
        res = self.alloc(e.tok)
        self.mov(res, 1)
        for j, r in enumerate(live):
            self.load(T_INT, r, SP, 4 * (2 + j))
        self.addi(SP, SP, size)
        return res

    # ---- assignment --------------------------------------------------------
    def x_assign(self, e, want=True):
        l = e.l
        if l.ty.kind == 'struct':
            return self.struct_copy(e, want)
        if l.kind == 'var' and isinstance(l.sym, LVar) and l.sym.reg is not None:
            if e.r.kind == 'num' and not want:
                self.ldc(l.sym.reg, e.r.val)
                return None
            v = self.gen_operand(e.r)
            self.mov(l.sym.reg, v[0])
            if not want:
                self.release(v)
                return None
            return self.owned(v)
        a = self.gen_addr(l)
        base, own, off = self.addr_parts(a)
        v, ((base, own),) = self.hold([(base, own)], e.r, lambda: self.gen_operand(e.r))
        self.store(l.ty.size, v[0], base, off)
        if own:
            self.free(base)
        if not want:
            self.release(v)
            return None
        r = self.owned(v)
        self.norm(r, l.ty)
        return r

    def struct_copy(self, e, want):
        dst = self.materialize(self.gen_addr(e.l))
        src = self.materialize(self.gen_addr(e.r)) if e.r.kind != 'call' else None
        if src is None:
            raise CompileError('struct-returning calls are not supported', e.tok)
        t = self.alloc(e.tok)
        n = e.l.ty.size
        off = 0
        while off < n:
            size = 4 if n - off >= 4 else (2 if n - off >= 2 else 1)
            self.load(T_INT if size == 4 else (T_SHORT if size == 2 else T_CHAR), t, src, off)
            self.store(size, t, dst, off)
            off += size
        self.free(t)
        self.free(src)
        if want:
            return dst
        self.free(dst)
        return None

    def x_opassign(self, e, want=True):
        l = e.l
        fake = _Bin(e.op, e.cty, e.r, e.tok)
        if l.kind == 'var' and isinstance(l.sym, LVar) and l.sym.reg is not None:
            fake.l = _Reg(l.sym.reg, l.ty)
            v = self.gen_expr(fake)
            self.mov(l.sym.reg, v)
            if not want:
                self.free(v)
                return None
            return v
        a = self.gen_addr(l)
        if a[0] == 'sym':
            base, own, off = self.addr_parts(a)
        else:
            _, base, own, off = a
            if not own and base not in (FP, SP):
                # the base is a register variable; it can't change underneath us
                pass
        cur = self.alloc(e.tok)
        self.load(l.ty, cur, base, off)
        fake.l = _Reg(cur, l.ty, owned=True)
        if own and self.need(e.r) + 4 > len(TEMPS) - len(self.used):
            # keep the address on the stack while the right side is computed
            self.used.discard(cur)
            v, ((base, own),) = self.hold([(base, own)], _Big(), lambda: self._opassign_rhs(fake, cur))
        else:
            v = self.gen_expr(fake)
        self.store(l.ty.size, v, base, off)
        if own:
            self.free(base)
        if not want:
            self.free(v)
            return None
        self.norm(v, l.ty)
        return v

    def _opassign_rhs(self, fake, cur):
        self.used.add(cur)
        return self.gen_expr(fake)

    def x_reg(self, e):
        if e.owned:
            return e.reg
        r = self.alloc()
        self.mov(r, e.reg)
        return r

    def x_incdec(self, e, want=True):
        l = e.a
        d = e.delta
        if l.kind == 'var' and isinstance(l.sym, LVar) and l.sym.reg is not None:
            rv = l.sym.reg
            old = None
            if want and not e.pre:
                old = self.alloc(e.tok)
                self.mov(old, rv)
            self.addi(rv, rv, d)
            if not want:
                return None
            if e.pre:
                r = self.alloc(e.tok)
                self.mov(r, rv)
                return r
            return old
        a = self.gen_addr(l)
        base, own, off = self.addr_parts(a)
        cur = self.alloc(e.tok)
        self.load(l.ty, cur, base, off)
        new = self.alloc(e.tok)
        self.mov(new, cur)
        self.addi(new, new, d)
        self.store(l.ty.size, new, base, off)
        if own:
            self.free(base)
        if not want:
            self.free(cur)
            self.free(new)
            return None
        if e.pre:
            self.free(cur)
            self.norm(new, l.ty)
            return new
        self.free(new)
        return cur

    def gen_discard(self, e):
        k = e.kind
        if k in ('assign', 'opassign', 'incdec'):
            getattr(self, 'x_' + k)(e, want=False)
            return
        if k == 'comma':
            self.gen_discard(e.a)
            self.gen_discard(e.b)
            return
        if k == 'cast' and e.ty.kind == 'void':
            self.gen_discard(e.a)
            return
        r = self.gen_expr(e)
        if r is not None:
            self.free(r)

    # ---- calls -------------------------------------------------------------
    def x_call(self, e):
        fn = e.fn
        target = None
        fnreg = None
        if fn.kind == 'addr' and fn.a.kind == 'var' and isinstance(fn.a.sym, Func):
            target = fn.a.sym.label
        else:
            fnreg = fn          # evaluated after the arguments are stored
        return self.emit_call(target, fnreg, list(e.args), e.ty.kind != 'void', e.tok)

    def emit_call(self, target, fnreg, args, has_result, tok):
        """args are AST nodes or already-evaluated owned registers (ints).

        Live temporaries are stored below the argument area and their
        registers are free while the arguments are computed, so any number
        of arguments and nested calls work. Each argument is stored as soon
        as it is computed.
        """
        pre = [a for a in args if isinstance(a, int)]
        live = sorted(r for r in self.used if r not in pre)
        n = len(args)
        size = 4 * (n + len(live))
        if size:
            self.addi(SP, SP, -size)
        for j, r in enumerate(live):
            self.store(4, r, SP, 4 * (n + j))
            self.used.discard(r)
        for i, a in enumerate(args):
            r = a if isinstance(a, int) else self.gen_expr(a)
            self.store(4, r, SP, 4 * i)
            self.free(r)
        if target is not None:
            self.refs.add(target)
            self.emit('call', target)
        else:
            r = self.gen_expr(fnreg)
            self.emit('ins', I.enci(I.CALL, 2, r))
            self.free(r)
        self.used.update(live)
        res = None
        if has_result:
            res = self.alloc(tok)
            self.mov(res, 1)
        for j, r in enumerate(live):
            self.load(T_INT, r, SP, 4 * (n + j))
        if size:
            self.addi(SP, SP, size)
        return res

    # ---- conditions --------------------------------------------------------
    def gen_bool(self, e):
        lf = self.cg.label('f')
        le = self.cg.label('e')
        self.gen_branch(e, lf, False)
        r = self.alloc(e.tok)
        self.insi(I.LDI8, r, 1)
        self.br(I.ALWAYS, le)
        self.label(lf)
        self.insi(I.LDI8, r, 0)
        self.label(le)
        return r

    def gen_branch(self, e, label, when):
        """Jump to label if bool(e) == when."""
        k = e.kind
        if k == 'num':
            if bool(e.val) == when:
                self.br(I.ALWAYS, label)
            return
        if k == 'lognot':
            self.gen_branch(e.a, label, not when)
            return
        if k in ('and', 'or'):
            short = (k == 'and') != when
            # and/false or or/true: either side decides on its own
            if short:
                self.gen_branch(e.l, label, when)
                self.gen_branch(e.r, label, when)
            else:
                skip = self.cg.label('sk')
                self.gen_branch(e.l, skip, not when)
                self.gen_branch(e.r, label, when)
                self.label(skip)
            return
        if k == 'bin' and e.op in SIGNED_CC:
            self.compare_branch(e, label, when)
            return
        if k == 'cast' and e.ty.kind != 'void' and e.ty.size >= e.a.ty.size and e.a.ty.kind != 'struct':
            self.gen_branch(e.a, label, when)
            return
        v = self.gen_operand(e)
        self.cmp(v[0], 0)
        self.release(v)
        self.br(I.NE if when else I.EQ, label)

    def compare_branch(self, e, label, when):
        op = e.op
        unsigned = not e.cty.signed
        rzero = e.r.kind == 'num' and e.r.val == 0
        if unsigned and rzero and op in ('<', '>=', '>', '<='):
            # x < 0u is false; x >= 0u true; x > 0u is x != 0; x <= 0u is x == 0
            if op in ('<', '>='):
                self.gen_discard(e.l)
                if (op == '>=') == when:
                    self.br(I.ALWAYS, label)
                return
            op = '!=' if op == '>' else '=='
        a = self.gen_operand(e.l)
        if e.r.kind == 'num':
            if s32(e.r.val) == 0:
                self.cmp(a[0], 0)
            else:
                self.ldc(SCR, e.r.val)
                self.cmp(a[0], SCR)
            self.release(a)
        else:
            b, (a,) = self.hold([a], e.r, lambda: self.gen_operand(e.r))
            self.cmp(a[0], b[0])
            self.release(a)
            self.release(b)
        cc = (UNSIGNED_CC if unsigned else SIGNED_CC)[op]
        self.br(cc if when else INV[cc], label)

    # ---- statements -----------------------------------------------------------
    def stmt(self, s):
        getattr(self, 's_' + s.kind)(s)
        assert not self.used, 'register leak after %s at %s:%d (%s)' % (
            s.kind, s.tok.file, s.tok.line, sorted(self.used))

    def s_block(self, s):
        for x in s.stmts:
            self.stmt(x)

    def s_expr(self, s):
        self.gen_discard(s.e)

    def s_zero(self, s):
        v = s.sym
        n = v.ty.size
        off = 0
        while off < n:
            size = 4 if n - off >= 4 else (2 if n - off >= 2 else 1)
            self.store(size, 0, FP, v.offset + off)
            off += size

    def s_if(self, s):
        lelse = self.cg.label('else')
        self.gen_branch(s.c, lelse, False)
        self.stmt(s.a)
        if s.b is not None:
            lend = self.cg.label('endif')
            self.br(I.ALWAYS, lend)
            self.label(lelse)
            self.stmt(s.b)
            self.label(lend)
        else:
            self.label(lelse)

    def loop(self, body, c, inc, do_first):
        ltop = self.cg.label('top')
        lcond = self.cg.label('cond')
        lcont = self.cg.label('cont')
        lend = self.cg.label('brk')
        if not do_first:
            self.br(I.ALWAYS, lcond)
        self.label(ltop)
        self.loops.append((lend, lcont))
        self.stmt(body)
        self.loops.pop()
        self.label(lcont)
        if inc is not None:
            self.gen_discard(inc)
        self.label(lcond)
        if c is None:
            self.br(I.ALWAYS, ltop)
        else:
            self.gen_branch(c, ltop, True)
        self.label(lend)

    def s_while(self, s):
        self.loop(s.body, s.c, None, False)

    def s_do(self, s):
        self.loop(s.body, s.c, None, True)

    def s_for(self, s):
        if s.init is not None:
            self.stmt(s.init)
        self.loop(s.body, s.c, s.inc, False)

    def s_return(self, s):
        if s.e is not None:
            if s.e.ty.kind == 'void':
                self.gen_discard(s.e)
            else:
                v = self.gen_operand(s.e)
                self.mov(1, v[0])
                self.release(v)
        self.br(I.ALWAYS, self.ret_label)

    def s_break(self, s):
        for brk, cont in reversed(self.loops):
            self.br(I.ALWAYS, brk)
            return
        raise CompileError('break outside loop', s.tok)

    def s_continue(self, s):
        for brk, cont in reversed(self.loops):
            if cont is not None:
                self.br(I.ALWAYS, cont)
                return
        raise CompileError('continue outside loop', s.tok)

    def s_switch(self, s):
        lend = self.cg.label('swend')
        v = self.gen_operand(s.e)
        labels = {}
        for val, lid in s.cases:
            lbl = self.cg.label('case')
            labels[lid] = lbl
            self.ldc(SCR, val)
            self.cmp(v[0], SCR)
            self.br(I.EQ, lbl)
        self.release(v)
        if s.default is not None:
            labels[s.default] = self.cg.label('default')
            self.br(I.ALWAYS, labels[s.default])
        else:
            self.br(I.ALWAYS, lend)
        self.case_labels = getattr(self, 'case_labels', {})
        self.case_labels.update(labels)
        self.loops.append((lend, None))
        self.stmt(s.body)
        self.loops.pop()
        self.label(lend)

    def s_case(self, s):
        self.label(self.case_labels[s.lbl])
        self.stmt(s.s)

    def s_label(self, s):
        self.label(self.user_label(s.name))
        self.stmt(s.s)

    def s_goto(self, s):
        self.br(I.ALWAYS, self.user_label(s.name))

    def user_label(self, name):
        if name not in self.user_labels:
            self.user_labels[name] = self.cg.label('L_' + name)
        return self.user_labels[name]

    # ---- function -------------------------------------------------------------
    def run(self):
        f = self.f
        cands = [v for v in f.locals
                 if not v.addr_taken and v.ty.kind in ('int', 'ptr') and v.ty.size == 4]
        cands = [v for v in cands if v.uses > 0]
        cands.sort(key=lambda v: -v.uses)
        rvars = []
        for v, r in zip(cands, RVARS):
            v.reg = r
            rvars.append(r)
        off = 0
        for v in f.locals:
            if v.reg is not None or v.param_index is not None:
                continue
            a = v.ty.align
            off = (off + a - 1) // a * a
            v.offset = off
            off += v.ty.size
        frame = (off + 3) // 4 * 4
        nsaved = len(rvars)
        # 2 bytes of padding keep the arguments 4-aligned from FP, past the
        # 2-byte return address, so they can use the load's offset field
        total = frame + 4 * nsaved + 4 + 2
        argbase = total + 2
        for v in f.params:
            if v.reg is None:
                v.offset = argbase + 4 * v.param_index
        body_items = self.items
        self.items = []
        self.stmt(f.body)
        body = self.items
        self.items = []
        # prologue
        self.label(f.label)
        self.addi(SP, SP, -total)
        for i, r in enumerate(rvars):
            self.store(4, r, SP, frame + 4 * i)
        self.store(4, FP, SP, frame + 4 * nsaved)
        self.mov(FP, SP)
        for v in f.params:
            if v.reg is not None:
                self.load(T_INT, v.reg, FP, argbase + 4 * v.param_index)
        self.items.extend(body)
        # epilogue
        self.label(self.ret_label)
        self.mov(SP, FP)
        for i, r in enumerate(rvars):
            self.load(T_INT, r, SP, frame + 4 * i)
        self.load(T_INT, FP, SP, frame + 4 * nsaved)
        self.addi(SP, SP, total)
        self.emit('ins', I.enci(I.CALL, 1, 0))
        del body_items
        return self.items


class _Bin:
    """Synthetic binary node used for compound assignment."""

    def __init__(self, op, cty, r, tok):
        self.kind = 'bin'
        self.op = op
        self.ty = cty
        self.cty = cty
        self.r = r
        self.l = None
        self.tok = tok
        self.narrow = False


class _Big:
    """Placeholder whose need() forces hold() to spill."""
    kind = 'big'
    _need = 99


class _Reg:
    def __init__(self, reg, ty, owned=False):
        self.kind = 'reg'
        self.reg = reg
        self.ty = ty
        self.owned = owned
        self.tok = None


class CodeGen:
    def __init__(self):
        self.n = 0

    def label(self, hint):
        self.n += 1
        return '.%s%d' % (hint, self.n)

    def func(self, f):
        fg = FuncGen(self, f)
        items = fg.run()
        return items, fg.refs
