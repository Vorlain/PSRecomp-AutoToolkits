#define WIN32_LEAN_AND_MEAN
#include <winsock2.h>
#include <windows.h>
#include <cstdio>
#include <cstring>
#include <vector>
#include "ps2_memory_bus.hpp"
#include "ps2_dmac_vif.hpp"
#include "ps2_gs.hpp"
#include "ps2_ee_kernel.hpp"
#include "ps2_iop_devices.hpp"
#include "ps2_network.hpp"

#define CHECK(cond, msg) do { \
    if (!(cond)) { std::printf("[FAIL] %s\n", msg); return 1; } \
    std::printf("[PASS] %s\n", msg); \
} while (0)

int main() {
    ps2::MemoryBus bus;
    ps2::GraphicsSynthesizer gs;
    ps2::DmacController dmac(bus);
    ps2::EeKernel kernel;
    ps2::IopDevices iop;
    ps2::NetworkAdapter net;

    bus.set_mmio_handlers(
        [&](uint32_t addr) -> uint32_t {
            if (addr >= 0x12000000u && addr < 0x12002000u) return gs.read_priv(addr);
            if (addr >= 0x10008000u && addr < 0x1000F000u) return dmac.read_reg(addr);
            return kernel.read_timer_or_intc(addr);
        },
        [&](uint32_t addr, uint32_t val) {
            if (addr >= 0x12000000u && addr < 0x12002000u) { gs.write_priv(addr, val); return; }
            if (addr >= 0x10008000u && addr < 0x1000F000u) { dmac.write_reg(addr, val); return; }
            kernel.write_timer_or_intc(addr, val);
        }
    );
    dmac.set_gif_sink([&](const uint8_t* data, uint32_t qwc) {
        gs.submit_gif_packet(data, qwc);
    });

    // Test 1: 32MB RAM, Uncached Mirrors (0x20000000 / 0x30000000), 16KB Scratchpad (0x70000000), VU1 Mem (0x11008000)
    bus.write32(0x00100000u, 0xDEADBEEFu);
    CHECK(bus.read32(0x20100000u) == 0xDEADBEEFu && bus.read32(0x30100000u) == 0xDEADBEEFu, "Main RAM & Uncached Mirrors (0x20000000 / 0x30000000)");
    bus.write32(0x70003FFCu, 0x12345678u);
    CHECK(bus.read32(0x70003FFCu) == 0x12345678u, "16KB EE Scratchpad RAM (0x70000000..0x70003FFF)");
    bus.write32(0x11008000u, 0xCAFEBABEu);
    CHECK(bus.read32(0x11008000u) == 0xCAFEBABEu, "64KB VU0/VU1 Code & Data Memory (0x11000000..0x1100FFFF)");

    // Test 2: DMAC Source-Chain (CNT -> END) + VIF1 DIRECT -> GIF IMAGE Upload -> GS VRAM + GS_CSR FINISH
    // Build a 1-qword VIF1 DIRECT header followed by a 2-qword GIF IMAGE tag + 1 pixel (0xFF00FF00)
    const uint32_t chain_addr = 0x00200000u;
    const uint64_t dma_cnt_tag = 4ull | (1ull << 28); // CNT, qwc = 4
    bus.write64(chain_addr + 0, dma_cnt_tag);
    bus.write64(chain_addr + 8, 0);

    // Qword 1: VIF1 NOP, NOP, NOP, DIRECT(qwc=3)
    bus.write32(chain_addr + 16, 0x00000000u);
    bus.write32(chain_addr + 20, 0x00000000u);
    bus.write32(chain_addr + 24, 0x00000000u);
    bus.write32(chain_addr + 28, 0x50000003u); // DIRECT 3 qwords

    // Qword 2: GIFtag IMAGE mode (flg=2, nloop=1, eop=1)
    const uint64_t gif_img_lo = 1ull | (1ull << 15) | (2ull << 58);
    bus.write64(chain_addr + 32, gif_img_lo);
    bus.write64(chain_addr + 40, 0);

    // Qword 3: Pixel data (0xFF00FF00)
    bus.write32(chain_addr + 48, 0xFF00FF00u);
    bus.write32(chain_addr + 52, 0xFF00FF00u);
    bus.write32(chain_addr + 56, 0xFF00FF00u);
    bus.write32(chain_addr + 60, 0xFF00FF00u);

    // Qword 4: DMA END tag (qwc=0)
    bus.write64(chain_addr + 64, (7ull << 28));
    bus.write64(chain_addr + 72, 0);

    bus.write32(0x12001000u, 0x1Fu); // Clear GS_CSR
    dmac.execute_channel(1, 0, 0, chain_addr, (1u << 2) | (1u << 8)); // VIF1 Chain Mode
    uint32_t vram_pix = 0;
    std::memcpy(&vram_pix, gs.vram(), 4);
    CHECK(dmac.gif_packets_forwarded() == 1 && vram_pix == 0xFF00FF00u && ((bus.read32(0x12001000u) & 2u) != 0),
          "DMAC Chain -> VIF1 DIRECT -> GIF IMAGE -> 4MB GS VRAM & GS_CSR FINISH");

    // Test 3: 294.912 MHz COP0 Clock & INTC VBlank
    uint32_t c0 = kernel.cop0_count();
    Sleep(10);
    uint32_t c1 = kernel.cop0_count();
    int vblank_fired = 0;
    kernel.add_intc_handler(2, 0x00600000u, 0, 123);
    kernel.fire_vblank([&](uint32_t pc, uint32_t arg) { if (pc == 0x00600000u && arg == 123) ++vblank_fired; });
    CHECK((c1 - c0) > 1000000u && vblank_fired == 1, "294.912 MHz COP0 Clock & INTC VBlank Handler Dispatch");

    // Test 4: Synthetic ISO9660 Disc Lookup + Local Memory Card Save Round-Trip
    {
        std::vector<uint8_t> fake_iso(19 * 2048, 0);
        // Primary Volume Descriptor at sector 16 -> root dir at LBA 18, size 2048
        uint32_t root_lba = 18, root_sz = 2048;
        std::memcpy(&fake_iso[16 * 2048 + 158], &root_lba, 4);
        std::memcpy(&fake_iso[16 * 2048 + 166], &root_sz, 4);
        // Directory entry at sector 18 for "SYSTEM.CNF;1" (LBA 18, size 64)
        uint8_t *ent = &fake_iso[18 * 2048];
        ent[0] = 48; // record length
        uint32_t flba = 18, fsz = 64;
        std::memcpy(ent + 2, &flba, 4);
        std::memcpy(ent + 10, &fsz, 4);
        ent[32] = 12;
        std::memcpy(ent + 33, "SYSTEM.CNF;1", 12);
        FILE *tf = std::fopen((std::string(std::getenv("TEMP") ? std::getenv("TEMP") : ".") + "\\ps2_test_temp.iso").c_str(), "wb");
        if (tf) { std::fwrite(fake_iso.data(), 1, fake_iso.size(), tf); std::fclose(tf); }
    }
    bool iso_ok = iop.open_iso((std::string(std::getenv("TEMP") ? std::getenv("TEMP") : ".") + "\\ps2_test_temp.iso").c_str());
    uint32_t lba = 0, sz = 0;
    bool cvm_ok = iso_ok && iop.iso_lookup("cdrom0:\\SYSTEM.CNF;1", lba, sz) && sz == 64u;
    std::remove((std::string(std::getenv("TEMP") ? std::getenv("TEMP") : ".") + "\\ps2_test_temp.iso").c_str());
    int sfd = iop.file_open("mc0:/BASLUS-00000/TEST.DAT", 2);
    const char msg[] = "PS2_SAVE_OK";
    if (sfd > 0) { iop.file_write(sfd, msg, sizeof(msg)); iop.file_close(sfd); }
    char rbuf[32]{};
    int rfd = iop.file_open("mc0:/BASLUS-00000/TEST.DAT", 1);
    if (rfd > 0) { iop.file_read(rfd, rbuf, sizeof(msg)); iop.file_close(rfd); }
    CHECK(cvm_ok && std::strcmp(rbuf, "PS2_SAVE_OK") == 0, "ISO9660 Disc Lookup & Local Memory Card Save I/O");

    // Test 5: WinSock2 Loopback TCP Socket Round-Trip
    int srv = net.sock_create(2, 1, 0);
    net.sock_bind(srv, inet_addr("127.0.0.1"), htons(27399));
    net.sock_listen(srv, 1);
    int cli = net.sock_create(2, 1, 0);
    int crc = net.sock_connect(cli, inet_addr("127.0.0.1"), htons(27399));
    int acc = net.sock_accept(srv, nullptr, nullptr);
    const char ping[] = "PS2_NET_PING";
    net.sock_send(cli, ping, sizeof(ping));
    char pong[32]{};
    net.sock_recv(acc, pong, sizeof(pong));
    net.sock_close(cli); net.sock_close(acc); net.sock_close(srv);
    CHECK(crc == 0 && std::strcmp(pong, "PS2_NET_PING") == 0, "WinSock2 BSD TCP Socket Loopback");

    std::printf("\nALL 5 VIRTUAL PS2 HARDWARE SUBSYSTEM TESTS PASSED 100%%!\n");
    return 0;
}
