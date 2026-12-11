#include "psp_ge_gpu.h"
#include "psp_runtime.h"
#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstring>

PspGeGpu::PspGeGpu() : zbuffer(512 * 272, 0xFFFFu) {}

int PspGeGpu::enqueue_list(PspRuntime& rt, uint32_t list_addr, uint32_t stall_addr, bool) {
    execute_list(rt, list_addr, stall_addr);
    return rt.next_uid++;
}

static inline uint32_t blend_rgba(uint32_t src, uint32_t dst, uint32_t src_mode, uint32_t dst_mode) {
    uint32_t sr = src & 0xFF, sg = (src >> 8) & 0xFF, sb = (src >> 16) & 0xFF, sa = (src >> 24) & 0xFF;
    uint32_t dr = dst & 0xFF, dg = (dst >> 8) & 0xFF, db = (dst >> 16) & 0xFF;
    uint32_t sf = (src_mode == 2) ? sa : 255;
    uint32_t df = (dst_mode == 3) ? (255 - sa) : (dst_mode == 2 ? sa : 0);
    uint32_t r = (std::min)(255u, (sr * sf + dr * df) / 255u);
    uint32_t g = (std::min)(255u, (sg * sf + dg * df) / 255u);
    uint32_t b = (std::min)(255u, (sb * sf + db * df) / 255u);
    return r | (g << 8) | (b << 16) | 0xFF000000u;
}

void PspGeGpu::put_pixel(PspRuntime& rt, int x, int y, uint16_t z, uint32_t rgba) {
    if (x < scissor_x1 || x > scissor_x2 || y < scissor_y1 || y > scissor_y2) return;
    if (x < 0 || y < 0 || x >= (int)fbw || y >= 272) return;

    if (depth_test_enable && y < 272 && x < 512) {
        uint16_t& zb = zbuffer[y * 512 + x];
        bool pass = true;
        if (depth_func == 0) pass = false;
        else if (depth_func == 1) pass = true;
        else if (depth_func == 2) pass = (z == zb);
        else if (depth_func == 3) pass = (z != zb);
        else if (depth_func == 4) pass = (z < zb);
        else if (depth_func == 5) pass = (z <= zb);
        else if (depth_func == 6) pass = (z > zb);
        else if (depth_func == 7) pass = (z >= zb);
        if (!pass) return;
        zb = z;
    }

    uint32_t fb_off = (fbp & 0x001FFFFFu) + (uint32_t)(y * fbw + x) * ((psm == 3) ? 4u : 2u);
    if (fb_off + 4 > rt.vram.size()) return;

    if (psm == 3) {
        uint32_t out_col = rgba;
        if (alpha_blend_enable) {
            uint32_t dst_col = 0;
            std::memcpy(&dst_col, rt.vram.data() + fb_off, 4);
            out_col = blend_rgba(rgba, dst_col, alpha_src, alpha_dst);
        }
        std::memcpy(rt.vram.data() + fb_off, &out_col, 4);
    } else {
        uint8_t r = rgba & 0xFF, g = (rgba >> 8) & 0xFF, b = (rgba >> 16) & 0xFF, a = (rgba >> 24) & 0xFF;
        uint16_t packed = 0;
        if (psm == 0) packed = ((r >> 3) & 0x1F) | (((g >> 2) & 0x3F) << 5) | (((b >> 3) & 0x1F) << 11);
        else if (psm == 1) packed = ((r >> 3) & 0x1F) | (((g >> 3) & 0x1F) << 5) | (((b >> 3) & 0x1F) << 10) | ((a >= 128 ? 1 : 0) << 15);
        else packed = ((r >> 4) & 0xF) | (((g >> 4) & 0xF) << 4) | (((b >> 4) & 0xF) << 8) | (((a >> 4) & 0xF) << 12);
        std::memcpy(rt.vram.data() + fb_off, &packed, 2);
    }
}

static inline uint32_t unswizzle_psp_offset(uint32_t byte_x, uint32_t y, uint32_t stride_bytes) {
    uint32_t block_x = byte_x >> 4;
    uint32_t block_y = y >> 3;
    uint32_t blocks_per_row = (stride_bytes + 15u) >> 4;
    uint32_t block_index = block_y * blocks_per_row + block_x;
    return (block_index << 7) + ((y & 7u) << 4) + (byte_x & 15u);
}

