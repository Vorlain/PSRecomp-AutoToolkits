#include "ps2_memory_bus.hpp"
#include <cstring>

namespace ps2 {

MemoryBus::MemoryBus() : main_ram_(kMainRamSize, 0) {}

void MemoryBus::reset() {
    std::fill(main_ram_.begin(), main_ram_.end(), 0);
    scratchpad_.fill(0);
    vu_mem_.fill(0);
}

uint8_t* MemoryBus::translate(uint32_t addr) {
    if (addr >= kScratchBase && addr < kScratchBase + kScratchSize) {
        return scratchpad_.data() + (addr - kScratchBase);
    }
    if (addr >= kVuMemBase && addr < kVuMemBase + kVuMemSize) {
        return vu_mem_.data() + (addr - kVuMemBase);
    }
    uint32_t phys = addr;
    const uint32_t top = addr & 0xE0000000u;
    if (top == 0x20000000u || top == 0x80000000u || top == 0xA0000000u) {
        phys = addr & PS2_MAIN_RAM_MASK;
    }
    if (phys < kMainRamSize) {
        return main_ram_.data() + phys;
    }
    return nullptr;
}

const uint8_t* MemoryBus::translate(uint32_t addr) const {
    return const_cast<MemoryBus*>(this)->translate(addr);
}

uint8_t MemoryBus::read8(uint32_t addr) const {
    const uint8_t* p = translate(addr);
    return p ? *p : 0;
}

uint16_t MemoryBus::read16(uint32_t addr) const {
    const uint8_t* p = translate(addr);
    if (!p) return 0;
    uint16_t v;
    std::memcpy(&v, p, sizeof(v));
    return v;
}

uint32_t MemoryBus::read32(uint32_t addr) const {
    if ((addr >= 0x10000000u && addr < 0x10010000u) ||
        (addr >= 0x12000000u && addr < 0x12002000u)) {
        return mmio_read_ ? mmio_read_(addr) : 0;
    }
    const uint8_t* p = translate(addr);
    if (!p) return 0;
    uint32_t v;
    std::memcpy(&v, p, sizeof(v));
    return v;
}

uint64_t MemoryBus::read64(uint32_t addr) const {
    const uint8_t* p = translate(addr);
    if (!p) return 0;
    uint64_t v;
    std::memcpy(&v, p, sizeof(v));
    return v;
}

void MemoryBus::write8(uint32_t addr, uint8_t val) {
    if (uint8_t* p = translate(addr)) *p = val;
}

void MemoryBus::write16(uint32_t addr, uint16_t val) {
    if (uint8_t* p = translate(addr)) std::memcpy(p, &val, sizeof(val));
}

void MemoryBus::write32(uint32_t addr, uint32_t val) {
    if ((addr >= 0x10000000u && addr < 0x10010000u) ||
        (addr >= 0x12000000u && addr < 0x12002000u)) {
        if (mmio_write_) mmio_write_(addr, val);
        return;
    }
    if (uint8_t* p = translate(addr)) std::memcpy(p, &val, sizeof(val));
}

void MemoryBus::write64(uint32_t addr, uint64_t val) {
    if ((addr >= 0x10000000u && addr < 0x10010000u) || (addr >= 0x12000000u && addr < 0x12002000u)) {
        write32(addr, static_cast<uint32_t>(val));
        write32(addr + 4u, static_cast<uint32_t>(val >> 32));
        return;
    }
    if (uint8_t* p = translate(addr)) std::memcpy(p, &val, sizeof(val));
}

} // namespace ps2


