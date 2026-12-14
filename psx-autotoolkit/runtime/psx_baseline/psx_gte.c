#include "psx_cpu.h"
#include <stdint.h>

static inline int32_t s16_lo(uint32_t v) { return (int16_t)(v & 0xFFFFu); }
static inline int32_t s16_hi(uint32_t v) { return (int16_t)(v >> 16); }
static inline uint16_t u16_lo(uint32_t v) { return (uint16_t)(v & 0xFFFFu); }

static inline int32_t clamp_i32(int64_t v, int32_t lo, int32_t hi) {
    return (v < lo) ? lo : ((v > hi) ? hi : (int32_t)v);
}

static inline int32_t sat_ir(PSXContext* ctx, int idx, int64_t val, int lm) {
    int32_t lo = lm ? 0 : -0x8000;
    int32_t res = clamp_i32(val, lo, 0x7FFF);
    ctx->gte_data[8 + idx] = (uint32_t)(int32_t)(int16_t)res;
    return res;
}

static inline void push_sxy(PSXContext* ctx, int32_t sx, int32_t sy) {
    sx = clamp_i32(sx, -1024, 1023);
    sy = clamp_i32(sy, -1024, 1023);
    ctx->gte_data[12] = ctx->gte_data[13];
    ctx->gte_data[13] = ctx->gte_data[14];
    ctx->gte_data[14] = ((uint32_t)(uint16_t)sy << 16) | (uint16_t)sx;
}

static inline void push_sz(PSXContext* ctx, int64_t sz) {
    uint16_t z = (uint16_t)clamp_i32(sz, 0, 0xFFFF);
    ctx->gte_data[16] = ctx->gte_data[17];
    ctx->gte_data[17] = ctx->gte_data[18];
    ctx->gte_data[18] = ctx->gte_data[19];
    ctx->gte_data[19] = z;
}

static inline void push_rgb(PSXContext* ctx, uint8_t r, uint8_t g, uint8_t b, uint8_t c) {
    ctx->gte_data[20] = ctx->gte_data[21];
    ctx->gte_data[21] = ctx->gte_data[22];
    ctx->gte_data[22] = ((uint32_t)c << 24) | ((uint32_t)b << 16) | ((uint32_t)g << 8) | r;
}

static uint32_t gte_unr_divide(uint32_t h, uint32_t sz3) {
    if (sz3 <= (h >> 1)) return 0x1FFFFu;
    uint64_t num = ((uint64_t)h << 17) + sz3;
    uint32_t q = (uint32_t)(num / ((uint64_t)sz3 * 2u));
    return (q > 0x1FFFFu) ? 0x1FFFFu : q;
}

static void gte_rtps_single(PSXContext* ctx, int v_idx, int sf, int lm, int last) {
    int32_t vx = s16_lo(ctx->gte_data[v_idx * 2]);
    int32_t vy = s16_hi(ctx->gte_data[v_idx * 2]);
    int32_t vz = s16_lo(ctx->gte_data[v_idx * 2 + 1]);

    int32_t r11 = s16_lo(ctx->gte_ctrl[0]), r12 = s16_hi(ctx->gte_ctrl[0]);
    int32_t r13 = s16_lo(ctx->gte_ctrl[1]), r21 = s16_hi(ctx->gte_ctrl[1]);
    int32_t r22 = s16_lo(ctx->gte_ctrl[2]), r23 = s16_hi(ctx->gte_ctrl[2]);
    int32_t r31 = s16_lo(ctx->gte_ctrl[3]), r32 = s16_hi(ctx->gte_ctrl[3]);
    int32_t r33 = s16_lo(ctx->gte_ctrl[4]);

    int64_t tx = (int64_t)(int32_t)ctx->gte_ctrl[5] << 12;
    int64_t ty = (int64_t)(int32_t)ctx->gte_ctrl[6] << 12;
    int64_t tz = (int64_t)(int32_t)ctx->gte_ctrl[7] << 12;

    int32_t shift = sf ? 12 : 0;
    int64_t mac1 = (tx + (int64_t)r11 * vx + (int64_t)r12 * vy + (int64_t)r13 * vz) >> shift;
    int64_t mac2 = (ty + (int64_t)r21 * vx + (int64_t)r22 * vy + (int64_t)r23 * vz) >> shift;
    int64_t mac3 = (tz + (int64_t)r31 * vx + (int64_t)r32 * vy + (int64_t)r33 * vz) >> shift;

    ctx->gte_data[25] = (uint32_t)(int32_t)mac1;
    ctx->gte_data[26] = (uint32_t)(int32_t)mac2;
    ctx->gte_data[27] = (uint32_t)(int32_t)mac3;

    int32_t ir1 = sat_ir(ctx, 1, mac1, lm);
    int32_t ir2 = sat_ir(ctx, 2, mac2, lm);
    sat_ir(ctx, 3, mac3, lm);

    int64_t sz3_raw = mac3 >> (sf ? 0 : 12);
    push_sz(ctx, sz3_raw);
    uint32_t sz3 = ctx->gte_data[19];

    uint32_t h = u16_lo(ctx->gte_ctrl[26]);
    uint32_t div = gte_unr_divide(h, sz3);
    int32_t ofx = (int32_t)ctx->gte_ctrl[24];
    int32_t ofy = (int32_t)ctx->gte_ctrl[25];

    int32_t sx = (int32_t)(((int64_t)ir1 * div + ofx) >> 16);
    int32_t sy = (int32_t)(((int64_t)ir2 * div + ofy) >> 16);
    push_sxy(ctx, sx, sy);

    if (last) {
        int32_t dqa = s16_lo(ctx->gte_ctrl[27]);
        int32_t dqb = (int32_t)ctx->gte_ctrl[28];
        int64_t mac0 = (int64_t)dqb + (int64_t)dqa * div;
        ctx->gte_data[24] = (uint32_t)(int32_t)mac0;
        sat_ir(ctx, 0, mac0 >> 12, 1);
    }
}

