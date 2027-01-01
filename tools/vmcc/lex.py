"""Lexer and preprocessor for vmcc.

The preprocessor works on tokens. It supports #include "file", object-like and
function-like macros (with # and ##), #undef, #if/#ifdef/#ifndef/#elif/#else/
#endif, #error and #pragma (ignored).
"""
import os


class CompileError(Exception):
    def __init__(self, msg, tok=None, where=None):
        if tok is not None and where is None:
            where = '%s:%d' % (tok.file, tok.line)
        super().__init__('%s: error: %s' % (where, msg) if where else 'error: ' + msg)


class Tok:
    __slots__ = ('kind', 'val', 'file', 'line', 'hide', 'space', 'raw')

    def __init__(self, kind, val, file, line, space=False):
        self.kind = kind      # id num str char op eof
        self.val = val
        self.file = file
        self.line = line
        self.hide = frozenset()
        self.space = space    # preceded by whitespace (for # stringify)
        self.raw = None

    def copy(self):
        t = Tok(self.kind, self.val, self.file, self.line, self.space)
        t.hide = self.hide
        t.raw = self.raw
        return t

    def text(self):
        if self.kind == 'str':
            return '"' + ''.join(_unescape_back(c) for c in self.val) + '"'
        if self.kind == 'char':
            return "'" + _unescape_back(chr(self.val)) + "'"
        if self.kind == 'num':
            return self.raw if self.raw else str(self.val[0])
        return str(self.val)

    def __repr__(self):
        return 'Tok(%s,%r,%s:%d)' % (self.kind, self.val, self.file, self.line)


def _unescape_back(c):
    return {'\n': '\\n', '\t': '\\t', '\\': '\\\\', '"': '\\"', "'": "\\'",
            '\0': '\\0', '\r': '\\r'}.get(c, c)


OPS = sorted('''
... <<= >>= -> ++ -- << >> <= >= == != && || += -= *= /= %= &= |= ^= ##
+ - * / % & | ^ ~ ! < > = ? : ; , . ( ) [ ] { } #
'''.split(), key=len, reverse=True)

ESC = {'n': '\n', 't': '\t', 'r': '\r', '0': '\0', '\\': '\\', "'": "'",
       '"': '"', 'a': '\a', 'b': '\b', 'f': '\f', 'v': '\v', '?': '?'}


def _read_escape(s, i, file, line):
    """s[i] is the char after the backslash. Returns (char, new_i)."""
    c = s[i]
    if c == 'x':
        j = i + 1
        while j < len(s) and s[j] in '0123456789abcdefABCDEF':
            j += 1
        if j == i + 1:
            raise CompileError('bad \\x escape', where='%s:%d' % (file, line))
        return chr(int(s[i + 1:j], 16) & 0xFF), j
    if c in '01234567':
        j = i
        while j < len(s) and j < i + 3 and s[j] in '01234567':
            j += 1
        return chr(int(s[i:j], 8) & 0xFF), j
    if c in ESC:
        return ESC[c], i + 1
    raise CompileError('unknown escape \\%s' % c, where='%s:%d' % (file, line))


def _parse_number(text, file, line):
    t = text.lower()
    unsigned = False
    while t and t[-1] in 'ul':
        if t[-1] == 'u':
            unsigned = True
        t = t[:-1]
    try:
        if t.startswith('0x'):
            v = int(t[2:], 16)
        elif t.startswith('0b'):
            v = int(t[2:], 2)
        elif len(t) > 1 and t.startswith('0'):
            v = int(t[1:], 8)
        else:
            v = int(t, 10)
    except ValueError:
        if '.' in t or 'e' in t:
            raise CompileError('floating point is not supported (use Q16.16 integers)',
                               where='%s:%d' % (file, line))
        raise CompileError('bad number %r' % text, where='%s:%d' % (file, line))
    if v > 0xFFFFFFFF:
        raise CompileError('number %r does not fit in 32 bits' % text, where='%s:%d' % (file, line))
    # C rule (simplified for 32-bit int): a literal that doesn't fit int is unsigned
    if v > 0x7FFFFFFF:
        unsigned = True
    return (v, unsigned)


