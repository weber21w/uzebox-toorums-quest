/*
 * Petri sound engine for Uzebox.
 *
 * Synth/player derived from Petri Hakkinen's Toorum's Quest II audio code.
 * The original frame-buffered renderer is replaced by the fixed-cycle
 * petriSoundEngineCore.s scanline mixer. Game control intentionally uses the
 * normal Uzebox audio API.
 */
#include <stdbool.h>
#include <stdint.h>
#include <stddef.h>
#include <string.h>
#include <avr/pgmspace.h>
#include <uzebox.h>

#include "petriSoundEngine.h"

/* petriSoundEngineCore.s depends on this exact packed SRAM layout. */
#define PETRI_CT_ASSERT(name, expr) typedef char name[(expr) ? 1 : -1]
PETRI_CT_ASSERT(petri_osc_size_is_14, sizeof(PetriOscillator) == 14);
PETRI_CT_ASSERT(petri_phase_offset_is_0, offsetof(PetriOscillator, phase) == 0);
PETRI_CT_ASSERT(petri_frequency_offset_is_2, offsetof(PetriOscillator, frequency) == 2);
PETRI_CT_ASSERT(petri_waveform_offset_is_4, offsetof(PetriOscillator, waveform) == 4);
PETRI_CT_ASSERT(petri_pulse_width_offset_is_5, offsetof(PetriOscillator, pulseWidth) == 5);
PETRI_CT_ASSERT(petri_amp_offset_is_6, offsetof(PetriOscillator, amp) == 6);
PETRI_CT_ASSERT(petri_noise_offset_is_8, offsetof(PetriOscillator, noise) == 8);

#define PETRI_DEFAULT_TEMPO 5
#define PETRI_MAX_NOTE      127

/* Tracker effects from the original playroutine. */
enum {
    PETRI_FX_NONE = 0,
    PETRI_FX_SLIDE_UP = 1,
    PETRI_FX_SLIDE_DOWN = 2,
    PETRI_FX_ARPEGGIO = 3,
    PETRI_FX_DRUM = 4,
    PETRI_FX_SLIDE_NOTE = 5,
    PETRI_FX_VOLUME_UP = 6,
    PETRI_FX_VOLUME_DOWN = 7
};

typedef struct __attribute__((packed)) {
    uint8_t instrument;
    uint8_t note;
    uint16_t frequency;
    uint8_t vibratoPhase;
    uint16_t pulseWidthPhase;
#if PETRI_TRACKER_SUPPORT
    uint8_t effect;
    uint16_t targetFrequency;
    uint8_t arpPhase1;
    uint8_t arpPhase2;
#endif
} PetriChannel;
#if PETRI_TRACKER_SUPPORT
PETRI_CT_ASSERT(petri_channel_size_is_12, sizeof(PetriChannel) == 12);
#else
PETRI_CT_ASSERT(petri_channel_size_is_7, sizeof(PetriChannel) == 7);
#endif

/*
 * Original table is C0..B7 (96 entries).  The tune contains a few percussion
 * notes above B7, so the table is extended by exact octave doubling rather
 * than depending on the original source's out-of-bounds PROGMEM reads.
 */
static const uint16_t petri_pitches[] PROGMEM = {
    0x0043,0x0046,0x004b,0x004f,0x0054,0x0059,0x005e,0x0064,0x006a,0x0070,0x0077,0x007e,
    0x0086,0x008d,0x0096,0x009f,0x00a8,0x00b2,0x00bd,0x00c8,0x00d4,0x00e1,0x00ee,0x00fc,
    0x010b,0x011b,0x012c,0x013e,0x0151,0x0165,0x017a,0x0191,0x01a9,0x01c2,0x01dd,0x01f9,
    0x0217,0x0237,0x0259,0x027d,0x02a3,0x02cb,0x02f5,0x0322,0x0352,0x0385,0x03ba,0x03f3,
    0x042f,0x046f,0x04b2,0x04fa,0x0546,0x0596,0x05eb,0x0645,0x06a5,0x070a,0x0775,0x07e6,
    0x085f,0x08de,0x0965,0x09f4,0x0a8c,0x0b2c,0x0bd6,0x0c8a,0x0d49,0x0e14,0x0eea,0x0fcd,
    0x10bd,0x11bc,0x12ca,0x13e8,0x1517,0x1658,0x17ac,0x1915,0x1a93,0x1c27,0x1dd4,0x1f9a,
    0x217b,0x2378,0x2594,0x27d0,0x2a2e,0x2cb0,0x2f58,0x3229,0x3524,0x384d,0x3ba6,0x3f32,
    /* C8..B8 */
    0x42f6,0x46f0,0x4b28,0x4fa0,0x545c,0x5960,0x5eb0,0x6452,0x6a48,0x709a,0x774c,0x7e64,
    /* C9..B9.  16-bit DDS naturally wraps beyond Nyquist; current tune only
       needs the first note in this row for a noise/percussion event. */
    0x85ec,0x8de0,0x9650,0x9f40,0xa8b8,0xb2c0,0xbd60,0xc8a4,0xd490,0xe134,0xee98,0xfcc8,
    /* C10..G10, present only to make malformed/debug note calls safe. */
    0x0bd8,0x1bc0,0x2ca0,0x3e80,0x5170,0x6580,0x7ac0,0x9148
};

