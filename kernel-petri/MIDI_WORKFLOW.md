# MIDI workflow for Petri

Petri's stream player consumes the normal Uzebox `mconvert` STREAM encoding.
This preserves the familiar score-authoring path:

```text
DAW / MIDI editor
      |
      v
song.mid
      |
      v
midiconv
      |
      v
raw MIDI C array
      |
      v
mconvert
      |
      v
compressed Petri stream
```

## Patch/program mapping

MIDI program changes become Petri patch numbers. Define the corresponding
`PatchStruct` entries as `PETRI_PATCH_INSTRUMENT` and point `cmdStream` at a
`PetriInstrument`.

For example:

```c
static const PetriInstrument lead PROGMEM = {
    PETRI_WAVE_PULSE,
    0x40, 0x08, 0x50, 0x20,
    0x70, 0x04, 0x08, 0x20
};

const struct PatchStruct patches[] PROGMEM = {
    { PETRI_PATCH_INSTRUMENT, 0, (const char *)&lead, 0, 0 },
};
```

## mconvert output

Have `mconvert` generate a stream symbol such as `song1_data`. If note-off
messages are needed, keep them rather than filtering zero-velocity note-ons.
With the traditional filter bitmask this means clearing bit 16; for an
otherwise fully filtered stream, `239` (`255 - 16`) is a useful starting point.

For the normal stream-only Petri build (`PETRI_STREAM_SUPPORT=1`,
`PETRI_TRACKER_SUPPORT=0`), the generated array is passed directly to
`StartSong()` exactly like the stock STREAM player:

```c
#include "music-compressed.inc"   /* const char song1[] PROGMEM */

InitMusicPlayer(patches);
StartSong(song1);
```

No Petri song wrapper is needed in this normal case.

If a special build includes both the native tracker decoder and the compressed
STREAM decoder, `StartSong()` needs to know which format it received. Wrap the
stream only in that dual-format configuration:

```c
static const PetriSong song1_desc PROGMEM =
    PETRI_STREAM_SONG(song1, 4);

StartSong((const char *)&song1_desc);
```

## Supported compressed events

The Petri stream decoder understands the stock compact STREAM grammar used by
`mconvert` for:

- channels 0..4 note events;
- program changes / patch selection;
- channel volume;
- expression;
- loop start;
- loop end;
- song end;
- short and long frame delays.

The stock tremolo-controller slots are ignored because Petri vibrato is part of
the selected instrument patch. Native Petri tracker effects remain available
only in `PETRI_SONG_TRACKER` songs.

Raw uncompressed MIDI is intentionally not parsed at runtime: `mconvert`
produces a smaller stream and avoids spending AVR flash/cycles on variable-
length MIDI/status parsing.
