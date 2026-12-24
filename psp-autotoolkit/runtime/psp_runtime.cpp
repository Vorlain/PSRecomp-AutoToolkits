#include "psp_runtime.h"
#include "psprecomp/ge.h"
#include "psprecomp/mem.h"
#include "psprecomp/render.h"
#include <algorithm>
#include <atomic>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <thread>
#include <bit>
#include <cstring>
#include <filesystem>

namespace fs = std::filesystem;

PspRuntime::PspRuntime() : ram(RAM_SIZE, 0), vram(VRAM_SIZE, 0), spad(SPAD_SIZE, 0) {}
PspRuntime::~PspRuntime() {
    for (auto& [fd, fp] : open_files) if (fp) std::fclose(fp);
    host.shutdown();
}

uint8_t* PspRuntime::translate_ptr(uint32_t addr) {
    uint32_t phys = addr & 0x3FFFFFFFu;
    if (phys >= RAM_BASE && phys < RAM_BASE + RAM_SIZE) return ram.data() + (phys - RAM_BASE);
    if (phys >= VRAM_BASE && phys < VRAM_BASE + VRAM_SIZE) {
        // A raw pointer may be read or written: tell a GPU renderer (BaiserPortableRenderer) both,
        // first, so VRAM is current for the read and the GPU drops what the write replaces.
        psp_render_vram_access(phys, VRAM_BASE + VRAM_SIZE - phys, 0);
        psp_render_vram_access(phys, VRAM_BASE + VRAM_SIZE - phys, 1);
        return vram.data() + (phys - VRAM_BASE);
    }
    if (phys >= SPAD_BASE && phys < SPAD_BASE + SPAD_SIZE) return spad.data() + (phys - SPAD_BASE);
    return nullptr;
}
const uint8_t* PspRuntime::translate_ptr(uint32_t addr) const { return const_cast<PspRuntime*>(this)->translate_ptr(addr); }

// Through BaiserPortableGE's psp_mem (the same ram/vram/spad, see gfx_attach): it reports VRAM
// accesses to a GPU renderer, maps the VRAM mirrors and counts accesses to unmapped addresses.
uint8_t PspCpu::read8(uint32_t addr) const { return psp_read8(addr); }
uint16_t PspCpu::read16(uint32_t addr) const { return psp_read16(addr); }
uint32_t PspCpu::read32(uint32_t addr) const { return psp_read32(addr); }
void PspCpu::write8(uint32_t addr, uint8_t val) { psp_write8(addr, val); }
void PspCpu::write16(uint32_t addr, uint16_t val) { psp_write16(addr, val); }
void PspCpu::write32(uint32_t addr, uint32_t val) { psp_write32(addr, val); }

void PspCpu::vfpu_load_q(uint32_t vt, uint32_t addr) {
    for (uint32_t i = 0; i < 4; ++i) v[(vt + i) & 127u] = std::bit_cast<float>(read32(addr + i * 4));
}
void PspCpu::vfpu_store_q(uint32_t vt, uint32_t addr) {
    for (uint32_t i = 0; i < 4; ++i) write32(addr + i * 4, std::bit_cast<uint32_t>(v[(vt + i) & 127u]));
}
// PspCpu::vfpu_exec implemented in psp_vfpu.cpp

void PspCpu::call(uint32_t target) {
    if (!running) return;
    if (auto it = rt->imports.find(target); it != rt->imports.end()) { rt->dispatch_hle(it->second, *this); return; }
    if (auto it = rt->funcs.find(target); it != rt->funcs.end()) { it->second(*this); return; }
    std::printf("[WARN] Unresolved indirect call to 0x%08X\n", target);
}
void PspCpu::jump(uint32_t target) { call(target); }
void PspCpu::call_import(uint32_t stub_pc) { if (running) if (auto it = rt->imports.find(stub_pc); it != rt->imports.end()) rt->dispatch_hle(it->second, *this); }
void PspCpu::syscall(uint32_t code) { std::printf("[SYSCALL] 0x%05X\n", code); r[2] = 0; llbit = false; }

