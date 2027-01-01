/*
 * Petri sound engine scanline mixer for Uzebox.
 *
 * Four Petri oscillators are always present (noise on channels 0 and 3). An optional fifth oscillator
 * can be compiled as a 32-cycle triangle/pulse voice, or as a full 47-cycle
 * triangle/pulse/noise voice. The four-channel path is the exact validated
 * Toorum mixer and remains 189 cycles including RET.
 *
 * Timing:
 *   PETRI_CHANNEL5_ENABLE=0                     189 cycles
 *   PETRI_CHANNEL5_ENABLE=1, NOISE=0           221 cycles
 *   PETRI_CHANNEL5_ENABLE=1, NOISE=1           236 cycles
 *
 * In:       ZL = video phase (1 pre/post-eq, 2 HSync, 0 no sync)
 * Destroys: Z, r0, r1 (same contract as the stock inline mixer)
 */
#include <avr/io.h>
#include <defines.h>

#ifndef PETRI_CHANNEL5_ENABLE
#define PETRI_CHANNEL5_ENABLE 0
#endif
#ifndef PETRI_CHANNEL5_NOISE
#define PETRI_CHANNEL5_NOISE 0
#endif

#if PETRI_COPROC
  #define PETRI_EXPECTED_CYCLES 224
#elif PETRI_CHANNEL5_ENABLE
  #if PETRI_CHANNEL5_NOISE
    #define PETRI_EXPECTED_CYCLES 236
  #else
    #define PETRI_EXPECTED_CYCLES 221
  #endif
#else
  #define PETRI_EXPECTED_CYCLES 189
#endif

#if SOUND_MIXER != MIXER_TYPE_CUSTOM
#error "Petri mixer requires SOUND_MIXER=MIXER_TYPE_CUSTOM"
#endif
#if AUDIO_OUT_HSYNC_CYCLES != PETRI_EXPECTED_CYCLES
#error "Petri AUDIO_OUT_HSYNC_CYCLES does not match selected channel configuration"
#endif
#if AUDIO_OUT_VSYNC_CYCLES != PETRI_EXPECTED_CYCLES
#error "Petri AUDIO_OUT_VSYNC_CYCLES does not match selected channel configuration"
#endif
#if UART != 0
#error "Petri scanline mixer currently requires UART=0"
#endif

#define PETRI_OSC_SIZE       14
#define PETRI_PHASE_LO       0
#define PETRI_PHASE_HI       1
#define PETRI_FREQ_LO        2
#define PETRI_FREQ_HI        3
#define PETRI_WAVEFORM       4
#define PETRI_PULSE_WIDTH    5
#define PETRI_NOISE_SAMPLE   8

.extern petri_osc
.extern petri_noise
.extern petri_mix_volume
.extern sound_enabled
.extern ProcessMusic

.global update_sound
.global process_music

.section .text

/* Load phase, add frequency. Leaves phase in Z and uses r16 as scratch.
 * 10 cycles. Phase is stored after waveform generation because the original
 * noise generator can subtract 0x4000 from the oscillator phase. */
.macro PETRI_PHASE_ADD ch
    lds   ZL, petri_osc + (\ch * PETRI_OSC_SIZE) + PETRI_PHASE_LO
    lds   ZH, petri_osc + (\ch * PETRI_OSC_SIZE) + PETRI_PHASE_HI
    lds   r16,petri_osc + (\ch * PETRI_OSC_SIZE) + PETRI_FREQ_LO
    add   ZL, r16
    lds   r16,petri_osc + (\ch * PETRI_OSC_SIZE) + PETRI_FREQ_HI
    adc   ZH, r16
.endm

/* Store the possibly noise-adjusted phase. 4 cycles. */
.macro PETRI_PHASE_STORE ch
    sts   petri_osc + (\ch * PETRI_OSC_SIZE) + PETRI_PHASE_LO, ZL
    sts   petri_osc + (\ch * PETRI_OSC_SIZE) + PETRI_PHASE_HI, ZH
.endm

/* Triangle/pulse dispatcher. Waveform byte must be in r17.
 * Returns signed sample in r16. Exactly 10 cycles on either path. */
.macro PETRI_TONE_BODY tag ch
    sbrc  r17,0
    rjmp  petri_pulse_\tag

    /* Triangle: phase<128 ? phase-64 : (255-phase)-63. */
    mov   r16,ZH
    sbrc  r16,7
    com   r16
    subi  r16,64
    sbrc  ZH,7
    inc   r16
    rjmp  petri_tone_done_\tag