def tokenize_line(s, file, line):
    toks = []
    i = 0
    n = len(s)
    space = False
    while i < n:
        c = s[i]
        if c in ' \t\r\f\v':
            i += 1
            space = True
            continue
        if c.isalpha() or c == '_':
            j = i
            while j < n and (s[j].isalnum() or s[j] == '_'):
                j += 1
            toks.append(Tok('id', s[i:j], file, line, space))
            i = j
        elif c.isdigit() or (c == '.' and i + 1 < n and s[i + 1].isdigit()):
            j = i
            while j < n and (s[j].isalnum() or s[j] in '._' or
                             (s[j] in '+-' and s[j - 1] in 'eEpP' and not s[i:j].lower().startswith('0x'))):
                j += 1
            t = Tok('num', _parse_number(s[i:j], file, line), file, line, space)
            t.raw = s[i:j]
            toks.append(t)
            i = j
        elif c == '"':
            j = i + 1
            out = []
            while True:
                if j >= n:
                    raise CompileError('unterminated string', where='%s:%d' % (file, line))
                if s[j] == '"':
                    break
                if s[j] == '\\':
                    ch, j = _read_escape(s, j + 1, file, line)
                    out.append(ch)
                else:
                    out.append(s[j])
                    j += 1
            toks.append(Tok('str', ''.join(out), file, line, space))
            i = j + 1
        elif c == "'":
            j = i + 1
            if j >= n:
                raise CompileError('unterminated char', where='%s:%d' % (file, line))
            if s[j] == '\\':
                ch, j = _read_escape(s, j + 1, file, line)
            else:
                ch = s[j]
                j += 1
            if j >= n or s[j] != "'":
                raise CompileError('bad char literal', where='%s:%d' % (file, line))
            v = ord(ch)
            if v > 127:          # plain char is signed in vmcc, as with gcc on x86
                v -= 256
            toks.append(Tok('char', v, file, line, space))
            i = j + 1
        else:
            for op in OPS:
                if s.startswith(op, i):
                    toks.append(Tok('op', op, file, line, space))
                    i += len(op)
                    break
            else:
                raise CompileError('unexpected character %r' % c, where='%s:%d' % (file, line))
        space = False
    return toks


def strip_comments(text, file):
    out = []
    i = 0
    n = len(text)
    line = 1
    while i < n:
        c = text[i]
        if c == '/' and i + 1 < n and text[i + 1] == '/':
            while i < n and text[i] != '\n':
                i += 1
        elif c == '/' and i + 1 < n and text[i + 1] == '*':
            j = text.find('*/', i + 2)
            if j < 0:
                raise CompileError('unterminated comment', where='%s:%d' % (file, line))
            chunk = text[i:j + 2]
            nl = chunk.count('\n')
            line += nl
            out.append(' ' + '\n' * nl)
            i = j + 2
        elif c in '"\'':
            j = i + 1
            while j < n and text[j] != c and text[j] != '\n':
                j += 2 if text[j] == '\\' else 1
            out.append(text[i:j + 1])
            i = j + 1
        else:
            if c == '\n':
                line += 1
            out.append(c)
            i += 1
    return ''.join(out)


class Macro:
    def __init__(self, name, params, body, variadic=False):
        self.name = name
        self.params = params   # None for object-like
        self.body = body
        self.variadic = variadic


