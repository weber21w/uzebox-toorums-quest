#include "toorum_input.h"

#include <avr/io.h>
#include <uzebox.h>

/* UzeVBP deliberately avoids the stock SNES_MOUSE reader.  Keep its exact
 * two-LPM delay primitive and the same joypad status words used by ReadJoypad. */
extern u16 joypad1_status_lo, joypad1_status_hi;
extern u16 joypad2_status_lo, joypad2_status_hi;

#ifdef __AVR__
#define TQ_WAIT_200NS() asm volatile("lpm\n\tlpm\n\t")
#else
#define TQ_WAIT_200NS() do { } while (0)
#endif

#define TQ_MOUSE_SIGNATURE 0x8000u
#define TQ_MOUSE_LEFT      0x0100u
#define TQ_MOUSE_RIGHT     0x0200u

#ifndef TOORUM_MOUSE_DEADZONE
#define TOORUM_MOUSE_DEADZONE 2u
#endif

#if TOORUM_MOUSE_DEADZONE > 127
#error TOORUM_MOUSE_DEADZONE must be 0..127
#endif

static inline uint16_t tq_raw_lo(uint8_t port){
    return port ? joypad2_status_lo : joypad1_status_lo;
}

static inline uint16_t tq_raw_hi(uint8_t port){
    return port ? joypad2_status_hi : joypad1_status_hi;
}

static inline int8_t tq_axis(uint8_t raw){
    uint8_t mag = raw & 0x7fu;
    if(!mag)
        return 0;
    return (raw & 0x80u) ? -(int8_t)mag : (int8_t)mag;
}

void TQInput_Poll(void){
    u8 i;
    joypad1_status_lo = joypad2_status_lo = 0;
    joypad1_status_hi = joypad2_status_hi = 0;

    /* Exact UzeVBP latch timing: 8+1 Wait200ns units. */
    JOYPAD_OUT_PORT |= _BV(JOYPAD_LATCH_PIN);
    for(i=0;i<8+1;i++) TQ_WAIT_200NS();
    JOYPAD_OUT_PORT &= (u8)~_BV(JOYPAD_LATCH_PIN);

    /* Exact UzeVBP first-word timing: sample on low clock, then 33+1 delay
     * units after the rising edge before the next bit. */
    for(i=0;i<16;i++){
        joypad1_status_lo >>= 1;
        joypad2_status_lo >>= 1;
        JOYPAD_OUT_PORT &= (u8)~_BV(JOYPAD_CLOCK_PIN);
        if((JOYPAD_IN_PORT & _BV(JOYPAD_DATA1_PIN)) == 0)
            joypad1_status_lo |= (1u<<15);
        if((JOYPAD_IN_PORT & _BV(JOYPAD_DATA2_PIN)) == 0)
            joypad2_status_lo |= (1u<<15);
        JOYPAD_OUT_PORT |= _BV(JOYPAD_CLOCK_PIN);
        for(u8 j=0;j<33+1;j++) TQ_WAIT_200NS();
    }

    /* Preserve UzeVBP's controller soft-reset chord for ordinary pads. */
    if(joypad1_status_lo == (BTN_START+BTN_SELECT+BTN_Y+BTN_B) ||
       joypad2_status_lo == (BTN_START+BTN_SELECT+BTN_Y+BTN_B))
        SoftReset();

    /* Ordinary pads stop after the first 16 clocks. */
    if(!((joypad1_status_lo | joypad2_status_lo) & TQ_MOUSE_SIGNATURE))
        return;

    /* Exact UzeVBP inter-word delay: 8+1 Wait200ns units. */
    for(i=0;i<8+1;i++) TQ_WAIT_200NS();

    /* Exact UzeVBP extended-word timing and bit order. */
    for(i=0;i<16;i++){
        joypad1_status_hi <<= 1;
        joypad2_status_hi <<= 1;
        JOYPAD_OUT_PORT &= (u8)~_BV(JOYPAD_CLOCK_PIN);
        if((JOYPAD_IN_PORT & _BV(JOYPAD_DATA1_PIN)) == 0)
            joypad1_status_hi |= 1u;
        if((JOYPAD_IN_PORT & _BV(JOYPAD_DATA2_PIN)) == 0)
            joypad2_status_hi |= 1u;
        JOYPAD_OUT_PORT |= _BV(JOYPAD_CLOCK_PIN);
        for(u8 j=0;j<33+1;j++) TQ_WAIT_200NS();
    }
}

bool TQInput_IsMouse(uint8_t port){
    return (tq_raw_lo(port) & TQ_MOUSE_SIGNATURE) != 0;
}

bool TQInput_MouseLeft(uint8_t port){
    uint16_t raw = tq_raw_lo(port);
    return (raw & (TQ_MOUSE_SIGNATURE|TQ_MOUSE_LEFT|TQ_MOUSE_RIGHT)) ==
           (TQ_MOUSE_SIGNATURE|TQ_MOUSE_LEFT);
}

bool TQInput_MouseRight(uint8_t port){
    uint16_t raw = tq_raw_lo(port);
    return (raw & (TQ_MOUSE_SIGNATURE|TQ_MOUSE_LEFT|TQ_MOUSE_RIGHT)) ==
           (TQ_MOUSE_SIGNATURE|TQ_MOUSE_RIGHT);
}

bool TQInput_MouseBoth(uint8_t port){
    uint16_t raw = tq_raw_lo(port);
    return (raw & (TQ_MOUSE_SIGNATURE|TQ_MOUSE_LEFT|TQ_MOUSE_RIGHT)) ==
           (TQ_MOUSE_SIGNATURE|TQ_MOUSE_LEFT|TQ_MOUSE_RIGHT);
}

int8_t TQInput_MouseDX(uint8_t port){
    return tq_axis((uint8_t)tq_raw_hi(port));
}

int8_t TQInput_MouseDY(uint8_t port){
    return tq_axis((uint8_t)(tq_raw_hi(port) >> 8));
}

uint16_t TQInput_Read(uint8_t port){
    uint16_t raw = ReadJoypad(port);
    if(!(raw & TQ_MOUSE_SIGNATURE))
        return raw;

    bool left = (raw & TQ_MOUSE_LEFT) != 0;
    bool right = (raw & TQ_MOUSE_RIGHT) != 0;

    /* A two-button chord supplies START/pause without sacrificing either
     * individual button as the normal jump control. */
    if(left && right)
        return BTN_START;

    uint16_t pad = 0;
    if(left)
        pad |= BTN_B;
    if(right)
        pad |= BTN_A;

    uint16_t motion = tq_raw_hi(port);
    uint8_t xmag = (uint8_t)motion & 0x7fu;
    if(xmag >= TOORUM_MOUSE_DEADZONE && xmag != 0u)
        pad |= (motion & 0x0080u) ? BTN_LEFT : BTN_RIGHT;

    return pad;
}
