#ifndef PS2_EE_H
#define PS2_EE_H

#include <stdint.h>
#include <stddef.h>

#define PS2_RAM_SIZE     (32u * 1024u * 1024u)
#define PS2_SCRATCH_BASE 0x70000000u
#define PS2_SCRATCH_SIZE (16u * 1024u)

typedef union {
    uint8_t  u8[16];
    int8_t   s8[16];
    uint16_t u16[8];
    int16_t  s16[8];
    uint32_t u32[4];
    int32_t  s32[4];
    uint64_t u64[2];
    int64_t  s64[2];
    float    f32[4];
} ps2_qword_t;

typedef struct {
    ps2_qword_t r[32];
    uint64_t    hi, lo, hi1, lo1;
    uint32_t    sa, pc;
    float       f[32];
    uint32_t    fcr31;
    uint32_t    cop0[32];
    float       vf[32][4];
    uint32_t    vi[16];
    uint32_t    vu0_status, vu0_mac, vu0_clip;
} ps2_cpu_t;

typedef void (*ps2_fn_t)(void);

extern ps2_cpu_t g_ee;
extern uint8_t  *g_ee_ram;
extern uint8_t   g_ee_scratch[PS2_SCRATCH_SIZE];
extern volatile uint32_t g_last_call_pc;

void ps2_ee_init(void);
void ps2_ee_reset(void);
void ps2_ee_register(uint32_t addr, ps2_fn_t fn);
void ps2_ee_call(uint32_t addr);
void ps2_erx_stub_call(uint32_t stub_addr);
int  ps2_ee_load_image(const char *bin_path, uint32_t base_addr);

void    *ps2_ptr(uint32_t addr);
uint8_t  ps2_rd8(uint32_t addr);
uint16_t ps2_rd16(uint32_t addr);
uint32_t ps2_rd32(uint32_t addr);
uint64_t ps2_rd64(uint32_t addr);
ps2_qword_t ps2_rd128(uint32_t addr);

void ps2_wr8(uint32_t addr, uint8_t val);
void ps2_wr16(uint32_t addr, uint16_t val);
void ps2_wr32(uint32_t addr, uint32_t val);
void ps2_wr64(uint32_t addr, uint64_t val);
void ps2_wr128(uint32_t addr, ps2_qword_t val);

#endif