void PspRuntime::load_segment(const std::string& filename, uint32_t vaddr, uint32_t filesz, uint32_t memsz) {
    uint8_t* dst = translate_ptr(vaddr);
    if (!dst) return;
    std::memset(dst, 0, memsz);
    if (FILE* f = std::fopen((fs::path(asset_dir) / filename).string().c_str(), "rb")) { std::fread(dst, 1, filesz, f); std::fclose(f); }
}
void PspRuntime::register_func(uint32_t vaddr, std::function<void(PspCpu&)> fn) { funcs[vaddr] = std::move(fn); }
void PspRuntime::register_import(uint32_t stub_pc, const std::string& lib, const std::string& nid, const std::string& name) { imports[stub_pc] = {lib, nid, name}; }
uint32_t PspRuntime::alloc_mem(uint32_t size, uint32_t align) { heap_ptr = (heap_ptr + (align - 1)) & ~(align - 1); uint32_t out = heap_ptr; heap_ptr += size; return out; }

int PspRuntime::run(uint32_t entry_pc, uint32_t gp) {
    PspCpu cpu{}; cpu.rt = this; cpu.r[28] = gp; cpu.r[29] = 0x09FFF000u;
    cpu.call(entry_pc);
    return cpu.exit_code;
}
// ---- GE and display: BaiserPortableGE --------------------------------------------------
static PspCpu* g_gfx_cpu;                       // the CPU of the call being forwarded
static std::atomic<uint32_t> g_buttons{0};      // from BaiserPortableRenderer's window
static std::atomic<uint16_t> g_stick{0x8080};   // ax | ay << 8, 128 centred
static std::atomic<bool> g_quit{false};

void gfx_quit() { g_quit = true; }

// Runs a game's GE signal or finish callback, as sceKernelStartThread runs a thread.
static void gfx_call(void*, uint32_t func, uint32_t a0, uint32_t a1, uint32_t a2) {
    PspCpu* caller = g_gfx_cpu;
    PspCpu c = *caller;                         // the caller's registers stay as they were
    c.r[4] = a0; c.r[5] = a1; c.r[6] = a2; c.r[31] = 0;
    c.call(func);                               // its own graphics calls point g_gfx_cpu at c
    g_gfx_cpu = caller;                         // so point it back before c goes away
    if (!c.running) { caller->running = false; caller->exit_code = c.exit_code; }
}

static unsigned gfx_wait_vblank(void* user) {
    auto* rt = static_cast<PspRuntime*>(user);
    rt->frame_count++;
#ifndef PSP_USE_BPR             // BaiserPortableRenderer's window presents on its own thread
    rt->host.present_vram(rt->vram.data(), PspRuntime::VRAM_SIZE);
    if (!rt->host.pump_messages()) g_gfx_cpu->running = false;
#endif
    static auto next = std::chrono::steady_clock::now();
    next = std::max(next + std::chrono::microseconds(16683), std::chrono::steady_clock::now());
    std::this_thread::sleep_until(next);        // 59.94 Hz
    return 1;
}

// Input from BaiserPortableRenderer's window, on its thread.
static void gfx_ctrl(void*, uint32_t buttons, uint8_t ax, uint8_t ay) {
    g_buttons = buttons;
    g_stick = (uint16_t)(ax | ay << 8);
}

void gfx_attach(PspRuntime& rt) {
    psp_mem.ram     = rt.ram.data();
    psp_mem.vram    = rt.vram.data();
    psp_mem.scratch = rt.spad.data();
    psp_gfx_host host{gfx_call, gfx_wait_vblank, gfx_ctrl, &rt};
    psp_gfx_init(&host);
}

