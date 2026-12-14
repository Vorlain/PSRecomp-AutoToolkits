#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <mmsystem.h>
#include <xinput.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <direct.h>
#include "ps2_ee.h"
#include "ps2_net.h"
#include "ps2_sdk_hle.h"

#pragma comment(lib, "winmm.lib")
#pragma comment(lib, "xinput.lib")

extern void ps2_host_pump_frame(void);
extern void ps2_fire_vblank_handlers(void);
extern void ps2_gif_parse_packet(const uint8_t *data, uint32_t qwc);
extern void ps2_set_iso_file(const char *iso_path);

/* Direct ISO9660 accessors from ps2_sif_server.h */
static FILE *g_hle_iso = NULL;
static char  g_hle_iso_path[512];

static FILE *hle_get_iso(void) {
    if (!g_hle_iso) {
        char dir[512];
        GetModuleFileNameA(NULL, dir, sizeof(dir));
        strcpy(g_hle_iso_path, "GameData/disc.iso");
        g_hle_iso = fopen(g_hle_iso_path, "rb");
    }
    return g_hle_iso;
}

static int hle_iso_lookup(const char *raw, uint32_t *out_lba, uint32_t *out_sz) {
    FILE *fp = hle_get_iso();
    if (!fp || !raw) return 0;
    char clean[256];
    const char *p = raw;
    if (strncmp(p, "cdrom0:", 7) == 0) p += 7;
    else if (strncmp(p, "cdrom:", 6) == 0) p += 6;
    while (*p == '\\' || *p == '/') p++;
    strncpy(clean, p, sizeof(clean) - 1);
    clean[sizeof(clean) - 1] = 0;
    char *semi = strchr(clean, ';');
    if (semi) *semi = 0;

    uint8_t pvd[2048];
    _fseeki64(fp, 16LL * 2048LL, SEEK_SET);
    if (fread(pvd, 1, 2048, fp) != 2048) return 0;
    uint32_t dlba = *(uint32_t *)(pvd + 158), dsz = *(uint32_t *)(pvd + 166);

    char *tok = strtok(clean, "\\/");
    while (tok) {
        char *nxt = strtok(NULL, "\\/");
        int found = 0;
        uint32_t secs = (dsz + 2047u) / 2048u;
        uint8_t *buf = (uint8_t *)malloc(secs * 2048u);
        if (!buf) return 0;
        _fseeki64(fp, (int64_t)dlba * 2048LL, SEEK_SET);
        fread(buf, 1, secs * 2048u, fp);
        uint32_t off = 0;
        while (off < dsz) {
            uint8_t rl = buf[off];
            if (!rl) { off = ((off / 2048u) + 1u) * 2048u; continue; }
            uint8_t nl = buf[off + 32];
            char nm[128] = {0};
            if (nl < sizeof(nm)) memcpy(nm, buf + off + 33, nl);
            char *es = strchr(nm, ';');
            if (es) *es = 0;
            if (_stricmp(nm, tok) == 0) {
                uint32_t elba = *(uint32_t *)(buf + off + 2);
                uint32_t esz  = *(uint32_t *)(buf + off + 10);
                if (!nxt) { if (out_lba) *out_lba = elba; if (out_sz) *out_sz = esz; free(buf); return 1; }
                dlba = elba; dsz = esz; found = 1; break;
            }
            off += rl;
        }
        free(buf);
        if (!found) return 0;
        tok = nxt;
    }
    return 0;
}

typedef struct { int open; uint32_t lba, sz, pos; FILE *host_fp; } hle_fd_t;
static hle_fd_t g_hle_fds[64];
static int g_cd_last_err = 0;
static int g_cd_sync_done = 1;
static uint32_t g_frame_counter = 0;

static void handle_psulauncher(int ord) {
    uint32_t a0 = g_ee.r[4].u32[0], a1 = g_ee.r[5].u32[0];
    switch (ord) {
        case 0: case 1: case 2: case 3: case 4: case 5:
            /* GetBootMode / IsNetworkEnabled / GetRegion / GetLanguage */
            g_ee.r[2].u64[0] = (ord == 2) ? 1 : 0; /* Region 1 = North America */
            break;
        case 6: case 7: /* GetDiscId / GetSerial */
            if (a0 && ps2_ptr(a0)) strcpy((char *)ps2_ptr(a0), "BOOT_ELF");
            g_ee.r[2].u64[0] = 0;
            break;
        default:
            (void)a1;
            g_ee.r[2].u64[0] = 0;
            break;
    }
}

