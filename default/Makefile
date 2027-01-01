###############################################################################
# Makefile for the project Toorums' Quest
###############################################################################

.DEFAULT_GOAL := all

## General Flags
PROJECT = TOORUMQU
GAME = TOORUMQU
MCU = atmega644
TARGET = $(GAME).elf
CC = avr-gcc
INFO=../gameinfo.properties
UZEBIN_DIR ?= ../../../bin
PYTHON ?= python3
ASSET_TOOL = ../tools/rebuild_assets.py
UZE_DEP_VERIFY = ../tools/verify_uze_dependency.py
UZE_PAYLOAD_TOOL = ../tools/build_uze_payload.py
QUEST_TOOL = ../tools/build_quests.py
QUEST_SOURCE = ../data/quests/original_quest.bin
UZE_PAYLOAD = TOORUMPK.DAT

## Kernel settings
KERNEL_DIR ?= ../../../kernel

# Build the reviewed, bundled engine by default. An installed kernel copy can
# be selected explicitly with PETRI_ENGINE_DIR=$(KERNEL_DIR).
PETRI_ENGINE_DIR ?= ../kernel-petri

PETRI_CHANNEL5 ?= 0
PETRI_CHANNEL5_NOISE ?= 0
PETRI_TRACKER ?= 1
PETRI_STREAM ?= 0
COPROC ?= 1
ifeq ($(COPROC),1)
  ifneq ($(PETRI_CHANNEL5)$(PETRI_TRACKER)$(PETRI_STREAM),010)
    $(error COPROC=1 requires the four-channel Toorum tracker; use COPROC=0 for other profiles)
  endif
  PETRI_AUDIO_CYCLES = 224
  VIDEO_CORE = ../audio-coproc/uzeboxVideoEngineCore.s
  COPROC_OBJECTS = toorumCoproc.o
else
  VIDEO_CORE = $(KERNEL_DIR)/uzeboxVideoEngineCore.s
ifeq ($(PETRI_CHANNEL5),1)
  ifeq ($(PETRI_CHANNEL5_NOISE),1)
    PETRI_AUDIO_CYCLES = 236
  else
    PETRI_AUDIO_CYCLES = 221
  endif
else
  PETRI_AUDIO_CYCLES = 189
endif
endif
# Petit FatFs compatibility:
# - older Uzebox/Petit FatFs uses _FS_USE_WRITE/_FS_USE_LSEEK
# - current Petit FatFs R0.03a uses PF_USE_WRITE/PF_USE_LSEEK
# Define both spellings so this project builds against either kernel generation.
PFF_OPTIONS = -D_FS_USE_WRITE=1 -D_FS_USE_LSEEK=1 -D_PF_USE_WRITE=1
PFF_OPTIONS += -DPF_USE_WRITE=1 -DPF_USE_LSEEK=1

# Petri owns its channel/player state, so suppress the stock Track/MixerStruct
# allocation completely. MUSIC_ENGINE=STREAM selects the STREAM song API;
# Petri's header supplies declarations hidden by NO_CHANNELS. Petri accepts
# either its native tracker descriptor or normal mconvert STREAM data.
KERNEL_OPTIONS  = -DVIDEO_MODE=3 -DSOUND_MIXER=MIXER_TYPE_CUSTOM -DNO_CHANNELS=1 -DINCLUDE_DEFAULT_WAVES=0 -DTRUE_RANDOM_GEN=0 -DINTRO_LOGO=0 -DRAM_TILES_COUNT=36 $(PFF_OPTIONS) -DMUSIC_ENGINE=STREAM
KERNEL_OPTIONS += -DPETRI_CHANNEL5_ENABLE=$(PETRI_CHANNEL5) -DPETRI_CHANNEL5_NOISE=$(PETRI_CHANNEL5_NOISE)
KERNEL_OPTIONS += -DPETRI_TRACKER_SUPPORT=$(PETRI_TRACKER) -DPETRI_STREAM_SUPPORT=$(PETRI_STREAM)
KERNEL_OPTIONS += -DPETRI_COPROC=$(COPROC)
KERNEL_OPTIONS += -DAUDIO_OUT_HSYNC_CYCLES=$(PETRI_AUDIO_CYCLES) -DAUDIO_OUT_VSYNC_CYCLES=$(PETRI_AUDIO_CYCLES) -DUART=0
KERNEL_OPTIONS += -DSCREEN_TILES_V=26 -DVRAM_TILES_V=26 -DFIRST_RENDER_LINE=29
# Four player sprites plus four four-sprite enemies. The editor uses sprite 0.
# The former 32-sprite allocation left twelve entries permanently unused.
KERNEL_OPTIONS += -DMAX_SPRITES=20
# Poll pads/mice ourselves using the hardware-verified UzeVBP timing.
MOUSE_DEADZONE ?= 2
KERNEL_OPTIONS += -DCONTROLLERS_VSYNC_READ=0 -DTOORUM_MOUSE_DEADZONE=$(MOUSE_DEADZONE)

