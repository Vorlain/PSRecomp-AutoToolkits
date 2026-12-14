#pragma once
#include <array>
#include <cstdint>
#include <cstdio>
#include <cstring>

#ifdef _WIN32
#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#include <winsock2.h>
#include <ws2tcpip.h>
#pragma comment(lib, "ws2_32.lib")
using PsSocket = SOCKET;
constexpr PsSocket PS_INVALID_SOCK = INVALID_SOCKET;
#else
#include <arpa/inet.h>
#include <fcntl.h>
#include <netinet/in.h>
#include <sys/socket.h>
#include <unistd.h>
using PsSocket = int;
constexpr PsSocket PS_INVALID_SOCK = -1;
#endif

enum class PsNetBackend : uint8_t {
    PSP_AdHoc_WLAN = 1,
    PSVita_AdHoc_PSN = 2,
    PS3_RPCN_Matchmaking = 3,
    PS4_Orbis_P2P_Lobby = 4,
    PS5_Prospero_P2P_Lobby = 5,
};

struct PsNetplayConfig {
    bool enabled = true;
    const char* rpcn_host = "np.rpcs3.net";
    uint16_t rpcn_port = 3657;
    uint16_t psp_adhoc_udp_port = 3658;
    uint16_t vita_adhoc_udp_port = 3659;
    uint16_t ps3_p2p_udp_port = 3660;
    uint16_t ps4_p2p_udp_port = 3661;
    uint16_t ps5_p2p_udp_port = 3662;
    std::array<uint8_t, 6> virtual_mac{0x00, 0x1F, 0xA7, 0x88, 0x42, 0x10};
};

// Cross-platform non-blocking UDP tunnel for PSP/Vita Ad-Hoc, PS3 RPCN, & PS4/PS5 P2P sessions
class PsUdpNetplayBridge {
    PsSocket sock_ = PS_INVALID_SOCK;
    uint16_t bound_port_ = 0;

public:
    ~PsUdpNetplayBridge() { close(); }

    void close() {
        if (sock_ != PS_INVALID_SOCK) {
#ifdef _WIN32
            closesocket(sock_);
            WSACleanup();
#else
            ::close(sock_);
#endif
            sock_ = PS_INVALID_SOCK;
        }
    }

    bool init(uint16_t port) {
#ifdef _WIN32
        WSADATA wsa{};
        if (WSAStartup(MAKEWORD(2, 2), &wsa) != 0) return false;
#endif
        sock_ = socket(AF_INET, SOCK_DGRAM, IPPROTO_UDP);
        if (sock_ == PS_INVALID_SOCK) return false;

        int reuse = 1;
        setsockopt(sock_, SOL_SOCKET, SO_REUSEADDR, reinterpret_cast<const char*>(&reuse), sizeof(reuse));

        sockaddr_in addr{};
        addr.sin_family = AF_INET;
        addr.sin_addr.s_addr = htonl(INADDR_ANY);
        addr.sin_port = htons(port);
        if (bind(sock_, reinterpret_cast<sockaddr*>(&addr), sizeof(addr)) != 0) {
            close();
            return false;
        }

#ifdef _WIN32
        u_long nonblock = 1;
        ioctlsocket(sock_, FIONBIO, &nonblock);
#else
        int flags = fcntl(sock_, F_GETFL, 0);
        fcntl(sock_, F_SETFL, flags | O_NONBLOCK);
#endif
        bound_port_ = port;
        std::printf("[PS NETPLAY] Bound non-blocking UDP netplay bridge on port %u\n", port);
        return true;
    }

    bool send_packet(const char* peer_ip, uint16_t peer_port, const uint8_t* data, size_t len) {
        if (sock_ == PS_INVALID_SOCK || !data || len == 0) return false;
        sockaddr_in dst{};
        dst.sin_family = AF_INET;
        dst.sin_port = htons(peer_port);
        inet_pton(AF_INET, peer_ip, &dst.sin_addr);
        int sent = sendto(sock_, reinterpret_cast<const char*>(data), static_cast<int>(len), 0,
                          reinterpret_cast<sockaddr*>(&dst), sizeof(dst));
        return sent == static_cast<int>(len);
    }

    size_t recv_packet(uint8_t* out_buf, size_t max_len) {
        if (sock_ == PS_INVALID_SOCK || !out_buf || max_len == 0) return 0;
        sockaddr_in src{};
        socklen_t slen = sizeof(src);
        int recvd = recvfrom(sock_, reinterpret_cast<char*>(out_buf), static_cast<int>(max_len), 0,
                             reinterpret_cast<sockaddr*>(&src), &slen);
        return recvd > 0 ? static_cast<size_t>(recvd) : 0;
    }
};
