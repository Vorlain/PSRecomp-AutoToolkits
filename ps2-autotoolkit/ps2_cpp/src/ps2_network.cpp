#define WIN32_LEAN_AND_MEAN
#include <winsock2.h>
#include <ws2tcpip.h>
#include <windows.h>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include "ps2_network.hpp"

#pragma comment(lib, "ws2_32.lib")

namespace ps2 {

NetworkAdapter::NetworkAdapter() {
    socks_.fill(static_cast<uintptr_t>(INVALID_SOCKET));
    used_.fill(false);
}

NetworkAdapter::~NetworkAdapter() {
    shutdown();
}

void NetworkAdapter::load_user_ini() {
    char path[512]{};
    GetModuleFileNameA(nullptr, path, sizeof(path));
    if (char* sl = std::strrchr(path, '\\')) std::strcpy(sl + 1, "psu_server.ini");
    FILE* f = std::fopen(path, "r");
    if (!f) return;
    char line[256];
    while (std::fgets(line, sizeof(line), f)) {
        char* eq = std::strchr(line, '=');
        if (!eq) continue;
        *eq = 0;
        char* val = eq + 1;
        if (char* nl = std::strpbrk(val, "\r\n")) *nl = 0;
        if (_stricmp(line, "ServerIP") == 0 || _stricmp(line, "Host") == 0) custom_ip_ = val;
        else if (_stricmp(line, "Port") == 0) custom_port_ = static_cast<uint16_t>(std::atoi(val));
    }
    std::fclose(f);
}

bool NetworkAdapter::init() {
    if (wsa_ready_) return true;
    WSADATA wsa{};
    if (WSAStartup(MAKEWORD(2, 2), &wsa) != 0) return false;
    wsa_ready_ = true;
    load_user_ini();
    return true;
}

void NetworkAdapter::shutdown() {
    if (!wsa_ready_) return;
    for (int i = 1; i < 256; ++i) {
        if (used_[i] && socks_[i] != static_cast<uintptr_t>(INVALID_SOCKET)) {
            closesocket(static_cast<SOCKET>(socks_[i]));
        }
        used_[i] = false;
    }
    WSACleanup();
    wsa_ready_ = false;
}

int NetworkAdapter::alloc_fd(uintptr_t s) {
    if (s == static_cast<uintptr_t>(INVALID_SOCKET)) return -1;
    for (int i = 1; i < 256; ++i) {
        if (!used_[i]) { used_[i] = true; socks_[i] = s; return i; }
    }
    closesocket(static_cast<SOCKET>(s));
    return -1;
}

uintptr_t NetworkAdapter::get_sock(int fd) const {
    if (fd > 0 && fd < 256 && used_[fd]) return socks_[fd];
    return static_cast<uintptr_t>(INVALID_SOCKET);
}

int NetworkAdapter::sock_create(int domain, int type, int proto) {
    init();
    int af = (domain == 2) ? AF_INET : domain;
    int ty = (type == 1) ? SOCK_STREAM : ((type == 2) ? SOCK_DGRAM : type);
    SOCKET s = socket(af, ty, proto);
    int fd = alloc_fd(static_cast<uintptr_t>(s));
    if (fd < 0) last_err_ = WSAGetLastError();
    return fd;
}

int NetworkAdapter::sock_close(int fd) {
    SOCKET s = static_cast<SOCKET>(get_sock(fd));
    if (s == INVALID_SOCKET) return -1;
    closesocket(s);
    used_[fd] = false;
    return 0;
}

int NetworkAdapter::sock_bind(int fd, uint32_t ip_net, uint16_t port_net) {
    SOCKET s = static_cast<SOCKET>(get_sock(fd));
    if (s == INVALID_SOCKET) return -1;
    sockaddr_in sa{};
    sa.sin_family = AF_INET;
    sa.sin_addr.s_addr = ip_net;
    sa.sin_port = port_net;
    return (bind(s, reinterpret_cast<sockaddr*>(&sa), sizeof(sa)) == 0) ? 0 : -1;
}

int NetworkAdapter::sock_listen(int fd, int backlog) {
    SOCKET s = static_cast<SOCKET>(get_sock(fd));
    if (s == INVALID_SOCKET) return -1;
    return (listen(s, backlog) == 0) ? 0 : -1;
}

int NetworkAdapter::sock_accept(int fd, uint32_t* out_ip_net, uint16_t* out_port_net) {
    SOCKET s = static_cast<SOCKET>(get_sock(fd));
    if (s == INVALID_SOCKET) return -1;
    sockaddr_in sa{};
    int len = sizeof(sa);
    SOCKET cs = accept(s, reinterpret_cast<sockaddr*>(&sa), &len);
    int cfd = alloc_fd(static_cast<uintptr_t>(cs));
    if (cfd > 0) {
        if (out_ip_net) *out_ip_net = sa.sin_addr.s_addr;
        if (out_port_net) *out_port_net = sa.sin_port;
    }
    return cfd;
}

int NetworkAdapter::sock_connect(int fd, uint32_t ip_net, uint16_t port_net) {
    SOCKET s = static_cast<SOCKET>(get_sock(fd));
    if (s == INVALID_SOCKET) return -1;
    sockaddr_in sa{};
    sa.sin_family = AF_INET;
    sa.sin_addr.s_addr = ip_net;
    sa.sin_port = port_net;
    if (!custom_ip_.empty() && ntohs(port_net) > 0) {
        in_addr redir{};
        if (inet_pton(AF_INET, custom_ip_.c_str(), &redir) == 1) {
            sa.sin_addr = redir;
            if (custom_port_ > 0) sa.sin_port = htons(custom_port_);
        }
    }
    int rc = connect(s, reinterpret_cast<sockaddr*>(&sa), sizeof(sa));
    if (rc != 0) last_err_ = WSAGetLastError();
    return (rc == 0) ? 0 : -1;
}

int NetworkAdapter::sock_send(int fd, const void* buf, int len) {
    SOCKET s = static_cast<SOCKET>(get_sock(fd));
    if (s == INVALID_SOCKET || !buf) return -1;
    return send(s, static_cast<const char*>(buf), len, 0);
}

int NetworkAdapter::sock_recv(int fd, void* buf, int len) {
    SOCKET s = static_cast<SOCKET>(get_sock(fd));
    if (s == INVALID_SOCKET || !buf) return -1;
    return recv(s, static_cast<char*>(buf), len, 0);
}

int NetworkAdapter::sock_sendto(int fd, const void* buf, int len, uint32_t ip_net, uint16_t port_net) {
    SOCKET s = static_cast<SOCKET>(get_sock(fd));
    if (s == INVALID_SOCKET || !buf) return -1;
    sockaddr_in sa{};
    sa.sin_family = AF_INET;
    sa.sin_addr.s_addr = ip_net;
    sa.sin_port = port_net;
    return sendto(s, static_cast<const char*>(buf), len, 0, reinterpret_cast<sockaddr*>(&sa), sizeof(sa));
}

int NetworkAdapter::sock_recvfrom(int fd, void* buf, int len, uint32_t* out_ip_net, uint16_t* out_port_net) {
    SOCKET s = static_cast<SOCKET>(get_sock(fd));
    if (s == INVALID_SOCKET || !buf) return -1;
    sockaddr_in sa{};
    int slen = sizeof(sa);
    int rc = recvfrom(s, static_cast<char*>(buf), len, 0, reinterpret_cast<sockaddr*>(&sa), &slen);
    if (rc >= 0) {
        if (out_ip_net) *out_ip_net = sa.sin_addr.s_addr;
        if (out_port_net) *out_port_net = sa.sin_port;
    }
    return rc;
}

int NetworkAdapter::sock_set_nonblocking(int fd, bool nonblocking) {
    SOCKET s = static_cast<SOCKET>(get_sock(fd));
    if (s == INVALID_SOCKET) return -1;
    u_long nb = nonblocking ? 1u : 0u;
    return (ioctlsocket(s, FIONBIO, &nb) == 0) ? 0 : -1;
}

uint32_t NetworkAdapter::resolve_host(const std::string& host) {
    init();
    const std::string& target = custom_ip_.empty() ? host : custom_ip_;
    if (target.empty()) return inet_addr("127.0.0.1");
    addrinfo hints{}, *res = nullptr;
    hints.ai_family = AF_INET;
    uint32_t ip = inet_addr("127.0.0.1");
    if (getaddrinfo(target.c_str(), nullptr, &hints, &res) == 0 && res) {
        ip = reinterpret_cast<sockaddr_in*>(res->ai_addr)->sin_addr.s_addr;
        freeaddrinfo(res);
    }
    return ip;
}

} // namespace ps2
