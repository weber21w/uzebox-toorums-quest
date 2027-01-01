/* UzeNet coprocessor transport, adapted from Uzesweeper's Mode 3 audio
 * runtime. Boot timeouts are bounded; all runtime RX is in the HSYNC decoder.
 * The sole SD file remains TOORUMQU.UZE, including this VM's code and data. */
#include <avr/io.h>
#include <avr/interrupt.h>
#include <avr/pgmspace.h>
#include <util/delay.h>
#include <string.h>
#include <uzebox.h>
#include <petitfatfs/pff.h>
#include "audio.h"
#include "protocol.h"
#include "player.h"
#if (((PLAYER_CODE_BYTES + 15) & ~15) + ((PLAYER_DATA_BYTES + 15) & ~15)) > 9216
#error "Coprocessor player exceeds the 9 KiB arena"
#endif
extern uint8_t petri_work[TQ_BRR_BYTES];
extern uint8_t ram_tiles[];
extern void InitCustomMixer(void);
extern volatile uint8_t sound_enabled;
extern volatile uint8_t tq_brr_head, tq_brr_tail, tq_brr_rem, tq_brr_s1;
extern volatile uint8_t tq_brr_ptr_lo, tq_brr_ptr_hi, tq_brr_active;
extern volatile uint8_t tq_rx_skip, tq_rx_blks, tq_rx_k, tq_rx_wlo, tq_rx_whi;
volatile uint8_t tq_mailbox[14];
volatile uint8_t tq_mailbox_dirty;
volatile uint8_t tq_coproc_ready;
static uint8_t rx_wait;
static uint8_t missed_audio;
#define TQ_VM_FILE_OFFSET (61952UL + 185344UL)
#define RATE_HINT(two) __asm__ __volatile__("rjmp 1f\n.byte 0x55,0x43,0x48,0x48,0x86,%0,0x79,%1\n1:" :: "n"(two), "n"(255-(two)))
static __attribute__((noinline)) void cp_set_uart(uint8_t ubrr, uint8_t u2x) {
    PORTD |= _BV(PD1); /* Keep TX idle high when releasing UART ownership. */
    UCSR0B = 0u;
    UCSR0A = u2x ? (uint8_t)_BV(U2X0) : 0u;
    UBRR0H = 0u;
    UBRR0L = ubrr;
    UCSR0C = (uint8_t)(_BV(UCSZ01) | _BV(UCSZ00));
    UCSR0B = (uint8_t)(_BV(RXEN0) | _BV(TXEN0));
    while (UCSR0A & _BV(RXC0)) { (void)UDR0; }
}

static inline __attribute__((always_inline)) void cp_tx_u8(uint8_t b) {
    while (!(UCSR0A & _BV(UDRE0))) { }
    UDR0 = b;
}

static __attribute__((noinline)) void cp_tx_buf(const void *p, uint16_t n) {
    const uint8_t *s = (const uint8_t *)p;
    while (n--) cp_tx_u8(*s++);
}

static __attribute__((noinline)) int16_t cp_rx_byte(uint8_t timeout_ms) {
    while (timeout_ms--) {
        uint16_t spins = 1600u;
        while (spins--) {
            if (UCSR0A & _BV(RXC0)) return (int16_t)UDR0;
        }
    }
    return -1;
}

static __attribute__((noinline)) uint8_t cp_rx_hdr(uint8_t *out_op, uint16_t *out_len,
                                                   uint8_t *out_flags, uint8_t timeout_ms) {
    uint8_t magic = 0u;
    for (uint8_t tries = 0u; tries < 48u; tries++) {
        int16_t r = cp_rx_byte((tries == 0u) ? timeout_ms : 2u);
        if (r < 0) return 0u;
        uint8_t b = (uint8_t)r;
        if (b == COPROC_SYNC_SHORT || b == COPROC_SYNC_MAGIC) { magic = b; break; }
    }
    if (!magic) return 0u;

    uint8_t hdr[5];
    uint8_t need = (magic == COPROC_SYNC_SHORT) ? 2u : 5u;
    for (uint8_t i = 0u; i < need; i++) {
        int16_t r = cp_rx_byte(10u);
        if (r < 0) return 0u;
        hdr[i] = (uint8_t)r;
    }
    *out_op    = hdr[0];
    *out_flags = (magic == COPROC_SYNC_SHORT) ? COPROC_FLAG_NO_CRC : hdr[2];
    *out_len   = (magic == COPROC_SYNC_SHORT)
               ? (uint16_t)hdr[1]
               : ((uint16_t)hdr[3] | ((uint16_t)hdr[4] << 8));
    return 1u;
}

