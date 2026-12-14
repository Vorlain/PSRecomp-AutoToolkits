#include "psp_window.h"
#include <vector>
#include <cstring>
#include <windows.h>
#include <mmsystem.h>

static HWND g_hwnd = nullptr;
static bool g_quit = false;
static std::vector<uint32_t> g_rgba_buf(480 * 272, 0xFF000000u);

static LRESULT CALLBACK PspWndProc(HWND hwnd, UINT msg, WPARAM wp, LPARAM lp) {
    if (msg == WM_CLOSE || msg == WM_DESTROY) { g_quit = true; PostQuitMessage(0); return 0; }
    return DefWindowProcA(hwnd, msg, wp, lp);
}

void PspHostPlatform::init_window(const char* title, bool enable_gui) {
    headless = !enable_gui;
    if (headless) return;
    WNDCLASSA wc{}; wc.lpfnWndProc = PspWndProc; wc.hInstance = GetModuleHandleA(nullptr);
    wc.lpszClassName = "PSPRecompWindowClass"; wc.hCursor = LoadCursorA(nullptr, IDC_ARROW);
    RegisterClassA(&wc);
    RECT rc{0, 0, 960, 544};
    AdjustWindowRect(&rc, WS_OVERLAPPEDWINDOW, FALSE);
    g_hwnd = CreateWindowA(wc.lpszClassName, title, WS_OVERLAPPEDWINDOW | WS_VISIBLE,
        CW_USEDEFAULT, CW_USEDEFAULT, rc.right - rc.left, rc.bottom - rc.top, nullptr, nullptr, wc.hInstance, nullptr);
}

bool PspHostPlatform::pump_messages() {
    if (headless || !g_hwnd) return !g_quit;
    MSG msg{};
    while (PeekMessageA(&msg, nullptr, 0, 0, PM_REMOVE)) { TranslateMessage(&msg); DispatchMessageA(&msg); }
    return !g_quit;
}

void PspHostPlatform::present_vram(const uint8_t* vram, uint32_t vram_size) {
    if (headless || !g_hwnd || !vram) return;
    uint32_t off = (fb_addr & 0x3FFFFFFFu) >= 0x04000000u ? ((fb_addr & 0x3FFFFFFFu) - 0x04000000u) : 0;
    for (int y = 0; y < 272; ++y) {
        for (int x = 0; x < 480; ++x) {
            uint32_t idx = (uint32_t)(y * fb_stride + x);
            uint32_t c = 0xFF000000u;
            if (fb_pixel_format == 3 && off + idx * 4 + 4 <= vram_size) {
                uint32_t p; std::memcpy(&p, vram + off + idx * 4, 4);
                c = 0xFF000000u | ((p & 0xFFu) << 16) | (p & 0xFF00u) | ((p >> 16) & 0xFFu);
            } else if (fb_pixel_format == 0 && off + idx * 2 + 2 <= vram_size) {
                uint16_t p; std::memcpy(&p, vram + off + idx * 2, 2);
                uint32_t r = ((p & 0x1Fu) * 255u) / 31u, g = (((p >> 5) & 0x3Fu) * 255u) / 63u, b = (((p >> 11) & 0x1Fu) * 255u) / 31u;
                c = 0xFF000000u | (r << 16) | (g << 8) | b;
            }
            g_rgba_buf[y * 480 + x] = c;
        }
    }
    HDC hdc = GetDC(g_hwnd);
    BITMAPINFO bmi{}; bmi.bmiHeader.biSize = sizeof(BITMAPINFOHEADER);
    bmi.bmiHeader.biWidth = 480; bmi.bmiHeader.biHeight = -272; bmi.bmiHeader.biPlanes = 1; bmi.bmiHeader.biBitCount = 32;
    RECT cr{}; GetClientRect(g_hwnd, &cr);
    StretchDIBits(hdc, 0, 0, cr.right, cr.bottom, 0, 0, 480, 272, g_rgba_buf.data(), &bmi, DIB_RGB_COLORS, SRCCOPY);
    ReleaseDC(g_hwnd, hdc);
}