petri_pulse_\tag:
    /* Preserve the original AVR mixer's BRMI test on (phase - pulseWidth).
     * LDI/NOP leave N unchanged; both branches take exactly seven cycles. */
    lds   r16,petri_osc + (\ch * PETRI_OSC_SIZE) + PETRI_PULSE_WIDTH
    cp    ZH,r16
    ldi   r16,-64
    nop
    brmi  petri_tone_done_\tag
    ldi   r16,63

petri_tone_done_\tag:
.endm

/* Channels 1/2 only need triangle and pulse. 12 cycles including waveform
 * load, exactly balanced for both waveforms. */
.macro PETRI_WAVE_TONE tag ch
    lds   r17,petri_osc + (\ch * PETRI_OSC_SIZE) + PETRI_WAVEFORM
    PETRI_TONE_BODY \tag, \ch
.endm

/* Channels 0/3 can also be noise. Exactly 27 cycles on every path.
 *
 * The noise path deliberately mirrors the active original Petri AVR mixer,
 * including its byte ordering and signed BRPL phase test.  This preserves the
 * characteristic original noise rather than silently replacing it with a
 * mathematically 'corrected' LFSR implementation.
 */
.macro PETRI_WAVE_ALL tag ch
    lds   r17,petri_osc + (\ch * PETRI_OSC_SIZE) + PETRI_WAVEFORM
    sbrc  r17,1
    rjmp  petri_noise_\tag

    /* Tone path: 16 useful cycles, then 11 cycles balanced padding. */
    PETRI_TONE_BODY \tag, \ch
    rjmp  petri_wave_pad_\tag

petri_noise_\tag:
    /* Original active mixer advances the shared LFSR on every noise sample.
     * petri_noise low byte plays the role of original r1; high byte original r0. */
    lds   r16,petri_noise
    lds   r17,petri_noise+1
    lsr   r16
    ldi   ZL,0xb4
    sbrc  r17,0
    eor   r16,ZL
    ror   r17
    sts   petri_noise,r16
    sts   petri_noise+1,r17

    /* Original assembly uses signed BRPL after CP, so preserve that behavior. */
    cpi   ZH,64
    brpl  petri_noise_hold_\tag
    lsr   r16
    subi  r16,64
    sts   petri_osc + (\ch * PETRI_OSC_SIZE) + PETRI_NOISE_SAMPLE,r16
    subi  ZH,64
    rjmp  petri_wave_done_\tag

petri_noise_hold_\tag:
    lds   r16,petri_osc + (\ch * PETRI_OSC_SIZE) + PETRI_NOISE_SAMPLE
    /* Four-cycle pad: update and hold branches are both 9 cycles here. */
    rjmp  .+0
    rjmp  petri_wave_done_\tag

/* 11-cycle tone-path pad. */
petri_wave_pad_\tag:
    rjmp  .+0
    rjmp  .+0
    rjmp  .+0
    rjmp  .+0
    rjmp  .+0
    nop

petri_wave_done_\tag:
.endm

/* First mix contribution. Keep the complete signed 16-bit product in
 * r1:r0 until the first sync checkpoint. Four cycles. */
.macro PETRI_MIX_FIRST ch
    lds   r17,petri_mix_volume + \ch
    mulsu r16,r17
.endm

/* Add a complete signed 16-bit product to r19:r18. Six cycles. */
.macro PETRI_MIX_ADD ch
    lds   r17,petri_mix_volume + \ch
    mulsu r16,r17
    add   r18,r0
    adc   r19,r1
.endm

/* Called once per VSync by the stock video core. */
process_music:
    lds   ZL,sound_enabled
#if PETRI_COPROC
    sbrs  ZL,0
    ret
    lds   ZL,tq_mix_mode
    sbrc  ZL,0
    jmp   PetriCoprocFrame
    call  ProcessMusic
#else
    sbrc  ZL,0
    call  ProcessMusic
#endif
    ret

/* ------------------------------------------------------------------------- */
/* Inline scanline mixer.                                                    */
/* ------------------------------------------------------------------------- */
update_sound:
    push  r19
    push  r18
    push  r17
    push  r16
    mov   r18,ZL
#if PETRI_COPROC
    lds   r16,tq_mix_mode
    sbrc  r16,0
    rjmp  .Lbrr4_entry
