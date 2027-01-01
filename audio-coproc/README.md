# Optional UzeNet enhanced audio

The normal build probes a connected UzeNet coprocessor at boot. Compatible
ESP8266/ESP32 firmware runs the existing Petri tracker, envelopes and SFX in
its generic VM and APU. The AVR plays the BRR4-f01 stream at **31,468 Hz**,
with two real DAC writes per scanline, including the vertical blanking lines.
Short Gaussian-interpolated triangle/pulse tables and a light low-pass filter
improve smoothness while keeping the ESP8266 within its frame budget. The
score and patch data are unchanged. Noise uses the APU's LFSR.

Use current UzeNet custom firmware with VM, `SYS_APU_WRITE`, APU sample mapping,
and BRR4-f01 output (format 8). A normal AT-only Wi-Fi module cannot supply this
audio. The game uses the UART solely for local coprocessor audio. No network
connection or multiplayer is involved, and it does not flash the module.

Without compatible hardware, the same UZE uses the original AVR Petri
synthesizer at 15,734 Hz. Hold **SELECT while booting** to force that mode.
In the pause menu, select **AUDIO** and use **LEFT** for **ORIGINAL** or
**RIGHT** for **ENHANCED**, then press **START** to resume. Switching backends
restarts the tune; the separate **MUSIC** on/off setting is preserved.
The boot probe still runs with SELECT held so enhanced audio can be enabled
later from the menu. Switching reuses the loaded coprocessor program and keeps
the pause screen's saved graphics and SD file position intact. The selection
lasts until changed or the game is reset.
A stalled link or repeated underruns releases the UART and restarts the
current tune on AVR; gameplay continues. This is a restart, not a seamless
musical handoff. An unsupported or busy module falls back at startup.

In CUzeboxEX, enable the ESP module serial route and ESP8266/ESP32 emulation.
The UZE marks the peripheral as supported, without changing emulator defaults.
The emulator's audio scope should report 31,468 Hz in enhanced mode and
15,734 Hz in native mode. Hardware timing and analog output still need an
on-console listening test.

Build the default package with `make -C default`; build the original-only
profile with `make -C default clean` followed by `make -C default COPROC=0`.
Use a clean build when switching profiles. The default's native fallback and
streaming paths both take 224 mixer cycles; the original-only build retains
the 189-cycle mixer. The fifth-channel profiles require `COPROC=0`.

The VM compiler is bundled in `tools/vmcc`. `tools/build_coproc.py` combines
the existing engine and assets with `player.c`; its generated code and data
are appended after the two high-score sectors in packrom's dependency.
The payload is sector-padded. **Copy only `TOORUMQU.UZE` to the SD card.**

The 234-byte UART ring shares storage with the inactive AVR audio arrays.
The game allocates its actual 20 sprites (player plus four enemies), retains
all 36 RAM tiles, and avoids an 87-byte compiler-generated editor lookup table
in SRAM. Coprocessor state fills otherwise unused Mode 3 alignment padding.
Boot-only packet scratch uses RAM tiles before the intro loads them.
The boot handshake allows 50 ms for firmware BREAK cleanup, probes common UART
rates, and verifies PONG before switching to 298,295 baud. Both uploads and
streaming use that rate; every 64-byte upload chunk is paced with a PING reply.
The VM requests a 9 KiB arena, checked against the compiled player size.

`make verify` executes the linked AVR decoder over its UART, header, wrap,
underrun, sync and ABI paths, checks its BRR arithmetic, and retains the native
mixer's exhaustive pulse checks. `tools/test_coproc_emulator.py` is the optional
CUzeboxEX integration test. The firmware VM test can also be run against a
local UzeNet SDK using `tools/test_coproc_vm.py`.

Code provenance: the decoder and two video assembly files were adapted from
the user's UzeNet Uzesweeper tree, revision
`b43130c714a584ab8d2e6fbad771b583ca07840b`, preserving their Uzebox GPL headers.
Unrelated overlay and multiplayer changes were excluded. The transport follows
that tree's generic coprocessor protocol. Lolo supplied the 31.468 kHz reference;
no Lolo or Uzesweeper music is included.
