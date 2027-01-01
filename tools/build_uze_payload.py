#!/usr/bin/env python3
"""Build Toorum's single packrom dependency.

Layout of TOORUMPK.DAT:
  0x00000..0x2CFFF  180 KiB logical game/editor data (8 episode slots)
  0x2D000..0x2D3FF  two writable 512-byte high-score sectors
  0x2D400..         coprocessor VM code/data, padded to a sector boundary

The high-score sectors already exist when packrom creates the UZE, so Petit
FatFs only overwrites allocated sectors and never has to extend the file.
"""
from pathlib import Path
import sys

GAME_DATA_SIZE = 184320      # 0x2d000
SECTOR_SIZE = 512
EPISODES = 8
ENTRIES = 7
ENTRY_SIZE = 10
SCORE_SLOT_SIZE = 128        # four episode tables per sector
SCORE_SECTORS = 2
HIGH_SCORE_OFFSET = GAME_DATA_SIZE
SCORE_STORAGE_SIZE = SECTOR_SIZE * SCORE_SECTORS
PAYLOAD_SIZE = GAME_DATA_SIZE + SCORE_STORAGE_SIZE

# 8 tile/font indices + big-endian score. This is the original Toorum table.
DEFAULT_SCORE_TABLE = bytes([
     1,12, 5, 3, 0, 0, 0, 0,0x0A,0xF0, # ALEC     2800
     3,21,14,14, 9,14, 7, 0,0x0A,0x8C, # CUNNING  2700
     6,12, 5, 3,11,15, 0, 0,0x0A,0x28, # FLECKO   2600
    10,21, 2, 1,20, 9, 1,14,0x09,0xC4, # JUBATIAN 2500
    14, 5, 2,15,19,15,19,15,0x09,0x60, # NEBOSOSO 2400
    14, 9, 3,11, 0, 0, 0, 0,0x08,0xFC, # NICK     2300
    16, 1,21,12, 0, 0, 0, 0,0x08,0x98, # PAUL     2200
])


def make_score_storage() -> bytes:
    if len(DEFAULT_SCORE_TABLE) != ENTRIES * ENTRY_SIZE:
        raise ValueError("default high-score table size mismatch")
    out = bytearray(SCORE_STORAGE_SIZE)
    for ep in range(EPISODES):
        sector = ep >> 2
        slot = ep & 3
        off = sector * SECTOR_SIZE + slot * SCORE_SLOT_SIZE
        out[off:off + len(DEFAULT_SCORE_TABLE)] = DEFAULT_SCORE_TABLE
    for sector in range(SCORE_SECTORS):
        off = sector * SECTOR_SIZE
        out[off + 510:off + 512] = b"TQ"
    return bytes(out)


def main() -> int:
    if len(sys.argv) != 3:
        raise SystemExit("usage: build_uze_payload.py TOORUMSQ.DAT TOORUMPK.DAT")
    src = Path(sys.argv[1])
    dst = Path(sys.argv[2])
    raw = src.read_bytes()
    if len(raw) != GAME_DATA_SIZE:
        raise SystemExit(f"ERROR: {src} must be exactly {GAME_DATA_SIZE} bytes; got {len(raw)}")
    scores = make_score_storage()
    coproc = Path(__file__).resolve().parents[1] / 'audio-coproc'
    vm = (coproc/'player.code.bin').read_bytes() + (coproc/'player.data.bin').read_bytes()
    vm += bytes(-len(vm) % SECTOR_SIZE)
    payload = raw + scores + vm
    if len(payload) != PAYLOAD_SIZE + len(vm):
        raise SystemExit("ERROR: internal payload size mismatch")
    dst.write_bytes(payload)
    print(f"  embedded coprocessor player: {len(vm)} bytes after the score sectors")
    print(f"Built {dst}: {len(raw)} game-data bytes + {len(scores)} preallocated high-score bytes = {len(payload)}")
    print(f"  high-score logical offset: {HIGH_SCORE_OFFSET} (0x{HIGH_SCORE_OFFSET:X})")
    print(f"  score layout: {EPISODES} episode tables, 128-byte slots, 4 per sector")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
