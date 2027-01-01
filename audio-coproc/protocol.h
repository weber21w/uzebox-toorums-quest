/* Wire layouts from UzeNet custom-firmware/include/uzenet_coproc.h.
 * Keep this small subset independent of the firmware build environment. */
#ifndef TOORUM_COPROC_PROTOCOL_H
#define TOORUM_COPROC_PROTOCOL_H
#define COPROC_SYNC_MAGIC 0xa5
#define COPROC_SYNC_SHORT 0xa6
#define COPROC_FLAG_NO_ACK 1
#define COPROC_FLAG_NO_CRC 4
#define COPROC_CMD_PING 0x01
#define COPROC_CMD_ARENA_LOAD 0x03
#define COPROC_CMD_SET_BAUD 0x14
#define COPROC_CMD_VM_CONFIG 0x30
#define COPROC_CMD_APU_CONFIG 0x78
#define COPROC_CMD_APU_RENDER 0x7a
#define COPROC_CMD_APU_SAMPLE_MAP 0x7b
#define COPROC_RSP_PONG 0x81
#define COPROC_RSP_ACK 0x82
#define COPROC_BUF_VM_CODE 8
#define COPROC_BUF_VM_DATA 9
#define COPROC_EXT_CAP_APU 2
#define COPROC_APU_FLAG_SOFT_CLIP 2
#define COPROC_APU_OUT_MONO_BRR4 8
#define COPROC_APU_FILT_LP1 1
#define COPROC_APU_RENDER_VM_TICK 2
typedef struct __attribute__((packed)) {
    uint8_t slot, type;
    uint16_t offset, total;
} coproc_cmd_arena_load_t;
typedef struct __attribute__((packed)) {
    uint8_t code_slot, data_slot;
    uint16_t entry_pc, stack_top, tick_pc;
} coproc_cmd_vm_config_t;
typedef struct __attribute__((packed)) {
    uint8_t voices, flags, format, oversample;
    uint32_t rate, synth_rate;
    uint16_t tick_hz;
    uint8_t volume, lut_slot, filter, lp_alpha, hp_alpha, svf_f, svf_q, noise_shift;
    uint16_t reserved;
} coproc_cmd_apu_config_t;
typedef struct __attribute__((packed)) {
    uint32_t baud;
    uint8_t flags, reserved[3];
} coproc_cmd_set_baud_t;
typedef struct __attribute__((packed)) {
    uint16_t samples;
    uint8_t format, flags;
} coproc_cmd_apu_render_t;
typedef struct __attribute__((packed)) {
    uint8_t count, reserved, sample_id, codec, flags, slot;
    uint32_t offset, byte_len, loop_start, loop_end;
    uint16_t base_rate, padding;
} tq_sample_map_t;
#endif
