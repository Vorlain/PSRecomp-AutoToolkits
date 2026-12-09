#include "ps2_render_audit.hpp"
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <gl/gl.h>
#include <cstring>
#include <cstdio>
#include <algorithm>
#include "ps2_gs.hpp"

#pragma comment(lib, "opengl32.lib")

namespace ps2 {

GraphicsSynthesizer::GraphicsSynthesizer() : vram_(kVramSize, 0), tex_rgba_(1024u * 1024u, 0xFFFFFFFFu) {}

GraphicsSynthesizer::~GraphicsSynthesizer() {
    if (hrc_) { wglMakeCurrent(nullptr, nullptr); wglDeleteContext(static_cast<HGLRC>(hrc_)); }
    if (hwnd_ && hdc_) ReleaseDC(static_cast<HWND>(hwnd_), static_cast<HDC>(hdc_));
    if (hwnd_) DestroyWindow(static_cast<HWND>(hwnd_));
}

uint32_t GraphicsSynthesizer::read_priv(uint32_t addr) {
    if ((addr & 0xFFFFu) == 0x1000u) { csr_ |= 0x0000000Au; return csr_; }
    if ((addr & 0xFFFFu) == 0x1010u) return imr_;
    return 0u;
}

void GraphicsSynthesizer::write_priv(uint32_t addr, uint32_t val) {
    if ((addr & 0xFFFFu) == 0x1000u) csr_ &= ~(val & 0x0000001Fu);
    else if ((addr & 0xFFFFu) == 0x1010u) imr_ = val;
}

void GraphicsSynthesizer::vram_write_pixel32(uint32_t dbp_blocks, uint32_t dbw_pages, uint32_t x, uint32_t y, uint32_t col) {
    const uint32_t stride = dbw_pages ? (dbw_pages * 64u) : 64u;
    const uint32_t off = dbp_blocks * 256u + (y * stride + x) * 4u;
    if (off + 4u <= kVramSize) std::memcpy(vram_.data() + off, &col, 4u);
}

void GraphicsSynthesizer::upload_image_data(const uint8_t* src, uint32_t bytes) {
    if (!src || bytes == 0) return;
    const uint32_t dbp  = static_cast<uint32_t>((bitblt_ >> 32) & 0x3FFFu);
    const uint32_t dbw  = static_cast<uint32_t>((bitblt_ >> 48) & 0x3Fu);
    const uint32_t dpsm = static_cast<uint32_t>((bitblt_ >> 56) & 0x3Fu);
    const uint32_t dsax = static_cast<uint32_t>((trxpos_ >> 32) & 0x7FFu);
    const uint32_t dsay = static_cast<uint32_t>((trxpos_ >> 48) & 0x7FFu);
    uint32_t rrw = static_cast<uint32_t>(trxreg_ & 0xFFFu);
    uint32_t rrh = static_cast<uint32_t>((trxreg_ >> 32) & 0xFFFu);
    if (!rrw) rrw = 64u; if (!rrh) rrh = 64u;
    if (dpsm == 0x00u || dpsm == 0x01u) {
        const uint32_t n = bytes / 4u;
        for (uint32_t i = 0; i < n; ++i) {
            uint32_t pix; std::memcpy(&pix, src + i * 4u, 4u);
            vram_write_pixel32(dbp, dbw, dsax + trx_x_, dsay + trx_y_, pix);
            if (++trx_x_ >= rrw) { trx_x_ = 0u; if (++trx_y_ >= rrh) trx_y_ = 0u; }
        }
    } else {
        const uint32_t off = dbp * 256u + (dsay * (dbw ? dbw * 64u : 64u) + dsax);
        if (off + bytes <= kVramSize) std::memcpy(vram_.data() + off, src, bytes);
    }
}

void GraphicsSynthesizer::bind_current_texture() {
    const uint32_t tbp0 = static_cast<uint32_t>(tex0_ & 0x3FFFu);
    const uint32_t tbw  = static_cast<uint32_t>((tex0_ >> 14) & 0x3Fu);
    const uint32_t psm  = static_cast<uint32_t>((tex0_ >> 20) & 0x3Fu);
    uint32_t tw = 1u << ((tex0_ >> 26) & 0xFu), th = 1u << ((tex0_ >> 30) & 0xFu);
    const uint32_t cbp  = static_cast<uint32_t>((tex0_ >> 37) & 0x3FFFu);
    if (tw > 1024u) tw = 1024u; if (th > 1024u) th = 1024u;
    if (!tw) tw = 64u; if (!th) th = 64u;
    const uint32_t stride = tbw ? (tbw * 64u) : tw, clut_base = cbp * 256u;

    for (uint32_t y = 0; y < th; ++y) {
        for (uint32_t x = 0; x < tw; ++x) {
            uint32_t c = 0xFFFFFFFFu;
            if (psm == 0x00u || psm == 0x01u) {
                const uint32_t off = tbp0 * 256u + (y * stride + x) * 4u;
                if (off + 4u <= kVramSize) std::memcpy(&c, vram_.data() + off, 4u);
                if (psm == 0x01u) c |= 0xFF000000u;
            } else if (psm == 0x13u) {
                const uint32_t off = tbp0 * 256u + y * stride + x;
                const uint8_t idx = (off < kVramSize) ? vram_[off] : 0u;
                if (clut_base + idx * 4u + 4u <= kVramSize) std::memcpy(&c, vram_.data() + clut_base + idx * 4u, 4u);
            } else if (psm == 0x14u) {
                const uint32_t off = tbp0 * 256u + (y * stride + x) / 2u;
                const uint8_t b = (off < kVramSize) ? vram_[off] : 0u;
                const uint8_t idx = (x & 1u) ? (b >> 4) : (b & 0xFu);
                if (clut_base + idx * 4u + 4u <= kVramSize) std::memcpy(&c, vram_.data() + clut_base + idx * 4u, 4u);
            }
            tex_rgba_[y * tw + x] = c;
        }
    }
    if (!hrc_) return;
    if (!gl_tex_) glGenTextures(1, &gl_tex_);
    glBindTexture(GL_TEXTURE_2D, gl_tex_);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR);
    glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA, static_cast<GLsizei>(tw), static_cast<GLsizei>(th), 0, GL_RGBA, GL_UNSIGNED_BYTE, tex_rgba_.data());
}

