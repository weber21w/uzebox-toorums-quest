# Petri stock-style Uzebox audio interface

Petri is now an actual alternate Uzebox sound engine, not a Toorum API shim.
Game code uses the normal kernel calls directly:

```c
InitMusicPlayer(patches);
StartSong(song1);
TriggerNote(channel, patch, note, volume);
TriggerFx(patch, volume, retrig);
StopSong();
ResumeSong();
SetMasterVolume(volume);
GetMasterVolume();
SetSongSpeed(speed);
GetSongSpeed();
EnableSoundEngine();
DisableSoundEngine();
IsSongPlaying();
```

The normal kernel `PatchStruct` selects Petri instruments and data-driven sound
effects. Native tracker songs use a `PetriSong` descriptor. In the normal
stream-only configuration, `StartSong()` accepts the raw `mconvert` compressed-
MIDI array directly, matching the stock STREAM call pattern.

This preserves the stock programming model while allowing Petri to use its own
compact channel state and oscillator synthesis rather than the stock
`MixerStruct` representation.
