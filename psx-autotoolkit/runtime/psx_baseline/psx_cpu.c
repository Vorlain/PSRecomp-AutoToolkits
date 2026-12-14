#include "psx_cpu.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

void psx_init(PSXContext* ctx) {
    memset(ctx, 0, sizeof(*ctx));
    ctx->ram        = (uint8_t*)calloc(1, PSX_RAM_SIZE);
    ctx->scratchpad = (uint8_t*)calloc(1, PSX_SCRATCHPAD_SIZE);
    ctx->bios       = (uint8_t*)calloc(1, PSX_BIOS_SIZE);
    ctx->func_table = (PSXFunc*)calloc(PSX_RAM_SIZE / 4, sizeof(PSXFunc));
    ctx->gpu_stat   = 0x1C000000u; // Ready to receive DMA/CMD
    ctx->running    = 1;
}

void psx_destroy(PSXContext* ctx) {
    free(ctx->ram);
    free(ctx->scratchpad);
    free(ctx->bios);
    free(ctx->func_table);
}

static inline uint32_t mask_addr(uint32_t addr) {
    return addr & 0x1FFFFFFFu;
}

uint8_t psx_read8(PSXContext* ctx, uint32_t addr) {
    uint32_t p = mask_addr(addr);
    if (p < PSX_RAM_SIZE) return ctx->ram[p];
    if (p >= 0x1F800000u && p < 0x1F800400u) return ctx->scratchpad[p - 0x1F800000u];
    if (p >= 0x1FC00000u && p < 0x1FC80000u) return ctx->bios[p - 0x1FC00000u];
    if (p >= 0x1F801800u && p <= 0x1F801803u) return (uint8_t)psx_cdrom_read8(p);
    return (uint8_t)(psx_hw_read32(ctx, p & ~3u) >> ((p & 3u) * 8));
}

uint16_t psx_read16(PSXContext* ctx, uint32_t addr) {
    uint32_t p = mask_addr(addr);
    if (p + 1 < PSX_RAM_SIZE) return *(uint16_t*)(ctx->ram + p);
    if (p >= 0x1F800000u && p + 1 < 0x1F800400u) return *(uint16_t*)(ctx->scratchpad + (p - 0x1F800000u));
    return (uint16_t)(psx_hw_read32(ctx, p & ~3u) >> ((p & 2u) * 8));
}

uint32_t psx_read32(PSXContext* ctx, uint32_t addr) {
    uint32_t p = mask_addr(addr);
    if (p + 3 < PSX_RAM_SIZE) return *(uint32_t*)(ctx->ram + p);
    if (p >= 0x1F800000u && p + 3 < 0x1F800400u) return *(uint32_t*)(ctx->scratchpad + (p - 0x1F800000u));
    if (p >= 0x1FC00000u && p + 3 < 0x1FC80000u) return *(uint32_t*)(ctx->bios + (p - 0x1FC00000u));
    return psx_hw_read32(ctx, p);
}

void psx_write8(PSXContext* ctx, uint32_t addr, uint8_t val) {
    uint32_t p = mask_addr(addr);
    if (p < PSX_RAM_SIZE) { ctx->ram[p] = val; return; }
    if (p >= 0x1F800000u && p < 0x1F800400u) { ctx->scratchpad[p - 0x1F800000u] = val; return; }
    if (p >= 0x1F801800u && p <= 0x1F801803u) { psx_hw_write32(ctx, p, val); return; }
    psx_hw_write32(ctx, p & ~3u, (uint32_t)val << ((p & 3u) * 8));
}

void psx_write16(PSXContext* ctx, uint32_t addr, uint16_t val) {
    uint32_t p = mask_addr(addr);
    if (p + 1 < PSX_RAM_SIZE) { *(uint16_t*)(ctx->ram + p) = val; return; }
    if (p >= 0x1F800000u && p + 1 < 0x1F800400u) { *(uint16_t*)(ctx->scratchpad + (p - 0x1F800000u)) = val; return; }
    psx_hw_write32(ctx, p & ~3u, (uint32_t)val << ((p & 2u) * 8));
}

