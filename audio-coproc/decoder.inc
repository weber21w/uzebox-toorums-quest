/* BRR4-f01 decoder adapted from UzeNet Uzesweeper, soundMixerPce.s.
 * Shares the Petri prologue; every path returns at cycle 224. */
#define TQ_BRR_RING_BLOCKS 26
.global tq_mix_mode
.global tq_rate_2x
.global tq_mid_sample
.global tq_brr_head
.global tq_brr_tail
.global tq_brr_rem
.global tq_brr_step
.global tq_brr_fmask
.global tq_brr_s1
.global tq_brr_ptr_lo
.global tq_brr_ptr_hi
.global tq_brr_active
.global tq_rx_skip
.global tq_rx_blks
.global tq_rx_k
.global tq_rx_wlo
.global tq_rx_whi
.section .text
.macro TQ_PAD reg, cy
    .if (\cy) >= 3
        ldi \reg, ((\cy) / 3)
99:     dec \reg
        brne 99b
    .endif
    .if ((\cy) % 3) == 2
        rjmp .
    .elseif ((\cy) % 3) == 1
        nop
    .endif
.endm
.Lepilogue:
    clr r1
    pop r16
    pop r17
    pop r18
    pop r19
    ret
.Lbrr_idle:
    ; cy 19 -> 59 (40 cy)
    ldi  r17, 0                    ; 1 (20)
    TQ_PAD ZL, 37                 ; 37 (57)
    rjmp .Lbrr_eq_sync             ; 2 (59)

.Lbrr4_entry:
    ; --- WINDOW 1: Fetch packed byte (cy 14 -> 59 = EXACT 45 cy) ---
    ; Outputs: r17 = 1 (valid packed byte in r16) or 0 (idle/underrun hold)
    lds  r16, tq_brr_active       ; 2 (16)
    tst  r16                       ; 1 (17)
    breq .Lbrr_idle                ; 1 (active @ 18) / 2 (idle @ 19)

    lds  r16, tq_brr_rem          ; 2 (20)
    tst  r16                       ; 1 (21)
    breq .Lbrr_new_blk             ; 1 (mid-blk @ 22) / 2 (new-blk @ 23)

    ; --- Path B_MID (cy 22 -> 59 = 37 cy): read next byte of current block ---
    dec  r16                       ; 1 (23)
    sts  tq_brr_rem, r16          ; 2 (25)
    lds  ZL,  tq_brr_ptr_lo       ; 2 (27)
    lds  ZH,  tq_brr_ptr_hi       ; 2 (29)
    ld   r19, Z+                   ; 2 (31)  r19 = packed 2-nibble byte
    tst  r16                       ; 1 (32)
    breq .Lbrr_retire              ; 1 (more bytes @ 33) / 2 (last byte @ 34)
    ; More bytes remain in block (cy 33 -> 59 = 26 cy)
    sts  tq_brr_ptr_lo, ZL        ; 2 (35)
    sts  tq_brr_ptr_hi, ZH        ; 2 (37)
    mov  r16, r19                  ; 1 (38)
    ldi  r17, 1                    ; 1 (39)
    TQ_PAD ZL, 18                 ; 18 (57)
    rjmp .Lbrr_eq_sync             ; 2 (59)

.Lbrr_retire:
    ; Last (8th) byte of block read (cy 34 -> 59 = 25 cy): advance tail & wrap ptr
    lds  r16, tq_brr_tail         ; 2 (36)
    inc  r16                       ; 1 (37)
    cpi  r16, TQ_BRR_RING_BLOCKS  ; 1 (38)
    brne .Lbrr_tail_nowrap         ; 1 (wrap @ 39) / 2 (nowrap @ 40)
    clr  r16                       ; 1 (40)
    ldi  ZL,  lo8(petri_work)    ; 1 (41)
    ldi  ZH,  hi8(petri_work)    ; 1 (42)
    rjmp .Lbrr_tail_store          ; 2 (44)
.Lbrr_tail_nowrap:
    TQ_PAD r17, 4                 ; 4 (44)
.Lbrr_tail_store:
    ; cy 44 -> 59 (15 cy)
    sts  tq_brr_tail, r16         ; 2 (46)
    sts  tq_brr_ptr_lo, ZL        ; 2 (48)
    sts  tq_brr_ptr_hi, ZH        ; 2 (50)
    mov  r16, r19                  ; 1 (51)
    ldi  r17, 1                    ; 1 (52)
    TQ_PAD ZL, 5                  ; 5 (57)
    rjmp .Lbrr_eq_sync             ; 2 (59)

