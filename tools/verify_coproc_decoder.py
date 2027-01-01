#!/usr/bin/env python3
"""Execute the linked AVR decoder, including UART/header/ring timing branches."""
import argparse
import itertools
import subprocess
from verify_mixer_core import disassemble


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('elf')
    a = p.parse_args()
    code, labels = disassemble(a.elf)
    syms = {x[2]: int(x[0], 16) & 65535
            for line in subprocess.check_output(['avr-nm', '-n', a.elf], text=True).splitlines()
            if len(x := line.split()) == 3}
    if 'tq_mix_mode' not in syms:
        print('Coprocessor decoder omitted in COPROC=0 build')
        return
    base = syms['petri_work']

    def run(phase=2, state='new', rx=(), skip=128, k=9, head=1,
            blocks=2, header=8, packed=0x31, previous=0):
        mem = bytearray(65536)
        regs = list(range(32))
        regs[30] = phase
        saved = regs[16:20]
        if state == 'empty': head = 0
        def put(name, value): mem[syms['tq_' + name]] = value
        def get(name): return mem[syms['tq_' + name]]
        def pointer(name, value):
            put(name + '_lo', value & 255)
            put(name + '_hi', value >> 8)
        put('mix_mode', 1)
        put('brr_active', int(state != 'idle'))
        put('brr_head', head)
        put('brr_s1', previous & 255)
        put('brr_step', header >> 3)
        put('brr_fmask', 255 if header & 2 else 0)
        put('rx_skip', skip)
        put('rx_blks', blocks)
        put('rx_k', k)
        write_ptr = base + head * 9 + 9 - k
        put('rx_wlo', write_ptr & 255)
        put('rx_whi', write_ptr >> 8)
        rem = 1 if state.startswith('retire') else 3 if state == 'mid' else 0
        tail = 25 if state == 'retire' else 0
        put('brr_tail', tail)
        put('brr_rem', rem)
        ptr = base + tail * 9 + (9 - rem if rem else 0)
        pointer('brr_ptr', ptr)
        mem[ptr] = header if state == 'new' else packed
        mem[ptr + 1] = packed
        mem[0xb3] = 128  # OCR2A
        uart = list(rx)
        data_stack, calls, edges = [], [], []
        pc, cycles = labels['update_sound'], 0
        z = n = c = False
        def reg(s): return int(s[1:])
        def addr(s): return int(s, 0)
        for _ in range(1000):
            ins = code[pc]
            pc += ins.size
            op = ins.opcode
            v = [x.strip() for x in ins.operands.split(',')]
            cost = 1
            if op == 'push': data_stack.append(regs[reg(v[0])]); cost = 2
            elif op == 'pop': regs[reg(v[0])] = data_stack.pop(); cost = 2
            elif op == 'ldi': regs[reg(v[0])] = addr(v[1])
            elif op == 'mov': regs[reg(v[0])] = regs[reg(v[1])]
            elif op == 'lds':
                at = addr(v[1])
                regs[reg(v[0])] = (128 if uart else 0) if at == 0xc0 else uart.pop(0) if at == 0xc6 else mem[at]
                cost = 2
            elif op == 'sts': mem[addr(v[0])] = regs[reg(v[1])]; cost = 2
            elif op in ('ld', 'st'):
                at = regs[30] | (regs[31] << 8)
                if op == 'ld': regs[reg(v[0])] = mem[at]
                else:
                    assert base <= at < base + 26 * 9, ('ring write outside buffer', at,
                            phase, state, rx, skip, k, head, blocks, ins.address)
                    mem[at] = regs[reg(v[1])]
                if 'Z+' in v:
                    at += 1; regs[30] = at & 255; regs[31] = at >> 8
                cost = 2
            elif op in ('sbrc', 'sbrs'):
                bit = bool(regs[reg(v[0])] & (1 << int(v[1])))
                if bit == (op == 'sbrs'):
                    size = code[pc].size; pc += size; cost = 2 if size == 2 else 3
            elif op == 'rjmp': pc = ins.target; cost = 2
            elif op == 'rcall': calls.append(pc); pc = ins.target; cost = 3
            elif op == 'ret':
                cost = 4
                if calls: pc = calls.pop()
                else:
                    cycles += cost
                    break
            elif op.startswith('br'):
                taken = {'breq': z, 'brne': not z, 'brmi': n, 'brpl': not n,
                         'brcs': c, 'brcc': not c}[op]
                if taken: pc = ins.target; cost = 2
            elif op == 'sbi': edges.append(cycles); cost = 2
            elif op in ('muls', 'mul'):
                x, y = (regs[reg(x)] for x in v)
                if op == 'muls':
                    x = x - 256 if x & 128 else x; y = y - 256 if y & 128 else y
                value = (x * y) & 65535
                regs[0] = value & 255; regs[1] = value >> 8
                z = value == 0; c = bool(value & 32768); cost = 2
            elif op == 'swap':
                r = reg(v[0]); regs[r] = ((regs[r] << 4) | (regs[r] >> 4)) & 255
            elif op in ('asr', 'lsr', 'ror'):
                r = reg(v[0]); old = regs[r]
                value = (old >> 1) | ((old & 128) if op == 'asr' else (128 if c and op == 'ror' else 0))
                regs[r] = value; c = bool(old & 1); z = value == 0; n = bool(value & 128)
            elif op in ('add', 'sub', 'subi', 'cp', 'cpi', 'and', 'andi', 'eor', 'dec', 'inc'):
                r = reg(v[0]); x = regs[r]
                y = 1 if op in ('dec', 'inc') else addr(v[1]) if op in ('subi', 'cpi', 'andi') else regs[reg(v[1])]
                if op in ('sub', 'subi', 'cp', 'cpi', 'dec'): value = x - y
                elif op in ('add', 'inc'): value = x + y
                elif op in ('and', 'andi'): value = x & y
                else: value = x ^ y
                if op in ('sub', 'subi', 'cp', 'cpi'): c = value < 0
                elif op == 'add': c = value > 255
                value &= 255; z = value == 0; n = bool(value & 128)
                if op not in ('cp', 'cpi'): regs[r] = value
            elif op != 'nop': raise AssertionError(('unsupported instruction', ins))
            cycles += cost
        else: raise AssertionError('decoder did not return')
        assert cycles == 224 - (phase == 0), (state, rx, skip, k, head, blocks, phase, cycles)
        assert edges == ([60] if phase == 1 else [127] if phase == 2 else []), edges
        assert regs[16:20] == saved and not data_stack and regs[1] == 0, 'ABI mismatch'
        return mem[0xb3], get('mid_sample')

    count = 0
    for phase, state, rx, skip, k, head, blocks in itertools.product(
            (0, 1, 2), ('idle', 'empty', 'new', 'mid', 'retire', 'retire_plain'),
            ((), (0xa5,), (0xa5, 0x31), (0x31,), (0x31, 0xa5)),
            (128, 255, 0, *range(1, 10)), (1, 2, 9), (0, 25), (1, 2)):
        # Arming and finishing a packet reset k=9. Only payload reception can
        # have a partial block; header/idle states never have k=1 or k=2.
        if skip != 0 and k != 9: continue
        run(phase, state, rx, skip, k, head, blocks)
        count += 1
    def signed(x): return (x + 128) % 256 - 128
    for step, filt, packed, previous in itertools.product(range(1, 32), (0, 1), range(256), (-127, 0, 126)):
        def decode(nibble, prev):
            nibble = nibble - 16 if nibble & 8 else nibble
            return signed(((prev - (prev >> 4)) if filt else 0) + ((nibble * step) >> 1))
        first = decode(packed & 15, previous)
        second = decode(packed >> 4, first)
        actual = run(header=(step << 3) | (filt << 1), packed=packed, previous=previous)
        assert actual == (first + 128, second + 128), (step, filt, packed, previous, actual)
    print(f'Linked coprocessor decoder verified: {count} UART/ring/sync paths at 224 cycles')
    print('  all steps and packed nibbles match BRR4-f01 prediction; ABI and ring writes verified')


if __name__ == '__main__': main()