void psx_write32(PSXContext* ctx, uint32_t addr, uint32_t val) {
    uint32_t p = mask_addr(addr);
    if (p + 3 < PSX_RAM_SIZE) { *(uint32_t*)(ctx->ram + p) = val; return; }
    if (p >= 0x1F800000u && p + 3 < 0x1F800400u) { *(uint32_t*)(ctx->scratchpad + (p - 0x1F800000u)) = val; return; }
    psx_hw_write32(ctx, p, val);
}

void psx_bind_func(PSXContext* ctx, uint32_t addr, PSXFunc fn) {
    uint32_t p = mask_addr(addr);
    if (p < PSX_RAM_SIZE) ctx->func_table[p >> 2] = fn;
}

static uint32_t g_irq_rp[8]; static int g_num_irq_rp = 0;
static uint32_t g_ev_cb[16]; static int g_num_ev_cb = 0;

static uint32_t g_hook_entry_int = 0;

void psx_trigger_irq(PSXContext* ctx) {
    if ((ctx->cop0[12] & 1u) == 0) return; // IEc disabled
    if (g_hook_entry_int != 0) {
        uint32_t handler = psx_read32(ctx, g_hook_entry_int + 0u);
        if (handler != 0) {
            uint32_t saved_r[32];
            memcpy(saved_r, ctx->r, sizeof(saved_r));
            uint32_t saved_hi = ctx->hi, saved_lo = ctx->lo;
            uint32_t sp = psx_read32(ctx, g_hook_entry_int + 4u);
            uint32_t fp = psx_read32(ctx, g_hook_entry_int + 8u);
            uint32_t gp = psx_read32(ctx, g_hook_entry_int + 44u);
            if (sp) ctx->r[29] = sp;
            if (fp) ctx->r[30] = fp;
            if (gp) ctx->r[28] = gp;
            ctx->cop0[13] = (1u << 10);
            ctx->r[31] = 0x80000080u;
            psx_call_indirect(ctx, handler);
            memcpy(ctx->r, saved_r, sizeof(saved_r));
            ctx->hi = saved_hi; ctx->lo = saved_lo;
            return;
        }
    }
    for (int i = 0; i < g_num_irq_rp; i++) {
        uint32_t fn1 = psx_read32(ctx, g_irq_rp[i] + 4u);
        uint32_t fn2 = psx_read32(ctx, g_irq_rp[i] + 8u);
        if (fn1) { ctx->r[31] = 0x80000080u; psx_call_indirect(ctx, fn1); }
        if (fn2) { ctx->r[31] = 0x80000080u; psx_call_indirect(ctx, fn2); }
    }
    for (int i = 0; i < g_num_ev_cb; i++) {
        if (g_ev_cb[i]) { ctx->r[31] = 0x80000080u; psx_call_indirect(ctx, g_ev_cb[i]); }
    }
}