void GraphicsSynthesizer::emit_vertex(uint64_t xyz, bool kick) {
    const int32_t x16 = static_cast<int32_t>(static_cast<uint16_t>(xyz & 0xFFFFu));
    const int32_t y16 = static_cast<int32_t>(static_cast<uint16_t>((xyz >> 16) & 0xFFFFu));
    const uint32_t tw = 1u << ((tex0_ >> 26) & 0xFu), th = 1u << ((tex0_ >> 30) & 0xFu);
    const bool fst = ((prim_ >> 8) & 1u) != 0, tme = ((prim_ >> 4) & 1u) != 0;

    Vertex v;
    v.x = static_cast<float>(x16 - of_x_) / 16.0f;
    v.y = static_cast<float>(y16 - of_y_) / 16.0f;
    v.r = static_cast<uint8_t>(rgba_ & 0xFFu); v.g = static_cast<uint8_t>((rgba_ >> 8) & 0xFFu); v.b = static_cast<uint8_t>((rgba_ >> 16) & 0xFFu);
    const uint8_t a = static_cast<uint8_t>((rgba_ >> 24) & 0xFFu);
    v.a = (a >= 0x80u) ? 255u : static_cast<uint8_t>(a * 2u);
    if (fst) { v.u = static_cast<float>(uv_u_) / (16.0f * static_cast<float>(tw ? tw : 1u)); v.v = static_cast<float>(uv_v_) / (16.0f * static_cast<float>(th ? th : 1u)); }
    else { const float q = (st_q_ != 0.0f) ? st_q_ : 1.0f; v.u = st_s_ / q; v.v = st_t_ / q; }

    if (vtx_cnt_ < 4) vtx_q_[vtx_cnt_++] = v;
    if (!kick) return;

    const uint32_t ptype = static_cast<uint32_t>(prim_ & 7u);
    if (ptype == 6u && vtx_cnt_ >= 2) {
        ++prims_drawn_;
        if (hrc_) {
            if (tme) { glEnable(GL_TEXTURE_2D); bind_current_texture(); } else glDisable(GL_TEXTURE_2D);
            const Vertex v0 = vtx_q_[0], v1 = vtx_q_[1];
            glBegin(GL_QUADS); glColor4ub(v1.r, v1.g, v1.b, v1.a);
            glTexCoord2f(v0.u, v0.v); glVertex2f(v0.x, v0.y); glTexCoord2f(v1.u, v0.v); glVertex2f(v1.x, v0.y);
            glTexCoord2f(v1.u, v1.v); glVertex2f(v1.x, v1.y); glTexCoord2f(v0.u, v1.v); glVertex2f(v0.x, v1.y);
            glEnd();
        }
        vtx_cnt_ = 0;
    } else if ((ptype == 3u || ptype == 4u || ptype == 5u) && vtx_cnt_ >= 3) {
        ++prims_drawn_;
        if (hrc_) {
            if (tme) { glEnable(GL_TEXTURE_2D); bind_current_texture(); } else glDisable(GL_TEXTURE_2D);
            glBegin(GL_TRIANGLES);
            for (int i = 0; i < 3; ++i) { glColor4ub(vtx_q_[i].r, vtx_q_[i].g, vtx_q_[i].b, vtx_q_[i].a); glTexCoord2f(vtx_q_[i].u, vtx_q_[i].v); glVertex2f(vtx_q_[i].x, vtx_q_[i].y); }
            glEnd();
        }
        if (ptype == 4u) { vtx_q_[0] = vtx_q_[1]; vtx_q_[1] = vtx_q_[2]; vtx_cnt_ = 2; }
        else if (ptype == 5u) { vtx_q_[1] = vtx_q_[2]; vtx_cnt_ = 2; }
        else vtx_cnt_ = 0;
    }
}

