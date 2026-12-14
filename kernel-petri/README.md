# Petri sound engine for Uzebox

`petriSoundEngine.c` + `petriSoundEngineCore.s` are a reusable Uzebox sound
engine derived from Petri Hakkinen's Toorum's Quest II synthesizer/player.
Toorum is now only a client of these files; there is no Toorum-specific audio
shim in the game.

## Public API

Game code includes `petriSoundEngine.h` and keeps the normal Uzebox calls.
The header declares the audio API when `NO_CHANNELS` hides the stock declarations:


```c
InitMusicPlayer(patches);
StartSong(song1);
TriggerNote(0, PATCH_LEAD, 48, 255);
TriggerFx(SFX_JUMP, 255, true);
StopSong();
ResumeSong();
SetMasterVolume(192);
GetMasterVolume();
SetSongSpeed(0);
GetSongSpeed();
```

`PatchStruct` is the normal kernel container. Petri owns the payload format
behind `pcmData` / `cmdStream`.

## Kernel objects

Use these instead of the stock sound objects:

```text
petriSoundEngine.o
petriSoundEngineCore.o
```

Do not link:

```text
uzeboxSoundEngine.o
uzeboxSoundEngineCore.o
```

The engine exports the upstream `InitCustomMixer()` startup hook as well as
`update_sound` and `process_music`. The kernel calls the startup hook before
enabling interrupts; the game then supplies patches through `InitMusicPlayer()`.

The kernel must use its native custom-mixer mode:

```text
SOUND_MIXER=MIXER_TYPE_CUSTOM
NO_CHANNELS=1
INCLUDE_DEFAULT_WAVES=0
UART=0
```

`NO_CHANNELS=1` is intentional. Petri owns all oscillator/player state, so the
stock `Track[]`, `MixerStruct`, stock waves and stock channel RAM are not
allocated.

To install the three Petri files from the Toorum project into the kernel:

```sh
cd toorum/default
make install-petri-kernel
```

The Toorum Makefile builds its bundled copy by default. To select the installed
copy explicitly, pass `PETRI_ENGINE_DIR=../../../kernel` after `make clean`.

## Channel profiles

```text
PETRI_CHANNEL5_ENABLE=0                       4 voices (noise on 0/3), 189 cycles
PETRI_CHANNEL5_ENABLE=1 PETRI_CHANNEL5_NOISE=0
                                              4 base + 1 triangle/pulse, 221 cycles
PETRI_CHANNEL5_ENABLE=1 PETRI_CHANNEL5_NOISE=1
                                              4 base + 1 noise-capable, 236 cycles
```

The fifth triangle/pulse profile adds exactly 32 balanced scanline cycles. The
full fifth voice adds 47 cycles. The selected timing must be supplied as both
`AUDIO_OUT_HSYNC_CYCLES` and `AUDIO_OUT_VSYNC_CYCLES`; the assembly checks it at
build time. Toorum's Mode 3 has a 225-cycle budget: its four-channel
and fifth triangle/pulse profiles fit, but the 236-cycle fifth noise profile
requires a different video mode.

When the low-cost fifth voice is enabled, `TriggerFx()` automatically uses it
for triangle/pulse effects. Noise effects fall back to voice 0 so their sound
is not silently changed. With `PETRI_CHANNEL5_NOISE=1`, all effects can use the
fifth voice.

## Player RAM profiles

The score decoders can be compiled independently:

```text
PETRI_TRACKER_SUPPORT=1  original compact Toorum-style tracker songs
PETRI_STREAM_SUPPORT=1   normal Uzebox mconvert compressed MIDI
```

At least one must be enabled. A game should normally compile only the format it
uses.

Per active channel:

```text
oscillator                  14 bytes
mix volume                   1 byte
tracker player state        12 bytes   (tracker build)
stream player state          7 bytes   (stream build)
stream volume/expression     2 bytes   (stream build)
```

So the principal per-channel state is 27 bytes in tracker-only mode and 24
bytes in stream-only mode. The unused decoder's state is removed at compile
time.

## Music formats

Tracker songs use a `PetriSong` descriptor and `PETRI_TRACKER_SONG(...)`,
preserving Toorum's native tracker effects exactly. Stream-only builds accept
the stock-style raw `mconvert` array directly.

New games should normally build stream-only (`PETRI_TRACKER_SUPPORT=0`,
`PETRI_STREAM_SUPPORT=1`). In that profile `StartSong()` accepts the raw compact
byte array produced by Uzebox `mconvert`, exactly like the stock STREAM player:
note events, program changes, volume/expression, loop markers and compact frame
delays. No Petri descriptor is needed.

`PETRI_STREAM_SONG(...)` exists for the uncommon dual-format build where both
tracker and STREAM decoders are compiled and the runtime therefore needs a format
tag. See `MIDI_WORKFLOW.md` and `MAKEFILE_EXAMPLE.md`.

## License

The synthesis/player is derived from Petri Hakkinen's Toorum's Quest II audio
code under its permissive license; see `LICENSE-PETRI.txt` and the project's
`reference-original-audio/` directory.
