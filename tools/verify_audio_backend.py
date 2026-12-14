#!/usr/bin/env python3
"""Toorum-specific regression checks on top of the reusable Petri engine."""
from __future__ import annotations

import hashlib
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REFERENCE_TUNE = ROOT / "data" / "toorum_tune.inc"
PATCHES = ROOT / "data" / "patches.inc"
SONG_ASSET = ROOT / "data" / "toorum_song.inc"
ENGINE_C = ROOT / "kernel-petri" / "petriSoundEngine.c"
ENGINE_S = ROOT / "kernel-petri" / "petriSoundEngineCore.s"
MAKEFILE = ROOT / "default" / "Makefile"
GAME = ROOT / "TOORUMQU.c"


def fail(msg: str) -> None:
    raise SystemExit(f"Toorum audio regression failed: {msg}")


def c_array_bytes(text: str, name: str) -> list[int]:
    m = re.search(rf"\b{name}\b.*?=\s*\{{(.*?)\n\}};", text, re.S)
    if not m:
        fail(f"cannot find {name}[]")
    body = re.sub(r"//.*", "", m.group(1))
    return [int(x, 0) for x in re.findall(r"0x[0-9a-fA-F]+|\b\d+\b", body)]


def main() -> None:
    reference_tune = REFERENCE_TUNE.read_text()
    patches = PATCHES.read_text()
    song_asset = SONG_ASSET.read_text()
    engine_c = ENGINE_C.read_text()
    engine_s = ENGINE_S.read_text()
    makefile = MAKEFILE.read_text()
    game = GAME.read_text()

    instruments = c_array_bytes(patches, "toorum_instruments")
    song = c_array_bytes(song_asset, "tq_song")
    tracklines = c_array_bytes(song_asset, "tq_tracklines")
    tracks = c_array_bytes(song_asset, "tq_tracks")

    reference_instruments = c_array_bytes(reference_tune, "tq_instruments")
    reference_song = c_array_bytes(reference_tune, "tq_song")
    reference_tracklines = c_array_bytes(reference_tune, "tq_tracklines")
    reference_tracks = c_array_bytes(reference_tune, "tq_tracks")
    if [instruments, song, tracklines, tracks] != [reference_instruments, reference_song, reference_tracklines, reference_tracks]:
        fail("Petri patch/song assets differ from recovered original Toorum bytes")

    if [len(instruments), len(song), len(tracklines), len(tracks)] != [72, 144, 96, 960]:
        fail("tracker data sizes changed")
    blob = bytes(instruments + song + tracklines + tracks)
    expected_hash = "696f9dbd4f72431b78ca785c02f8f731bba39dc10cad52d20ae202d81d85234d"
    if hashlib.sha256(blob).hexdigest() != expected_hash:
        fail("original tracker/tune bytes changed")

    instrument_waveforms = instruments[0::9]
    waveforms = set(instrument_waveforms)
    if waveforms != {0, 1, 3}:
        fail(f"unexpected instrument waveform set {sorted(waveforms)}")

    # The exact original four-channel routing is required for the 189-cycle
    # base mixer: channels 1/2 never request noise.
    channel_waves = [set() for _ in range(4)]
    for order in range(0, len(song), 4):
        if song[order] == 0xFF:
            break
        for channel in range(4):
            track = song[order + channel]
            for pos in range(64):
                line = tracks[track * 64 + pos]
                note, instrument, packed_fx = tracklines[line * 3:line * 3 + 3]
                effect = packed_fx >> 4
                if note < 0x80 and effect != 5:
                    channel_waves[channel].add(instrument_waveforms[instrument])
                if effect == 4:
                    channel_waves[channel].add(3)
    expected_channel_waves = [{0, 1, 3}, {0, 1}, {0, 1}, {0, 3}]
    if channel_waves != expected_channel_waves:
        fail(f"per-channel waveform use changed: {channel_waves}")

    # Default Toorum remains the already-auditioned four-channel path. Stream
    # and fifth-channel state compile completely out of this game build.
    for marker in ("PETRI_CHANNEL5 ?= 0", "PETRI_TRACKER ?= 1", "PETRI_STREAM ?= 0", "PETRI_AUDIO_CYCLES = 189"):
        if marker not in makefile:
            fail(f"Toorum default Petri profile changed: {marker}")
    if "petriSoundEngine.o" not in makefile or "petriSoundEngineCore.o" not in makefile:
        fail("Toorum is not linking the reusable Petri engine")
    obj = re.search(r"^OBJECTS\s*=.*$", makefile, re.M)
    if not obj or "uzeboxSoundEngine" in obj.group(0) or "toorumAudio" in obj.group(0):
        fail("old/stock audio objects returned")
    if '#include <petriSoundEngine.h>' not in game:
        fail("Toorum does not include the kernel-style Petri header directly")
    if '#include "audio.h"' in game:
        fail("Toorum-specific audio shim header returned")

    for marker in (
        "PETRI_TRACKER_SONG(tq_song, tq_tracklines, tq_tracks, 64, 5, 4)",
        "const struct PatchStruct patches[] PROGMEM",
        "InitMusicPlayer(patches);",
        "StartSong(song1);",
        "TriggerFx(SOUND_GOLD,255,true);",
    ):
        if marker not in song_asset + patches + game:
            fail(f"direct stock-style API/data marker missing: {marker}")

    # The four effects remain data-driven and retain the previously regression-
    # tested frame boundaries/deltas.
    for marker in (
        "{ 6, 1,    0, -(32000/12)",
        "{ 17, 1,  20,          0",
        "{  8, 1,  20, -(32000/8)",
        "{ 3, 1,  -5, -(32000/10), 150",
        "{ 16, 9, -150, -(32000/150)",
        "{  6, 1, -150, -(32000/150)",
    ):
        if marker not in patches:
            fail(f"original SFX patch changed: {marker}")
    if patches.count("{ PETRI_PATCH_INSTRUMENT,") != 8 or patches.count("{ PETRI_PATCH_FX,") != 4:
        fail("expected 8 instrument patches and 4 effect patches")

    # Four-channel assembly body/checkpoints are unchanged except namespace.
    for marker in (
        "PETRI_WAVE_ALL c0,0",
        "PETRI_WAVE_TONE c1,1",
        "PETRI_WAVE_TONE c2,2",
        "PETRI_WAVE_ALL c3,3",
        "#define PETRI_EXPECTED_CYCLES 189",
        "brmi  petri_tone_done_",
    ):
        if marker not in engine_s:
            fail(f"known-good four-channel mixer marker missing: {marker}")

    # Player logic still contains original tracker effects/envelope operations.
    for marker in (
        "PETRI_FX_SLIDE_UP",
        "PETRI_FX_SLIDE_DOWN",
        "PETRI_FX_ARPEGGIO",
        "PETRI_FX_DRUM",
        "PETRI_FX_SLIDE_NOTE",
        "PETRI_FX_VOLUME_UP",
        "PETRI_FX_VOLUME_DOWN",
        "petri_update_envelopes",
        "petri_noise = 0xACE1",
    ):
        if marker not in engine_c:
            fail(f"Toorum synthesis/player behavior missing: {marker}")

    print("Toorum Petri-audio regression verified")
    print(f"  original tracker payload: {len(blob)} bytes")
    print(f"  tracker SHA-256: {expected_hash}")
    print(f"  instrument waveforms: {sorted(waveforms)}")
    print(f"  channel waveform sets: {[sorted(x) for x in channel_waves]}")
    print("  default Toorum profile: 4 channels, tracker-only, 189 cycles")
    print("  game API: direct Uzebox calls + Petri PatchStruct/song payloads")
    print("  SFX patch behavior: unchanged/data-driven")


if __name__ == "__main__":
    main()
