#!/usr/bin/env python3
"""Recover, rebuild and verify Toorum's Quest graphics/music source assets.

Recovered PNGs use palette index == Uzebox RGB332 byte, so round-tripping the
images does not lose any pixel information. Recovered MIDI uses a 225 BPM,
960 PPQ grid: one Uzebox 60 Hz frame is exactly 60 MIDI ticks.
"""
from __future__ import annotations

import argparse
import math
import re
import struct
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

try:
    from PIL import Image
except ImportError as exc:
    raise SystemExit("Pillow is required (python3-pil / pip install Pillow)") from exc

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
PNG_DIR = DATA / "png"
MIDI_DIR = DATA / "midi"
MIDICONV_DIR = DATA / "midiconv-output"
DEFAULT_DIR = ROOT / "default"
TITLE_SD_OFFSET = 0x40B0
TITLE_W_TILES = 30
TITLE_H_TILES = 26
RAM_TILES_COUNT = 36
SD_STRIP_GRAPHICS = (
    ("intro_frame0", 0x0200, 3),
    ("intro_frame1", 0x0BA0, 3),
    ("intro_frame2", 0x1400, 3),
    ("intro_frame3", 0x1C90, 3),
    ("intro_frame4", 0x2470, 3),
    ("tesseract",    0x2CA0, 6),
    ("quantum_monkey", 0x3670, 6),
)
TICKS_PER_FRAME = 60
MIDI_PPQ = 960
MIDI_TEMPO_US = 266667  # 225 BPM, rounded to the nearest integer microsecond/qn.


@dataclass
class RawEvent:
    frame: int
    kind: str
    status: int = 0
    a: int = 0
    b: int = 0
    data: bytes = b""


def rgb332_palette() -> list[int]:
    pal: list[int] = []
    for v in range(256):
        r = ((v >> 5) & 7) * 255 // 7
        g = ((v >> 2) & 7) * 255 // 7
        b = (v & 3) * 255 // 3
        pal.extend((r, g, b))
    return pal


PALETTE = rgb332_palette()


def strip_c_comments(text: str) -> str:
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    text = re.sub(r"//.*", "", text)
    return text


def parse_first_c_array(path: Path) -> bytes:
    text = strip_c_comments(path.read_text())
    match = re.search(r"\{(.*?)\}", text, flags=re.S)
    if not match:
        raise ValueError(f"no C initializer found in {path}")
    vals = re.findall(r"0x([0-9A-Fa-f]{1,2})", match.group(1))
    return bytes(int(x, 16) for x in vals)


def parse_loose_hex(path: Path) -> bytes:
    text = strip_c_comments(path.read_text())
    vals = re.findall(r"0x([0-9A-Fa-f]{1,2})", text)
    return bytes(int(x, 16) for x in vals)


def parse_original_title() -> tuple[bytes, list[bytes]]:
    """Read the legacy title.inc, including SD-only data left in comments."""
    path = DATA / "title.inc"
    text = path.read_text()
    m = re.search(
        r"const\s+char\s+title_map\[\].*?\{\s*/\*(.*?)\*/\s*\};",
        text,
        flags=re.S,
    )
    if not m:
        raise ValueError("legacy title map comment not found; use title.png after cleanup")
    nums = [int(x) for x in re.findall(r"(?<![A-Za-z0-9_])\d+", m.group(1))]
    if nums[:2] != [TITLE_W_TILES, TITLE_H_TILES]:
        raise ValueError(f"unexpected title dimensions: {nums[:2]}")
    tilemap = bytes(nums[2:])
    if len(tilemap) != TITLE_W_TILES * TITLE_H_TILES:
        raise ValueError(f"title map has {len(tilemap)} cells")
    all_hex = bytes(int(x, 16) for x in re.findall(r"0x([0-9A-Fa-f]{2})", text))
    if len(all_hex) % 64:
        raise ValueError("title tile data is not a whole number of 8x8 tiles")
    tiles = [all_hex[i : i + 64] for i in range(0, len(all_hex), 64)]
    if max(tilemap) >= len(tiles):
        raise ValueError("title map references a missing tile")
    return tilemap, tiles


def choose_atlas_grid(count: int) -> tuple[int, int]:
    if count <= 0:
        return 1, 1
    best = (count, 1)
    best_score = count
    for h in range(1, int(math.sqrt(count)) + 1):
        if count % h == 0:
            w = count // h
            score = abs(w - h)
            if score < best_score:
                best = (max(w, h), min(w, h))
                best_score = score
    return best