static const int8_t petri_vibrato_sine[] PROGMEM = {
     0,  6, 12, 17, 22, 26, 29, 31, 31, 31, 29, 26, 22, 17, 12,  6,
     0, -7,-13,-18,-23,-27,-30,-32,-32,-32,-30,-27,-23,-18,-13, -7
};

#if PETRI_TRACKER_SUPPORT
static const int8_t petri_arpeggios[] PROGMEM = {
    0,4,7,-1,-1,
    0,3,7,-1,-1,
    0,4,7,10,-1,
    0,12,-1,-1,-1
};
#endif

#if PETRI_COPROC
/* Playback is entirely on the ESP in enhanced mode. Share its UART ring with
 * the inactive native player instead of taking RAM tiles away from sprites. */
union {
    struct {
        volatile PetriOscillator osc[4];
        volatile uint8_t volume[4];
        PetriChannel channel[4];
    } native;
    uint8_t brr[TQ_BRR_BYTES];
} petri_work;
__asm__(".global petri_osc\n.set petri_osc,petri_work\n"
        ".global petri_mix_volume\n.set petri_mix_volume,petri_work+56\n");
#define petri_osc petri_work.native.osc
#define petri_mix_volume petri_work.native.volume
#define petri_channel petri_work.native.channel
#else
volatile PetriOscillator petri_osc[PETRI_OSCILLATORS];
volatile uint8_t petri_mix_volume[PETRI_OSCILLATORS];
static PetriChannel petri_channel[PETRI_CHANNELS];
#endif
volatile uint16_t petri_noise = 0xACE1;
volatile uint8_t sound_enabled = 1;

#if PETRI_TRACKER_SUPPORT
static uint8_t petri_song_pos;
static uint8_t petri_track_pos;
static uint8_t petri_track_counter;
static uint8_t petri_tracker_tempo = PETRI_DEFAULT_TEMPO;
#endif
static uint8_t petri_capture_channels;
static uint8_t petri_master_volume = 0xff;
static bool petri_play_song;
static int8_t petri_song_speed;

/* Stream-song state. The byte format is the normal Uzebox mconvert STREAM
 * format, so the existing MIDI -> midiconv -> mconvert toolchain can feed
 * Petri without a new score authoring format. */
#if PETRI_STREAM_SUPPORT
static const uint8_t *petri_stream_pos;
static const uint8_t *petri_stream_loop;
static uint8_t petri_stream_delay;
static uint8_t petri_stream_channels;
static uint8_t petri_stream_volume[PETRI_CHANNELS];
static uint8_t petri_stream_expression[PETRI_CHANNELS];
#endif

/* Normal Uzebox-facing asset pointers. InitMusicPlayer() supplies the patch
 * bank. Tracker/dual-format StartSong() uses a PetriSong descriptor; a normal
 * stream-only build keeps the raw mconvert song pointer here as an opaque
 * loaded-state handle. */
static const struct PatchStruct *petri_patch_bank;
static const PetriSong *petri_current_song;

/* One data-driven FX can play at a time. With optional channel 5 enabled,
 * triangle/pulse effects use it without stealing music; full-noise channel 5
 * can host every Petri FX. Otherwise the original voice-0 capture behavior is
 * retained exactly. */
static int8_t petri_playing_fx_patch = -1;
static uint8_t petri_sound_phase;
static uint8_t petri_fx_voice;

static inline const struct PatchStruct *petri_patch(uint8_t patch)
{
    return petri_patch_bank ? &petri_patch_bank[patch] : NULL;
}

static inline uint8_t petri_patch_type(uint8_t patch)
{
    const struct PatchStruct *p = petri_patch(patch);
    return p ? pgm_read_byte(&p->type) : 0xffu;
}

static inline const void *petri_patch_pcm(uint8_t patch)
{
    const struct PatchStruct *p = petri_patch(patch);
    return p ? (const void *)(uintptr_t)pgm_read_word(&p->pcmData) : NULL;
}

static inline const void *petri_patch_cmd(uint8_t patch)
{
    const struct PatchStruct *p = petri_patch(patch);
    return p ? (const void *)(uintptr_t)pgm_read_word(&p->cmdStream) : NULL;
}

static inline const PetriInstrument *petri_instrument(uint8_t patch)
{
    if (petri_patch_type(patch) != PETRI_PATCH_INSTRUMENT)
        return NULL;
    return (const PetriInstrument *)petri_patch_cmd(patch);
}

