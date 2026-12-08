#pragma once
#include <cstdint>
#include <vector>

namespace ps2 {

class GraphicsSynthesizer {
public:
    static constexpr uint32_t kVramSize = 4u * 1024u * 1024u; // 4 MB GS VRAM

    GraphicsSynthesizer();
    ~GraphicsSynthesizer();

    void init_window(const char* title, int width = 640, int height = 448, bool fullscreen = false);
    void pump_frame();

    uint32_t read_priv(uint32_t addr);
    void     write_priv(uint32_t addr, uint32_t val);

    void submit_gif_packet(const uint8_t* data, uint32_t qwc);

    uint32_t packets_processed() const { return gif_packets_; }
    uint32_t primitives_drawn()  const { return prims_drawn_; }
    const uint8_t* vram() const { return vram_.data(); }

private:
    struct Vertex {
        float x = 0.0f, y = 0.0f, z = 0.0f;
        float u = 0.0f, v = 0.0f;
        uint8_t r = 128, g = 128, b = 128, a = 128;
    };

    void write_reg(uint8_t reg, uint64_t val);
    void upload_image_data(const uint8_t* src, uint32_t bytes);
    void vram_write_pixel32(uint32_t dbp_blocks, uint32_t dbw_pages, uint32_t x, uint32_t y, uint32_t col);
    void bind_current_texture();
    void emit_vertex(uint64_t xyz, bool kick);

    std::vector<uint8_t>  vram_;
    std::vector<uint32_t> tex_rgba_;

    uint32_t csr_ = 0x0000000Au; // VSINT + FINISH
    uint32_t imr_ = 0x0000FF00u;

    uint64_t prim_   = 0;
    uint32_t rgba_   = 0x80808080u;
    float    st_s_   = 0.0f, st_t_ = 0.0f, st_q_ = 1.0f;
    uint16_t uv_u_   = 0, uv_v_ = 0;
    uint64_t tex0_   = 0;
    uint64_t bitblt_ = 0;
    uint64_t trxpos_ = 0;
    uint64_t trxreg_ = 0;
    uint32_t trxdir_ = 0;
    uint32_t trx_x_  = 0, trx_y_ = 0;
    int32_t  of_x_   = 2048 * 16, of_y_ = 2048 * 16;

    Vertex   vtx_q_[4]{};
    int      vtx_cnt_     = 0;
    uint32_t gl_tex_      = 0;
    uint32_t gif_packets_ = 0;
    uint32_t prims_drawn_ = 0;

    void* hwnd_ = nullptr;
    void* hdc_  = nullptr;
    void* hrc_  = nullptr;
    int   win_w_ = 640, win_h_ = 448;
};

} // namespace ps2
