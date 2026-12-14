# Petri Makefile integration

Petri replaces both stock sound-engine objects. A normal compressed-MIDI game
can use this pattern (adapt object paths to the project):

```make
PETRI_CHANNEL5 ?= 0
PETRI_CHANNEL5_NOISE ?= 0
PETRI_TRACKER ?= 0
PETRI_STREAM ?= 1

ifeq ($(PETRI_CHANNEL5),1)
  ifeq ($(PETRI_CHANNEL5_NOISE),1)
    PETRI_AUDIO_CYCLES = 236
  else
    PETRI_AUDIO_CYCLES = 221
  endif
else
  PETRI_AUDIO_CYCLES = 189
endif

KERNEL_OPTIONS += -DSOUND_MIXER=MIXER_TYPE_CUSTOM -DNO_CHANNELS=1
KERNEL_OPTIONS += -DINCLUDE_DEFAULT_WAVES=0 -DMUSIC_ENGINE=STREAM -DUART=0
KERNEL_OPTIONS += -DPETRI_CHANNEL5_ENABLE=$(PETRI_CHANNEL5)
KERNEL_OPTIONS += -DPETRI_CHANNEL5_NOISE=$(PETRI_CHANNEL5_NOISE)
KERNEL_OPTIONS += -DPETRI_TRACKER_SUPPORT=$(PETRI_TRACKER)
KERNEL_OPTIONS += -DPETRI_STREAM_SUPPORT=$(PETRI_STREAM)
KERNEL_OPTIONS += -DAUDIO_OUT_HSYNC_CYCLES=$(PETRI_AUDIO_CYCLES)
KERNEL_OPTIONS += -DAUDIO_OUT_VSYNC_CYCLES=$(PETRI_AUDIO_CYCLES)

# Replace uzeboxSoundEngine.o + uzeboxSoundEngineCore.o in OBJECTS with:
OBJECTS += petriSoundEngine.o petriSoundEngineCore.o

petriSoundEngine.o: $(KERNEL_DIR)/petriSoundEngine.c $(KERNEL_DIR)/petriSoundEngine.h
	$(CC) $(INCLUDES) $(CFLAGS) -c $< -o $@

petriSoundEngineCore.o: $(KERNEL_DIR)/petriSoundEngineCore.s $(KERNEL_DIR)/petriSoundEngine.h
	$(CC) $(INCLUDES) $(ASMFLAGS) -c $< -o $@
```

For a normal MIDI-authored game, keep `PETRI_TRACKER=0 PETRI_STREAM=1`. The
`mconvert` output array is then passed directly to `StartSong(song)`.

For Toorum/native tracker assets, use `PETRI_TRACKER=1 PETRI_STREAM=0` and pass
a `PETRI_TRACKER_SONG(...)` descriptor to `StartSong()`.

`MUSIC_ENGINE=STREAM` is retained so existing Uzebox public declarations use
the signed `SetSongSpeed(s8)` / `GetSongSpeed()` ABI. Petri itself supplies the
player and does not link the stock STREAM player.
