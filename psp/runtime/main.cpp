#include "psp_runtime.h"
#include "recompiled_game.h"
#include "psprecomp/ge.h"
#include <cstdio>
#include <cstring>
#ifdef PSP_USE_BPR
#include "bpr/bpr.h"
#include "bpr/platform.h"
#include "psprecomp/render.h"
#include <SDL3/SDL.h>
#include <atomic>
#include <cstdlib>
static std::atomic<bool> g_game_done{false};
static int game_done() { return g_game_done.load(); }
#endif

struct Game { PspRuntime* rt; int code; };

static int run_game(void* p) {
    Game* g = static_cast<Game*>(p);
#ifdef PSP_USE_BPR
    if (bpr_backend.init(480, 272) == 0) psp_render_use(&bpr_backend);   // else the software rasterizer draws
#endif
    psp_register_game_symbols(*g->rt);
    g->code = g->rt->run(PSP_GAME_ENTRY, PSP_GAME_GP);
#ifdef PSP_USE_BPR
    g_game_done = true;
#endif
    return 0;
}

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
    gfx_attach(rt);   // before BaiserPortableRenderer's window, whose thread reads the display
    Game game{&rt, 0};
#ifdef PSP_USE_BPR
    rt.host.headless = headless;   // psp_window.cpp still plays the sound
    const bool window = !headless && bpr_window_open("PSPRecomp Runtime", 0) == 0;
    if (!headless && !window) { std::fprintf(stderr, "no window: %s\n", SDL_GetError()); return 1; }
    {
        // The window keeps the main thread; the game gets a thread with a large stack, since
        // sceKernelStartThread runs guest threads on it, nested.
        SDL_PropertiesID props = SDL_CreateProperties();
        SDL_SetPointerProperty(props, SDL_PROP_THREAD_CREATE_ENTRY_FUNCTION_POINTER, (void*)run_game);
        SDL_SetStringProperty(props, SDL_PROP_THREAD_CREATE_NAME_STRING, "game");
        SDL_SetPointerProperty(props, SDL_PROP_THREAD_CREATE_USERDATA_POINTER, &game);
        SDL_SetNumberProperty(props, SDL_PROP_THREAD_CREATE_STACKSIZE_NUMBER, 64 << 20);
        SDL_Thread* thread = SDL_CreateThreadWithProperties(props);
        SDL_DestroyProperties(props);
        if (!thread) { std::fprintf(stderr, "game thread: %s\n", SDL_GetError()); return 1; }
        if (window) bpr_window_run(game_done);
        if (window && !g_game_done) {   // closed while the game runs
            gfx_quit();             // its next HLE call flushes the files and ends the process
            for (int i = 0; i < 200 && !g_game_done; ++i) SDL_Delay(10);
            if (!g_game_done) { std::fflush(nullptr); std::_Exit(0); }   // no HLE call in 2 s
        }
        SDL_WaitThread(thread, nullptr);
    }
#else
    rt.host.init_window("PSPRecomp Runtime", !headless);
    run_game(&game);
#endif
    if (ge_audit) if (FILE* f = std::fopen("ge_render_audit.txt", "w")) { psp_ge_dump_stats(f); std::fclose(f); }
    return game.code;
}
