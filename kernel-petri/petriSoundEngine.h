/*
 * Petri sound engine for Uzebox
 *
 * Synth/player derived from Petri Hakkinen's Toorum's Quest II audio code.
 * Public game control uses the normal Uzebox audio API:
 *   InitMusicPlayer, StartSong, StopSong, ResumeSong, TriggerFx, TriggerNote,
 *   SetMasterVolume, GetMasterVolume, SetSongSpeed, GetSongSpeed,
 *   EnableSoundEngine, DisableSoundEngine and IsSongPlaying.
 *
 * This header supplies the API when NO_CHANNELS hides the stock declarations,
 * along with Petri-specific patch/song payloads and build knobs.
 */
#ifndef PETRI_SOUND_ENGINE_H
#define PETRI_SOUND_ENGINE_H

#include <stdint.h>
#include <stdbool.h>
#include <uzebox.h>

#ifndef PETRI_COPROC
#define PETRI_COPROC 0
#endif
#if PETRI_COPROC
#include "../audio-coproc/audio.h"
#endif

#if NO_CHANNELS
void InitMusicPlayer(const struct PatchStruct *patches);
void StartSong(const char *song);
void StopSong(void);
void ResumeSong(void);
void TriggerNote(uint8_t voice, uint8_t patch, uint8_t note, uint8_t volume);
void TriggerFx(uint8_t patch, uint8_t volume, bool retrig);
void SetMasterVolume(uint8_t volume);
uint8_t GetMasterVolume(void);
void SetSongSpeed(int8_t speed);
int8_t GetSongSpeed(void);
bool IsSongPlaying(void);
#endif

#ifndef PETRI_TRACKER_SUPPORT
#define PETRI_TRACKER_SUPPORT 1
#endif
#ifndef PETRI_STREAM_SUPPORT
#define PETRI_STREAM_SUPPORT 1
#endif
#if !PETRI_TRACKER_SUPPORT && !PETRI_STREAM_SUPPORT
#error "Petri requires PETRI_TRACKER_SUPPORT and/or PETRI_STREAM_SUPPORT"
#endif

#ifndef PETRI_CHANNEL5_ENABLE
#define PETRI_CHANNEL5_ENABLE 0
#endif

#ifndef PETRI_CHANNEL5_NOISE
#define PETRI_CHANNEL5_NOISE 0
#endif

#if PETRI_CHANNEL5_ENABLE
#define PETRI_CHANNELS 5
#else
#define PETRI_CHANNELS 4
#endif

#define PETRI_OSCILLATORS PETRI_CHANNELS
#define PETRI_MUSIC_CHANNELS PETRI_CHANNELS

#if PETRI_COPROC
  #define PETRI_AUDIO_CYCLES 224
#elif PETRI_CHANNEL5_ENABLE
  #if PETRI_CHANNEL5_NOISE
    #define PETRI_AUDIO_CYCLES 236
  #else
    #define PETRI_AUDIO_CYCLES 221
  #endif
#else
  #define PETRI_AUDIO_CYCLES 189
#endif

#define PETRI_WAVE_TRIANGLE 0
#define PETRI_WAVE_PULSE    1
#define PETRI_WAVE_SAWTOOTH 2
#define PETRI_WAVE_NOISE    3

/* PatchStruct.type values owned by this engine. */
#define PETRI_PATCH_INSTRUMENT 0x80u
#define PETRI_PATCH_FX         0x81u

/* Song descriptor formats. */
#define PETRI_SONG_TRACKER 0x50u
#define PETRI_SONG_STREAM  0x51u

