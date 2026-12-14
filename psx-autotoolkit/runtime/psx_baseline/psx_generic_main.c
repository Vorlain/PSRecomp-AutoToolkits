#include "psx_cpu.h"
#include "recomp_config.h"
#include <stdio.h>
#include <string.h>

int main(int argc, char** argv) {
    const char* exe_path  = (argc > 1) ? argv[1] : "GameData/BOOT.EXE";
    char disc_buf[512] = "GameData/DISC.BIN";
    if (argc > 2) {
        snprintf(disc_buf, sizeof(disc_buf), "%s", argv[2]);
    } else {
        FILE* df = fopen("GameData/DISC_PATH.txt", "rb");
        if (df) {
            size_t n = fread(disc_buf, 1, sizeof(disc_buf) - 1, df);
            disc_buf[n] = '\0';
            while (n > 0 && (disc_buf[n-1] == '\r' || disc_buf[n-1] == '\n')) disc_buf[--n] = '\0';
            fclose(df);
        }
    }
    const char* disc_path = disc_buf;
    PSXContext ctx;
    psx_init(&ctx);
    psx_cdrom_open(disc_path);

    FILE* f = fopen(exe_path, "rb");
    if (!f) {
        fprintf(stderr, "[PSX_BOOT] Failed to open %s\n", exe_path);
        psx_destroy(&ctx);
        return 1;
    }
    fseek(f, 0x800, SEEK_SET);
    uint32_t ram_off = PSX_TEXT_ADDR & 0x1FFFFFFFu;
    size_t read_bytes = fread(ctx.ram + ram_off, 1, PSX_TEXT_SIZE, f);
    fclose(f);
    printf("[PSX_BOOT] Loaded %zu bytes at 0x%08X (entry=0x%08X)\n", read_bytes, PSX_TEXT_ADDR, PSX_ENTRY_PC);

    ctx.r[28] = PSX_INIT_GP;
    ctx.r[29] = PSX_INIT_SP;
    ctx.r[30] = PSX_INIT_SP;

    psx_register_lifted_functions(&ctx, 0);
    psx_call_indirect(&ctx, PSX_ENTRY_PC);

    printf("[PSX_BOOT] Execution returned cleanly.\n"); fflush(stdout);
    psx_destroy(&ctx);
    return 0;
}