void GraphicsSynthesizer::write_reg(uint8_t reg, uint64_t val) {
    switch (reg) {
        case 0x00u: prim_ = val; vtx_cnt_ = 0; break;
        case 0x01u: rgba_ = static_cast<uint32_t>(val); break;
        case 0x02u: { const uint32_t si = static_cast<uint32_t>(val), ti = static_cast<uint32_t>(val >> 32); std::memcpy(&st_s_, &si, 4u); std::memcpy(&st_t_, &ti, 4u); break; }
        case 0x03u: uv_u_ = static_cast<uint16_t>(val & 0x3FFFu); uv_v_ = static_cast<uint16_t>((val >> 16) & 0x3FFFu); break;
        case 0x04u: case 0x05u: emit_vertex(val, reg == 0x05u); break;
        case 0x06u: case 0x07u: tex0_ = val; break;
        case 0x18u: case 0x19u: of_x_ = static_cast<int32_t>(val & 0xFFFFu); of_y_ = static_cast<int32_t>((val >> 32) & 0xFFFFu); break;
        case 0x50u: bitblt_ = val; break;
        case 0x51u: trxpos_ = val; break;
        case 0x52u: trxreg_ = val; break;
        case 0x53u: trxdir_ = static_cast<uint32_t>(val & 3u); trx_x_ = 0u; trx_y_ = 0u; break;
        case 0x54u: upload_image_data(reinterpret_cast<const uint8_t*>(&val), 8u); break;
        default: break;
    }
}

void GraphicsSynthesizer::submit_gif_packet(const uint8_t* data, uint32_t qwc) {
    if (!data || qwc == 0) return;
    ++gif_packets_;
    uint32_t off = 0u;
    const uint32_t total = qwc * 16u;
    while (off + 16u <= total) {
        uint64_t lo, hi; std::memcpy(&lo, data + off, 8u); std::memcpy(&hi, data + off + 8u, 8u); off += 16u;
        const uint32_t nloop = static_cast<uint32_t>(lo & 0x7FFFu);
        const bool eop = ((lo >> 15) & 1u) != 0, pre = ((lo >> 46) & 1u) != 0;
        const uint32_t flg = static_cast<uint32_t>((lo >> 58) & 3u);
        uint32_t nreg = static_cast<uint32_t>((lo >> 60) & 0xFu);
        if (nreg == 0u) nreg = 16u;
        if (pre) { prim_ = (lo >> 47) & 0x7FFu; vtx_cnt_ = 0; }
        if (flg == 0u) {
            for (uint32_t l = 0; l < nloop && off + 16u <= total; ++l) {
                for (uint32_t r = 0; r < nreg && off + 16u <= total; ++r) {
                    const uint8_t reg = static_cast<uint8_t>((hi >> (r * 4u)) & 0xFu);
                    uint64_t qlo, qhi; std::memcpy(&qlo, data + off, 8u); std::memcpy(&qhi, data + off + 8u, 8u); off += 16u;
                    if (reg == 0x01u) rgba_ = static_cast<uint32_t>((qlo & 0xFFu) | (((qlo >> 32) & 0xFFu) << 8) | ((qhi & 0xFFu) << 16) | (((qhi >> 32) & 0xFFu) << 24));
                    else if (reg == 0x02u) { const uint32_t si = static_cast<uint32_t>(qlo), ti = static_cast<uint32_t>(qlo >> 32), qi = static_cast<uint32_t>(qhi); std::memcpy(&st_s_, &si, 4u); std::memcpy(&st_t_, &ti, 4u); std::memcpy(&st_q_, &qi, 4u); }
                    else if (reg == 0x04u || reg == 0x05u) emit_vertex((qlo & 0xFFFFFFFFu) | ((qhi & 0xFFFFu) << 32), (reg == 0x05u) && !((qhi >> 47) & 1u));
                    else write_reg(reg, qlo);
                }
            }
        } else if (flg == 1u) {
            for (uint32_t i = 0; i < nloop * nreg && off + 8u <= total; ++i) {
                uint64_t val; std::memcpy(&val, data + off, 8u); off += 8u;
                write_reg(static_cast<uint8_t>((hi >> ((i % nreg) * 4u)) & 0xFu), val);
            }
            if (off & 15u) off = (off + 15u) & ~15u;
        } else if (flg == 2u) {
            uint32_t bytes = nloop * 16u; if (off + bytes > total) bytes = total - off;
            upload_image_data(data + off, bytes); off += bytes;
        }
        if (eop) break;
    }
    csr_ |= 0x00000002u;
}

