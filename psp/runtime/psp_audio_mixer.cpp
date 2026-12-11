#include "psp_audio_mixer.h"
#include "psp_window.h"
#include <algorithm>
#include <cstring>

int PspAudioMixer::ch_reserve(int ch, uint32_t sample_count, int format) {
    if (ch < 0) {
        for (int i = 0; i < MAX_CHANNELS; ++i) {
            if (!channels[i].allocated) { ch = i; break; }
        }
    }
    if (ch < 0 || ch >= MAX_CHANNELS) return (int)0x80260003u;
    channels[ch].allocated = true;
    channels[ch].sample_count = sample_count > 0 ? sample_count : 1024;
    channels[ch].format = format;
    channels[ch].vol_left = 0x8000;
    channels[ch].vol_right = 0x8000;
    return ch;
}

int PspAudioMixer::ch_release(int ch) {
    if (ch < 0 || ch >= MAX_CHANNELS) return (int)0x80260001u;
    channels[ch].allocated = false;
    channels[ch].ring.clear();
    return 0;
}

int PspAudioMixer::set_channel_data_len(int ch, uint32_t sample_count) {
    if (ch < 0 || ch >= MAX_CHANNELS || !channels[ch].allocated) return (int)0x80260001u;
    channels[ch].sample_count = sample_count;
    return 0;
}

int PspAudioMixer::change_channel_volume(int ch, int left_vol, int right_vol) {
    if (ch < 0 || ch >= MAX_CHANNELS || !channels[ch].allocated) return (int)0x80260001u;
    if (left_vol >= 0) channels[ch].vol_left = left_vol;
    if (right_vol >= 0) channels[ch].vol_right = right_vol;
    return 0;
}

int PspAudioMixer::get_channel_rest_len(int ch) const {
    if (ch < 0 || ch >= MAX_CHANNELS || !channels[ch].allocated) return 0;
    return (int)(channels[ch].ring.size() / 2);
}

int PspAudioMixer::output_samples(PspHostPlatform& host, int ch, int left_vol, int right_vol, const int16_t* pcm_data) {
    if (!pcm_data) return 0;
    uint32_t frames = 1024;
    int fmt = 0;
    int vl = left_vol >= 0 ? left_vol : 0x8000;
    int vr = right_vol >= 0 ? right_vol : 0x8000;

    if (ch >= 0 && ch < MAX_CHANNELS && channels[ch].allocated) {
        frames = channels[ch].sample_count;
        fmt = channels[ch].format;
        if (left_vol < 0) vl = channels[ch].vol_left;
        if (right_vol < 0) vr = channels[ch].vol_right;
    }

    std::vector<int16_t> stereo(frames * 2, 0);
    for (uint32_t i = 0; i < frames; ++i) {
        int32_t sl = (fmt == 0x10) ? pcm_data[i] : pcm_data[i * 2 + 0];
        int32_t sr = (fmt == 0x10) ? pcm_data[i] : pcm_data[i * 2 + 1];
        sl = (sl * vl) >> 15;
        sr = (sr * vr) >> 15;
        stereo[i * 2 + 0] = (int16_t)std::clamp(sl, -32768, 32767);
        stereo[i * 2 + 1] = (int16_t)std::clamp(sr, -32768, 32767);
    }

    host.play_audio_pcm16(stereo.data(), (int)frames, 2);
    return (int)frames;
}

void PspAudioMixer::sas_init(uint32_t grain_samples) {
    sas_grain_samples = grain_samples > 0 ? grain_samples : 256;
    for (auto& v : sas_voices) v = PspSasVoice{};
}

void PspAudioMixer::sas_set_voice_pcm(int voice, uint32_t addr, uint32_t size) {
    if (voice < 0 || voice >= MAX_SAS_VOICES) return;
    sas_voices[voice].is_vag = false;
    sas_voices[voice].pcm_addr = addr;
    sas_voices[voice].pcm_size = size;
    sas_voices[voice].cursor = 0;
}

