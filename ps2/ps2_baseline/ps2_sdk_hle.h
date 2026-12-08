#ifndef PS2_SDK_HLE_H
#define PS2_SDK_HLE_H

#include <stdint.h>

/* Library IDs for direct ERX import stub dispatch:
 *  1 = PsuLauncher
 *  2 = libgraph
 *  3 = libdma
 *  4 = libcdvd
 *  5 = fileio
 *  6 = libpad2 / libvib
 *  7 = libsdr
 *  8 = libmc2
 *  9 = libscf / libusbkb / timer / misc
 * 10..14 = ps2_net_dispatch (libeenet, eenetctl, netcnfif, netglue, ent_smap)
 */
void ps2_sdk_hle_dispatch(int lib_id, int ord_idx);

#endif