## Options common to compile, link and assembly rules
COMMON = -mmcu=$(MCU)

# Optional size pass. Keep it off by default because the Uzebox kernel contains
# cycle-sensitive assembly. When enabled, only the game object is marked for
# relaxation while kernel objects explicitly opt out.
RELAX ?= 0
GAME_RELAX_FLAGS =
KERNEL_RELAX_GUARD =
RELAX_LINK_FLAGS =
ifeq ($(RELAX),1)
GAME_RELAX_FLAGS = -mrelax
KERNEL_RELAX_GUARD = -Wa,-mno-link-relax
RELAX_LINK_FLAGS = -mrelax
endif

## Compile options common for all C compilation units.
CFLAGS = $(COMMON)
CFLAGS += -Wall -gdwarf-2 -std=gnu99 -DF_CPU=28636360UL -Os -mcall-prologues -fsigned-char -ffunction-sections -fno-toplevel-reorder
CFLAGS += -Werror=implicit-function-declaration -fno-common
CFLAGS += -fdata-sections -ffreestanding -fomit-frame-pointer -fmerge-all-constants
CFLAGS += -MD -MP -MT $(*F).o -MF dep/$(@F).d
CFLAGS += $(KERNEL_OPTIONS)


## Assembly specific flags
ASMFLAGS = $(COMMON)
ASMFLAGS += $(CFLAGS)
ASMFLAGS += -x assembler-with-cpp -Wa,-gdwarf2

## Linker flags
LDFLAGS = $(COMMON)
LDFLAGS += -Wl,-Map=$(GAME).map
LDFLAGS += -Wl,-gc-sections
LDFLAGS += $(RELAX_LINK_FLAGS)


## Intel Hex file production flags
HEX_FLASH_FLAGS = -R .eeprom

HEX_EEPROM_FLAGS = -j .eeprom
HEX_EEPROM_FLAGS += --set-section-flags=.eeprom="alloc,load"
HEX_EEPROM_FLAGS += --change-section-lma .eeprom=0 --no-change-warnings


## Objects that must be built in order to link
# Petit FatFs changed its low-level SD source name from mmc.c to diskio.c in
# newer Uzebox trees. Prefer diskio.c (the layout used by UzeMOD/current custom
# kernels), but retain mmc.c compatibility for older trees.
ifneq ($(wildcard $(KERNEL_DIR)/petitfatfs/diskio.c),)
PFF_DISK_SOURCE = $(KERNEL_DIR)/petitfatfs/diskio.c
PFF_DISK_OBJECT = diskio.o
else ifneq ($(wildcard $(KERNEL_DIR)/petitfatfs/mmc.c),)
PFF_DISK_SOURCE = $(KERNEL_DIR)/petitfatfs/mmc.c
PFF_DISK_OBJECT = mmc.o
else
$(error Neither $(KERNEL_DIR)/petitfatfs/diskio.c nor mmc.c exists)
endif

OBJECTS = uzeboxVideoEngineCore.o uzeboxCore.o petriSoundEngine.o petriSoundEngineCore.o uzeboxVideoEngine.o $(PFF_DISK_OBJECT) pff.o toorumInput.o $(COPROC_OBJECTS) $(GAME).o

