#pragma once
#include <cstdint>

struct PspPadState {
    uint32_t buttons = 0;
    uint8_t lx = 0x80;
    uint8_t ly = 0x80;
};

// PSP_CTRL bitmasks
constexpr uint32_t PSP_CTRL_SELECT   = 0x000001u;
constexpr uint32_t PSP_CTRL_START    = 0x000008u;
constexpr uint32_t PSP_CTRL_UP       = 0x000010u;
constexpr uint32_t PSP_CTRL_RIGHT    = 0x000020u;
constexpr uint32_t PSP_CTRL_DOWN     = 0x000040u;
constexpr uint32_t PSP_CTRL_LEFT     = 0x000080u;
constexpr uint32_t PSP_CTRL_LTRIGGER = 0x000100u;
constexpr uint32_t PSP_CTRL_RTRIGGER = 0x000200u;
constexpr uint32_t PSP_CTRL_TRIANGLE = 0x001000u;
constexpr uint32_t PSP_CTRL_CIRCLE   = 0x002000u;
constexpr uint32_t PSP_CTRL_CROSS    = 0x004000u;
constexpr uint32_t PSP_CTRL_SQUARE   = 0x008000u;
constexpr uint32_t PSP_CTRL_HOME     = 0x010000u;

class PspHostPlatform {
public:
    bool headless = true;
    uint32_t fb_addr = 0x04000000u;
    int fb_stride = 512;
    int fb_pixel_format = 3; // 0=565, 1=5551, 2=4444, 3=8888

    void init_window(const char* title, bool enable_gui);
    bool pump_messages();
    void present_vram(const uint8_t* vram, uint32_t vram_size);
    PspPadState poll_controller();
    void play_audio_pcm16(const int16_t* samples, int sample_count, int channels);
    void shutdown();
};