static void handle_libgraph(int ord) {
    uint32_t a0 = g_ee.r[4].u32[0];
    switch (ord) {
        case 0: case 1: /* sceGsResetGraph / sceGsResetPath */
            g_ee.r[2].u64[0] = 0;
            break;
        case 2: case 3: /* sceGsSyncV(mode) */
            g_frame_counter++;
            ps2_fire_vblank_handlers();
            ps2_host_pump_frame();
            Sleep(16);
            g_ee.r[2].u64[0] = (g_frame_counter & 1u);
            break;
        case 4: /* sceGsSyncPath(mode, timeout) */
            g_ee.r[2].u64[0] = 0;
            break;
        case 5: case 6: case 7: /* sceGsSetDefDispEnv / DrawEnv / Clear */
            g_ee.r[2].u64[0] = 0;
            break;
        case 8: case 9: /* sceGsPutDispEnv / PutDrawEnv */
            if (a0 && ps2_ptr(a0)) ps2_gif_parse_packet((const uint8_t *)ps2_ptr(a0), 6);
            g_ee.r[2].u64[0] = 0;
            break;
        default:
            g_ee.r[2].u64[0] = 0;
            break;
    }
}

static void handle_libdma(int ord) {
    uint32_t a0 = g_ee.r[4].u32[0], a1 = g_ee.r[5].u32[0], a2 = g_ee.r[6].u32[0];
    if (ord == 3 || ord == 4) { /* sceDmaSend / sceDmaSendN */
        uint32_t ch = ps2_ptr(a0) ? ps2_rd32(a0) : 0;
        if (ch == 0x1000A000u && a1 && ps2_ptr(a1) && a2 > 0) {
            ps2_gif_parse_packet((const uint8_t *)ps2_ptr(a1), a2);
        }
    }
    g_ee.r[2].u64[0] = 0;
}

static void handle_libcdvd(int ord) {
    uint32_t a0 = g_ee.r[4].u32[0], a1 = g_ee.r[5].u32[0], a2 = g_ee.r[6].u32[0];
    switch (ord) {
        case 0: case 1: case 2:
            g_ee.r[2].u64[0] = (ord == 2) ? 2 : 1;
            break;
        case 3:
            g_ee.r[2].u64[0] = 0x14;
            break;
        case 4:
            g_ee.r[2].u64[0] = 0x0A;
            break;
        case 5:
            g_ee.r[2].u64[0] = g_cd_last_err;
            break;
        case 6: case 7: {
            const char *path = (const char *)ps2_ptr(a1);
            uint32_t lba = 0, sz = 0;
            int ok = hle_iso_lookup(path, &lba, &sz);
            fprintf(stderr, "[cdvd] sceCdSearchFile(%s) -> %s (lba=%u, sz=%u)\n", path ? path : "", ok ? "OK" : "MISS", lba, sz);
            if (ok && a0 && ps2_ptr(a0)) { ps2_wr32(a0 + 0, lba); ps2_wr32(a0 + 4, sz); }
            g_cd_last_err = ok ? 0 : 0x30;
            g_ee.r[2].u64[0] = ok ? 1 : 0;
            break;
        }
        case 8: case 9: {
            FILE *fp = hle_get_iso();
            void *dst = ps2_ptr(a2);
            if (fp && dst && a1 > 0) {
                _fseeki64(fp, (int64_t)a0 * 2048LL, SEEK_SET);
                fread(dst, 2048, a1, fp);
            }
            g_cd_sync_done = 1; g_cd_last_err = 0;
            g_ee.r[2].u64[0] = 1;
            break;
        }
        case 10:
            g_ee.r[2].u64[0] = 0;
            break;
        default:
            g_ee.r[2].u64[0] = 1;
            break;
    }
}