.Lbrr_new_blk:
    ; --- Path B_NEW (cy 23 -> 59 = 36 cy): check ring & load hdr + byte 0 ---
    lds  r16, tq_brr_tail         ; 2 (25)
    lds  r17, tq_brr_head         ; 2 (27)
    cp   r16, r17                  ; 1 (28)
    breq .Lbrr_empty               ; 1 (have block @ 29) / 2 (empty @ 30)
    lds  ZL,  tq_brr_ptr_lo       ; 2 (31)
    lds  ZH,  tq_brr_ptr_hi       ; 2 (33)
    ld   r19, Z+                   ; 2 (35)  hdr byte
    ldi  r17, 0                    ; 1 (36)
    sbrc r19, 1                    ; 2 (skip if filt0) / 1 (filt1)
    ldi  r17, 0xFF                 ; 1 (filt1) -> EXACT cy 38!
    sts  tq_brr_fmask, r17        ; 2 (40)
    lsr  r19                       ; 1 (41)
    lsr  r19                       ; 1 (42)
    lsr  r19                       ; 1 (43)  r19 = step_q1 (1..31)
    sts  tq_brr_step, r19         ; 2 (45)
    ld   r16, Z+                   ; 2 (47)  byte 0 (first 2 samples)
    sts  tq_brr_ptr_lo, ZL        ; 2 (49)
    sts  tq_brr_ptr_hi, ZH        ; 2 (51)
    ldi  r17, 7                    ; 1 (52)  7 bytes remaining in block
    sts  tq_brr_rem, r17          ; 2 (54)
    ldi  r17, 1                    ; 1 (55)  valid byte in r16
    rjmp .                         ; 2 (57)
    rjmp .Lbrr_eq_sync             ; 2 (59)

.Lbrr_empty:
    ; cy 30 -> 59 (29 cy)
    ldi  r17, 0x81
    sts  tq_brr_active, r17       ; latch underrun without changing the mode
    ldi  r17, 0
    TQ_PAD ZL, 23
    rjmp .Lbrr_eq_sync             ; 2 (59)

    ; --- Pre/Post-EQ SYNC_PIN rise at EXACT cycle 59 (2 cy on ZL=2 -> 61) ---
.Lbrr_eq_sync:
    sbrc r18, 0                    ; 2 (skip on ZL=2 -> 61) / 1 (ZL=1 -> 60)
    sbi  _SFR_IO_ADDR(SYNC_PORT), SYNC_PIN

    ; --- WINDOW 2: Decode Sample 0 (low nibble) + Sample 1 (high nibble) ---
    ; (cy 61 -> 126 = EXACT 65 cy). Decoding BOTH nibbles before HSYNC_sbrc
    ; lets Mode 1 write OCR2A at cy 129 and return at cy 146 during VBlank/VSync
    ; (keeping TIMER1_COMPA_vect I=0 <= 297 cy < 336 cy 3-byte UART FIFO at 1.79M!).
    tst  r17                       ; 1 (62)
    breq .Lbrr_hold_w2             ; 1 (decode @ 63) / 2 (hold @ 64)

    ; Active decode Sample 0 + Sample 1 (cy 63 -> 126 = 63 cy):
    mov  ZL,  r16                  ; 1 (64)  save packed byte for Sample 1
    lds  ZH,  tq_brr_step         ; 2 (66)
    lds  r17, tq_brr_fmask        ; 2 (68)
    lds  r19, tq_brr_s1           ; 2 (70)  prev signed s1

    ; Sample 0 (low nibble) -> unsigned in r0? No, muls uses r0! Save in stack or r16!
    swap r16                       ; 1 (71)
    asr  r16                       ; 1 (72)
    asr  r16                       ; 1 (73)
    asr  r16                       ; 1 (74)
    asr  r16                       ; 1 (75)  r16 = signed nib0 [-8..+7]
    muls r16, ZH                   ; 2 (77)  r1:r0 = nib0 * step_q1
    asr  r1                        ; 1 (78)
    ror  r0                        ; 1 (79)  r0 = delta0
    mov  r16, r19                  ; 1 (80)
    asr  r16                       ; 1 (81)
    asr  r16                       ; 1 (82)
    asr  r16                       ; 1 (83)
    asr  r16                       ; 1 (84)  r16 = s1 >> 4
    sub  r19, r16                  ; 1 (85)  r19 = s1 - (s1 >> 4)
    and  r19, r17                  ; 1 (86)  0 if filt0, else pred
    add  r19, r0                   ; 1 (87)  r19 = signed Sample 0
    mov  r16, r19                  ; 1 (88)
    subi r16, 0x80                 ; 1 (89)  r16 = unsigned Sample 0 (HSYNC)
    push r16                       ; 2 (91)  save unsigned Sample 0 on stack

    ; Sample 1 (high nibble) -> signed in r19, unsigned in r17!
    mov  r16, ZL                   ; 1 (92)
    asr  r16                       ; 1 (93)
    asr  r16                       ; 1 (94)
    asr  r16                       ; 1 (95)
    asr  r16                       ; 1 (96)  r16 = signed nib1 [-8..+7]
    muls r16, ZH                   ; 2 (98)  r1:r0 = nib1 * step_q1
    asr  r1                        ; 1 (99)
    ror  r0                        ; 1 (100) r0 = delta1
    mov  r16, r19                  ; 1 (101)
    asr  r16                       ; 1 (102)
    asr  r16                       ; 1 (103)
    asr  r16                       ; 1 (104)
    asr  r16                       ; 1 (105) r16 = s0 >> 4
    sub  r19, r16                  ; 1 (106) r19 = s0 - (s0 >> 4)
    and  r19, r17                  ; 1 (107)
    add  r19, r0                   ; 1 (108) r19 = signed Sample 1!
    sts  tq_brr_s1, r19           ; 2 (110) persist predictor state
    subi r19, 0x80                 ; 1 (111) r19 = unsigned Sample 1 (mid-line)
    pop  r16                       ; 2 (113) r16 = unsigned Sample 0 (HSYNC)
    TQ_PAD ZL, 11                 ; 11 (124)
    rjmp .Lbrr_hsync               ; 2 (126)

