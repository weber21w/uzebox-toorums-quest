#!/usr/bin/env python3
"""Run the generated audio player on a local UzeNet firmware VM/APU."""
import argparse
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--firmware', type=Path, required=True, help='directory containing include/ and src/')
    a = p.parse_args()
    subprocess.run(['python3', str(ROOT/'tools/build_coproc.py')], check=True)
    fw = a.firmware.resolve()
    with tempfile.TemporaryDirectory(prefix='tq-vm-test-') as folder:
        binary = Path(folder)/'test'
        subprocess.run(['cc', '-std=c99', '-O0', '-I'+str(fw/'include'),
                        '-I'+str(ROOT/'audio-coproc'), str(ROOT/'tools/tests/coproc_vm.c'),
                        str(fw/'src/uzenet_coproc.c'), str(fw/'src/uzenet_coproc_cpu.c'),
                        '-lm', '-o', str(binary)], check=True)
        subprocess.run([str(binary), str(ROOT/'audio-coproc/player.code.bin'),
                        str(ROOT/'audio-coproc/player.data.bin')], check=True)

if __name__ == '__main__': main()