static void handle_fileio(int ord) {
    uint32_t a0 = g_ee.r[4].u32[0], a1 = g_ee.r[5].u32[0], a2 = g_ee.r[6].u32[0];
    switch (ord) {
        case 0:
            g_ee.r[2].u64[0] = 0;
            break;
        case 1: case 2: {
            const char *path = (const char *)ps2_ptr(a0);
            int fd = -1;
            uint32_t lba = 0, sz = 0;
            if (path && (strncmp(path, "cdrom", 5) == 0 || hle_iso_lookup(path, &lba, &sz))) {
                if (hle_iso_lookup(path, &lba, &sz)) {
                    for (int i = 3; i < 64; i++) if (!g_hle_fds[i].open) { fd = i; break; }
                    if (fd > 0) { g_hle_fds[fd].open = 1; g_hle_fds[fd].lba = lba; g_hle_fds[fd].sz = sz; g_hle_fds[fd].pos = 0; g_hle_fds[fd].host_fp = NULL; }
                }
            } else if (path && (strncmp(path, "mc0:", 4) == 0 || strncmp(path, "mc1:", 4) == 0 || strncmp(path, "host", 4) == 0)) {
                _mkdir("saves");
                char local[256];
                const char *sub = strchr(path, ':');
                sub = sub ? sub + 1 : path;
                while (*sub == '/' || *sub == '\\') sub++;
                snprintf(local, sizeof(local), "saves/%s", sub);
                for (char *c = local + 6; *c; c++) if (*c == '/' || *c == '\\') *c = '_';
                FILE *hf = fopen(local, (a1 & 2) ? "wb+" : "rb");
                if (hf) {
                    for (int i = 3; i < 64; i++) if (!g_hle_fds[i].open) { fd = i; break; }
                    if (fd > 0) { g_hle_fds[fd].open = 1; g_hle_fds[fd].host_fp = hf; }
                    else fclose(hf);
                }
            }
            fprintf(stderr, "[fio] sceOpen(%s) -> fd=%d\n", path ? path : "", fd);
            g_ee.r[2].u64[0] = (int64_t)fd;
            break;
        }
        case 3:
            if (a0 >= 3 && a0 < 64 && g_hle_fds[a0].open) { if (g_hle_fds[a0].host_fp) fclose(g_hle_fds[a0].host_fp); g_hle_fds[a0].open = 0; }
            g_ee.r[2].u64[0] = 0;
            break;
        case 4: {
            void *dst = ps2_ptr(a1);
            uint32_t got = 0;
            if (a0 >= 3 && a0 < 64 && g_hle_fds[a0].open && dst) {
                if (g_hle_fds[a0].host_fp) got = (uint32_t)fread(dst, 1, a2, g_hle_fds[a0].host_fp);
                else {
                    FILE *fp = hle_get_iso();
                    uint32_t rem = g_hle_fds[a0].sz - g_hle_fds[a0].pos;
                    uint32_t n = (a2 < rem) ? a2 : rem;
                    if (fp && n > 0) { _fseeki64(fp, (int64_t)g_hle_fds[a0].lba * 2048LL + g_hle_fds[a0].pos, SEEK_SET); got = (uint32_t)fread(dst, 1, n, fp); g_hle_fds[a0].pos += got; }
                }
            }
            g_ee.r[2].u64[0] = got;
            break;
        }
        case 5: {
            const void *src = ps2_ptr(a1);
            uint32_t put = 0;
            if (a0 >= 3 && a0 < 64 && g_hle_fds[a0].open && g_hle_fds[a0].host_fp && src) put = (uint32_t)fwrite(src, 1, a2, g_hle_fds[a0].host_fp);
            g_ee.r[2].u64[0] = put;
            break;
        }
        case 6: {
            int32_t off = (int32_t)a1; int whence = (int)a2; uint32_t pos = 0;
            if (a0 >= 3 && a0 < 64 && g_hle_fds[a0].open) {
                if (g_hle_fds[a0].host_fp) { fseek(g_hle_fds[a0].host_fp, off, whence); pos = (uint32_t)ftell(g_hle_fds[a0].host_fp); }
                else {
                    if (whence == 0) g_hle_fds[a0].pos = (uint32_t)off;
                    else if (whence == 1) g_hle_fds[a0].pos = (uint32_t)((int32_t)g_hle_fds[a0].pos + off);
                    else if (whence == 2) g_hle_fds[a0].pos = (uint32_t)((int32_t)g_hle_fds[a0].sz + off);
                    pos = g_hle_fds[a0].pos;
                }
            }
            g_ee.r[2].u64[0] = pos;
            break;
        }
        default:
            g_ee.r[2].u64[0] = 0;
            break;
    }
}

