#ifndef PS2_NET_H
#define PS2_NET_H

#include <stdint.h>

void ps2_net_init(void);
void ps2_net_shutdown(void);
void ps2_net_dispatch(int lib_id, int ord_idx);

#endif