struct XInputGamepad { uint16_t wButtons; uint8_t bLeftTrigger, bRightTrigger; int16_t sThumbLX, sThumbLY, sThumbRX, sThumbRY; };
struct XInputState { uint32_t dwPacketNumber; XInputGamepad Gamepad; };
using PfnXInputGetState = uint32_t (WINAPI*)(uint32_t, XInputState*);

PspPadState PspHostPlatform::poll_controller() {
    PspPadState out{};
    // 1. PlayStation DualShock 3 / DualShock 4 / DualSense / USB & Bluetooth HID Gamepad (joyGetPosEx)
    JOYINFOEX ji{}; ji.dwSize = sizeof(JOYINFOEX); ji.dwFlags = JOY_RETURNALL;
    if (joyGetPosEx(JOYSTICKID1, &ji) == JOYERR_NOERROR) {
        out.lx = (uint8_t)(ji.dwXpos >> 8);
        out.ly = (uint8_t)(ji.dwYpos >> 8);
        // DualShock 4 / DualSense standard Windows HID button bit layout:
        // Bit 0=Square, 1=Cross, 2=Circle, 3=Triangle, 4=L1, 5=R1, 8=Create/Share(Select), 9=Options(Start), 12=PS
        if (ji.dwButtons & (1u << 0)) out.buttons |= PSP_CTRL_SQUARE;
        if (ji.dwButtons & (1u << 1)) out.buttons |= PSP_CTRL_CROSS;
        if (ji.dwButtons & (1u << 2)) out.buttons |= PSP_CTRL_CIRCLE;
        if (ji.dwButtons & (1u << 3)) out.buttons |= PSP_CTRL_TRIANGLE;
        if (ji.dwButtons & (1u << 4)) out.buttons |= PSP_CTRL_LTRIGGER;
        if (ji.dwButtons & (1u << 5)) out.buttons |= PSP_CTRL_RTRIGGER;
        if (ji.dwButtons & (1u << 8)) out.buttons |= PSP_CTRL_SELECT;
        if (ji.dwButtons & (1u << 9)) out.buttons |= PSP_CTRL_START;
        if (ji.dwButtons & (1u << 12)) out.buttons |= PSP_CTRL_HOME;
        if (ji.dwPOV != JOY_POVCENTERED) {
            if (ji.dwPOV >= 31500 || ji.dwPOV <= 4500) out.buttons |= PSP_CTRL_UP;
            if (ji.dwPOV >= 4500 && ji.dwPOV <= 13500) out.buttons |= PSP_CTRL_RIGHT;
            if (ji.dwPOV >= 13500 && ji.dwPOV <= 22500) out.buttons |= PSP_CTRL_DOWN;
            if (ji.dwPOV >= 22500 && ji.dwPOV <= 31500) out.buttons |= PSP_CTRL_LEFT;
        }
    }
    // 2. XInput Gamepad (Xbox / DS4Windows / Steam Input)
    static PfnXInputGetState pXInput = []() -> PfnXInputGetState {
        HMODULE m = LoadLibraryA("xinput1_4.dll");
        if (!m) m = LoadLibraryA("xinput9_1_0.dll");
        return m ? reinterpret_cast<PfnXInputGetState>(GetProcAddress(m, "XInputGetState")) : nullptr;
    }();
    XInputState xs{};
    if (pXInput && pXInput(0, &xs) == 0) {
        uint16_t b = xs.Gamepad.wButtons;
        if (b & 0x0001) out.buttons |= PSP_CTRL_UP;
        if (b & 0x0002) out.buttons |= PSP_CTRL_DOWN;
        if (b & 0x0004) out.buttons |= PSP_CTRL_LEFT;
        if (b & 0x0008) out.buttons |= PSP_CTRL_RIGHT;
        if (b & 0x0010) out.buttons |= PSP_CTRL_START;
        if (b & 0x0020) out.buttons |= PSP_CTRL_SELECT;
        if (b & 0x0100) out.buttons |= PSP_CTRL_LTRIGGER;
        if (b & 0x0200) out.buttons |= PSP_CTRL_RTRIGGER;
        if (b & 0x1000) out.buttons |= PSP_CTRL_CROSS;
        if (b & 0x2000) out.buttons |= PSP_CTRL_CIRCLE;
        if (b & 0x4000) out.buttons |= PSP_CTRL_SQUARE;
        if (b & 0x8000) out.buttons |= PSP_CTRL_TRIANGLE;
        out.lx = (uint8_t)((xs.Gamepad.sThumbLX + 32768) >> 8);
        out.ly = (uint8_t)((32767 - xs.Gamepad.sThumbLY) >> 8);
    }
    // 3. Keyboard Fallback (Arrows/WASD + Z=Cross, X=Circle, A=Square, S=Triangle, Q=L, E=R, Enter=Start, Backspace=Select)
    if (GetAsyncKeyState(VK_UP) & 0x8000) out.buttons |= PSP_CTRL_UP;
    if (GetAsyncKeyState(VK_DOWN) & 0x8000) out.buttons |= PSP_CTRL_DOWN;
    if (GetAsyncKeyState(VK_LEFT) & 0x8000) out.buttons |= PSP_CTRL_LEFT;
    if (GetAsyncKeyState(VK_RIGHT) & 0x8000) out.buttons |= PSP_CTRL_RIGHT;
    if (GetAsyncKeyState('Z') & 0x8000) out.buttons |= PSP_CTRL_CROSS;
    if (GetAsyncKeyState('X') & 0x8000) out.buttons |= PSP_CTRL_CIRCLE;
    if (GetAsyncKeyState('A') & 0x8000) out.buttons |= PSP_CTRL_SQUARE;
    if (GetAsyncKeyState('S') & 0x8000) out.buttons |= PSP_CTRL_TRIANGLE;
    if (GetAsyncKeyState('Q') & 0x8000) out.buttons |= PSP_CTRL_LTRIGGER;
    if (GetAsyncKeyState('E') & 0x8000) out.buttons |= PSP_CTRL_RTRIGGER;
    if (GetAsyncKeyState(VK_RETURN) & 0x8000) out.buttons |= PSP_CTRL_START;
    if (GetAsyncKeyState(VK_BACK) & 0x8000) out.buttons |= PSP_CTRL_SELECT;
    return out;
}