class Preprocessor:
    def __init__(self, include_dirs=(), defines=None):
        self.include_dirs = list(include_dirs)
        self.macros = {}
        for k, v in (defines or {}).items():
            self.macros[k] = Macro(k, None, tokenize_line(str(v), '<cmdline>', 0))
        self.depth = 0
        self.once = set()

    # ---- file handling -------------------------------------------------
    def run_file(self, path):
        with open(path, encoding='latin-1') as f:
            text = f.read()
        return self.run_text(text, path)

    def run_text(self, text, file):
        self.depth += 1
        if self.depth > 40:
            raise CompileError('#include nested too deeply', where=file)
        text = strip_comments(text.replace('\\\n', ''), file)
        lines = text.split('\n')
        out = []
        pending = []
        # condition stack entries: [taking, any_taken, seen_else]
        cond = []

        def active():
            return all(c[0] for c in cond)

        def flush():
            if pending:
                out.extend(self.expand(pending))
                pending.clear()

        for ln, raw in enumerate(lines, 1):
            s = raw.strip()
            if s.startswith('#'):
                toks = tokenize_line(s[1:], file, ln)
                if not toks:
                    continue
                d = toks[0].val
                args = toks[1:]
                where = '%s:%d' % (file, ln)
                if d in ('if', 'ifdef', 'ifndef'):
                    if not active():
                        cond.append([False, True, False])
                        continue
                    if d == 'if':
                        v = self.eval_if(args, where)
                    else:
                        if not args or args[0].kind != 'id':
                            raise CompileError('#%s needs a name' % d, where=where)
                        v = (args[0].val in self.macros) == (d == 'ifdef')
                    cond.append([v, v, False])
                    continue
                if d == 'elif':
                    if not cond or cond[-1][2]:
                        raise CompileError('#elif without #if', where=where)
                    top = cond.pop()
                    if top[1] or not active():
                        cond.append([False, True, False])
                    else:
                        v = self.eval_if(args, where)
                        cond.append([v, v, False])
                    continue
                if d == 'else':
                    if not cond or cond[-1][2]:
                        raise CompileError('#else without #if', where=where)
                    top = cond[-1]
                    top[0] = not top[1]
                    top[1] = True
                    top[2] = True
                    continue
                if d == 'endif':
                    if not cond:
                        raise CompileError('#endif without #if', where=where)
                    cond.pop()
                    continue
                if not active():
                    continue
                flush()
                if d == 'define':
                    self.define(args, where)
                elif d == 'undef':
                    if args:
                        self.macros.pop(args[0].val, None)
                elif d == 'include':
                    out.extend(self.include(args, file, where))
                elif d == 'error':
                    raise CompileError('#error ' + ' '.join(t.text() for t in args), where=where)
                elif d in ('pragma', 'line', 'warning'):
                    if d == 'pragma' and args and args[0].val == 'once':
                        self.once.add(os.path.abspath(file))
                else:
                    raise CompileError('unknown directive #%s' % d, where=where)
                continue
            if not active():
                continue
            if s:
                pending.extend(tokenize_line(raw, file, ln))
        if cond:
            raise CompileError('unterminated #if', where=file)
        flush()
        self.depth -= 1
        return out

    def include(self, args, cur_file, where):
        if args and args[0].kind == 'str':
            name = args[0].val
            dirs = [os.path.dirname(cur_file)] + self.include_dirs
        elif args and args[0].kind == 'op' and args[0].val == '<':
            name = ''.join(t.text() for t in args[1:-1])
            dirs = self.include_dirs
        else:
            raise CompileError('bad #include', where=where)
        for d in dirs:
            p = os.path.join(d, name)
            if os.path.isfile(p):
                if os.path.abspath(p) in self.once:
                    return []
                return self.run_file(p)
        raise CompileError('cannot find include file %r' % name, where=where)

    def define(self, args, where):
        if not args or args[0].kind != 'id':
            raise CompileError('#define needs a name', where=where)
        name = args[0].val
        rest = args[1:]
        if rest and rest[0].kind == 'op' and rest[0].val == '(' and not rest[0].space:
            params = []
            variadic = False
            i = 1
            while True:
                if i >= len(rest):
                    raise CompileError('bad macro parameter list', where=where)
                t = rest[i]
                if t.kind == 'op' and t.val == ')':
                    i += 1
                    break
                if t.kind == 'op' and t.val == '...':
                    variadic = True
                    params.append('__VA_ARGS__')
                elif t.kind == 'id':
                    params.append(t.val)
                else:
                    raise CompileError('bad macro parameter', where=where)
                i += 1
                if i < len(rest) and rest[i].kind == 'op' and rest[i].val == ',':
                    i += 1
            self.macros[name] = Macro(name, params, rest[i:], variadic)
        else:
            self.macros[name] = Macro(name, None, rest)

    # ---- macro expansion ----------------------------------------------
    def expand(self, toks):
        out = []
        toks = list(toks)
        i = 0
        while i < len(toks):
            t = toks[i]
            if t.kind != 'id' or t.val not in self.macros or t.val in t.hide:
                out.append(t)
                i += 1
                continue
            m = self.macros[t.val]
            if m.params is None:
                body = []
                for b in m.body:
                    b = b.copy()
                    b.file, b.line = t.file, t.line
                    b.hide = t.hide | {m.name}
                    body.append(b)
                body = self.paste(body)
                toks[i:i + 1] = body
                continue
            # function-like: need '('
            if i + 1 >= len(toks) or not (toks[i + 1].kind == 'op' and toks[i + 1].val == '('):
                out.append(t)
                i += 1
                continue
            args, end = self.collect_args(toks, i + 1, t)
            if len(m.params) == 0 and args == [[]]:
                args = []
            if m.variadic:
                fixed = len(m.params) - 1
                if len(args) < fixed:
                    raise CompileError('too few arguments to macro %s' % m.name, t)
                va = []
                for k, a in enumerate(args[fixed:]):
                    if k:
                        va.append(Tok('op', ',', t.file, t.line))
                    va.extend(a)
                args = args[:fixed] + [va]
            if len(args) != len(m.params):
                raise CompileError('macro %s takes %d arguments, got %d' %
                                   (m.name, len(m.params), len(args)), t)
            body = self.substitute(m, args, t)
            toks[i:end] = body
        return out

    def collect_args(self, toks, i, mt):
        # toks[i] is '('
        depth = 0
        args = [[]]
        j = i + 1
        while True:
            if j >= len(toks):
                raise CompileError('unterminated macro call %s' % mt.val, mt)
            t = toks[j]
            if t.kind == 'op' and t.val == '(':
                depth += 1
            elif t.kind == 'op' and t.val == ')':
                if depth == 0:
                    return args, j + 1
                depth -= 1
            elif t.kind == 'op' and t.val == ',' and depth == 0:
                args.append([])
                j += 1
                continue
            args[-1].append(t)
            j += 1

    def substitute(self, m, args, mt):
        pidx = {p: k for k, p in enumerate(m.params)}
        body = m.body
        res = []
        k = 0
        while k < len(body):
            b = body[k]
            if b.kind == 'op' and b.val == '#' and k + 1 < len(body) and body[k + 1].val in pidx:
                arg = args[pidx[body[k + 1].val]]
                s = ''
                for n, a in enumerate(arg):
                    if n and a.space:
                        s += ' '
                    s += a.text()
                res.append(Tok('str', s, mt.file, mt.line))
                k += 2
                continue
            if b.kind == 'id' and b.val in pidx:
                arg = args[pidx[b.val]]
                pasting = (k + 1 < len(body) and body[k + 1].val == '##') or \
                          (res and res[-1].kind == 'op' and res[-1].val == '##')
                res.extend(a.copy() for a in (arg if pasting else self.expand(arg)))
                k += 1
                continue
            res.append(b.copy())
            k += 1
        for r in res:
            r.file, r.line = mt.file, mt.line
            r.hide = r.hide | mt.hide | {m.name}
        return self.paste(res)

    def paste(self, toks):
        if not any(t.kind == 'op' and t.val == '##' for t in toks):
            return toks
        out = []
        k = 0
        while k < len(toks):
            t = toks[k]
            if t.kind == 'op' and t.val == '##' and out and k + 1 < len(toks):
                left = out.pop()
                right = toks[k + 1]
                merged = tokenize_line(left.text() + right.text(), t.file, t.line)
                if len(merged) != 1:
                    raise CompileError('## did not form a single token', t)
                merged[0].hide = left.hide
                out.append(merged[0])
                k += 2
                continue
            out.append(t)
            k += 1
        return out

    # ---- #if evaluation -------------------------------------------------
    def eval_if(self, toks, where):
        # replace defined(X) / defined X before expansion
        pre = []
        i = 0
        while i < len(toks):
            t = toks[i]
            if t.kind == 'id' and t.val == 'defined':
                if i + 1 < len(toks) and toks[i + 1].val == '(':
                    name = toks[i + 2].val
                    i += 4
                else:
                    name = toks[i + 1].val
                    i += 2
                pre.append(Tok('num', (1 if name in self.macros else 0, False), t.file, t.line))
                continue
            pre.append(t)
            i += 1
        ex = self.expand(pre)
        vals = []
        for t in ex:
            if t.kind == 'id':
                vals.append(Tok('num', (0, False), t.file, t.line))
            elif t.kind == 'char':
                vals.append(Tok('num', (t.val, False), t.file, t.line))
            else:
                vals.append(t)
        ev = _IfEval(vals, where)
        v = ev.ternary()
        if ev.i != len(vals):
            raise CompileError('junk in #if expression', where=where)
        return v != 0