static LRESULT CALLBACK cpp_gs_wnd_proc(HWND hwnd, UINT msg, WPARAM wp, LPARAM lp) {
    if (msg == WM_CLOSE || msg == WM_DESTROY) { ExitProcess(0); return 0; }
    if (msg == WM_SIZE && wglGetCurrentContext() && LOWORD(lp) > 0 && HIWORD(lp) > 0) glViewport(0, 0, LOWORD(lp), HIWORD(lp));
    return DefWindowProcA(hwnd, msg, wp, lp);
}

void GraphicsSynthesizer::init_window(const char* title, int width, int height, bool fullscreen) {
    (void)fullscreen;
    win_w_ = (width > 0) ? width : 640; win_h_ = (height > 0) ? height : 448;
    WNDCLASSA wc{}; wc.lpfnWndProc = cpp_gs_wnd_proc; wc.hInstance = GetModuleHandleA(nullptr); wc.hCursor = LoadCursorA(nullptr, IDC_ARROW); wc.lpszClassName = "PSU_CPP_GS_WND";
    RegisterClassA(&wc);
    RECT rc{0, 0, win_w_, win_h_}; AdjustWindowRect(&rc, WS_OVERLAPPEDWINDOW, FALSE);
    HWND hwnd = CreateWindowA("PSU_CPP_GS_WND", title ? title : "PS2 Native Recompilation", WS_OVERLAPPEDWINDOW | WS_VISIBLE, CW_USEDEFAULT, CW_USEDEFAULT, rc.right - rc.left, rc.bottom - rc.top, nullptr, nullptr, wc.hInstance, nullptr);
    HDC hdc = GetDC(hwnd);
    PIXELFORMATDESCRIPTOR pfd{sizeof(pfd), 1, PFD_DRAW_TO_WINDOW | PFD_SUPPORT_OPENGL | PFD_DOUBLEBUFFER, PFD_TYPE_RGBA, 32};
    SetPixelFormat(hdc, ChoosePixelFormat(hdc, &pfd), &pfd);
    HGLRC hrc = wglCreateContext(hdc); wglMakeCurrent(hdc, hrc);
    hwnd_ = hwnd; hdc_ = hdc; hrc_ = hrc;
    glViewport(0, 0, win_w_, win_h_); glMatrixMode(GL_PROJECTION); glLoadIdentity(); glOrtho(0.0, 640.0, 448.0, 0.0, -1.0, 1.0);
    glMatrixMode(GL_MODELVIEW); glLoadIdentity(); glEnable(GL_BLEND); glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA);
    glClearColor(0.0f, 0.0f, 0.0f, 1.0f); glClear(GL_COLOR_BUFFER_BIT); SwapBuffers(hdc);
}

void GraphicsSynthesizer::pump_frame() {
    MSG msg;
    while (PeekMessageA(&msg, nullptr, 0, 0, PM_REMOVE)) { TranslateMessage(&msg); DispatchMessageA(&msg); }
    if (hdc_) SwapBuffers(static_cast<HDC>(hdc_));
}

} // namespace ps2

