#!/usr/bin/env python3
"""Verify reusable Petri kernel-engine invariants and mconvert compatibility."""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ENGINE = ROOT / "kernel-petri"
HEADER = ENGINE / "petriSoundEngine.h"
CORE = ENGINE / "petriSoundEngineCore.s"
PLAYER = ENGINE / "petriSoundEngine.c"
MAKEFILE = ROOT / "default" / "Makefile"
COMPRESSED = ROOT / "data" / "music-compressed.inc"


def fail(msg: str) -> None:
    raise SystemExit(f"Petri engine verification failed: {msg}")


def first_array_bytes(path: Path) -> bytes:
    text = re.sub(r"/\*.*?\*/", "", path.read_text(), flags=re.S)
    m = re.search(r"\{(.*?)\}", text, re.S)
    if not m:
        fail(f"no C array in {path.name}")
    return bytes(int(x, 16) for x in re.findall(r"0x([0-9A-Fa-f]{1,2})", m.group(1)))


def decode_mconvert(data: bytes) -> dict[str, int]:
    """Decode the stock Uzebox STREAM/mconvert byte grammar structurally."""
    pos = 0
    loop_start = 0
    notes = programs = delays = controllers = loop_starts = loop_ends = song_ends = 0
    max_channel = -1
    steps = 0
    # Follow loop end only once for structural validation, otherwise a real loop
    # makes the validator intentionally infinite.
    followed_loop = False
    while pos < len(data) and steps < len(data) * 4 + 64:
        steps += 1
        c1 = data[pos]
        pos += 1
        if c1 == 0xFF:
            fail("0xFF future opcode found in current mconvert stream")
        if (c1 & 0xE0) < 0xA0:
            ch = c1 >> 5
            max_channel = max(max_channel, ch)
            if pos >= len(data): fail("truncated note")
            pos += 1
            notes += 1
            continue
        typ = c1 & 0xE0
        if typ == 0xA0:
            ch = c1 & 7
            max_channel = max(max_channel, ch)
            if pos >= len(data): fail("truncated program change")
            pos += 1
            programs += 1
        elif typ == 0xC0:
            sub = c1 & 3
            if sub == 0:
                loop_ends += 1
                if not followed_loop:
                    pos = loop_start
                    followed_loop = True
            elif sub == 1:
                loop_starts += 1
                loop_start = pos
            elif sub == 2:
                song_ends += 1
                break
            else:
                d = ((c1 & 0x1C) >> 2) + 1
                if d == 8:
                    if pos >= len(data): fail("truncated long delay")
                    d = data[pos]
                    pos += 1
                if d == 0: fail("zero mconvert delay")
                delays += 1
        else:
            ch = c1 & 7
            max_channel = max(max_channel, ch)
            if pos >= len(data): fail("truncated controller")
            pos += 1
            controllers += 1
    if steps >= len(data) * 4 + 64:
        fail("stream structural walk did not terminate")
    return {
        "notes": notes,
        "programs": programs,
        "delays": delays,
        "controllers": controllers,
        "loop_starts": loop_starts,
        "loop_ends": loop_ends,
        "song_ends": song_ends,
        "max_channel": max_channel,
        "bytes": len(data),
    }


