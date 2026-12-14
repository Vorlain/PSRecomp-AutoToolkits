#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include "psx_cpu.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define VRAM_W 1024
#define VRAM_H 512

static uint16_t g_vram[VRAM_W * VRAM_H];
static uint32_t g_rgb32[VRAM_W * VRAM_H];

// GP0 / GP1 State
static uint32_t g_cmd_buf[16];
static int      g_cmd_len = 0;
static int      g_cmd_expected = 0;
static int      g_vram_xfer_mode = 0; // 1 = CPU->VRAM (0xA0)
static int      g_vx = 0, g_vy = 0, g_vw = 0, g_vh = 0, g_vcur_x = 0, g_vcur_y = 0;

static int      g_draw_x1 = 0, g_draw_y1 = 0, g_draw_x2 = 639, g_draw_y2 = 479;
static int      g_off_x = 0, g_off_y = 0;
static int      g_disp_x = 0, g_disp_y = 0, g_disp_w = 320, g_disp_h = 240;

static HWND     g_hwnd = NULL;
static int      g_win_init = 0;

static inline uint16_t rgb24_to_bgr555(uint32_t c) {
    uint16_t r = (uint16_t)((c >> 3) & 0x1F);
    uint16_t g = (uint16_t)((c >> 11) & 0x1F);
    uint16_t b = (uint16_t)((c >> 19) & 0x1F);
    return (uint16_t)((b << 10) | (g << 5) | r);
}

static inline void vram_pset(int x, int y, uint16_t col) {
    if (x >= g_draw_x1 && x <= g_draw_x2 && y >= g_draw_y1 && y <= g_draw_y2 &&
        x >= 0 && x < VRAM_W && y >= 0 && y < VRAM_H) {
        g_vram[y * VRAM_W + x] = col;
    }
}

static void draw_rect_vram(int x, int y, int w, int h, uint16_t col, int clip) {
    for (int j = 0; j < h; j++) {
        int py = y + j;
        if (py < 0 || py >= VRAM_H) continue;
        for (int i = 0; i < w; i++) {
            int px = x + i;
            if (px < 0 || px >= VRAM_W) continue;
            if (clip) vram_pset(px, py, col);
            else g_vram[py * VRAM_W + px] = col;
        }
    }
}

static void draw_tri_flat(int x0, int y0, int x1, int y1, int x2, int y2, uint16_t col) {
    int minX = x0 < x1 ? (x0 < x2 ? x0 : x2) : (x1 < x2 ? x1 : x2);
    int maxX = x0 > x1 ? (x0 > x2 ? x0 : x2) : (x1 > x2 ? x1 : x2);
    int minY = y0 < y1 ? (y0 < y2 ? y0 : y2) : (y1 < y2 ? y1 : y2);
    int maxY = y0 > y1 ? (y0 > y2 ? y0 : y2) : (y1 > y2 ? y1 : y2);
    if (minX < g_draw_x1) minX = g_draw_x1;
    if (maxX > g_draw_x2) maxX = g_draw_x2;
    if (minY < g_draw_y1) minY = g_draw_y1;
    if (maxY > g_draw_y2) maxY = g_draw_y2;

    int area = (x1 - x0) * (y2 - y0) - (y1 - y0) * (x2 - x0);
    if (area == 0) return;

    for (int y = minY; y <= maxY; y++) {
        for (int x = minX; x <= maxX; x++) {
            int w0 = (x1 - x0) * (y - y0) - (y1 - y0) * (x - x0);
            int w1 = (x2 - x1) * (y - y1) - (y2 - y1) * (x - x1);
            int w2 = (x0 - x2) * (y - y2) - (y0 - y2) * (x - x2);
            if ((area > 0 && w0 >= 0 && w1 >= 0 && w2 >= 0) ||
                (area < 0 && w0 <= 0 && w1 <= 0 && w2 <= 0)) {
                vram_pset(x, y, col);
            }
        }
    }
}

static int gp0_packet_words(uint8_t op) {
    if (op == 0x00 || op == 0x01 || op == 0x03 || (op >= 0xE1 && op <= 0xE6)) return 1;
    if (op == 0x02) return 3;
    if (op == 0x20 || op == 0x22) return 4;
    if (op == 0x24 || op == 0x26) return 7;
    if (op == 0x28 || op == 0x2A) return 5;
    if (op == 0x2C || op == 0x2E) return 9;
    if (op == 0x30 || op == 0x32) return 6;
    if (op == 0x34 || op == 0x36) return 9;
    if (op == 0x38 || op == 0x3A) return 8;
    if (op == 0x3C || op == 0x3E) return 12;
    if (op == 0x60 || op == 0x62) return 3;
    if (op == 0x64 || op == 0x66) return 4;
    if (op == 0x68 || op == 0x6A || op == 0x70 || op == 0x72 || op == 0x78 || op == 0x7A) return 2;
    if (op == 0x6C || op == 0x6E || op == 0x74 || op == 0x76 || op == 0x7C || op == 0x7E) return 3;
    if (op == 0xA0 || op == 0xC0) return 3;
    if (op == 0x80) return 4;
    return 1;
}

