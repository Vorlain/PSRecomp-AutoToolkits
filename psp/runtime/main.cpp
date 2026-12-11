#include "psp_runtime.h"
#include <cstring>

void register_recompiled_game(PspRuntime& rt);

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
    register_recompiled_game(rt);
    return 0;
}