// Every sceGe and sceDisplay call the library implements; false for any other name.
static bool dispatch_gfx(const std::string& fn, PspCpu& cpu) {
    const uint32_t* a = &cpu.r[4];
    uint32_t v;
    g_gfx_cpu = &cpu;
    if      (fn == "sceGeListEnQueue")         v = psp_ge_list_enqueue(a[0], a[1], (int32_t)a[2], a[3]);
    else if (fn == "sceGeListEnQueueHead")     v = psp_ge_list_enqueue_head(a[0], a[1], (int32_t)a[2], a[3]);
    else if (fn == "sceGeListUpdateStallAddr") v = psp_ge_list_update_stall_addr(a[0], a[1]);
    else if (fn == "sceGeListSync")            v = psp_ge_list_sync(a[0], a[1]);
    else if (fn == "sceGeDrawSync")            v = psp_ge_draw_sync(a[0]);
    else if (fn == "sceGeBreak")               v = psp_ge_break(a[0], a[1]);
    else if (fn == "sceGeContinue")            v = psp_ge_continue();
    else if (fn == "sceGeSetCallback")         v = psp_ge_set_callback(a[0]);
    else if (fn == "sceGeUnsetCallback")       v = psp_ge_unset_callback(a[0]);
    else if (fn == "sceGeEdramGetAddr")        v = psp_ge_edram_get_addr();
    else if (fn == "sceGeEdramGetSize")        v = psp_ge_edram_get_size();
    else if (fn == "sceDisplaySetMode")        v = psp_display_set_mode(a[0], a[1], a[2]);
    else if (fn == "sceDisplaySetFrameBuf") {
#ifdef PSP_USE_BPR
        v = psp_display_set_frame_buf(a[0], a[1], a[2], a[3]);
#else
        PspHostPlatform& host = cpu.rt->host;
        host.fb_addr = a[0]; host.fb_stride = (int)a[1]; host.fb_pixel_format = (int)a[2];
        v = psp_display_set_frame_buf(a[0], a[1], a[2], a[3]);
        host.present_vram(cpu.rt->vram.data(), PspRuntime::VRAM_SIZE);
#endif
    } else if (fn == "sceDisplayWaitVblank" || fn == "sceDisplayWaitVblankStart" ||
               fn == "sceDisplayWaitVblankCB" || fn == "sceDisplayWaitVblankStartCB")
        v = psp_display_wait_vblank();
    else return false;
    cpu.r[2] = v;
    psp_ge_callbacks();         // no interrupts here: deliver the GE's callbacks after each call
    return true;
}