.Lbrr_hold_w2:
    ; cy 64 -> 126 (62 cy)
    lds  r16, tq_brr_s1           ; 2 (66)
    subi r16, 0x80                 ; 1 (67)  hold unsigned sample
    mov  r19, r16                  ; 1 (68)  mid-line also holds sample
    TQ_PAD ZL, 56                 ; 56 (124)
    rjmp .Lbrr_hsync               ; 2 (126)

    ; --- HSYNC SYNC_PIN rise at EXACT cycle 126 (3 cy on ZL=2 -> 129) ---
.Lbrr_hsync:
    sbrc r18, 1                    ; 1 (ZL=2 -> 127)
    sbi  _SFR_IO_ADDR(SYNC_PORT), SYNC_PIN ; 2 (ZL=2 -> 129)

    ; --- WINDOW 3 (cy 129 -> 211 = EXACT 82 cy): Emit OCR2A + drain <=2 UART bytes ---
    ; At 255,682 bps (U2X0=1, UBRR0=13, 1,120 cy/byte), at most 1.625 bytes arrive
    ; per 1,820-cy scanline -> draining <=2 bytes on EVERY scanline (all 262 lines:
    ; active video, VideoModeVsync/ProcessSprites, and VBlank) guarantees ZERO DOR0
    ; overruns and ZERO foreground blocking, with 0 cycle jitter!
    sts  _SFR_MEM_ADDR(OCR2A), r16 ; 2 (131) HSYNC Sample 0 (TCNT1 = 244)
    sts  tq_mid_sample, r19       ; 2 (133) Mid-scanline Sample 1

    lds  r16, _SFR_MEM_ADDR(UCSR0A); 2 (135)
    sbrs r16, 7                    ; 1 (RXC0=0 @ 136) / 2 (RXC0=1 @ 137)
    rjmp .Lrx_empty                ; 2 (empty @ 138)

    ; Byte 1 present (cy 137):
    lds  r16, _SFR_MEM_ADDR(UDR0)  ; 2 (139)
    lds  r17, tq_rx_skip          ; 2 (141)
    tst  r17                       ; 1 (142)
    breq .Lrx_b1_pay               ; 1 (ctl @ 143) / 2 (pay @ 144)

    ; Byte 1 is IDLE (0x80), SYNC (0xFF), or HDR (1..9) (cy 143):
    rcall .Lrx_ctl_byte            ; 3 + 17 = 20 cy -> cy 163 (r17 = new skip)
    lds  r16, _SFR_MEM_ADDR(UCSR0A); 2 (165)
    sbrs r16, 7                    ; 1 (none @ 166) / 2 (have b2 @ 167)
    rjmp .Lrx_pad168               ; 2 (168)
    lds  r16, _SFR_MEM_ADDR(UDR0)  ; 2 (169)
    tst  r17                       ; 1 (170) did Byte 1 finish header (r17==0)?
    breq .Lrx_b2_firstpay          ; 1 (ctl @ 171) / 2 (firstpay @ 172)
    rcall .Lrx_ctl_byte            ; 3 + 17 = 20 cy -> cy 191
    TQ_PAD ZL, 18                 ; 18 (209)
    rjmp .Lepilogue                ; 2 (211)