void PspAudioMixer::sas_set_voice_vag(int voice, uint32_t addr, uint32_t size) {
    if (voice < 0 || voice >= MAX_SAS_VOICES) return;
    sas_voices[voice].is_vag = true;
    sas_voices[voice].pcm_addr = addr;
    sas_voices[voice].pcm_size = size;
    sas_voices[voice].cursor = 0;
    sas_voices[voice].vag_s1 = 0.0;
    sas_voices[voice].vag_s2 = 0.0;
}

static int16_t decode_vag_sample(const uint8_t* vag_data, uint32_t sample_idx, double& s1, double& s2) {
    static const double f[5][2] = { {0.0, 0.0}, {60.0/64.0, 0.0}, {115.0/64.0, -52.0/64.0}, {98.0/64.0, -55.0/64.0}, {122.0/64.0, -60.0/64.0} };
    uint32_t blk = sample_idx / 28u;
    uint32_t off = sample_idx % 28u;
    const uint8_t* b = vag_data + blk * 16u;
    int shift = b[0] & 0x0F;
    int pred = (b[0] >> 4) & 0x0F;
    if (pred > 4) pred = 0;
    uint8_t byte_val = b[2 + (off >> 1)];
    int nibble = (off & 1) ? ((byte_val >> 4) & 0x0F) : (byte_val & 0x0F);
    int16_t d = (int16_t)(nibble << 12);
    double sample = (double)(d >> shift) + s1 * f[pred][0] + s2 * f[pred][1];
    s2 = s1;
    s1 = sample;
    return (int16_t)std::clamp((int)sample, -32768, 32767);
}

void PspAudioMixer::sas_set_key_on(uint32_t mask) {
    for (int i = 0; i < MAX_SAS_VOICES; ++i) {
        if (mask & (1u << i)) { sas_voices[i].playing = true; sas_voices[i].cursor = 0; }
    }
}

void PspAudioMixer::sas_set_key_off(uint32_t mask) {
    for (int i = 0; i < MAX_SAS_VOICES; ++i) {
        if (mask & (1u << i)) sas_voices[i].playing = false;
    }
}

void PspAudioMixer::sas_set_pitch(int voice, uint32_t pitch) {
    if (voice >= 0 && voice < MAX_SAS_VOICES) sas_voices[voice].pitch = pitch;
}

void PspAudioMixer::sas_set_volume(int voice, int left, int right) {
    if (voice >= 0 && voice < MAX_SAS_VOICES) {
        sas_voices[voice].vol_l = left;
        sas_voices[voice].vol_r = right;
    }
}

void PspAudioMixer::sas_core_mix(const uint8_t* ram, uint32_t ram_base, uint32_t ram_size, int16_t* out_stereo) {
    if (!out_stereo) return;
    std::memset(out_stereo, 0, sas_grain_samples * 2 * sizeof(int16_t));
    for (auto& v : sas_voices) {
        if (!v.playing || v.pcm_addr == 0 || v.pcm_size < 2) continue;
        uint32_t phys = v.pcm_addr & 0x3FFFFFFFu;
        if (phys < ram_base || phys + v.pcm_size > ram_base + ram_size) continue;
        const uint8_t* raw_ptr = ram + (phys - ram_base);
        const int16_t* src = reinterpret_cast<const int16_t*>(raw_ptr);
        uint32_t max_samples = v.is_vag ? ((v.pcm_size / 16u) * 28u) : (v.pcm_size / 2u);
        for (uint32_t i = 0; i < sas_grain_samples; ++i) {
            uint32_t idx = v.cursor >> 12;
            if (idx >= max_samples) { v.playing = false; break; }
            int32_t s = v.is_vag ? decode_vag_sample(raw_ptr, idx, v.vag_s1, v.vag_s2) : src[idx];
            int32_t l = out_stereo[i * 2 + 0] + ((s * v.vol_l) >> 12);
            int32_t r = out_stereo[i * 2 + 1] + ((s * v.vol_r) >> 12);
            out_stereo[i * 2 + 0] = (int16_t)std::clamp(l, -32768, 32767);
            out_stereo[i * 2 + 1] = (int16_t)std::clamp(r, -32768, 32767);
            v.cursor += v.pitch;
        }
    }
}
#define NOMINMAX
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <objbase.h>
#include <shlwapi.h>
#include <mfapi.h>
#include <mfidl.h>
#include <mfreadwrite.h>

