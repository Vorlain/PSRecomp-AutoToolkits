#pragma once
#include <cstdint>
#include <vector>
#include <functional>

namespace ps2 {

class EeKernel {
public:
    using IntcCallbackFn = std::function<void(uint32_t handler_addr, uint32_t arg)>;

    EeKernel();

    uint32_t cop0_count() const;
    uint32_t read_timer_or_intc(uint32_t addr);
    void     write_timer_or_intc(uint32_t addr, uint32_t val);

    int  add_intc_handler(int cause, uint32_t handler_pc, uint32_t gp, uint32_t arg);
    void remove_intc_handler(int cause, int hid);
    void fire_vblank(const IntcCallbackFn& invoker);

    int  create_sema(int init_count, int max_count);
    int  delete_sema(int sid);
    int  signal_sema(int sid);
    int  wait_sema(int sid);
    int  poll_sema(int sid);

    uint32_t heap_end() const { return heap_end_; }
    void     set_heap_end(uint32_t addr) { heap_end_ = addr; }

private:
    struct IntcHandler {
        int id = 0;
        int cause = 0;
        uint32_t pc = 0;
        uint32_t gp = 0;
        uint32_t arg = 0;
        bool active = false;
    };

    struct Semaphore {
        int count = 0;
        int max_count = 1;
        bool active = false;
    };

    int64_t qpc_freq_ = 0;
    int64_t qpc_boot_ = 0;
    uint32_t intc_stat_ = 0x00000004u; // VBlank ready
    uint32_t intc_mask_ = 0x0000FFFFu;
    uint32_t heap_end_  = 0x01F00000u;
    int next_hid_ = 1;
    std::vector<IntcHandler> handlers_;
    std::vector<Semaphore>   semas_;
};

} // namespace ps2