.Lrx_b2_firstpay:                  ; cy 172 -> 211 (39 cy): Byte 0 of block (k=9->8)
    lds  ZL,  tq_rx_wlo           ; 2 (174)
    lds  ZH,  tq_rx_whi           ; 2 (176)
    st   Z+,  r16                  ; 2 (178)
    sts  tq_rx_wlo, ZL            ; 2 (180)
    sts  tq_rx_whi, ZH            ; 2 (182)
    lds  r18, tq_rx_k             ; 2 (184)
    dec  r18                       ; 1 (185)
    sts  tq_rx_k, r18             ; 2 (187)
    TQ_PAD ZL, 22                 ; 22 (209)
    rjmp .Lepilogue                ; 2 (211)

.Lrx_pad168:                       ; cy 168 -> 211 (43 cy)
    TQ_PAD r19, 41                ; 41 (209)
    rjmp .Lepilogue                ; 2 (211)

.Lrx_empty:                        ; cy 138 -> 211 (73 cy)
    TQ_PAD r19, 71                ; 71 (209)
    rjmp .Lepilogue                ; 2 (211)

.Lrx_b1_pay:                       ; cy 144 -> 211 (67 cy)
    lds  ZL,  tq_rx_wlo           ; 2 (146)
    lds  ZH,  tq_rx_whi           ; 2 (148)
    st   Z+,  r16                  ; 2 (150)
    lds  r18, tq_rx_k             ; 2 (152)
    dec  r18                       ; 1 (153)
    breq .Lrx_b1_commit            ; 1 (mid @ 154) / 2 (commit @ 155)

    ; Byte 1 mid-block (cy 154): Z & r18 live in regs, check Byte 2
    lds  r16, _SFR_MEM_ADDR(UCSR0A); 2 (156)
    sbrs r16, 7                    ; 1 (none @ 157) / 2 (have b2 @ 158)
    rjmp .Lrx_b1_only_store        ; 2 (159)
    lds  r16, _SFR_MEM_ADDR(UDR0)  ; 2 (160)
    st   Z+,  r16                  ; 2 (162)
    dec  r18                       ; 1 (163)
    breq .Lrx_b2_commit            ; 1 (mid @ 164) / 2 (commit @ 165)
    sts  tq_rx_wlo, ZL            ; 2 (166)
    sts  tq_rx_whi, ZH            ; 2 (168)
    sts  tq_rx_k, r18             ; 2 (170)
    TQ_PAD r19, 39                ; 39 (209)
    rjmp .Lepilogue                ; 2 (211)

.Lrx_b1_only_store:                ; cy 159 -> 211 (52 cy)
    sts  tq_rx_wlo, ZL            ; 2 (161)
    sts  tq_rx_whi, ZH            ; 2 (163)
    sts  tq_rx_k, r18             ; 2 (165)
    TQ_PAD r19, 44                ; 44 (209)
    rjmp .Lepilogue                ; 2 (211)

.Lrx_b2_commit:                    ; cy 165 -> 211 (46 cy)
    rcall .Lrx_commit_blk          ; 3 + 33 = 36 cy -> cy 201
    TQ_PAD r19, 8                 ; 8 (209)
    rjmp .Lepilogue                ; 2 (211)

