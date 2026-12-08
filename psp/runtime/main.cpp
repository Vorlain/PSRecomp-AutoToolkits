#include "psp_runtime.h"
#include "recompiled_game.h"
#include <cstdio>
#include <cstring>
#include <filesystem>

int main(int argc, char** argv) {
    bool headless = false;
    std::string data_dir = "GameData";
    for (int i = 1; i < argc; ++i) {
        if (std::strcmp(argv[i], "--headless") == 0) headless = true;
        else data_dir = argv[i];
    }
    PspRuntime rt;
    rt.asset_dir = std::filesystem::path(argv[0]).parent_path().string();
    if (rt.asset_dir.empty()) rt.asset_dir = ".";
    rt.game_data_dir = data_dir;
    rt.host.init_window("PSPRecomp-AutoToolkit Runtime", !headless);
    psp_register_game_symbols(rt);
    int code = rt.run(PSP_GAME_ENTRY, PSP_GAME_GP);
    std::printf("[PSPRecomp] Exited cleanly with code %d\n", code);
    return code;
}
