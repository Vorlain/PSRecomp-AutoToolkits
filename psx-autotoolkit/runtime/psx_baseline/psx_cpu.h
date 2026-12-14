#pragma once
#include <stdint.h>
#include <stddef.h>

#ifdef __cplusplus
extern "C" {
#endif

#define PSX_RAM_SIZE        (2 * 1024 * 1024)
#define PSX_SCRATCHPAD_SIZE 1024
#define PSX_BIOS_SIZE       (512 * 1024)

typedef struct PSXContext PSXContext;
typedef void (*PSXFunc)(PSXContext* ctx);

struct PSXContext {
    uint32_t r[32];
    uint32_t hi, lo, pc;
    uint32_t cop0[32];
    uint32_t gte_data[32];
    uint32_t gte_ctrl[32];

    uint8_t* ram;
    uint8_t* scratchpad;
    uint8_t* bios;
    PSXFunc* func_table;

    uint32_t gpu_stat;
    int      running;
    uint64_t cycles;
};

void     psx_init(PSXContext* ctx);
void     psx_destroy(PSXContext* ctx);
uint8_t  psx_read8(PSXContext* ctx, uint32_t addr);
uint16_t psx_read16(PSXContext* ctx, uint32_t addr);
uint32_t psx_read32(PSXContext* ctx, uint32_t addr);
void     psx_write8(PSXContext* ctx, uint32_t addr, uint8_t val);
void     psx_write16(PSXContext* ctx, uint32_t addr, uint16_t val);
void     psx_write32(PSXContext* ctx, uint32_t addr, uint32_t val);

void     psx_bind_func(PSXContext* ctx, uint32_t addr, PSXFunc fn);
void     psx_call_indirect(PSXContext* ctx, uint32_t addr);
void     psx_syscall(PSXContext* ctx, uint32_t code);
void     psx_trigger_irq(PSXContext* ctx);
uint32_t psx_lwl(PSXContext* ctx, uint32_t addr, uint32_t rt);
uint32_t psx_lwr(PSXContext* ctx, uint32_t addr, uint32_t rt);
void     psx_swl(PSXContext* ctx, uint32_t addr, uint32_t rt);
void     psx_swr(PSXContext* ctx, uint32_t addr, uint32_t rt);
uint32_t psx_gte_mfc2(PSXContext* ctx, uint32_t rd);
uint32_t psx_gte_cfc2(PSXContext* ctx, uint32_t rd);
void     psx_gte_mtc2(PSXContext* ctx, uint32_t rd, uint32_t val);
void     psx_gte_ctc2(PSXContext* ctx, uint32_t rd, uint32_t val);
void     psx_gte_exec(PSXContext* ctx, uint32_t word);
void     psx_interp_step(PSXContext* ctx, uint32_t pc, uint32_t word);
void     psx_register_lifted_functions(PSXContext* ctx, uint32_t load_base);

// GPU / CDROM / SPU hooks (implemented in psx_gpu_cdrom.c)
void     psx_gpu_write_gp0(PSXContext* ctx, uint32_t val);
void     psx_gpu_write_gp1(PSXContext* ctx, uint32_t val);
uint32_t psx_gpu_read_gp0(PSXContext* ctx);
void     psx_gpu_dma2(PSXContext* ctx, uint32_t madr, uint32_t bcr, uint32_t chcr);
void     psx_gpu_present(PSXContext* ctx);
int      psx_cdrom_open(const char* path);
uint8_t  psx_cdrom_get_irq(void);
uint32_t psx_cdrom_read8(uint32_t phys);
void     psx_cdrom_write8(uint32_t phys, uint8_t val);
void     psx_cdrom_dma3(PSXContext* ctx, uint32_t madr, uint32_t bcr);
void     psx_on_cdrom_dma3(PSXContext* ctx, uint32_t start_lba, uint32_t dst_addr, uint32_t byte_len);uint32_t psx_hw_read32(PSXContext* ctx, uint32_t phys);
void     psx_hw_write32(PSXContext* ctx, uint32_t phys, uint32_t val);

#ifdef __cplusplus
}
#endif