static __attribute__((noinline)) void cp_tx_short(uint8_t opcode, const void *payload, uint8_t len) {
    while (UCSR0A & _BV(RXC0)) { (void)UDR0; }
    uint8_t h[3] = { COPROC_SYNC_SHORT, opcode, len };
    cp_tx_buf(h, 3u);
    if (len && payload) cp_tx_buf(payload, len);
}

/* Send short command and receive reply into optional dst[20]; returns reply opcode (0 on fail). */
static __attribute__((noinline)) uint8_t cp_cmd_short_rx(uint8_t opcode, const void *payload,
                                                         uint8_t len, uint8_t *dst,
                                                         uint16_t *out_len) {
    cp_tx_short(opcode, payload, len);
    uint8_t op = 0u, fl = COPROC_FLAG_NO_CRC;
    uint16_t plen = 0u;
    if (!cp_rx_hdr(&op, &plen, &fl, 60u) || plen > 64u) return 0u;
    for (uint16_t i = 0u; i < plen; i++) {
        int16_t r = cp_rx_byte(10u);
        if (r < 0) return 0u;
        if (dst && i < 20u) dst[i] = (uint8_t)r;
    }
    if (!(fl & COPROC_FLAG_NO_CRC)) (void)cp_rx_byte(6u);
    if (out_len) *out_len = plen;
    return op;
}

static uint8_t cp_cmd_short_ack(uint8_t opcode, const void *payload, uint8_t len) {
    return (uint8_t)(cp_cmd_short_rx(opcode, payload, len, NULL, NULL) == COPROC_RSP_ACK);
}

static uint8_t cp_verify_pong(uint8_t *pong20) {
    for (uint8_t t = 0u; t < 4u; t++) {
        uint16_t plen = 0u;
        if (cp_cmd_short_rx(COPROC_CMD_PING, NULL, 0u, pong20, &plen) == COPROC_RSP_PONG &&
            plen == 20u) {
            return 1u;
        }
    }
    return 0u;
}

static __attribute__((noinline)) void cp_send_noack(uint8_t opcode, const void *hdr_p, uint8_t hdr_n,
                                                    const void *body_p, uint16_t body_n) {
    uint16_t tot = (uint16_t)(hdr_n + body_n);
    uint8_t h[6] = {
        COPROC_SYNC_MAGIC, opcode, 0u,
        (uint8_t)(COPROC_FLAG_NO_ACK | COPROC_FLAG_NO_CRC),
        (uint8_t)tot, (uint8_t)(tot >> 8)
    };
    cp_tx_buf(h, 6u);
    if (hdr_n && hdr_p) cp_tx_buf(hdr_p, hdr_n);
    if (body_n && body_p) cp_tx_buf(body_p, body_n);
}

static __attribute__((noinline)) void cp_send_arena_noack(uint8_t slot, uint8_t btype,
                                                          uint16_t dst_off, uint16_t total,
                                                          const uint8_t *src, uint16_t len) {
    coproc_cmd_arena_load_t ah = { slot, btype, dst_off, total };
    cp_send_noack(COPROC_CMD_ARENA_LOAD, &ah, (uint8_t)sizeof(ah), src, len);
}

static uint8_t upload(uint32_t at, uint16_t size, uint8_t slot, uint8_t type)
{
    if (pf_lseek(at) != FR_OK) return 0;
    cp_send_arena_noack(slot, type, 0, size, NULL, 0);
    if (!cp_verify_pong(NULL)) return 0;
    for (uint16_t pos = 0; pos < size;) {
        uint8_t n = size - pos > 64 ? 64 : size - pos;
        WORD read;
        if (pf_read(petri_work, n, &read) != FR_OK || read != n) return 0;
        cp_send_arena_noack(slot, type, pos, size, petri_work, n);
        /* Pace each chunk: the ESP8266 must finish processing before more SD data. */
        if (!cp_verify_pong(NULL)) return 0;
        pos += n;
    }
    return cp_verify_pong(NULL);
}

static void set_rx_ptr(uint8_t block)
{
    uint16_t ptr = (uint16_t)petri_work + (uint16_t)block * 9;
    tq_rx_wlo = ptr;
    tq_rx_whi = ptr >> 8;
}

static void release_link(void)
{
    tq_brr_active = tq_rate_2x = tq_mix_mode = 0;
    PORTD |= _BV(PD1);
    UCSR0B = 0;
    PORTA &= (uint8_t)~_BV(PA7);
    DDRA &= (uint8_t)~_BV(PA7);
    DDRD &= (uint8_t)~_BV(PD3);
    PORTD &= (uint8_t)~_BV(PD3);
    RATE_HINT(1);
}

