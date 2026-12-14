#pragma once
#include <cstdint>
#include <cstdio>
#include <map>
#include <algorithm>

namespace ps2 {

struct RenderAuditPrimStat {
    uint64_t total = 0, on_screen = 0, off_screen = 0, zero_rgb = 0, zero_alpha = 0;
    uint32_t sample_fbp = 0;
    uint64_t sample_test = 0, sample_alpha = 0, sample_tex0 = 0;
    float min_x = 1e9f, max_x = -1e9f, min_y = 1e9f, max_y = -1e9f, min_z = 1e9f, max_z = -1e9f;
};

struct RenderAuditStage {
    const char* name;
    uint64_t swaps = 0, empty_swaps = 0, dispfb1 = 0, dispfb2 = 0, other_swaps = 0;
    std::map<uint32_t, RenderAuditPrimStat> prims;
};

class RenderAudit {
public:
    static RenderAudit& instance() {
        static RenderAudit inst;
        return inst;
    }

    void record_swap(uint32_t swap_idx, uint32_t reg, uint32_t delta_prims) {
        RenderAuditStage& st = stages_[stage_for_swap(swap_idx)];
        ++st.swaps;
        if (delta_prims <= 4u) ++st.empty_swaps;
        if (reg == 0x0070u) ++st.dispfb1;
        else if (reg == 0x0090u) ++st.dispfb2;
        else ++st.other_swaps;
    }

    void record_prim(uint32_t swap_idx, uint32_t prim_byte, uint32_t fbp,
                     uint64_t tst, uint64_t alp, uint64_t tex0,
                     float x0, float y0, float z0, float x1, float y1, float z1,
                     uint8_t r, uint8_t g, uint8_t b, uint8_t a) {
        RenderAuditPrimStat& ps = stages_[stage_for_swap(swap_idx)].prims[prim_byte];
        if (ps.total == 0) {
            ps.sample_fbp = fbp; ps.sample_test = tst; ps.sample_alpha = alp; ps.sample_tex0 = tex0;
        }
        ++ps.total;
        const bool on = (x0 >= -16.0f && x0 <= 656.0f && y0 >= -16.0f && y0 <= 464.0f) ||
                        (x1 >= -16.0f && x1 <= 656.0f && y1 >= -16.0f && y1 <= 464.0f);
        if (on) ++ps.on_screen; else ++ps.off_screen;
        if (!r && !g && !b) ++ps.zero_rgb;
        if (!a) ++ps.zero_alpha;
        ps.min_x = (std::min)(ps.min_x, (std::min)(x0, x1));
        ps.max_x = (std::max)(ps.max_x, (std::max)(x0, x1));
        ps.min_y = (std::min)(ps.min_y, (std::min)(y0, y1));
        ps.max_y = (std::max)(ps.max_y, (std::max)(y0, y1));
        ps.min_z = (std::min)(ps.min_z, (std::min)(z0, z1));
        ps.max_z = (std::max)(ps.max_z, (std::max)(z0, z1));
    }

    void write_report(const char* path = "render_audit.txt") const {
        FILE* f = std::fopen(path, "w");
        if (!f) return;
        std::fprintf(f, "====================================================================\n");
        std::fprintf(f, "  PS2 STATIC RECOMP - AUTOMATED GS RENDER AUDIT REPORT\n");
        std::fprintf(f, "====================================================================\n\n");
        for (int i = 0; i < 4; ++i) {
            const RenderAuditStage& st = stages_[i];
            std::fprintf(f, "--- STAGE %d: %s ---\n", i + 1, st.name);
            std::fprintf(f, "Total Swaps: %llu | Empty/Clear-Only (<=4 prims, FLICKER): %llu (%.1f%%)\n",
                (unsigned long long)st.swaps, (unsigned long long)st.empty_swaps,
                st.swaps ? (100.0 * st.empty_swaps / st.swaps) : 0.0);
            std::fprintf(f, "Triggers: DISPFB1(0x70)=%llu | DISPFB2(0x90)=%llu | Other=%llu\n",
                (unsigned long long)st.dispfb1, (unsigned long long)st.dispfb2, (unsigned long long)st.other_swaps);
            for (const auto& kv : st.prims) {
                const uint32_t pb = kv.first;
                const RenderAuditPrimStat& ps = kv.second;
                std::fprintf(f, "  PRIM=0x%02X (type=%u tme=%u abe=%u) tot=%llu on=%llu off=%llu zeroRGB=%llu zeroA=%llu fbp=0x%X zte=%u ztst=%u tbp=0x%X psm=0x%02X X=[%.0f..%.0f] Y=[%.0f..%.0f] Z=[%.2f..%.2f]\n",
                    pb, pb & 7u, (pb >> 4) & 1u, (pb >> 6) & 1u,
                    (unsigned long long)ps.total, (unsigned long long)ps.on_screen, (unsigned long long)ps.off_screen,
                    (unsigned long long)ps.zero_rgb, (unsigned long long)ps.zero_alpha,
                    ps.sample_fbp, (unsigned)((ps.sample_test >> 16) & 1u), (unsigned)((ps.sample_test >> 17) & 3u),
                    (unsigned)(ps.sample_tex0 & 0x3FFFu), (unsigned)((ps.sample_tex0 >> 20) & 0x3Fu),
                    ps.min_x, ps.max_x, ps.min_y, ps.max_y, ps.min_z, ps.max_z);
            }
            std::fprintf(f, "\n");
        }
        std::fprintf(f, "=== AUTOMATED ROOT-CAUSE SUMMARY ===\n");
        for (int i = 0; i < 4; ++i) {
            const RenderAuditStage& st = stages_[i];
            if (st.empty_swaps > 5) {
                std::fprintf(f, "[FLICKER] %s has %llu empty/clear-only swaps (SwapBuffers firing mid-frame).\n",
                    st.name, (unsigned long long)st.empty_swaps);
            }
            for (const auto& kv : st.prims) {
                const RenderAuditPrimStat& ps = kv.second;
                if (ps.total > 50 && ps.on_screen == 0) {
                    std::fprintf(f, "[OFFSCREEN] %s PRIM=0x%02X drew %llu prims 100%% off-screen (X=[%.0f..%.0f], Y=[%.0f..%.0f]).\n",
                        st.name, kv.first, (unsigned long long)ps.total, ps.min_x, ps.max_x, ps.min_y, ps.max_y);
                }
                if (ps.total > 50 && ps.zero_rgb == ps.total && ((kv.first >> 4) & 1u)) {
                    std::fprintf(f, "[BLACK_MOD] %s PRIM=0x%02X has 100%% RGB=(0,0,0) with TME=1 -> modulates texture black.\n",
                        st.name, kv.first);
                }
            }
        }
        std::fclose(f);
    }

private:
    RenderAuditStage stages_[4] = {
        {"BOOT (swap 0..59)"},
        {"EARLY/MENU (swap 60..299)"},
        {"LOADING (swap 300..899)"},
        {"GAMEPLAY (swap 900+)"}
    };
    static int stage_for_swap(uint32_t sw) {
        if (sw < 60u) return 0;
        if (sw < 300u) return 1;
        if (sw < 900u) return 2;
        return 3;
    }
};

} // namespace ps2