static inline void unpack_rgb565(uint16_t c, uint32_t& r, uint32_t& g, uint32_t& b) {
    r = (((c >> 11) & 0x1Fu) * 255u) / 31u;
    g = (((c >> 5) & 0x3Fu) * 255u) / 63u;
    b = ((c & 0x1Fu) * 255u) / 31u;
}

static uint32_t decode_dxt_texel(const uint8_t* block, int local_x, int local_y, uint32_t tpsm) {
    const uint8_t* color_blk = (tpsm == 6) ? block : (block + 8);
    uint16_t c0 = 0, c1 = 0;
    uint32_t bits = 0;
    std::memcpy(&c0, color_blk + 0, 2);
    std::memcpy(&c1, color_blk + 2, 2);
    std::memcpy(&bits, color_blk + 4, 4);

    uint32_t r0, g0, b0, r1, g1, b1;
    unpack_rgb565(c0, r0, g0, b0);
    unpack_rgb565(c1, r1, g1, b1);

    uint32_t code = (bits >> (2 * (local_y * 4 + local_x))) & 3u;
    uint32_t r = 0, g = 0, b = 0, a = 255;

    if (tpsm == 6 && c0 <= c1) {
        if (code == 0) { r = r0; g = g0; b = b0; }
        else if (code == 1) { r = r1; g = g1; b = b1; }
        else if (code == 2) { r = (r0 + r1) / 2; g = (g0 + g1) / 2; b = (b0 + b1) / 2; }
        else { r = 0; g = 0; b = 0; a = 0; }
    } else {
        if (code == 0) { r = r0; g = g0; b = b0; }
        else if (code == 1) { r = r1; g = g1; b = b1; }
        else if (code == 2) { r = (2 * r0 + r1) / 3; g = (2 * g0 + g1) / 3; b = (2 * b0 + b1) / 3; }
        else { r = (r0 + 2 * r1) / 3; g = (g0 + 2 * g1) / 3; b = (b0 + 2 * b1) / 3; }
    }

    int texel_idx = local_y * 4 + local_x;
    if (tpsm == 7) { // DXT3 explicit 4-bit alpha
        uint16_t a_row = 0;
        std::memcpy(&a_row, block + local_y * 2, 2);
        a = ((a_row >> (local_x * 4)) & 0xFu) * 17u;
    } else if (tpsm == 8) { // DXT5 interpolated 8-bit alpha
        uint8_t a0 = block[0], a1 = block[1];
        uint64_t abits = 0;
        for (int i = 0; i < 6; ++i) abits |= (uint64_t)block[2 + i] << (8 * i);
        uint32_t acode = (uint32_t)((abits >> (3 * texel_idx)) & 7u);
        if (acode == 0) a = a0;
        else if (acode == 1) a = a1;
        else if (a0 > a1) a = ((8 - acode) * a0 + (acode - 1) * a1) / 7u;
        else if (acode == 6) a = 0;
        else if (acode == 7) a = 255;
        else a = ((6 - acode) * a0 + (acode - 1) * a1) / 5u;
    }

    return r | (g << 8) | (b << 16) | (a << 24);
}

