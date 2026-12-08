#define WIN32_LEAN_AND_MEAN
#include <winsock2.h>
#include <ws2tcpip.h>
#include <windows.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "ps2_ee.h"
#include "ps2_net.h"

#pragma comment(lib, "ws2_32.lib")

static int g_wsa_ready = 0;
static SOCKET g_socks[256];
static int g_sock_used[256];
static int g_eenet_errno = 0;
static char g_custom_server_ip[128] = "";
static uint16_t g_custom_server_port = 0;

static void load_network_config(void) {
    char cfg_path[512];
    GetModuleFileNameA(NULL, cfg_path, sizeof(cfg_path));
    char *sl = strrchr(cfg_path, '\\');
    if (sl) strcpy(sl + 1, "psu_server.ini");
    FILE *f = fopen(cfg_path, "r");
    if (!f) return;
    char line[256];
    while (fgets(line, sizeof(line), f)) {
        char *eq = strchr(line, '=');
        if (!eq) continue;
        *eq = 0;
        char *val = eq + 1;
        char *nl = strpbrk(val, "\r\n");
        if (nl) *nl = 0;
        if (_stricmp(line, "ServerIP") == 0 || _stricmp(line, "Host") == 0) {
            strncpy(g_custom_server_ip, val, sizeof(g_custom_server_ip) - 1);
        } else if (_stricmp(line, "Port") == 0) {
            g_custom_server_port = (uint16_t)atoi(val);
        }
    }
    fclose(f);
    if (g_custom_server_ip[0]) {
        fprintf(stderr, "[net] Custom server redirect active -> %s:%u\n", g_custom_server_ip, g_custom_server_port);
    }
}

void ps2_net_init(void) {
    if (g_wsa_ready) return;
    WSADATA wsa;
    if (WSAStartup(MAKEWORD(2, 2), &wsa) == 0) {
        g_wsa_ready = 1;
        for (int i = 0; i < 256; i++) { g_socks[i] = INVALID_SOCKET; g_sock_used[i] = 0; }
        load_network_config();
        fprintf(stderr, "[net] WinSock2 initialized for PSU Online\n");
    }
}

void ps2_net_shutdown(void) {
    if (!g_wsa_ready) return;
    for (int i = 0; i < 256; i++) {
        if (g_sock_used[i] && g_socks[i] != INVALID_SOCKET) closesocket(g_socks[i]);
        g_sock_used[i] = 0;
    }
    WSACleanup();
    g_wsa_ready = 0;
}

static int alloc_fd(SOCKET s) {
    if (s == INVALID_SOCKET) return -1;
    for (int i = 1; i < 256; i++) {
        if (!g_sock_used[i]) { g_sock_used[i] = 1; g_socks[i] = s; return i; }
    }
    closesocket(s);
    return -1;
}

static SOCKET get_sock(int fd) {
    if (fd > 0 && fd < 256 && g_sock_used[fd]) return g_socks[fd];
    return INVALID_SOCKET;
}

static void ps2_to_win_sockaddr(uint32_t ps2_sa, struct sockaddr_in *out) {
    memset(out, 0, sizeof(*out));
    out->sin_family = AF_INET;
    if (!ps2_sa || !ps2_ptr(ps2_sa)) return;
    uint16_t port_net = ps2_rd16(ps2_sa + 2);
    uint32_t ip_net   = ps2_rd32(ps2_sa + 4);
    out->sin_port = port_net;
    out->sin_addr.s_addr = ip_net;

    if (g_custom_server_ip[0] && ntohs(port_net) > 0) {
        struct in_addr redir;
        if (inet_pton(AF_INET, g_custom_server_ip, &redir) == 1) {
            out->sin_addr = redir;
            if (g_custom_server_port > 0) out->sin_port = htons(g_custom_server_port);
        }
    }
}

static void win_to_ps2_sockaddr(const struct sockaddr_in *in, uint32_t ps2_sa) {
    if (!ps2_sa || !ps2_ptr(ps2_sa)) return;
    ps2_wr8(ps2_sa + 0, 16);
    ps2_wr8(ps2_sa + 1, AF_INET);
    ps2_wr16(ps2_sa + 2, in->sin_port);
    ps2_wr32(ps2_sa + 4, in->sin_addr.s_addr);
    ps2_wr64(ps2_sa + 8, 0);
}

