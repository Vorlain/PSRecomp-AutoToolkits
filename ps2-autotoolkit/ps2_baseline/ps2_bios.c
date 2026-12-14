#include "ps2_ee.h"
#include "ps2_sif_server.h"
#include <windows.h>
#include <stdio.h>
#include <string.h>

typedef struct {
    int active, status, entry, stack, gp, prio, init_prio, wait_type, wait_id, wakeup_count;
    uint64_t saved_r[32];
} ee_thread_t;

typedef struct {
    int active, count, max_count, init_count, wait_threads;
} ee_sema_t;

typedef struct {
    int active, cause, handler, arg;
} ee_intc_t;

static ee_thread_t g_threads[64];
static ee_sema_t   g_semas[128];
static ee_intc_t   g_intcs[32];
static int         g_cur_tid = 1;
static uint32_t    g_alarm_id = 1;

extern void ps2_host_pump_frame(void);

static void init_kernel_once(void) {
    static int inited = 0;
    if (inited) return;
    inited = 1;
    memset(g_threads, 0, sizeof(g_threads));
    memset(g_semas, 0, sizeof(g_semas));
    memset(g_intcs, 0, sizeof(g_intcs));
    g_threads[1].active = 1;
    g_threads[1].status = 1;
    g_threads[1].prio = 16;
    g_cur_tid = 1;
}

void ps2_fire_vblank_handlers(void) {
    init_kernel_once();
    for (int i = 0; i < 32; i++) {
        if (g_intcs[i].active && (g_intcs[i].cause == 2 || g_intcs[i].cause == 3) && g_intcs[i].handler) {
            ps2_cpu_t snap = g_ee;
            g_ee.r[4].u64[0] = (uint64_t)g_intcs[i].cause;
            g_ee.r[5].u64[0] = (uint64_t)(uint32_t)g_intcs[i].arg;
            ps2_ee_call((uint32_t)g_intcs[i].handler);
            g_ee = snap;
        }
    }
}

static void run_ready_threads(void) {
    for (int tid = 2; tid < 64; tid++) {
        if (g_threads[tid].active && g_threads[tid].status == 2 && g_threads[tid].entry) {
            ps2_cpu_t snap = g_ee;
            int prev = g_cur_tid;
            g_cur_tid = tid;
            g_threads[tid].status = 1;
            memcpy(g_ee.r, g_threads[tid].saved_r, sizeof(g_ee.r));
            uint32_t ep = (uint32_t)g_threads[tid].entry;
            g_threads[tid].entry = 0;
            ps2_ee_call(ep);
            g_threads[tid].status = 16;
            g_cur_tid = prev;
            g_ee = snap;
        }
    }
}