uint32_t PspGeGpu::sample_texture(const PspRuntime& rt, float u, float v) const {
    if (!tex_enable || tbp[0] == 0) return 0xFFFFFFFFu;
    int w = 1 << (twidth[0] & 0xF);
    int h = 1 << (theight[0] & 0xF);
    if (w <= 0 || h <= 0) return 0xFFFFFFFFu;

    int tx = ((int)(u * w)) & (w - 1);
    int ty = ((int)(v * h)) & (h - 1);
    int stride = (int)tbw[0] > 0 ? (int)tbw[0] : w;

    const uint8_t* base = rt.translate_ptr(tbp[0]);
    if (!base) return 0xFFFFFFFFu;

    // DXT1 (6), DXT3 (7), DXT5 (8) 4x4 block decompression
    if (tpsm >= 6 && tpsm <= 8) {
        uint32_t block_bytes = (tpsm == 6) ? 8u : 16u;
        uint32_t bx = (uint32_t)tx >> 2;
        uint32_t by = (uint32_t)ty >> 2;
        uint32_t blocks_w = (uint32_t)(stride + 3) >> 2;
        uint32_t byte_off = (by * blocks_w + bx) * block_bytes;
        if (tex_swizzle) {
            byte_off = unswizzle_psp_offset(bx * block_bytes, by, blocks_w * block_bytes);
        }
        return decode_dxt_texel(base + byte_off, tx & 3, ty & 3, tpsm);
    }

    uint32_t bpp_bits = (tpsm == 4) ? 4 : (tpsm == 5 ? 8 : (tpsm == 3 ? 32 : 16));
    uint32_t stride_bytes = ((uint32_t)stride * bpp_bits) / 8u;
    uint32_t byte_x = ((uint32_t)tx * bpp_bits) / 8u;
    uint32_t byte_off = tex_swizzle
        ? unswizzle_psp_offset(byte_x, (uint32_t)ty, stride_bytes)
        : ((uint32_t)ty * stride_bytes + byte_x);

    if (tpsm == 3) {
        uint32_t col = 0xFFFFFFFFu;
        std::memcpy(&col, base + byte_off, 4);
        return col;
    } else if (tpsm == 5) {
        return clut_palette[base[byte_off]];
    } else if (tpsm == 4) {
        uint8_t byte_val = base[byte_off];
        return clut_palette[(tx & 1) ? (byte_val >> 4) : (byte_val & 0xF)];
    } else {
        uint16_t p = 0;
        std::memcpy(&p, base + byte_off, 2);
        uint32_t r = ((p & 0x1F) * 255) / 31;
        uint32_t g = (((p >> 5) & 0x1F) * 255) / 31;
        uint32_t b = (((p >> 10) & 0x1F) * 255) / 31;
        uint32_t a = (p & 0x8000) ? 255u : 0u;
        return r | (g << 8) | (b << 16) | (a << 24);
    }
}
PspGeGpu::Vertex PspGeGpu::decode_vertex(const PspRuntime& rt, uint32_t addr, uint32_t& stride_out) const {
    Vertex out{};
    const uint8_t* p = rt.translate_ptr(addr);
    if (!p) { stride_out = 4; return out; }

    uint32_t tc = vtype & 3u;
    uint32_t cc = (vtype >> 2) & 7u;
    uint32_t nc = (vtype >> 5) & 3u;
    uint32_t pc = (vtype >> 7) & 3u;
    uint32_t wc = (vtype >> 9) & 3u;
    uint32_t w_count = ((vtype >> 14) & 7u) + 1u;
    bool thru = ((vtype >> 23) & 1u) != 0;

    uint32_t cur = 0;
    auto align_to = [&](uint32_t a) { if (a > 1) cur = (cur + a - 1) & ~(a - 1); };

    float weights[8]{1.0f, 0, 0, 0, 0, 0, 0, 0};
    if (wc > 0) {
        if (wc == 1) { for (uint32_t i = 0; i < w_count; ++i) weights[i] = p[cur++] / 128.0f; }
        else if (wc == 2) { align_to(2); for (uint32_t i = 0; i < w_count; ++i) { int16_t w16 = 0; std::memcpy(&w16, p + cur, 2); weights[i] = w16 / 32768.0f; cur += 2; } }
        else if (wc == 3) { align_to(4); for (uint32_t i = 0; i < w_count; ++i) { std::memcpy(&weights[i], p + cur, 4); cur += 4; } }
    }

    if (tc == 1) { out.u = p[cur] / 128.0f; out.v = p[cur + 1] / 128.0f; cur += 2; }
    else if (tc == 2) { align_to(2); int16_t u16, v16; std::memcpy(&u16, p + cur, 2); std::memcpy(&v16, p + cur + 2, 2); out.u = u16 / 32768.0f; out.v = v16 / 32768.0f; cur += 4; }
    else if (tc == 3) { align_to(4); std::memcpy(&out.u, p + cur, 4); std::memcpy(&out.v, p + cur + 4, 4); cur += 8; }

    if (cc >= 4 && cc <= 6) {
        align_to(2);
        uint16_t c16 = 0; std::memcpy(&c16, p + cur, 2); cur += 2;
        uint32_t r = ((c16 & 0x1F) * 255) / 31;
        uint32_t g = (((c16 >> 5) & 0x3F) * 255) / 63;
        uint32_t b = (((c16 >> 11) & 0x1F) * 255) / 31;
        out.color = r | (g << 8) | (b << 16) | 0xFF000000u;
    } else if (cc == 7) {
        align_to(4);
        std::memcpy(&out.color, p + cur, 4);
        cur += 4;
    }

    if (nc == 1) cur += 3;
    else if (nc == 2) { align_to(2); cur += 6; }
    else if (nc == 3) { align_to(4); cur += 12; }

    float vx = 0, vy = 0, vz = 0;
    if (pc == 1) { vx = (int8_t)p[cur]; vy = (int8_t)p[cur + 1]; vz = (int8_t)p[cur + 2]; cur += 3; }
    else if (pc == 2) { align_to(2); int16_t x16, y16, z16; std::memcpy(&x16, p + cur, 2); std::memcpy(&y16, p + cur + 2, 2); std::memcpy(&z16, p + cur + 4, 2); vx = x16; vy = y16; vz = z16; cur += 6; }
    else if (pc == 3) { align_to(4); std::memcpy(&vx, p + cur, 4); std::memcpy(&vy, p + cur + 4, 4); std::memcpy(&vz, p + cur + 8, 4); cur += 12; }

    uint32_t max_align = (tc == 3 || cc == 7 || nc == 3 || pc == 3) ? 4 : ((tc == 2 || (cc >= 4 && cc <= 6) || nc == 2 || pc == 2) ? 2 : 1);
    align_to(max_align);
    stride_out = (std::max)(4u, cur);

    if (thru) {
        out.x = vx; out.y = vy; out.z = vz;
    } else {
        auto mul4 = [](const float m[16], float x, float y, float z, float w, float& ox, float& oy, float& oz, float& ow) {
            ox = m[0]*x + m[4]*y + m[8]*z + m[12]*w;
            oy = m[1]*x + m[5]*y + m[9]*z + m[13]*w;
            oz = m[2]*x + m[6]*y + m[10]*z + m[14]*w;
            ow = m[3]*x + m[7]*y + m[11]*z + m[15]*w;
        };
        float sx = vx, sy = vy, sz = vz;
        if (wc > 0) {
            sx = sy = sz = 0.0f;
            for (uint32_t b = 0; b < w_count && b < 8; ++b) {
                float bx, by, bz, bw;
                mul4(bone_mtx[b], vx, vy, vz, 1.0f, bx, by, bz, bw);
                sx += bx * weights[b]; sy += by * weights[b]; sz += bz * weights[b];
            }
        }
        float wx, wy, wz, ww, ex, ey, ez, ew, cx, cy, cz, cw;
        mul4(world_mtx, sx, sy, sz, 1.0f, wx, wy, wz, ww);
        mul4(view_mtx, wx, wy, wz, ww, ex, ey, ez, ew);
        mul4(proj_mtx, ex, ey, ez, ew, cx, cy, cz, cw);
        float inv_w = (std::fabs(cw) > 1e-6f) ? (1.0f / cw) : 1.0f;
        out.x = (cx * inv_w) * viewport_sx + (viewport_tx - offset_x);
        out.y = (cy * inv_w) * viewport_sy + (viewport_ty - offset_y);
        out.z = (cz * inv_w) * viewport_sz + viewport_tz;
    }
    return out;
}