static HWAVEOUT g_hwo = nullptr;
void PspHostPlatform::play_audio_pcm16(const int16_t* samples, int sample_count, int channels) {
    if (headless || !samples || sample_count <= 0) return;
    if (!g_hwo) {
        WAVEFORMATEX wf{}; wf.wFormatTag = WAVE_FORMAT_PCM; wf.nChannels = (WORD)channels;
        wf.nSamplesPerSec = 44100; wf.wBitsPerSample = 16;
        wf.nBlockAlign = (WORD)(channels * 2); wf.nAvgBytesPerSec = 44100 * wf.nBlockAlign;
        waveOutOpen(&g_hwo, WAVE_MAPPER, &wf, 0, 0, CALLBACK_NULL);
    }
    if (g_hwo) {
        WAVEHDR hdr{}; hdr.lpData = (LPSTR)samples; hdr.dwBufferLength = (DWORD)(sample_count * channels * 2);
        waveOutPrepareHeader(g_hwo, &hdr, sizeof(WAVEHDR));
        waveOutWrite(g_hwo, &hdr, sizeof(WAVEHDR));
    }
}

void PspHostPlatform::shutdown() {
    if (g_hwo) { waveOutClose(g_hwo); g_hwo = nullptr; }
    if (g_hwnd) { DestroyWindow(g_hwnd); g_hwnd = nullptr; }
}