static inline const uint8_t *petri_song_data0(void)
{
    return petri_current_song ? (const uint8_t *)(uintptr_t)pgm_read_word(&petri_current_song->data0) : NULL;
}

static inline const uint8_t *petri_song_data1(void)
{
    return petri_current_song ? (const uint8_t *)(uintptr_t)pgm_read_word(&petri_current_song->data1) : NULL;
}

static inline const uint8_t *petri_song_data2(void)
{
    return petri_current_song ? (const uint8_t *)(uintptr_t)pgm_read_word(&petri_current_song->data2) : NULL;
}

static inline uint16_t petri_pitch(uint8_t note)
{
    if (note > PETRI_MAX_NOTE)
        note = PETRI_MAX_NOTE;
    return pgm_read_word(&petri_pitches[note]);
}

static void petri_refresh_mix_volumes(void)
{
    uint8_t i;
    for (i = 0; i < PETRI_OSCILLATORS; ++i) {
        uint8_t amp = (uint8_t)(petri_osc[i].amp >> 8);
        uint16_t scaled = (uint16_t)amp * (uint16_t)(petri_master_volume + 1u);
        uint8_t volume = (uint8_t)(scaled >> 8);
        /* The inline multiply assumes original Toorum's 0..127 amplitude. */
        if (volume > 127)
            volume = 127;
        petri_mix_volume[i] = sound_enabled ? volume : 0;
    }
}

static void petri_reset_audio_channels(void)
{
    uint8_t i;
    memset((void *)petri_osc, 0, sizeof(petri_osc));
    for (i = 0; i < PETRI_OSCILLATORS; ++i)
        petri_mix_volume[i] = 0;
    petri_noise = 0xACE1;
}

static void petri_reset_player(void)
{
#if PETRI_STREAM_SUPPORT
    uint8_t i;
#endif
    memset(petri_channel, 0, sizeof(petri_channel));
#if PETRI_TRACKER_SUPPORT
    petri_song_pos = 0;
    petri_track_pos = 0;
    petri_track_counter = 0;
    petri_tracker_tempo = PETRI_DEFAULT_TEMPO;
#endif
    petri_capture_channels = 0;
    petri_playing_fx_patch = -1;
    petri_sound_phase = 0;
    petri_fx_voice = 0;
    petri_song_speed = 0;
#if PETRI_STREAM_SUPPORT
    petri_stream_pos = NULL;
    petri_stream_loop = NULL;
    petri_stream_delay = 0;
    petri_stream_channels = PETRI_CHANNELS;
    for (i = 0; i < PETRI_CHANNELS; ++i) {
        petri_stream_volume[i] = 0xff;
        petri_stream_expression[i] = 0xff;
    }
#endif
    petri_reset_audio_channels();
}

static void petri_note_off(uint8_t voice)
{
    uint16_t sustain;
    if (voice >= PETRI_CHANNELS)
        return;

    petri_osc[voice].ctrl = 0;
    sustain = (uint16_t)petri_osc[voice].sustain << 8;
    if (petri_osc[voice].amp > sustain)
        petri_osc[voice].amp = sustain;
}

static void petri_play_note(uint8_t voice, uint8_t note, uint8_t instr_num)
{
    const PetriInstrument *instr;
    uint16_t freq;

    if (voice >= PETRI_CHANNELS)
        return;
    instr = petri_instrument(instr_num);
    if (instr == NULL)
        return;
    freq = petri_pitch(note);

    petri_osc[voice].frequency = freq;
    petri_osc[voice].ctrl = 1;
    petri_osc[voice].waveform = pgm_read_byte(&instr->waveform);
#if PETRI_CHANNEL5_ENABLE && !PETRI_CHANNEL5_NOISE
    /* The low-cost fifth scanline voice is triangle/pulse only. Preserve the
     * patch's low waveform bit rather than allocating the 15-cycle noise path. */
    if (voice == 4 && petri_osc[voice].waveform > PETRI_WAVE_PULSE)
        petri_osc[voice].waveform &= 1u;
#endif
    petri_osc[voice].attack = pgm_read_byte(&instr->attack);
    petri_osc[voice].decay = pgm_read_byte(&instr->decay);
    petri_osc[voice].sustain = pgm_read_byte(&instr->sustain);
    petri_osc[voice].release = pgm_read_byte(&instr->release);
    petri_osc[voice].pulseWidth = pgm_read_byte(&instr->pulseWidth);

    petri_channel[voice].instrument = instr_num;
    petri_channel[voice].note = note;
    petri_channel[voice].frequency = freq;
    petri_channel[voice].vibratoPhase = 0;
    petri_channel[voice].pulseWidthPhase = 0;
#if PETRI_TRACKER_SUPPORT
    petri_channel[voice].effect = 0;
    petri_channel[voice].arpPhase1 = 0;
    petri_channel[voice].arpPhase2 = 0;
#endif

    if (petri_osc[voice].waveform == PETRI_WAVE_NOISE) {
        petri_noise = 0xACE1;
        petri_osc[voice].phase = 0;
    }
}