class _IfEval:
    BIN = [('||',), ('&&',), ('|',), ('^',), ('&',), ('==', '!='), ('<', '>', '<=', '>='),
           ('<<', '>>'), ('+', '-'), ('*', '/', '%')]

    def __init__(self, toks, where):
        self.t = toks
        self.i = 0
        self.where = where

    def peek(self):
        return self.t[self.i].val if self.i < len(self.t) else None

    def ternary(self):
        c = self.binary(0)
        if self.peek() == '?':
            self.i += 1
            a = self.ternary()
            if self.peek() != ':':
                raise CompileError('bad ?: in #if', where=self.where)
            self.i += 1
            b = self.ternary()
            return a if c else b
        return c

    def binary(self, lvl):
        if lvl == len(self.BIN):
            return self.unary()
        v = self.binary(lvl + 1)
        while self.peek() in self.BIN[lvl] and self.t[self.i].kind == 'op':
            op = self.t[self.i].val
            self.i += 1
            r = self.binary(lvl + 1)
            if op == '||': v = int(bool(v) or bool(r))
            elif op == '&&': v = int(bool(v) and bool(r))
            elif op == '|': v |= r
            elif op == '^': v ^= r
            elif op == '&': v &= r
            elif op == '==': v = int(v == r)
            elif op == '!=': v = int(v != r)
            elif op == '<': v = int(v < r)
            elif op == '>': v = int(v > r)
            elif op == '<=': v = int(v <= r)
            elif op == '>=': v = int(v >= r)
            elif op == '<<': v <<= r
            elif op == '>>': v >>= r
            elif op == '+': v += r
            elif op == '-': v -= r
            elif op == '*': v *= r
            elif op in '/%':
                if r == 0:
                    raise CompileError('division by zero in #if', where=self.where)
                q = abs(v) // abs(r) * (1 if (v < 0) == (r < 0) else -1)
                v = q if op == '/' else v - q * r
        return v

    def unary(self):
        if self.i >= len(self.t):
            raise CompileError('incomplete #if expression', where=self.where)
        t = self.t[self.i]
        self.i += 1
        if t.kind == 'num':
            return t.val[0]
        if t.val == '(':
            v = self.ternary()
            if self.peek() != ')':
                raise CompileError('missing ) in #if', where=self.where)
            self.i += 1
            return v
        if t.val == '!': return int(not self.unary())
        if t.val == '-': return -self.unary()
        if t.val == '+': return self.unary()
        if t.val == '~': return ~self.unary()
        raise CompileError('bad token %r in #if' % t.val, where=self.where)