static void gp0_exec_packet(void) {
    uint8_t op = (uint8_t)(g_cmd_buf[0] >> 24);
    uint16_t col = rgb24_to_bgr555(g_cmd_buf[0]);

    if (op == 0x02) {
        int x = (g_cmd_buf[1] & 0x3F0), y = ((g_cmd_buf[1] >> 16) & 0x1FF);
        int w = ((g_cmd_buf[2] & 0x3FF) + 0xF) & ~0xF, h = ((g_cmd_buf[2] >> 16) & 0x1FF);
        draw_rect_vram(x, y, w, h, col, 0);
    } else if (op >= 0x20 && op <= 0x3F) {
        int is_quad = (op & 0x08) != 0, is_gouraud = (op & 0x10) != 0, is_tex = (op & 0x04) != 0;
        int step = 1 + (is_tex ? 1 : 0) + (is_gouraud ? 1 : 0);
        int idx0 = 1, idx1 = 1 + step, idx2 = 1 + step * 2, idx3 = 1 + step * 3;
        int x0 = (int16_t)(g_cmd_buf[idx0] & 0xFFFF) + g_off_x, y0 = (int16_t)(g_cmd_buf[idx0] >> 16) + g_off_y;
        int x1 = (int16_t)(g_cmd_buf[idx1] & 0xFFFF) + g_off_x, y1 = (int16_t)(g_cmd_buf[idx1] >> 16) + g_off_y;
        int x2 = (int16_t)(g_cmd_buf[idx2] & 0xFFFF) + g_off_x, y2 = (int16_t)(g_cmd_buf[idx2] >> 16) + g_off_y;
        draw_tri_flat(x0, y0, x1, y1, x2, y2, col);
        if (is_quad && idx3 < g_cmd_len) {
            int x3 = (int16_t)(g_cmd_buf[idx3] & 0xFFFF) + g_off_x, y3 = (int16_t)(g_cmd_buf[idx3] >> 16) + g_off_y;
            draw_tri_flat(x1, y1, x2, y2, x3, y3, col);
        }
    } else if (op >= 0x60 && op <= 0x7F) {
        int x = (int16_t)(g_cmd_buf[1] & 0xFFFF) + g_off_x, y = (int16_t)(g_cmd_buf[1] >> 16) + g_off_y;
        int size_mode = (op >> 3) & 3, w = 1, h = 1;
        if (size_mode == 0) {
            int sz_idx = (op & 0x04) ? 3 : 2;
            w = g_cmd_buf[sz_idx] & 0x3FF; h = (g_cmd_buf[sz_idx] >> 16) & 0x1FF;
        } else if (size_mode == 2) { w = 8; h = 8; }
        else if (size_mode == 3) { w = 16; h = 16; }
        draw_rect_vram(x, y, w, h, col, 1);
    } else if (op == 0xA0) {
        g_vx = g_cmd_buf[1] & 0x3FF; g_vy = (g_cmd_buf[1] >> 16) & 0x1FF;
        g_vw = ((g_cmd_buf[2] - 1) & 0x3FF) + 1; g_vh = (((g_cmd_buf[2] >> 16) - 1) & 0x1FF) + 1;
        g_vcur_x = 0; g_vcur_y = 0; g_vram_xfer_mode = 1;
    } else if (op == 0xE3) { g_draw_x1 = g_cmd_buf[0] & 0x3FF; g_draw_y1 = (g_cmd_buf[0] >> 10) & 0x1FF; }
    else if (op == 0xE4) { g_draw_x2 = g_cmd_buf[0] & 0x3FF; g_draw_y2 = (g_cmd_buf[0] >> 10) & 0x1FF; }
    else if (op == 0xE5) {
        int ox = g_cmd_buf[0] & 0x7FF; if (ox & 0x400) ox -= 0x800;
        int oy = (g_cmd_buf[0] >> 11) & 0x7FF; if (oy & 0x400) oy -= 0x800;
        g_off_x = ox; g_off_y = oy;
    }
}

void psx_gpu_write_gp0(PSXContext* ctx, uint32_t val) {
    (void)ctx;
    if (g_vram_xfer_mode == 1) {
        uint16_t p[2] = { (uint16_t)(val & 0xFFFF), (uint16_t)(val >> 16) };
        for (int i = 0; i < 2; i++) {
            int px = (g_vx + g_vcur_x) & 0x3FF, py = (g_vy + g_vcur_y) & 0x1FF;
            g_vram[py * VRAM_W + px] = p[i];
            if (++g_vcur_x >= g_vw) { g_vcur_x = 0; if (++g_vcur_y >= g_vh) { g_vram_xfer_mode = 0; break; } }
        }
        return;
    }
    if (g_cmd_len == 0) g_cmd_expected = gp0_packet_words((uint8_t)(val >> 24));
    g_cmd_buf[g_cmd_len++] = val;
    if (g_cmd_len >= g_cmd_expected) { gp0_exec_packet(); g_cmd_len = 0; }
}