static uint8_t petri_scaled_delay(uint8_t delay)
{
    uint32_t v;
    if (delay == 0 || petri_song_speed == 0)
        return delay;
    v = (uint32_t)delay << 8;
    if (petri_song_speed < 0) {
        v += (uint32_t)(-petri_song_speed) * ((uint32_t)delay << 1);
        v >>= 8;
    } else {
        v /= (uint16_t)((1u << 8) + ((uint16_t)petri_song_speed << 1));
    }
    if (v == 0)
        v = 1;
    if (v > 255)
        v = 255;
    return (uint8_t)v;
}

#if PETRI_TRACKER_SUPPORT
static void petri_update_tracker(void)
{
    const uint8_t *order;
    const uint8_t *tracks;
    const uint8_t *tracklines;
    uint8_t track_length;
    uint8_t song_channels;
    uint8_t cadence;
    uint8_t i;

    if (petri_current_song == NULL)
        return;
    cadence = petri_scaled_delay(petri_tracker_tempo);
    if (++petri_track_counter < cadence)
        return;

    order = petri_song_data0();
    tracklines = petri_song_data1();
    tracks = petri_song_data2();
    track_length = pgm_read_byte(&petri_current_song->trackLength);
    song_channels = pgm_read_byte(&petri_current_song->channels);
    if (song_channels > PETRI_CHANNELS)
        song_channels = PETRI_CHANNELS;
    if (order == NULL || tracks == NULL || tracklines == NULL || track_length == 0 || song_channels == 0)
        return;

    for (i = 0; i < song_channels; ++i) {
        if ((petri_capture_channels & (1u << i)) == 0) {
            uint8_t trindex = pgm_read_byte(order + ((uint16_t)petri_song_pos * song_channels) + i);
            uint8_t trackline = pgm_read_byte(tracks + ((uint16_t)trindex * track_length) + petri_track_pos);
            const uint8_t *trackdata = tracklines + ((uint16_t)trackline * 3u);
            uint8_t note = pgm_read_byte(trackdata + 0);
            uint8_t instrument = pgm_read_byte(trackdata + 1);
            uint8_t packed_effect = pgm_read_byte(trackdata + 2);
            uint8_t effect = packed_effect >> 4;

            if (note < 0x80) {
                if (effect != PETRI_FX_SLIDE_NOTE)
                    petri_play_note(i, note, instrument);
            } else if (note == 0xfe) {
                petri_note_off(i);
            }

            if (effect != PETRI_FX_NONE) {
                petri_channel[i].effect = packed_effect;
                if (effect == PETRI_FX_SLIDE_NOTE) {
                    if (note < 0x80)
                        petri_channel[i].targetFrequency = petri_pitch(note);
                    else
                        petri_channel[i].effect = 0;
                } else if (effect == PETRI_FX_DRUM) {
                    petri_noise = 0xACE1;
                    petri_osc[i].waveform = PETRI_WAVE_NOISE;
                    petri_osc[i].phase = 0;
                } else if (effect == PETRI_FX_VOLUME_DOWN || effect == PETRI_FX_VOLUME_UP) {
                    petri_osc[i].ctrl = 3;
                }
            }
        }
    }

    ++petri_track_pos;
    petri_track_counter = 0;
    if (petri_track_pos == track_length) {
        ++petri_song_pos;
        if (pgm_read_byte(order + ((uint16_t)petri_song_pos * song_channels)) == 0xff)
            petri_song_pos = 0;
        petri_track_pos = 0;
    }
}

#endif

#if PETRI_STREAM_SUPPORT
static uint8_t petri_stream_read(void)
{
    return pgm_read_byte(petri_stream_pos++);
}

static uint8_t petri_stream_note_volume(uint8_t channel, uint8_t velocity)
{
    uint16_t v;
    v = (uint16_t)velocity * (uint16_t)(petri_stream_volume[channel] + 1u);
    v >>= 8;
    v = v * (uint16_t)(petri_stream_expression[channel] + 1u);
    v >>= 8;
    return (uint8_t)v;
}

