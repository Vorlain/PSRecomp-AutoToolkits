#pragma once
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

uint8_t* ps2_cpp_get_ram(void);
void     ps2_cpp_boot_init(const char* iso_path, const char* title, int w, int h, int fullscreen);
void     ps2_cpp_tick_frame(void);
int      ps2_cpp_load_erx_from_iso(const char* iso_erx_path);
uint32_t ps2_cpp_iso_read_sectors(uint32_t lba, uint32_t sectors, void* dst);
void     ps2_host_pump_frame(void);
void*    ps2_ptr(uint32_t addr);
uint8_t  ps2_rd8(uint32_t addr);
uint16_t ps2_rd16(uint32_t addr);
uint32_t ps2_rd32(uint32_t addr);
uint64_t ps2_rd64(uint32_t addr);
void     ps2_wr8(uint32_t addr, uint8_t v);
void     ps2_wr16(uint32_t addr, uint16_t v);
void     ps2_wr32(uint32_t addr, uint32_t v);
void     ps2_wr64(uint32_t addr, uint64_t v);
void     ps2_sdk_hle_dispatch(int lib_id, int ord_idx);
void     ps2_hle_sif_init_rpc(void);
void     ps2_hle_sif_bind_rpc(void);
void     ps2_hle_sif_call_rpc(void);
void     ps2_hle_sif_check_stat_rpc(void);
void     ps2_hle_sif_register_rpc(void);
void     ps2_hle_sif_set_rpc_queue(void);
void     ps2_hle_sif_rpc_loop(void);
void     ps2_hle_sif_dma_packet(uint32_t src, uint32_t sz);
uint32_t ps2_cpp_gif_packets(void);
uint32_t ps2_cpp_prims_drawn(void);

#ifdef __cplusplus
}
#endif
