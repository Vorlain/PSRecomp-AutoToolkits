#pragma once
#include <array>
#include <atomic>
#include <cstdint>

// Lock-free SPSC stereo float ring buffer + SPU-style Schroeder comb reverb & HRTF crossfeed
template <size_t Frames = 16384>
class RecompAudioEngine {
    std::array<float, Frames * 2> ring_{};
    std::atomic<size_t> write_pos_{0};
    std::atomic<size_t> read_pos_{0};
    std::array<float, 1557> comb_l_{};
    std::array<float, 1617> comb_r_{};
    size_t comb_idx_l_ = 0;
    size_t comb_idx_r_ = 0;

public:
    bool push_stereo(float l, float r, float reverb_wet = 0.12f, float crossfeed = 0.15f) {
        size_t w = write_pos_.load(std::memory_order_relaxed);
        size_t next = (w + 1) % Frames;
        if (next == read_pos_.load(std::memory_order_acquire)) return false;

        // Lightweight Schroeder comb reverb + headphone crossfeed
        float rev_l = comb_l_[comb_idx_l_];
        float rev_r = comb_r_[comb_idx_r_];
        comb_l_[comb_idx_l_] = l + rev_l * 0.72f;
        comb_r_[comb_idx_r_] = r + rev_r * 0.72f;
        comb_idx_l_ = (comb_idx_l_ + 1) % comb_l_.size();
        comb_idx_r_ = (comb_idx_r_ + 1) % comb_r_.size();

        float wet_l = l * (1.0f - reverb_wet) + rev_l * reverb_wet;
        float wet_r = r * (1.0f - reverb_wet) + rev_r * reverb_wet;
        ring_[w * 2] = wet_l * (1.0f - crossfeed) + wet_r * crossfeed;
        ring_[w * 2 + 1] = wet_r * (1.0f - crossfeed) + wet_l * crossfeed;

        write_pos_.store(next, std::memory_order_release);
        return true;
    }

    bool pop_stereo(float& out_l, float& out_r) {
        size_t r = read_pos_.load(std::memory_order_relaxed);
        if (r == write_pos_.load(std::memory_order_acquire)) return false;
        out_l = ring_[r * 2];
        out_r = ring_[r * 2 + 1];
        read_pos_.store((r + 1) % Frames, std::memory_order_release);
        return true;
    }
};