## Objects explicitly added by the user
LINKONLYOBJECTS =

## Include Directories
INCLUDES = -I"$(KERNEL_DIR)" -I"$(PETRI_ENGINE_DIR)"
INCLUDES += -I../audio-coproc

## Resources
PNG_SOURCES = ../data/png/font.png ../data/png/tiles.png ../data/png/border.png \
              ../data/png/hud.png ../data/png/sprites.png ../data/png/title.png \
              ../data/png/intro_frame0.png ../data/png/intro_frame1.png \
              ../data/png/intro_frame2.png ../data/png/intro_frame3.png \
              ../data/png/intro_frame4.png ../data/png/tesseract.png \
              ../data/png/quantum_monkey.png
GRAPHICS_OUTPUTS = ../data/font.inc ../data/tiles.inc ../data/border.inc \
                   ../data/hud.inc ../data/sprites.inc ../data/title.inc TOORUMSQ.DAT
GRAPHICS_STAMP = ../data/.graphics.stamp
MIDI_SOURCE = ../data/midi/song1.mid
MIDI_RAW = ../data/midiconv-output/song1.inc
MUSIC_OUTPUT = ../data/music-compressed.inc
RESOURCES = $(GRAPHICS_STAMP)

## Build
# Fail early instead of allowing an older kernel to interpret an undefined
# MIXER_TYPE_CUSTOM token as 0 in preprocessor arithmetic.
.PHONY: check-custom-kernel check-fatfs check-petri install-petri-kernel
check-fatfs:
	@echo "Petit FatFs disk backend: $(PFF_DISK_SOURCE)"

check-petri:
	@echo "Petri engine: $(PETRI_ENGINE_DIR) ($(if $(filter 1,$(PETRI_CHANNEL5)),5,4) channels, $(PETRI_AUDIO_CYCLES) cycles; tracker=$(PETRI_TRACKER), stream=$(PETRI_STREAM))"
	@test -f $(PETRI_ENGINE_DIR)/petriSoundEngine.c || { echo 'ERROR: missing petriSoundEngine.c'; exit 1; }
	@test -f $(PETRI_ENGINE_DIR)/petriSoundEngineCore.s || { echo 'ERROR: missing petriSoundEngineCore.s'; exit 1; }
	@test -f $(PETRI_ENGINE_DIR)/petriSoundEngine.h || { echo 'ERROR: missing petriSoundEngine.h'; exit 1; }

install-petri-kernel:
	cp ../kernel-petri/petriSoundEngine.c $(KERNEL_DIR)/petriSoundEngine.c
	cp ../kernel-petri/petriSoundEngineCore.s $(KERNEL_DIR)/petriSoundEngineCore.s
	cp ../kernel-petri/petriSoundEngine.h $(KERNEL_DIR)/petriSoundEngine.h
	@echo "Installed Petri engine into $(KERNEL_DIR)"

check-custom-kernel:
	@grep -q 'MIXER_TYPE_CUSTOM' $(KERNEL_DIR)/defines.h || { \
		echo 'ERROR: this Toorum build requires a kernel with MIXER_TYPE_CUSTOM support.'; exit 1; }
	@grep -q 'NO_CHANNELS' $(KERNEL_DIR)/defines.h || { \
		echo 'ERROR: this Toorum build requires custom-mixer NO_CHANNELS support.'; exit 1; }
	@grep -q 'AUDIO_OUT_HSYNC_CYCLES' $(KERNEL_DIR)/defines.h || { \
		echo 'ERROR: this Toorum build requires custom mixer timing overrides.'; exit 1; }

all: check-custom-kernel check-fatfs check-petri $(RESOURCES) $(TARGET) $(GAME).hex $(GAME).eep $(GAME).lss $(GAME).uze size

## Rebuild graphics resources
# The helper preserves the project-specific packed layout, repacks SD intro/logo
# graphics, and patches the title map/RAM tiles into TOORUMSQ.DAT.
$(GRAPHICS_STAMP): $(PNG_SOURCES) $(ASSET_TOOL)
	$(PYTHON) $(ASSET_TOOL) graphics
	@touch $@