void PspRuntime::dispatch_hle(const PspImportEntry& imp, PspCpu& cpu) {
    const std::string& fn = imp.name;
    cpu.llbit = false;
    // The window closed: end here, between HLE calls, so no save or file write is cut off.
    if (g_quit) { std::fflush(nullptr); std::_Exit(0); }
    if (dispatch_gfx(fn, cpu)) return;
    if (fn == "sceKernelCreateThread") {
        int thid = next_uid++;
        threads[thid] = PspThreadEntry{cpu.r[5], cpu.r[7], "psp_thread"};
        cpu.r[2] = (uint32_t)thid;
    } else if (fn == "sceKernelStartThread") {
        int thid = (int)cpu.r[4];
        if (auto it = threads.find(thid); it != threads.end() && it->second.entry != 0) {
            PspCpu tcpu = cpu; tcpu.r[4] = cpu.r[5]; tcpu.r[5] = cpu.r[6];
            tcpu.r[29] = alloc_mem(it->second.stack_size, 16) + it->second.stack_size - 16;
            tcpu.call(it->second.entry);
            if (!tcpu.running) { cpu.running = false; cpu.exit_code = tcpu.exit_code; }
        }
        cpu.r[2] = 0;
    } else if (fn == "sceKernelCreateSema" || fn == "sceKernelCreateEventFlag" || fn == "sceKernelCreateCallback") {
        cpu.r[2] = (uint32_t)(next_uid++);
    } else if (fn == "sceKernelAllocPartitionMemory") {
        uint32_t addr = alloc_mem(cpu.r[6], 64); int uid = next_uid++;
        cpu.write32(0x08800000u + (uid & 0xFFF) * 4, addr); cpu.r[2] = (uint32_t)uid;
    } else if (fn == "sceKernelGetBlockHeadAddr") {
        cpu.r[2] = cpu.read32(0x08800000u + ((int)cpu.r[4] & 0xFFF) * 4);
    } else if (fn == "sceKernelMaxFreeMemSize" || fn == "sceKernelTotalFreeMemSize") {
        cpu.r[2] = (RAM_BASE + RAM_SIZE) - heap_ptr;
    } else if (fn == "sceIoOpen") {
        const char* raw = reinterpret_cast<const char*>(translate_ptr(cpu.r[4]));
        std::string p = raw ? raw : "";
        if (auto pos = p.find(':'); pos != std::string::npos) p = p.substr(pos + 1);
        while (!p.empty() && (p[0] == '/' || p[0] == '\\')) p.erase(0, 1);
        FILE* fp = std::fopen((fs::path(game_data_dir) / p).string().c_str(), (cpu.r[5] & 2) ? "wb+" : "rb");
        if (!fp) cpu.r[2] = 0x80010002u;
        else { int fd = next_uid++; open_files[fd] = fp; cpu.r[2] = (uint32_t)fd; }
    } else if (fn == "sceIoRead") {
        auto it = open_files.find((int)cpu.r[4]); uint8_t* dst = translate_ptr(cpu.r[5]);
        cpu.r[2] = (it != open_files.end() && it->second && dst) ? (uint32_t)std::fread(dst, 1, cpu.r[6], it->second) : 0x80010009u;
    } else if (fn == "sceIoWrite") {
        auto it = open_files.find((int)cpu.r[4]); const uint8_t* src = translate_ptr(cpu.r[5]);
        cpu.r[2] = (it != open_files.end() && it->second && src) ? (uint32_t)std::fwrite(src, 1, cpu.r[6], it->second) : 0x80010009u;
    } else if (fn == "sceIoLseek" || fn == "sceIoLseek32") {
        auto it = open_files.find((int)cpu.r[4]);
        if (it != open_files.end() && it->second) {
            long off = (fn == "sceIoLseek") ? (long)cpu.r[6] : (long)(int32_t)cpu.r[5];
            int whence = (fn == "sceIoLseek") ? (int)cpu.r[8] : (int)cpu.r[6];
            std::fseek(it->second, off, whence);
            cpu.r[2] = (uint32_t)std::ftell(it->second);
        } else cpu.r[2] = 0x80010009u;
    } else if (fn == "sceIoClose") {
        if (auto it = open_files.find((int)cpu.r[4]); it != open_files.end()) { if (it->second) std::fclose(it->second); open_files.erase(it); }
        cpu.r[2] = 0;
    } else if (fn == "sceCtrlReadBufferPositive" || fn == "sceCtrlPeekBufferPositive" || fn == "sceCtrlReadBufferNegative") {
#ifdef PSP_USE_BPR
        const uint16_t stick = g_stick;
        PspPadState st{g_buttons, (uint8_t)stick, (uint8_t)(stick >> 8)};
#else
        PspPadState st = host.poll_controller();
#endif
        if (uint8_t* pad = translate_ptr(cpu.r[4])) {
            std::memset(pad, 0, 16);
            cpu.write32(cpu.r[4], frame_count * 16667u);
            cpu.write32(cpu.r[4] + 4, (fn == "sceCtrlReadBufferNegative") ? ~st.buttons : st.buttons);
            pad[8] = st.lx; pad[9] = st.ly;
        }
        cpu.r[2] = 1;
    } else if (fn == "sceAudioChReserve") {
        cpu.r[2] = (uint32_t)audio.ch_reserve((int)cpu.r[4], cpu.r[5], (int)cpu.r[6]);
    } else if (fn == "sceAudioChRelease") {
        cpu.r[2] = (uint32_t)audio.ch_release((int)cpu.r[4]);
    } else if (fn == "sceAudioSetChannelDataLen") {
        cpu.r[2] = (uint32_t)audio.set_channel_data_len((int)cpu.r[4], cpu.r[5]);
    } else if (fn == "sceAudioChangeChannelVolume") {
        cpu.r[2] = (uint32_t)audio.change_channel_volume((int)cpu.r[4], (int)cpu.r[5], (int)cpu.r[6]);
    } else if (fn == "sceAudioGetChannelRestLen" || fn == "sceAudioGetChannelRestLength") {
        cpu.r[2] = (uint32_t)audio.get_channel_rest_len((int)cpu.r[4]);
    } else if (fn == "sceAudioOutput" || fn == "sceAudioOutputBlocking") {
        const int16_t* pcm = reinterpret_cast<const int16_t*>(translate_ptr(cpu.r[6]));
        cpu.r[2] = (uint32_t)audio.output_samples(host, (int)cpu.r[4], (int)cpu.r[5], (int)cpu.r[5], pcm);
    } else if (fn == "sceAudioOutputPanned" || fn == "sceAudioOutputPannedBlocking") {
        const int16_t* pcm = reinterpret_cast<const int16_t*>(translate_ptr(cpu.r[7]));
        cpu.r[2] = (uint32_t)audio.output_samples(host, (int)cpu.r[4], (int)cpu.r[5], (int)cpu.r[6], pcm);
    } else if (fn == "__sceSasInit") {
        audio.sas_init(cpu.r[5]); cpu.r[2] = 0;
    } else if (fn == "__sceSasSetVoice") {
        audio.sas_set_voice_vag((int)cpu.r[5], cpu.r[6], cpu.r[7]); cpu.r[2] = 0;
    } else if (fn == "__sceSasSetVoicePCM") {
        audio.sas_set_voice_pcm((int)cpu.r[5], cpu.r[6], cpu.r[7]); cpu.r[2] = 0;
    } else if (fn == "__sceSasSetKeyOn") {
        audio.sas_set_key_on(cpu.r[5]); cpu.r[2] = 0;
    } else if (fn == "__sceSasSetKeyOff") {
        audio.sas_set_key_off(cpu.r[5]); cpu.r[2] = 0;
    } else if (fn == "__sceSasSetPitch") {
        audio.sas_set_pitch((int)cpu.r[5], cpu.r[6]); cpu.r[2] = 0;
    } else if (fn == "__sceSasSetVolume") {
        audio.sas_set_volume((int)cpu.r[5], (int)cpu.r[6], (int)cpu.r[7]); cpu.r[2] = 0;
    } else if (fn == "__sceSasCore" || fn == "__sceSasCoreWithMix") {
        int16_t* out = reinterpret_cast<int16_t*>(translate_ptr(cpu.r[5]));
        audio.sas_core_mix(ram.data(), RAM_BASE, RAM_SIZE, out);
        if (out) host.play_audio_pcm16(out, (int)audio.sas_grain_samples, 2);
        cpu.r[2] = 0;
    } else if (fn == "sceAtracSetDataAndGetID") {
        int id = audio.bgm_open_stream(translate_ptr(cpu.r[4]), cpu.r[5]);
        cpu.r[2] = (id > 0) ? (uint32_t)id : 1u;
    } else if (fn == "sceAtracDecodeData") {
        int16_t* out = reinterpret_cast<int16_t*>(translate_ptr(cpu.r[5]));
        uint32_t written = 0, is_end = 0;
        audio.bgm_decode_frame(host, (int)cpu.r[4], out, 2048, written, is_end);
        cpu.write32(cpu.r[6], written); cpu.write32(cpu.r[7], is_end); cpu.write32(cpu.r[8], (uint32_t)audio.bgm_remain_frames((int)cpu.r[4]));
        cpu.r[2] = 0;
    } else if (fn == "sceAtracGetRemainFrame") {
        cpu.write32(cpu.r[5], (uint32_t)audio.bgm_remain_frames((int)cpu.r[4])); cpu.r[2] = 0;
    } else if (fn == "sceAtracReleaseAtracID") {
        audio.bgm_close_stream((int)cpu.r[4]); cpu.r[2] = 0;
    } else if (fn == "sceMp3InitResource" || fn == "sceMp3TermResource" || fn == "sceMp3Init") {
        cpu.r[2] = 0;
    } else if (fn == "sceMp3ReserveMp3Handle") {
        uint32_t info_addr = cpu.r[4];
        const uint8_t* mp3_buf = nullptr;
        uint32_t mp3_sz = 0;
        if (const uint8_t* info = translate_ptr(info_addr)) {
            uint32_t buf_ptr = 0;
            std::memcpy(&buf_ptr, info + 0x10, 4);
            std::memcpy(&mp3_sz, info + 0x14, 4);
            mp3_buf = translate_ptr(buf_ptr);
        }
        int id = audio.bgm_open_stream(mp3_buf, mp3_sz);
        cpu.r[2] = (id > 0) ? (uint32_t)id : 1u;
    } else if (fn == "sceMp3Decode") {
        uint32_t dst_ptr_addr = cpu.r[5];
        int16_t* out = reinterpret_cast<int16_t*>(translate_ptr(cpu.read32(dst_ptr_addr)));
        uint32_t written = 0, is_end = 0;
        audio.bgm_decode_frame(host, (int)cpu.r[4], out, 1152, written, is_end);
        cpu.r[2] = written * 4;
    } else if (fn == "sceMp3ReleaseMp3Handle") {
        audio.bgm_close_stream((int)cpu.r[4]); cpu.r[2] = 0;
    } else if (fn == "sceRtcGetCurrentTick") {
        cpu.write32(cpu.r[4], frame_count * 16667u); cpu.write32(cpu.r[4] + 4, 0); cpu.r[2] = 0;
    } else if (fn == "sceUtilitySavedataInitStart") {
        uint32_t param_addr = cpu.r[4];
        if (uint8_t* p = translate_ptr(param_addr)) {
            int32_t mode = 0;
            std::memcpy(&mode, p + 0x30, 4);
            char game_name[16]{}, save_name[24]{}, file_name[16]{};
            std::memcpy(game_name, p + 0x38, 13);
            std::memcpy(save_name, p + 0x48, 20);
            std::memcpy(file_name, p + 0x60, 13);
            uint32_t data_buf = 0, data_size = 0;
            std::memcpy(&data_buf, p + 0x6C, 4);
            std::memcpy(&data_size, p + 0x70, 4);

            std::string gdir = game_name[0] ? game_name : "PSP_GAME";
            std::string sdir = save_name[0] ? save_name : "DATA00";
            std::string fname = file_name[0] ? file_name : "DATA.BIN";
            fs::path save_path = fs::path("saves") / gdir / sdir / fname;
            fs::create_directories(save_path.parent_path());

            int32_t res_code = 0;
            uint8_t* guest_buf = translate_ptr(data_buf);
            // Modes: 0/2/4/8 = LOAD, 1/3/5/9 = SAVE
            if ((mode & 1) == 1) {
                if (guest_buf && data_size > 0) {
                    if (FILE* sf = std::fopen(save_path.string().c_str(), "wb")) {
                        std::fwrite(guest_buf, 1, data_size, sf);
                        std::fclose(sf);
                    }
                }
            } else {
                if (FILE* sf = std::fopen(save_path.string().c_str(), "rb")) {
                    if (guest_buf && data_size > 0) {
                        uint32_t n = (uint32_t)std::fread(guest_buf, 1, data_size, sf);
                        std::memcpy(p + 0x74, &n, 4); // dataSize read
                    }
                    std::fclose(sf);
                } else {
                    res_code = (int32_t)0x80110307u; // NO_DATA
                }
            }
            std::memcpy(p + 0x24, &res_code, 4); // base.result
        }
        cpu.r[2] = 0;
    } else if (fn == "sceUtilityMsgDialogInitStart") {
        cpu.r[2] = 0;
    } else if (fn == "sceUtilitySavedataGetStatus" || fn == "sceUtilityMsgDialogGetStatus") {
        cpu.r[2] = 3;
    } else if (fn == "sceKernelExitGame") {
        cpu.exit_code = (int)cpu.r[4]; cpu.running = false;
    } else { cpu.r[2] = 0; }
}
