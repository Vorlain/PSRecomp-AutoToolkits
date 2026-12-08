#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <gl/gl.h>
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>
#include "ps2_ee.h"

#pragma comment(lib, "opengl32.lib")

/* Native PS2 Graphics Synthesizer (GS) State & 4MB VRAM */
static uint8_t  g_gs_vram[4 * 1024 * 1024];
static uint32_t g_gs_csr = 0x0000000A; /* VSINT + FINISH ready */
static uint32_t g_gs_imr = 0x0000FF00;

/* Current GS drawing registers */
static uint64_t g_prim     = 0;
static uint32_t g_rgba     = 0x80808080u;
static float    g_st_s     = 0.0f, g_st_t = 0.0f, g_st_q = 1.0f;
static uint16_t g_uv_u     = 0, g_uv_v = 0;
static uint64_t g_tex0     = 0;
static uint64_t g_bitblt   = 0;
static uint64_t g_trxpos   = 0;
static uint64_t g_trxreg   = 0;
static uint32_t g_trxdir   = 0;
static uint32_t g_trx_x    = 0, g_trx_y = 0;
static int32_t  g_of_x     = 2048 * 16, g_of_y = 2048 * 16;

typedef struct {
    float x, y, z, u, v;
    uint8_t r, g, b, a;
    int has_tex;
} gs_vtx_t;

static gs_vtx_t g_vtx_q[4];
static int      g_vtx_cnt = 0;
static GLuint   g_gl_tex  = 0;
static uint32_t g_tex_rgba[1024 * 1024];
static uint32_t g_gif_packets = 0;

static HWND  g_hwnd = NULL;
static HDC   g_hdc  = NULL;
static HGLRC g_hrc  = NULL;
static int   g_win_w = 1280, g_win_h = 720, g_fullscreen = 0;

uint32_t ps2_gs_read_priv(uint32_t addr) {
    if ((addr & 0xFFFFu) == 0x1000u) {
        g_gs_csr |= 0x0000000Au; /* VSINT + FINISH */
        return g_gs_csr;
    }
    if ((addr & 0xFFFFu) == 0x1010u) return g_gs_imr;
    return 0;
}

void ps2_gs_write_priv(uint32_t addr, uint32_t val) {
    if ((addr & 0xFFFFu) == 0x1000u) {
        g_gs_csr &= ~(val & 0x0000001Fu);
    } else if ((addr & 0xFFFFu) == 0x1010u) {
        g_gs_imr = val;
    }
}

static void vram_write_pixel32(uint32_t dbp_blocks, uint32_t dbw_pages, uint32_t x, uint32_t y, uint32_t col) {
    uint32_t stride = dbw_pages ? (dbw_pages * 64u) : 64u;
    uint32_t off = dbp_blocks * 256u + (y * stride + x) * 4u;
    if (off + 4u <= sizeof(g_gs_vram)) memcpy(g_gs_vram + off, &col, 4);
}

static void gs_upload_image_data(const uint8_t *src, uint32_t bytes) {
    uint32_t dbp = (uint32_t)((g_bitblt >> 32) & 0x3FFFu);
    uint32_t dbw = (uint32_t)((g_bitblt >> 48) & 0x3Fu);
    uint32_t dpsm = (uint32_t)((g_bitblt >> 56) & 0x3Fu);
    uint32_t dsax = (uint32_t)((g_trxpos >> 32) & 0x7FFu);
    uint32_t dsay = (uint32_t)((g_trxpos >> 48) & 0x7FFu);
    uint32_t rrw  = (uint32_t)(g_trxreg & 0xFFFu);
    uint32_t rrh  = (uint32_t)((g_trxreg >> 32) & 0xFFFu);
    if (!rrw) rrw = 64;
    if (!rrh) rrh = 64;

    if (dpsm == 0x00 || dpsm == 0x01) { /* PSMCT32 / PSMCT24 */
        const uint32_t *p32 = (const uint32_t *)src;
        uint32_t n = bytes / 4u;
        for (uint32_t i = 0; i < n; i++) {
            vram_write_pixel32(dbp, dbw, dsax + g_trx_x, dsay + g_trx_y, p32[i]);
            if (++g_trx_x >= rrw) { g_trx_x = 0; if (++g_trx_y >= rrh) g_trx_y = 0; }
        }
    } else {
        uint32_t off = dbp * 256u + (dsay * (dbw ? dbw * 64u : 64u) + dsax);
        if (off + bytes <= sizeof(g_gs_vram)) memcpy(g_gs_vram + off, src, bytes);
    }
}

