#pragma once
#include "psp_window.h"
#include "psp_audio_mixer.h"
#include <bit>
#include <cstdint>
#include <cstdio>
#include <string>
#include <vector>
#include <unordered_map>
#include <functional>

class PspRuntime;

struct PspCpu {
    uint32_t r[32]{};
    float f[32]{};
    float v[128]{};
    uint32_t fcr31 = 0;
    bool fcond = false;
    uint32_t hi = 0, lo = 0, pc = 0;
    bool llbit = false;          // set by ll, cleared by system calls; sc stores only while it is set
    bool running = true;
    int exit_code = 0;
    PspRuntime* rt = nullptr;

    inline void set(uint32_t idx, uint32_t val) { if (idx != 0) r[idx] = val; }
    uint8_t read8(uint32_t addr) const;
    uint16_t read16(uint32_t addr) const;
    uint32_t read32(uint32_t addr) const;
    void write8(uint32_t addr, uint8_t val);
    void write16(uint32_t addr, uint16_t val);
    void write32(uint32_t addr, uint32_t val);
    void vfpu_load_q(uint32_t vt, uint32_t addr);
    void vfpu_store_q(uint32_t vt, uint32_t addr);
    void vfpu_exec(uint32_t word);
    void call(uint32_t target);
    void jump(uint32_t target);
    void call_import(uint32_t stub_pc);
    void syscall(uint32_t code);

    // Instructions that take more than a line. lwl/lwr and swl/swr move the two parts of a word that is not aligned.
    void lwl(uint32_t t, uint32_t addr) { uint32_t s = (addr & 3) * 8; set(t, (r[t] & (0x00FFFFFFu >> s)) | (read32(addr & ~3u) << (24 - s))); }
    void lwr(uint32_t t, uint32_t addr) { uint32_t s = (addr & 3) * 8; set(t, (r[t] & (0xFFFFFF00u << (24 - s))) | (read32(addr & ~3u) >> s)); }
    void swl(uint32_t t, uint32_t addr) { uint32_t s = (addr & 3) * 8; write32(addr & ~3u, (read32(addr & ~3u) & (0xFFFFFF00u << s)) | (r[t] >> (24 - s))); }
    void swr(uint32_t t, uint32_t addr) { uint32_t s = (addr & 3) * 8; write32(addr & ~3u, (read32(addr & ~3u) & (0x00FFFFFFu >> (24 - s))) | (r[t] << s)); }
    void add_hilo(uint64_t p) { p += (uint64_t)hi << 32 | lo; lo = (uint32_t)p; hi = (uint32_t)(p >> 32); }
    static uint32_t bitrev(uint32_t v) { uint32_t o = 0; for (int i = 0; i < 32; ++i) o |= (v >> i & 1u) << (31 - i); return o; }
    // A rounded float as the bits of a 32-bit integer. As on a PSP, NaN and too large values give the largest one.
    static float to_word(float v) { return std::bit_cast<float>(v < -2147483648.0f ? INT32_MIN : v < 2147483648.0f ? (int32_t)v : INT32_MAX); }
    static void trap(uint32_t pc) { std::printf("[WARN] break at 0x%08X, where a PSP stops the game\n", pc); }
};

struct PspImportEntry { std::string library, nid, name; };
struct PspThreadEntry { uint32_t entry = 0, stack_size = 0x10000; std::string name; };

class PspRuntime {
public:
    static constexpr uint32_t RAM_BASE = 0x08000000u, RAM_SIZE = 0x02000000u;
    static constexpr uint32_t VRAM_BASE = 0x04000000u, VRAM_SIZE = 0x00200000u;
    static constexpr uint32_t SPAD_BASE = 0x00010000u, SPAD_SIZE = 0x00004000u;

    std::vector<uint8_t> ram, vram, spad;
    std::string asset_dir, game_data_dir = "GameData";
    uint32_t heap_ptr = 0x08900000u, frame_count = 0;
    int next_uid = 0x100;
    PspHostPlatform host;
    PspAudioMixer audio;

    std::unordered_map<uint32_t, std::function<void(PspCpu&)>> funcs;
    std::unordered_map<uint32_t, PspImportEntry> imports;
    std::unordered_map<int, FILE*> open_files;
    std::unordered_map<int, PspThreadEntry> threads;

    PspRuntime();
    ~PspRuntime();
    uint8_t* translate_ptr(uint32_t addr);
    const uint8_t* translate_ptr(uint32_t addr) const;
    void load_segment(const std::string& filename, uint32_t vaddr, uint32_t filesz, uint32_t memsz);
    void register_func(uint32_t vaddr, std::function<void(PspCpu&)> fn);
    void register_import(uint32_t stub_pc, const std::string& lib, const std::string& nid, const std::string& name);
    uint32_t alloc_mem(uint32_t size, uint32_t align = 16);
    int run(uint32_t entry_pc, uint32_t gp);
    void dispatch_hle(const PspImportEntry& imp, PspCpu& cpu);
};
// Points BaiserPortableGE at this runtime's memory and host functions. Call once, before run.
void gfx_attach(PspRuntime& rt);
// Ends the game at its next HLE call (BaiserPortableRenderer's window closed). Any thread.
void gfx_quit();