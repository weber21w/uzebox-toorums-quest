"""C-subset front end for vmcc: types, parser and type checking.

Data model of the target:
  char 1 (signed), short 2, int/long 4, pointers 4. No floating point,
  no long long, no struct by value in calls/returns, no varargs.
"""
from lex import CompileError, Tok


# ---------------------------------------------------------------- types --
class Type:
    def __init__(self, kind, size=0, align=1, signed=True, base=None, length=None):
        self.kind = kind        # void int ptr array struct func
        self.size = size
        self.align = align
        self.signed = signed
        self.base = base
        self.length = length
        # struct/union
        self.members = None
        self.is_union = False
        self.tag = None
        self.complete = True
        # func
        self.ret = None
        self.params = None      # list of Type, or None for "()"
        self.name = None        # for typedef display

    def __repr__(self):
        return type_str(self)


def type_str(t):
    if t.kind == 'int':
        n = {1: 'char', 2: 'short', 4: 'int'}[t.size]
        return n if t.signed else 'unsigned ' + n
    if t.kind == 'ptr':
        return type_str(t.base) + '*'
    if t.kind == 'array':
        return '%s[%s]' % (type_str(t.base), '' if t.length is None else t.length)
    if t.kind == 'struct':
        return ('union ' if t.is_union else 'struct ') + (t.tag or '<anon>')
    if t.kind == 'func':
        return '%s(%s)' % (type_str(t.ret), ', '.join(type_str(p) for p in (t.params or [])))
    return t.kind


T_VOID = Type('void', 1, 1)
T_CHAR = Type('int', 1, 1, True)
T_UCHAR = Type('int', 1, 1, False)
T_SHORT = Type('int', 2, 2, True)
T_USHORT = Type('int', 2, 2, False)
T_INT = Type('int', 4, 4, True)
T_UINT = Type('int', 4, 4, False)


def ptr_to(t):
    return Type('ptr', 4, 4, False, base=t)


def array_of(t, n):
    a = Type('array', 0 if n is None else t.size * n, t.align, base=t, length=n)
    return a


def func_type(ret, params):
    f = Type('func', 1, 1)
    f.ret = ret
    f.params = params
    return f


def is_int(t):
    return t.kind == 'int'


def is_ptr(t):
    return t.kind in ('ptr', 'array')


def is_scalar(t):
    return t.kind in ('int', 'ptr')


def same_type(a, b):
    if a is b:
        return True
    if a.kind != b.kind:
        return False
    if a.kind == 'int':
        return a.size == b.size and a.signed == b.signed
    if a.kind in ('ptr', 'array'):
        return same_type(a.base, b.base)
    if a.kind == 'func':
        return same_type(a.ret, b.ret)
    if a.kind == 'struct':
        # the same struct declared in each file (through a shared header)
        if a.tag != b.tag or a.is_union != b.is_union:
            return False
        if not (a.complete and b.complete):
            return True
        return a.size == b.size and len(a.members) == len(b.members) and all(
            m.name == n.name and m.offset == n.offset and same_type(m.ty, n.ty)
            for m, n in zip(a.members, b.members))
    return a.kind == 'void'


def wrap(v, t):
    """Normalize python int v to the range of integer/pointer type t."""
    if t.kind == 'ptr':
        return v & 0xFFFFFFFF
    bits = t.size * 8
    v &= (1 << bits) - 1
    if t.signed and v >> (bits - 1):
        v -= 1 << bits
    return v


# ---------------------------------------------------------------- symbols --
class Member:
    def __init__(self, name, ty, offset):
        self.name = name
        self.ty = ty
        self.offset = offset


class GVar:
    def __init__(self, name, ty, label, is_static=False):
        self.name = name
        self.ty = ty
        self.label = label
        self.is_static = is_static
        self.defined = False
        self.init = None        # (bytes, relocs[(offset, label, addend)])
        self.tok = None


class LVar:
    def __init__(self, name, ty):
        self.name = name
        self.ty = ty
        self.offset = None
        self.reg = None
        self.addr_taken = False
        self.uses = 0
        self.param_index = None


class Func:
    def __init__(self, name, ty, label, is_static=False):
        self.name = name
        self.ty = ty
        self.label = label
        self.is_static = is_static
        self.body = None
        self.params = []
        self.locals = []
        self.tok = None


class EnumConst:
    def __init__(self, val):
        self.val = val


class Typedef:
    def __init__(self, ty):
        self.ty = ty


class Node:
    def __init__(self, kind, tok, ty=None, **kw):
        self.kind = kind
        self.tok = tok
        self.ty = ty
        self.__dict__.update(kw)

    def __repr__(self):
        return 'Node(%s)' % self.kind


INTRINSICS = {
    '__yield': (T_VOID, 0),
    '__halt': (T_VOID, 0),
    '__mulq': (T_INT, 2),
    '__divq': (T_INT, 2),
    '__fb_draw': (T_INT, 2),
    '__apu_write': (T_INT, 2),
}


# ---------------------------------------------------------------- parser --
class Program:
    """Shared across translation units: global symbols by link name."""

    def __init__(self):
        self.globals = {}       # label -> GVar
        self.funcs = {}         # label -> Func
        self.order = []         # (kind, sym) in definition order
        self.str_count = 0