static void petri_update_stream(void)
{
    uint8_t song_channels;

    if (petri_stream_delay)
        --petri_stream_delay;

    song_channels = petri_stream_channels;

    while (petri_play_song && petri_stream_delay == 0) {
        uint8_t c1 = petri_stream_read();
        uint8_t c2;
        uint8_t channel;

        if (c1 == 0xffu) {
            petri_play_song = false;
            break;
        }

        if ((c1 & 0xe0u) < 0xa0u) {
            uint8_t velocity;
            channel = c1 >> 5;
            velocity = c1 & 0x1fu;
            c2 = petri_stream_read();
            velocity |= (uint8_t)((c2 & 0x80u) >> 2);
            velocity <<= 2;
            c2 &= 0x7fu;
            if (channel < song_channels) {
                velocity = petri_stream_note_volume(channel, velocity);
                TriggerNote(channel, petri_channel[channel].instrument, c2, velocity);
            }
            continue;
        }

        c2 = c1 & 0xe0u;
        if (c2 == 0xa0u) {
            channel = c1 & 0x07u;
            c2 = petri_stream_read();
            if (channel < song_channels)
                petri_channel[channel].instrument = c2;
        } else if (c2 == 0xc0u) {
            c2 = c1 & 0x03u;
            if (c2 == 0u) {
                petri_stream_pos = petri_stream_loop;
            } else if (c2 == 1u) {
                petri_stream_loop = petri_stream_pos;
            } else if (c2 == 2u) {
                petri_play_song = false;
                break;
            } else {
                uint8_t d = (uint8_t)(((c1 & 0x1cu) >> 2) + 1u);
                if (d == 8u)
                    d = petri_stream_read();
                petri_stream_delay = petri_scaled_delay(d);
            }
        } else {
            channel = c1 & 0x07u;
            c2 = c1 & 0x18u;
            c1 = petri_stream_read();
            if (channel < song_channels) {
                if (c2 == 0x00u)
                    petri_stream_volume[channel] = (uint8_t)(c1 << 1);
                else if (c2 == 0x08u)
                    petri_stream_expression[channel] = (uint8_t)(c1 << 1);
                /* Petri patch vibrato is instrument-defined. mconvert's
                 * tremolo controller slots are deliberately ignored. */
            }
        }
    }
}

#endif

static void petri_update_effects(void)
{
    uint8_t i;

    for (i = 0; i < PETRI_CHANNELS; ++i) {
        PetriChannel *chan;
        const PetriInstrument *instr;
        uint16_t f;
        uint8_t effect;
        uint8_t param;

        if (petri_capture_channels & (1u << i))
            continue;

        chan = &petri_channel[i];
        instr = petri_instrument(chan->instrument);
        if (instr == NULL)
            continue;
        f = chan->frequency;

        /* Vibrato. */
        {
            uint8_t vibscaler = (uint8_t)(f >> 4);
            int8_t sine = (int8_t)pgm_read_byte(&petri_vibrato_sine[chan->vibratoPhase >> 3]);
            int8_t depth = (int8_t)pgm_read_byte(&instr->vibratoDepth);
            int16_t vib = ((int16_t)sine * (int16_t)depth) >> 5;
            vib = (vib * (int16_t)vibscaler) >> 3;
            f = (uint16_t)((int16_t)f + vib);
            chan->vibratoPhase += pgm_read_byte(&instr->vibratoSpeed);
        }

        /* Pulse-width modulation. */
        {
            uint8_t speed = pgm_read_byte(&instr->pulseWidthSpeed);
            if (speed != 0) {
                uint8_t phase;
                uint8_t width;
                chan->pulseWidthPhase += (uint16_t)speed << 4;
                phase = (uint8_t)(chan->pulseWidthPhase >> 8);
                if (phase < 128)
                    width = (uint8_t)(phase << 1);
                else
                    width = (uint8_t)((255u - phase) << 1);
                petri_osc[i].pulseWidth = (uint8_t)((((uint16_t)width * 235u) >> 8) + 10u);
            }
        }

#if PETRI_TRACKER_SUPPORT
        effect = chan->effect >> 4;
        param = chan->effect & 0x0f;

        switch (effect) {
        case PETRI_FX_SLIDE_UP:
            chan->frequency = (uint16_t)(chan->frequency + ((uint16_t)param << 2));
            break;

        case PETRI_FX_SLIDE_DOWN: {
            uint16_t amount = (uint16_t)param << 2;
            chan->frequency = (chan->frequency > amount) ? (uint16_t)(chan->frequency - amount) : 0;
            break;
        }

        case PETRI_FX_ARPEGGIO: {
            int8_t transpose;
            uint8_t arp = param ? (uint8_t)(param - 1u) : 0;
            transpose = (int8_t)pgm_read_byte(&petri_arpeggios[(uint8_t)(arp * 5u + chan->arpPhase2)]);
            if (transpose == -1) {
                chan->arpPhase2 = 0;
                transpose = 0;
            }
            if (++chan->arpPhase1 >= 2) {
                chan->arpPhase1 = 0;
                ++chan->arpPhase2;
            }
            f = petri_pitch((uint8_t)(chan->note + transpose));
            break;
        }

        case PETRI_FX_DRUM:
            if (chan->arpPhase1++ == (uint8_t)(param + 1u))
                petri_osc[i].waveform = pgm_read_byte(&instr->waveform);
            break;

        case PETRI_FX_SLIDE_NOTE:
            if (chan->targetFrequency > chan->frequency) {
                uint16_t n = (uint16_t)(chan->frequency + ((uint16_t)param << 1));
                chan->frequency = (n > chan->targetFrequency) ? chan->targetFrequency : n;
            } else if (chan->targetFrequency < chan->frequency) {
                uint16_t amount = (uint16_t)param << 1;
                uint16_t n = (chan->frequency > amount) ? (uint16_t)(chan->frequency - amount) : 0;
                chan->frequency = (n < chan->targetFrequency) ? chan->targetFrequency : n;
            }
            break;

        case PETRI_FX_VOLUME_DOWN: {
            uint16_t amount = (uint16_t)param << 5;
            petri_osc[i].amp = (petri_osc[i].amp > amount) ? (uint16_t)(petri_osc[i].amp - amount) : 0;
            break;
        }

        case PETRI_FX_VOLUME_UP: {
            uint16_t amount = (uint16_t)param << 3;
            uint16_t amp = (uint16_t)(petri_osc[i].amp + amount);
            if (amp < petri_osc[i].amp || amp > 0x7fff)
                amp = 0x7fff;
            petri_osc[i].amp = amp;
            break;
        }

        default:
            break;
        }
#else
        (void)effect;
        (void)param;
#endif

        petri_osc[i].frequency = f;
    }
}

