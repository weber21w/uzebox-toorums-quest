/* Fill Mode 3 BSS alignment padding with coprocessor state. */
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
.section .bss
tq_mix_mode: .space 1
tq_rate_2x: .space 1
tq_mid_sample: .space 1
tq_brr_head: .space 1
tq_brr_tail: .space 1
tq_brr_rem: .space 1
tq_brr_step: .space 1
tq_brr_fmask: .space 1
tq_brr_s1: .space 1
tq_brr_ptr_lo: .space 1
tq_brr_ptr_hi: .space 1
tq_brr_active: .space 1
tq_rx_skip: .space 1
tq_rx_blks: .space 1
tq_rx_k: .space 1
tq_rx_wlo: .space 1
tq_rx_whi: .space 1