static void gs_bind_current_texture(void) {
    uint32_t tbp0 = (uint32_t)(g_tex0 & 0x3FFFu);
    uint32_t tbw  = (uint32_t)((g_tex0 >> 14) & 0x3Fu);
    uint32_t psm  = (uint32_t)((g_tex0 >> 20) & 0x3Fu);
    uint32_t tw   = 1u << ((g_tex0 >> 26) & 0xFu);
    uint32_t th   = 1u << ((g_tex0 >> 30) & 0xFu);
    uint32_t cbp  = (uint32_t)((g_tex0 >> 37) & 0x3FFFu);
    if (tw > 1024) tw = 1024;
    if (th > 1024) th = 1024;
    if (!tw) tw = 64;
    if (!th) th = 64;
    uint32_t stride = tbw ? (tbw * 64u) : tw;

    if (psm == 0x00 || psm == 0x01) {
        for (uint32_t y = 0; y < th; y++) {
            for (uint32_t x = 0; x < tw; x++) {
                uint32_t off = tbp0 * 256u + (y * stride + x) * 4u;
                uint32_t c = (off + 4u <= sizeof(g_gs_vram)) ? *(uint32_t *)(g_gs_vram + off) : 0xFFFFFFFFu;
                if (psm == 0x01) c |= 0xFF000000u;
                g_tex_rgba[y * tw + x] = c;
            }
        }
    } else if (psm == 0x13) { /* PSMT8 */
        const uint32_t *clut = (const uint32_t *)(g_gs_vram + (cbp * 256u));
        for (uint32_t y = 0; y < th; y++) {
            for (uint32_t x = 0; x < tw; x++) {
                uint32_t off = tbp0 * 256u + y * stride + x;
                uint8_t idx = (off < sizeof(g_gs_vram)) ? g_gs_vram[off] : 0;
                g_tex_rgba[y * tw + x] = (cbp * 256u + idx * 4u < sizeof(g_gs_vram)) ? clut[idx] : 0xFFFFFFFFu;
            }
        }
    } else if (psm == 0x14) { /* PSMT4 */
        const uint32_t *clut = (const uint32_t *)(g_gs_vram + (cbp * 256u));
        for (uint32_t y = 0; y < th; y++) {
            for (uint32_t x = 0; x < tw; x++) {
                uint32_t off = tbp0 * 256u + (y * stride + x) / 2u;
                uint8_t b = (off < sizeof(g_gs_vram)) ? g_gs_vram[off] : 0;
                uint8_t idx = (x & 1u) ? (b >> 4) : (b & 0xFu);
                g_tex_rgba[y * tw + x] = (cbp * 256u + idx * 4u < sizeof(g_gs_vram)) ? clut[idx] : 0xFFFFFFFFu;
            }
        }
    } else {
        memset(g_tex_rgba, 0xFF, tw * th * 4u);
    }

    if (!g_gl_tex) glGenTextures(1, &g_gl_tex);
    glBindTexture(GL_TEXTURE_2D, g_gl_tex);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR);
    glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA, (GLsizei)tw, (GLsizei)th, 0, GL_RGBA, GL_UNSIGNED_BYTE, g_tex_rgba);
}