static bool decode_with_wmf(const uint8_t* data, uint32_t size, std::vector<int16_t>& out_pcm) {
    if (!data || size == 0) return false;

    using PFN_MFStartup = HRESULT(WINAPI*)(ULONG, DWORD);
    using PFN_MFCreateSourceReaderFromByteStream = HRESULT(WINAPI*)(IMFByteStream*, IMFAttributes*, IMFSourceReader**);
    using PFN_MFCreateMFByteStreamOnStream = HRESULT(WINAPI*)(IStream*, IMFByteStream**);
    using PFN_MFCreateMediaType = HRESULT(WINAPI*)(IMFMediaType**);

    static HMODULE hMfPlat = LoadLibraryA("mfplat.dll");
    static HMODULE hMfRw = LoadLibraryA("mfreadwrite.dll");
    static HMODULE hShlwapi = LoadLibraryA("shlwapi.dll");
    if (!hMfPlat || !hMfRw || !hShlwapi) return false;

    auto pMFStartup = reinterpret_cast<PFN_MFStartup>(GetProcAddress(hMfPlat, "MFStartup"));
    auto pMFCreateSourceReaderFromByteStream = reinterpret_cast<PFN_MFCreateSourceReaderFromByteStream>(GetProcAddress(hMfRw, "MFCreateSourceReaderFromByteStream"));
    auto pMFCreateMFByteStreamOnStream = reinterpret_cast<PFN_MFCreateMFByteStreamOnStream>(GetProcAddress(hMfPlat, "MFCreateMFByteStreamOnStream"));
    auto pMFCreateMediaType = reinterpret_cast<PFN_MFCreateMediaType>(GetProcAddress(hMfPlat, "MFCreateMediaType"));
    using PFN_SHCreateMemStream = IStream*(WINAPI*)(const BYTE*, UINT);
    auto pSHCreateMemStream = reinterpret_cast<PFN_SHCreateMemStream>(GetProcAddress(hShlwapi, "SHCreateMemStream"));

    if (!pMFStartup || !pMFCreateSourceReaderFromByteStream || !pMFCreateMFByteStreamOnStream || !pMFCreateMediaType || !pSHCreateMemStream)
        return false;

    CoInitializeEx(nullptr, COINIT_MULTITHREADED);
    pMFStartup(MF_VERSION, 0);

    IStream* mem_stream = pSHCreateMemStream(data, size);
    if (!mem_stream) return false;

    IMFByteStream* mf_byte_stream = nullptr;
    if (FAILED(pMFCreateMFByteStreamOnStream(mem_stream, &mf_byte_stream))) {
        mem_stream->Release();
        return false;
    }

    IMFSourceReader* reader = nullptr;
    if (FAILED(pMFCreateSourceReaderFromByteStream(mf_byte_stream, nullptr, &reader))) {
        mf_byte_stream->Release();
        mem_stream->Release();
        return false;
    }

    IMFMediaType* pcm_type = nullptr;
    if (SUCCEEDED(pMFCreateMediaType(&pcm_type))) {
        pcm_type->SetGUID(MF_MT_MAJOR_TYPE, MFMediaType_Audio);
        pcm_type->SetGUID(MF_MT_SUBTYPE, MFAudioFormat_PCM);
        pcm_type->SetUINT32(MF_MT_AUDIO_NUM_CHANNELS, 2);
        pcm_type->SetUINT32(MF_MT_AUDIO_SAMPLES_PER_SECOND, 44100);
        pcm_type->SetUINT32(MF_MT_AUDIO_BITS_PER_SAMPLE, 16);
        reader->SetCurrentMediaType((DWORD)MF_SOURCE_READER_FIRST_AUDIO_STREAM, nullptr, pcm_type);
        pcm_type->Release();
    }

    out_pcm.clear();
    while (true) {
        DWORD flags = 0;
        IMFSample* sample = nullptr;
        HRESULT hr = reader->ReadSample((DWORD)MF_SOURCE_READER_FIRST_AUDIO_STREAM, 0, nullptr, &flags, nullptr, &sample);
        if (FAILED(hr) || (flags & MF_SOURCE_READERF_ENDOFSTREAM)) {
            if (sample) sample->Release();
            break;
        }
        if (sample) {
            IMFMediaBuffer* buf = nullptr;
            if (SUCCEEDED(sample->ConvertToContiguousBuffer(&buf))) {
                BYTE* ptr = nullptr;
                DWORD len = 0;
                if (SUCCEEDED(buf->Lock(&ptr, nullptr, &len)) && ptr && len >= 2) {
                    size_t count = len / 2;
                    size_t old_sz = out_pcm.size();
                    out_pcm.resize(old_sz + count);
                    std::memcpy(out_pcm.data() + old_sz, ptr, count * 2);
                    buf->Unlock();
                }
                buf->Release();
            }
            sample->Release();
        }
    }

    reader->Release();
    mf_byte_stream->Release();
    mem_stream->Release();
    return !out_pcm.empty();
}

