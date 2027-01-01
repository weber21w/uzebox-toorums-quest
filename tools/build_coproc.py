#!/usr/bin/env python3
"""Compile the existing game player/assets for the generic UzeNet audio VM."""
from pathlib import Path
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "audio-coproc"

def clean(path):
    s = path.read_text()
    s = re.sub(r'^#include[^\n]*\n', '', s, flags=re.M)
    s = s.replace('__attribute__((packed))', '')
    s = re.sub(r'^PETRI_CT_ASSERT\([^\n]*\n', '', s, flags=re.M)
    return s

def main():
    prelude = '''#include "vmcc.h"
typedef unsigned char uint8_t;
typedef signed char int8_t;
typedef unsigned short uint16_t;
typedef short int16_t;
typedef unsigned int uint32_t;
typedef int int32_t;
typedef unsigned int uintptr_t;
typedef signed char s8;
typedef unsigned char bool;
#define true 1
#define false 0
#define NULL 0
#define PROGMEM
#define NO_CHANNELS 1
#define PETRI_COPROC 0
#define PETRI_STREAM_SUPPORT 0
#define pgm_read_byte(p) (*(const uint8_t *)(p))
#define pgm_read_word(p) (*(const uint16_t *)(p))
struct PatchStruct { uint8_t type; const void *pcmData; const char *cmdStream; uint16_t loopStart; uint16_t loopEnd; };
'''
    src = prelude + clean(ROOT/'kernel-petri/petriSoundEngine.h')
    src += clean(ROOT/'kernel-petri/petriSoundEngine.c')
    src += clean(ROOT/'data/patches.inc') + clean(ROOT/'data/toorum_song.inc')
    src += (OUT/'player.c').read_text()
    with tempfile.TemporaryDirectory(prefix='tq-vm-') as tmp:
        source = Path(tmp)/'player.c'
        source.write_text(src)
        subprocess.run([sys.executable, str(ROOT/'tools/vmcc/vmcc.py'), str(source),
                        '-o', str(OUT/'player'), '--entry', 'main', '--entry', 'vm_apu_tick', '--stack', '1024'], check=True)

if __name__ == '__main__':
    main()