void psx_gpu_write_gp1(PSXContext* ctx, uint32_t val) {
    uint8_t cmd = (uint8_t)(val >> 24);
    if (cmd == 0x00) { ctx->gpu_stat = 0x1C000000u; g_cmd_len = 0; g_vram_xfer_mode = 0; }
    else if (cmd == 0x05) { g_disp_x = val & 0x3FF; g_disp_y = (val >> 10) & 0x1FF; }
    else if (cmd == 0x08) {
        int hres = val & 3;
        g_disp_w = (hres == 0) ? 256 : ((hres == 1) ? 320 : ((hres == 2) ? 512 : 640));
        g_disp_h = (val & 0x04) ? 480 : 240;
    }
}

uint32_t psx_gpu_read_gp0(PSXContext* ctx) { (void)ctx; return 0; }

void psx_gpu_dma2(PSXContext* ctx, uint32_t madr, uint32_t bcr, uint32_t chcr) {
    uint32_t sync = (chcr >> 9) & 3u;
    uint32_t addr = madr & 0x1FFFFCu;
    if (sync == 2) {
        int guard = 0;
        while (addr != 0x00FFFFFFu && addr < PSX_RAM_SIZE && guard++ < 65536) {
            uint32_t hdr = psx_read32(ctx, addr);
            uint32_t words = hdr >> 24;
            for (uint32_t i = 1; i <= words; i++) {
                psx_gpu_write_gp0(ctx, psx_read32(ctx, addr + i * 4u));
            }
            addr = hdr & 0x00FFFFFFu;
        }
    } else {
        uint32_t bs = bcr & 0xFFFFu, bc = (bcr >> 16) & 0xFFFFu;
        if (bc == 0) bc = 1;
        uint32_t total = bs * bc;
        for (uint32_t i = 0; i < total; i++) {
            psx_gpu_write_gp0(ctx, psx_read32(ctx, addr + i * 4u));
        }
    }
}

static LRESULT CALLBACK psx_wnd_proc(HWND hwnd, UINT msg, WPARAM wp, LPARAM lp) {
    if (msg == WM_DESTROY || msg == WM_CLOSE) { PostQuitMessage(0); return 0; }
    return DefWindowProcA(hwnd, msg, wp, lp);
}

void psx_gpu_present(PSXContext* ctx) {
    if (!g_win_init) {
        g_win_init = 1;
        WNDCLASSA wc = {0};
        wc.lpfnWndProc = psx_wnd_proc;
        wc.hInstance = GetModuleHandleA(NULL);
        wc.lpszClassName = "PSXRecompWin";
        RegisterClassA(&wc);
        g_hwnd = CreateWindowExA(0, "PSXRecompWin", "PSXRecomp Virtual Display",
            WS_OVERLAPPEDWINDOW | WS_VISIBLE, CW_USEDEFAULT, CW_USEDEFAULT, 656, 518,
            NULL, NULL, wc.hInstance, NULL);
    }
    MSG msg;
    while (PeekMessageA(&msg, NULL, 0, 0, PM_REMOVE)) {
        if (msg.message == WM_QUIT) ctx->running = 0;
        TranslateMessage(&msg);
        DispatchMessageA(&msg);
    }
    if (!g_hwnd) return;

    int w = g_disp_w > 0 ? g_disp_w : 320, h = g_disp_h > 0 ? g_disp_h : 240;
    for (int y = 0; y < h; y++) {
        int vy = (g_disp_y + y) & 0x1FF;
        for (int x = 0; x < w; x++) {
            int vx = (g_disp_x + x) & 0x3FF;
            uint16_t c = g_vram[vy * VRAM_W + vx];
            uint32_t r = ((c & 0x1F) * 255) / 31;
            uint32_t g = (((c >> 5) & 0x1F) * 255) / 31;
            uint32_t b = (((c >> 10) & 0x1F) * 255) / 31;
            g_rgb32[y * w + x] = (r << 16) | (g << 8) | b;
        }
    }

    HDC hdc = GetDC(g_hwnd);
    BITMAPINFO bmi = {0};
    bmi.bmiHeader.biSize = sizeof(BITMAPINFOHEADER);
    bmi.bmiHeader.biWidth = w;
    bmi.bmiHeader.biHeight = -h;
    bmi.bmiHeader.biPlanes = 1;
    bmi.bmiHeader.biBitCount = 32;
    bmi.bmiHeader.biCompression = BI_RGB;
    StretchDIBits(hdc, 0, 0, 640, 480, 0, 0, w, h, g_rgb32, &bmi, DIB_RGB_COLORS, SRCCOPY);
    ReleaseDC(g_hwnd, hdc);
}
