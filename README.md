# Toorum's Quest for Uzebox

This tree preserves the uploaded game while restoring editable graphics/MIDI
sources and using the reusable kernel-style Petri sound engine derived from the
original Toorum's Quest II tracker and synthesizer.

[Download the latest TOORUMQU.UZE](https://github.com/weber21w/uzebox-toorums-quest/releases/download/latest/TOORUMQU.UZE) and copy it to the SD card.
Keep that filename exactly: the game reads its embedded assets and writes
editor rooms/high scores inside the same file. Only this one file is needed.

`make -C default clean` removes intermediate objects, generated VM files and
Python caches, including leftovers from older audio builds. It keeps the latest
`dist/TOORUMQU.UZE`, source assets and local emulator settings/save data.

## Automatic downloads

Every branch push builds and verifies a fresh single-file UZE in GitHub Actions.
Successful builds of the current `main` commit also update the `latest` GitHub
release, so the download link above stays the same. Failed builds leave the
previous published binary in place. Each run also has its own UZE artifact.

CI uses AVR GCC 5.4.0 and pins the unmodified Uzebox kernel and `packrom` to
commit `0d8af44811514105144bc61417394fdc4d13cdef`. The same build can be run locally:

```sh
bash .github/scripts/build.sh /path/to/uzebox
```

The coprocessor build uses the project's bundled Mode 3 audio/video assembly;
the upstream kernel checkout is left unchanged.

Generated `dist/` binaries are excluded from Git; the release link is the
automatically refreshed download. CI also runs on pull requests and can be
started manually from the repository's Actions tab.

## Build

Requirements: AVR GCC/binutils, GNU Make, Python 3 with Pillow, an Uzebox
kernel with `MIXER_TYPE_CUSTOM`, `NO_CHANNELS` and audio timing overrides,
and `packrom` with padded `dependency=` support.

Place this checkout under `uzebox/demos/toorum` (the Makefile expects
`../../../kernel` and `../../../bin` from `default/`).
Then:

```sh
cd default
make
make verify
make dist            # refresh dist/TOORUMQU.UZE
```

Useful targets/options:

```sh
make assets          # rebuild PNG-derived game/SD graphics
make check-custom-kernel # confirm native custom-mixer support
make check-petri     # show selected Petri source/channel/timing profile
make install-petri-kernel # optional: copy Petri engine files into ../../../kernel
make verify          # verify assets, Toorum regression, Petri engine, mouse/data
make verify-audio    # verify exact original Toorum tracker/patch payload
make verify-mixer    # verify linked AVR pulse behavior and scanline cycles
make verify-petri    # verify kernel engine + 189/221/236-cycle profiles + mconvert
make legacy-music    # rebuild recovered MIDI/mconvert data (not linked)
make RELAX=1         # optional game-code linker relaxation; clean build recommended
```

Python 3 + Pillow are required for graphics asset regeneration. Toorum itself
uses its original tracker data, so `mconvert` is needed only for the optional
`legacy-music` target here. New Petri-based games can use the normal MIDI ->
`midiconv` -> `mconvert` workflow and pass the resulting stream directly to
`StartSong()` in a stream-only Petri build. The custom tracker data is
namespace-prefixed for compatibility with Uzebox kernels whose `kernel.h`
exports the stock `tracks` array.

See `kernel-petri/README.md` for the reusable engine, `kernel-petri/MIDI_WORKFLOW.md`
for the normal MIDI→midiconv→mconvert path, `ORIGINAL_AUDIO_BACKEND.md` for
Toorum sound-preservation details, and `ASSET_RECOVERY.md` for recovered assets.

The reviewed engine in `kernel-petri/` is always the default, even if an older
copy is installed in the kernel. Override `PETRI_ENGINE_DIR`, `KERNEL_DIR` or
`UZEBIN_DIR` explicitly when building against another tree. Run `make clean`
before changing a channel profile or engine path.

## Original sound mixer

The default build uses Petri's original four-channel tracker, instruments and
data-driven SFX, adapted to a fixed-cycle Uzebox scanline mixer. The normal
package optionally uses a UzeNet coprocessor for 31.468 kHz enhanced audio,
and falls back to this original AVR synthesizer without compatible hardware.
Hold SELECT while booting to force original audio, or use LEFT/RIGHT on the
pause menu's AUDIO row to switch during play. See
[enhanced audio](audio-coproc/README.md) for firmware, emulator and build details.
The dual-mode mixer takes 224 cycles; `COPROC=0` retains the 189-cycle path.
It preserves the original AVR pulse comparison and shared-noise behavior.
This is an adaptation of the original synthesizer rather than a stock Uzebox
wave-table approximation. The frame-buffered Arduino output has been replaced,
and out-of-range percussion pitches are defined by octave extension. See
`ORIGINAL_AUDIO_BACKEND.md` for the exact preservation limits.


## Embedded game data + writable high scores

`default/TOORUMSQ.DAT` is now a **build-time intermediate only**. `tools/build_quests.py` grows it to 180 KiB and lays out eight episode slots (three fixed quests + five writable editor slots). The build then generates `default/TOORUMPK.DAT` by appending two preinitialized 512-byte high-score sectors, and `packrom` appends that complete payload after the fixed 60 KiB program area in `TOORUMQU.UZE`. Runtime logical offset zero still begins at UZE byte 61952.

The editor and high-score code both write preallocated sectors inside `TOORUMQU.UZE`; neither operation extends the file. No loose `TOORUMSQ.DAT`, `TOORUMPK.DAT`, or `_HISCORE.DAT` is required on the SD card. Keep the ROM filename exactly `TOORUMQU.UZE`.

## Eight episode slots and generated quests

The episode directory now contains eight total slots: `ORIGINAL QUEST`, generated `MAHARADJA'S REVENGE`, generated `TOORUMS RETRIBUTION`, and five writable `.EDITOR SLOT n` entries. `tools/build_quests.py` rebuilds those slots reproducibly before packrom. Maharadja is a 16-room serpent; Retribution is a longer 24-room four-row serpent with four local key/door puzzles, three ladder shafts, hazards, enemies, treasure/hearts, and one reachable princess. See `QUEST_FORMAT.md`, `NEW_QUEST.md`, and `RETRIBUTION.md`.

## Editor controls

The level editor retains the original joypad controls and now has a complete
mouse path. A mouse may be used in either port; a P2 mouse and P1 joypad can be
used simultaneously. The full 13x9 room grid is editable with LMB paint/RMB
erase, while clickable controls select brush, mode, time, room, save, test and
exit. LINK, TIME and NAME modes are functional rather than placeholders.

Painting enforces the engine's limits of four enemies and eight stateful items
(keys, doors, gold and hearts) per room. `LIMIT 4 ENEMIES 8 ITEMS` explains a
rejected placement. Older over-limit rooms retain every marker in the editor;
remove the extras before saving or testing them.

`TEST` saves first and runs the selected room; SELECT or both mouse buttons
returns to the editor. Room data is written as the actual 4x128-byte-per-sector
DAT layout, and episode-name/time edits update the embedded DAT header. See
`MOUSE_INPUT.md` for the exact pad/mouse mappings.

## High scores and attract audio

High-score I/O reopens `TOORUMQU.UZE` and accesses two preallocated 512-byte score sectors appended to the packrom payload. Each of the eight episodes has a 128-byte score slot containing its own seven-entry list, and qualifying scores are inserted directly at their computed rank. The title waits 30 seconds before entering attract mode. During attract/demo playback, gameplay sound effects are suppressed while music continues normally.

Victory time conversion now consumes remaining time in 100-second chunks, then 10-second chunks, then single seconds. Each second still awards exactly 25 points, but an editor episode accidentally configured with hundreds of seconds remaining no longer stalls at the princess screen.

### Editor TEST sandbox

Editor TEST is now consequence-free for debugging rooms: health is unlimited,
the level timer is frozen, and any pending music fade is cancelled/restored when
entering or leaving TEST. The editor also clears its shared text rows before
redrawing controls, preventing stale characters when modes/values change.

### Editor room-data model

The editor deliberately continues using the existing Mode 3 VRAM as its 13x9
room work buffer, avoiding a duplicate 59-byte SRAM allocation. SAVE decodes
only each 2x2 metatile's canonical top-left tile. When Mode 3 has temporarily
replaced that VRAM entry with a RAM tile for the mouse/sprite compositor, the
editor recovers the underlying ROM tile directly from ram_tiles_restore[ramTile] before encoding
the DAT value. The episode-name dialog uses the full 30-tile width so all 28
editable name characters are inside the frame instead of overwriting its side
tiles. Room/time saves and the complete NAME dialog reserve the first eight
existing RAM tiles for their 512-byte SD sector, keeping pointer rendering
outside that buffer. The reservation ends after each operation.

The gameplay HUD redraws score, timer and hearts only when their displayed
values change, including low-time blinking and game-over visibility. A new
game invalidates the cache so a cleared screen always gets a complete HUD.

`make verify` also runs the actual editor/player C functions in a host fixture
with simulated sprite interrupts during sector I/O and the name dialog. It
checks room limits, lossless marker loading, HUD updates and jump animation.
The host compiler (`cc`) and its undefined-behavior sanitizer are required.

## License and credits

The repository retains its existing GPL-3.0 `LICENSE`. Petri Hakkinen's original
Toorum's Quest II source and derived sound engine retain their MIT notices in
`ORIGINAL_TOORUM_LICENSE.txt`, `reference-original-audio/` and
`kernel-petri/LICENSE-PETRI.txt`. The Uzebox port is by Lee Weber (D3thAdd3r).