/* Keep this exact packed layout in sync with petriSoundEngineCore.s. */
typedef struct __attribute__((packed)) PetriOscillator {
    uint16_t phase;       /* +0 */
    uint16_t frequency;   /* +2 */
    uint8_t  waveform;    /* +4 */
    uint8_t  pulseWidth;  /* +5 */
    uint16_t amp;         /* +6: hi8 is 0..127 mixer amplitude */
    int8_t   noise;       /* +8: held noise sample */
    uint8_t  ctrl;        /* +9: 0 release, 1 attack, 2 decay, 3 manual */
    uint8_t  attack;      /* +10 */
    uint8_t  decay;       /* +11 */
    uint8_t  sustain;     /* +12 */
    uint8_t  release;     /* +13 */
} PetriOscillator;

/* Instrument body referenced by PatchStruct.cmdStream for
 * PETRI_PATCH_INSTRUMENT. */
typedef struct __attribute__((packed)) PetriInstrument {
    uint8_t waveform;
    uint8_t attack;
    uint8_t decay;
    uint8_t sustain;
    uint8_t release;
    uint8_t pulseWidth;
    uint8_t pulseWidthSpeed;
    uint8_t vibratoDepth;
    uint8_t vibratoSpeed;
} PetriInstrument;

/*
 * Tracker builds pass StartSong() a PROGMEM PetriSong descriptor. A dual-format
 * tracker+stream build also uses a descriptor to identify the payload format.
 *
 * A PETRI_STREAM_SUPPORT=1 / PETRI_TRACKER_SUPPORT=0 build is deliberately more
 * stock-like: StartSong() accepts the raw mconvert byte array directly, so the
 * usual MIDI -> midiconv -> mconvert output symbol needs no wrapper.
 *
 * PETRI_SONG_TRACKER:
 *   data0 = order table, data1 = 3-byte trackline table, data2 = tracks
 *   channels/tempo/trackLength are used.
 *
 * PETRI_SONG_STREAM (dual-format builds):
 *   data0 = normal mconvert compressed-MIDI stream
 *   channels limits accepted MIDI channels; data1/data2/tempo/trackLength are
 *   ignored.
 */
typedef struct __attribute__((packed)) PetriSong {
    uint8_t format;
    uint8_t channels;
    uint8_t tempo;
    uint8_t trackLength;
    const uint8_t *data0;
    const uint8_t *data1;
    const uint8_t *data2;
} PetriSong;

#define PETRI_TRACKER_SONG(order_, tracklines_, tracks_, length_, tempo_, channels_) \
    { PETRI_SONG_TRACKER, (channels_), (tempo_), (length_), \
      (const uint8_t *)(order_), (const uint8_t *)(tracklines_), (const uint8_t *)(tracks_) }

#define PETRI_STREAM_SONG(stream_, channels_) \
    { PETRI_SONG_STREAM, (channels_), 0, 0, (const uint8_t *)(stream_), 0, 0 }

/* PETRI_PATCH_FX uses PatchStruct.pcmData -> PetriFxHeader and
 * PatchStruct.cmdStream -> PetriFxSegment[]. */
typedef struct __attribute__((packed)) PetriFxHeader {
    uint8_t waveform;
    uint8_t pulseWidth;
    uint16_t frequency;
    uint8_t segmentCount;
} PetriFxHeader;

typedef struct __attribute__((packed)) PetriFxSegment {
    uint8_t frames;
    uint8_t repeat;
    int16_t frequencyDelta;
    int16_t amplitudeDelta;
    uint16_t endFrequency; /* 0xffff = unchanged */
    uint8_t endWaveform;   /* 0xff = unchanged */
    uint8_t endPulseWidth; /* 0xff = unchanged */
} PetriFxSegment;

extern volatile PetriOscillator petri_osc[PETRI_OSCILLATORS];
extern volatile uint16_t petri_noise;
extern volatile uint8_t petri_mix_volume[PETRI_OSCILLATORS];
extern volatile uint8_t sound_enabled;

/* Upstream custom-mixer startup hook, called before interrupts are enabled. */
void InitCustomMixer(void);

/* Called once per VSync by petriSoundEngineCore.s. */
void ProcessMusic(void);

#endif
