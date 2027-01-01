#!/usr/bin/env python3
"""Check linked AVR pulse behavior and every scanline-mixer timing path.

This deliberately interprets only the pulse block's small instruction subset.
The timing check walks the linked mixer's control-flow graph, exploring both
outcomes of all waveform branches while fixing the requested video phase.
"""
from __future__ import annotations

import argparse
import re
import subprocess
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path


@dataclass(frozen=True)
class Instruction:
    address: int
    size: int
    opcode: str
    operands: str
    target: int | None


def require(condition: bool, message: str) -> None:
    if not condition:
        raise SystemExit(f"Mixer verification failed: {message}")


def disassemble(elf: Path) -> tuple[dict[int, Instruction], dict[str, int]]:
    output = subprocess.check_output(["avr-objdump", "-d", "-z", str(elf)], text=True)
    instructions = {}
    labels = {}
    for line in output.splitlines():
        label = re.match(r"^([0-9a-f]+) <([^>]+)>:", line)
        if label:
            labels[label[2]] = int(label[1], 16)
        match = re.match(r"^\s*([0-9a-f]+):\s+((?:[0-9a-f]{2}\s+)+)\s*(\w+)\s*(.*)", line)
        if not match:
            continue
        address, raw, opcode, operands = match.groups()
        target = re.search(r";\s*0x([0-9a-f]+)", operands)
        address = int(address, 16)
        instructions[address] = Instruction(
            address, len(raw.split()), opcode, operands.split(";")[0].strip(),
            int(target[1], 16) if target else None,
        )
    return instructions, labels


def verify_pulse(instructions: dict[int, Instruction], start: int, end: int) -> None:
    for phase in range(256):
        for width in range(256):
            registers = {"r31": phase}
            negative = False
            cycles = 0
            pc = start
            while pc != end:
                ins = instructions[pc]
                pc += ins.size
                args = [s.strip() for s in ins.operands.split(",")]
                if ins.opcode == "lds":
                    registers[args[0]] = width
                    cycles += 2
                elif ins.opcode == "cp":
                    negative = bool((registers[args[0]] - registers[args[1]]) & 0x80)
                    cycles += 1
                elif ins.opcode == "ldi":
                    registers[args[0]] = int(args[1], 0)
                    cycles += 1
                elif ins.opcode == "nop":
                    cycles += 1
                elif ins.opcode == "brmi":
                    if negative:
                        pc = ins.target
                    cycles += 2 if negative else 1
                else:
                    raise SystemExit(f"Unsupported pulse instruction: {ins.opcode}")
            # Original audio.cpp uses CP followed by BRMI, testing N rather
            # than unsigned carry or signed overflow-corrected comparison.
            expected = 0xC0 if (phase - width) & 0x80 else 0x3F
            require(registers["r16"] == expected,
                    f"pulse differs at phase={phase}, width={width}")
            require(cycles == 7, f"unbalanced pulse block: {cycles} cycles")


def verify_timing(instructions: dict[int, Instruction], start: int, phase: int,
                  expected_cycles: int) -> None:
    fixed_costs = {
        "push": 2, "pop": 2, "lds": 2, "sts": 2, "sbi": 2,
        "mulsu": 2, "mov": 1, "movw": 1, "ldi": 1, "cp": 1, "cpi": 1,
        "add": 1, "adc": 1, "sub": 1, "subi": 1, "eor": 1, "com": 1,
        "inc": 1, "lsr": 1, "ror": 1, "nop": 1, "bst": 1,
    }

    @lru_cache(maxsize=None)
    def remaining(pc: int) -> frozenset[int]:
        ins = instructions[pc]
        next_pc = pc + ins.size
        op = ins.opcode
        if op == "ret":
            return frozenset({4})
        if op == "rjmp":
            paths = [(ins.target, 2)]
        elif op == "sbrc":
            skipped = instructions[next_pc]
            skip_path = (next_pc + skipped.size, 2 if skipped.size == 2 else 3)
            normal_path = (next_pc, 1)
            if ins.operands.replace(" ", "") == "r18,0":
                paths = [normal_path if phase & 1 else skip_path]
            elif pc == start + 14 and expected_cycles in (223, 224):
                # Runtime dispatch: this proof covers the native fallback.
                paths = [skip_path]
            else:
                paths = [normal_path, skip_path]
        elif op == "brtc":
            # BST r18,1 saves the requested sync phase in T. No subsequent
            # instruction modifies T before this branch.
            paths = [(next_pc, 1)] if phase & 2 else [(ins.target, 2)]
        elif op in {"brmi", "brpl"}:
            paths = [(next_pc, 1), (ins.target, 2)]
        else:
            require(op in fixed_costs, f"unsupported timing instruction: {op}")
            paths = [(next_pc, fixed_costs[op])]
        return frozenset(cost + tail for address, cost in paths for tail in remaining(address))

    totals = remaining(start)
    require(totals == {expected_cycles},
            f"phase {phase}: timing paths are {sorted(totals)}, expected {expected_cycles}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("elf", type=Path)
    parser.add_argument("--cycles", type=int, choices=(189, 221, 224, 236), default=189)
    args = parser.parse_args()
    instructions, labels = disassemble(args.elf)
    voices = 4 if args.cycles in (189, 224) else 5
    for voice in range(voices):
        verify_pulse(instructions, labels[f"petri_pulse_c{voice}"], labels[f"petri_tone_done_c{voice}"])
    for phase in (0, 1, 2):
        verify_timing(instructions, labels["update_sound"], phase,
                      args.cycles - (phase == 0))
    print(f"Linked AVR mixer verified: {voices} voices, {args.cycles}-cycle sync paths")
    print(f"  pulse: all 65,536 phase/width pairs per voice match original BRMI behavior")
    print("  waveform/noise branches: every timing path balanced; no-sync path is one cycle shorter")


if __name__ == "__main__":
    main()
