# Petri engine provenance and Toorum sound preservation

The reusable `kernel-petri/` engine is derived from Petri Hakkinen's original
Toorum's Quest II tracker, oscillator and SFX code. The source/reference license
is retained in `reference-original-audio/` and `kernel-petri/LICENSE-PETRI.txt`.

Toorum's default build still uses its original 1,272 bytes of instrument/order/
trackline/track data. Validation fixes their SHA-256 at:

```text
696f9dbd4f72431b78ca785c02f8f731bba39dc10cad52d20ae202d81d85234d
```

The four-channel scanline assembly remains the validated 189-cycle synthesis
path: channels 0 and 3 support triangle/pulse/noise; channels 1 and 2 use the
cycle-cheaper triangle/pulse path. The original AVR pulse sign-bit comparison and shared LFSR/noise quirks,
16-bit DDS, pulse width modulation, vibrato, ADSR, slides, arpeggio, drum and
volume effects are retained.

The four original Toorum sound effects are `PatchStruct` entries 8..11 and are
data-driven rather than a hard-coded sound-number switch. On the default
four-channel build they still capture voice 0 exactly as before.

One deliberate determinization remains: the original tune contains one
noise/percussion note beyond the original 96-entry pitch table. Petri extends
the table by octave doubling rather than depending on an undefined adjacent
PROGMEM byte layout.

The new generic features are outside that default sound path:

- optional fifth triangle/pulse voice at 221 total scanline cycles;
- optional full fifth noise voice at 236 cycles;
- optional `mconvert` compressed-MIDI song decoder.

Each feature is compile-time selectable, so Toorum does not pay RAM for the
stream decoder or fifth channel unless enabled.

## Adaptation limits

This is a source-derived Uzebox adaptation, not a claim of bit-identical
Arduino output. It generates one sample per scanline instead of filling the
original 526-byte audio buffer, and advances the player once per Uzebox VSync.
The default tune uses triangle, pulse and noise; sawtooth is not implemented
in this fixed-cycle path. Master-volume controls and safe pitch extension
are additions.

The pulse path deliberately uses the original AVR `BRMI` result after
`CP phase,pulseWidth`, including its wraparound behavior. Using unsigned
carry there changes the waveform at many phase/width pairs.

`make verify` checks the original asset hash and the mixer regression checks.
Build validation does not replace listening on hardware; no new hardware
listening comparison was performed during this cleanup.