$(UZE_PAYLOAD): $(GRAPHICS_STAMP) TOORUMSQ.DAT $(QUEST_TOOL) $(QUEST_SOURCE) $(UZE_PAYLOAD_TOOL) ../audio-coproc/player.code.bin ../audio-coproc/player.data.bin
	$(PYTHON) $(QUEST_TOOL) TOORUMSQ.DAT
	$(PYTHON) $(UZE_PAYLOAD_TOOL) TOORUMSQ.DAT $@

## Rebuild music resources
# The recovered MIDI is converted back to the exact raw midiconv-style stream
# consumed by the original mconvert configuration.
$(MIDI_RAW): $(MIDI_SOURCE) $(ASSET_TOOL)
	$(PYTHON) $(ASSET_TOOL) midi

$(MUSIC_OUTPUT): $(MIDI_RAW) ../data/music-compress.cfg
	$(UZEBIN_DIR)/mconvert ../data/music-compress.cfg

.PHONY: assets quests legacy-music petri5 verify-assets verify-audio verify-mixer verify-mouse verify-editor verify-data verify-petri verify-highscore verify-quests verify-bonus verify-runtime verify
assets: $(RESOURCES)

quests: $(UZE_PAYLOAD)
	@echo "Eight episode slots rebuilt: 3 fixed quests + 5 editor slots"

petri5:
	$(MAKE) clean
	$(MAKE) COPROC=0 PETRI_CHANNEL5=1 PETRI_CHANNEL5_NOISE=0

# The recovered MIDI pipeline is retained for archival/comparison use only.
# It is no longer linked into the game.
legacy-music: $(MUSIC_OUTPUT)

verify-assets:
	$(PYTHON) $(ASSET_TOOL) verify

verify-audio:
	$(PYTHON) ../tools/verify_audio_backend.py

verify-mixer: $(TARGET)
	$(PYTHON) ../tools/verify_mixer_core.py $(TARGET) --cycles $(PETRI_AUDIO_CYCLES)
	$(PYTHON) ../tools/verify_coproc_decoder.py $(TARGET)

verify-mouse:
	$(PYTHON) ../tools/verify_mouse_input.py

verify-editor: $(UZE_PAYLOAD)
	$(PYTHON) ../tools/verify_editor_input.py

verify-data: $(UZE_PAYLOAD)
	$(PYTHON) ../tools/verify_embedded_data.py

verify-petri:
	$(PYTHON) ../tools/verify_petri_engine.py

verify-highscore: $(UZE_PAYLOAD)
	$(PYTHON) ../tools/verify_highscore_demo.py

verify-quests: $(UZE_PAYLOAD)
	$(PYTHON) ../tools/verify_quests.py

verify-bonus:
	$(PYTHON) ../tools/verify_win_bonus.py

verify-runtime: $(UZE_PAYLOAD)
	$(PYTHON) ../tools/verify_runtime.py

verify: verify-runtime verify-assets verify-audio verify-mixer verify-mouse verify-editor verify-data verify-petri verify-highscore verify-quests verify-bonus

## Compile Kernel files

$(PFF_DISK_OBJECT): $(PFF_DISK_SOURCE)
	$(CC) $(INCLUDES) $(CFLAGS) $(KERNEL_RELAX_GUARD) -c $< -o $@

pff.o: $(KERNEL_DIR)/petitfatfs/pff.c
	$(CC) $(INCLUDES) $(CFLAGS) $(KERNEL_RELAX_GUARD) -c  $<

uzeboxVideoEngineCore.o: $(VIDEO_CORE) ../audio-coproc/videoMode3core.s ../audio-coproc/state.inc
	$(CC) $(INCLUDES) $(ASMFLAGS) $(KERNEL_RELAX_GUARD) -c  $<

# Use the user's stock kernel core verbatim. MIXER_TYPE_CUSTOM/NO_CHANNELS
# tells custom-aware kernels not to touch the stock mixer/channel startup ABI.
uzeboxCore.o: $(KERNEL_DIR)/uzeboxCore.c
	$(CC) $(INCLUDES) $(CFLAGS) $(KERNEL_RELAX_GUARD) -c $< -o $@

