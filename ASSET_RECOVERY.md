# Toorum's Quest asset recovery and build notes

This tree now contains editable source assets reconstructed from the generated
Uzebox data that was present in the archive.

## Recovered graphics

`data/png/` contains:

- `font.png` — 88x32, 44 8x8 tiles
- `tiles.png` — 88x56, 77 8x8 tiles
- `border.png` — 32x24, 12 8x8 tiles
- `hud.png` — 64x40, 40 8x8 tiles
- `sprites.png` — 64x40, 40 8x8 tiles
- `title.png` — 240x208, complete 30x26 title screen
- `intro_frame0.png` ... `intro_frame4.png` — five 240x24 SD-only intro frames
- `tesseract.png` — 240x48 SD-only tesseract/logo strip
- `quantum_monkey.png` — 240x48 SD-only Quantumly Intrigued Monkey logo strip

The PNGs are indexed images. Each palette index is the original Uzebox RGB332
pixel byte, so converting them back does not quantize or approximate the source
pixels. These recover the exact rendered pixels, but naturally cannot recover
lost editor metadata such as layers, paths, or the names of the original source
files.

`title.png` is rebuilt as a tile map plus tile set. Duplicate title tiles are
removed while rebuilding. The original image used 214 tile IDs but only 205
unique 8x8 tiles. The first 36 RAM tiles remain unchanged; the flash-resident
part therefore falls from 178 to 169 tiles, saving 576 bytes of flash with an
identical title image.

The SD-only intro/logo PNGs are repacked into their historical `TOORUMSQ.DAT`
offsets. Their rendered pixels remain exact; internal map/tile IDs may change.
The title map and first 36 tiles are patched at the existing title offset
(0x40B0). Because the optimized title map uses new tile indices, the rebuilt
firmware and rebuilt `TOORUMSQ.DAT` are a matched pair, packaged together
in the single padded `TOORUMQU.UZE`.

## Recovered music

`data/midi/` contains:

- `song1.mid` — recovered former MIDI title/game music; now retained as a legacy/reference source
- `song2.mid` — recovered unused/commented-out second song, retained as a legacy/reference source

The MIDI files are Type 0, 960 PPQ, 225 BPM. This gives exactly 60 MIDI ticks
per 1/60-second Uzebox music tick. Synthetic note-off events are included in the
MIDI files so they behave normally in MIDI editors/players; the rebuild helper
omits those synthetic events when reconstructing the old raw stream because the
project's mconvert filter removes note-off events.

For `song1`, the recovered MIDI regenerates the original 2,895 raw event bytes
exactly. Those bytes reproduce the existing 2,012-byte `mconvert` stream
exactly with the current `music-compress.cfg` settings.

## Commands

From the project root:

```sh
python3 tools/rebuild_assets.py verify
python3 tools/rebuild_assets.py graphics
python3 tools/rebuild_assets.py midi
python3 tools/rebuild_assets.py music
```

`graphics` rebuilds all graphics `.inc` data, repacks the recovered SD-only
intro/logo images, and patches the optimized title payload into
`default/TOORUMSQ.DAT`. The file is a build-time intermediate; `tools/build_quests.py` expands it to the eight-slot 180 KiB image before `TOORUMPK.DAT` is packed into the UZE.

`midi` regenerates both raw `data/midiconv-output/song*.inc` files from the recovered MIDI files.

`music` also regenerates `data/music-compressed.inc` using the helper's
mconvert-compatible compressor. The optional `make legacy-music` target invokes the
Uzebox `mconvert` executable after regenerating the raw song stream. The
normal game build uses the original tracker assets instead.

Pillow is required by the helper (`python3-pil` or `pip install Pillow`).

## Build cleanup / optimization

The Makefile now has real source dependencies for graphics and music rather
than a self-dependent generated music target. `make assets` rebuilds assets and
`make verify-assets` checks the round trips.

AVR linker relaxation is available as an opt-in clean-build pass with `make RELAX=1`. The supplied old ELF
contains 270 absolute CALL/JMP sites whose current target distances are already
inside AVR relative-branch range. Each successfully relaxed site saves two
bytes, so the old layout contains roughly 540 bytes of immediate relaxation
opportunity before accounting for layout changes. It is disabled by default because the Uzebox kernel contains cycle-sensitive assembly; the Makefile explicitly prevents kernel objects from being marked relaxable when the option is enabled.

The current build is validated with AVR GCC and the custom-mixer Uzebox
kernel. See `VALIDATION.txt` for measured sizes and checks. Historical loose
firmware/SD-data pairs are excluded from distribution; use `TOORUMQU.UZE`
from the current build.
