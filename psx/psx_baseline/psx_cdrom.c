#include "psx_cpu.h"
#include <stdio.h>
#include <string.h>

static FILE*    g_disc = NULL;
static int      g_is_raw = 0;
static uint32_t g_lba = 0;
static uint32_t g_read_start_lba = 0;
static uint8_t  g_param[16];
static int      g_param_len = 0;
static uint8_t  g_resp[16];
static int      g_resp_len = 0;
static int      g_resp_pos = 0;
static uint8_t  g_sec_buf[2048];
static int      g_sec_pos = 2048;
static uint8_t  g_cd_index = 0;
static uint8_t  g_cd_irq = 0;

static inline uint8_t bcd2bin(uint8_t b) { return (uint8_t)(((b >> 4) * 10) + (b & 0x0F)); }

int psx_cdrom_open(const char* path) {
    if (g_disc) { fclose(g_disc); g_disc = NULL; }
    g_disc = fopen(path, "rb");
    if (!g_disc) return 0;
    fseek(g_disc, 0, SEEK_END);
    long sz = ftell(g_disc);
    fseek(g_disc, 0, SEEK_SET);
    g_is_raw = ((sz % 2352) == 0 && (sz % 2048) != 0) ? 1 : 0;
    printf("[PSX_CD] Mounted %s (raw_2352=%d)\n", path, g_is_raw);
    return 1;
}

static void cd_read_sector_to_buf(void) {
    if (!g_disc) { memset(g_sec_buf, 0, sizeof(g_sec_buf)); g_sec_pos = 0; return; }
    long off = g_is_raw ? ((long)g_lba * 2352L + 24L) : ((long)g_lba * 2048L);
    fseek(g_disc, off, SEEK_SET);
    fread(g_sec_buf, 1, 2048, g_disc);
    g_lba++;
    g_sec_pos = 0;
}

static void cd_push_resp(uint8_t b) {
    if (g_resp_len < 16) g_resp[g_resp_len++] = b;
}

static void cd_exec_cmd(uint8_t cmd) {
    g_resp_len = 0; g_resp_pos = 0;
    switch (cmd) {
        case 0x01: // Getstat
        case 0x0A: // Init
            cd_push_resp(0x02); // Motor on
            g_cd_irq = 3;
            break;
        case 0x02: // Setloc (MM, SS, FF in BCD)
            if (g_param_len >= 3) {
                uint32_t m = bcd2bin(g_param[0]), s = bcd2bin(g_param[1]), f = bcd2bin(g_param[2]);
                g_lba = (m * 60u + s) * 75u + f;
                if (g_lba >= 150u) g_lba -= 150u;
            }
            cd_push_resp(0x02);
            g_cd_irq = 3;
            break;
        case 0x06: // ReadN
        case 0x1B: // ReadS
            g_read_start_lba = g_lba;
            cd_push_resp(0x22); // Motor on + Reading
            cd_read_sector_to_buf();
            g_cd_irq = 1; // INT1 DataReady
            break;
        case 0x09: // Pause
            cd_push_resp(0x02);
            g_cd_irq = 3;
            break;
        case 0x19: // Test
            if (g_param_len >= 1 && g_param[0] == 0x20) {
                cd_push_resp(0x98); cd_push_resp(0x06); cd_push_resp(0x10); cd_push_resp(0xC3);
            } else {
                cd_push_resp(0x02);
            }
            g_cd_irq = 3;
            break;
        default:
            cd_push_resp(0x02);
            g_cd_irq = 3;
            break;
    }
    g_param_len = 0;
}

uint32_t psx_cdrom_read8(uint32_t phys) {
    uint32_t reg = phys & 3u;
    if (reg == 0) {
        uint8_t st = g_cd_index & 3u;
        if (g_param_len == 0) st |= (1u << 3);
        if (g_param_len < 16) st |= (1u << 4);
        if (g_resp_pos < g_resp_len) st |= (1u << 5);
        if (g_sec_pos < 2048) st |= (1u << 6);
        return st;
    }
    if (reg == 1) return (g_resp_pos < g_resp_len) ? g_resp[g_resp_pos++] : 0;
    if (reg == 2) {
        if (g_sec_pos >= 2048) cd_read_sector_to_buf();
        return g_sec_buf[g_sec_pos++];
    }
    if (reg == 3) return (g_cd_index & 1) ? (0xE0u | g_cd_irq) : 0xFFu;
    return 0;
}

void psx_cdrom_write8(uint32_t phys, uint8_t val) {
    uint32_t reg = phys & 3u;
    if (reg == 0) { g_cd_index = val & 3u; return; }
    if (reg == 1 && g_cd_index == 0) { cd_exec_cmd(val); return; }
    if (reg == 2 && g_cd_index == 0) { if (g_param_len < 16) g_param[g_param_len++] = val; return; }
    if (reg == 3 && g_cd_index == 1) { g_cd_irq &= ~(val & 0x1Fu); return; }
}

void psx_cdrom_dma3(PSXContext* ctx, uint32_t madr, uint32_t bcr) {
    uint32_t blk_size  = bcr & 0xFFFFu;
    uint32_t blk_count = (bcr >> 16) & 0xFFFFu;
    if (blk_count == 0) blk_count = 1;
    uint32_t total_bytes = blk_size * blk_count * 4u;
    uint32_t dst = madr & 0x1FFFFCu;
    for (uint32_t i = 0; i < total_bytes; i++) {
        if (g_sec_pos >= 2048) cd_read_sector_to_buf();
        if (dst + i < PSX_RAM_SIZE) ctx->ram[dst + i] = g_sec_buf[g_sec_pos];
        g_sec_pos++;
    }
    psx_on_cdrom_dma3(ctx, g_read_start_lba, dst, total_bytes);
}


uint8_t psx_cdrom_get_irq(void) { return g_cd_irq; }