void PspGeGpu::raster_sprite(PspRuntime& rt, const Vertex& v0, const Vertex& v1) {
    int x0 = (int)(std::min)(v0.x, v1.x), x1 = (int)(std::max)(v0.x, v1.x);
    int y0 = (int)(std::min)(v0.y, v1.y), y1 = (int)(std::max)(v0.y, v1.y);
    uint16_t z = (uint16_t)std::clamp((int)v1.z, 0, 65535);
    for (int y = y0; y < y1; ++y) {
        float tv = (y1 > y0) ? (v0.v + ((float)(y - y0) / (float)(y1 - y0)) * (v1.v - v0.v)) : v0.v;
        for (int x = x0; x < x1; ++x) {
            float tu = (x1 > x0) ? (v0.u + ((float)(x - x0) / (float)(x1 - x0)) * (v1.u - v0.u)) : v0.u;
            uint32_t texel = sample_texture(rt, tu, tv);
            uint32_t r = ((texel & 0xFF) * (v1.color & 0xFF)) / 255u;
            uint32_t g = (((texel >> 8) & 0xFF) * ((v1.color >> 8) & 0xFF)) / 255u;
            uint32_t b = (((texel >> 16) & 0xFF) * ((v1.color >> 16) & 0xFF)) / 255u;
            uint32_t a = (((texel >> 24) & 0xFF) * ((v1.color >> 24) & 0xFF)) / 255u;
            put_pixel(rt, x, y, z, r | (g << 8) | (b << 16) | (a << 24));
        }
    }
    audit.sprites_drawn++;
}
void PspGeGpu::raster_triangle(PspRuntime& rt, const Vertex& v0, const Vertex& v1, const Vertex& v2) {
    int min_x = (std::max)(scissor_x1, (int)std::floor((std::min)({v0.x, v1.x, v2.x})));
    int max_x = (std::min)(scissor_x2, (int)std::ceil((std::max)({v0.x, v1.x, v2.x})));
    int min_y = (std::max)(scissor_y1, (int)std::floor((std::min)({v0.y, v1.y, v2.y})));
    int max_y = (std::min)(scissor_y2, (int)std::ceil((std::max)({v0.y, v1.y, v2.y})));

    float area = (v1.x - v0.x) * (v2.y - v0.y) - (v1.y - v0.y) * (v2.x - v0.x);
    if (std::fabs(area) < 1e-4f) return;
    float inv_area = 1.0f / area;

    for (int y = min_y; y <= max_y; ++y) {
        for (int x = min_x; x <= max_x; ++x) {
            float px = x + 0.5f, py = y + 0.5f;
            float w0 = ((v1.x - px) * (v2.y - py) - (v1.y - py) * (v2.x - px)) * inv_area;
            float w1 = ((v2.x - px) * (v0.y - py) - (v2.y - py) * (v0.x - px)) * inv_area;
            float w2 = 1.0f - w0 - w1;
            if (w0 < 0.0f || w1 < 0.0f || w2 < 0.0f) continue;

            float zf = w0 * v0.z + w1 * v1.z + w2 * v2.z;
            uint16_t z = (uint16_t)std::clamp((int)zf, 0, 65535);
            float u = w0 * v0.u + w1 * v1.u + w2 * v2.u;
            float v = w0 * v0.v + w1 * v1.v + w2 * v2.v;

            uint32_t cr = (uint32_t)(w0 * (v0.color & 0xFF) + w1 * (v1.color & 0xFF) + w2 * (v2.color & 0xFF));
            uint32_t cg = (uint32_t)(w0 * ((v0.color >> 8) & 0xFF) + w1 * ((v1.color >> 8) & 0xFF) + w2 * ((v2.color >> 8) & 0xFF));
            uint32_t cb = (uint32_t)(w0 * ((v0.color >> 16) & 0xFF) + w1 * ((v1.color >> 16) & 0xFF) + w2 * ((v2.color >> 16) & 0xFF));
            uint32_t ca = (uint32_t)(w0 * ((v0.color >> 24) & 0xFF) + w1 * ((v1.color >> 24) & 0xFF) + w2 * ((v2.color >> 24) & 0xFF));

            uint32_t texel = sample_texture(rt, u, v);
            uint32_t r = ((texel & 0xFF) * cr) / 255u;
            uint32_t g = (((texel >> 8) & 0xFF) * cg) / 255u;
            uint32_t b = (((texel >> 16) & 0xFF) * cb) / 255u;
            uint32_t a = (((texel >> 24) & 0xFF) * ca) / 255u;
            put_pixel(rt, x, y, z, r | (g << 8) | (b << 16) | (a << 24));
        }
    }
    audit.triangles_drawn++;
}

