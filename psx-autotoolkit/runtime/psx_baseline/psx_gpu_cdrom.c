#include "psx_cpu.h"
#include <stdio.h>

static uint32_t g_istats = 0;
static uint32_t g_imask  = 0;
static uint32_t g_vsync_polls = 0;

uint32_t psx_hw_read32(PSXContext* ctx, uint32_t phys) {
    static uint32_t hw_cnt = 0;
    if ((++hw_cnt & 0x3FFFFu) == 0) {
        fprintf(stderr, "[PSX_SPIN] cnt=%u phys=0x%08X istat=0x%04X imask=0x%04X ra=0x%08X\n",
                hw_cnt, phys, g_istats, g_imask, ctx->r[31]);
        fflush(stderr);
    }
    if (phys >= 0x1F801800u && phys <= 0x1F801803u) return psx_cdrom_read8(phys);
    if (phys == 0x1F801070u) return g_istats | (psx_cdrom_get_irq() ? 4u : 0u);
    if (phys == 0x1F801074u) return g_imask;
    if (phys == 0x1F801810u) return psx_gpu_read_gp0(ctx);
    if (phys == 0x1F801814u) {
        ctx->gpu_stat ^= (1u << 31);
        if ((++g_vsync_polls & 0xFFu) == 0) {
            g_istats |= 1u;
            if ((g_vsync_polls & 0xFFFFu) == 0) {
                fprintf(stderr, "[PSX_HB] vsync=%u istat=0x%04X imask=0x%04X ra=0x%08X\n", g_vsync_polls, g_istats, g_imask, ctx->r[31]);
            }
            psx_gpu_present(ctx);
            if (g_imask & 1u) psx_trigger_irq(ctx);
        }
        return ctx->gpu_stat;
    }
    if (phys >= 0x1F801100u && phys < 0x1F801130u) return (uint32_t)(ctx->cycles & 0xFFFFu);
    return 0;
}

void psx_hw_write32(PSXContext* ctx, uint32_t phys, uint32_t val) {
    if (phys >= 0x1F801800u && phys <= 0x1F801803u) { psx_cdrom_write8(phys, (uint8_t)val); if (psx_cdrom_get_irq() && (g_imask & 4u)) psx_trigger_irq(ctx); return; }
    if (phys == 0x1F801070u) { g_istats &= val; return; }
    if (phys == 0x1F801074u) {
        g_imask = val;
        fprintf(stderr, "[PSX_IRQ] I_MASK=0x%04X (cd_irq=%u)\n", val, psx_cdrom_get_irq());
        return;
    }
    if (phys == 0x1F801810u) { psx_gpu_write_gp0(ctx, val); return; }
    if (phys == 0x1F801814u) { psx_gpu_write_gp1(ctx, val); return; }

    if (phys == 0x1F8010A8u && (val & (1u << 24))) {
        psx_gpu_dma2(ctx, psx_read32(ctx, 0x1F8010A0u), psx_read32(ctx, 0x1F8010A4u), val);
        return;
    }
    if (phys == 0x1F8010B8u && (val & (1u << 24))) {
        psx_cdrom_dma3(ctx, psx_read32(ctx, 0x1F8010B0u), psx_read32(ctx, 0x1F8010B4u));
        return;
    }
    if (phys == 0x1F8010E8u && (val & (1u << 24))) {
        uint32_t addr  = psx_read32(ctx, 0x1F8010E0u) & 0x1FFFFCu;
        uint32_t words = psx_read32(ctx, 0x1F8010E4u) & 0xFFFFu;
        if (words == 0) words = 0x10000u;
        while (words-- > 0) {
            uint32_t next = (words == 0) ? 0x00FFFFFFu : ((addr - 4u) & 0x1FFFFCu);
            psx_write32(ctx, addr, next);
            addr = (addr - 4u) & 0x1FFFFCu;
        }
        return;
    }
}








