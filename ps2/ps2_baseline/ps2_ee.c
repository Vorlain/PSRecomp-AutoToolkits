#include "ps2_ee.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

ps2_cpu_t g_ee;
uint8_t  *g_ee_ram = NULL;
uint8_t   g_ee_scratch[PS2_SCRATCH_SIZE];
volatile uint32_t g_last_call_pc = 0;

#define FN_TABLE_SLOTS (1u << 21)
static ps2_fn_t g_fn_table[FN_TABLE_SLOTS];
static uint8_t  *g_ee_rom = NULL;
#define PS2_ROM_BASE 0x1FC00000u
#define PS2_ROM_SIZE (4u * 1024u * 1024u)
static uint32_t g_hw_regs[0x10000];
static uint64_t g_gs_csr = 0x00000008ull;

extern void ps2_host_pump_frame(void);
extern void ps2_sif_dma_transfer(uint32_t madr, uint32_t qwc, uint32_t tadr, uint32_t chcr);
extern void ps2_gif_dma_transfer(uint32_t madr, uint32_t qwc, uint32_t tadr, uint32_t chcr);

void ps2_ee_init(void) {
    if (!g_ee_ram) { extern uint8_t* ps2_cpp_get_ram(void); g_ee_ram = ps2_cpp_get_ram(); memcpy(g_ee_ram + 0x01FC0000u - 0x01FC0000u, g_ee_ram, 0); }
    if (!g_ee_rom) {
        g_ee_rom = (uint8_t *)calloc(1, PS2_ROM_SIZE);
        memcpy(g_ee_rom + 0x100, "PsIIlibkernl3000", 17);
        memcpy(g_ee_rom + 0x7FF00, "20040614-000000,ROMconf,PS20200AC20040614.bin", 46);
    }
    ps2_ee_reset();
}

void ps2_ee_reset(void) {
    memset(&g_ee, 0, sizeof(g_ee));
    memset(g_ee_scratch, 0, sizeof(g_ee_scratch));
    memset(g_hw_regs, 0, sizeof(g_hw_regs));
    g_ee.r[29].u32[0] = 0x01FFF000u;
    g_ee.vf[0][3] = 1.0f; g_ee.cop0[12] = 0x00070001u;
}

void ps2_ee_register(uint32_t addr, ps2_fn_t fn) {
    uint32_t phys = addr & 0x07FFFFFFu;
    if ((phys >> 2) < FN_TABLE_SLOTS) g_fn_table[phys >> 2] = fn;
}

static void exec_ram_stub(uint32_t pc) {
    for (int step = 0; step < 64 && pc; step++) {
        uint32_t w = ps2_rd32(pc), op = w >> 26, rs = (w >> 21) & 31, rt = (w >> 16) & 31, rd = (w >> 11) & 31, fn = w & 63;
        int16_t simm = (int16_t)(w & 0xFFFF);
        if (op == 0x0F) g_ee.r[rt].u64[0] = (int64_t)(int32_t)((w & 0xFFFFu) << 16);
        else if (op == 0x09 || op == 0x08) g_ee.r[rt].u64[0] = (int64_t)(int32_t)(g_ee.r[rs].u32[0] + simm);
        else if (op == 0x0D) g_ee.r[rt].u64[0] = g_ee.r[rs].u64[0] | (w & 0xFFFFu);
        else if (op == 0x23) g_ee.r[rt].u64[0] = (int64_t)(int32_t)ps2_rd32(g_ee.r[rs].u32[0] + simm);
        else if (op == 0x2B) ps2_wr32(g_ee.r[rs].u32[0] + simm, g_ee.r[rt].u32[0]);
        else if (op == 0 && fn == 0x21) g_ee.r[rd].u64[0] = (int64_t)(int32_t)(g_ee.r[rs].u32[0] + g_ee.r[rt].u32[0]);
        else if (op == 0 && fn == 0x08) { uint32_t tgt = g_ee.r[rs].u32[0]; pc += 4; w = ps2_rd32(pc); if ((w >> 26) == 0x09) g_ee.r[(w>>16)&31].u64[0] = (int64_t)(int32_t)(g_ee.r[(w>>21)&31].u32[0] + (int16_t)(w&0xFFFF)); if (rs != 31) ps2_ee_call(tgt); return; }
        pc += 4;
    }
}
void ps2_ee_call(uint32_t addr) { static uint32_t g_pump_div = 0; if ((++g_pump_div & 0x3FFFu) == 0) ps2_host_pump_frame();
    if (!addr) return;
    g_last_call_pc = addr;
    g_ee.r[0].u64[0] = 0; g_ee.r[0].u64[1] = 0;
    uint32_t phys = addr & 0x07FFFFFFu;
    if (addr == 0x00113EE0u) { void *p1 = ps2_ptr(g_ee.r[4].u32[0]), *p2 = ps2_ptr(g_ee.r[5].u32[0]); uint32_t n = g_ee.r[6].u32[0]; g_ee.r[2].u64[0] = (int64_t)((p1 && p2 && n) ? memcmp(p1, p2, n) : 0); return; } if (addr == 0x001416D0u) { ps2_hle_sif_bind_rpc(); return; } if (addr == 0x001418B0u) { ps2_hle_sif_call_rpc(); return; } if ((phys >> 2) < FN_TABLE_SLOTS && g_fn_table[phys >> 2]) {
        g_fn_table[phys >> 2]();
    } else {
        if (addr == 0x00173810u) { ps2_ee_call(0x00173C50u); return; }
        static uint32_t last_miss;
        { if (last_miss != addr) { last_miss = addr; fprintf(stderr, "EE_MISS addr=0x%08X ra=0x%08X\n", addr, g_ee.r[31].u32[0]); fflush(stderr); } exec_ram_stub(addr); }
    }
    g_ee.r[0].u64[0] = 0; g_ee.r[0].u64[1] = 0;
}

void ps2_erx_stub_call(uint32_t stub_addr) {
    uint32_t insn = ps2_rd32(stub_addr);
    if ((insn >> 26) == 0x02) {
        uint32_t tgt = ((stub_addr + 4u) & 0xF0000000u) | ((insn & 0x03FFFFFFu) << 2);
        ps2_ee_call(tgt);
    }
}

int ps2_ee_load_image(const char *bin_path, uint32_t base_addr) {
    FILE *f = fopen(bin_path, "rb");
    if (!f) return -1;
    fseek(f, 0, SEEK_END); long sz = ftell(f); fseek(f, 0, SEEK_SET);
    uint32_t phys = base_addr & 0x07FFFFFFu;
    if (sz <= 0 || phys + (uint32_t)sz > PS2_RAM_SIZE) { fclose(f); return -1; }
    fread(g_ee_ram + phys, 1, (size_t)sz, f);
    fclose(f);
    return 0;
}