/* lib_id: 10=libeenet, 11=eenetctl, 12=netcnfif, 13=netglue, 14=ent_smap */
void ps2_net_dispatch(int lib_id, int ord_idx) {
    ps2_net_init();
    uint32_t a0 = g_ee.r[4].u32[0], a1 = g_ee.r[5].u32[0], a2 = g_ee.r[6].u32[0];
    uint32_t a3 = g_ee.r[7].u32[0], a4 = g_ee.r[8].u32[0];

    if (lib_id == 11 || lib_id == 12 || lib_id == 13 || lib_id == 14) {
        if (lib_id == 11 && ord_idx == 4 && a0 && ps2_ptr(a0)) ps2_wr32(a0, 4);
        g_ee.r[2].u64[0] = 0;
        return;
    }

    switch (ord_idx) {
        case 0: case 1: case 2:
            g_ee.r[2].u64[0] = 0;
            break;
        case 3: {
            int af = (a0 == 2) ? AF_INET : (int)a0;
            int ty = (a1 == 1) ? SOCK_STREAM : ((a1 == 2) ? SOCK_DGRAM : (int)a1);
            SOCKET s = socket(af, ty, (int)a2);
            int fd = alloc_fd(s);
            if (fd < 0) g_eenet_errno = WSAGetLastError();
            fprintf(stderr, "[net] socket(type=%d) -> fd=%d\n", ty, fd);
            g_ee.r[2].u64[0] = (int64_t)fd;
            break;
        }
        case 4: {
            SOCKET s = get_sock((int)a0);
            if (s != INVALID_SOCKET) { closesocket(s); g_sock_used[a0] = 0; }
            g_ee.r[2].u64[0] = 0;
            break;
        }
        case 5: {
            SOCKET s = get_sock((int)a0);
            struct sockaddr_in sa;
            ps2_to_win_sockaddr(a1, &sa);
            sa.sin_addr.s_addr = INADDR_ANY;
            int rc = (s != INVALID_SOCKET) ? bind(s, (struct sockaddr *)&sa, sizeof(sa)) : -1;
            g_ee.r[2].u64[0] = (rc == 0) ? 0 : -1;
            break;
        }
        case 6: {
            SOCKET s = get_sock((int)a0);
            int rc = (s != INVALID_SOCKET) ? listen(s, (int)a1) : -1;
            g_ee.r[2].u64[0] = (rc == 0) ? 0 : -1;
            break;
        }
        case 7: {
            SOCKET s = get_sock((int)a0);
            struct sockaddr_in sa;
            int salen = sizeof(sa);
            SOCKET cs = (s != INVALID_SOCKET) ? accept(s, (struct sockaddr *)&sa, &salen) : INVALID_SOCKET;
            int cfd = alloc_fd(cs);
            if (cfd > 0 && a1) win_to_ps2_sockaddr(&sa, a1);
            g_ee.r[2].u64[0] = (int64_t)cfd;
            break;
        }
        case 8: {
            SOCKET s = get_sock((int)a0);
            struct sockaddr_in sa;
            ps2_to_win_sockaddr(a1, &sa);
            char ipstr[64] = {0};
            inet_ntop(AF_INET, &sa.sin_addr, ipstr, sizeof(ipstr));
            fprintf(stderr, "[net] connect(fd=%u -> %s:%u)\n", a0, ipstr, ntohs(sa.sin_port));
            int rc = (s != INVALID_SOCKET) ? connect(s, (struct sockaddr *)&sa, sizeof(sa)) : -1;
            if (rc != 0) {
                int err = WSAGetLastError();
                if (err == WSAEWOULDBLOCK || err == WSAEINPROGRESS) { g_eenet_errno = 36; rc = -1; }
                else g_eenet_errno = err;
            }
            g_ee.r[2].u64[0] = (rc == 0) ? 0 : -1;
            break;
        }
        case 9: {
            SOCKET s = get_sock((int)a0);
            void *buf = ps2_ptr(a1);
            int rc = (s != INVALID_SOCKET && buf) ? send(s, (const char *)buf, (int)a2, 0) : -1;
            g_ee.r[2].u64[0] = (int64_t)rc;
            break;
        }
        case 10: {
            SOCKET s = get_sock((int)a0);
            void *buf = ps2_ptr(a1);
            struct sockaddr_in sa;
            ps2_to_win_sockaddr(a4, &sa);
            int rc = (s != INVALID_SOCKET && buf) ? sendto(s, (const char *)buf, (int)a2, 0, (struct sockaddr *)&sa, sizeof(sa)) : -1;
            g_ee.r[2].u64[0] = (int64_t)rc;
            break;
        }
        case 11: {
            SOCKET s = get_sock((int)a0);
            void *buf = ps2_ptr(a1);
            int rc = (s != INVALID_SOCKET && buf) ? recv(s, (char *)buf, (int)a2, 0) : -1;
            if (rc < 0 && WSAGetLastError() == WSAEWOULDBLOCK) g_eenet_errno = 35;
            g_ee.r[2].u64[0] = (int64_t)rc;
            break;
        }
        case 12: {
            SOCKET s = get_sock((int)a0);
            void *buf = ps2_ptr(a1);
            struct sockaddr_in sa;
            int salen = sizeof(sa);
            int rc = (s != INVALID_SOCKET && buf) ? recvfrom(s, (char *)buf, (int)a2, 0, (struct sockaddr *)&sa, &salen) : -1;
            if (rc >= 0 && a4) win_to_ps2_sockaddr(&sa, a4);
            g_ee.r[2].u64[0] = (int64_t)rc;
            break;
        }
        case 13: {
            SOCKET s = get_sock((int)a0);
            int rc = (s != INVALID_SOCKET) ? shutdown(s, (int)a1) : -1;
            g_ee.r[2].u64[0] = (rc == 0) ? 0 : -1;
            break;
        }
        case 14: {
            SOCKET s = get_sock((int)a0);
            void *val = ps2_ptr(a3);
            if (s != INVALID_SOCKET && val && a2 == 0x0004) {
                u_long nb = *(uint32_t *)val ? 1 : 0;
                ioctlsocket(s, FIONBIO, &nb);
            }
            g_ee.r[2].u64[0] = 0;
            break;
        }
        case 15:
            if (a3 && ps2_ptr(a3)) ps2_wr32(a3, 0);
            g_ee.r[2].u64[0] = 0;
            break;
        case 16: {
            fd_set rfds, wfds, efds;
            FD_ZERO(&rfds); FD_ZERO(&wfds); FD_ZERO(&efds);
            uint32_t *pr = a1 ? (uint32_t *)ps2_ptr(a1) : NULL;
            uint32_t *pw = a2 ? (uint32_t *)ps2_ptr(a2) : NULL;
            uint32_t *pe = a3 ? (uint32_t *)ps2_ptr(a3) : NULL;
            int max_fd = (int)a0;
            if (max_fd > 256) max_fd = 256;
            for (int i = 1; i < max_fd; i++) {
                SOCKET s = get_sock(i);
                if (s == INVALID_SOCKET) continue;
                if (pr && (pr[i >> 5] & (1u << (i & 31)))) FD_SET(s, &rfds);
                if (pw && (pw[i >> 5] & (1u << (i & 31)))) FD_SET(s, &wfds);
                if (pe && (pe[i >> 5] & (1u << (i & 31)))) FD_SET(s, &efds);
            }
            struct timeval tv = {0, 0};
            if (a4 && ps2_ptr(a4)) { tv.tv_sec = (long)ps2_rd32(a4); tv.tv_usec = (long)ps2_rd32(a4 + 4); }
            int rc = select(0, pr ? &rfds : NULL, pw ? &wfds : NULL, pe ? &efds : NULL, a4 ? &tv : NULL);
            if (pr) memset(pr, 0, 32);
            if (pw) memset(pw, 0, 32);
            if (pe) memset(pe, 0, 32);
            if (rc > 0) {
                for (int i = 1; i < max_fd; i++) {
                    SOCKET s = get_sock(i);
                    if (s == INVALID_SOCKET) continue;
                    if (pr && FD_ISSET(s, &rfds)) pr[i >> 5] |= (1u << (i & 31));
                    if (pw && FD_ISSET(s, &wfds)) pw[i >> 5] |= (1u << (i & 31));
                    if (pe && FD_ISSET(s, &efds)) pe[i >> 5] |= (1u << (i & 31));
                }
            }
            g_ee.r[2].u64[0] = (int64_t)rc;
            break;
        }
        case 17: {
            const char *host = (const char *)ps2_ptr(a0);
            if (g_custom_server_ip[0]) host = g_custom_server_ip;
            fprintf(stderr, "[net] gethostbyname(%s)\n", host ? host : "");
            uint32_t ip_net = inet_addr("127.0.0.1");
            if (host && host[0]) {
                struct addrinfo hints = {0}, *res = NULL;
                hints.ai_family = AF_INET;
                if (getaddrinfo(host, NULL, &hints, &res) == 0 && res) {
                    ip_net = ((struct sockaddr_in *)res->ai_addr)->sin_addr.s_addr;
                    freeaddrinfo(res);
                }
            }
            uint32_t base = 0x0022F000u;
            ps2_wr32(base + 0, base + 32); ps2_wr32(base + 4, base + 24);
            ps2_wr32(base + 8, AF_INET);   ps2_wr32(base + 12, 4);
            ps2_wr32(base + 16, base + 20); ps2_wr32(base + 20, base + 28);
            ps2_wr32(base + 24, 0);         ps2_wr32(base + 28, ip_net);
            if (host) strncpy((char *)ps2_ptr(base + 32), host, 63);
            g_ee.r[2].u64[0] = base;
            break;
        }
        case 18:
            g_ee.r[2].u64[0] = (int64_t)g_eenet_errno;
            break;
        default:
            g_ee.r[2].u64[0] = 0;
            break;
    }
}