static const uint8_t open_packet[15] PROGMEM = {
    /* Keep the probe baud until PONG is verified; 9 KiB arena, short ACK. */
    0xa5, 1, 1, 0, 8, 0, 0, 0, 0, 0, 9, 9, 14, 0, 150 /* CRC-8/MAXIM */
};
static const uint8_t probe_bauds[] PROGMEM = { 185, 30, 11, 12 };
static const coproc_cmd_apu_config_t apu_config PROGMEM = {
    4, COPROC_APU_FLAG_SOFT_CLIP, COPROC_APU_OUT_MONO_BRR4, 1,
    31468UL, 0, 0, 128, 0, COPROC_APU_FILT_LP1, 220, 0, 0, 0, 0, 0
};

static uint8_t configure_apu(void)
{
    /* The native player is inactive while configuring the shared workspace. */
    memcpy_P(petri_work, &apu_config, sizeof(apu_config));
    return cp_cmd_short_ack(COPROC_CMD_APU_CONFIG, petri_work, sizeof(apu_config));
}

static void prime_ring(void)
{
    tq_brr_tail = tq_brr_rem = tq_brr_s1 = 0;
    tq_brr_head = 12;
    tq_brr_ptr_lo = (uint16_t)petri_work;
    tq_brr_ptr_hi = (uint16_t)petri_work >> 8;
    memset(petri_work, 0, TQ_BRR_BYTES);
    for (uint8_t i = 0; i < 12; ++i) petri_work[i * 9] = 8;
    set_rx_ptr(tq_brr_head);
    tq_rx_blks = rx_wait = missed_audio = 0;
    tq_rx_k = 9;
    tq_rx_skip = 0x80;
    tq_mid_sample = 128;
    tq_mailbox_dirty = 1;
    sound_enabled = 1;
    tq_brr_active = tq_mix_mode = tq_rate_2x = 1;
    RATE_HINT(2);
}

static uint8_t boot(void)
{
    union BootScratch {
        uint8_t raw[26];
        coproc_cmd_vm_config_t vm;
        coproc_cmd_apu_config_t apu;
        coproc_cmd_set_baud_t baud;
        tq_sample_map_t sample;
    };
    /* Rendering is stopped and the intro has not loaded its tiles yet. */
    union BootScratch *scratch = (union BootScratch *)ram_tiles;
#define u (*scratch)
    release_link();
    /* Free any previous game's arena and restore the firmware's default baud.
     * Its BREAK handler releases worker tasks and flushes RX asynchronously. */
    PORTD &= (uint8_t)~_BV(PD1);
    DDRD |= _BV(PD1);
    _delay_ms(3);
    PORTD |= _BV(PD1);
    _delay_ms(50);
    uint8_t found = 0;
    for (uint8_t b = 0; b < sizeof(probe_bauds); ++b) {
        uint8_t rate = pgm_read_byte(probe_bauds + b);
        cp_set_uart(rate, rate != 185);
        for (uint8_t i = 0; i < sizeof(open_packet); ++i)
            cp_tx_u8(pgm_read_byte(open_packet + i));
        _delay_ms(25);
        /* Accept both the cold-open short ACK and a warm session's full PONG. */
        if (cp_verify_pong(u.raw)) { found = 1; break; }
    }
    if (!found || !(u.raw[5] & 2) || !(u.raw[3] & COPROC_EXT_CAP_APU) ||
        (!u.raw[10] && !u.raw[11] && u.raw[9] < (9216u >> 8))) return 0;
    u.baud.baud = 298295UL;
    u.baud.flags = 0;
    memset(u.baud.reserved, 0, sizeof(u.baud.reserved));
    cp_send_noack(COPROC_CMD_SET_BAUD, &u.baud, sizeof(u.baud), NULL, 0);
    _delay_ms(25);
    cp_set_uart(11, 1);
    if (!cp_verify_pong(NULL)) return 0;
    if (!upload(TQ_VM_FILE_OFFSET, PLAYER_CODE_BYTES, 0, COPROC_BUF_VM_CODE) ||
        !upload(TQ_VM_FILE_OFFSET + PLAYER_CODE_BYTES, PLAYER_DATA_BYTES, 1, COPROC_BUF_VM_DATA)) return 0;
    u.vm.code_slot = 0;
    u.vm.data_slot = 1;
    u.vm.entry_pc = PLAYER_ENTRY_main;
    u.vm.tick_pc = PLAYER_ENTRY_vm_apu_tick;
    u.vm.stack_top = PLAYER_STACK_TOP;
    if (!cp_cmd_short_ack(COPROC_CMD_VM_CONFIG, &u.vm, sizeof(u.vm))) return 0;
    if (!configure_apu()) return 0;
    memset(&u.sample, 0, sizeof(u.sample));
    u.sample.count = 1;
    u.sample.codec = 4; /* WAVE */
    u.sample.flags = 3; /* LOOP | UNSIGNED */
    u.sample.slot = 1;  /* VM writes the tables directly in its data slot */
    u.sample.byte_len = 32;
    for (uint8_t i = 0; i < 4; ++i) {
        u.sample.sample_id = i;
        u.sample.offset = PLAYER_tq_waves + (uint16_t)i * 32;
        cp_send_noack(COPROC_CMD_APU_SAMPLE_MAP, &u.sample, sizeof(u.sample), NULL, 0);
    }
    if (!cp_verify_pong(NULL)) return 0;
    tq_mailbox[6] = 255;
    tq_mailbox[8] = 1;
    prime_ring();
    return 1;
#undef u
}

