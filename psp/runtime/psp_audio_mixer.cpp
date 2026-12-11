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