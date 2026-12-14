#pragma once
#include <cstdint>
#include <functional>
#include "ps2_memory_bus.hpp"

namespace ps2 {

class DmacController {
public:
    using GifSinkFn = std::function<void(const uint8_t* data, uint32_t qwc)>;
    using SifSinkFn = std::function<void(uint32_t madr, uint32_t qwc, uint32_t tadr, uint32_t chcr)>;

    explicit DmacController(MemoryBus& bus) : bus_(bus) {}

    void set_gif_sink(GifSinkFn fn) { gif_sink_ = std::move(fn); }
    void set_sif_sink(SifSinkFn fn) { sif_sink_ = std::move(fn); }

    void execute_channel(int ch, uint32_t madr, uint32_t qwc, uint32_t tadr, uint32_t chcr);
    void process_vif1_packet(const uint8_t* data, uint32_t qwc);

    uint32_t read_reg(uint32_t addr) const;
    void     write_reg(uint32_t addr, uint32_t val);

    uint32_t vif1_packets_processed() const { return vif1_packets_; }
    uint32_t gif_packets_forwarded() const { return gif_packets_; }

private:
    void dispatch_channel_payload(int ch, uint32_t addr, const uint8_t* data, uint32_t qwc, uint32_t tadr, uint32_t chcr);

    MemoryBus& bus_;
    GifSinkFn  gif_sink_;
    SifSinkFn  sif_sink_;
    uint32_t   ctrl_ = 1u;
    uint32_t   stat_ = 0u;
    uint32_t   vif1_packets_ = 0u;
    uint32_t   gif_packets_  = 0u;
};

} // namespace ps2