void PetriCoprocInit(void)
{
    uint8_t s = SREG;
    cli();
    tq_coproc_ready = boot();
    if (!tq_coproc_ready) {
        release_link();
        InitCustomMixer();
    }
    SREG = s;
}

void PetriCoprocDeactivate(void)
{
    uint8_t s = SREG;
    cli();
    release_link();
    PetriCoprocFallback();
    SREG = s;
}

uint8_t PetriCoprocActivate(void)
{
    /* Let the last stream response drain before a synchronous command. The VM
     * and sample maps remain loaded; no SD access or RAM-tile scratch is used. */
    WaitVsync(2);
    uint8_t s = SREG;
    cli();
    cp_set_uart(11, 1);
    uint8_t ok = cp_verify_pong(NULL) && configure_apu();
    if (ok) prime_ring();
    else {
        tq_coproc_ready = 0;
        release_link();
        PetriCoprocFallback();
    }
    SREG = s;
    return ok;
}

void PetriCoprocSong(uint8_t command)
{
    uint8_t s = SREG;
    cli();
    tq_mailbox[1] = command;
    tq_mailbox[0]++;
    tq_mailbox_dirty = 1;
    SREG = s;
}

void PetriCoprocFx(uint8_t patch, uint8_t volume, uint8_t retrigger)
{
    uint8_t s = SREG;
    cli();
    tq_mailbox[3] = patch;
    tq_mailbox[4] = volume;
    tq_mailbox[5] = retrigger;
    tq_mailbox[2]++;
    tq_mailbox_dirty = 1;
    SREG = s;
}

void PetriCoprocNote(uint8_t voice, uint8_t patch, uint8_t note, uint8_t volume)
{
    uint8_t s = SREG;
    cli();
    tq_mailbox[10] = voice;
    tq_mailbox[11] = patch;
    tq_mailbox[12] = note;
    tq_mailbox[13] = volume;
    tq_mailbox[9]++;
    tq_mailbox_dirty = 1;
    SREG = s;
}

uint8_t PetriCoprocVsync(void)
{
    if (tq_brr_active & 0x80) {
        tq_brr_active = 1;
        if (++missed_audio >= 3) goto fail;
    } else missed_audio = 0;
    if (tq_rx_skip != 0x80) {
        if (++rx_wait < 3) return 1;
        goto fail;
    }
    rx_wait = 0;
    uint8_t head = tq_brr_head, tail = tq_brr_tail;
    uint8_t used = head >= tail ? head - tail : TQ_BRR_BLOCKS + head - tail;
    /* A response is larger than the ring, but takes ~10 ms on the wire while
     * HSYNC consumes ~20 blocks. Keep ~12 blocks of latency, at most 25 resident.
     * 32/33-block requests track the actual NTSC frame length. */
    uint8_t blocks = 45 - used;
    if (blocks > 33) blocks = 33;
    if (blocks < 32) blocks = 32;
    if (tq_mailbox_dirty) {
        tq_mailbox_dirty = 0;
        cp_send_arena_noack(1, COPROC_BUF_VM_DATA, PLAYER_tq_mailbox, PLAYER_DATA_BYTES,
                        (const uint8_t *)tq_mailbox, sizeof(tq_mailbox));
    }
    tq_rx_blks = blocks;
    tq_rx_k = 9;
    tq_rx_skip = 0xff;
    /* This hot packet needs no stack buffers or nested generic transport calls. */
    cp_tx_u8(COPROC_SYNC_MAGIC); cp_tx_u8(COPROC_CMD_APU_RENDER);
    cp_tx_u8(0); cp_tx_u8(COPROC_FLAG_NO_ACK | COPROC_FLAG_NO_CRC);
    cp_tx_u8(4); cp_tx_u8(0);
    cp_tx_u8(blocks << 4); cp_tx_u8(blocks >> 4);
    cp_tx_u8(0xff); cp_tx_u8(COPROC_APU_RENDER_VM_TICK);
    return 1;
fail:;
    /* Stop RX before restoring the union's native player state. */
    uint8_t s = SREG;
    cli();
    tq_coproc_ready = 0;
    release_link();
    SREG = s;
    return 0;
}

void PetriCoprocFrame(void)
{
    if (!PetriCoprocVsync()) PetriCoprocFallback();
}
