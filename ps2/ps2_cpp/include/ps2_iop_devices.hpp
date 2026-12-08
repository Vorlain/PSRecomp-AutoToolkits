#pragma once
#include <cstdint>
#include <cstdio>
#include <string>
#include <array>

namespace ps2 {

class IopDevices {
public:
    IopDevices();
    ~IopDevices();

    bool open_iso(const std::string& path);
    bool is_iso_open() const { return iso_fp_ != nullptr; }
    bool iso_lookup(const std::string& raw_path, uint32_t& out_lba, uint32_t& out_size);
    uint32_t iso_read_sectors(uint32_t lba, uint32_t sectors, void* dst);

    uint32_t stream_open(uint32_t lba);
    void     stream_close(uint32_t fd);
    uint32_t stream_read(uint32_t fd, void* dst, uint32_t bytes);

    int      file_open(const std::string& raw_path, int flags);
    int      file_close(int fd);
    uint32_t file_read(int fd, void* dst, uint32_t bytes);
    uint32_t file_write(int fd, const void* src, uint32_t bytes);
    uint32_t file_seek(int fd, int32_t offset, int whence);

    void poll_pad(int port, uint8_t out_32[32]);
    void init_audio();
    void submit_audio_pcm(const void* pcm, uint32_t bytes);

private:
    struct FileHandle {
        bool open = false;
        uint32_t lba = 0;
        uint32_t size = 0;
        uint32_t pos = 0;
        FILE* host_fp = nullptr;
    };

    struct StreamHandle {
        bool open = false;
        uint32_t lba = 0;
        uint64_t pos = 0;
    };

    FILE* iso_fp_ = nullptr;
    std::array<FileHandle, 64> fds_{};
    std::array<StreamHandle, 64> streams_{};
    uint32_t next_stream_fd_ = 8u;
    uint32_t last_stream_lba_ = 0u;
    void* wave_out_ = nullptr;
};

} // namespace ps2