static void gte_mvmva(PSXContext* ctx, uint32_t word) {
    int sf = (word >> 19) & 1;
    int mx = (word >> 17) & 3;
    int v  = (word >> 15) & 3;
    int cv = (word >> 13) & 3;
    int lm = (word >> 10) & 1;

    int32_t m11 = 0, m12 = 0, m13 = 0, m21 = 0, m22 = 0, m23 = 0, m31 = 0, m32 = 0, m33 = 0;
    if (mx < 3) {
        int base = mx * 8;
        m11 = s16_lo(ctx->gte_ctrl[base + 0]); m12 = s16_hi(ctx->gte_ctrl[base + 0]);
        m13 = s16_lo(ctx->gte_ctrl[base + 1]); m21 = s16_hi(ctx->gte_ctrl[base + 1]);
        m22 = s16_lo(ctx->gte_ctrl[base + 2]); m23 = s16_hi(ctx->gte_ctrl[base + 2]);
        m31 = s16_lo(ctx->gte_ctrl[base + 3]); m32 = s16_hi(ctx->gte_ctrl[base + 3]);
        m33 = s16_lo(ctx->gte_ctrl[base + 4]);
    }

    int32_t vx = 0, vy = 0, vz = 0;
    if (v < 3) {
        vx = s16_lo(ctx->gte_data[v * 2]);
        vy = s16_hi(ctx->gte_data[v * 2]);
        vz = s16_lo(ctx->gte_data[v * 2 + 1]);
    } else {
        vx = s16_lo(ctx->gte_data[9]);
        vy = s16_lo(ctx->gte_data[10]);
        vz = s16_lo(ctx->gte_data[11]);
    }

    int64_t tx = 0, ty = 0, tz = 0;
    if (cv == 0) {
        tx = (int64_t)(int32_t)ctx->gte_ctrl[5] << 12;
        ty = (int64_t)(int32_t)ctx->gte_ctrl[6] << 12;
        tz = (int64_t)(int32_t)ctx->gte_ctrl[7] << 12;
    } else if (cv == 1) {
        tx = (int64_t)(int32_t)ctx->gte_ctrl[13] << 12;
        ty = (int64_t)(int32_t)ctx->gte_ctrl[14] << 12;
        tz = (int64_t)(int32_t)ctx->gte_ctrl[15] << 12;
    }

    int shift = sf ? 12 : 0;
    int64_t mac1 = (tx + (int64_t)m11 * vx + (int64_t)m12 * vy + (int64_t)m13 * vz) >> shift;
    int64_t mac2 = (ty + (int64_t)m21 * vx + (int64_t)m22 * vy + (int64_t)m23 * vz) >> shift;
    int64_t mac3 = (tz + (int64_t)m31 * vx + (int64_t)m32 * vy + (int64_t)m33 * vz) >> shift;

    ctx->gte_data[25] = (uint32_t)(int32_t)mac1;
    ctx->gte_data[26] = (uint32_t)(int32_t)mac2;
    ctx->gte_data[27] = (uint32_t)(int32_t)mac3;
    sat_ir(ctx, 1, mac1, lm);
    sat_ir(ctx, 2, mac2, lm);
    sat_ir(ctx, 3, mac3, lm);
}

