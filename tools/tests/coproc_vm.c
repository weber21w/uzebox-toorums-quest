/* Integration fixture for the real UzeNet firmware VM/APU, supplied by --firmware. */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <assert.h>
#include "uzenet_coproc.h"
#include "player.h"

static uint8_t reply_op, reply[COPROC_MAX_PAYLOAD];
static uint16_t reply_len;
static void response(void *user, uint8_t op, uint8_t seq, const void *p, uint16_t n) {
    (void)user; (void)seq;
    reply_op = op; reply_len = n;
    if (n) memcpy(reply, p, n);
}
static void command(coproc_ctx_t *ctx, uint8_t op, const void *p, uint16_t n) {
    coproc_hdr_t h = {COPROC_SYNC_MAGIC, op, 1, 0, n};
    reply_op = 0;
    coproc_handle_packet(ctx, &h, p, response);
    assert(reply_op != COPROC_RSP_ERROR);
}
static void load(coproc_ctx_t *ctx, const char *path, uint8_t slot, uint8_t type, uint16_t total) {
    FILE *f = fopen(path, "rb"); assert(f);
    uint8_t buf[sizeof(coproc_cmd_arena_load_t) + 64];
    for (uint16_t off = 0; off < total;) {
        uint16_t n = total - off > 64 ? 64 : total - off;
        coproc_cmd_arena_load_t h = {slot, type, off, total};
        memcpy(buf, &h, sizeof(h));
        assert(fread(buf + sizeof(h), 1, n, f) == n);
        command(ctx, COPROC_CMD_ARENA_LOAD, buf, sizeof(h) + n);
        off += n;
    }
    assert(fgetc(f) == EOF); fclose(f);
}
int main(int argc, char **argv) {
    assert(argc == 3);
    static uint8_t arena[9216]; /* Match the game's ESP8266 allocation. */
    static coproc_ctx_t ctx;
    coproc_platform_t platform = {0}; platform.cpu_mhz = 160;
    coproc_ctx_init(&ctx, &platform, arena, sizeof(arena));
    load(&ctx, argv[1], 0, COPROC_BUF_VM_CODE, PLAYER_CODE_BYTES);
    load(&ctx, argv[2], 1, COPROC_BUF_VM_DATA, PLAYER_DATA_BYTES);
    coproc_cmd_vm_config_t vm = {0, 1, PLAYER_ENTRY_vm_apu_tick, PLAYER_STACK_TOP, 0};
    command(&ctx, COPROC_CMD_VM_CONFIG, &vm, sizeof(vm));
    coproc_cmd_apu_config_t apu = {0};
    apu.num_voices = 4; apu.out_fmt = 8; apu.out_rate = 31468; apu.master_vol = 128;
    command(&ctx, COPROC_CMD_APU_CONFIG, &apu, sizeof(apu));
    struct __attribute__((packed)) {
        coproc_cmd_apu_sample_map_t h;
        coproc_apu_sample_entry_t e;
    } map = {0};
    map.h.count = 1; map.e.codec = COPROC_APU_SRC_WAVE;
    map.e.flags = COPROC_APU_SAMP_LOOP | COPROC_APU_SAMP_UNSIGNED;
    map.e.slot = 1; map.e.byte_len = 32;
    for (unsigned i = 0; i < 4; i++) {
        map.e.sample_id = i; map.e.offset = PLAYER_tq_waves + i * 32;
        command(&ctx, COPROC_CMD_APU_SAMPLE_MAP, &map, sizeof(map));
    }
    uint8_t *data = arena + ctx.slots[1].offset;
    uint8_t *mb = data + PLAYER_tq_mailbox;
    mb[0] = mb[1] = 1; mb[6] = 255; mb[8] = 1;
    unsigned maximum = 0, audible = 0, renders = 0;
    for (unsigned frame = 0; frame < 15000; frame++) {
        if (frame == 1450) {
            /* Re-enter enhanced audio while paused, ignoring stale SFX. */
            mb[0]++; mb[1] = 3; mb[2]++;
            command(&ctx, COPROC_CMD_APU_CONFIG, &apu, sizeof(apu));
        }
        if (frame == 1470) { mb[0]++; mb[1] = 1; }
        if (frame == 1500 || frame == 1530) { mb[0]++; mb[1] = frame == 1500 ? 0 : 2; }
        if (frame == 2500 || frame == 2600) mb[7] = frame == 2500 ? 8 : 0;
        if (frame == 3000 || frame == 3010) mb[6] = frame == 3000 ? 0 : 255;
        if (frame == 3500 || frame == 3520) mb[8] = frame != 3500;
        if (frame == 4000 || frame == 4020) {
            mb[9]++; mb[10] = 1; mb[11] = 4; mb[12] = 60; mb[13] = frame == 4000 ? 180 : 0;
        }
        if (frame % 199 == 198) {
            mb[2]++; mb[3] = 8 + (frame / 199) % 4; mb[4] = 255; mb[5] = 1;
        }
        coproc_cmd_vm_step_t step = {0}; step.fuel_limit = 8192; step.reset_pc = 1;
        command(&ctx, COPROC_CMD_VM_STEP, &step, sizeof(step));
        assert(reply_op == COPROC_RSP_VM_RESULT);
        coproc_rsp_vm_result_t result; memcpy(&result, reply, sizeof(result));
        assert(result.status == COPROC_VM_STATUS_HALTED && !result.fault_code);
        if (frame == 1450)
            for (unsigned i = 0; i < 4; i++) assert(!data[PLAYER_petri_mix_volume + i]);
        if (result.steps_run > maximum) maximum = result.steps_run;
        for (unsigned i = 0; i < 4; i++) audible += data[PLAYER_petri_mix_volume + i] != 0;
        if (frame % 31 == 0) {
            coproc_cmd_apu_render_t render = {528, 8, 0};
            command(&ctx, COPROC_CMD_APU_RENDER, &render, sizeof(render));
            assert(reply_op == COPROC_RSP_APU_PCM && reply_len == 4 + 33 * 9);
            renders++;
        }
    }
    assert(audible > 10000);
    printf("PASS: 15000 tracker/SFX ticks, %u APU renders, max %u/8192 VM steps\n", renders, maximum);
    return 0;
}
