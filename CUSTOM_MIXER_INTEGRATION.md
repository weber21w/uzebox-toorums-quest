# Petri kernel custom-mixer integration

Toorum now uses the reusable kernel-style Petri engine in `kernel-petri/`.
There are no active `audio.c`, `audio.h`, or `audio_inline.s` Toorum shims.

The engine pair mirrors the role of the stock sound pair:

```text
petriSoundEngine.c       player, patches, envelopes, effects, song decoding
petriSoundEngineCore.s   fixed-cycle scanline synthesis
```

The game links those objects instead of `uzeboxSoundEngine.c` and
`uzeboxSoundEngineCore.s`.

The default Toorum profile is deliberately the already-auditioned configuration:

```text
PETRI_CHANNEL5=0
PETRI_TRACKER=1
PETRI_STREAM=0
AUDIO_OUT_HSYNC_CYCLES=189
AUDIO_OUT_VSYNC_CYCLES=189
UART=0
```

`SOUND_MIXER=MIXER_TYPE_CUSTOM` and `NO_CHANNELS=1` keep `uzeboxCore.c`
unmodified while removing the stock channel/music RAM ABI. The mixer has no
524-byte VSYNC `mix_buf`.

Toorum Mode 3 also supports a fifth triangle/pulse voice:

```sh
make clean && make PETRI_CHANNEL5=1
# 5th triangle/pulse voice, 221 cycles
```

The reusable engine also offers a 236-cycle fifth noise-capable voice. It
exceeds Mode 3's 225-cycle budget and is not a supported Toorum game profile.
It requires a video mode with at least 236 usable HSYNC cycles.

Any video mode still has to provide at least the selected
`AUDIO_OUT_HSYNC_CYCLES`; the normal kernel timing guard catches an insufficient
HSYNC budget.