static void gte_ncds_single(PSXContext* ctx, int v_idx, int sf, int lm) {
    // 1. Light matrix * V[v_idx]
    uint32_t llm_cmd = ((uint32_t)sf << 19) | (1u << 17) | ((uint32_t)v_idx << 15) | (3u << 13) | (1u << 10);
    gte_mvmva(ctx, llm_cmd);
    // 2. BK + Color matrix * IR
    uint32_t lcm_cmd = ((uint32_t)sf << 19) | (2u << 17) | (3u << 15) | (1u << 13) | (1u << 10);
    gte_mvmva(ctx, lcm_cmd);

    uint32_t rgbc = ctx->gte_data[6];
    int32_t r = (rgbc & 0xFF) << 4, g = ((rgbc >> 8) & 0xFF) << 4, b = ((rgbc >> 16) & 0xFF) << 4;
    uint8_t code = (uint8_t)(rgbc >> 24);
    int32_t ir0 = s16_lo(ctx->gte_data[8]);
    int32_t ir1 = s16_lo(ctx->gte_data[9]), ir2 = s16_lo(ctx->gte_data[10]), ir3 = s16_lo(ctx->gte_data[11]);

    int64_t rfc = (int64_t)(int32_t)ctx->gte_ctrl[21] << 12;
    int64_t gfc = (int64_t)(int32_t)ctx->gte_ctrl[22] << 12;
    int64_t bfc = (int64_t)(int32_t)ctx->gte_ctrl[23] << 12;

    int shift = sf ? 12 : 0;
    int64_t m1 = ((int64_t)r * ir1 + ir0 * clamp_i32((rfc - (int64_t)r * ir1) >> shift, -0x8000, 0x7FFF)) >> shift;
    int64_t m2 = ((int64_t)g * ir2 + ir0 * clamp_i32((gfc - (int64_t)g * ir2) >> shift, -0x8000, 0x7FFF)) >> shift;
    int64_t m3 = ((int64_t)b * ir3 + ir0 * clamp_i32((bfc - (int64_t)b * ir3) >> shift, -0x8000, 0x7FFF)) >> shift;

    ctx->gte_data[25] = (uint32_t)(int32_t)m1;
    ctx->gte_data[26] = (uint32_t)(int32_t)m2;
    ctx->gte_data[27] = (uint32_t)(int32_t)m3;
    sat_ir(ctx, 1, m1, lm);
    sat_ir(ctx, 2, m2, lm);
    sat_ir(ctx, 3, m3, lm);
    push_rgb(ctx, (uint8_t)clamp_i32(m1 >> 4, 0, 255), (uint8_t)clamp_i32(m2 >> 4, 0, 255), (uint8_t)clamp_i32(m3 >> 4, 0, 255), code);
}

void psx_gte_exec(PSXContext* ctx, uint32_t word) {
    uint32_t fn = word & 0x3Fu;
    int sf = (word >> 19) & 1;
    int lm = (word >> 10) & 1;
    ctx->gte_ctrl[31] = 0;

    switch (fn) {
        case 0x01: gte_rtps_single(ctx, 0, sf, lm, 1); break; // RTPS
        case 0x30: // RTPT
            gte_rtps_single(ctx, 0, sf, lm, 0);
            gte_rtps_single(ctx, 1, sf, lm, 0);
            gte_rtps_single(ctx, 2, sf, lm, 1);
            break;
        case 0x06: { // NCLIP
            int32_t sx0 = s16_lo(ctx->gte_data[12]), sy0 = s16_hi(ctx->gte_data[12]);
            int32_t sx1 = s16_lo(ctx->gte_data[13]), sy1 = s16_hi(ctx->gte_data[13]);
            int32_t sx2 = s16_lo(ctx->gte_data[14]), sy2 = s16_hi(ctx->gte_data[14]);
            int64_t mac0 = (int64_t)sx0 * (sy1 - sy2) + (int64_t)sx1 * (sy2 - sy0) + (int64_t)sx2 * (sy0 - sy1);
            ctx->gte_data[24] = (uint32_t)(int32_t)mac0;
            break;
        }
        case 0x12: gte_mvmva(ctx, word); break; // MVMVA
        case 0x2D: { // AVSZ3
            int32_t zsf3 = s16_lo(ctx->gte_ctrl[29]);
            uint32_t sum = u16_lo(ctx->gte_data[17]) + u16_lo(ctx->gte_data[18]) + u16_lo(ctx->gte_data[19]);
            int64_t mac0 = (int64_t)zsf3 * sum;
            ctx->gte_data[24] = (uint32_t)(int32_t)mac0;
            ctx->gte_data[7]  = (uint16_t)clamp_i32(mac0 >> 12, 0, 0xFFFF);
            break;
        }
        case 0x2E: { // AVSZ4
            int32_t zsf4 = s16_lo(ctx->gte_ctrl[30]);
            uint32_t sum = u16_lo(ctx->gte_data[16]) + u16_lo(ctx->gte_data[17]) + u16_lo(ctx->gte_data[18]) + u16_lo(ctx->gte_data[19]);
            int64_t mac0 = (int64_t)zsf4 * sum;
            ctx->gte_data[24] = (uint32_t)(int32_t)mac0;
            ctx->gte_data[7]  = (uint16_t)clamp_i32(mac0 >> 12, 0, 0xFFFF);
            break;
        }
        case 0x0E: gte_ncds_single(ctx, 0, sf, lm); break; // NCDS
        case 0x2F: // NCDT
            gte_ncds_single(ctx, 0, sf, lm);
            gte_ncds_single(ctx, 1, sf, lm);
            gte_ncds_single(ctx, 2, sf, lm);
            break;
        case 0x28: { // SQR
            int shift = sf ? 12 : 0;
            for (int i = 1; i <= 3; i++) {
                int32_t ir = s16_lo(ctx->gte_data[8 + i]);
                int64_t m = ((int64_t)ir * ir) >> shift;
                ctx->gte_data[24 + i] = (uint32_t)(int32_t)m;
                sat_ir(ctx, i, m, lm);
            }
            break;
        }
        default:
            break;
    }
}