void PspGeGpu::draw_primitive(PspRuntime& rt, uint32_t prim_type, uint32_t count) {
    if (count == 0 || vaddr == 0) return;
    audit.draw_calls++;
    if (!tex_enable) audit.untextured_draws++;

    uint32_t stride = 4;
    std::vector<Vertex> verts;
    verts.reserve(count);
    for (uint32_t i = 0; i < count; ++i) {
        uint32_t idx = i;
        if (iaddr != 0) {
            uint32_t ic = (vtype >> 11) & 3u;
            if (ic == 1) idx = rt.translate_ptr(iaddr) ? rt.translate_ptr(iaddr)[i] : i;
            else if (ic == 2 && rt.translate_ptr(iaddr)) {
                uint16_t v16 = 0; std::memcpy(&v16, rt.translate_ptr(iaddr) + i * 2, 2); idx = v16;
            }
        }
        verts.push_back(decode_vertex(rt, vaddr + idx * stride, stride));
    }
    vaddr += count * stride;

    if (prim_type == 3) {
        for (uint32_t i = 0; i + 2 < count; i += 3) raster_triangle(rt, verts[i], verts[i + 1], verts[i + 2]);
    } else if (prim_type == 4) {
        for (uint32_t i = 0; i + 2 < count; ++i) {
            if (i & 1) raster_triangle(rt, verts[i + 1], verts[i], verts[i + 2]);
            else raster_triangle(rt, verts[i], verts[i + 1], verts[i + 2]);
        }
    } else if (prim_type == 5) {
        for (uint32_t i = 1; i + 1 < count; ++i) raster_triangle(rt, verts[0], verts[i], verts[i + 1]);
    } else if (prim_type == 6) {
        for (uint32_t i = 0; i + 1 < count; i += 2) raster_sprite(rt, verts[i], verts[i + 1]);
    }
}