#endif

    /* Channel 0: triangle / pulse / noise. The complete first product stays
     * in r1:r0 until the first sync checkpoint. */
    PETRI_PHASE_ADD 0
    PETRI_WAVE_ALL c0,0
    PETRI_PHASE_STORE 0
#if !PETRI_COPROC
    PETRI_MIX_FIRST 0
#endif

    /* Channel 1. BST both preserves HSync phase bit 1 in T and places the
     * pre/post-eq sync checkpoint at cycle 59 exactly. */
    lds   ZL,petri_osc + (1 * PETRI_OSC_SIZE) + PETRI_PHASE_LO
    lds   ZH,petri_osc + (1 * PETRI_OSC_SIZE) + PETRI_PHASE_HI
    bst   r18,1
    /* --- Video sync update: 68-cycle pre/post-eq low pulse --- */
    sbrc  r18,0
    sbi   _SFR_IO_ADDR(SYNC_PORT),SYNC_PIN
    /* ---------------------------------------------------------------- */
#if PETRI_COPROC
    PETRI_MIX_FIRST 0
#endif
    movw  r18,r0
    lds   r16,petri_osc + (1 * PETRI_OSC_SIZE) + PETRI_FREQ_LO
    add   ZL,r16
    lds   r16,petri_osc + (1 * PETRI_OSC_SIZE) + PETRI_FREQ_HI
    adc   ZH,r16
    PETRI_WAVE_TONE c1,1
    PETRI_PHASE_STORE 1
    PETRI_MIX_ADD 1

    /* Channel 2: triangle / pulse. */
    PETRI_PHASE_ADD 2
    PETRI_WAVE_TONE c2,2
    PETRI_PHASE_STORE 2
    PETRI_MIX_ADD 2

    /* Channel 3. T still contains the original video-phase bit 1, and this
     * checkpoint lands at cycle 127 exactly. BRTC/SBI is a fixed 3 cycles. */
#if !PETRI_COPROC
    lds   ZL,petri_osc + (3 * PETRI_OSC_SIZE) + PETRI_PHASE_LO
    lds   ZH,petri_osc + (3 * PETRI_OSC_SIZE) + PETRI_PHASE_HI
#endif
    /* --- Video sync update: 136-cycle HSync low pulse --- */
    brtc  petri_hsync_no_sbi
    sbi   _SFR_IO_ADDR(SYNC_PORT),SYNC_PIN
petri_hsync_no_sbi:
    /* ---------------------------------------------------- */
#if PETRI_COPROC
    lds   ZL,petri_osc + (3 * PETRI_OSC_SIZE) + PETRI_PHASE_LO
    lds   ZH,petri_osc + (3 * PETRI_OSC_SIZE) + PETRI_PHASE_HI
#endif
    lds   r16,petri_osc + (3 * PETRI_OSC_SIZE) + PETRI_FREQ_LO
    add   ZL,r16
    lds   r16,petri_osc + (3 * PETRI_OSC_SIZE) + PETRI_FREQ_HI
    adc   ZH,r16
    PETRI_WAVE_ALL c3,3
    PETRI_PHASE_STORE 3
    PETRI_MIX_ADD 3

#if PETRI_CHANNEL5_ENABLE
    /* Optional channel 4 (fifth voice). No sync checkpoints live here, so its
     * cost simply extends both video-phase paths by the same amount. */
    PETRI_PHASE_ADD 4
  #if PETRI_CHANNEL5_NOISE
    PETRI_WAVE_ALL c4,4
  #else
    PETRI_WAVE_TONE c4,4
  #endif
    PETRI_PHASE_STORE 4
    PETRI_MIX_ADD 4
#endif

    /* Exact original mix math: output=(signed 16-bit sum >> 8)+128. */
    subi  r19,0x80
    sts   _SFR_MEM_ADDR(OCR2A),r19

#if PETRI_COPROC
    /* Dispatch costs four cycles; pad the unchanged synthesis to 224. */
    .rept 31
    nop
    .endr
#endif
    pop   r16
    pop   r17
    pop   r18
    pop   r19

    /* HSync skips the first SBI gate in 2 cycles (rather than 3). These two
     * pad cycles make the four-channel base exactly 189 cycles. Optional
     * channel 5 adds either 32 or 47 balanced cycles before final output. */
    nop
    nop
    ret

#if PETRI_COPROC
#include "../audio-coproc/decoder.inc"
#endif