def write_indexed(path: Path, width: int, height: int, pixels: bytes) -> None:
    if len(pixels) != width * height:
        raise ValueError(f"pixel count mismatch for {path}")
    img = Image.frombytes("P", (width, height), pixels)
    img.putpalette(PALETTE)
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path, optimize=False)


def write_tile_atlas(path: Path, tiles: list[bytes]) -> None:
    cols, rows = choose_atlas_grid(len(tiles))
    pixels = bytearray(cols * 8 * rows * 8)
    for n, tile in enumerate(tiles):
        if len(tile) != 64:
            raise ValueError(f"bad tile {n} in {path}")
        tx = (n % cols) * 8
        ty = (n // cols) * 8
        for y in range(8):
            off = (ty + y) * (cols * 8) + tx
            pixels[off : off + 8] = tile[y * 8 : y * 8 + 8]
    write_indexed(path, cols * 8, rows * 8, bytes(pixels))


def tiled_screen(tilemap: bytes, tiles: list[bytes], width_tiles: int, height_tiles: int) -> bytes:
    if len(tilemap) != width_tiles * height_tiles:
        raise ValueError("tile map dimensions do not match its byte count")
    width = width_tiles * 8
    out = bytearray(width * height_tiles * 8)
    for cy in range(height_tiles):
        for cx in range(width_tiles):
            idx = tilemap[cy * width_tiles + cx]
            if idx >= len(tiles):
                raise ValueError(f"tile map references missing tile {idx}")
            tile = tiles[idx]
            for py in range(8):
                dst = (cy * 8 + py) * width + cx * 8
                out[dst : dst + 8] = tile[py * 8 : py * 8 + 8]
    return bytes(out)


def title_screen(tilemap: bytes, tiles: list[bytes]) -> bytes:
    return tiled_screen(tilemap, tiles, TITLE_W_TILES, TITLE_H_TILES)


def read_sd_strip(dat: bytes, offset: int, rows: int, flash_blank: bytes) -> bytes:
    map_len = rows * TITLE_W_TILES
    tilemap = dat[offset : offset + map_len]
    raw_tiles = dat[offset + map_len : offset + map_len + RAM_TILES_COUNT * 64]
    if len(tilemap) != map_len or len(raw_tiles) != RAM_TILES_COUNT * 64:
        raise ValueError(f"truncated SD graphic at 0x{offset:04X}")
    ram = [raw_tiles[i : i + 64] for i in range(0, len(raw_tiles), 64)]
    # VRAM tile index 36 is the first flash tile; during the intro the flash
    # table is font_tiles, whose first tile is the blank tile.
    table = ram + [flash_blank]
    if tilemap and max(tilemap) > RAM_TILES_COUNT:
        raise ValueError(f"SD graphic at 0x{offset:04X} uses unsupported tile index")
    return tiled_screen(tilemap, table, TITLE_W_TILES, rows)


def encode_sd_strip(path: Path, rows: int, flash_blank: bytes) -> tuple[bytes, list[bytes]]:
    w, h, pix = read_png_indices(path)
    if (w, h) != (TITLE_W_TILES * 8, rows * 8):
        raise ValueError(f"{path.name} must be {TITLE_W_TILES*8}x{rows*8}, got {w}x{h}")
    ids: dict[bytes, int] = {}
    unique: list[bytes] = []
    tilemap = bytearray()
    for ty in range(rows):
        for tx in range(TITLE_W_TILES):
            tile = bytearray()
            for py in range(8):
                off = (ty * 8 + py) * w + tx * 8
                tile.extend(pix[off : off + 8])
            t = bytes(tile)
            # Reserve tile index 36 for font tile 0, matching Mode 3's RAM/flash
            # boundary and allowing the 37-pattern monkey logo to fit exactly.
            if t == flash_blank:
                idx = RAM_TILES_COUNT
            else:
                idx = ids.get(t, -1)
                if idx < 0:
                    idx = len(unique)
                    if idx >= RAM_TILES_COUNT:
                        raise ValueError(f"{path.name} needs more than {RAM_TILES_COUNT} RAM tiles plus the flash blank")
                    ids[t] = idx
                    unique.append(t)
            tilemap.append(idx)
    return bytes(tilemap), unique


def read_png_indices(path: Path) -> tuple[int, int, bytes]:
    img = Image.open(path)
    w, h = img.size
    if img.mode == "P":
        return w, h, img.tobytes()
    rgb = img.convert("RGB")
    raw = rgb.tobytes()
    out = bytearray()
    for i in range(0, len(raw), 3):
        r, g, b = raw[i : i + 3]
        rr = int(round(r * 7 / 255)) & 7
        gg = int(round(g * 7 / 255)) & 7
        bb = int(round(b * 3 / 255)) & 3
        out.append((rr << 5) | (gg << 2) | bb)
    return w, h, bytes(out)


def atlas_to_tiles(path: Path) -> list[bytes]:
    w, h, pix = read_png_indices(path)
    if w % 8 or h % 8:
        raise ValueError(f"{path} dimensions must be multiples of 8")
    tiles: list[bytes] = []
    for ty in range(0, h, 8):
        for tx in range(0, w, 8):
            tile = bytearray()
            for y in range(8):
                off = (ty + y) * w + tx
                tile.extend(pix[off : off + 8])
            tiles.append(bytes(tile))
    return tiles


def dedupe_title_png(path: Path) -> tuple[bytes, list[bytes]]:
    w, h, pix = read_png_indices(path)
    if (w, h) != (TITLE_W_TILES * 8, TITLE_H_TILES * 8):
        raise ValueError(f"title.png must be 240x208, got {w}x{h}")
    unique: list[bytes] = []
    ids: dict[bytes, int] = {}
    tilemap = bytearray()
    for ty in range(0, h, 8):
        for tx in range(0, w, 8):
            tile = bytearray()
            for py in range(8):
                off = (ty + py) * w + tx
                tile.extend(pix[off : off + 8])
            t = bytes(tile)
            idx = ids.get(t)
            if idx is None:
                idx = len(unique)
                if idx > 255:
                    raise ValueError("title.png has more than 256 unique tiles")
                ids[t] = idx
                unique.append(t)
            tilemap.append(idx)
    return bytes(tilemap), unique


def format_hex_bytes(data: bytes, per_line: int = 8, indent: str = "  ") -> str:
    lines = []
    for i in range(0, len(data), per_line):
        chunk = data[i : i + per_line]
        lines.append(indent + ",".join(f"0x{x:02X}" for x in chunk) + ",")
    return "\n".join(lines)


def write_graphics_incs() -> None:
    specs = [
        ("font", "font_tiles", True),
        ("tiles", None, False),
        ("border", None, False),
        ("hud", None, False),
        ("sprites", "sprite_tiles", True),
    ]
    for name, symbol, wrapped in specs:
        tiles = atlas_to_tiles(PNG_DIR / f"{name}.png")
        data = b"".join(tiles)
        path = DATA / f"{name}.inc"
        if name == "font":
            body = (
                "// Generated by tools/rebuild_assets.py from data/png/font.png.\n"
                "const char font_tiles[] PROGMEM ={\n"
                + format_hex_bytes(data)
                + "\n\n"
                '#include "tiles.inc"\n'
                '#include "border.inc"\n'
                '#include "hud.inc"\n'
                "};\n"
            )
        elif wrapped:
            body = (
                f"// Generated by tools/rebuild_assets.py from data/png/{name}.png.\n"
                f"const char {symbol}[] PROGMEM ={{\n"
                + format_hex_bytes(data)
                + "\n};\n"
            )
        else:
            body = (
                f"// Generated by tools/rebuild_assets.py from data/png/{name}.png.\n"
                + format_hex_bytes(data)
                + "\n"
            )
        path.write_text(body)

    tilemap, tiles = dedupe_title_png(PNG_DIR / "title.png")
    if len(tiles) < RAM_TILES_COUNT:
        raise ValueError("title has fewer tiles than RAM_TILES_COUNT")
    live = b"".join(tiles[RAM_TILES_COUNT:])
    title_text = (
        "// Generated by tools/rebuild_assets.py from data/png/title.png.\n"
        "// The 30x26 tilemap and first 36 tiles live in TOORUMSQ.DAT at 0x40B0.\n"
        "const char title_map[] PROGMEM = {};\n\n"
        "const char title_tiles[] PROGMEM ={\n"
        + format_hex_bytes(live)
        + "\n};\n"
    )
    (DATA / "title.inc").write_text(title_text)

    dat_path = DEFAULT_DIR / "TOORUMSQ.DAT"
    dat = bytearray(dat_path.read_bytes())
    flash_blank = atlas_to_tiles(PNG_DIR / "font.png")[0]

    # Repack the SD-only intro/logo strips from their recovered full-screen PNGs.
    # Only bytes actually needed by each map are replaced; the historical gaps
    # remain untouched because RamifyScreen may read through them into unused
    # RAM-tile slots.
    next_offsets = [x[1] for x in SD_STRIP_GRAPHICS[1:]] + [TITLE_SD_OFFSET]
    for (name, offset, rows), next_offset in zip(SD_STRIP_GRAPHICS, next_offsets):
        strip_map, strip_tiles = encode_sd_strip(PNG_DIR / f"{name}.png", rows, flash_blank)
        payload = strip_map + b"".join(strip_tiles)
        if offset + len(payload) > next_offset:
            raise ValueError(f"{name}.png does not fit its SD slot")
        dat[offset : offset + len(payload)] = payload

    needed = TITLE_SD_OFFSET + len(tilemap) + RAM_TILES_COUNT * 64
    if len(dat) < needed:
        raise ValueError("TOORUMSQ.DAT is too small for title patch")
    dat[TITLE_SD_OFFSET : TITLE_SD_OFFSET + len(tilemap)] = tilemap
    t0 = TITLE_SD_OFFSET + len(tilemap)
    dat[t0 : t0 + RAM_TILES_COUNT * 64] = b"".join(tiles[:RAM_TILES_COUNT])
    dat_path.write_bytes(dat)


def read_vlq(data: bytes, pos: int) -> tuple[int, int]:
    value = 0
    while True:
        if pos >= len(data):
            raise ValueError("truncated VLQ")
        c = data[pos]
        pos += 1
        value = (value << 7) | (c & 0x7F)
        if not (c & 0x80):
            return value, pos


def write_vlq(value: int) -> bytes:
    if value < 0:
        raise ValueError("negative VLQ")
    buf = [value & 0x7F]
    value >>= 7
    while value:
        buf.append(0x80 | (value & 0x7F))
        value >>= 7
    return bytes(reversed(buf))


def parse_raw_midiconv(data: bytes) -> list[RawEvent]:
    events: list[RawEvent] = []
    pos = 0
    frame = 0
    running = 0
    while pos < len(data):
        delta, pos = read_vlq(data, pos)
        frame += delta
        if pos >= len(data):
            raise ValueError("raw MIDI ends after delta")
        first = data[pos]
        pos += 1
        if first == 0xFF:
            if pos >= len(data):
                raise ValueError("truncated meta")
            typ = data[pos]
            pos += 1
            length, pos = read_vlq(data, pos)
            payload = data[pos : pos + length]
            if len(payload) != length:
                raise ValueError("truncated meta payload")
            pos += length
            if typ == 0x2F:
                events.append(RawEvent(frame, "eot", data=payload))
                break
            events.append(RawEvent(frame, "meta", a=typ, data=payload))
            continue

        if first & 0x80:
            status = first
            running = status
            if pos >= len(data):
                raise ValueError("truncated channel event")
            a = data[pos]
            pos += 1
        else:
            if not running:
                raise ValueError("running status without a status byte")
            status = running
            a = first
        typ = status & 0xF0
        if typ in (0x80, 0x90, 0xA0, 0xB0, 0xE0):
            if pos >= len(data):
                raise ValueError("truncated two-data-byte event")
            b = data[pos]
            pos += 1
        elif typ in (0xC0, 0xD0):
            b = 0
        else:
            raise ValueError(f"unsupported raw status 0x{status:02X}")
        events.append(RawEvent(frame, "channel", status=status, a=a, b=b))
    return events


def midi_track_from_raw(events: list[RawEvent], monophonic_cleanup: bool = True) -> bytes:
    out = bytearray()
    out += write_vlq(0) + b"\xFF\x51\x03" + MIDI_TEMPO_US.to_bytes(3, "big")
    last_tick = 0
    active: list[int | None] = [None] * 16
    for ev in events:
        tick = ev.frame * TICKS_PER_FRAME
        delta = tick - last_tick
        if delta < 0:
            raise ValueError("events are not sorted")
        if ev.kind == "channel":
            typ = ev.status & 0xF0
            ch = ev.status & 0x0F
            if typ == 0x90 and ev.b > 0 and monophonic_cleanup and active[ch] is not None:
                out += write_vlq(delta) + bytes((0x90 | ch, active[ch], 0))
                delta = 0
                last_tick = tick
                active[ch] = None
            out += write_vlq(delta) + bytes((ev.status, ev.a))
            if typ not in (0xC0, 0xD0):
                out.append(ev.b)
            last_tick = tick
            if typ == 0x90:
                if ev.b:
                    active[ch] = ev.a
                elif active[ch] == ev.a:
                    active[ch] = None
            elif typ == 0x80 and active[ch] == ev.a:
                active[ch] = None
        elif ev.kind == "meta":
            out += write_vlq(delta) + b"\xFF" + bytes((ev.a,)) + write_vlq(len(ev.data)) + ev.data
            last_tick = tick
        elif ev.kind == "eot":
            out += write_vlq(delta) + b"\xFF\x2F\x00"
            last_tick = tick
            return bytes(out)
    out += b"\x00\xFF\x2F\x00"
    return bytes(out)


def raw_inc_to_midi(inc_path: Path, midi_path: Path) -> None:
    raw = parse_first_c_array(inc_path)
    events = parse_raw_midiconv(raw)
    track = midi_track_from_raw(events, monophonic_cleanup=True)
    header = b"MThd" + struct.pack(">IHHH", 6, 0, 1, MIDI_PPQ)
    blob = header + b"MTrk" + struct.pack(">I", len(track)) + track
    midi_path.parent.mkdir(parents=True, exist_ok=True)
    midi_path.write_bytes(blob)


def parse_midi_type0(path: Path) -> tuple[int, list[tuple[int, str, int, int, int, bytes]]]:
    data = path.read_bytes()
    if data[:4] != b"MThd" or len(data) < 14:
        raise ValueError(f"{path}: bad MIDI header")
    hlen = int.from_bytes(data[4:8], "big")
    fmt, ntrks, division = struct.unpack(">HHH", data[8:14])
    if fmt != 0 or ntrks != 1 or division & 0x8000:
        raise ValueError(f"{path}: expected MIDI type 0 with PPQ timing")
    pos = 8 + hlen
    if data[pos : pos + 4] != b"MTrk":
        raise ValueError(f"{path}: missing track")
    length = int.from_bytes(data[pos + 4 : pos + 8], "big")
    tr = data[pos + 8 : pos + 8 + length]
    if len(tr) != length:
        raise ValueError(f"{path}: truncated track")
    p = 0
    tick = 0
    running = 0
    events: list[tuple[int, str, int, int, int, bytes]] = []
    while p < len(tr):
        delta, p = read_vlq(tr, p)
        tick += delta
        if p >= len(tr):
            raise ValueError("truncated MIDI event")
        first = tr[p]
        p += 1
        if first == 0xFF:
            if p >= len(tr):
                raise ValueError("truncated MIDI meta")
            typ = tr[p]
            p += 1
            ln, p = read_vlq(tr, p)
            payload = tr[p : p + ln]
            p += ln
            events.append((tick, "meta", typ, 0, 0, payload))
            if typ == 0x2F:
                break
            continue
        if first in (0xF0, 0xF7):
            ln, p = read_vlq(tr, p)
            p += ln
            continue
        if first & 0x80:
            status = first
            running = status
            if p >= len(tr):
                raise ValueError("truncated MIDI channel event")
            a = tr[p]
            p += 1
        else:
            status = running
            a = first
            if not status:
                raise ValueError("MIDI running status without status")
        typ = status & 0xF0
        if typ in (0xC0, 0xD0):
            b = 0
        else:
            if p >= len(tr):
                raise ValueError("truncated MIDI event data")
            b = tr[p]
            p += 1
        events.append((tick, "channel", status, a, b, b""))
    return division, events


def midi_to_raw_bytes(midi_path: Path) -> bytes:
    division, events = parse_midi_type0(midi_path)
    if division % 16:
        raise ValueError(f"PPQ {division} does not divide cleanly into 60 Hz frames at 225 BPM")
    ticks_per_frame = division // 16
    selected: list[RawEvent] = []
    for tick, kind, a, b, c, payload in events:
        frame_f = tick / ticks_per_frame
        frame = int(round(frame_f))
        if abs(frame_f - frame) > 1e-9:
            raise ValueError(f"event at tick {tick} is not on a 60 Hz frame boundary")
        if kind == "meta":
            typ = a
            if typ == 0x51:  # tempo is fixed by the 60 Hz conversion, not part of midiconv stream
                continue
            if typ == 0x2F:
                selected.append(RawEvent(frame, "eot"))
                break
            if typ == 0x06 and payload[:1] in (b"S", b"E"):
                selected.append(RawEvent(frame, "meta", a=typ, data=payload[:1]))
            continue
        status = a
        typ = status & 0xF0
        # The project uses mconvert filter 255, which discards all note-offs.
        # Recovered MIDI adds synthetic note-offs for normal DAW playback; omit
        # those again so MIDI -> midiconv returns to the compact source stream.
        if typ == 0x80 or (typ == 0x90 and c == 0):
            continue
        if typ in (0x90, 0xB0, 0xC0):
            selected.append(RawEvent(frame, "channel", status=status, a=b, b=c))

    if not selected or selected[-1].kind != "eot":
        end_frame = selected[-1].frame if selected else 0
        selected.append(RawEvent(end_frame, "eot"))

    raw = bytearray()
    prev_frame = 0
    running_status = 0
    for ev in selected:
        raw += write_vlq(ev.frame - prev_frame)
        prev_frame = ev.frame
        if ev.kind == "channel":
            if ev.status != running_status:
                raw.append(ev.status)
                running_status = ev.status
            raw.append(ev.a)
            if (ev.status & 0xF0) not in (0xC0, 0xD0):
                raw.append(ev.b)
        elif ev.kind == "meta":
            raw += b"\xFF" + bytes((ev.a,)) + write_vlq(len(ev.data)) + ev.data
        elif ev.kind == "eot":
            raw += b"\xFF\x2F\x00"
    return bytes(raw)


def midi_to_raw_inc(midi_path: Path, inc_path: Path, symbol: str) -> None:
    raw = midi_to_raw_bytes(midi_path)
    text = (
        f"// Generated by tools/rebuild_assets.py from data/midi/{midi_path.name}.\n"
        "// Timing grid: 225 BPM, 960 PPQ, 60 ticks per 60 Hz game frame.\n"
        f"const char {symbol}[] PROGMEM = {{\n"
        + format_hex_bytes(raw, per_line=16)
        + "\n};\n"
    )
    inc_path.parent.mkdir(parents=True, exist_ok=True)
    inc_path.write_text(text)


def mconvert_compress(raw: bytes, filter_flags: int = 255) -> bytes:
    """Mirror the mconvert C-array compressor for the MIDI subset this game uses."""
    FILTER_CHANNEL_VOLUME = 1
    FILTER_EXPRESSION = 2
    FILTER_TREMOLO_VOLUME = 4
    FILTER_TREMOLO_RATE = 8
    FILTER_NOTE_OFF = 16
    pos = 0
    first_delta, pos = read_vlq(raw, pos)
    if first_delta != 0:
        raise ValueError("mconvert expects initial delta 0")
    out = bytearray()
    last_status = 0
    found_end = False
    while pos < len(raw):
        c1 = raw[pos]
        pos += 1
        if c1 == 0xFF:
            typ = raw[pos]
            pos += 1
            length, pos = read_vlq(raw, pos)
            payload = raw[pos : pos + length]
            pos += length
            if typ == 0x2F:
                out.append(0xC2)
                found_end = True
                break
            if typ == 0x06 and payload[:1] == b"S":
                out.append(0xC1)
            elif typ == 0x06 and payload[:1] == b"E":
                out.append(0xC0)
                found_end = True
                break
            else:
                raise ValueError(f"mconvert-incompatible meta 0x{typ:02X}")
        else:
            if c1 & 0x80:
                last_status = c1
                c1 = raw[pos]
                pos += 1
            if not last_status:
                raise ValueError("running status before status")
            channel = last_status & 0x0F
            if channel > 4:
                raise ValueError(f"mconvert channel {channel} > 4")
            typ = last_status & 0xF0
            if typ == 0x90:
                c2 = raw[pos]
                pos += 1
                vol6 = c2 >> 1
                if vol6 or not (filter_flags & FILTER_NOTE_OFF):
                    out.append((channel << 5) | (vol6 & 0x1F))
                    out.append(((vol6 & 0x20) << 2) | (c1 & 0x7F))
            elif typ == 0xB0:
                c2 = raw[pos]
                pos += 1
                opcode = None
                if c1 == 0x07 and not (filter_flags & FILTER_CHANNEL_VOLUME):
                    opcode = 0xE0 | channel
                elif c1 == 0x0B and not (filter_flags & FILTER_EXPRESSION):
                    opcode = 0xE8 | channel
                elif c1 == 0x5C and not (filter_flags & FILTER_TREMOLO_VOLUME):
                    opcode = 0xF0 | channel
                elif c1 == 0x64 and not (filter_flags & FILTER_TREMOLO_RATE):
                    opcode = 0xF8 | channel
                elif c1 not in (0x07, 0x0B, 0x5C, 0x64):
                    raise ValueError(f"unsupported mconvert controller {c1}")
                if opcode is not None:
                    out.extend((opcode, c2))
            elif typ == 0xC0:
                out.extend((0xA0 | channel, c1))
            else:
                raise ValueError(f"mconvert-incompatible status 0x{last_status:02X}")

        delta, pos = read_vlq(raw, pos)
        while delta:
            if delta < 8:
                out.append(0xC3 | (((delta - 1) & 7) << 2))
                delta = 0
            else:
                out.append(0xDF)
                if delta > 254:
                    out.append(0xFF)
                    delta -= 254
                else:
                    out.append(delta & 0xFF)
                    delta = 0
    if not found_end:
        raise ValueError("mconvert stream had no song/loop end")
    return bytes(out)


def write_music_compressed_from_raw() -> None:
    raw = parse_first_c_array(MIDICONV_DIR / "song1.inc")
    comp = mconvert_compress(raw, 255)
    text = (
        "const char song1[] PROGMEM = {/* ../data/midiconv-output/song1.inc */\n"
        + format_hex_bytes(comp, per_line=16, indent="")
        + f"\n}};/* {len(comp)} bytes total */\n"
    )
    (DATA / "music-compressed.inc").write_text(text)


def recover_assets() -> None:
    PNG_DIR.mkdir(parents=True, exist_ok=True)
    MIDI_DIR.mkdir(parents=True, exist_ok=True)
    for name in ("font", "tiles", "border", "hud", "sprites"):
        data = parse_loose_hex(DATA / f"{name}.inc")
        if len(data) % 64:
            raise ValueError(f"{name}.inc is not a whole number of tiles")
        tiles = [data[i : i + 64] for i in range(0, len(data), 64)]
        write_tile_atlas(PNG_DIR / f"{name}.png", tiles)

    dat = (DEFAULT_DIR / "TOORUMSQ.DAT").read_bytes()
    flash_blank = atlas_to_tiles(PNG_DIR / "font.png")[0]
    for name, offset, rows in SD_STRIP_GRAPHICS:
        write_indexed(
            PNG_DIR / f"{name}.png",
            TITLE_W_TILES * 8,
            rows * 8,
            read_sd_strip(dat, offset, rows, flash_blank),
        )

    try:
        tilemap, tiles = parse_original_title()
    except ValueError:
        # Cleaned projects already have title.png as source; do not overwrite it.
        tilemap = b""
        tiles = []
    if tilemap:
        write_indexed(
            PNG_DIR / "title.png",
            TITLE_W_TILES * 8,
            TITLE_H_TILES * 8,
            title_screen(tilemap, tiles),
        )

    for song in ("song1", "song2"):
        src = MIDICONV_DIR / f"{song}.inc"
        if src.exists():
            raw_inc_to_midi(src, MIDI_DIR / f"{song}.mid")


def verify_assets() -> list[str]:
    report: list[str] = []
    for name in ("font", "tiles", "border", "hud", "sprites"):
        inc = parse_loose_hex(DATA / f"{name}.inc")
        png = b"".join(atlas_to_tiles(PNG_DIR / f"{name}.png"))
        if inc != png:
            raise ValueError(f"{name}.png does not round-trip to {name}.inc")
        report.append(f"{name}: {len(inc)//64} tiles exact")

    tilemap, tiles = dedupe_title_png(PNG_DIR / "title.png")
    if len(tiles) > 256:
        raise ValueError("title exceeds 256 unique tiles")
    dat = (DEFAULT_DIR / "TOORUMSQ.DAT").read_bytes()
    flash_blank = atlas_to_tiles(PNG_DIR / "font.png")[0]
    for name, offset, rows in SD_STRIP_GRAPHICS:
        w, h, pix = read_png_indices(PNG_DIR / f"{name}.png")
        if (w, h) != (TITLE_W_TILES * 8, rows * 8):
            raise ValueError(f"{name}.png has wrong dimensions")
        rendered = read_sd_strip(dat, offset, rows, flash_blank)
        if rendered != pix:
            raise ValueError(f"{name}.png does not match its TOORUMSQ.DAT rendering")
        report.append(f"{name}: {w}x{h} SD graphic exact")

    if dat[TITLE_SD_OFFSET : TITLE_SD_OFFSET + len(tilemap)] != tilemap:
        raise ValueError("TOORUMSQ.DAT title map does not match title.png")
    p = TITLE_SD_OFFSET + len(tilemap)
    if dat[p : p + RAM_TILES_COUNT * 64] != b"".join(tiles[:RAM_TILES_COUNT]):
        raise ValueError("TOORUMSQ.DAT title RAM tiles do not match title.png")
    # Select title_tiles explicitly because title_map is intentionally empty in flash.
    text = strip_c_comments((DATA / "title.inc").read_text())
    m = re.search(r"title_tiles\[\].*?\{(.*?)\}", text, re.S)
    if not m:
        raise ValueError("title_tiles array not found")
    live = bytes(int(x, 16) for x in re.findall(r"0x([0-9A-Fa-f]{1,2})", m.group(1)))
    expected_live = b"".join(tiles[RAM_TILES_COUNT:])
    if live != expected_live:
        raise ValueError("title.inc flash tiles do not match deduplicated title.png")
    report.append(f"title: {len(tiles)} unique tiles; {len(tiles)-RAM_TILES_COUNT} in flash")

    for song in ("song1", "song2"):
        inc = MIDICONV_DIR / f"{song}.inc"
        mid = MIDI_DIR / f"{song}.mid"
        if inc.exists() and mid.exists():
            division, events = parse_midi_type0(mid)
            if division != MIDI_PPQ:
                raise ValueError(f"{song}.mid PPQ changed")
            if not any(k == "meta" and a == 0x2F for _, k, a, _, _, _ in events):
                raise ValueError(f"{song}.mid has no End-of-Track")
            raw_from_midi = midi_to_raw_bytes(mid)
            raw_from_inc = parse_first_c_array(inc)
            if raw_from_midi != raw_from_inc:
                raise ValueError(f"{song}.mid does not reproduce {song}.inc exactly")
            report.append(f"{song}: exact raw MIDI round-trip ({len(raw_from_inc)} bytes), PPQ {division}")

    raw = parse_first_c_array(MIDICONV_DIR / "song1.inc")
    expected = parse_first_c_array(DATA / "music-compressed.inc")
    got = mconvert_compress(raw, 255)
    if got != expected:
        raise ValueError("song1.inc does not reproduce music-compressed.inc")
    report.append(f"music: mconvert-equivalent stream exact ({len(got)} bytes)")
    return report


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("recover", help="recover PNG and MIDI source assets from current .inc files")
    sub.add_parser("graphics", help="rebuild graphics .inc files and title SD payload from PNGs")
    sub.add_parser("midi", help="rebuild song1.inc from the recovered MIDI source")
    sub.add_parser("music", help="rebuild song1.inc and compressed music using the built-in mconvert verifier")
    sub.add_parser("verify", help="verify PNG/MIDI/build-data round trips")
    args = ap.parse_args()

    if args.cmd == "recover":
        recover_assets()
    elif args.cmd == "graphics":
        write_graphics_incs()
    elif args.cmd == "midi":
        for song in ("song1", "song2"):
            midi_to_raw_inc(MIDI_DIR / f"{song}.mid", MIDICONV_DIR / f"{song}.inc", song)
    elif args.cmd == "music":
        for song in ("song1", "song2"):
            midi_to_raw_inc(MIDI_DIR / f"{song}.mid", MIDICONV_DIR / f"{song}.inc", song)
        write_music_compressed_from_raw()
    elif args.cmd == "verify":
        for line in verify_assets():
            print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
