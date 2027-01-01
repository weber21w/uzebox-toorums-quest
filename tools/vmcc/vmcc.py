#!/usr/bin/env python3
"""vmcc - C-subset compiler for the UzeNet coprocessor bytecode VM.

Outputs, for -o NAME:
  NAME.code.bin  VM_CODE slot image (16-bit little-endian words)
  NAME.data.bin  VM_DATA slot image: globals, then zeroed stack space
  NAME.h         #defines for the AVR side: sizes, entry PCs, global addresses
  NAME.map       symbol table
  NAME.lst       disassembly listing (with --list)

Load NAME.code.bin and NAME.data.bin into two arena slots, then send
VM_CONFIG with entry_pc = <PREFIX>_ENTRY_main and stack_top = <PREFIX>_STACK_TOP.
"""
import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from lex import Preprocessor, CompileError          # noqa: E402
from front import Parser, Program, Func, GVar, type_str  # noqa: E402
from gen import CodeGen                              # noqa: E402
import asm                                           # noqa: E402
import isa as I                                      # noqa: E402

DATA_LIMIT = 32768     # data addresses must fit a positive 16-bit immediate


def compile_files(files, include_dirs=(), defines=None, entries=('main',), stack=1024,
                  data_size=None, runtime=True):
    prog = Program()
    defs = {'__VMCC__': '1'}
    defs.update(defines or {})
    srcs = list(files)
    if runtime:
        srcs.append(os.path.join(HERE, 'runtime.c'))
    for tu, path in enumerate(srcs):
        pp = Preprocessor([os.path.join(HERE, 'include')] + list(include_dirs), defs)
        toks = pp.run_file(path)
        Parser(toks, prog, tu, weak=(runtime and tu == len(srcs) - 1)).parse()

    cg = CodeGen()
    code = {}
    for label, f in prog.funcs.items():
        if f.body is not None:
            code[label] = cg.func(f)

    # reachability from the entry points
    for e in entries:
        f = prog.funcs.get(e)
        if f is None or f.body is None:
            raise CompileError('entry function %r is not defined' % e)
    seen = set()
    work = list(entries)
    while work:
        lab = work.pop()
        if lab in seen:
            continue
        seen.add(lab)
        if lab in code:
            work.extend(code[lab][1])
        elif lab in prog.globals:
            g = prog.globals[lab]
            if not g.defined:
                raise CompileError('undefined reference to %r' % g.name)
            if g.init:
                work.extend(r[1] for r in g.init[1])
        elif lab in prog.funcs:
            raise CompileError('undefined reference to function %r' % prog.funcs[lab].name)
        else:
            raise CompileError('undefined reference to %r' % lab)

    # data layout: address 0..3 stays zero so NULL never aliases a variable
    addr = 4
    data_syms = {}
    gl = [g for lab, g in prog.globals.items() if lab in seen]
    for g in gl:
        a = max(1, g.ty.align)
        addr = (addr + a - 1) // a * a
        data_syms[g.label] = addr
        addr += g.ty.size
    globals_end = addr
    if data_size is None:
        data_size = (globals_end + stack + 3) // 4 * 4
    if data_size < globals_end + 64:
        raise CompileError('data size %d leaves no room for the stack (globals end at %d)'
                           % (data_size, globals_end))
    if data_size > DATA_LIMIT:
        raise CompileError('data needs %d bytes; the VM can address at most %d'
                           % (data_size, DATA_LIMIT))

    # code: entry stubs first, then reachable functions
    items = []
    stub_labels = {}
    for e in entries:
        lab = '__start_' + e
        stub_labels[e] = lab
        items += [('label', lab), ('call', e), ('ins', I.enci(I.SYS, 0, I.SYS_HALT)),
                  ('ins', I.enci(I.BR, I.ALWAYS, -2))]
    funcs_out = [lab for lab in code if lab in seen]
    for lab in funcs_out:
        items.extend(code[lab][0])
    words, labels, lines = asm.assemble(items, data_syms)

    data = bytearray(data_size)
    for g in gl:
        if g.init:
            b, relocs = g.init
            a = data_syms[g.label]
            data[a:a + len(b)] = b
            for off, lab, add in relocs:
                if lab in data_syms:
                    v = data_syms[lab] + add
                elif lab in labels:
                    v = labels[lab] + add
                else:
                    raise CompileError('undefined reference to %r' % lab)
                data[a + off:a + off + 4] = (v & 0xFFFFFFFF).to_bytes(4, 'little')

    return {
        'prog': prog, 'words': words, 'labels': labels, 'lines': lines, 'data': bytes(data),
        'data_syms': data_syms, 'globals': gl, 'globals_end': globals_end,
        'entries': {e: labels[stub_labels[e]] for e in entries},
        'funcs': {lab: labels[lab] for lab in funcs_out},
    }