static void handle_libpad2(int ord) {
    uint32_t a0 = g_ee.r[4].u32[0], a1 = g_ee.r[5].u32[0], a2 = g_ee.r[6].u32[0];
    if (ord == 4 || ord == 5) {
        uint8_t *out = (uint8_t *)ps2_ptr(a2);
        if (out) {
            memset(out, 0, 32);
            out[0] = 0x00; out[1] = 0x79;
            uint16_t btns = 0xFFFFu;
            uint8_t lx = 128, ly = 128, rx = 128, ry = 128;
            JOYINFOEX ji;
            ji.dwSize = sizeof(JOYINFOEX);
            ji.dwFlags = JOY_RETURNALL;
            if (joyGetPosEx(JOYSTICKID1, &ji) == JOYERR_NOERROR) {
                lx = (uint8_t)(ji.dwXpos >> 8);
                ly = (uint8_t)(ji.dwYpos >> 8);
                rx = (uint8_t)(ji.dwZpos >> 8);
                ry = (uint8_t)(ji.dwRpos >> 8);
                if (ji.dwButtons & (1u << 0))  btns &= ~(1u << 15); /* Square */
                if (ji.dwButtons & (1u << 1))  btns &= ~(1u << 14); /* Cross */
                if (ji.dwButtons & (1u << 2))  btns &= ~(1u << 13); /* Circle */
                if (ji.dwButtons & (1u << 3))  btns &= ~(1u << 12); /* Triangle */
                if (ji.dwButtons & (1u << 4))  btns &= ~(1u << 10); /* L1 */
                if (ji.dwButtons & (1u << 5))  btns &= ~(1u << 11); /* R1 */
                if (ji.dwButtons & (1u << 6))  btns &= ~(1u << 8);  /* L2 */
                if (ji.dwButtons & (1u << 7))  btns &= ~(1u << 9);  /* R2 */
                if (ji.dwButtons & (1u << 8))  btns &= ~(1u << 0);  /* Share/Create -> Select */
                if (ji.dwButtons & (1u << 9))  btns &= ~(1u << 3);  /* Options -> Start */
                if (ji.dwButtons & (1u << 10)) btns &= ~(1u << 1);  /* L3 */
                if (ji.dwButtons & (1u << 11)) btns &= ~(1u << 2);  /* R3 */
                if (ji.dwPOV != JOY_POVCENTERED) {
                    if (ji.dwPOV >= 31500 || ji.dwPOV <= 4500)  btns &= ~(1u << 4);
                    if (ji.dwPOV >= 4500  && ji.dwPOV <= 13500) btns &= ~(1u << 5);
                    if (ji.dwPOV >= 13500 && ji.dwPOV <= 22500) btns &= ~(1u << 6);
                    if (ji.dwPOV >= 22500 && ji.dwPOV <= 31500) btns &= ~(1u << 7);
                }
            }
            XINPUT_STATE xs;
            if (XInputGetState(0, &xs) == ERROR_SUCCESS) {
                WORD w = xs.Gamepad.wButtons;
                if (w & XINPUT_GAMEPAD_DPAD_UP)    btns &= ~(1u << 4);
                if (w & XINPUT_GAMEPAD_DPAD_RIGHT) btns &= ~(1u << 5);
                if (w & XINPUT_GAMEPAD_DPAD_DOWN)  btns &= ~(1u << 6);
                if (w & XINPUT_GAMEPAD_DPAD_LEFT)  btns &= ~(1u << 7);
                if (w & XINPUT_GAMEPAD_START)        btns &= ~(1u << 3);
                if (w & XINPUT_GAMEPAD_BACK)         btns &= ~(1u << 0);
                if (w & XINPUT_GAMEPAD_LEFT_SHOULDER)  btns &= ~(1u << 10);
                if (w & XINPUT_GAMEPAD_RIGHT_SHOULDER) btns &= ~(1u << 11);
                if (xs.Gamepad.bLeftTrigger > 64)      btns &= ~(1u << 8);
                if (xs.Gamepad.bRightTrigger > 64)     btns &= ~(1u << 9);
                if (w & XINPUT_GAMEPAD_Y) btns &= ~(1u << 12);
                if (w & XINPUT_GAMEPAD_B) btns &= ~(1u << 13);
                if (w & XINPUT_GAMEPAD_A) btns &= ~(1u << 14);
                if (w & XINPUT_GAMEPAD_X) btns &= ~(1u << 15);
                lx = (uint8_t)((xs.Gamepad.sThumbLX + 32768) >> 8);
                ly = (uint8_t)((32767 - xs.Gamepad.sThumbLY) >> 8);
                rx = (uint8_t)((xs.Gamepad.sThumbRX + 32768) >> 8);
                ry = (uint8_t)((32767 - xs.Gamepad.sThumbRY) >> 8);
            }
            if (GetAsyncKeyState(VK_RETURN) & 0x8000) btns &= ~(1u << 3);
            if (GetAsyncKeyState('Z') & 0x8000)       btns &= ~(1u << 14);
            if (GetAsyncKeyState('X') & 0x8000)       btns &= ~(1u << 13);
            if (GetAsyncKeyState('C') & 0x8000)       btns &= ~(1u << 15);
            if (GetAsyncKeyState('V') & 0x8000)       btns &= ~(1u << 12);
            if (GetAsyncKeyState(VK_UP) & 0x8000)     btns &= ~(1u << 4);
            if (GetAsyncKeyState(VK_DOWN) & 0x8000)   btns &= ~(1u << 6);
            if (GetAsyncKeyState(VK_LEFT) & 0x8000)   btns &= ~(1u << 7);
            if (GetAsyncKeyState(VK_RIGHT) & 0x8000)  btns &= ~(1u << 5);
            out[2] = (uint8_t)(btns & 0xFFu); out[3] = (uint8_t)(btns >> 8);
            out[4] = rx; out[5] = ry; out[6] = lx; out[7] = ly;
        }
        g_ee.r[2].u64[0] = 32;
    } else if (ord == 6) {
        g_ee.r[2].u64[0] = (a0 == 0 && a1 == 0) ? 6 : 0;
    } else {
        g_ee.r[2].u64[0] = 1;
    }
}