void PspGeGpu::execute_list(PspRuntime& rt, uint32_t list_addr, uint32_t stall_addr) {
    uint32_t pc = list_addr;
    uint32_t steps = 0;
    audit.lists_executed++;

    while (pc != 0 && pc != stall_addr && steps++ < 250000) {
        const uint8_t* ptr = rt.translate_ptr(pc);
        if (!ptr) { audit.invalid_addr_faults++; break; }
        uint32_t cmd = 0;
        std::memcpy(&cmd, ptr, 4);
        pc += 4;

        uint8_t op = (cmd >> 24) & 0xFFu;
        uint32_t arg = cmd & 0x00FFFFFFu;

        switch (op) {
            case 0x00: break;
            case 0x01: vaddr = base_addr | arg; break;
            case 0x02: iaddr = base_addr | arg; break;
            case 0x04: draw_primitive(rt, (arg >> 16) & 0x7u, arg & 0xFFFFu); break;
            case 0x08: pc = (base_addr | arg) & ~3u; break;
            case 0x0B: return;
            case 0x0C: return;
            case 0x10: base_addr = (arg << 8) & 0xFF000000u; break;
            case 0x12: vtype = arg; break;
            case 0x13: offset_addr = arg << 8; break;
            case 0x14: origin_addr = pc - 4; break;
            case 0x15: scissor_x1 = arg & 0x3FF; scissor_y1 = (arg >> 10) & 0x3FF; break;
            case 0x16: scissor_x2 = arg & 0x3FF; scissor_y2 = (arg >> 10) & 0x3FF; break;
            case 0x1E: tex_enable = (arg & 1) != 0; break;
            case 0x21: alpha_blend_enable = (arg & 1) != 0; break;
            case 0x22: depth_test_enable = (arg & 1) != 0; break;
            case 0x2A: bone_idx = arg & 0x7F; break; // BONE_N
            case 0x2B: { uint32_t b = bone_idx >> 4, idx = bone_idx & 0xF; if (b < 8 && idx < 16) { uint32_t bits = arg << 8; std::memcpy(&bone_mtx[b][idx], &bits, 4); } bone_idx++; break; }
            case 0x2A: bone_idx = arg & 0x7F; break; // BONE_N
            case 0x2B: { uint32_t b = bone_idx >> 4, idx = bone_idx & 0xF; if (b < 8 && idx < 16) { uint32_t bits = arg << 8; std::memcpy(&bone_mtx[b][idx], &bits, 4); } bone_idx++; break; }
            case 0x3A: world_idx = arg & 0xF; break;
            case 0x3B: if (world_idx < 16) { uint32_t bits = arg << 8; std::memcpy(&world_mtx[world_idx++], &bits, 4); } break;
            case 0x3C: view_idx = arg & 0xF; break;
            case 0x3D: if (view_idx < 16) { uint32_t bits = arg << 8; std::memcpy(&view_mtx[view_idx++], &bits, 4); } break;
            case 0x3E: proj_idx = arg & 0xF; break;
            case 0x3F: if (proj_idx < 16) { uint32_t bits = arg << 8; std::memcpy(&proj_mtx[proj_idx++], &bits, 4); } break;
            case 0x42: { uint32_t bits = arg << 8; std::memcpy(&viewport_sx, &bits, 4); } break;
            case 0x43: { uint32_t bits = arg << 8; std::memcpy(&viewport_sy, &bits, 4); } break;
            case 0x44: { uint32_t bits = arg << 8; std::memcpy(&viewport_sz, &bits, 4); } break;
            case 0x45: { uint32_t bits = arg << 8; std::memcpy(&viewport_tx, &bits, 4); } break;
            case 0x46: { uint32_t bits = arg << 8; std::memcpy(&viewport_ty, &bits, 4); } break;
            case 0x47: { uint32_t bits = arg << 8; std::memcpy(&viewport_tz, &bits, 4); } break;
            case 0x4C: offset_x = (float)(arg >> 4); break;
            case 0x4D: offset_y = (float)(arg >> 4); break;
            case 0x9C: fbp = (fbp & 0xFF000000u) | arg; break;
            case 0x9D: fbp = (fbp & 0x00FFFFFFu) | ((arg & 0xFF0000u) << 8); fbw = arg & 0xFFFFu; break;
            case 0x9E: zbp = (zbp & 0xFF000000u) | arg; break;
            case 0x9F: zbp = (zbp & 0x00FFFFFFu) | ((arg & 0xFF0000u) << 8); zbw = arg & 0xFFFFu; break;
            case 0xA0: tbp[0] = (tbp[0] & 0xFF000000u) | arg; break;
            case 0xA8: tbp[0] = (tbp[0] & 0x00FFFFFFu) | ((arg & 0xFF0000u) << 8); tbw[0] = arg & 0xFFFFu; break;
            case 0xB0: clut_addr = (clut_addr & 0xFF000000u) | arg; break;
            case 0xB1: clut_addr = (clut_addr & 0x00FFFFFFu) | ((arg & 0xFF0000u) << 8); break;
            case 0xB8: twidth[0] = arg & 0xF; theight[0] = (arg >> 8) & 0xF; break;
            case 0xC2: tex_swizzle = (arg & 1) != 0; break;
            case 0xC3: tpsm = arg & 0xFu; break;
            case 0xC4: {
                uint32_t entries = (arg & 0x3Fu) * 8u;
                if (const uint8_t* cp = rt.translate_ptr(clut_addr)) {
                    for (uint32_t i = 0; i < (std::min)(256u, entries); ++i) std::memcpy(&clut_palette[i], cp + i * 4, 4);
                }
                break;
            }
            case 0xC5: clut_mode = arg; break;
            case 0xD2: psm = arg & 0x3u; break;
            case 0xD4: scissor_x1 = arg & 0x3FF; scissor_y1 = (arg >> 10) & 0x3FF; break;
            case 0xD5: scissor_x2 = arg & 0x3FF; scissor_y2 = (arg >> 10) & 0x3FF; break;
            case 0xDB: depth_func = arg & 0x7u; break;
            case 0xDF: alpha_op = arg & 0x7; alpha_src = (arg >> 4) & 0xF; alpha_dst = (arg >> 8) & 0xF; break;
            default: break;
        }
    }
}

void PspGeGpu::write_audit_report(const char* path) const {
    if (!audit_enabled) return;
    std::FILE* f = std::fopen(path, "w");
    if (!f) return;
    std::fprintf(f, "=== PSP GE/GU Render Audit & Diagnostics Report ===\n");
    std::fprintf(f, "GE Display Lists Executed : %llu\n", (unsigned long long)audit.lists_executed);
    std::fprintf(f, "Total GE Draw Calls       : %llu\n", (unsigned long long)audit.draw_calls);
    std::fprintf(f, "Triangles Rasterized      : %llu\n", (unsigned long long)audit.triangles_drawn);
    std::fprintf(f, "2D Sprites Rasterized     : %llu\n", (unsigned long long)audit.sprites_drawn);
    std::fprintf(f, "Untextured Draw Calls     : %llu\n", (unsigned long long)audit.untextured_draws);
    std::fprintf(f, "Invalid Address Faults    : %llu\n", (unsigned long long)audit.invalid_addr_faults);
    std::fclose(f);
    std::printf("[GE-AUDIT] Diagnostic report saved -> %s\n", path);
}
