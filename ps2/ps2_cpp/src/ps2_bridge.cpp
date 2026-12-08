#define WIN32_LEAN_AND_MEAN
#include <winsock2.h>
#include <windows.h>
#include <cstdio>
#include <cstring>
#include <string>
#include <vector>
#include <unordered_map>
#include <thread>
#include "ps2_bridge.h"
#include "ps2_memory_bus.hpp"
#include "ps2_dmac_vif.hpp"
#include "ps2_gs.hpp"
#include "ps2_ee_kernel.hpp"
#include "ps2_iop_devices.hpp"
#include "ps2_network.hpp"

extern "C" {
    typedef union { uint64_t u64[2]; int64_t s64[2]; uint32_t u32[4]; int32_t s32[4]; float f32[4]; } ps2_reg128_t;
    typedef struct { ps2_reg128_t r[32]; uint64_t hi, lo, hi1, lo1; float fpr[32]; uint32_t fcr31, pc, sa; } ps2_cpu_t;
    extern ps2_cpu_t g_ee;
    extern uint8_t* g_ee_ram;
    extern volatile uint32_t g_last_call_pc;
    extern void ps2_fire_vblank_handlers(void);
    void ps2_ee_call(uint32_t addr);
    void ps2_sif_dma_transfer(uint32_t madr, uint32_t qwc, uint32_t tadr, uint32_t chcr);
}

namespace {
struct Ps2System {
    ps2::MemoryBus           bus;
    ps2::GraphicsSynthesizer gs;
    ps2::DmacController      dmac{bus};
    ps2::EeKernel            kernel;
    ps2::IopDevices          iop;
    ps2::NetworkAdapter      net;
    std::unordered_map<uint32_t, uint32_t> bound_rpcs;
    uint32_t                 iop_bump = 0x00100000u;
    bool                     initialized = false;

    void ensure_init() {
        if (initialized) return;
        initialized = true;
        g_ee_ram = bus.main_ram();
        bus.set_mmio_handlers(
            [this](uint32_t addr) -> uint32_t {
                if (addr >= 0x12000000u && addr < 0x12002000u) return gs.read_priv(addr);
                if (addr >= 0x10008000u && addr < 0x1000F000u) return dmac.read_reg(addr);
                return kernel.read_timer_or_intc(addr);
            },
            [this](uint32_t addr, uint32_t val) {
                if (addr >= 0x12000000u && addr < 0x12002000u) { gs.write_priv(addr, val); return; }
                if (addr >= 0x10008000u && addr < 0x1000F000u) {
                    if ((addr & 0xFFu) == 0x00u && (val & 0x100u)) {
                        const uint32_t base = addr & 0xFFFFFF00u;
                        int ch = -1;
                        if (base == 0x10008000u) ch = 0;
                        else if (base == 0x10009000u) ch = 1;
                        else if (base == 0x1000A000u) ch = 2;
                        else if (base == 0x1000C000u) ch = 5;
                        else if (base == 0x1000C400u) ch = 6;
                        if (ch >= 0) { static uint32_t dk=0; if (++dk <= 20) { std::fprintf(stderr, "[dmac-kick] ch=%d madr=0x%08X qwc=0x%X tadr=0x%08X chcr=0x%08X\n", ch, bus.read32(base+0x10u), bus.read32(base+0x20u), bus.read32(base+0x30u), val); std::fflush(stderr); } dmac.execute_channel(ch, bus.read32(base + 0x10u), bus.read32(base + 0x20u), bus.read32(base + 0x30u), val); }
                    }
                    dmac.write_reg(addr, val);
                    return;
                }
                kernel.write_timer_or_intc(addr, val);
            }
        );
        dmac.set_gif_sink([this](const uint8_t* data, uint32_t qwc) { gs.submit_gif_packet(data, qwc); });
        dmac.set_sif_sink([](uint32_t m, uint32_t q, uint32_t t, uint32_t c) { ps2_sif_dma_transfer(m, q, t, c); });
    }
};

Ps2System& sys() {
    static Ps2System s;
    s.ensure_init();
    return s;
}
} // namespace