static HWAVEOUT g_hwo = NULL;
static void handle_libsdr(int ord) {
    uint32_t a1 = g_ee.r[5].u32[0], a2 = g_ee.r[6].u32[0];
    if (ord == 0 && !g_hwo) {
        WAVEFORMATEX wf = {0};
        wf.wFormatTag = WAVE_FORMAT_PCM; wf.nChannels = 2; wf.nSamplesPerSec = 48000;
        wf.wBitsPerSample = 16; wf.nBlockAlign = 4; wf.nAvgBytesPerSec = 48000 * 4;
        waveOutOpen(&g_hwo, WAVE_MAPPER, &wf, 0, 0, CALLBACK_NULL);
    } else if (g_hwo && a1 && ps2_ptr(a1) && a2 >= 64 && a2 <= 65536) {
        WAVEHDR *hdr = (WAVEHDR *)calloc(1, sizeof(WAVEHDR) + a2);
        if (hdr) {
            hdr->lpData = (LPSTR)(hdr + 1); hdr->dwBufferLength = a2;
            memcpy(hdr->lpData, ps2_ptr(a1), a2);
            waveOutPrepareHeader(g_hwo, hdr, sizeof(WAVEHDR));
            waveOutWrite(g_hwo, hdr, sizeof(WAVEHDR));
        }
    }
    g_ee.r[2].u64[0] = 0;
}

static void handle_libmc2(int ord) {
    uint32_t a1 = g_ee.r[5].u32[0], a2 = g_ee.r[6].u32[0];
    _mkdir("saves");
    if (ord == 1 || ord == 2) {
        if (a1 && ps2_ptr(a1)) ps2_wr32(a1, 2);
        if (a2 && ps2_ptr(a2)) ps2_wr32(a2, 8000);
    }
    g_ee.r[2].u64[0] = 0;
}

void ps2_sdk_hle_dispatch(int lib_id, int ord_idx) {
    switch (lib_id) {
        case 1: handle_psulauncher(ord_idx); break;
        case 2: handle_libgraph(ord_idx);    break;
        case 3: handle_libdma(ord_idx);      break;
        case 4: handle_libcdvd(ord_idx);     break;
        case 5: handle_fileio(ord_idx);      break;
        case 6: handle_libpad2(ord_idx);     break;
        case 7: handle_libsdr(ord_idx);      break;
        case 8: handle_libmc2(ord_idx);      break;
        case 10: case 11: case 12: case 13: case 14:
            ps2_net_dispatch(lib_id, ord_idx);
            break;
        default:
            g_ee.r[2].u64[0] = 0;
            break;
    }
}

