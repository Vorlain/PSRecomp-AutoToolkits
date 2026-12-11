#include "psp_runtime.h"
#include "recompiled_game.h"
#include <cstring>

int main(int argc, char** argv) {
    PspRuntime rt;
    bool headless = false;
    for (int i = 1; i < argc; ++i) {
        if (std::strcmp(argv[i], "--ge-audit") == 0) {
            rt.gpu.audit_enabled = true;
        } else if (std::strcmp(argv[i], "--headless") == 0) {
            headless = true;
        }
    }
    rt.host.init_window("PSPRecomp Runtime", !headless);
    psp_register_game_symbols(rt);
    return rt.run(PSP_GAME_ENTRY, PSP_GAME_GP);
}