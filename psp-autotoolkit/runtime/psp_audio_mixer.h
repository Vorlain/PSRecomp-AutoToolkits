#pragma once
#include <cstdint>
#include <vector>

class PspHostPlatform;

struct PspAudioChannel {
    bool allocated = false;
    uint32_t sample_count = 1024;
    int format = 0; // 0 = Stereo, 0x10 = Mono
    int vol_left = 0x8000;
    int vol_right = 0x8000;
    std::vector<int16_t> ring;
};

struct PspSasVoice {
    bool playing = false;
    bool paused = false;
    bool is_vag = false;
    uint32_t pcm_addr = 0;
    uint32_t pcm_size = 0;
    double vag_s1 = 0.0, vag_s2 = 0.0;
    uint32_t cursor = 0;
    uint32_t pitch = 0x1000;
    int vol_l = 0x1000;
    int vol_r = 0x1000;
};

struct PspBgmStream {
    bool active = false;
    std::vector<int16_t> pcm_stereo;
    size_t read_cursor = 0;
};

class PspAudioMixer {
public:
    static constexpr int MAX_CHANNELS = 8;
    static constexpr int MAX_SAS_VOICES = 32;
    static constexpr int MAX_BGM_STREAMS = 16;

    PspAudioChannel channels[MAX_CHANNELS]{};
    PspSasVoice sas_voices[MAX_SAS_VOICES]{};
    PspBgmStream bgm_streams[MAX_BGM_STREAMS]{};
    uint32_t sas_grain_samples = 256;

    int ch_reserve(int ch, uint32_t sample_count, int format);
    int ch_release(int ch);
    int set_channel_data_len(int ch, uint32_t sample_count);
    int change_channel_volume(int ch, int left_vol, int right_vol);
    int get_channel_rest_len(int ch) const;
    int output_samples(PspHostPlatform& host, int ch, int left_vol, int right_vol, const int16_t* pcm_data);

    // sceSasCore voice synthesis
    void sas_init(uint32_t grain_samples);
    void sas_set_voice_pcm(int voice, uint32_t addr, uint32_t size);
    void sas_set_voice_vag(int voice, uint32_t addr, uint32_t size);
    void sas_set_key_on(uint32_t mask);
    void sas_set_key_off(uint32_t mask);
    void sas_set_pitch(int voice, uint32_t pitch);
    void sas_set_volume(int voice, int left, int right);
    void sas_core_mix(const uint8_t* ram, uint32_t ram_base, uint32_t ram_size, int16_t* out_stereo);

    // Windows Media Foundation MP3 / AAC / ATRAC3+ BGM stream decoding
    int bgm_open_stream(const uint8_t* data, uint32_t size);
    int bgm_decode_frame(PspHostPlatform& host, int handle, int16_t* guest_out, uint32_t max_samples, uint32_t& samples_written, uint32_t& is_end);
    int bgm_remain_frames(int handle) const;
    void bgm_close_stream(int handle);
};