static void gs_emit_vertex(uint64_t xyz, int kick) {
    int32_t x16 = (int32_t)(uint16_t)(xyz & 0xFFFFu);
    int32_t y16 = (int32_t)(uint16_t)((xyz >> 16) & 0xFFFFu);
    float sx = (float)(x16 - g_of_x) / 16.0f;
    float sy = (float)(y16 - g_of_y) / 16.0f;

    uint32_t tw = 1u << ((g_tex0 >> 26) & 0xFu);
    uint32_t th = 1u << ((g_tex0 >> 30) & 0xFu);
    int fst = (int)((g_prim >> 8) & 1u);
    int tme = (int)((g_prim >> 4) & 1u);

    gs_vtx_t v;
    v.x = sx; v.y = sy; v.z = 0.0f;
    v.r = (uint8_t)(g_rgba & 0xFFu);
    v.g = (uint8_t)((g_rgba >> 8) & 0xFFu);
    v.b = (uint8_t)((g_rgba >> 16) & 0xFFu);
    uint8_t a = (uint8_t)((g_rgba >> 24) & 0xFFu);
    v.a = (a >= 0x80) ? 255 : (uint8_t)(a * 2);
    v.has_tex = tme;
    if (fst) {
        v.u = (float)g_uv_u / (16.0f * (float)(tw ? tw : 1));
        v.v = (float)g_uv_v / (16.0f * (float)(th ? th : 1));
    } else {
        float q = (g_st_q != 0.0f) ? g_st_q : 1.0f;
        v.u = g_st_s / q;
        v.v = g_st_t / q;
    }

    if (g_vtx_cnt < 4) g_vtx_q[g_vtx_cnt++] = v;
    if (!kick || !g_hrc) return;

    uint32_t ptype = (uint32_t)(g_prim & 7u);
    if (ptype == 6 && g_vtx_cnt >= 2) {
        if (tme) { glEnable(GL_TEXTURE_2D); gs_bind_current_texture(); }
        else glDisable(GL_TEXTURE_2D);
        gs_vtx_t v0 = g_vtx_q[0], v1 = g_vtx_q[1];
        glBegin(GL_QUADS);
        glColor4ub(v1.r, v1.g, v1.b, v1.a);
        glTexCoord2f(v0.u, v0.v); glVertex2f(v0.x, v0.y);
        glTexCoord2f(v1.u, v0.v); glVertex2f(v1.x, v0.y);
        glTexCoord2f(v1.u, v1.v); glVertex2f(v1.x, v1.y);
        glTexCoord2f(v0.u, v1.v); glVertex2f(v0.x, v1.y);
        glEnd();
        g_vtx_cnt = 0;
    } else if ((ptype == 3 || ptype == 4 || ptype == 5) && g_vtx_cnt >= 3) {
        if (tme) { glEnable(GL_TEXTURE_2D); gs_bind_current_texture(); }
        else glDisable(GL_TEXTURE_2D);
        glBegin(GL_TRIANGLES);
        for (int i = 0; i < 3; i++) {
            glColor4ub(g_vtx_q[i].r, g_vtx_q[i].g, g_vtx_q[i].b, g_vtx_q[i].a);
            glTexCoord2f(g_vtx_q[i].u, g_vtx_q[i].v);
            glVertex2f(g_vtx_q[i].x, g_vtx_q[i].y);
        }
        glEnd();
        if (ptype == 4) { g_vtx_q[0] = g_vtx_q[1]; g_vtx_q[1] = g_vtx_q[2]; g_vtx_cnt = 2; }
        else if (ptype == 5) { g_vtx_q[1] = g_vtx_q[2]; g_vtx_cnt = 2; }
        else g_vtx_cnt = 0;
    }
}

static void gs_write_reg(uint8_t reg, uint64_t val) {
    switch (reg) {
        case 0x00: g_prim = val; g_vtx_cnt = 0; break;
        case 0x01: g_rgba = (uint32_t)val; break;
        case 0x02: { uint32_t si = (uint32_t)val, ti = (uint32_t)(val >> 32); memcpy(&g_st_s, &si, 4); memcpy(&g_st_t, &ti, 4); break; }
        case 0x03: g_uv_u = (uint16_t)(val & 0x3FFFu); g_uv_v = (uint16_t)((val >> 16) & 0x3FFFu); break;
        case 0x04: case 0x05: gs_emit_vertex(val, reg == 0x05); break;
        case 0x06: case 0x07: g_tex0 = val; break;
        case 0x18: case 0x19: g_of_x = (int32_t)(val & 0xFFFFu); g_of_y = (int32_t)((val >> 32) & 0xFFFFu); break;
        case 0x50: g_bitblt = val; break;
        case 0x51: g_trxpos = val; break;
        case 0x52: g_trxreg = val; break;
        case 0x53: g_trxdir = (uint32_t)(val & 3u); g_trx_x = 0; g_trx_y = 0; break;
        case 0x54: gs_upload_image_data((const uint8_t *)&val, 8); break;
        default: break;
    }
}