class Parser:
    def __init__(self, toks, prog, tu_index, weak=False):
        self.weak = weak
        self.toks = toks
        self.pos = 0
        self.prog = prog
        self.tu = tu_index
        self.scopes = [{}]
        self.tags = [{}]
        self.func = None
        self.strings = {}
        self.switch = None
        self.loop_depth = 0
        self.label_count = 0
        eof_line = toks[-1].line if toks else 0
        eof_file = toks[-1].file if toks else '<input>'
        self.toks.append(Tok('eof', None, eof_file, eof_line))

    # ---- token helpers --------------------------------------------------
    def peek(self, k=0):
        return self.toks[min(self.pos + k, len(self.toks) - 1)]

    def is_op(self, v, k=0):
        t = self.peek(k)
        return t.kind == 'op' and t.val == v

    def is_kw(self, v, k=0):
        t = self.peek(k)
        return t.kind == 'id' and t.val == v

    def next(self):
        t = self.toks[self.pos]
        if t.kind != 'eof':
            self.pos += 1
        return t

    def accept(self, v):
        t = self.peek()
        if t.kind in ('op', 'id') and t.val == v:
            self.pos += 1
            return True
        return False

    def expect(self, v):
        t = self.peek()
        if t.kind in ('op', 'id') and t.val == v:
            self.pos += 1
            return t
        raise CompileError('expected %r, got %r' % (v, t.val if t.kind != 'eof' else 'end of file'), t)

    def ident(self):
        t = self.next()
        if t.kind != 'id':
            raise CompileError('expected identifier', t)
        return t

    def err(self, msg, tok=None):
        return CompileError(msg, tok or self.peek())

    # ---- scopes -------------------------------------------------------
    def push(self):
        self.scopes.append({})
        self.tags.append({})

    def pop(self):
        self.scopes.pop()
        self.tags.pop()

    def lookup(self, name):
        for s in reversed(self.scopes):
            if name in s:
                return s[name]
        return None

    def lookup_tag(self, name):
        for s in reversed(self.tags):
            if name in s:
                return s[name]
        return None

    def declare(self, name, sym, tok):
        cur = self.scopes[-1]
        old = cur.get(name)
        if old is not None and len(self.scopes) > 1 and not isinstance(sym, (GVar, Func)):
            raise CompileError('redefinition of %r' % name, tok)
        cur[name] = sym

    # ---- declarations ---------------------------------------------------
    TYPE_WORDS = {'void', 'char', 'short', 'int', 'long', 'signed', 'unsigned',
                  'struct', 'union', 'enum', '_Bool', 'float', 'double'}
    QUALS = {'const', 'volatile', 'restrict', '__restrict', 'inline', '__inline',
             'register', 'auto'}
    STORAGE = {'typedef', 'extern', 'static'}

    def is_typename(self, k=0):
        t = self.peek(k)
        if t.kind != 'id':
            return False
        if t.val in self.TYPE_WORDS or t.val in self.QUALS or t.val in self.STORAGE:
            return True
        return isinstance(self.lookup(t.val), Typedef)

    def declspec(self, allow_storage=True):
        storage = None
        counts = {}
        ty = None
        start = self.peek()
        while self.is_typename():
            t = self.next()
            v = t.val
            if v in self.STORAGE:
                if not allow_storage:
                    raise CompileError('storage class not allowed here', t)
                if storage:
                    raise CompileError('more than one storage class', t)
                storage = v
                continue
            if v in self.QUALS:
                continue
            if v in ('float', 'double'):
                raise CompileError('floating point is not supported; use Q16.16 (vmcc.h)', t)
            if v in ('struct', 'union'):
                if ty is not None or counts:
                    raise CompileError('bad type', t)
                ty = self.struct_spec(v == 'union')
                continue
            if v == 'enum':
                if ty is not None or counts:
                    raise CompileError('bad type', t)
                ty = self.enum_spec()
                continue
            sym = self.lookup(v)
            if isinstance(sym, Typedef):
                if ty is not None or counts:
                    # typedef name used as a declarator name, e.g. "int T;" shadowing
                    self.pos -= 1
                    break
                ty = sym.ty
                continue
            counts[v] = counts.get(v, 0) + 1
        if ty is not None:
            if counts:
                raise CompileError('bad type combination', start)
            return ty, storage
        if not counts:
            raise CompileError('expected a type', start)
        if counts.get('long', 0) > 1:
            raise CompileError('long long is not supported', start)
        if '_Bool' in counts:
            return T_UCHAR, storage
        unsigned = 'unsigned' in counts
        if 'void' in counts:
            return T_VOID, storage
        if 'char' in counts:
            return (T_UCHAR if unsigned else T_CHAR), storage
        if 'short' in counts:
            return (T_USHORT if unsigned else T_SHORT), storage
        return (T_UINT if unsigned else T_INT), storage

    def struct_spec(self, is_union):
        tag = None
        tok = self.peek()
        if self.peek().kind == 'id':
            tag = self.next().val
        if tag and not self.is_op('{'):
            t = self.lookup_tag(tag)
            if t is not None:
                return t
            t = Type('struct')
            t.is_union = is_union
            t.tag = tag
            t.complete = False
            self.tags[-1][tag] = t
            return t
        self.expect('{')
        if tag:
            t = self.tags[-1].get(tag)
            if t is None or t.complete:
                if t is not None and t.complete:
                    raise CompileError('redefinition of struct %s' % tag, tok)
                t = Type('struct')
                t.tag = tag
                self.tags[-1][tag] = t
        else:
            t = Type('struct')
        t.is_union = is_union
        members = []
        off = 0
        align = 1
        size = 0
        while not self.accept('}'):
            base, _ = self.declspec(allow_storage=False)
            if self.accept(';'):
                # anonymous struct/union member
                if base.kind == 'struct' and base.complete:
                    a = base.align
                    if not is_union:
                        off = (off + a - 1) // a * a
                    for m in base.members:
                        members.append(Member(m.name, m.ty, (0 if is_union else off) + m.offset))
                    align = max(align, a)
                    if is_union:
                        size = max(size, base.size)
                    else:
                        off += base.size
                    continue
                raise self.err('declaration declares nothing')
            while True:
                mty, name, ntok = self.declarator(base)
                if self.accept(':'):
                    raise CompileError('bit-fields are not supported', ntok)
                if mty.kind == 'func':
                    raise CompileError('function as struct member', ntok)
                if mty.kind == 'array' and mty.length is None:
                    raise CompileError('flexible array members are not supported', ntok)
                if mty.kind == 'struct' and not mty.complete:
                    raise CompileError('incomplete struct member', ntok)
                a = mty.align
                align = max(align, a)
                if is_union:
                    members.append(Member(name, mty, 0))
                    size = max(size, mty.size)
                else:
                    off = (off + a - 1) // a * a
                    members.append(Member(name, mty, off))
                    off += mty.size
                if not self.accept(','):
                    break
            self.expect(';')
        if not is_union:
            size = off
        t.size = (size + align - 1) // align * align
        t.align = align
        t.members = members
        t.complete = True
        return t

    def enum_spec(self):
        tag = None
        if self.peek().kind == 'id':
            tag = self.next().val
        if tag and not self.is_op('{'):
            return T_INT
        self.expect('{')
        val = 0
        while not self.accept('}'):
            t = self.ident()
            if self.accept('='):
                val = self.const_expr()
            self.declare(t.val, EnumConst(wrap(val, T_INT)), t)
            val += 1
            if not self.accept(','):
                self.expect('}')
                break
        return T_INT

    def pointers(self, ty):
        while self.accept('*'):
            while self.peek().kind == 'id' and self.peek().val in self.QUALS:
                self.next()
            ty = ptr_to(ty)
        return ty

    def declarator(self, ty, abstract=False):
        """Returns (type, name or None, name token)."""
        ty = self.pointers(ty)
        if self.is_op('(') and self._nested_decl():
            self.next()
            start = self.pos
            # skip the nested declarator to find what follows it
            depth = 1
            while depth:
                t = self.next()
                if t.kind == 'eof':
                    raise self.err('unbalanced parentheses in declarator')
                if t.kind == 'op' and t.val == '(':
                    depth += 1
                elif t.kind == 'op' and t.val == ')':
                    depth -= 1
            ty = self.type_suffix(ty)
            end = self.pos
            self.pos = start
            ty, name, ntok = self.declarator(ty, abstract)
            self.expect(')')
            self.pos = end
            return ty, name, ntok
        ntok = self.peek()
        name = None
        if ntok.kind == 'id' and not (abstract and self.is_typename()):
            name = self.next().val
        elif not abstract:
            raise self.err('expected a name')
        ty = self.type_suffix(ty)
        return ty, name, ntok

    def _nested_decl(self):
        t = self.peek(1)
        if t.kind == 'op' and t.val in ('*', '('):
            return True
        if t.kind == 'id' and not self.is_typename(1):
            return True
        return False

    def type_suffix(self, ty):
        if self.accept('('):
            params = self.param_list()
            if ty.kind in ('func', 'array'):
                raise self.err('function cannot return %s' % ty.kind)
            return func_type(ty, params)
        if self.accept('['):
            n = None
            if not self.is_op(']'):
                n = self.const_expr()
                if n < 0:
                    raise self.err('negative array size')
            self.expect(']')
            ty = self.type_suffix(ty)
            if ty.kind == 'func':
                raise self.err('array of functions')
            if ty.kind == 'struct' and not ty.complete:
                raise self.err('array of incomplete struct')
            return array_of(ty, n)
        return ty

    def param_list(self):
        if self.accept(')'):
            return None
        if self.is_kw('void') and self.is_op(')', 1):
            self.next()
            self.next()
            return []
        params = []
        names = []
        while True:
            if self.is_op('...'):
                raise self.err('variadic functions are not supported')
            base, _ = self.declspec(allow_storage=False)
            pty, name, ntok = self.declarator(base, abstract=True)
            if pty.kind == 'array':
                pty = ptr_to(pty.base)
            elif pty.kind == 'func':
                pty = ptr_to(pty)
            if pty.kind == 'struct':
                raise CompileError('struct parameters by value are not supported; pass a pointer', ntok)
            params.append(pty)
            names.append((name, ntok))
            if not self.accept(','):
                break
        self.expect(')')
        self.last_param_names = names
        return params

    # ---- top level --------------------------------------------------------
    def parse(self):
        while self.peek().kind != 'eof':
            if self.accept(';'):
                continue
            self.external()

    def mangle(self, name, is_static):
        return '%s.%d' % (name, self.tu) if is_static else name

    def external(self):
        base, storage = self.declspec()
        if self.accept(';'):
            return
        first = True
        while True:
            self.last_param_names = None
            ty, name, ntok = self.declarator(base)
            pnames = self.last_param_names if ty.kind == 'func' else None
            if storage == 'typedef':
                self.declare(name, Typedef(ty), ntok)
            elif ty.kind == 'func':
                f = self.declare_func(name, ty, storage, ntok)
                if first and self.is_op('{'):
                    self.func_body(f, ty, pnames or [], ntok)
                    return
            else:
                self.global_var(name, ty, storage, ntok)
            first = False
            if not self.accept(','):
                break
        self.expect(';')

    def declare_func(self, name, ty, storage, tok):
        old = self.lookup(name)
        if isinstance(old, Func):
            if not same_type(old.ty.ret, ty.ret):
                raise CompileError('conflicting types for %r' % name, tok)
            if old.ty.params is None and ty.params is not None:
                old.ty = ty
            self.scopes[0][name] = old
            return old
        label = self.mangle(name, storage == 'static')
        f = self.prog.funcs.get(label)
        if f is None:
            f = Func(name, ty, label, storage == 'static')
            f.tok = tok
            self.prog.funcs[label] = f
        elif not same_type(f.ty.ret, ty.ret):
            raise CompileError('conflicting types for %r' % name, tok)
        self.scopes[0][name] = f
        return f

    def global_var(self, name, ty, storage, tok, local_static=False):
        is_static = storage == 'static'
        if local_static:
            label = '%s.%s.%d' % (self.func.name, name, self.new_id())
        else:
            label = self.mangle(name, is_static)
        g = self.prog.globals.get(label)
        if g is None:
            g = GVar(name, ty, label, is_static)
            g.tok = tok
            self.prog.globals[label] = g
        else:
            if g.ty.kind == 'array' and ty.kind == 'array' and g.ty.length is None:
                g.ty = ty
            elif not same_type(g.ty, ty):
                raise CompileError('conflicting types for %r' % name, tok)
        if local_static:
            self.declare(name, g, tok)
        else:
            self.scopes[0][name] = g
        if self.accept('='):
            if g.defined and g.init is not None:
                raise CompileError('redefinition of %r' % name, tok)
            init = self.initializer(g.ty)
            if g.ty.kind == 'array' and g.ty.length is None:
                g.ty = array_of(g.ty.base, init.count)
            g.init = self.static_init(g.ty, init)
            g.defined = True
        elif storage != 'extern':
            g.defined = True
        if g.defined and g.ty.kind == 'array' and g.ty.length is None:
            raise CompileError('array %r has no size' % name, tok)
        if g.defined and g.ty.kind == 'struct' and not g.ty.complete:
            raise CompileError('variable %r has incomplete type' % name, tok)
        if g.ty.kind == 'void':
            raise CompileError('variable %r declared void' % name, tok)
        return g

    def new_id(self):
        self.label_count += 1
        return self.label_count

    # ---- initializers ----------------------------------------------------
    class Init:
        def __init__(self):
            self.expr = None      # scalar expression
            self.items = None     # list of (designator, Init)
            self.count = 0        # number of array elements given
            self.string = None    # string literal token for char arrays

    def initializer(self, ty):
        """Parse an initializer for type ty into an Init tree."""
        init = Parser.Init()
        if ty.kind == 'array' and ty.base.kind == 'int' and ty.base.size == 1:
            # char array from string literal, optionally in braces
            if self.peek().kind == 'str' or (self.is_op('{') and self.peek(1).kind == 'str'
                                              and self.is_op('}', 2)):
                braced = self.accept('{')
                s = self.string_literal_text()
                if braced:
                    self.expect('}')
                init.string = s
                n = len(s) + 1
                if ty.length is not None and n - 1 > ty.length:
                    raise self.err('string too long for array')
                init.count = n if ty.length is None else ty.length
                return init
        if ty.kind in ('array', 'struct'):
            if not self.is_op('{'):
                if ty.kind == 'struct':
                    e = self.assign()
                    if e.ty.kind == 'struct':
                        init.expr = e
                        return init
                    raise CompileError('expected { for struct initializer', e.tok)
                raise self.err('expected { for array initializer')
            self.next()
            init.items = []
            idx = 0
            maxidx = 0
            while not self.accept('}'):
                desig = None
                if self.accept('['):
                    if ty.kind != 'array':
                        raise self.err('array designator in struct initializer')
                    idx = self.const_expr()
                    self.expect(']')
                    self.expect('=')
                elif self.is_op('.') and self.peek(1).kind == 'id':
                    if ty.kind != 'struct':
                        raise self.err('field designator in array initializer')
                    self.next()
                    fname = self.ident()
                    for k, m in enumerate(ty.members):
                        if m.name == fname.val:
                            idx = k
                            break
                    else:
                        raise CompileError('no field %r' % fname.val, fname)
                    self.expect('=')
                if ty.kind == 'array':
                    if ty.length is not None and idx >= ty.length:
                        raise self.err('too many initializers')
                    sub = self.initializer(ty.base)
                else:
                    if idx >= len(ty.members):
                        raise self.err('too many initializers')
                    sub = self.initializer(ty.members[idx].ty)
                init.items.append((idx, sub))
                idx += 1
                maxidx = max(maxidx, idx)
                if ty.kind == 'struct' and ty.is_union:
                    pass
                if not self.accept(','):
                    self.expect('}')
                    break
            init.count = maxidx if ty.length is None or ty.kind != 'array' else ty.length
            return init
        # scalar (optional braces)
        if self.accept('{'):
            init.expr = self.assign()
            self.accept(',')
            self.expect('}')
        else:
            init.expr = self.assign()
        return init

    def string_literal_text(self):
        t = self.next()
        if t.kind != 'str':
            raise CompileError('expected string literal', t)
        s = t.val
        while self.peek().kind == 'str':
            s += self.next().val
        return s

    def static_init(self, ty, init):
        buf = bytearray(ty.size)
        relocs = []
        self._fill(buf, relocs, 0, ty, init)
        return (bytes(buf), relocs)

    def _fill(self, buf, relocs, off, ty, init):
        if init.string is not None:
            data = init.string.encode('latin-1') + b'\0'
            n = ty.length if ty.length is not None else len(data)
            buf[off:off + min(n, len(data))] = data[:n]
            return
        if init.items is not None:
            if ty.kind == 'array':
                for idx, sub in init.items:
                    self._fill(buf, relocs, off + idx * ty.base.size, ty.base, sub)
            else:
                for idx, sub in init.items:
                    m = ty.members[idx]
                    self._fill(buf, relocs, off + m.offset, m.ty, sub)
            return
        e = init.expr
        if ty.kind == 'struct':
            raise CompileError('struct initializer from expression is not constant', e.tok)
        e = self.convert(e, ty, e.tok)
        label, val = self.reloc_eval(e)
        if label is not None:
            if ty.size != 4:
                raise CompileError('address does not fit in %s' % type_str(ty), e.tok)
            relocs.append((off, label, val))
            val = 0
        else:
            val = wrap(val, ty)
        buf[off:off + ty.size] = (val & ((1 << (8 * ty.size)) - 1)).to_bytes(ty.size, 'little')

    def reloc_eval(self, e):
        """Evaluate a constant initializer: returns (label or None, int)."""
        k = e.kind
        if k == 'num':
            return None, e.val
        if k == 'cast':
            l, v = self.reloc_eval(e.a)
            return l, (v if l is not None else wrap(v, e.ty))
        if k == 'addr':
            return self.addr_eval(e.a)
        if k == 'bin' and e.op in ('+', '-'):
            l1, v1 = self.reloc_eval(e.l)
            l2, v2 = self.reloc_eval(e.r)
            if l2 is not None:
                if e.op == '+' and l1 is None:
                    return l2, v1 + v2
                raise CompileError('initializer is not a constant', e.tok)
            return l1, (v1 + v2 if e.op == '+' else v1 - v2)
        try:
            return None, self.eval_const(e)
        except CompileError:
            raise CompileError('initializer is not a constant', e.tok)

    def addr_eval(self, e):
        if e.kind == 'var':
            if isinstance(e.sym, (GVar, Func)):
                return e.sym.label, 0
            raise CompileError('address of a local is not a constant', e.tok)
        if e.kind == 'str':
            return e.sym.label, 0
        if e.kind == 'member':
            l, v = self.addr_eval(e.a)
            return l, v + e.mem.offset
        if e.kind == 'deref':
            return self.reloc_eval(e.a)
        raise CompileError('initializer is not a constant', e.tok)

    # ---- functions --------------------------------------------------------
    def func_body(self, f, ty, pnames, tok):
        if f.body is not None:
            if self.weak:
                # runtime fallback that the program already defines: skip it
                depth = 0
                while True:
                    t = self.next()
                    if t.kind == 'op' and t.val == '{':
                        depth += 1
                    elif t.kind == 'op' and t.val == '}':
                        depth -= 1
                        if depth == 0:
                            return
            raise CompileError('redefinition of %r' % f.name, tok)
        if ty.params is None:
            ty.params = []
        f.ty = ty
        self.func = f
        f.locals = []
        f.params = []
        f.labels = {}
        f.gotos = []
        self.push()
        for k, pty in enumerate(ty.params):
            name, ntok = pnames[k] if k < len(pnames) else (None, tok)
            if name is None:
                raise CompileError('parameter %d has no name' % (k + 1), ntok)
            v = LVar(name, pty)
            v.param_index = k
            f.params.append(v)
            f.locals.append(v)
            self.declare(name, v, ntok)
        f.body = self.compound()
        self.pop()
        for name, gtok in f.gotos:
            if name not in f.labels:
                raise CompileError('label %r is not defined' % name, gtok)
        self.func = None
        self.prog.order.append(('func', f))

    # ---- statements -----------------------------------------------------
    def compound(self):
        tok = self.expect('{')
        self.push()
        stmts = []
        while not self.accept('}'):
            if self.is_typename() and not self.is_op(':', 1):
                stmts.extend(self.local_decl())
            else:
                stmts.append(self.stmt())
        self.pop()
        return Node('block', tok, stmts=stmts)

    def local_decl(self):
        base, storage = self.declspec()
        out = []
        if self.accept(';'):
            return out
        while True:
            ty, name, ntok = self.declarator(base)
            if storage == 'typedef':
                self.declare(name, Typedef(ty), ntok)
            elif ty.kind == 'func':
                self.declare_func(name, ty, 'extern', ntok)
                self.scopes[-1][name] = self.scopes[0][name]
            elif storage == 'static':
                self.global_var(name, ty, 'static', ntok, local_static=True)
            elif storage == 'extern':
                g = self.global_var(name, ty, 'extern', ntok)
                self.scopes[-1][name] = g
            else:
                v = LVar(name, ty)
                if ty.kind == 'void':
                    raise CompileError('variable %r declared void' % name, ntok)
                if self.accept('='):
                    init = self.initializer(ty)
                    if ty.kind == 'array' and ty.length is None:
                        ty = array_of(ty.base, init.count)
                        v.ty = ty
                    self.declare(name, v, ntok)
                    self.func.locals.append(v)
                    out.extend(self.local_init(v, ntok, init))
                else:
                    if ty.kind == 'array' and ty.length is None:
                        raise CompileError('array %r has no size' % name, ntok)
                    if ty.kind == 'struct' and not ty.complete:
                        raise CompileError('variable %r has incomplete type' % name, ntok)
                    self.declare(name, v, ntok)
                    self.func.locals.append(v)
            if not self.accept(','):
                break
        self.expect(';')
        return out

    def local_init(self, v, tok, init):
        var = Node('var', tok, v.ty, sym=v)
        v.uses += 1
        stmts = []
        if v.ty.kind in ('array', 'struct') and init.expr is None:
            v.addr_taken = True
            stmts.append(Node('zero', tok, sym=v))
            self._local_fill(stmts, var, v.ty, init, tok)
        else:
            stmts.append(Node('expr', tok, e=self.new_assign(var, init.expr, tok)))
        return stmts

    def _local_fill(self, stmts, lv, ty, init, tok):
        if init.string is not None:
            data = init.string.encode('latin-1') + b'\0'
            n = ty.length
            for k, c in enumerate(data[:n]):
                if c:
                    el = self.new_deref(self.new_add(lv, self.num(k, tok), tok), tok)
                    stmts.append(Node('expr', tok, e=self.new_assign(el, self.num(c, tok), tok)))
            return
        if init.items is not None:
            for idx, sub in init.items:
                if ty.kind == 'array':
                    el = self.new_deref(self.new_add(lv, self.num(idx, tok), tok), tok)
                    self._local_fill(stmts, el, ty.base, sub, tok)
                else:
                    m = ty.members[idx]
                    el = Node('member', tok, m.ty, a=lv, mem=m)
                    self._local_fill(stmts, el, m.ty, sub, tok)
            return
        stmts.append(Node('expr', tok, e=self.new_assign(lv, init.expr, tok)))

    def stmt(self):
        t = self.peek()
        if t.kind == 'id' and self.is_op(':', 1) and t.val not in ('default',) and not self.is_kw('case'):
            self.next()
            self.next()
            if t.val in self.func.labels:
                raise CompileError('duplicate label %r' % t.val, t)
            self.func.labels[t.val] = True
            if self.is_op('}'):
                return Node('label', t, name=t.val, s=Node('block', t, stmts=[]))
            return Node('label', t, name=t.val, s=self.stmt())
        if self.is_op('{'):
            return self.compound()
        if self.accept(';'):
            return Node('block', t, stmts=[])
        if t.kind == 'id':
            v = t.val
            if v == 'if':
                self.next()
                self.expect('(')
                c = self.cond_expr()
                self.expect(')')
                a = self.stmt()
                b = self.stmt() if self.accept('else') else None
                return Node('if', t, c=c, a=a, b=b)
            if v == 'while':
                self.next()
                self.expect('(')
                c = self.cond_expr()
                self.expect(')')
                self.loop_depth += 1
                body = self.stmt()
                self.loop_depth -= 1
                return Node('while', t, c=c, body=body)
            if v == 'do':
                self.next()
                self.loop_depth += 1
                body = self.stmt()
                self.loop_depth -= 1
                self.expect('while')
                self.expect('(')
                c = self.cond_expr()
                self.expect(')')
                self.expect(';')
                return Node('do', t, c=c, body=body)
            if v == 'for':
                self.next()
                self.expect('(')
                self.push()
                init = None
                if self.is_typename():
                    init = Node('block', t, stmts=self.local_decl())
                elif not self.accept(';'):
                    init = Node('expr', t, e=self.expr())
                    self.expect(';')
                c = None if self.is_op(';') else self.cond_expr()
                self.expect(';')
                inc = None if self.is_op(')') else self.expr()
                self.expect(')')
                self.loop_depth += 1
                body = self.stmt()
                self.loop_depth -= 1
                self.pop()
                return Node('for', t, init=init, c=c, inc=inc, body=body)
            if v == 'return':
                self.next()
                e = None
                rty = self.func.ty.ret
                if not self.is_op(';'):
                    e = self.expr()
                    if rty.kind == 'void':
                        if e.ty.kind != 'void':
                            raise CompileError('void function returns a value', t)
                    else:
                        if rty.kind == 'struct':
                            raise CompileError('returning a struct by value is not supported', t)
                        e = self.convert(e, rty, t)
                elif rty.kind != 'void':
                    raise CompileError('non-void function must return a value', t)
                self.expect(';')
                return Node('return', t, e=e)
            if v == 'break':
                self.next()
                self.expect(';')
                if not self.loop_depth and not self.switch:
                    raise CompileError('break outside loop or switch', t)
                return Node('break', t)
            if v == 'continue':
                self.next()
                self.expect(';')
                if not self.loop_depth:
                    raise CompileError('continue outside loop', t)
                return Node('continue', t)
            if v == 'goto':
                self.next()
                name = self.ident()
                self.expect(';')
                self.func.gotos.append((name.val, name))
                return Node('goto', t, name=name.val)
            if v == 'switch':
                self.next()
                self.expect('(')
                e = self.rval(self.expr())
                if not is_int(e.ty):
                    raise CompileError('switch on non-integer', t)
                e = self.convert(e, T_UINT if (e.ty.size == 4 and not e.ty.signed) else T_INT, t)
                self.expect(')')
                sw = Node('switch', t, e=e, cases=[], default=None)
                old = self.switch
                self.switch = sw
                sw.body = self.stmt()
                self.switch = old
                return sw
            if v == 'case':
                self.next()
                if not self.switch:
                    raise CompileError('case outside switch', t)
                val = wrap(self.const_expr(), self.switch.e.ty)
                self.expect(':')
                if any(c[0] == val for c in self.switch.cases):
                    raise CompileError('duplicate case value %d' % val, t)
                lbl = self.new_id()
                self.switch.cases.append((val, lbl))
                s = Node('block', t, stmts=[]) if self.is_op('}') else self.stmt()
                return Node('case', t, lbl=lbl, s=s)
            if v == 'default':
                self.next()
                self.expect(':')
                if not self.switch:
                    raise CompileError('default outside switch', t)
                if self.switch.default is not None:
                    raise CompileError('duplicate default', t)
                lbl = self.new_id()
                self.switch.default = lbl
                s = Node('block', t, stmts=[]) if self.is_op('}') else self.stmt()
                return Node('case', t, lbl=lbl, s=s)
        e = self.expr()
        self.expect(';')
        return Node('expr', t, e=e)

    def cond_expr(self):
        e = self.rval(self.expr())
        if not is_scalar(e.ty):
            raise CompileError('condition must be a scalar', e.tok)
        return e

    # ---- expressions ----------------------------------------------------
    def num(self, v, tok, ty=T_INT):
        return Node('num', tok, ty, val=wrap(v, ty))

    def rval(self, e):
        if e.ty.kind == 'array':
            return Node('addr', e.tok, ptr_to(e.ty.base), a=e)
        if e.ty.kind == 'func':
            return Node('addr', e.tok, ptr_to(e.ty), a=e)
        return e

    def convert(self, e, ty, tok):
        """Implicit conversion for assignment/argument/return."""
        e = self.rval(e)
        if ty.kind == 'struct':
            if e.ty.kind != 'struct' or e.ty is not ty and not (e.ty.tag and e.ty.tag == ty.tag):
                raise CompileError('incompatible struct types', tok)
            return e
        if ty.kind == 'ptr':
            if e.ty.kind == 'ptr':
                return e if e.ty is ty else self._retype(e, ty)
            if is_int(e.ty):
                if e.kind == 'num' and e.val == 0:
                    return self.num(0, e.tok, ty)
                raise CompileError('integer assigned to pointer without a cast', tok)
            raise CompileError('incompatible types', tok)
        if is_int(ty):
            if e.ty.kind == 'ptr':
                raise CompileError('pointer assigned to integer without a cast', tok)
            if not is_int(e.ty):
                raise CompileError('incompatible types (%s to %s)' % (type_str(e.ty), type_str(ty)), tok)
            return self.cast(e, ty)
        raise CompileError('cannot convert to %s' % type_str(ty), tok)

    def _retype(self, e, ty):
        if e.kind == 'num':
            return self.num(e.val, e.tok, ty)
        return Node('cast', e.tok, ty, a=e)

    def cast(self, e, ty):
        e = self.rval(e)
        if ty.kind == 'void':
            return Node('cast', e.tok, T_VOID, a=e)
        if not is_scalar(ty):
            raise CompileError('cast to non-scalar type', e.tok)
        if not is_scalar(e.ty):
            raise CompileError('cast from non-scalar type', e.tok)
        if e.kind == 'num':
            return self.num(e.val, e.tok, ty)
        if same_type(e.ty, ty) and e.ty.kind == ty.kind:
            return e
        return Node('cast', e.tok, ty, a=e)

    def expr(self):
        e = self.assign()
        while self.is_op(','):
            t = self.next()
            r = self.assign()
            e = Node('comma', t, self.rval(r).ty, a=e, b=self.rval(r))
        return e

    ASSIGN_OPS = {'=', '+=', '-=', '*=', '/=', '%=', '&=', '|=', '^=', '<<=', '>>='}

    def assign(self):
        e = self.conditional()
        t = self.peek()
        if t.kind == 'op' and t.val in self.ASSIGN_OPS:
            self.next()
            r = self.assign()
            if t.val == '=':
                return self.new_assign(e, r, t)
            return self.new_opassign(t.val[:-1], e, r, t)
        return e

    def check_lvalue(self, e, tok):
        if e.kind not in ('var', 'deref', 'member') or e.ty.kind in ('array', 'func'):
            raise CompileError('expression is not assignable', tok)
        if e.kind == 'var' and not isinstance(e.sym, (LVar, GVar)):
            raise CompileError('expression is not assignable', tok)

    def new_assign(self, l, r, tok):
        self.check_lvalue(l, tok)
        r = self.convert(r, l.ty, tok)
        return Node('assign', tok, l.ty, l=l, r=r)

    def new_opassign(self, op, l, r, tok):
        self.check_lvalue(l, tok)
        r = self.rval(r)
        if l.ty.kind == 'ptr':
            if op not in ('+', '-') or not is_int(r.ty):
                raise CompileError('invalid pointer compound assignment', tok)
            r = self.scale(self.cast(r, T_INT), l.ty.base.size, tok)
            return Node('opassign', tok, l.ty, op=op, l=l, r=r, cty=T_INT)
        if not is_int(l.ty) or not is_int(r.ty):
            raise CompileError('invalid operands to %s=' % op, tok)
        if op in ('<<', '>>'):
            cty = self.promote(l.ty)
            r = self.cast(r, T_INT)
        else:
            cty = self.arith_type(l.ty, r.ty)
            r = self.cast(r, cty)
        return Node('opassign', tok, l.ty, op=op, l=l, r=r, cty=cty)

    def conditional(self):
        c = self.logor()
        if not self.is_op('?'):
            return c
        t = self.next()
        c = self.rval(c)
        a = self.rval(self.expr())
        self.expect(':')
        b = self.rval(self.conditional())
        if is_int(a.ty) and is_int(b.ty):
            ty = self.arith_type(a.ty, b.ty)
            a, b = self.cast(a, ty), self.cast(b, ty)
        elif a.ty.kind == 'ptr' and b.ty.kind == 'ptr':
            ty = a.ty
        elif a.ty.kind == 'ptr' and is_int(b.ty):
            ty = a.ty
            b = self.convert(b, ty, t)
        elif b.ty.kind == 'ptr' and is_int(a.ty):
            ty = b.ty
            a = self.convert(a, ty, t)
        elif a.ty.kind == 'void' and b.ty.kind == 'void':
            ty = T_VOID
        elif a.ty.kind == 'struct' and a.ty is b.ty:
            raise CompileError('struct-valued ?: is not supported', t)
        else:
            raise CompileError('incompatible types in ?:', t)
        if c.kind == 'num':
            return a if c.val else b
        return Node('cond', t, ty, c=c, a=a, b=b)

    def logor(self):
        e = self.logand()
        while self.is_op('||'):
            t = self.next()
            r = self.logand()
            e = self.new_logic('or', e, r, t)
        return e

    def logand(self):
        e = self.bitor()
        while self.is_op('&&'):
            t = self.next()
            r = self.bitor()
            e = self.new_logic('and', e, r, t)
        return e

    def new_logic(self, kind, l, r, tok):
        l, r = self.rval(l), self.rval(r)
        if not is_scalar(l.ty) or not is_scalar(r.ty):
            raise CompileError('operands of %s must be scalars' % ('&&' if kind == 'and' else '||'), tok)
        if l.kind == 'num' and r.kind == 'num':
            v = (bool(l.val) and bool(r.val)) if kind == 'and' else (bool(l.val) or bool(r.val))
            return self.num(int(v), tok)
        return Node(kind, tok, T_INT, l=l, r=r)

    def _binlevel(self, ops, sub):
        e = sub()
        while self.peek().kind == 'op' and self.peek().val in ops:
            t = self.next()
            r = sub()
            e = self.new_binary(t.val, e, r, t)
        return e

    def bitor(self):
        return self._binlevel(('|',), self.bitxor)

    def bitxor(self):
        return self._binlevel(('^',), self.bitand)

    def bitand(self):
        return self._binlevel(('&',), self.equality)

    def equality(self):
        return self._binlevel(('==', '!='), self.relational)

    def relational(self):
        return self._binlevel(('<', '>', '<=', '>='), self.shift)

    def shift(self):
        return self._binlevel(('<<', '>>'), self.additive)

    def additive(self):
        return self._binlevel(('+', '-'), self.multiplicative)

    def multiplicative(self):
        return self._binlevel(('*', '/', '%'), self.cast_expr)

    def promote(self, t):
        return T_UINT if (t.size == 4 and not t.signed) else T_INT

    def arith_type(self, a, b):
        a, b = self.promote(a), self.promote(b)
        return T_UINT if (not a.signed or not b.signed) else T_INT

    def scale(self, e, size, tok):
        if size == 1:
            return e
        return self.new_binary('*', e, self.num(size, tok), tok)

    def new_add(self, l, r, tok):
        return self.new_binary('+', l, r, tok)

    def new_deref(self, e, tok):
        e = self.rval(e)
        if e.ty.kind != 'ptr':
            raise CompileError('dereferencing a non-pointer', tok)
        if e.ty.base.kind == 'void':
            raise CompileError('dereferencing a void pointer', tok)
        if e.kind == 'addr' and e.a.ty.kind != 'array':
            return e.a
        return Node('deref', tok, e.ty.base, a=e)

    def new_binary(self, op, l, r, tok):
        l, r = self.rval(l), self.rval(r)
        lt, rt = l.ty, r.ty
        if op in ('+', '-'):
            if lt.kind == 'ptr' and is_int(rt):
                if lt.base.kind in ('void', 'func'):
                    raise CompileError('arithmetic on %s pointer' % lt.base.kind, tok)
                off = self.scale(self.cast(r, T_INT), lt.base.size, tok)
                return self.fold(Node('bin', tok, lt, op=op, l=l, r=off))
            if op == '+' and is_int(lt) and rt.kind == 'ptr':
                return self.new_binary('+', r, l, tok)
            if op == '-' and lt.kind == 'ptr' and rt.kind == 'ptr':
                if lt.base.size != rt.base.size:
                    raise CompileError('subtracting incompatible pointers', tok)
                d = Node('bin', tok, T_INT, op='-', l=self._retype(l, T_INT), r=self._retype(r, T_INT))
                if lt.base.size > 1:
                    d = self.new_binary('/', d, self.num(lt.base.size, tok), tok)
                return d
        if op in ('==', '!=', '<', '>', '<=', '>='):
            if lt.kind == 'ptr' or rt.kind == 'ptr':
                if is_int(lt):
                    l = self.convert(l, rt, tok) if l.kind == 'num' else self._retype(l, rt)
                if is_int(rt):
                    r = self.convert(r, lt, tok) if r.kind == 'num' else self._retype(r, lt)
                cty = T_UINT
            elif is_int(lt) and is_int(rt):
                cty = self.arith_type(lt, rt)
                l, r = self.cast(l, cty), self.cast(r, cty)
            else:
                raise CompileError('invalid operands to %s' % op, tok)
            return self.fold(Node('bin', tok, T_INT, op=op, l=l, r=r, cty=cty))
        if not is_int(lt) or not is_int(rt):
            raise CompileError('invalid operands to %s (%s, %s)' % (op, type_str(lt), type_str(rt)), tok)
        if op in ('<<', '>>'):
            ty = self.promote(lt)
            return self.fold(Node('bin', tok, ty, op=op, l=self.cast(l, ty), r=self.cast(r, T_INT)))
        ty = self.arith_type(lt, rt)
        return self.fold(Node('bin', tok, ty, op=op, l=self.cast(l, ty), r=self.cast(r, ty)))

    def fold(self, n):
        if n.l.kind == 'num' and n.r.kind == 'num':
            try:
                v = self.eval_const(n)
            except CompileError:
                return n
            return self.num(v, n.tok, n.ty)
        return n

    def cast_expr(self):
        if self.is_op('(') and self.is_typename(1):
            t = self.next()
            ty = self.type_name()
            self.expect(')')
            if self.is_op('{'):
                raise CompileError('compound literals are not supported', t)
            e = self.cast_expr()
            return self.cast(e, ty)
        return self.unary()

    def type_name(self):
        base, _ = self.declspec(allow_storage=False)
        ty, name, _t = self.declarator(base, abstract=True)
        if name is not None:
            raise self.err('unexpected name in type')
        return ty

    def unary(self):
        t = self.peek()
        if t.kind == 'op':
            v = t.val
            if v in ('+', '-', '~', '!'):
                self.next()
                e = self.rval(self.cast_expr())
                if v == '!':
                    if not is_scalar(e.ty):
                        raise CompileError('invalid operand to !', t)
                    if e.kind == 'num':
                        return self.num(int(e.val == 0), t)
                    return Node('lognot', t, T_INT, a=e)
                if not is_int(e.ty):
                    raise CompileError('invalid operand to unary %s' % v, t)
                ty = self.promote(e.ty)
                e = self.cast(e, ty)
                if v == '+':
                    return e
                if e.kind == 'num':
                    return self.num(-e.val if v == '-' else ~e.val, t, ty)
                return Node('neg' if v == '-' else 'bitnot', t, ty, a=e)
            if v in ('++', '--'):
                self.next()
                e = self.unary()
                return self.new_incdec(e, v, True, t)
            if v == '&':
                self.next()
                e = self.cast_expr()
                if e.kind == 'deref':
                    return self.rval(e.a) if e.a.ty.kind != 'ptr' else e.a
                if e.kind not in ('var', 'member', 'str'):
                    raise CompileError('cannot take the address of this expression', t)
                if e.kind == 'var' and isinstance(e.sym, LVar):
                    e.sym.addr_taken = True
                self.mark_addr(e)
                return Node('addr', t, ptr_to(e.ty), a=e)
            if v == '*':
                self.next()
                e = self.cast_expr()
                e = self.rval(e)
                if e.ty.kind == 'ptr' and e.ty.base.kind == 'func':
                    return e
                return self.new_deref(e, t)
        if t.kind == 'id' and t.val == 'sizeof':
            self.next()
            if self.is_op('(') and self.is_typename(1):
                self.next()
                ty = self.type_name()
                self.expect(')')
            else:
                ty = self.unary().ty
            if ty.kind == 'func' or ty.kind == 'void' or (ty.kind == 'struct' and not ty.complete):
                raise CompileError('sizeof of incomplete type', t)
            return self.num(ty.size, t, T_UINT)
        return self.postfix()

    def mark_addr(self, e):
        while e.kind == 'member':
            e = e.a
        if e.kind == 'var' and isinstance(e.sym, LVar):
            e.sym.addr_taken = True

    def new_incdec(self, e, op, pre, tok):
        self.check_lvalue(e, tok)
        if e.ty.kind == 'ptr':
            if e.ty.base.kind in ('void', 'func'):
                raise CompileError('arithmetic on %s pointer' % e.ty.base.kind, tok)
            step = e.ty.base.size
        elif is_int(e.ty):
            step = 1
        else:
            raise CompileError('invalid operand to %s' % op, tok)
        return Node('incdec', tok, e.ty, a=e, pre=pre, delta=step if op == '++' else -step)

    def postfix(self):
        e = self.primary()
        while True:
            t = self.peek()
            if t.kind != 'op':
                return e
            v = t.val
            if v == '[':
                self.next()
                i = self.expr()
                self.expect(']')
                e = self.new_deref(self.new_add(e, i, t), t)
            elif v == '(':
                self.next()
                e = self.call(e, t)
            elif v == '.':
                self.next()
                e = self.member(e, self.ident())
            elif v == '->':
                self.next()
                e = self.member(self.new_deref(e, t), self.ident())
            elif v in ('++', '--'):
                self.next()
                e = self.new_incdec(e, v, False, t)
            else:
                return e

    def member(self, e, name):
        if e.ty.kind != 'struct':
            raise CompileError('member access on non-struct', name)
        if not e.ty.complete:
            raise CompileError('member access on incomplete struct', name)
        for m in e.ty.members:
            if m.name == name.val:
                return Node('member', name, m.ty, a=e, mem=m)
        raise CompileError('no member named %r' % name.val, name)

    def call(self, fn, tok):
        args = []
        if not self.accept(')'):
            while True:
                args.append(self.assign())
                if not self.accept(','):
                    break
            self.expect(')')
        if fn.kind == 'intrin':
            rty, n = INTRINSICS[fn.name]
            if len(args) != n:
                raise CompileError('%s takes %d arguments' % (fn.name, n), tok)
            if fn.name in ('__fb_draw', '__apu_write') and args and self.rval(args[0]).ty.kind == 'ptr':
                args = [self.rval(args[0]), self.convert(args[1], T_INT, tok)]
            else:
                args = [self.convert(a, T_INT, tok) for a in args]
            return Node('intrin', tok, rty, name=fn.name, args=args)
        fn = self.rval(fn)
        if fn.ty.kind != 'ptr' or fn.ty.base.kind != 'func':
            raise CompileError('called object is not a function', tok)
        fty = fn.ty.base
        if fty.params is not None:
            if len(args) != len(fty.params):
                raise CompileError('function expects %d arguments, got %d' %
                                   (len(fty.params), len(args)), tok)
            args = [self.convert(a, p, tok) for a, p in zip(args, fty.params)]
        else:
            out = []
            for a in args:
                a = self.rval(a)
                if is_int(a.ty):
                    a = self.cast(a, self.promote(a.ty))
                elif a.ty.kind != 'ptr':
                    raise CompileError('struct arguments by value are not supported', tok)
                out.append(a)
            args = out
        if fty.ret.kind == 'struct':
            raise CompileError('calling a function that returns a struct is not supported', tok)
        return Node('call', tok, fty.ret, fn=fn, args=args, fty=fty)

    def primary(self):
        t = self.next()
        if t.kind == 'num':
            v, unsigned = t.val
            return self.num(v, t, T_UINT if unsigned else T_INT)
        if t.kind == 'char':
            return self.num(t.val, t)
        if t.kind == 'str':
            s = t.val
            while self.peek().kind == 'str':
                s += self.next().val
            return self.string(s, t)
        if t.kind == 'op' and t.val == '(':
            if self.is_op('{'):
                raise CompileError('statement expressions are not supported', t)
            e = self.expr()
            self.expect(')')
            return e
        if t.kind == 'id':
            if t.val in INTRINSICS and self.is_op('('):
                return Node('intrin', t, None, name=t.val)
            sym = self.lookup(t.val)
            if sym is None:
                if self.is_op('('):
                    raise CompileError('implicit declaration of function %r' % t.val, t)
                raise CompileError('undeclared identifier %r' % t.val, t)
            if isinstance(sym, EnumConst):
                return self.num(sym.val, t)
            if isinstance(sym, Typedef):
                raise CompileError('unexpected type name %r' % t.val, t)
            if isinstance(sym, LVar):
                sym.uses += 1 + 3 * self.loop_depth
            return Node('var', t, sym.ty, sym=sym)
        raise CompileError('expected an expression', t)

    def string(self, s, tok):
        g = self.strings.get(s)
        if g is None:
            self.prog.str_count += 1
            label = '.str%d' % self.prog.str_count
            data = s.encode('latin-1') + b'\0'
            g = GVar(label, array_of(T_CHAR, len(data)), label, True)
            g.init = (data, [])
            g.defined = True
            self.prog.globals[label] = g
            self.strings[s] = g
        return Node('str', tok, g.ty, sym=g)

    # ---- constants --------------------------------------------------------
    def const_expr(self):
        e = self.conditional()
        return self.eval_const(e)

    def eval_const(self, e):
        k = e.kind
        if k == 'num':
            return e.val
        if k == 'cast':
            return wrap(self.eval_const(e.a), e.ty) if e.ty.kind != 'void' else 0
        if k in ('neg', 'bitnot', 'lognot'):
            v = self.eval_const(e.a)
            return wrap({'neg': -v, 'bitnot': ~v, 'lognot': int(v == 0)}[k], e.ty)
        if k in ('and', 'or'):
            a = self.eval_const(e.l)
            if k == 'and':
                return int(bool(a) and bool(self.eval_const(e.r)))
            return int(bool(a) or bool(self.eval_const(e.r)))
        if k == 'cond':
            return self.eval_const(e.a) if self.eval_const(e.c) else self.eval_const(e.b)
        if k == 'bin':
            a = self.eval_const(e.l)
            b = self.eval_const(e.r)
            op = e.op
            cty = getattr(e, 'cty', e.ty)
            if cty.kind == 'ptr' or (cty.kind == 'int' and not cty.signed):
                ua, ub = a & 0xFFFFFFFF, b & 0xFFFFFFFF
            else:
                ua, ub = a, b
            if op == '+': v = a + b
            elif op == '-': v = a - b
            elif op == '*': v = a * b
            elif op in ('/', '%'):
                if ub == 0:
                    raise CompileError('division by zero in constant expression', e.tok)
                q = abs(ua) // abs(ub)
                if (ua < 0) != (ub < 0):
                    q = -q
                v = q if op == '/' else ua - q * ub
            elif op == '&': v = a & b
            elif op == '|': v = a | b
            elif op == '^': v = a ^ b
            elif op == '<<': v = a << (b & 31)
            elif op == '>>':
                v = (ua >> (b & 31)) if not e.ty.signed else (a >> (b & 31))
            elif op == '==': v = int(ua == ub)
            elif op == '!=': v = int(ua != ub)
            elif op == '<': v = int(ua < ub)
            elif op == '>': v = int(ua > ub)
            elif op == '<=': v = int(ua <= ub)
            elif op == '>=': v = int(ua >= ub)
            else:
                raise CompileError('bad constant operator', e.tok)
            return wrap(v, e.ty)
        if k == 'comma':
            return self.eval_const(e.b)
        raise CompileError('expression is not a compile-time constant', e.tok)