extern "C" {

uint8_t* ps2_cpp_get_ram(void) { return sys().bus.main_ram(); }

void ps2_cpp_boot_init(const char* iso_path, const char* title, int w, int h, int fullscreen) {
    auto& s = sys();
    s.net.init();
    if (iso_path && *iso_path) s.iop.open_iso(iso_path);
    s.gs.init_window(title, w, h, fullscreen != 0); static bool wd=false; if (!wd) { wd=true; std::thread([](){ for(int i=1;i<=10;++i){ Sleep(1000); std::fprintf(stderr, "[wd %ds] last_pc=0x%08X ra=0x%08X sp=0x%08X gif=%u prims=%u\n", i, g_last_call_pc, g_ee.r[31].u32[0], g_ee.r[29].u32[0], ps2_cpp_gif_packets(), ps2_cpp_prims_drawn()); std::fflush(stderr); } }).detach(); }
}

void ps2_cpp_tick_frame(void) {
    auto& s = sys();
    s.kernel.fire_vblank([](uint32_t pc, uint32_t arg) {
        g_ee.r[4].u64[0] = arg;
        ps2_ee_call(pc);
    });
    s.gs.pump_frame();
}

void     ps2_host_pump_frame(void) { static uint32_t hp=0; ps2_fire_vblank_handlers(); sys().gs.pump_frame(); }
void*    ps2_ptr(uint32_t addr) { return sys().bus.translate(addr); }
uint8_t  ps2_rd8(uint32_t addr) { return sys().bus.read8(addr); }
uint16_t ps2_rd16(uint32_t addr) { return sys().bus.read16(addr); }
uint32_t ps2_rd32(uint32_t addr) { return sys().bus.read32(addr); }
uint64_t ps2_rd64(uint32_t addr) { return sys().bus.read64(addr); }
void     ps2_wr8(uint32_t addr, uint8_t v) { sys().bus.write8(addr, v); }
void     ps2_wr16(uint32_t addr, uint16_t v) { sys().bus.write16(addr, v); }
void     ps2_wr32(uint32_t addr, uint32_t v) { sys().bus.write32(addr, v); }
void     ps2_wr64(uint32_t addr, uint64_t v) { sys().bus.write64(addr, v); }
uint32_t ps2_cpp_iso_read_sectors(uint32_t lba, uint32_t sectors, void* dst) { return sys().iop.iso_read_sectors(lba, sectors, dst); }
uint32_t ps2_cpp_gif_packets(void) { return sys().gs.packets_processed(); }
uint32_t ps2_cpp_prims_drawn(void) { return sys().gs.primitives_drawn(); }

void ps2_sdk_hle_dispatch(int lib_id, int ord_idx) {
    auto& s = sys();
    const uint32_t a0 = g_ee.r[4].u32[0], a1 = g_ee.r[5].u32[0], a2 = g_ee.r[6].u32[0];
    static uint8_t seen_hle[32][64]; if (lib_id < 32 && ord_idx < 64 && !seen_hle[lib_id][ord_idx]) { seen_hle[lib_id][ord_idx] = 1; std::fprintf(stderr, "[hle-first] lib=%d ord=%d (a0=0x%08X a1=0x%08X)\n", lib_id, ord_idx, a0, a1); std::fflush(stderr); } switch (lib_id) {
        case 1:
                        g_ee.r[2].u64[0] = (ord_idx == 2) ? 1 : 0;
            break;
        case 2:
            if (ord_idx == 2 || ord_idx == 3) { static uint32_t vs=0; ps2_cpp_tick_frame(); if ((++vs % 60u) == 1u) { std::fprintf(stderr, "[vsync] count=%u last_pc=0x%08X gif=%u prims=%u\n", vs, g_last_call_pc, ps2_cpp_gif_packets(), ps2_cpp_prims_drawn()); std::fflush(stderr); } Sleep(16); }
            else if ((ord_idx == 8 || ord_idx == 9) && a0 && ps2_ptr(a0)) s.gs.submit_gif_packet(static_cast<const uint8_t*>(ps2_ptr(a0)), 6);
            g_ee.r[2].u64[0] = 0;
            break;
        case 3:
            if ((ord_idx == 3 || ord_idx == 4) && a0 && ps2_ptr(a0) && a1 && ps2_ptr(a1) && a2 > 0) {
                const uint32_t ch = ps2_rd32(a0);
                if (ch == 0x10009000u) s.dmac.process_vif1_packet(static_cast<const uint8_t*>(ps2_ptr(a1)), a2);
                else if (ch == 0x1000A000u) s.gs.submit_gif_packet(static_cast<const uint8_t*>(ps2_ptr(a1)), a2);
            }
            g_ee.r[2].u64[0] = 0;
            break;
        case 4:
            if (ord_idx == 2) g_ee.r[2].u64[0] = 2;
            else if (ord_idx == 3) g_ee.r[2].u64[0] = 0x14;
            else if (ord_idx == 6 || ord_idx == 7) {
                uint32_t lba = 0, sz = 0;
                const char* p = static_cast<const char*>(ps2_ptr(a1));
                const bool ok = p && s.iop.iso_lookup(p, lba, sz);
                if (ok && a0 && ps2_ptr(a0)) { ps2_wr32(a0, lba); ps2_wr32(a0 + 4, sz); }
                g_ee.r[2].u64[0] = ok ? 1 : 0;
            } else if (ord_idx == 8 || ord_idx == 9) {
                if (a2 && ps2_ptr(a2)) s.iop.iso_read_sectors(a0, a1, ps2_ptr(a2));
                g_ee.r[2].u64[0] = 1;
            } else g_ee.r[2].u64[0] = (ord_idx == 10 || ord_idx == 5) ? 0 : 1;
            break;
        case 5:
            if (ord_idx == 1 || ord_idx == 2) {
                const char* p = static_cast<const char*>(ps2_ptr(a0));
                int fd = p ? s.iop.file_open(p, static_cast<int>(a1)) : -1; std::fprintf(stderr, "[fileio] open(\"%s\", %u) -> %d\n", p ? p : "NULL", a1, fd); std::fflush(stderr); g_ee.r[2].u64[0] = fd;
            } else if (ord_idx == 3) g_ee.r[2].u64[0] = s.iop.file_close(static_cast<int>(a0));
            else if (ord_idx == 4) g_ee.r[2].u64[0] = s.iop.file_read(static_cast<int>(a0), ps2_ptr(a1), a2);
            else if (ord_idx == 5) g_ee.r[2].u64[0] = s.iop.file_write(static_cast<int>(a0), ps2_ptr(a1), a2);
            else if (ord_idx == 6) g_ee.r[2].u64[0] = s.iop.file_seek(static_cast<int>(a0), static_cast<int32_t>(a1), static_cast<int>(a2));
            else if (ord_idx == 13 || ord_idx == 10 || ord_idx == 11 || ord_idx == 21) {
                static uint32_t ee_heap = 0x01DE0000u;
                uint32_t align = (ord_idx == 21 && a0 >= 16u) ? a0 : 64u;
                uint32_t sz = (ord_idx == 10) ? (a0 * a1) : ((ord_idx == 11 || ord_idx == 21) ? a1 : a0);
                if (sz == 0u) sz = 64u;
                ee_heap = (ee_heap + align - 1u) & ~(align - 1u);
                uint32_t ptr = ee_heap;
                ee_heap = (ee_heap + sz + 63u) & ~63u;
                if (void* p = ps2_ptr(ptr)) {
                    if (ord_idx == 11 && a0 && ps2_ptr(a0)) std::memcpy(p, ps2_ptr(a0), sz);
                    else std::memset(p, 0, sz);
                }
                g_ee.r[2].u64[0] = ptr;
            } else if (ord_idx == 14) {
                g_ee.r[2].u64[0] = 0;
            } else g_ee.r[2].u64[0] = 0;
            break;
        case 6:
            if ((ord_idx == 4 || ord_idx == 5) && a2 && ps2_ptr(a2)) { s.iop.poll_pad(static_cast<int>(a0), static_cast<uint8_t*>(ps2_ptr(a2))); g_ee.r[2].u64[0] = 32; }
            else if (ord_idx == 6) g_ee.r[2].u64[0] = (a0 == 0 && a1 == 0) ? 6 : 0;
            else g_ee.r[2].u64[0] = 1;
            break;
        case 7:
            if (ord_idx == 0) s.iop.init_audio();
            else if (a1 && ps2_ptr(a1)) s.iop.submit_audio_pcm(ps2_ptr(a1), a2);
            g_ee.r[2].u64[0] = 0;
            break;
        case 10: case 11: case 12: case 13: case 14: if (lib_id == 12 && ord_idx == 22) { const uint32_t info = 0x001E0000u; std::memset(ps2_ptr(info), 0, 256); ps2_wr32(info + 8u, 0u); ps2_wr32(info + 12u, 1u); g_ee.r[2].u64[0] = info; break; }
            s.net.init();
            if (lib_id == 10 && ord_idx == 9) {
            static uint64_t t0 = 0;
            uint64_t now = GetTickCount64();
            if (!t0) t0 = now;
            uint64_t ee_ticks = (now - t0 + 16ULL) * 147456ULL;
            if (a0 >= 0x00100000u && a0 < 0x02000000u) {
                ps2_wr32(a0 + 0u, (uint32_t)(ee_ticks & 0xFFFFFFFFULL));
                ps2_wr32(a0 + 4u, (uint32_t)(ee_ticks >> 32));
            }
            g_ee.r[2].u64[0] = ee_ticks;
            break;
        }
        if (lib_id == 10 && ord_idx == 11) {
            if (a0 >= 0x00100000u && a0 < 0x02000000u) ps2_wr32(a0, 0x00100000u);
            if (a1 >= 0x00100000u && a1 < 0x02000000u) ps2_wr32(a1, 0x01300000u);
            g_ee.r[2].u64[0] = 0; break;
        }
        if (lib_id == 10 && ord_idx == 8 && a1 >= 0x00800000u) {
            static bool main_heap_given = false;
            if (!main_heap_given) { main_heap_given = true; g_ee.r[2].u64[0] = 0x00F00000u; break; }
        }
            if (lib_id == 10 && ord_idx == 0) g_ee.r[2].u64[0] = s.net.sock_create(static_cast<int>(a0), static_cast<int>(a1), static_cast<int>(a2));
            else if (lib_id == 10 && ord_idx == 1) g_ee.r[2].u64[0] = s.net.sock_close(static_cast<int>(a0));
            else if (lib_id == 10 && ord_idx == 4 && a1 && ps2_ptr(a1)) {
                const uint8_t* sa = static_cast<const uint8_t*>(ps2_ptr(a1));
                uint16_t port = 0; uint32_t ip = 0;
                std::memcpy(&port, sa + 2, 2); std::memcpy(&ip, sa + 4, 4);
                g_ee.r[2].u64[0] = s.net.sock_connect(static_cast<int>(a0), ip, port);
            } else if (lib_id == 10 && ord_idx == 5) g_ee.r[2].u64[0] = s.net.sock_send(static_cast<int>(a0), ps2_ptr(a1), static_cast<int>(a2));
            else if (lib_id == 10 && ord_idx == 6) g_ee.r[2].u64[0] = s.net.sock_recv(static_cast<int>(a0), ps2_ptr(a1), static_cast<int>(a2));
            else if (ord_idx == 13 || ord_idx == 10 || ord_idx == 11 || ord_idx == 21) {
                static uint32_t ee_heap = 0x01DE0000u;
                uint32_t align = (ord_idx == 21 && a0 >= 16u) ? a0 : 64u;
                uint32_t sz = (ord_idx == 10) ? (a0 * a1) : ((ord_idx == 11 || ord_idx == 21) ? a1 : a0);
                if (sz == 0u) sz = 64u;
                ee_heap = (ee_heap + align - 1u) & ~(align - 1u);
                uint32_t ptr = ee_heap;
                ee_heap = (ee_heap + sz + 63u) & ~63u;
                if (void* p = ps2_ptr(ptr)) {
                    if (ord_idx == 11 && a0 && ps2_ptr(a0)) std::memcpy(p, ps2_ptr(a0), sz);
                    else std::memset(p, 0, sz);
                }
                g_ee.r[2].u64[0] = ptr;
            } else if (ord_idx == 14) {
                g_ee.r[2].u64[0] = 0;
            } else g_ee.r[2].u64[0] = 0;
            break;
        default:
            g_ee.r[2].u64[0] = 0;
            break;
    }
}

static void bind_rpc_client(Ps2System& s, uint32_t cd, uint32_t sid) {
    if (cd && ps2_ptr(cd)) {
        const uint32_t srv = 0x88000000u | (sid & 0xFFFFu);
        ps2_wr32(cd + 0x20u, srv);
        ps2_wr32(cd + 0x24u, srv);
        ps2_wr32(cd + 0x28u, sid);
        s.bound_rpcs[cd] = sid;
        std::fprintf(stderr, "[sif-bind] cd=0x%08X sid=0x%08X\n", cd, sid);
        std::fflush(stderr);
    }
}

void ps2_hle_sif_dma_packet(uint32_t src, uint32_t sz) {
    if (!src || sz < 16u || !ps2_ptr(src)) return;
    auto& s = sys();
    const uint32_t cid = ps2_rd32(src + 8u);
    if (cid == 0x80000000u || cid == 0x80000002u || cid == 0x80000003u) {
        ps2_wr32(0x001DE6C0u, 0x00081000u);
        if (cid == 0x80000002u && sz >= 24u) {
            const uint32_t idx = ps2_rd32(src + 16u), val = ps2_rd32(src + 20u);
            if (idx < 32u) ps2_wr32(0x001DE6C0u + idx * 4u, val);
        }
    } else if (cid == 0x80000009u && sz >= 36u) {
        bind_rpc_client(s, ps2_rd32(src + 28u), ps2_rd32(src + 32u));
    }
}

void ps2_hle_sif_init_rpc(void)       { g_ee.r[2].u64[0] = 0; }
void ps2_hle_sif_check_stat_rpc(void) { g_ee.r[2].u64[0] = 0; }
void ps2_hle_sif_register_rpc(void)   { g_ee.r[2].u64[0] = 0; }
void ps2_hle_sif_set_rpc_queue(void)  { g_ee.r[2].u64[0] = 0; }
void ps2_hle_sif_rpc_loop(void)       { g_ee.r[2].u64[0] = 0; }

void ps2_hle_sif_bind_rpc(void) {
    auto& s = sys();
    bind_rpc_client(s, g_ee.r[4].u32[0], g_ee.r[5].u32[0]);
    g_ee.r[2].u64[0] = 0;
}

void ps2_hle_sif_call_rpc(void) {
    auto& s = sys();
    const uint32_t cd   = g_ee.r[4].u32[0];
    const uint32_t fn   = g_ee.r[5].u32[0];
    const uint32_t sbuf = g_ee.r[7].u32[0];
    const uint32_t ssz  = g_ee.r[8].u32[0];
    const uint32_t rbuf = g_ee.r[9].u32[0];
    const uint32_t rsz  = g_ee.r[10].u32[0];
    const uint32_t efn  = g_ee.r[11].u32[0];
    const uint32_t earg = (g_ee.r[29].u32[0] && ps2_ptr(g_ee.r[29].u32[0])) ? ps2_rd32(g_ee.r[29].u32[0]) : 0u;
    (void)ssz;

    auto it = s.bound_rpcs.find(cd);
    const uint32_t sid = (it != s.bound_rpcs.end()) ? it->second : 0u;

    if (rbuf && ps2_ptr(rbuf)) {
        std::memset(ps2_ptr(rbuf), 0, rsz ? rsz : 16u);
    }

    if (sid == 0x90000200u) {
        if (fn < 1024u) {
            const uint32_t req = (sbuf && ps2_ptr(sbuf)) ? ps2_rd32(sbuf) : 0x10000u;
            const uint32_t ptr = s.iop_bump;
            s.iop_bump = (s.iop_bump + (req ? req : 0x10000u) + 63u) & ~63u;
            if (rbuf && rsz >= 4u && ps2_ptr(rbuf)) ps2_wr32(rbuf, ptr);
        } else if (fn == 1024u && sbuf && ps2_ptr(sbuf)) {
            const uint32_t lba = ps2_rd32(sbuf + 4u);
            const uint32_t fd = s.iop.stream_open(lba);
            if (rbuf && rsz >= 4u && ps2_ptr(rbuf)) ps2_wr32(rbuf, fd);
            std::fprintf(stderr, "[iso-open] fd=%u lba=0x%X\n", fd, lba);
            std::fflush(stderr);
        } else if (fn == 1025u && sbuf && ps2_ptr(sbuf)) {
            const uint32_t fd = ps2_rd32(sbuf + 0u);
            s.iop.stream_close(fd);
            if (rbuf && rsz >= 4u && ps2_ptr(rbuf)) ps2_wr32(rbuf, 0u);
        } else if (fn == 1034u && sbuf && ps2_ptr(sbuf)) {
            const uint32_t fd  = ps2_rd32(sbuf + 0u);
            const uint32_t dst = ps2_rd32(sbuf + 4u);
            const uint32_t len = ps2_rd32(sbuf + 8u);
            void* dp = dst ? ps2_ptr(dst) : nullptr;
            const uint32_t got = (dp && len) ? s.iop.stream_read(fd, dp, len) : 0u;
            static uint32_t read_cnt = 0;
            if (++read_cnt <= 30 || got != len) {
                std::fprintf(stderr, "[iso-read #%u] fd=%u dst=0x%08X len=0x%X got=0x%X\n", read_cnt, fd, dst, len, got);
                std::fflush(stderr);
            }
            if (rbuf && rsz >= 4u && ps2_ptr(rbuf)) ps2_wr32(rbuf, got ? got : len);
        } else {
            static uint32_t seen_fn_cnt = 0;
            if (seen_fn_cnt < 32) {
                ++seen_fn_cnt;
                std::fprintf(stderr, "[rpc-90000200] fn=%u sbuf=0x%08X ssz=%u rbuf=0x%08X rsz=%u\n", fn, sbuf, ssz, rbuf, rsz);
                std::fflush(stderr);
            }
            if (rbuf && rsz == 4u && ps2_ptr(rbuf)) ps2_wr32(rbuf, 1u);
        }
    } else if (sid == 0x80000006u) {
        if (rbuf && rsz >= 4u && ps2_ptr(rbuf)) {
            if (fn == 0xFFu) std::memcpy(ps2_ptr(rbuf), "3000", 4);
            else ps2_wr32(rbuf, 1u);
        }
    } else if (sid == 0x80000592u || sid == 0x80000593u || sid == 0x80000595u) {
        if (fn == 0x01u && sbuf && ps2_ptr(sbuf)) {
            const uint32_t lsn = ps2_rd32(sbuf + 0u), secs = ps2_rd32(sbuf + 4u), dst = ps2_rd32(sbuf + 8u);
            if (dst && ps2_ptr(dst)) s.iop.iso_read_sectors(lsn, secs, ps2_ptr(dst));
            if (rbuf && rsz >= 4u && ps2_ptr(rbuf)) ps2_wr32(rbuf, 1u);
        } else if (fn == 0x05u || fn == 0x06u) {
            const char* path = (sbuf && ps2_ptr(sbuf)) ? static_cast<const char*>(ps2_ptr(sbuf + 36u)) : nullptr;
            if (!path || !path[0]) path = (sbuf && ps2_ptr(sbuf)) ? static_cast<const char*>(ps2_ptr(sbuf + 8u)) : nullptr;
            uint32_t lba = 0, sz = 0;
            const bool ok = path && s.iop.iso_lookup(path, lba, sz);
            std::fprintf(stderr, "[cdvd] SearchFile(%s) -> %s (lba=%u, sz=%u)\n", path ? path : "", ok ? "FOUND" : "MISS", lba, sz);
            std::fflush(stderr);
            if (rbuf && rsz >= 16u && ps2_ptr(rbuf)) {
                ps2_wr32(rbuf + 0u, ok ? 1u : 0u);
                ps2_wr32(rbuf + 4u, lba);
                ps2_wr32(rbuf + 8u, sz);
            }
        } else {
            if (rbuf && rsz >= 4u && ps2_ptr(rbuf)) ps2_wr32(rbuf, 1u);
        }
    } else if (sid == 0x80000001u || sid == 0x80000003u) {
        if (fn == 0x00u && sbuf && ps2_ptr(sbuf)) {
            const char* path = static_cast<const char*>(ps2_ptr(sbuf + 4u));
            const int fd = path ? s.iop.file_open(path, 1) : -1;
            std::fprintf(stderr, "[fio] open(%s) -> fd=%d\n", path ? path : "", fd);
            std::fflush(stderr);
            if (rbuf && rsz >= 4u && ps2_ptr(rbuf)) ps2_wr32(rbuf, static_cast<uint32_t>(fd));
        } else if (fn == 0x01u && sbuf && ps2_ptr(sbuf)) {
            s.iop.file_close(static_cast<int>(ps2_rd32(sbuf + 0u)));
            if (rbuf && rsz >= 4u && ps2_ptr(rbuf)) ps2_wr32(rbuf, 0u);
        } else if (fn == 0x02u && sbuf && ps2_ptr(sbuf)) {
            const int fd = static_cast<int>(ps2_rd32(sbuf + 0u));
            const uint32_t dst = ps2_rd32(sbuf + 4u), len = ps2_rd32(sbuf + 8u);
            const uint32_t got = (dst && ps2_ptr(dst)) ? s.iop.file_read(fd, ps2_ptr(dst), len) : 0u;
            if (rbuf && rsz >= 4u && ps2_ptr(rbuf)) ps2_wr32(rbuf, got);
        } else if (fn == 0x04u && sbuf && ps2_ptr(sbuf)) {
            const int fd = static_cast<int>(ps2_rd32(sbuf + 0u));
            const int32_t off = static_cast<int32_t>(ps2_rd32(sbuf + 4u));
            const int whence = static_cast<int>(ps2_rd32(sbuf + 8u));
            const uint32_t pos = s.iop.file_seek(fd, off, whence);
            if (rbuf && rsz >= 4u && ps2_ptr(rbuf)) ps2_wr32(rbuf, pos);
        } else {
            if (rbuf && rsz >= 4u && ps2_ptr(rbuf)) ps2_wr32(rbuf, 0u);
        }
    } else {
        static uint32_t other_cnt = 0;
        if (other_cnt < 32) {
            ++other_cnt;
            std::fprintf(stderr, "[rpc-other] cd=0x%08X sid=0x%08X fn=0x%X ssz=%u rsz=%u efn=0x%08X\n", cd, sid, fn, ssz, rsz, efn);
            std::fflush(stderr);
        }
        if (rbuf && rsz >= 4u && ps2_ptr(rbuf)) ps2_wr32(rbuf, 1u);
    }

    if (efn >= 0x00100000u && efn < 0x02000000u) {
        g_ee.r[4].u64[0] = earg;
        ps2_ee_call(efn);
    }
    g_ee.r[2].u64[0] = 0;
}



ps2_reg128_t ps2_rd128(uint32_t addr) {
    ps2_reg128_t r{};
    if (void* p = ps2_ptr(addr)) std::memcpy(&r, p, 16);
    return r;
}

void ps2_wr128(uint32_t addr, ps2_reg128_t v) {
    if ((addr >= 0x10000000u && addr < 0x10010000u) || (addr >= 0x12000000u && addr < 0x12002000u)) {
        ps2_wr32(addr + 0u, v.u32[0]); ps2_wr32(addr + 4u, v.u32[1]);
        ps2_wr32(addr + 8u, v.u32[2]); ps2_wr32(addr + 12u, v.u32[3]);
        return;
    }
    if (void* p = ps2_ptr(addr)) std::memcpy(p, &v, 16);
}

void ps2_gif_parse_packet(const uint8_t* data, uint32_t qwc) {
    sys().gs.submit_gif_packet(data, qwc);
}


int ps2_cpp_load_erx_from_iso(const char* host_erx_path) {
    auto& s = sys();
    FILE* f = std::fopen(host_erx_path, "rb");
    if (!f) return -1;
    std::fseek(f, 0, SEEK_END);
    long sz = std::ftell(f);
    std::fseek(f, 0, SEEK_SET);
    if (sz < 64) { std::fclose(f); return -1; }
    std::vector<uint8_t> elf(static_cast<size_t>(sz));
    std::fread(elf.data(), 1, elf.size(), f);
    std::fclose(f);

    uint32_t phoff = 0; uint16_t phentsize = 0, phnum = 0;
    std::memcpy(&phoff, elf.data() + 28, 4);
    std::memcpy(&phentsize, elf.data() + 42, 2);
    std::memcpy(&phnum, elf.data() + 44, 2);
    for (uint16_t i = 0; i < phnum; ++i) {
        const uint8_t* ph = elf.data() + phoff + i * phentsize;
        uint32_t ptype = 0, poff = 0, pvaddr = 0, pfilesz = 0, pmemsz = 0;
        std::memcpy(&ptype, ph + 0, 4); std::memcpy(&poff, ph + 4, 4);
        std::memcpy(&pvaddr, ph + 8, 4); std::memcpy(&pfilesz, ph + 16, 4); std::memcpy(&pmemsz, ph + 20, 4);
        if (ptype == 1u && pmemsz > 0) {
            if (uint8_t* dst = s.bus.translate(pvaddr + 0x00300000u)) {
                std::memset(dst, 0, pmemsz);
                if (pfilesz > 0 && poff + pfilesz <= elf.size()) std::memcpy(dst, elf.data() + poff, pfilesz);
            }
        }
    }
    uint32_t shoff = 0; uint16_t shentsize = 0, shnum = 0;
    std::memcpy(&shoff, elf.data() + 32, 4);
    std::memcpy(&shentsize, elf.data() + 46, 2);
    std::memcpy(&shnum, elf.data() + 48, 2);
    uint32_t rel_count = 0;
    for (uint16_t i = 0; i < shnum; ++i) {
        if (i == 5) continue; // .text already recompiled at +0x00300000
        const uint8_t* sh = elf.data() + shoff + i * shentsize;
        uint32_t shtype = 0, sh_offset = 0, sh_size = 0;
        std::memcpy(&shtype, sh + 4, 4);
        std::memcpy(&sh_offset, sh + 16, 4);
        std::memcpy(&sh_size, sh + 20, 4);
        if (shtype == 9u && sh_offset + sh_size <= elf.size()) {
            for (uint32_t off = 0; off + 8 <= sh_size; off += 8) {
                uint32_t r_offset = 0, r_info = 0;
                std::memcpy(&r_offset, elf.data() + sh_offset + off, 4);
                std::memcpy(&r_info, elf.data() + sh_offset + off + 4, 4);
                if ((r_info & 0xFFu) == 2u) {
                    if (uint8_t* p = s.bus.translate(r_offset + 0x00300000u)) {
                        uint32_t val = 0;
                        std::memcpy(&val, p, 4);
                        val += 0x00300000u;
                        std::memcpy(p, &val, 4);
                        ++rel_count;
                    }
                }
            }
        }
    }
    std::fprintf(stderr, "[boot] Applied %u R_MIPS_32 data relocations (+0x00300000)\n", rel_count);
    std::fprintf(stderr, "[boot] Loaded ELF %s into MemoryBus (%zu bytes, %u segments)\n", host_erx_path, elf.size(), phnum);
    return 0;
}

} // extern "C"
