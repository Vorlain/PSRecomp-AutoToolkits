#include "psp_runtime.h"
#include "recompiled_game.h"
#include "psprecomp/ge.h"
#include <cstdio>
#include <cstring>

int main(int argc, char** argv) {
    PspRuntime rt;
    bool headless = false, ge_audit = false;
    for (int i = 1; i < argc; ++i) {
        if (std::strcmp(argv[i], "--ge-audit") == 0) {
            ge_audit = true;
        } else if (std::strcmp(argv[i], "--headless") == 0) {
            headless = true;
        }
    }
    rt.host.init_window("PSPRecomp Runtime", !headless);
    psp_register_game_symbols(rt);
    gfx_attach(rt);
    int rc = rt.run(PSP_GAME_ENTRY, PSP_GAME_GP);
    if (ge_audit) if (FILE* f = std::fopen("ge_render_audit.txt", "w")) { psp_ge_dump_stats(f); std::fclose(f); }
    return rc;
}