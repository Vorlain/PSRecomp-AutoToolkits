#pragma once
#include <cstdint>
#include <string>
#include <array>

namespace ps2 {

class NetworkAdapter {
public:
    NetworkAdapter();
    ~NetworkAdapter();

    bool init();
    void shutdown();

    int sock_create(int domain, int type, int proto);
    int sock_close(int fd);
    int sock_bind(int fd, uint32_t ip_net, uint16_t port_net);
    int sock_listen(int fd, int backlog);
    int sock_accept(int fd, uint32_t* out_ip_net, uint16_t* out_port_net);
    int sock_connect(int fd, uint32_t ip_net, uint16_t port_net);
    int sock_send(int fd, const void* buf, int len);
    int sock_recv(int fd, void* buf, int len);
    int sock_sendto(int fd, const void* buf, int len, uint32_t ip_net, uint16_t port_net);
    int sock_recvfrom(int fd, void* buf, int len, uint32_t* out_ip_net, uint16_t* out_port_net);
    int sock_set_nonblocking(int fd, bool nonblocking);
    uint32_t resolve_host(const std::string& host);

    int last_error() const { return last_err_; }

private:
    bool wsa_ready_ = false;
    int  last_err_  = 0;
    std::array<uintptr_t, 256> socks_{};
    std::array<bool, 256>      used_{};
    std::string custom_ip_;
    uint16_t    custom_port_ = 0;

    void load_user_ini();
    int  alloc_fd(uintptr_t s);
    uintptr_t get_sock(int fd) const;
};

} // namespace ps2