def c_ident(s):
    return ''.join(c if c.isalnum() else '_' for c in s)


def write_outputs(res, out, prefix, want_list):
    words = res['words']
    with open(out + '.code.bin', 'wb') as f:
        f.write(b''.join((w & 0xFFFF).to_bytes(2, 'little') for w in words))
    with open(out + '.data.bin', 'wb') as f:
        f.write(res['data'])
    P = prefix
    h = ['/* Generated by vmcc. Do not edit. */',
         '#ifndef %s_VMCC_H' % P, '#define %s_VMCC_H' % P, '',
         '#define %s_CODE_BYTES %d' % (P, len(words) * 2),
         '#define %s_DATA_BYTES %d' % (P, len(res['data'])),
         '#define %s_STACK_TOP %d' % (P, len(res['data'])),
         '#define %s_GLOBALS_END %d' % (P, res['globals_end']), '']
    for e, pc in res['entries'].items():
        h.append('#define %s_ENTRY_%s %d' % (P, c_ident(e), pc))
    h.append('')
    for g in res['globals']:
        if g.is_static or g.label.startswith('.'):
            continue
        n = c_ident(g.name)
        h.append('#define %s_%s %d  /* %s */' % (P, n, res['data_syms'][g.label], type_str(g.ty)))
        h.append('#define %s_%s_SIZE %d' % (P, n, g.ty.size))
    h += ['', '#endif', '']
    with open(out + '.h', 'w') as f:
        f.write('\n'.join(h))
    m = ['# code (word addresses)']
    for lab, pc in sorted(res['labels'].items(), key=lambda x: x[1]):
        if not lab.startswith('.'):
            m.append('%5d  %s' % (pc, lab))
    m.append('# data (byte addresses)')
    for g in res['globals']:
        m.append('%5d  %-24s %4d  %s' % (res['data_syms'][g.label], g.label, g.ty.size, type_str(g.ty)))
    m.append('# code %d words (%d bytes), data %d bytes (globals end at %d)' %
             (len(words), len(words) * 2, len(res['data']), res['globals_end']))
    with open(out + '.map', 'w') as f:
        f.write('\n'.join(m) + '\n')
    if want_list:
        with open(out + '.lst', 'w') as f:
            f.write(asm.listing(words, res['lines']))


def main(argv=None):
    ap = argparse.ArgumentParser(description='C-subset compiler for the UzeNet coprocessor VM')
    ap.add_argument('files', nargs='+')
    ap.add_argument('-o', '--out', help='output name prefix (default: first file without .c)')
    ap.add_argument('-I', dest='incs', action='append', default=[])
    ap.add_argument('-D', dest='defs', action='append', default=[])
    ap.add_argument('--entry', action='append', help='entry function (default main); repeat for fibers')
    ap.add_argument('--stack', type=int, default=1024, help='stack bytes after the globals (default 1024)')
    ap.add_argument('--data-size', type=int, help='total data slot size (overrides --stack)')
    ap.add_argument('--prefix', help='#define prefix in NAME.h (default: from the output name)')
    ap.add_argument('--list', action='store_true', help='write NAME.lst')
    a = ap.parse_args(argv)
    out = a.out or os.path.splitext(a.files[0])[0]
    defines = {}
    for d in a.defs:
        k, _, v = d.partition('=')
        defines[k] = v or '1'
    try:
        res = compile_files(a.files, a.incs, defines, a.entry or ['main'], a.stack,
                            a.data_size)
    except CompileError as e:
        print(e, file=sys.stderr)
        return 1
    prefix = a.prefix or c_ident(os.path.basename(out)).upper()
    write_outputs(res, out, prefix, a.list)
    print('%s: code %d bytes, data %d bytes (globals %d)' %
          (out, len(res['words']) * 2, len(res['data']), res['globals_end']))
    return 0


if __name__ == '__main__':
    sys.exit(main())