static void petri_update_envelopes(void)
{
    uint8_t i;

    for (i = 0; i < PETRI_OSCILLATORS; ++i) {
        if (petri_osc[i].ctrl == 1) {
            uint32_t amp = (uint32_t)petri_osc[i].amp + ((uint16_t)petri_osc[i].attack << 8);
            if (amp >= 0x7fffUL) {
                amp = 0x7fff;
                petri_osc[i].ctrl = 2;
            }
            petri_osc[i].amp = (uint16_t)amp;
        } else if (petri_osc[i].ctrl == 2) {
            int16_t amp = (int16_t)petri_osc[i].amp - ((int16_t)petri_osc[i].decay << 8);
            int16_t sustain = (int16_t)((uint16_t)petri_osc[i].sustain << 8);
            if (amp < sustain)
                amp = sustain;
            petri_osc[i].amp = (uint16_t)amp;
        } else if (petri_osc[i].ctrl == 0) {
            int16_t amp = (int16_t)petri_osc[i].amp - ((int16_t)petri_osc[i].release << 4);
            if (amp < 0)
                amp = 0;
            petri_osc[i].amp = (uint16_t)amp;
        }
    }
}

static void petri_stop_sound(void)
{
    uint8_t i;
    for (i = 0; i < PETRI_CHANNELS; ++i) {
        if (petri_capture_channels & (1u << i))
            petri_osc[i].frequency = 0;
    }
    petri_playing_fx_patch = -1;
    petri_capture_channels = 0;
}

static void petri_play_sound(uint8_t patch, uint8_t volume, bool retrig)
{
    const PetriFxHeader *header;
    uint8_t waveform;
    uint8_t voice = 0;

    if (petri_patch_type(patch) != PETRI_PATCH_FX)
        return;
    if (!retrig && petri_playing_fx_patch == (int8_t)patch)
        return;

    header = (const PetriFxHeader *)petri_patch_pcm(patch);
    if (header == NULL || petri_patch_cmd(patch) == NULL)
        return;
    waveform = pgm_read_byte(&header->waveform);

#if PETRI_CHANNEL5_ENABLE
  #if PETRI_CHANNEL5_NOISE
    voice = 4;
  #else
    if (waveform <= PETRI_WAVE_PULSE)
        voice = 4;
  #endif
#endif

    petri_capture_channels = (uint8_t)(1u << voice);
    petri_playing_fx_patch = (int8_t)patch;
    petri_sound_phase = 0;
    petri_fx_voice = voice;

    petri_osc[voice].frequency = 0;
    petri_osc[voice].waveform = waveform;
    petri_osc[voice].pulseWidth = pgm_read_byte(&header->pulseWidth);
    petri_osc[voice].frequency = pgm_read_word(&header->frequency);
    petri_osc[voice].phase = 0;
    petri_osc[voice].amp = (volume == 0xffu) ? 0x7fffu : (uint16_t)((uint16_t)(volume >> 1) << 8);
    petri_osc[voice].ctrl = 3;
}

