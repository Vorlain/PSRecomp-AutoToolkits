#pragma once
#include "recomp_input.hpp"
#include "recomp_netplay.hpp"
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <vector>

class GuestMemoryBus {
    std::vector<uint8_t> ram_;
    uint64_t base_va_ = 0;
public:
    explicit GuestMemoryBus(size_t size_bytes = 256 * 1024 * 1024, uint64_t base_va = 0)
        : ram_(size_bytes, 0), base_va_(base_va) {}
    uint8_t* translate(uint64_t va, size_t len = 1) {
        uint64_t off = (va >= base_va_) ? (va - base_va_) : (va & 0x1FFFFFFFull);
        return (off + len <= ram_.size()) ? &ram_[off] : nullptr;
    }
    bool map_segment(uint64_t va, const uint8_t* data, size_t len) {
        uint8_t* dst = translate(va, len);
        if (!dst) return false;
        if (data && len > 0) std::memcpy(dst, data, len);
        return true;
    }
};

class PsHleRuntime {
public:
    GuestMemoryBus mem;
    RecompInputManager input;
    PsUdpNetplayBridge netplay;
    uint64_t frame_count = 0;
    bool running = true;
    int exit_code = 0;

    PsHleRuntime(size_t ram_mb = 256, uint64_t base_va = 0) : mem(ram_mb * 1024 * 1024, base_va) {}
    void hle_vblank_flip(const char* tag) {
        input.poll_all();
        if (++frame_count == 1) std::printf("[%s HLE] First frame presented! Controller polling active.\n", tag);
    }
};
