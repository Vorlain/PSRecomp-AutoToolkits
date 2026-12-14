#pragma once
#include <chrono>
#include <cstdint>
#include <cstring>
#include <immintrin.h>
#include <thread>

// Sub-millisecond hybrid sleep + _mm_pause() frame pacer for stutter-free 60/120/240 FPS
class RecompFramePacer {
    using Clock = std::chrono::high_resolution_clock;
    Clock::time_point last_frame_ = Clock::now();
    double target_fps_ = 60.0;

public:
    explicit RecompFramePacer(double target_fps = 60.0) : target_fps_(target_fps) {}
    void set_target_fps(double fps) { target_fps_ = (fps > 1.0) ? fps : 60.0; }

    void wait_next_frame() {
        auto frame_dur = std::chrono::duration_cast<Clock::duration>(
            std::chrono::duration<double>(1.0 / target_fps_));
        auto deadline = last_frame_ + frame_dur;
        auto now = Clock::now();

        if (deadline > now + std::chrono::milliseconds(2)) {
            std::this_thread::sleep_until(deadline - std::chrono::milliseconds(2));
        }
        while (Clock::now() < deadline) {
            _mm_pause();
        }
        last_frame_ = Clock::now();
    }
};

// High-throughput DMA memory copy for SPU Local Store, VIF/GIF, and GPU command buffers
inline void recomp_fast_dma_copy(void* dst, const void* src, size_t bytes) {
    std::memcpy(dst, src, bytes);
}