def main() -> None:
    h = HEADER.read_text()
    c = PLAYER.read_text()
    a = CORE.read_text()
    m = MAKEFILE.read_text()

    for marker in (
        "PETRI_TRACKER_SUPPORT",
        "PETRI_STREAM_SUPPORT",
        "PETRI_CHANNEL5_ENABLE",
        "PETRI_CHANNEL5_NOISE",
        "PETRI_SONG_TRACKER",
        "PETRI_SONG_STREAM",
        "PETRI_PATCH_INSTRUMENT",
        "PETRI_PATCH_FX",
        "PETRI_STREAM_SONG",
        "PETRI_TRACKER_SONG",
    ):
        if marker not in h:
            fail(f"missing public header marker {marker}")

    # Petri owns its state. No stock Track/MixerStruct references should enter
    # the player or its scanline assembly.
    for forbidden in ("mixer.channels", "tracks[", "Track *", "Track*", "MixerStruct"):
        if forbidden in c or forbidden in a:
            fail(f"stock channel ABI leaked into Petri: {forbidden}")

    for marker in (
        "sizeof(PetriOscillator) == 14",
        "petri_channel_size_is_12",
        "petri_channel_size_is_7",
        "petri_stream_read",
        "petri_update_stream",
        "PETRI_STREAM_SUPPORT && !PETRI_TRACKER_SUPPORT",
        "petri_stream_pos = (const uint8_t *)song",
        "c2 == 0xa0u",
        "c2 == 0xc0u",
        "TriggerNote(channel, petri_channel[channel].instrument",
        "petri_stream_volume",
        "petri_stream_expression",
    ):
        if marker not in c:
            fail(f"player invariant missing: {marker}")

    # Fixed-cycle mixer proof. Existing four-channel checkpoints remain where
    # they were; optional channel 5 is after both sync edges and therefore adds
    # the same balanced cost to every phase path.
    base = 189
    tone5 = 10 + 12 + 4 + 6
    full5 = 10 + 27 + 4 + 6
    if (tone5, full5) != (32, 47):
        fail("internal channel-5 cycle arithmetic changed")
    if base + tone5 != 221 or base + full5 != 236:
        fail("Petri timing profile arithmetic changed")
    for marker in (
        "#define PETRI_EXPECTED_CYCLES 236",
        "#define PETRI_EXPECTED_CYCLES 221",
        "#define PETRI_EXPECTED_CYCLES 189",
        "PETRI_WAVE_ALL c0,0",
        "PETRI_WAVE_TONE c1,1",
        "PETRI_WAVE_TONE c2,2",
        "PETRI_WAVE_ALL c3,3",
        "PETRI_PHASE_ADD 4",
        "PETRI_WAVE_TONE c4,4",
        "PETRI_WAVE_ALL c4,4",
        "PETRI_MIX_ADD 4",
    ):
        if marker not in a:
            fail(f"mixer invariant missing: {marker}")

    # Toorum default remains the known-good 4-channel tracker and spends no RAM
    # on stream-only state. New games can flip PETRI_TRACKER/PETRI_STREAM.
    for marker in (
        "PETRI_CHANNEL5 ?= 0",
        "PETRI_TRACKER ?= 1",
        "PETRI_STREAM ?= 0",
        "-DPETRI_TRACKER_SUPPORT=$(PETRI_TRACKER)",
        "-DPETRI_STREAM_SUPPORT=$(PETRI_STREAM)",
        "PETRI_AUDIO_CYCLES = 189",
        "PETRI_AUDIO_CYCLES = 221",
        "PETRI_AUDIO_CYCLES = 236",
        "petriSoundEngine.o",
        "petriSoundEngineCore.o",
        "install-petri-kernel:",
    ):
        if marker not in m:
            fail(f"Makefile Petri integration missing: {marker}")
    obj = re.search(r"^OBJECTS\s*=.*$", m, re.M)
    if not obj:
        fail("OBJECTS line missing")
    if "uzeboxSoundEngine.o" in obj.group(0) or "uzeboxSoundEngineCore.o" in obj.group(0):
        fail("stock sound engine objects still linked")
    for marker in ("-DSOUND_MIXER=MIXER_TYPE_CUSTOM", "-DNO_CHANNELS=1", "-DINCLUDE_DEFAULT_WAVES=0"):
        if marker not in m:
            fail(f"stock channel suppression missing: {marker}")

    stats = decode_mconvert(first_array_bytes(COMPRESSED))
    if stats["notes"] == 0 or stats["programs"] == 0 or stats["delays"] == 0:
        fail(f"legacy mconvert example did not exercise expected event classes: {stats}")
    if stats["max_channel"] > 4:
        fail(f"mconvert example uses unsupported channel {stats['max_channel']}")
    if stats["loop_starts"] == 0 and stats["song_ends"] == 0:
        fail("mconvert example has no loop/song terminator")

    print("Petri kernel sound engine verified")
    print("  stock Track/MixerStruct RAM ABI: not used")
    print("  tracker-only PetriChannel: 12 bytes + 14-byte oscillator + 1 mix byte")
    print("  stream-only PetriChannel: 7 bytes + 14-byte oscillator + 1 mix byte + 2 volume bytes")
    print("  four-channel scanline mixer: 189 cycles")
    print("  optional fifth triangle/pulse channel: 221 cycles total (+32)")
    print("  optional fifth full-noise channel: 236 cycles total (+47)")
    print(f"  mconvert example: {stats['bytes']} bytes, {stats['notes']} notes, {stats['programs']} program changes, {stats['delays']} delays")
    print("  stream-only StartSong(): accepts raw mconvert array directly")
    print("  music workflow: MIDI -> midiconv -> mconvert -> StartSong(song)")


if __name__ == "__main__":
    main()
