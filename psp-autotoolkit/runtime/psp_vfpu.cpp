#include "psp_runtime.h"
#include <algorithm>
#include <cmath>
#include <cstring>

static constexpr float PI_HALF = 1.5707963267948966f;

static inline void decode_vfpu_vec(uint32_t reg, uint32_t vsize, bool transpose, uint32_t out_indices[4]) {
    uint32_t mtx = (reg >> 2) & 7u;
    uint32_t idx = reg & 3u;
    uint32_t fsel = (reg >> 5) & 3u;
    if (vsize == 1) {
        out_indices[0] = (mtx * 16u + idx * 4u + fsel) & 127u;
        return;
    }
    bool col_major = ((fsel & 1u) == 0u) ^ transpose;
    uint32_t offset = (vsize == 2) ? (fsel & 2u) : 0u;
    for (uint32_t i = 0; i < vsize; ++i) {
        uint32_t c = col_major ? idx : (offset + i);
        uint32_t r = col_major ? (offset + i) : idx;
        out_indices[i] = (mtx * 16u + (c & 3u) * 4u + (r & 3u)) & 127u;
    }
}

void PspCpu::vfpu_exec(uint32_t w) {
    uint32_t op = (w >> 26) & 0x3Fu;
    uint32_t vs = (w >> 8) & 0x7Fu;
    uint32_t vt = (w >> 16) & 0x7Fu;
    uint32_t vd = w & 0x7Fu;
    uint32_t vsize = 1u + ((w >> 7) & 1u) + (((w >> 15) & 1u) << 1);

    uint32_t is[4]{}, it[4]{}, id[4]{};
    decode_vfpu_vec(vs, vsize, false, is);
    decode_vfpu_vec(vt, vsize, false, it);
    decode_vfpu_vec(vd, vsize, false, id);

    float s[4]{}, t[4]{}, d[4]{};
    for (uint32_t i = 0; i < vsize; ++i) {
        s[i] = v[is[i]];
        t[i] = v[it[i]];
    }

    if (op == 0x18) { // vadd / vsub / vdiv
        uint32_t subop = (w >> 23) & 7u;
        for (uint32_t i = 0; i < vsize; ++i) {
            if (subop == 0) d[i] = s[i] + t[i];
            else if (subop == 1) d[i] = s[i] - t[i];
            else if (subop == 7) d[i] = (std::fabs(t[i]) > 1e-12f) ? (s[i] / t[i]) : 0.0f;
            else d[i] = s[i];
        }
        for (uint32_t i = 0; i < vsize; ++i) v[id[i]] = d[i];
    } else if (op == 0x19) { // vmul / vdot / vscl / vhdp / vcrs
        uint32_t subop = (w >> 23) & 7u;
        if (subop == 0) { // vmul
            for (uint32_t i = 0; i < vsize; ++i) v[id[i]] = s[i] * t[i];
        } else if (subop == 1) { // vdot
            float acc = 0.0f;
            for (uint32_t i = 0; i < vsize; ++i) acc += s[i] * t[i];
            v[id[0]] = acc;
        } else if (subop == 2) { // vscl
            uint32_t it_s[4]{};
            decode_vfpu_vec(vt, 1, false, it_s);
            float scale = v[it_s[0]];
            for (uint32_t i = 0; i < vsize; ++i) v[id[i]] = s[i] * scale;
        } else if (subop == 3) { // vhdp
            float acc = t[vsize - 1];
            for (uint32_t i = 0; i + 1 < vsize; ++i) acc += s[i] * t[i];
            v[id[0]] = acc;
        } else if (subop == 4 && vsize >= 3) { // vcrs
            v[id[0]] = s[1] * t[2];
            v[id[1]] = s[2] * t[0];
            v[id[2]] = s[0] * t[1];
        }
    } else if (op == 0x1B) { // Unary / Trig / Root / Constants
        uint32_t subop = (w >> 16) & 0x1Fu;
        for (uint32_t i = 0; i < vsize; ++i) {
            switch (subop) {
                case 0x00: d[i] = s[i]; break; // vmov
                case 0x01: d[i] = std::fabs(s[i]); break; // vabs
                case 0x02: d[i] = -s[i]; break; // vneg
                case 0x03: d[i] = (i == (vd & 3u)) ? 1.0f : 0.0f; break; // vidt
                case 0x04: d[i] = std::clamp(s[i], 0.0f, 1.0f); break; // vsat0
                case 0x05: d[i] = std::clamp(s[i], -1.0f, 1.0f); break; // vsat1
                case 0x06: d[i] = 0.0f; break; // vzero
                case 0x07: d[i] = 1.0f; break; // vone
                case 0x10: d[i] = (std::fabs(s[i]) > 1e-12f) ? (1.0f / s[i]) : 0.0f; break; // vrcp
                case 0x11: d[i] = (s[i] > 1e-12f) ? (1.0f / std::sqrt(s[i])) : 0.0f; break; // vrsq
                case 0x12: d[i] = std::sin(s[i] * PI_HALF); break; // vsin
                case 0x13: d[i] = std::cos(s[i] * PI_HALF); break; // vcos
                case 0x14: d[i] = std::exp2(s[i]); break; // vexp2
                case 0x15: d[i] = (s[i] > 0.0f) ? std::log2(s[i]) : 0.0f; break; // vlog2
                case 0x16: d[i] = (s[i] >= 0.0f) ? std::sqrt(s[i]) : 0.0f; break; // vsqrt
                case 0x17: d[i] = std::asin(std::clamp(s[i], -1.0f, 1.0f)) / PI_HALF; break; // vasin
                default: d[i] = s[i]; break;
            }
            v[id[i]] = d[i];
        }
    } else if (op == 0x3C) { // Matrix operations: vmmul / vtfm2..4 / vhtfm2..4 / vmscl / vcrsp
        uint32_t subop = (w >> 23) & 7u;
        uint32_t ms = ((vs >> 2) & 7u) * 16u;
        uint32_t mt = ((vt >> 2) & 7u) * 16u;
        uint32_t md = ((vd >> 2) & 7u) * 16u;

        if (subop == 0) { // vmmul (vsize x vsize)
            float tmp[16]{};
            for (uint32_t c = 0; c < vsize; ++c) {
                for (uint32_t r = 0; r < vsize; ++r) {
                    float acc = 0.0f;
                    for (uint32_t k = 0; k < vsize; ++k) {
                        acc += v[(ms + r * 4u + k) & 127u] * v[(mt + c * 4u + k) & 127u];
                    }
                    tmp[c * 4u + r] = acc;
                }
            }
            for (uint32_t c = 0; c < vsize; ++c)
                for (uint32_t r = 0; r < vsize; ++r)
                    v[(md + c * 4u + r) & 127u] = tmp[c * 4u + r];
        } else if (subop >= 1 && subop <= 6) { // vhtfm2..4 & vtfm2..4
            bool homog = (subop & 1u) != 0u;
            uint32_t dim = (subop + 1u) / 2u + 1u;
            float res[4]{};
            for (uint32_t r = 0; r < dim; ++r) {
                float acc = 0.0f;
                for (uint32_t k = 0; k < dim; ++k) {
                    float tk = (homog && k + 1 == dim) ? 1.0f : t[k];
                    acc += v[(ms + k * 4u + r) & 127u] * tk;
                }
                res[r] = acc;
            }
            for (uint32_t r = 0; r < dim; ++r) v[id[r]] = res[r];
        } else if (subop == 7) { // vmscl
            uint32_t it_s[4]{};
            decode_vfpu_vec(vt, 1, false, it_s);
            float scale = v[it_s[0]];
            for (uint32_t c = 0; c < vsize; ++c)
                for (uint32_t r = 0; r < vsize; ++r)
                    v[(md + c * 4u + r) & 127u] = v[(ms + c * 4u + r) & 127u] * scale;
        }
    }
}