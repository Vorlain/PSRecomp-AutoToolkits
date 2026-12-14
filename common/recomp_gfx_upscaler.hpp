#pragma once
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <filesystem>
#include <string>
#include <unordered_map>
#include <vector>

// Fast 64-bit FNV-1a VRAM texture fingerprint for HD texture pack dumping/replacement
inline uint64_t recomp_hash_texture(const void* data, size_t bytes) {
    const auto* p = static_cast<const uint8_t*>(data);
    uint64_t h = 14695981039346656037ull;
    for (size_t i = 0; i < bytes; ++i) {
        h ^= p[i];
        h *= 1099511628211ull;
    }
    return h;
}

// Spatial edge-adaptive sharpening filter (RCAS-style) for crisp 240p/544p/720p -> 4K scaling
inline void recomp_rcas_sharpen_rgba8(uint32_t* pixels, uint32_t w, uint32_t h, float sharpness = 0.35f) {
    if (!pixels || w < 3 || h < 3) return;
    std::vector<uint32_t> src(pixels, pixels + static_cast<size_t>(w) * h);
    auto lum = [](uint32_t c) -> float {
        float r = static_cast<float>(c & 0xFF);
        float g = static_cast<float>((c >> 8) & 0xFF);
        float b = static_cast<float>((c >> 16) & 0xFF);
        return 0.299f * r + 0.587f * g + 0.114f * b;
    };
    for (uint32_t y = 1; y < h - 1; ++y) {
        for (uint32_t x = 1; x < w - 1; ++x) {
            size_t idx = static_cast<size_t>(y) * w + x;
            uint32_t c = src[idx];
            float lc = lum(c);
            float avg = 0.25f * (lum(src[idx - 1]) + lum(src[idx + 1]) + lum(src[idx - w]) + lum(src[idx + w]));
            float delta = (lc - avg) * sharpness;
            int r = std::clamp(static_cast<int>((c & 0xFF) + delta), 0, 255);
            int g = std::clamp(static_cast<int>(((c >> 8) & 0xFF) + delta), 0, 255);
            int b = std::clamp(static_cast<int>(((c >> 16) & 0xFF) + delta), 0, 255);
            pixels[idx] = (c & 0xFF000000u) | (static_cast<uint32_t>(b) << 16) | (static_cast<uint32_t>(g) << 8) | static_cast<uint32_t>(r);
        }
    }
}
