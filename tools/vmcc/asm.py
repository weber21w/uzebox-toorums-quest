"""Assembler/linker for vmcc: lays out code items, relaxes branches, encodes.

Items:
  ('label', name)                 ('ins', word)        ('words', [w, ...])
  ('ldi16', rd, value)            ('ldsym', rd, label, addend)
  ('br', cond, label)             ('call', label)
  ('extsym', sub, reg, label, addend)   EXT load/store at r0 + symbol address

Short branches and calls reach -128..+127 words from the next instruction;
out-of-range ones become BR16 / CALL16 (2 words, +-32K words).
"""
from lex import CompileError
import isa as I


def item_size(it, long_set, idx):
    k = it[0]
    if k == 'label':
        return 0
    if k == 'ins':
        return 1
    if k == 'words':
        return len(it[1])
    if k in ('ldi16', 'ldsym', 'extsym'):
        return 2
    if k in ('br', 'call'):
        return 2 if idx in long_set else 1
    raise AssertionError(k)


def peephole(items):
    """Drop unconditional branches to a label that directly follows."""
    out = []
    n = len(items)
    for i, it in enumerate(items):
        if it[0] == 'br' and it[1] == I.ALWAYS:
            j = i + 1
            hit = False
            while j < n and items[j][0] == 'label':
                if items[j][1] == it[2]:
                    hit = True
                    break
                j += 1
            if hit:
                continue
        out.append(it)
    return out


def assemble(items, data_syms, max_words=32767):
    items = peephole(items)
    long_set = set()
    while True:
        labels = {}
        pcs = []
        pc = 0
        for idx, it in enumerate(items):
            pcs.append(pc)
            if it[0] == 'label':
                if it[1] in labels:
                    raise CompileError('duplicate symbol %r' % it[1])
                labels[it[1]] = pc
            pc += item_size(it, long_set, idx)
        changed = False
        for idx, it in enumerate(items):
            if it[0] in ('br', 'call') and idx not in long_set:
                tgt = it[2] if it[0] == 'br' else it[1]
                if tgt not in labels:
                    raise CompileError('undefined reference to %r' % tgt)
                off = labels[tgt] - (pcs[idx] + 1)
                if not -128 <= off <= 127:
                    long_set.add(idx)
                    changed = True
        if not changed:
            break
    total = pc
    if total > max_words:
        raise CompileError('code is %d words; the VM code slot holds at most %d' % (total, max_words))

    def value(label, addend):
        if label in labels:
            return labels[label] + addend
        if label in data_syms:
            return data_syms[label] + addend
        raise CompileError('undefined reference to %r' % label)

    words = []
    lines = []        # (pc, nwords, source-ish comment)
    for idx, it in enumerate(items):
        k = it[0]
        start = len(words)
        if k == 'label':
            lines.append((start, 0, it[1] + ':'))
            continue
        if k == 'ins':
            words.append(it[1])
        elif k == 'words':
            words += it[1]
        elif k == 'extsym':
            v = value(it[3], it[4])
            if not 0 <= v <= 32767:
                raise CompileError('address of %r (%d) is not reachable from r0' % (it[3], v))
            words += [I.enc(I.CALL, it[1], it[2], 0), v]
        elif k == 'ldi16':
            v = it[2]
            assert -32768 <= v <= 32767, v
            words += [I.enci(I.LDI16, it[1], 0), v & 0xFFFF]
        elif k == 'ldsym':
            v = value(it[2], it[3])
            if not -32768 <= v <= 65535:
                raise CompileError('address of %r out of range' % it[2])
            if v > 32767:
                raise CompileError('address of %r (%d) does not fit a 16-bit immediate' % (it[2], v))
            words += [I.enci(I.LDI16, it[1], 0), v & 0xFFFF]
        elif k == 'br':
            cc, tgt = it[1], it[2]
            t = labels[tgt]
            if idx in long_set:
                words += [I.enc(I.CALL, I.X_BR16, 0, cc), (t - (start + 2)) & 0xFFFF]
            else:
                words.append(I.enci(I.BR, cc, t - (start + 1)))
        elif k == 'call':
            t = labels[it[1]]
            if idx in long_set:
                words += [I.enc(I.CALL, I.X_CALL16, 0, 0), (t - (start + 2)) & 0xFFFF]
            else:
                words.append(I.enci(I.CALL, 0, t - (start + 1)))
        assert len(words) - start == item_size(it, long_set, idx), it
        tag = ''
        if k in ('br', 'call'):
            tag = '  ; -> %s' % (it[2] if k == 'br' else it[1])
        elif k == 'ldsym':
            tag = '  ; &%s%s' % (it[2], '+%d' % it[3] if it[3] else '')
        elif k == 'extsym':
            tag = '  ; %s%s' % (it[3], '+%d' % it[4] if it[4] else '')
        lines.append((start, len(words) - start, tag))
    return words, labels, lines


def listing(words, lines):
    out = []
    for pc, n, tag in lines:
        if n == 0:
            out.append(tag)
            continue
        p = pc
        first = True
        while p < pc + n:
            text, ln = I.disasm(words, p)
            hexw = ' '.join('%04x' % w for w in words[p:p + ln])
            out.append('  %5d: %-10s %s%s' % (p, hexw, text, tag if first else ''))
            first = False
            p += ln
    return '\n'.join(out) + '\n'
