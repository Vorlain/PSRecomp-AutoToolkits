#ifndef PS2_SIF_SERVER_H
#define PS2_SIF_SERVER_H

#include "ps2_ee.h"
#include "ps2_bridge.h"

static inline void handle_sif_packet(uint32_t src, uint32_t sz) {
    ps2_hle_sif_dma_packet(src, sz);
}

#endif
