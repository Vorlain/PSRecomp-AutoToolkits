#pragma once
#include <cstdint>
#include <cstddef>
#include <array>
#include <vector>
#include <functional>

namespace ps2 {

class MemoryBus {
public:
    #ifndef PS2_MAIN_RAM_SIZE
#define PS2_MAIN_RAM_SIZE (128u * 1024u * 1024u)
#endif
#ifndef PS2_MAIN_RAM_MASK
#define PS2_MAIN_RAM_MASK 0x07FFFFFFu
#endif
    static constexpr uint32_t kMainRamSize   = PS2_MAIN_RAM_SIZE;
    static constexpr uint32_t kScratchSize   = 16u * 1024u;         // 16 KB
    static constexpr uint32_t kVuMemSize     = 64u * 1024u;         // 64 KB (VU0 + VU1)
    static constexpr uint32_t kScratchBase   = 0x70000000u;
    static constexpr uint32_t kVuMemBase     = 0x11000000u;

    using MmioReadFn  = std::function<uint32_t(uint32_t addr)>;
    using MmioWriteFn = std::function<void(uint32_t addr, uint32_t val)>;

    MemoryBus();
    void reset();

    void set_mmio_handlers(MmioReadFn rfn, MmioWriteFn wfn) {
        mmio_read_ = std::move(rfn);
        mmio_write_ = std::move(wfn);
    }

    uint8_t* translate(uint32_t addr);
    const uint8_t* translate(uint32_t addr) const;

    uint8_t  read8(uint32_t addr) const;
    uint16_t read16(uint32_t addr) const;
    uint32_t read32(uint32_t addr) const;
    uint64_t read64(uint32_t addr) const;

    void write8(uint32_t addr, uint8_t val);
    void write16(uint32_t addr, uint16_t val);
    void write32(uint32_t addr, uint32_t val);
    void write64(uint32_t addr, uint64_t val);

    uint8_t* main_ram() { return main_ram_.data(); }
    uint8_t* vu_mem()   { return vu_mem_.data(); }

private:
    std::vector<uint8_t> main_ram_;
    std::array<uint8_t, kScratchSize> scratchpad_{};
    std::array<uint8_t, kVuMemSize>   vu_mem_{};
    MmioReadFn  mmio_read_;
    MmioWriteFn mmio_write_;
};

} // namespace ps2


