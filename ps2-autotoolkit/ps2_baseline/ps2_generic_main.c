#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <windows.h>
#include "ps2_ee.h"
#include "ps2_bridge.h"
#include "ps2_recomp.h"

extern void ps2_fire_vblank_handlers(void);
void ps2_hle_sif_bind(void) {
    uint32_t bd = g_ee.r[4].u32[0], sid = g_ee.r[5].u32[0];
    fprintf(stderr, "[sif-hle] BindRpc(sid=0x%08X)\n", sid); fflush(stderr);
    if (bd) { ps2_wr32(bd + 32, sid); ps2_wr32(bd + 36, 0x10000000u | (sid & 0xFFFFu)); }
    g_ee.r[2].u64[0] = 0;
}
void ps2_hle_sif_call(void) {
    uint32_t bd = g_ee.r[4].u32[0], fno = g_ee.r[5].u32[0], send = g_ee.r[7].u32[0], recv = g_ee.r[9].u32[0];
    int32_t ssize = g_ee.r[8].s32[0], rsize = (int32_t)ps2_rd32(g_ee.r[29].u32[0] + 16);
    uint32_t end_fn = ps2_rd32(g_ee.r[29].u32[0] + 20), end_arg = ps2_rd32(g_ee.r[29].u32[0] + 24);
    uint32_t sid = bd ? ps2_rd32(bd + 32) : 0;
    if (recv) {
        ps2_wr32(recv, (sid == 0x80000596u && fno == 3) ? 2u : (sid == 0x80000596u && fno == 4) ? 0x14u : 1u);
        if (rsize >= 16 && sid == 0x80000592u && fno == 0 && ssize == 4) {
            ps2_wr32(recv, 0); ps2_wr32(recv + 4, 0x00100000u); ps2_wr32(recv + 8, 0x00100000u); ps2_wr32(recv + 12, 0x00010000u);
        }
    }
    if (send && ssize >= 16 && sid != 0x80000592u) { ps2_wr32(send + 4, 1u); ps2_wr32(send + 8, 1u); ps2_wr32(send + 12, 1u); }
    if (end_fn) { g_ee.r[4].u64[0] = end_arg; ps2_ee_call(end_fn); }
    g_ee.r[2].u64[0] = 0;
}
static uint32_t g_call_ring[32];
static uint32_t g_call_idx = 0;
void ps2_trace_pc(uint32_t pc) { g_call_ring[(g_call_idx++) & 31u] = pc; }

static void dump_call_ring(void) {
    fprintf(stderr, "[call-stack] ");
    for (int i = 0; i < 16; ++i) {
        uint32_t pc = g_call_ring[(g_call_idx - 16 + i) & 31u];
        if (pc) fprintf(stderr, "0x%08X -> ", pc);
    }
    fprintf(stderr, "END\n"); fflush(stderr);
}

static void on_exit_log(void) {
    dump_call_ring();
    fprintf(stderr, "[atexit] last_pc=0x%08X ra=0x%08X gif=%u prims=%u\n",
            g_last_call_pc, g_ee.r[31].u32[0], ps2_cpp_gif_packets(), ps2_cpp_prims_drawn());
    fflush(stderr);
}

static LONG WINAPI on_crash_log(EXCEPTION_POINTERS *ep) {
    dump_call_ring();
    fprintf(stderr, "[crash] code=0x%08lX last_pc=0x%08X ra=0x%08X sp=0x%08X\n",
            ep->ExceptionRecord->ExceptionCode, g_last_call_pc, g_ee.r[31].u32[0], g_ee.r[29].u32[0]);
    fflush(stderr);
    return EXCEPTION_EXECUTE_HANDLER;
}

int main(int argc, char **argv) {
    SetUnhandledExceptionFilter(on_crash_log);
    atexit(on_exit_log);

    const char *iso_path = (argc > 1 && argv[1][0] != '-') ? argv[1] : "GameData\\disc.iso";
    int smoke_test = 0;
    for (int i = 1; i < argc; ++i) if (strcmp(argv[i], "--smoke-test") == 0) smoke_test = 1;

    ps2_ee_init();
    ps2_recomp_register_all();
    ps2_cpp_boot_init(iso_path, "PS2 Native Recompilation", 1280, 720, 0);

    FILE *img = fopen("GameData\\ps2_image.bin", "rb");
    if (!img) { fprintf(stderr, "[boot] Missing GameData\\ps2_image.bin\n"); return 1; }
    fread(ps2_ptr(0x00100000u), 1, 0x01F00000u, img);
    fclose(img);

    g_ee.r[29].u64[0] = 0x01FFF000u;
    ps2_run_global_ctors();
    ps2_ee_call(PS2_ENTRY_ADDR);

    while (1) {
        ps2_fire_vblank_handlers();
        ps2_host_pump_frame();
        if (smoke_test && ps2_cpp_gif_packets() >= 10 && ps2_cpp_prims_drawn() >= 100) {
            fprintf(stderr, "[smoke-test] PASS gif=%u prims=%u\n", ps2_cpp_gif_packets(), ps2_cpp_prims_drawn());
            return 0;
        }
        Sleep(16);
    }
    return 0;
}