petriSoundEngine.o: $(PETRI_ENGINE_DIR)/petriSoundEngine.c $(PETRI_ENGINE_DIR)/petriSoundEngine.h
	$(CC) $(INCLUDES) $(CFLAGS) $(KERNEL_RELAX_GUARD) -c $< -o $@

petriSoundEngineCore.o: $(PETRI_ENGINE_DIR)/petriSoundEngineCore.s $(PETRI_ENGINE_DIR)/petriSoundEngine.h
	$(CC) $(INCLUDES) $(ASMFLAGS) $(KERNEL_RELAX_GUARD) -c $< -o $@

uzeboxVideoEngine.o: $(KERNEL_DIR)/uzeboxVideoEngine.c
	$(CC) $(INCLUDES) $(CFLAGS) $(KERNEL_RELAX_GUARD) -c  $<


## Compile game sources
toorumCoproc.o: ../audio-coproc/audio.c ../audio-coproc/audio.h ../audio-coproc/player.h ../audio-coproc/protocol.h
	$(CC) $(INCLUDES) $(CFLAGS) -c $< -o $@

../audio-coproc/player.code.bin ../audio-coproc/player.data.bin ../audio-coproc/player.h &: ../tools/build_coproc.py ../audio-coproc/player.c ../kernel-petri/petriSoundEngine.c ../kernel-petri/petriSoundEngine.h ../data/patches.inc ../data/toorum_song.inc $(wildcard ../tools/vmcc/*.py ../tools/vmcc/*.c ../tools/vmcc/include/*.h)
	$(PYTHON) ../tools/build_coproc.py
toorumInput.o: ../input/toorum_input.c ../input/toorum_input.h
	$(CC) $(INCLUDES) $(CFLAGS) -c $< -o $@



# Avoid an 87-byte SRAM lookup table for EditorEncodeTile's sparse switch.
$(GAME).o: ../$(GAME).c ../input/toorum_input.h $(GRAPHICS_STAMP) $(PETRI_ENGINE_DIR)/petriSoundEngine.h ../data/patches.inc ../data/toorum_song.inc
	$(CC) $(INCLUDES) $(CFLAGS) -fno-tree-switch-conversion $(GAME_RELAX_FLAGS) -c  $<

##Link
$(TARGET): $(OBJECTS)
	 $(CC) $(LDFLAGS) $(OBJECTS) $(LINKONLYOBJECTS) $(LIBDIRS) $(LIBS) -o $(TARGET)

%.hex: $(TARGET)
	avr-objcopy -O ihex $(HEX_FLASH_FLAGS)  $< $@

%.eep: $(TARGET)
	-avr-objcopy $(HEX_EEPROM_FLAGS) -O ihex $< $@ || exit 0

%.lss: $(TARGET)
	avr-objdump -h -S $< > $@

%.uze: %.hex $(TARGET) $(UZE_PAYLOAD) $(INFO) $(UZE_DEP_VERIFY)
	$(UZEBIN_DIR)/packrom $(GAME).hex $@ $(INFO)
	$(PYTHON) $(UZE_DEP_VERIFY) $@ $(UZE_PAYLOAD)

.PHONY: dist size
dist: $(GAME).uze
	mkdir -p ../dist
	cp $(GAME).uze ../dist/$(GAME).UZE

size: ${TARGET}
	@echo
	@avr-size -C --mcu=${MCU} ${TARGET}

## Clean target
.PHONY: clean
clean:
	-rm -rf $(OBJECTS) mmc.o diskio.o $(TARGET) $(GAME).hex $(GAME).eep $(GAME).lss $(GAME).map $(GAME).uze $(UZE_PAYLOAD) dep obj
	-rm -f ../audio-coproc/player.code.bin ../audio-coproc/player.data.bin ../audio-coproc/player.h ../audio-coproc/player.map


## Dependency directory / generated dependency files
$(OBJECTS): | dep

dep:
	@mkdir -p $@

-include $(wildcard dep/*.d)
