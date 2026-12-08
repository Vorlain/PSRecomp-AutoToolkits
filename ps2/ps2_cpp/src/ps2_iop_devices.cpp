#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <mmsystem.h>
#include <xinput.h>
#include <direct.h>
#include <cstring>
#include <vector>
#include "ps2_iop_devices.hpp"

#pragma comment(lib, "winmm.lib")
#pragma comment(lib, "xinput.lib")

namespace ps2 {

IopDevices::IopDevices() = default;

IopDevices::~IopDevices() {
    for (auto& f : fds_) {
        if (f.open && f.host_fp) std::fclose(f.host_fp);
    }
    if (iso_fp_) std::fclose(iso_fp_);
    if (wave_out_) waveOutClose(static_cast<HWAVEOUT>(wave_out_));
}

bool IopDevices::open_iso(const std::string& path) {
    if (iso_fp_) { std::fclose(iso_fp_); iso_fp_ = nullptr; }
    streams_.fill({});
    next_stream_fd_ = 8u;
    last_stream_lba_ = 0u;
    iso_fp_ = std::fopen(path.c_str(), "rb");
    std::fprintf(stderr, "[iso] opened %s -> %s\n", path.c_str(), iso_fp_ ? "OK" : "NOT FOUND");
    std::fflush(stderr);
    return iso_fp_ != nullptr;
}

bool IopDevices::iso_lookup(const std::string& raw_path, uint32_t& out_lba, uint32_t& out_size) {
    if (!iso_fp_ || raw_path.empty()) return false;
    std::string p = raw_path;
    if (p.rfind("cdrom0:", 0) == 0) p = p.substr(7);
    else if (p.rfind("cdrom:", 0) == 0) p = p.substr(6);
    while (!p.empty() && (p[0] == '\\' || p[0] == '/')) p.erase(0, 1);
    const size_t semi = p.find(';');
    if (semi != std::string::npos) p.erase(semi);
    if (p.empty()) return false;

    uint8_t pvd[2048]{};
    _fseeki64(iso_fp_, 16LL * 2048LL, SEEK_SET);
    if (std::fread(pvd, 1, 2048, iso_fp_) != 2048) return false;
    uint32_t dlba = 0, dsz = 0;
    std::memcpy(&dlba, pvd + 158, 4);
    std::memcpy(&dsz,  pvd + 166, 4);

    size_t start = 0;
    while (start <= p.size()) {
        size_t slash = p.find_first_of("\\/", start);
        std::string tok = (slash == std::string::npos) ? p.substr(start) : p.substr(start, slash - start);
        bool is_last = (slash == std::string::npos);

        uint32_t secs = (dsz + 2047u) / 2048u;
        std::vector<uint8_t> buf(secs * 2048u, 0);
        _fseeki64(iso_fp_, static_cast<int64_t>(dlba) * 2048LL, SEEK_SET);
        std::fread(buf.data(), 1, secs * 2048u, iso_fp_);

        bool found = false;
        uint32_t off = 0;
        while (off < dsz) {
            uint8_t rl = buf[off];
            if (!rl) { off = ((off / 2048u) + 1u) * 2048u; continue; }
            uint8_t nl = buf[off + 32];
            std::string nm(reinterpret_cast<const char*>(buf.data() + off + 33), nl);
            size_t es = nm.find(';');
            if (es != std::string::npos) nm.erase(es);

            if (_stricmp(nm.c_str(), tok.c_str()) == 0) {
                uint32_t elba = 0, esz = 0;
                std::memcpy(&elba, buf.data() + off + 2, 4);
                std::memcpy(&esz,  buf.data() + off + 10, 4);
                if (is_last) { out_lba = elba; out_size = esz; return true; }
                dlba = elba; dsz = esz; found = true; break;
            }
            off += rl;
        }
        if (!found) return false;
        if (is_last) break;
        start = slash + 1;
    }
    return false;
}

uint32_t IopDevices::iso_read_sectors(uint32_t lba, uint32_t sectors, void* dst) {
    if (!iso_fp_ || !dst || sectors == 0) return 0;
    _fseeki64(iso_fp_, static_cast<int64_t>(lba) * 2048LL, SEEK_SET);
    return static_cast<uint32_t>(std::fread(dst, 2048, sectors, iso_fp_));
}

uint32_t IopDevices::stream_open(uint32_t lba) {
    uint32_t fd = 0;
    for (uint32_t i = 0; i < 56u; ++i) {
        uint32_t cand = 8u + ((next_stream_fd_ - 8u + i) % 56u);
        if (!streams_[cand].open) {
            fd = cand;
            next_stream_fd_ = 8u + ((cand - 8u + 1u) % 56u);
            break;
        }
    }
    if (fd == 0u) {
        fd = next_stream_fd_;
        next_stream_fd_ = 8u + ((fd - 8u + 1u) % 56u);
    }
    streams_[fd] = {true, lba, 0ULL};
    last_stream_lba_ = lba;
    return fd;
}

void IopDevices::stream_close(uint32_t fd) {
    if (fd < streams_.size()) {
        streams_[fd] = {};
    }
}

uint32_t IopDevices::stream_read(uint32_t fd, void* dst, uint32_t bytes) {
    if (!iso_fp_ || !dst || bytes == 0) return 0;
    const bool valid = (fd < streams_.size() && streams_[fd].open);
    const uint32_t lba = valid ? streams_[fd].lba : last_stream_lba_;
    const uint64_t pos = valid ? streams_[fd].pos : 0ULL;
    if (lba == 0u) return 0;
    _fseeki64(iso_fp_, static_cast<int64_t>(lba) * 2048LL + static_cast<int64_t>(pos), SEEK_SET);
    const uint32_t got = static_cast<uint32_t>(std::fread(dst, 1, bytes, iso_fp_));
    if (valid) streams_[fd].pos += got;
    return got;
}

int IopDevices::file_open(const std::string& raw_path, int flags) {
    uint32_t lba = 0, sz = 0;
    if (raw_path.rfind("cdrom", 0) == 0 || iso_lookup(raw_path, lba, sz)) {
        if (!iso_lookup(raw_path, lba, sz)) return -1;
        for (int i = 3; i < 64; ++i) {
            if (!fds_[i].open) {
                fds_[i] = {true, lba, sz, 0, nullptr};
                return i;
            }
        }
        return -1;
    }
    if (raw_path.rfind("mc0:", 0) == 0 || raw_path.rfind("mc1:", 0) == 0 || raw_path.rfind("host", 0) == 0) {
        _mkdir("saves");
        size_t col = raw_path.find(':');
        std::string sub = (col != std::string::npos) ? raw_path.substr(col + 1) : raw_path;
        while (!sub.empty() && (sub[0] == '/' || sub[0] == '\\')) sub.erase(0, 1);
        for (char& c : sub) if (c == '/' || c == '\\') c = '_';
        std::string local = "saves/" + sub;
        FILE* hf = std::fopen(local.c_str(), (flags & 2) ? "wb+" : "rb");
        if (!hf) return -1;
        for (int i = 3; i < 64; ++i) {
            if (!fds_[i].open) {
                fds_[i] = {true, 0, 0, 0, hf};
                return i;
            }
        }
        std::fclose(hf);
    }
    return -1;
}

int IopDevices::file_close(int fd) {
    if (fd >= 3 && fd < 64 && fds_[fd].open) {
        if (fds_[fd].host_fp) std::fclose(fds_[fd].host_fp);
        fds_[fd] = {};
        return 0;
    }
    return -1;
}

uint32_t IopDevices::file_read(int fd, void* dst, uint32_t bytes) {
    if (fd < 3 || fd >= 64 || !fds_[fd].open || !dst) return 0;
    if (fds_[fd].host_fp) return static_cast<uint32_t>(std::fread(dst, 1, bytes, fds_[fd].host_fp));
    if (!iso_fp_) return 0;
    uint32_t rem = fds_[fd].size - fds_[fd].pos;
    uint32_t n = (bytes < rem) ? bytes : rem;
    if (n == 0) return 0;
    _fseeki64(iso_fp_, static_cast<int64_t>(fds_[fd].lba) * 2048LL + fds_[fd].pos, SEEK_SET);
    uint32_t got = static_cast<uint32_t>(std::fread(dst, 1, n, iso_fp_));
    fds_[fd].pos += got;
    return got;
}

uint32_t IopDevices::file_write(int fd, const void* src, uint32_t bytes) {
    if (fd >= 3 && fd < 64 && fds_[fd].open && fds_[fd].host_fp && src) {
        return static_cast<uint32_t>(std::fwrite(src, 1, bytes, fds_[fd].host_fp));
    }
    return 0;
}

uint32_t IopDevices::file_seek(int fd, int32_t offset, int whence) {
    if (fd < 3 || fd >= 64 || !fds_[fd].open) return 0;
    if (fds_[fd].host_fp) {
        std::fseek(fds_[fd].host_fp, offset, whence);
        return static_cast<uint32_t>(std::ftell(fds_[fd].host_fp));
    }
    if (whence == 0) fds_[fd].pos = static_cast<uint32_t>(offset);
    else if (whence == 1) fds_[fd].pos = static_cast<uint32_t>(static_cast<int32_t>(fds_[fd].pos) + offset);
    else if (whence == 2) fds_[fd].pos = static_cast<uint32_t>(static_cast<int32_t>(fds_[fd].size) + offset);
    return fds_[fd].pos;
}

void IopDevices::poll_pad(int port, uint8_t out[32]) {
    if (!out) return;
    std::memset(out, 0, 32);
    out[0] = 0x00; out[1] = 0x79;
    uint16_t btns = 0xFFFFu;
    uint8_t lx = 128, ly = 128, rx = 128, ry = 128;

    JOYINFOEX ji;
    ji.dwSize = sizeof(JOYINFOEX);
    ji.dwFlags = JOY_RETURNALL;
    if (joyGetPosEx((port == 0 ? JOYSTICKID1 : JOYSTICKID2), &ji) == JOYERR_NOERROR) {
        lx = (uint8_t)(ji.dwXpos >> 8);
        ly = (uint8_t)(ji.dwYpos >> 8);
        rx = (uint8_t)(ji.dwZpos >> 8);
        ry = (uint8_t)(ji.dwRpos >> 8);
        if (ji.dwButtons & (1u << 0))  btns &= ~(1u << 15); /* Square */
        if (ji.dwButtons & (1u << 1))  btns &= ~(1u << 14); /* Cross */
        if (ji.dwButtons & (1u << 2))  btns &= ~(1u << 13); /* Circle */
        if (ji.dwButtons & (1u << 3))  btns &= ~(1u << 12); /* Triangle */
        if (ji.dwButtons & (1u << 4))  btns &= ~(1u << 10); /* L1 */
        if (ji.dwButtons & (1u << 5))  btns &= ~(1u << 11); /* R1 */
        if (ji.dwButtons & (1u << 6))  btns &= ~(1u << 8);  /* L2 */
        if (ji.dwButtons & (1u << 7))  btns &= ~(1u << 9);  /* R2 */
        if (ji.dwButtons & (1u << 8))  btns &= ~(1u << 0);  /* Share/Create -> Select */
        if (ji.dwButtons & (1u << 9))  btns &= ~(1u << 3);  /* Options -> Start */
        if (ji.dwButtons & (1u << 10)) btns &= ~(1u << 1);  /* L3 */
        if (ji.dwButtons & (1u << 11)) btns &= ~(1u << 2);  /* R3 */
        if (ji.dwPOV != JOY_POVCENTERED) {
            if (ji.dwPOV >= 31500 || ji.dwPOV <= 4500)  btns &= ~(1u << 4);
            if (ji.dwPOV >= 4500  && ji.dwPOV <= 13500) btns &= ~(1u << 5);
            if (ji.dwPOV >= 13500 && ji.dwPOV <= 22500) btns &= ~(1u << 6);
            if (ji.dwPOV >= 22500 && ji.dwPOV <= 31500) btns &= ~(1u << 7);
        }
    }
    XINPUT_STATE xs{};
    if (port == 0 && XInputGetState(0, &xs) == ERROR_SUCCESS) {
        WORD w = xs.Gamepad.wButtons;
        if (w & XINPUT_GAMEPAD_DPAD_UP)    btns &= ~(1u << 4);
        if (w & XINPUT_GAMEPAD_DPAD_RIGHT) btns &= ~(1u << 5);
        if (w & XINPUT_GAMEPAD_DPAD_DOWN)  btns &= ~(1u << 6);
        if (w & XINPUT_GAMEPAD_DPAD_LEFT)  btns &= ~(1u << 7);
        if (w & XINPUT_GAMEPAD_START)        btns &= ~(1u << 3);
        if (w & XINPUT_GAMEPAD_BACK)         btns &= ~(1u << 0);
        if (w & XINPUT_GAMEPAD_LEFT_SHOULDER)  btns &= ~(1u << 10);
        if (w & XINPUT_GAMEPAD_RIGHT_SHOULDER) btns &= ~(1u << 11);
        if (xs.Gamepad.bLeftTrigger > 64)      btns &= ~(1u << 8);
        if (xs.Gamepad.bRightTrigger > 64)     btns &= ~(1u << 9);
        if (w & XINPUT_GAMEPAD_Y) btns &= ~(1u << 12);
        if (w & XINPUT_GAMEPAD_B) btns &= ~(1u << 13);
        if (w & XINPUT_GAMEPAD_A) btns &= ~(1u << 14);
        if (w & XINPUT_GAMEPAD_X) btns &= ~(1u << 15);
        lx = static_cast<uint8_t>((xs.Gamepad.sThumbLX + 32768) >> 8);
        ly = static_cast<uint8_t>((32767 - xs.Gamepad.sThumbLY) >> 8);
        rx = static_cast<uint8_t>((xs.Gamepad.sThumbRX + 32768) >> 8);
        ry = static_cast<uint8_t>((32767 - xs.Gamepad.sThumbRY) >> 8);
    }
    if (port == 0) {
        if (GetAsyncKeyState(VK_RETURN) & 0x8000) btns &= ~(1u << 3);
        if (GetAsyncKeyState('Z') & 0x8000)       btns &= ~(1u << 14);
        if (GetAsyncKeyState('X') & 0x8000)       btns &= ~(1u << 13);
        if (GetAsyncKeyState('C') & 0x8000)       btns &= ~(1u << 15);
        if (GetAsyncKeyState('V') & 0x8000)       btns &= ~(1u << 12);
        if (GetAsyncKeyState(VK_UP) & 0x8000)     btns &= ~(1u << 4);
        if (GetAsyncKeyState(VK_DOWN) & 0x8000)   btns &= ~(1u << 6);
        if (GetAsyncKeyState(VK_LEFT) & 0x8000)   btns &= ~(1u << 7);
        if (GetAsyncKeyState(VK_RIGHT) & 0x8000)  btns &= ~(1u << 5);
    }
    out[2] = static_cast<uint8_t>(btns & 0xFFu);
    out[3] = static_cast<uint8_t>(btns >> 8);
    out[4] = rx; out[5] = ry; out[6] = lx; out[7] = ly;
}

void IopDevices::init_audio() {
    if (wave_out_) return;
    WAVEFORMATEX wf{};
    wf.wFormatTag = WAVE_FORMAT_PCM;
    wf.nChannels = 2;
    wf.nSamplesPerSec = 48000;
    wf.wBitsPerSample = 16;
    wf.nBlockAlign = 4;
    wf.nAvgBytesPerSec = 48000 * 4;
    HWAVEOUT hwo = nullptr;
    if (waveOutOpen(&hwo, WAVE_MAPPER, &wf, 0, 0, CALLBACK_NULL) == MMSYSERR_NOERROR) {
        wave_out_ = hwo;
    }
}

void IopDevices::submit_audio_pcm(const void* pcm, uint32_t bytes) {
    init_audio();
    if (!wave_out_ || !pcm || bytes < 64 || bytes > 65536) return;
    auto* hdr = static_cast<WAVEHDR*>(std::calloc(1, sizeof(WAVEHDR) + bytes));
    if (!hdr) return;
    hdr->lpData = reinterpret_cast<LPSTR>(hdr + 1);
    hdr->dwBufferLength = bytes;
    std::memcpy(hdr->lpData, pcm, bytes);
    HWAVEOUT hwo = static_cast<HWAVEOUT>(wave_out_);
    waveOutPrepareHeader(hwo, hdr, sizeof(WAVEHDR));
    waveOutWrite(hwo, hdr, sizeof(WAVEHDR));
}

} // namespace ps2