static void petri_update_sounds(void)
{
    const PetriFxHeader *header;
    const PetriFxSegment *segments;
    uint8_t segment_count;
    uint8_t phase;
    uint16_t cursor = 0;
    uint8_t i;
    uint8_t voice;

    if (petri_playing_fx_patch < 0)
        return;

    header = (const PetriFxHeader *)petri_patch_pcm((uint8_t)petri_playing_fx_patch);
    segments = (const PetriFxSegment *)petri_patch_cmd((uint8_t)petri_playing_fx_patch);
    if (header == NULL || segments == NULL) {
        petri_stop_sound();
        return;
    }

    voice = petri_fx_voice;
    segment_count = pgm_read_byte(&header->segmentCount);
    phase = ++petri_sound_phase;

    for (i = 0; i < segment_count; ++i) {
        const PetriFxSegment *seg = &segments[i];
        uint8_t frames = pgm_read_byte(&seg->frames);
        uint8_t repeat = pgm_read_byte(&seg->repeat);
        uint16_t span;

        if (frames == 0 || repeat == 0)
            continue;
        span = (uint16_t)frames * (uint16_t)repeat;

        if ((uint16_t)phase <= cursor + span) {
            uint16_t local = (uint16_t)phase - cursor;
            int16_t frequency_delta = (int16_t)pgm_read_word(&seg->frequencyDelta);
            int16_t amplitude_delta = (int16_t)pgm_read_word(&seg->amplitudeDelta);
            int32_t frequency = (int32_t)petri_osc[voice].frequency + frequency_delta;
            int32_t amplitude = (int32_t)petri_osc[voice].amp + amplitude_delta;

            if (frequency < 0)
                frequency = 0;
            else if (frequency > 65535L)
                frequency = 65535L;
            if (amplitude < 0)
                amplitude = 0;
            else if (amplitude > 0x7fffL)
                amplitude = 0x7fffL;
            petri_osc[voice].frequency = (uint16_t)frequency;
            petri_osc[voice].amp = (uint16_t)amplitude;

            if ((local % frames) == 0) {
                uint16_t end_frequency = pgm_read_word(&seg->endFrequency);
                uint8_t end_waveform = pgm_read_byte(&seg->endWaveform);
                uint8_t end_pulse_width = pgm_read_byte(&seg->endPulseWidth);
                if (end_frequency != 0xffffu)
                    petri_osc[voice].frequency = end_frequency;
                if (end_waveform != 0xffu)
                    petri_osc[voice].waveform = end_waveform;
                if (end_pulse_width != 0xffu)
                    petri_osc[voice].pulseWidth = end_pulse_width;
            }

            if (i == (uint8_t)(segment_count - 1u) && local == span)
                petri_stop_sound();
            return;
        }
        cursor += span;
    }
    petri_stop_sound();
}

/* ------------------------------------------------------------------------- */
/* Uzebox sound API. The public calls are the normal kernel interface.       */
/* ------------------------------------------------------------------------- */

void InitCustomMixer(void)
{
    petri_reset_audio_channels();
}

void InitMusicPlayer(const struct PatchStruct *patches)
{
    petri_patch_bank = patches;
    petri_current_song = NULL;
    petri_master_volume = 0xff;
    petri_play_song = false;
    sound_enabled = 1;
    petri_reset_player();
}

void StartSong(const char *song)
{
#if PETRI_TRACKER_SUPPORT
    uint8_t format;
#endif
#if PETRI_TRACKER_SUPPORT
    uint8_t tempo;
#endif
#if PETRI_STREAM_SUPPORT
    uint8_t i;
#endif

    /* Keep one opaque non-NULL song pointer for ResumeSong()/loaded-state. In a
     * stream-only build this points directly at raw mconvert bytes; no PetriSong
     * wrapper is required. */
    petri_current_song = (const PetriSong *)song;
#if PETRI_COPROC
    if (tq_mix_mode) {
        petri_play_song = song != NULL;
        petri_song_speed = 0;
        tq_mailbox[7] = 0;
        PetriCoprocSong(song ? 1 : 0);
        return;
    }
#endif
    petri_reset_player();
    if (song == NULL) {
        petri_play_song = false;
        return;
    }

#if PETRI_STREAM_SUPPORT && !PETRI_TRACKER_SUPPORT
    petri_stream_pos = (const uint8_t *)song;
    petri_stream_loop = petri_stream_pos;
    petri_stream_channels = PETRI_CHANNELS;
    for (i = 0; i < PETRI_CHANNELS; ++i) {
        petri_stream_volume[i] = 0xff;
        petri_stream_expression[i] = 0xff;
        petri_channel[i].instrument = 0;
    }
    petri_play_song = true;
    return;
#else
    format = pgm_read_byte(&petri_current_song->format);
#if PETRI_TRACKER_SUPPORT
    if (format == PETRI_SONG_TRACKER) {
        tempo = pgm_read_byte(&petri_current_song->tempo);
        petri_tracker_tempo = tempo ? tempo : PETRI_DEFAULT_TEMPO;
        petri_play_song = true;
        return;
    }
#endif
#if PETRI_STREAM_SUPPORT
    if (format == PETRI_SONG_STREAM) {
        petri_stream_pos = petri_song_data0();
        petri_stream_loop = petri_stream_pos;
        petri_stream_channels = pgm_read_byte(&petri_current_song->channels);
        if (petri_stream_channels > PETRI_CHANNELS)
            petri_stream_channels = PETRI_CHANNELS;
        for (i = 0; i < PETRI_CHANNELS; ++i) {
            petri_stream_volume[i] = 0xff;
            petri_stream_expression[i] = 0xff;
            petri_channel[i].instrument = 0;
        }
        petri_play_song = (petri_stream_pos != NULL);
        return;
    }
#endif
    petri_play_song = false;
#endif
}