static void psx_bios_hle(PSXContext* ctx, uint32_t vec) {
    uint32_t fn = ctx->r[9]; // $t1 holds BIOS function index
    static uint32_t b_seen[128]; static int nb_seen = 0; uint32_t key = (vec << 16) | (fn & 0xFFFFu);
    int bfound = 0; for (int i = 0; i < nb_seen; i++) if (b_seen[i] == key) bfound = 1;
    if (!bfound && nb_seen < 128) {
        b_seen[nb_seen++] = key;
        fprintf(stderr, "[PSX_BIOS] vec=0x%02X fn=0x%02X (a0=0x%08X a1=0x%08X ra=0x%08X)\n", vec, fn, ctx->r[4], ctx->r[5], ctx->r[31]);
        fflush(stderr);
    }
    if (vec == 0xB0 && fn == 0x35) { // write(fd, buf, len)
        uint32_t fd = ctx->r[4], src = mask_addr(ctx->r[5]), len = ctx->r[6];
        if ((fd == 1 || fd == 2) && src + len <= PSX_RAM_SIZE) {
            fwrite(ctx->ram + src, 1, len, stdout); fflush(stdout);
        }
        ctx->r[2] = len;
        return;
    }
    static uint32_t g_irq_rp[8]; static int g_num_irq_rp = 0;
    if (vec == 0xC0 && fn == 0x02) { // SysEnqIntRP(priority, struc)
        if (g_num_irq_rp < 8) g_irq_rp[g_num_irq_rp++] = ctx->r[5];
        fprintf(stderr, "[PSX_BIOS] SysEnqIntRP struc=0x%08X (fn1=0x%08X fn2=0x%08X)\n",
                ctx->r[5], psx_read32(ctx, ctx->r[5] + 4), psx_read32(ctx, ctx->r[5] + 8));
        ctx->r[2] = 1;
        return;
    }
    if (vec == 0xB0 && fn == 0x19) { // HookEntryInt(JMP_BUF* a0)
        g_hook_entry_int = ctx->r[4];
        fprintf(stderr, "[PSX_BIOS] HookEntryInt buf=0x%08X -> handler=0x%08X\n",
                g_hook_entry_int, psx_read32(ctx, g_hook_entry_int));
        return;
    }
    if (vec == 0xB0 && fn == 0x17) { // ReturnFromException()
        return;
    }
    if (vec == 0xB0 && fn == 0x08) { // OpenEvent(class, spec, mode, func)
        uint32_t cb = ctx->r[7];
        if (cb && g_num_ev_cb < 16) g_ev_cb[g_num_ev_cb++] = cb;
        fprintf(stderr, "[PSX_BIOS] OpenEvent class=0x%08X spec=0x%08X cb=0x%08X\n", ctx->r[4], ctx->r[5], cb);
        ctx->r[2] = 0xF1000000u + (uint32_t)g_num_ev_cb;
        return;
    }
    if (vec == 0xC0 && fn == 0x02) { // SysEnqIntRP(priority, struc)
        if (g_num_irq_rp < 8) g_irq_rp[g_num_irq_rp++] = ctx->r[5];
        fprintf(stderr, "[PSX_BIOS] SysEnqIntRP struc=0x%08X (fn1=0x%08X fn2=0x%08X)\n",
                ctx->r[5], psx_read32(ctx, ctx->r[5] + 4), psx_read32(ctx, ctx->r[5] + 8));
        ctx->r[2] = 1;
        return;
    }
    if (vec == 0xA0 && fn == 0x39) { // InitHeap(addr, size)
        ctx->r[2] = 1;
        return;
    }
    if (vec == 0xA0 && fn == 0x3C) { putchar((char)ctx->r[4]); return; } // putchar
    if (vec == 0xB0 && fn == 0x3D) { putchar((char)ctx->r[4]); return; } // putchar
    if (vec == 0xA0 && fn == 0x3E) { puts((const char*)(ctx->ram + mask_addr(ctx->r[4]))); return; } // puts
    if (vec == 0xB0 && fn == 0x3F) { puts((const char*)(ctx->ram + mask_addr(ctx->r[4]))); return; } // puts
    if (vec == 0xA0 && fn == 0x28) { // bzero(dst, len)
        uint32_t dst = mask_addr(ctx->r[4]), len = ctx->r[5];
        if (dst + len <= PSX_RAM_SIZE) memset(ctx->ram + dst, 0, len);
        return;
    }
    if (vec == 0xA0 && fn == 0x2A) { // memcpy(dst, src, len)
        uint32_t dst = mask_addr(ctx->r[4]), src = mask_addr(ctx->r[5]), len = ctx->r[6];
        if (dst + len <= PSX_RAM_SIZE && src + len <= PSX_RAM_SIZE) memcpy(ctx->ram + dst, ctx->ram + src, len);
        return;
    }
    if (vec == 0xA0 && fn == 0x2B) { // memset(dst, val, len)
        uint32_t dst = mask_addr(ctx->r[4]), len = ctx->r[6];
        if (dst + len <= PSX_RAM_SIZE) memset(ctx->ram + dst, (int)ctx->r[5], len);
        return;
    }
}

