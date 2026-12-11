#pragma once
#include <cstdint>
#include <vector>

class PspRuntime;

struct PspGeAuditStats {
    uint64_t lists_executed = 0;
    uint64_t draw_calls = 0;
    uint64_t triangles_drawn = 0;
    uint64_t sprites_drawn = 0;
    uint64_t untextured_draws = 0;
    uint64_t invalid_addr_faults = 0;
};

class PspGeGpu {
public:
    uint32_t fbp = 0x04000000u;
    uint32_t fbw = 512;
    uint32_t psm = 3; // 0=5650, 1=5551, 2=4444, 3=8888
    uint32_t zbp = 0x04088000u;
    uint32_t zbw = 512;

    uint32_t vaddr = 0;
    uint32_t iaddr = 0;
    uint32_t base_addr = 0;
    uint32_t offset_addr = 0;
    uint32_t origin_addr = 0;
    uint32_t vtype = 0;

    int32_t scissor_x1 = 0, scissor_y1 = 0, scissor_x2 = 480, scissor_y2 = 272;
    float viewport_sx = 240.0f, viewport_sy = -136.0f, viewport_sz = 32767.0f;
    float viewport_tx = 2048.0f, viewport_ty = 2048.0f, viewport_tz = 32767.0f;
    float offset_x = 1808.0f, offset_y = 1912.0f;

    bool tex_enable = false;
    bool tex_swizzle = false;
    bool depth_test_enable = false;
    bool alpha_blend_enable = false;
    uint32_t depth_func = 2;
    uint32_t alpha_op = 0, alpha_src = 0, alpha_dst = 0;
    uint32_t ambient_color = 0xFFFFFFFFu;

    uint32_t tbp[8]{};
    uint32_t tbw[8]{};
    uint32_t twidth[8]{};
    uint32_t theight[8]{};
    uint32_t tpsm = 3;

    uint32_t clut_addr = 0;
    uint32_t clut_mode = 0;
    uint32_t clut_palette[256]{};

    float world_mtx[16]{1,0,0,0, 0,1,0,0, 0,0,1,0, 0,0,0,1};
    float view_mtx[16]{1,0,0,0, 0,1,0,0, 0,0,1,0, 0,0,0,1};
    float proj_mtx[16]{1,0,0,0, 0,1,0,0, 0,0,1,0, 0,0,0,1};
    float bone_mtx[8][16]{};
    uint32_t world_idx = 0, view_idx = 0, proj_idx = 0, bone_idx = 0;

    std::vector<uint16_t> zbuffer;
    PspGeAuditStats audit{};
    bool audit_enabled = false;

    PspGeGpu();
    int enqueue_list(PspRuntime& rt, uint32_t list_addr, uint32_t stall_addr, bool head = false);
    void execute_list(PspRuntime& rt, uint32_t list_addr, uint32_t stall_addr);
    void write_audit_report(const char* path = "ge_render_audit.txt") const;

private:
    struct Vertex {
        float x = 0, y = 0, z = 0, w = 1;
        float u = 0, v = 0;
        uint32_t color = 0xFFFFFFFFu;
    };

    Vertex decode_vertex(const PspRuntime& rt, uint32_t addr, uint32_t& stride_out) const;
    uint32_t sample_texture(const PspRuntime& rt, float u, float v) const;
    void draw_primitive(PspRuntime& rt, uint32_t prim_type, uint32_t count);
    void raster_triangle(PspRuntime& rt, const Vertex& v0, const Vertex& v1, const Vertex& v2);
    void raster_sprite(PspRuntime& rt, const Vertex& v0, const Vertex& v1);
    void put_pixel(PspRuntime& rt, int x, int y, uint16_t z, uint32_t rgba);
};