int PspAudioMixer::bgm_open_stream(const uint8_t* data, uint32_t size) {
    int slot = -1;
    for (int i = 1; i < MAX_BGM_STREAMS; ++i) {
        if (!bgm_streams[i].active) { slot = i; break; }
    }
    if (slot < 0) return -1;

    bgm_streams[slot].active = true;
    bgm_streams[slot].read_cursor = 0;
    bgm_streams[slot].pcm_stereo.clear();
    decode_with_wmf(data, size, bgm_streams[slot].pcm_stereo);
    return slot;
}

int PspAudioMixer::bgm_decode_frame(PspHostPlatform& host, int handle, int16_t* guest_out, uint32_t max_samples, uint32_t& samples_written, uint32_t& is_end) {
    samples_written = max_samples;
    is_end = 0;
    if (handle <= 0 || handle >= MAX_BGM_STREAMS || !bgm_streams[handle].active) {
        if (guest_out) std::memset(guest_out, 0, max_samples * 4);
        is_end = 1;
        return 0;
    }

    auto& st = bgm_streams[handle];
    size_t total_frames = st.pcm_stereo.size() / 2;
    if (total_frames == 0) {
        if (guest_out) std::memset(guest_out, 0, max_samples * 4);
        return 0;
    }

    size_t avail = (st.read_cursor < total_frames) ? (total_frames - st.read_cursor) : 0;
    uint32_t to_copy = (uint32_t)(std::min<size_t>)(max_samples, avail);
    if (to_copy > 0) {
        const int16_t* src = st.pcm_stereo.data() + st.read_cursor * 2;
        if (guest_out) std::memcpy(guest_out, src, to_copy * 4);
        host.play_audio_pcm16(src, (int)to_copy, 2);
        st.read_cursor += to_copy;
    }
    if (to_copy < max_samples && guest_out) {
        std::memset(guest_out + to_copy * 2, 0, (max_samples - to_copy) * 4);
    }
    samples_written = to_copy;
    is_end = (st.read_cursor >= total_frames) ? 1u : 0u;
    return 0;
}

int PspAudioMixer::bgm_remain_frames(int handle) const {
    if (handle <= 0 || handle >= MAX_BGM_STREAMS || !bgm_streams[handle].active) return 0;
    const auto& st = bgm_streams[handle];
    size_t total_frames = st.pcm_stereo.size() / 2;
    return (st.read_cursor < total_frames) ? (int)((total_frames - st.read_cursor) / 1152u) : 0;
}

void PspAudioMixer::bgm_close_stream(int handle) {
    if (handle > 0 && handle < MAX_BGM_STREAMS) {
        bgm_streams[handle].active = false;
        bgm_streams[handle].pcm_stereo.clear();
        bgm_streams[handle].read_cursor = 0;
    }
}
