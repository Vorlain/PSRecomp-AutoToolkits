#include "ps2_dmac_vif.hpp"
#include <cstring>

namespace ps2 {

void DmacController::dispatch_channel_payload(int ch, uint32_t addr, const uint8_t* data, uint32_t qwc, uint32_t tadr, uint32_t chcr) {
    if (!data || qwc == 0) return;
    if (ch == 1) {
        process_vif1_packet(data, qwc);
    } else if (ch == 2) {
        ++gif_packets_;
        if (gif_sink_) gif_sink_(data, qwc);
    } else if (ch == 5 || ch == 6) {
        if (sif_sink_) sif_sink_(addr, qwc, tadr, chcr);
    }
}

void DmacController::process_vif1_packet(const uint8_t* p, uint32_t qwc) {
    if (!p || qwc == 0) return;
    ++vif1_packets_;
    uint32_t off = 0;
    const uint32_t total = qwc * 16u;

    while (off + 4u <= total) {
        uint32_t vifcode;
        std::memcpy(&vifcode, p + off, 4u);
        const uint32_t cmd = (vifcode >> 24) & 0x7Fu;
        const uint32_t imm = vifcode & 0xFFFFu;
        off += 4u;

        if (cmd == 0x50u || cmd == 0x51u) { // DIRECT / DIRECTHL -> embedded GIF packet
            if (off & 15u) off = (off + 15u) & ~15u;
            const uint32_t gif_qwc = imm ? imm : 65536u;
            const uint32_t avail_qwc = (total - off) / 16u;
            const uint32_t send_qwc = (gif_qwc <= avail_qwc) ? gif_qwc : avail_qwc;
            if (send_qwc > 0) {
                ++gif_packets_;
                if (gif_sink_) gif_sink_(p + off, send_qwc);
                off += send_qwc * 16u;
            } else {
                break;
            }
        } else if (cmd == 0x20u || cmd == 0x30u || cmd == 0x31u) {
            off += 4u; // STMASK / STROW / STCOL
        } else if (cmd == 0x4Au) { // MPG (VU1 microcode upload into upper 16KB of VU memory)
            uint32_t num = (vifcode >> 16) & 0xFFu;
            if (num == 0) num = 256u;
            const uint32_t bytes = num * 8u;
            const uint32_t dst = (imm * 8u) & 0x3FFFu;
            if (off + bytes <= total && dst + bytes <= 0x4000u) {
                std::memcpy(bus_.vu_mem() + 0x8000u + dst, p + off, bytes);
            }
            off += bytes;
        } else if (cmd >= 0x60u) { // UNPACK
            uint32_t num = (vifcode >> 16) & 0xFFu;
            if (num == 0) num = 256u;
            const uint32_t vl = cmd & 3u;
            const uint32_t vn = (cmd >> 2) & 3u;
            const uint32_t bits = (32u >> vl) * (vn + 1u);
            const uint32_t bytes = ((num * bits + 31u) / 32u) * 4u;
            off += bytes;
        }
    }
}

void DmacController::execute_channel(int ch, uint32_t madr, uint32_t qwc, uint32_t tadr, uint32_t chcr) {
    const uint32_t mode = (chcr >> 2) & 3u;
    if (mode == 0u) { // Normal Mode
        dispatch_channel_payload(ch, madr, bus_.translate(madr), qwc, tadr, chcr);
        return;
    }

    // Source-Chain Mode
    uint32_t tag_addr = tadr;
    uint32_t call_stack[4] = {0};
    int sp = 0;

    for (int steps = 0; steps < 4096; ++steps) {
        const uint8_t* tp = bus_.translate(tag_addr);
        if (!tp) break;

        uint64_t tag;
        std::memcpy(&tag, tp, 8u);
        const uint32_t tag_qwc  = static_cast<uint32_t>(tag & 0xFFFFu);
        const uint32_t tag_id   = static_cast<uint32_t>((tag >> 28) & 7u);
        const uint32_t tag_next = static_cast<uint32_t>((tag >> 32) & 0x7FFFFFF0u);
        const bool irq = ((tag >> 31) & 1u) != 0;

        // TTE (Transfer Tag Enable) sends the upper 64 bits of the DMA tag first
        if ((chcr & (1u << 6)) && (tag_id == 1u || tag_id == 2u || tag_id == 5u || tag_id == 7u)) {
            dispatch_channel_payload(ch, tag_addr + 8u, tp + 8u, 1u, tag_addr, chcr);
        }

        uint32_t data_addr = 0u;
        uint32_t next_tag  = tag_addr + 16u;
        bool end = false;

        switch (tag_id) {
            case 0u: data_addr = tag_next; end = true; break;                                   // REFE
            case 1u: data_addr = tag_addr + 16u; next_tag = data_addr + tag_qwc * 16u; break;   // CNT
            case 2u: data_addr = tag_addr + 16u; next_tag = tag_next; break;                    // NEXT
            case 3u: data_addr = tag_next; next_tag = tag_addr + 16u; break;                    // REF
            case 4u: data_addr = tag_next; next_tag = tag_addr + 16u; break;                    // REFS
            case 5u: data_addr = tag_addr + 16u; if (sp < 4) call_stack[sp++] = data_addr + tag_qwc * 16u; next_tag = tag_next; break; // CALL
            case 6u: data_addr = tag_addr + 16u; if (sp > 0) next_tag = call_stack[--sp]; else end = true; break; // RET
            case 7u: data_addr = tag_addr + 16u; end = true; break;                             // END
        }

        dispatch_channel_payload(ch, data_addr, bus_.translate(data_addr), tag_qwc, tag_addr, chcr);
        if (end || (irq && (chcr & (1u << 7)))) break;
        tag_addr = next_tag;
    }
}

uint32_t DmacController::read_reg(uint32_t addr) const {
    if (addr == 0x1000E000u) return ctrl_;
    if (addr == 0x1000E010u) return stat_;
    return 0u; // VIF0_STAT / VIF1_STAT / VPU_STAT -> 0 (Idle/Ready)
}

void DmacController::write_reg(uint32_t addr, uint32_t val) {
    if (addr == 0x1000E000u) ctrl_ = val;
    else if (addr == 0x1000E010u) stat_ &= ~(val & 0xFFFFu);
}

} // namespace ps2