void ps2_gif_parse_packet(const uint8_t *data, uint32_t qwc) {
    if (!data || !qwc) return;
    if (++g_gif_packets <= 5 || (g_gif_packets % 500u) == 0) {
        fprintf(stderr, "[gs] GIF packet #%u (qwc=%u)\n", g_gif_packets, qwc);
    }
    uint32_t off = 0, total = qwc * 16u;
    while (off + 16u <= total) {
        uint64_t lo = *(const uint64_t *)(data + off);
        uint64_t hi = *(const uint64_t *)(data + off + 8);
        off += 16u;
        uint32_t nloop = (uint32_t)(lo & 0x7FFFu);
        int eop = (int)((lo >> 15) & 1u);
        int pre = (int)((lo >> 46) & 1u);
        uint32_t flg = (uint32_t)((lo >> 58) & 3u);
        uint32_t nreg = (uint32_t)((lo >> 60) & 0xFu);
        if (nreg == 0) nreg = 16;
        if (pre) { g_prim = (lo >> 47) & 0x7FFu; g_vtx_cnt = 0; }

        if (flg == 0) {
            for (uint32_t l = 0; l < nloop && off + 16u <= total; l++) {
                for (uint32_t r = 0; r < nreg && off + 16u <= total; r++) {
                    uint8_t reg = (uint8_t)((hi >> (r * 4u)) & 0xFu);
                    uint64_t qlo = *(const uint64_t *)(data + off);
                    uint64_t qhi = *(const uint64_t *)(data + off + 8);
                    off += 16u;
                    if (reg == 0x01) g_rgba = (uint32_t)((qlo & 0xFFu) | (((qlo >> 32) & 0xFFu) << 8) | ((qhi & 0xFFu) << 16) | (((qhi >> 32) & 0xFFu) << 24));
                    else if (reg == 0x02) { uint32_t si = (uint32_t)qlo, ti = (uint32_t)(qlo >> 32), qi = (uint32_t)qhi; memcpy(&g_st_s, &si, 4); memcpy(&g_st_t, &ti, 4); memcpy(&g_st_q, &qi, 4); }
                    else if (reg == 0x04 || reg == 0x05) {
                        uint64_t xyz = (qlo & 0xFFFFFFFFu) | ((qhi & 0xFFFFu) << 32);
                        int adc = (int)((qhi >> 47) & 1u);
                        gs_emit_vertex(xyz, (reg == 0x05) && !adc);
                    } else gs_write_reg(reg, qlo);
                }
            }
        } else if (flg == 1) {
            uint32_t regs = nloop * nreg;
            for (uint32_t i = 0; i < regs && off + 8u <= total; i++) {
                uint8_t reg = (uint8_t)((hi >> ((i % nreg) * 4u)) & 0xFu);
                uint64_t val = *(const uint64_t *)(data + off);
                off += 8u;
                gs_write_reg(reg, val);
            }
            if (off & 15u) off = (off + 15u) & ~15u;
        } else if (flg == 2) {
            uint32_t bytes = nloop * 16u;
            if (off + bytes > total) bytes = total - off;
            gs_upload_image_data(data + off, bytes);
            off += bytes;
        }
        if (eop) break;
    }
    g_gs_csr |= 0x00000002u;
}

static LRESULT CALLBACK gs_wnd_proc(HWND hwnd, UINT msg, WPARAM wp, LPARAM lp) {
    if (msg == WM_CLOSE || msg == WM_DESTROY) { ExitProcess(0); return 0; }
    if (msg == WM_SIZE) {
        g_win_w = LOWORD(lp); g_win_h = HIWORD(lp);
        if (g_hrc && g_win_w > 0 && g_win_h > 0) glViewport(0, 0, g_win_w, g_win_h);
    }
    return DefWindowProcA(hwnd, msg, wp, lp);
}

void ps2_host_init(const char *title, int w, int h, int fullscreen) {
    g_win_w = (w > 0) ? w : 640;
    g_win_h = (h > 0) ? h : 448;
    g_fullscreen = fullscreen;

    WNDCLASSA wc = {0};
    wc.lpfnWndProc = gs_wnd_proc;
    wc.hInstance = GetModuleHandleA(NULL);
    wc.hCursor = LoadCursorA(NULL, IDC_ARROW);
    wc.lpszClassName = "PSU_NATIVE_GS_WND";
    RegisterClassA(&wc);

    RECT rc = {0, 0, g_win_w, g_win_h};
    AdjustWindowRect(&rc, WS_OVERLAPPEDWINDOW, FALSE);
    g_hwnd = CreateWindowA("PSU_NATIVE_GS_WND", title ? title : "PS2 Native Recompilation",
        WS_OVERLAPPEDWINDOW | WS_VISIBLE, CW_USEDEFAULT, CW_USEDEFAULT,
        rc.right - rc.left, rc.bottom - rc.top, NULL, NULL, wc.hInstance, NULL);

    g_hdc = GetDC(g_hwnd);
    PIXELFORMATDESCRIPTOR pfd = { sizeof(pfd), 1, PFD_DRAW_TO_WINDOW | PFD_SUPPORT_OPENGL | PFD_DOUBLEBUFFER, PFD_TYPE_RGBA, 32 };
    int pf = ChoosePixelFormat(g_hdc, &pfd);
    SetPixelFormat(g_hdc, pf, &pfd);
    g_hrc = wglCreateContext(g_hdc);
    wglMakeCurrent(g_hdc, g_hrc);

    glViewport(0, 0, g_win_w, g_win_h);
    glMatrixMode(GL_PROJECTION);
    glLoadIdentity();
    glOrtho(0.0, 640.0, 448.0, 0.0, -1.0, 1.0);
    glMatrixMode(GL_MODELVIEW);
    glLoadIdentity();
    glEnable(GL_BLEND);
    glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA);
    glClearColor(0.0f, 0.0f, 0.0f, 1.0f);
    glClear(GL_COLOR_BUFFER_BIT);
    SwapBuffers(g_hdc);
}

void ps2_host_pump_frame(void) {
    MSG msg;
    while (PeekMessageA(&msg, NULL, 0, 0, PM_REMOVE)) {
        TranslateMessage(&msg);
        DispatchMessageA(&msg);
    }
    if (g_hdc) SwapBuffers(g_hdc);
}
