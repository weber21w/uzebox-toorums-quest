#!/usr/bin/env python3
"""Verify the Toorum payload packed after the 60 KiB UZE program area."""
from pathlib import Path
import struct
import sys

HEADER_SIZE = 512
PROGRAM_AREA = 61440
DEPENDENCY_OFFSET = HEADER_SIZE + PROGRAM_AREA
DEPENDENCY_LENGTH_OFFSET = 0x195

def fail(msg):
    raise SystemExit("ERROR: " + msg)

def main():
    if len(sys.argv) != 3:
        fail("usage: verify_uze_dependency.py TOORUMQU.UZE TOORUMPK.DAT")
    uze = Path(sys.argv[1])
    dat = Path(sys.argv[2])
    if not uze.is_file(): fail(f"missing UZE: {uze}")
    if not dat.is_file(): fail(f"missing dependency: {dat}")
    raw = uze.read_bytes()
    dep = dat.read_bytes()
    if len(raw) < HEADER_SIZE or raw[:6] != b"UZEBOX": fail("invalid UZE header")
    stored = struct.unpack_from("<I", raw, DEPENDENCY_LENGTH_OFFSET)[0]
    if stored != len(dep): fail(f"dependency length mismatch: header={stored}, payload={len(dep)}")
    expected = DEPENDENCY_OFFSET + len(dep)
    if len(raw) != expected: fail(f"UZE size mismatch: got {len(raw)}, expected {expected}")
    if raw[DEPENDENCY_OFFSET:] != dep: fail(f"embedded payload differs from {dat}")
    print(f"Embedded {dat.name}: {len(dep)} bytes at UZE offset {DEPENDENCY_OFFSET}; verified exact")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