void StopSong(void)
{
    uint8_t i;
    petri_play_song = false;
#if PETRI_COPROC
    if (tq_mix_mode) { PetriCoprocSong(0); return; }
#endif
    for (i = 0; i < PETRI_CHANNELS; ++i) {
        if ((petri_capture_channels & (1u << i)) == 0)
            petri_note_off(i);
    }
}

void ResumeSong(void)
{
    if (petri_current_song != NULL)
        petri_play_song = true;
#if PETRI_COPROC
    if (tq_mix_mode && petri_current_song)
        PetriCoprocSong((tq_mailbox[1] & 1) ? 1 : 2);
#endif
}

void SetMasterVolume(unsigned char vol)
{
    petri_master_volume = vol;
#if PETRI_COPROC
    if (tq_mix_mode) { tq_mailbox[6] = vol; tq_mailbox_dirty = 1; return; }
#endif
    petri_refresh_mix_volumes();
}

uint8_t GetMasterVolume(void)
{
    return petri_master_volume;
}

void TriggerFx(unsigned char patch, unsigned char volume, bool retrig)
{
#if PETRI_COPROC
    if (tq_mix_mode) { PetriCoprocFx(patch, volume, retrig); return; }
#endif
    petri_play_sound(patch, volume, retrig);
}

void TriggerNote(unsigned char voice, unsigned char patch, unsigned char note, unsigned char volume)
{
#if PETRI_COPROC
    if (tq_mix_mode) { PetriCoprocNote(voice, patch, note, volume); return; }
#endif
    if (voice >= PETRI_CHANNELS)
        return;
    if (volume == 0) {
        petri_note_off(voice);
        return;
    }
    petri_play_note(voice, note, patch);
    petri_osc[voice].amp = (uint16_t)((uint16_t)(volume >> 1) << 8);
    if (petri_osc[voice].amp > 0x7fff)
        petri_osc[voice].amp = 0x7fff;
}

void EnableSoundEngine(void)
{
    sound_enabled = 1;
#if PETRI_COPROC
    if (tq_mix_mode) { tq_mailbox[8] = 1; tq_mailbox_dirty = 1; return; }
#endif
    petri_refresh_mix_volumes();
}

void DisableSoundEngine(void)
{
#if PETRI_COPROC
    /* Keep servicing the link while muted, including the next enable command. */
    if (tq_mix_mode) { tq_mailbox[8] = 0; tq_mailbox_dirty = 1; return; }
#endif
    sound_enabled = 0;
    petri_refresh_mix_volumes();
}

void SetSongSpeed(s8 speed)
{
    petri_song_speed = speed;
#if PETRI_COPROC
    if (tq_mix_mode) { tq_mailbox[7] = (uint8_t)speed; tq_mailbox_dirty = 1; }
#endif
}

s8 GetSongSpeed(void)
{
    return petri_song_speed;
}

bool IsSongPlaying(void)
{
    return petri_play_song;
}

#if PETRI_COPROC
uint8_t PetriSetEnhanced(uint8_t enhanced)
{
    if (!!enhanced == !!tq_mix_mode) return 1;
    if (!enhanced) {
        PetriCoprocDeactivate();
        return 1;
    }
    if (!tq_coproc_ready) return 0;
    tq_mailbox[6] = petri_master_volume;
    tq_mailbox[7] = (uint8_t)petri_song_speed;
    tq_mailbox[8] = sound_enabled;
    PetriCoprocSong(petri_current_song ? (petri_play_song ? 1 : 3) : 0);
    return PetriCoprocActivate();
}

void PetriCoprocFallback(void)
{
    /* A lost link restarts the current tune on AVR. The game continues. */
    const char *song = (const char *)petri_current_song;
    bool playing = petri_play_song;
    uint8_t volume = petri_master_volume;
    int8_t speed = petri_song_speed;
    uint8_t enabled = tq_mailbox[8];
    petri_reset_player();
    if (song) StartSong(song);
    if (!playing) StopSong();
    SetMasterVolume(volume);
    SetSongSpeed(speed);
    if (!enabled) DisableSoundEngine();
    else ProcessMusic();
}
#endif

/* Called once per VSync in native mode; enhanced mode bypasses this frame's
 * player stack entirely so editor SD operations keep adequate stack room. */
void ProcessMusic(void)
{
    petri_update_sounds();

    if (petri_play_song) {
#if PETRI_TRACKER_SUPPORT && PETRI_STREAM_SUPPORT
        uint8_t format = pgm_read_byte(&petri_current_song->format);
        if (format == PETRI_SONG_TRACKER)
            petri_update_tracker();
        else if (format == PETRI_SONG_STREAM)
            petri_update_stream();
#elif PETRI_TRACKER_SUPPORT
        petri_update_tracker();
#elif PETRI_STREAM_SUPPORT
        petri_update_stream();
#endif
        petri_update_effects();
    }

    petri_update_envelopes();
    petri_refresh_mix_volumes();
}