.Lrx_b1_commit:                    ; cy 155 -> 211 (56 cy)
    rcall .Lrx_commit_blk          ; 3 + 33 = 36 cy -> cy 191 (Z=ptr, r17=0 or 0x80)
    lds  r16, _SFR_MEM_ADDR(UCSR0A); 2 (193)
    sbrs r16, 7                    ; 1 (none @ 194) / 2 (have b2 @ 195)
    rjmp .Lrx_pad196               ; 2 (196)
    lds  r16, _SFR_MEM_ADDR(UDR0)  ; 2 (197)
    tst  r17                       ; 1 (198) 0=next block byte 0, 0x80=IDLE
    brne .Lrx_pad200               ; 1 (pay @ 199) / 2 (idle @ 200)
    st   Z+,  r16                  ; 2 (201)
    sts  tq_rx_wlo, ZL            ; 2 (203)
    sts  tq_rx_whi, ZH            ; 2 (205)
    ldi  r18, 8                    ; 1 (206)
    sts  tq_rx_k, r18             ; 2 (208)
    nop                            ; 1 (209)
    rjmp .Lepilogue                ; 2 (211)

.Lrx_pad196:                       ; cy 196 -> 211 (15 cy)
    TQ_PAD r19, 13                ; 13 (209)
    rjmp .Lepilogue                ; 2 (211)

.Lrx_pad200:                       ; cy 200 -> 211 (11 cy)
    TQ_PAD r19, 9                 ; 9 (209)
    rjmp .Lepilogue                ; 2 (211)

    ; --- Helper .Lrx_ctl_byte: EXACT 17 cy incl. ret (20 cy with rcall) ---
.Lrx_ctl_byte:
    sbrs r17, 7                    ; 1 (HDR 1..9 @ 1) / 2 (IDLE/SYNC @ 2)
    rjmp .Lrx_ctl_hdr              ; 2 (HDR @ 3)
    sbrs r17, 0                    ; 1 (IDLE 0x80 @ 3) / 2 (SYNC 0xFF @ 4)
    rjmp .Lrx_ctl_idle             ; 2 (IDLE @ 5)
    cpi  r16, 0xA5                 ; 1 (5) SYNC 0xFF
    brne .Lrx_ctl_miss             ; 1 (hit @ 6) / 2 (miss @ 7)
    ldi  r17, 9                    ; 1 (7)
    sts  tq_rx_skip, r17          ; 2 (9)
    TQ_PAD r19, 4                 ; 4 (13)
    ret                            ; 4 (17)
.Lrx_ctl_miss:                     ; cy 7 -> 17
    TQ_PAD r19, 6                 ; 6 (13)
    ret                            ; 4 (17)
.Lrx_ctl_idle:                     ; cy 5 -> 17
    TQ_PAD r19, 8                 ; 8 (13)
    ret                            ; 4 (17)
.Lrx_ctl_hdr:                      ; cy 3 -> 17
    dec  r17                       ; 1 (4)
    sts  tq_rx_skip, r17          ; 2 (6)
    TQ_PAD r19, 7                 ; 7 (13)
    ret                            ; 4 (17)

    ; --- Helper .Lrx_commit_blk: EXACT 33 cy incl. ret (36 cy with rcall) ---
.Lrx_commit_blk:
    ldi  r18, 9                    ; 1 (1)
    sts  tq_rx_k, r18             ; 2 (3)
    lds  r16, tq_brr_head         ; 2 (5)
    inc  r16                       ; 1 (6)
    cpi  r16, TQ_BRR_RING_BLOCKS  ; 1 (7)
    brne .Lrx_cb_nowrap            ; 1 (wrap @ 8) / 2 (nowrap @ 9)
    clr  r16                       ; 1 (9)
    ldi  ZL,  lo8(petri_work)    ; 1 (10)
    ldi  ZH,  hi8(petri_work)    ; 1 (11)
    rjmp .Lrx_cb_store             ; 2 (13)
.Lrx_cb_nowrap:
    TQ_PAD r19, 4                 ; 4 (13)
.Lrx_cb_store:                     ; cy 13
    sts  tq_brr_head, r16         ; 2 (15)
    sts  tq_rx_wlo, ZL            ; 2 (17)
    sts  tq_rx_whi, ZH            ; 2 (19)
    lds  r16, tq_rx_blks          ; 2 (21)
    dec  r16                       ; 1 (22)
    sts  tq_rx_blks, r16          ; 2 (24)
    ldi  r17, 0                    ; 1 (25) preserves Z flag from dec!
    brne .Lrx_cb_more              ; 1 (done @ 26) / 2 (more @ 27)
    ldi  r17, 0x80                 ; 1 (27) IDLE
    sts  tq_rx_skip, r17          ; 2 (29)
    ret                            ; 4 (33)
.Lrx_cb_more:                      ; cy 27 -> 33
    rjmp .                         ; 2 (29)
    ret                            ; 4 (33)