void ps2_syscall(void) {
    init_kernel_once();
    int32_t num = g_ee.r[3].s32[0];
    if (num < 0) num = -num;
    uint32_t a0 = g_ee.r[4].u32[0], a1 = g_ee.r[5].u32[0], a2 = g_ee.r[6].u32[0], a3 = g_ee.r[7].u32[0];

    switch (num) {
        case 0x01: case 0x02: case 0x04: case 0x06: case 0x07:
            g_ee.r[2].u64[0] = 0; break;
        case 0x10: case 0x11: {
            int slot = -1;
            for (int i = 0; i < 32; i++) if (!g_intcs[i].active) { slot = i; break; }
            if (slot >= 0) { g_intcs[slot].active = 1; g_intcs[slot].cause = (int)a0; g_intcs[slot].handler = (int)a1; g_intcs[slot].arg = (int)a3; }
            g_ee.r[2].u64[0] = (int64_t)slot; break;
        }
        case 0x12:
            if (a1 < 32) g_intcs[a1].active = 0;
            g_ee.r[2].u64[0] = 0; break;
        case 0x14: case 0x15: case 0x16: case 0x17:
            g_ee.r[2].u64[0] = 1; break;
        case 0x18: case 0x19:
            g_ee.r[2].u64[0] = (int64_t)(g_alarm_id++); break;
        case 0x1A: case 0x1B:
            g_ee.r[2].u64[0] = 0; break;
        case 0x20: {
            int tid = -1;
            for (int i = 2; i < 64; i++) if (!g_threads[i].active) { tid = i; break; }
            if (tid > 0 && a0 && ps2_ptr(a0)) {
                g_threads[tid].active = 1; g_threads[tid].status = 16;
                g_threads[tid].entry = (int)ps2_rd32(a0 + 4); fprintf(stderr, "[th] CreateThread tid=%d entry=0x%08X\n", tid, g_threads[tid].entry); fflush(stderr);
                g_threads[tid].stack = (int)(ps2_rd32(a0 + 8) + ps2_rd32(a0 + 12) - 64);
                g_threads[tid].gp = (int)ps2_rd32(a0 + 16);
                g_threads[tid].prio = (int)ps2_rd32(a0 + 20);
                memset(g_threads[tid].saved_r, 0, sizeof(g_threads[tid].saved_r));
                g_threads[tid].saved_r[28] = (uint32_t)g_threads[tid].gp;
                g_threads[tid].saved_r[29] = (uint32_t)g_threads[tid].stack;
            }
            g_ee.r[2].u64[0] = (int64_t)tid; break;
        }
        case 0x21:
            if (a0 >= 2 && a0 < 64) g_threads[a0].active = 0;
            g_ee.r[2].u64[0] = 0; break;
        case 0x22:
            if (a0 >= 2 && a0 < 64 && g_threads[a0].active) { g_threads[a0].saved_r[4] = a1; g_threads[a0].status = 2; run_ready_threads(); }
            g_ee.r[2].u64[0] = 0; break;
        case 0x23: case 0x24:
            g_threads[g_cur_tid].status = 16; g_ee.r[2].u64[0] = 0; break;
        case 0x25:
            if (a0 >= 2 && a0 < 64) g_threads[a0].status = 16;
            g_ee.r[2].u64[0] = 0; break;
        case 0x29: case 0x2A:
            if (a0 < 64) g_threads[a0].prio = (int)a1;
            g_ee.r[2].u64[0] = 16; break;
        case 0x2B: case 0x2C:
            run_ready_threads(); ps2_fire_vblank_handlers(); ps2_host_pump_frame(); g_ee.r[2].u64[0] = 0; break;
        case 0x2F: case 0x7F:
            g_ee.r[2].u64[0] = (int64_t)g_cur_tid; break;
        case 0x30:
            if (a1 && ps2_ptr(a1)) { int tid = (a0 == 0) ? g_cur_tid : (int)a0; ps2_wr32(a1 + 0, (tid > 0 && tid < 64 && g_threads[tid].active) ? (uint32_t)g_threads[tid].status : 16u); ps2_wr32(a1 + 20, 16); }
            g_ee.r[2].u64[0] = 1; break;
        case 0x32:
            run_ready_threads(); ps2_fire_vblank_handlers(); ps2_host_pump_frame(); Sleep(1); g_ee.r[2].u64[0] = 0; break;
        case 0x33: case 0x34:
            if (a0 < 64) g_threads[a0].wakeup_count++;
            g_ee.r[2].u64[0] = 0; break;
        case 0x35: case 0x36:
            g_ee.r[2].u64[0] = 0; break;
        case 0x3C: g_ee.r[2].u64[0] = 0x01FFF000u; break;
        case 0x3D: g_ee.r[2].u64[0] = a0 + a1; break;
        case 0x3E: g_ee.r[2].u64[0] = 0x01E00000u; break;
        case 0x40: {
            int sid = -1;
            for (int i = 1; i < 128; i++) if (!g_semas[i].active) { sid = i; break; }
            if (sid > 0 && a0 && ps2_ptr(a0)) { g_semas[sid].active = 1; g_semas[sid].count = (int)ps2_rd32(a0 + 0); g_semas[sid].max_count = (int)ps2_rd32(a0 + 4); g_semas[sid].init_count = (int)ps2_rd32(a0 + 8); }
            g_ee.r[2].u64[0] = (int64_t)sid; break;
        }
        case 0x41:
            if (a0 > 0 && a0 < 128) g_semas[a0].active = 0;
            g_ee.r[2].u64[0] = 0; break;
        case 0x42: case 0x43:
            if (a0 > 0 && a0 < 128 && g_semas[a0].active) g_semas[a0].count++;
            g_ee.r[2].u64[0] = 0; break;
        case 0x44:
            if (a0 > 0 && a0 < 128 && g_semas[a0].active) { if (g_semas[a0].count > 0) g_semas[a0].count--; else { run_ready_threads(); ps2_fire_vblank_handlers(); ps2_host_pump_frame(); } }
            g_ee.r[2].u64[0] = 0; break;
        case 0x45:
            if (a0 > 0 && a0 < 128 && g_semas[a0].active && g_semas[a0].count > 0) { g_semas[a0].count--; g_ee.r[2].u64[0] = 0; } else g_ee.r[2].u64[0] = -1;
            break;
        case 0x46: case 0x56:
            if (a1 && ps2_ptr(a1)) { int active = (a0 > 0 && a0 < 128 && g_semas[a0].active); ps2_wr32(a1 + 0, active ? (uint32_t)g_semas[a0].count : 0u); ps2_wr32(a1 + 4, active ? (uint32_t)g_semas[a0].max_count : 1u); ps2_wr32(a1 + 8, active ? (uint32_t)g_semas[a0].init_count : 0u); ps2_wr32(a1 + 12, 0); }
            g_ee.r[2].u64[0] = (a0 > 0 && a0 < 128 && g_semas[a0].active) ? (int64_t)a0 : -1; break;
        case 0x5A: case 0x5B: case 0x64: case 0x68:
            g_ee.r[2].u64[0] = 0; break;
        case 0x71: g_ee.r[2].u64[0] = 0x0000FF00u; break;
        case 0x70: case 0x73:
            if (a0 && ps2_ptr(a0)) ps2_wr32(a0, 1);
            if (a1 && ps2_ptr(a1)) ps2_wr32(a1, 1);
            g_ee.r[2].u64[0] = 0; break;
        case 0x78:
            for (uint32_t i = 0; i < a1; i++) { uint32_t d = a0 + i * 16u; handle_sif_packet(ps2_rd32(d), ps2_rd32(d + 8)); }
            g_ee.r[2].u64[0] = 1; break;
        case 0x79:
            g_ee.r[2].u64[0] = (uint64_t)(int64_t)-1; break;
        case 0x7A: {
            static uint32_t g_sif_regs[32];
            g_sif_regs[a0 & 31u] = a1;
            g_ee.r[2].u64[0] = a1;
            break;
        }
        case 0x7B:
            g_ee.r[2].u64[0] = (a0 == 4) ? 0x00070000u : 0x00081000u; break;
        case 0x75:
            if (a1 && ps2_ptr(a1)) fwrite(ps2_ptr(a1), 1, a2, stderr);
            g_ee.r[2].u64[0] = a2; break;
        case 0x83: g_ee.r[2].u64[0] = 0; break;
        default: g_ee.r[2].u64[0] = 0; break;
    }
}

extern void ps2_gif_parse_packet(const uint8_t *data, uint32_t qwc);
static char g_game_dir[512];
void ps2_set_game_dir(const char *dir) { if (dir) strncpy(g_game_dir, dir, sizeof(g_game_dir) - 1); }
void ps2_sif_dma_transfer(uint32_t madr, uint32_t qwc, uint32_t tadr, uint32_t chcr) {
    (void)tadr; (void)chcr;
    if (madr && qwc >= 1) handle_sif_packet(madr, qwc * 16u);
}
void ps2_gif_dma_transfer(uint32_t madr, uint32_t qwc, uint32_t tadr, uint32_t chcr) {
    (void)tadr; (void)chcr;
    void *p = ps2_ptr(madr);
    if (p && qwc) ps2_gif_parse_packet((const uint8_t *)p, qwc);
}
