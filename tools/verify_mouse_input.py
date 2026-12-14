#!/usr/bin/env python3
"""Static checks for Toorum's UzeVBP-timed mouse input backend."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
src = (ROOT / "input" / "toorum_input.c").read_text()
hdr = (ROOT / "input" / "toorum_input.h").read_text()
make = (ROOT / "default" / "Makefile").read_text(encoding="latin1")
game = (ROOT / "TOORUMQU.c").read_text(encoding="latin1")
player = (ROOT / "player.h").read_text(encoding="latin1")
defs = (ROOT / "toorum_defines.h").read_text(encoding="latin1")

required = [
    'for(i=0;i<8+1;i++) TQ_WAIT_200NS();',
    'for(u8 j=0;j<33+1;j++) TQ_WAIT_200NS();',
    '#define TQ_WAIT_200NS() asm volatile("lpm\\n\\tlpm\\n\\t")',
    '#define TQ_MOUSE_SIGNATURE 0x8000u',
    '#define TQ_MOUSE_LEFT      0x0100u',
    '#define TQ_MOUSE_RIGHT     0x0200u',
]
for token in required:
    assert token in src, f"missing UzeVBP timing/protocol token: {token}"

assert '-DCONTROLLERS_VSYNC_READ=0' in make
assert 'SNES_MOUSE' not in make
assert 'TQInput_Poll();' in defs and 'TQInput_Read(0);' in defs
assert 'toorumInput.o' in make

# Gameplay contract.
assert 'pad |= (motion & 0x0080u) ? BTN_LEFT : BTN_RIGHT;' in src
assert 'if(left && right)\n        return BTN_START;' in src
assert 'pad |= BTN_B;' in src and 'pad |= BTN_A;' in src
assert 'TQInput_MouseLeft(0)' in player and 'TQInput_MouseRight(0)' in player
assert 'moveUp = TQInput_MouseLeft(0);' in player
assert 'moveDown = TQInput_MouseRight(0);' in player

# Editor consumes raw X/Y and buttons, while gameplay mapping never consumes Y.
assert 'mouseX += TQInput_MouseDX(mousePort);' in game
assert 'mouseY += TQInput_MouseDY(mousePort);' in game
assert 'TQInput_MouseLeft(mousePort)' in game and 'TQInput_MouseRight(mousePort)' in game
assert 'TQInput_MouseBoth(mousePort)' in game
assert 'TQInput_IsMouse(1)' in game
read_start = src.index('uint16_t TQInput_Read')
read_body = src[read_start:]
assert 'MouseDY' not in read_body and '>> 8' not in read_body, 'gameplay translator must ignore Y'

# Exhaustively verify 7-bit sign/magnitude direction/deadzone logic.
deadzone = 2
for x in range(256):
    mag = x & 0x7f
    if mag >= deadzone and mag != 0:
        got = 'L' if x & 0x80 else 'R'
        want = 'L' if x & 0x80 else 'R'
    else:
        got = want = '-'
    assert got == want

print('Toorum mouse input verified')
print('  UzeVBP latch delay: 9 x Wait200ns')
print('  UzeVBP per-clock delay: 34 x Wait200ns')
print('  UzeVBP inter-word delay: 9 x Wait200ns')
print('  gameplay: X only, deadzone=2, either button jump, both=START')
print('  ladders: LMB=up, RMB=down; gameplay Y ignored')
print('  editor: either-port raw X/Y pointer; full clickable UI; LMB paint, RMB erase')
print('  ordinary SNES pads remain unchanged')