void psx_call_indirect(PSXContext* ctx, uint32_t addr) {
    uint32_t p = mask_addr(addr);
    if (p == 0xA0 || p == 0xB0 || p == 0xC0) { psx_bios_hle(ctx, p); return; }
    if (p < PSX_RAM_SIZE && ctx->func_table[p >> 2]) {
        ctx->func_table[p >> 2](ctx);
        return;
    }
    static uint32_t seen[256]; static int n_seen = 0; int found = 0;
    for (int i = 0; i < n_seen; i++) if (seen[i] == addr) found = 1;
    if (!found && n_seen < 256) {
        seen[n_seen++] = addr;
        fprintf(stderr, "[PSX_WARN] Unmapped indirect call 0x%08X (ra=0x%08X)\n", addr, ctx->r[31]);
        FILE* uf = fopen("unmapped_calls.txt", "a");
        if (uf) { fprintf(uf, "0x%08X\n", addr); fclose(uf); }
    }
}

void psx_syscall(PSXContext* ctx, uint32_t code) {
    (void)code;
    uint32_t fn = ctx->r[4]; // $a0: 1=EnterCriticalSection, 2=ExitCriticalSection
    if (fn == 1) ctx->cop0[12] &= ~0x0401u;
    else if (fn == 2) ctx->cop0[12] |= 0x0401u;
}

/* psx_gte_exec implemented in psx_gte.c */

void psx_interp_step(PSXContext* ctx, uint32_t pc, uint32_t word) {
    ctx->cycles++;
    if ((ctx->cycles & 0x7FFFFFu) == 0) {
        fprintf(stderr, "[PSX_STEP] cyc=%llu pc=0x%08X word=0x%08X ra=0x%08X\n",
                (unsigned long long)ctx->cycles, pc, word, ctx->r[31]);
        fflush(stderr);
    }
}

uint32_t psx_lwl(PSXContext* ctx, uint32_t addr, uint32_t rt) {
    uint32_t mem = psx_read32(ctx, addr & ~3u);
    uint32_t shift = (addr & 3u) * 8u;
    return (rt & (0x00FFFFFFu >> shift)) | (mem << (24u - shift));
}

uint32_t psx_lwr(PSXContext* ctx, uint32_t addr, uint32_t rt) {
    uint32_t mem = psx_read32(ctx, addr & ~3u);
    uint32_t shift = (addr & 3u) * 8u;
    return (rt & (0xFFFFFF00u << (24u - shift))) | (mem >> shift);
}

void psx_swl(PSXContext* ctx, uint32_t addr, uint32_t rt) {
    uint32_t a = addr & ~3u, mem = psx_read32(ctx, a), shift = (addr & 3u) * 8u;
    psx_write32(ctx, a, (mem & (0xFFFFFF00u << shift)) | (rt >> (24u - shift)));
}

void psx_swr(PSXContext* ctx, uint32_t addr, uint32_t rt) {
    uint32_t a = addr & ~3u, mem = psx_read32(ctx, a), shift = (addr & 3u) * 8u;
    psx_write32(ctx, a, (mem & (0x00FFFFFFu >> (24u - shift))) | (rt << shift));
}

uint32_t psx_gte_mfc2(PSXContext* ctx, uint32_t rd) { return ctx->gte_data[rd & 31u]; }
uint32_t psx_gte_cfc2(PSXContext* ctx, uint32_t rd) { return ctx->gte_ctrl[rd & 31u]; }
void     psx_gte_mtc2(PSXContext* ctx, uint32_t rd, uint32_t val) { ctx->gte_data[rd & 31u] = val; }
void     psx_gte_ctc2(PSXContext* ctx, uint32_t rd, uint32_t val) { ctx->gte_ctrl[rd & 31u] = val; }










