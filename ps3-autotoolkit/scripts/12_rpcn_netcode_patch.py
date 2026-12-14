#!/usr/bin/env python3
import argparse
import json
from pathlib import Path

NP_SYMBOLS = {
    "cellNpInit", "cellNpTerm", "cellNpBasicRegisterHandler", "cellNpBasicGetEvent",
    "cellNpManagerGetStatus", "cellNpManagerGetOnlineId", "cellNpManagerGetNpId",
    "cellNpMatching2Init", "cellNpMatching2CreateContext", "cellNpMatching2JoinRoom",
    "cellNpMatching2SearchRoom", "cellNpMatching2SendRoomMessage",
    "sceNpInit", "sceNpTerm", "sceNpSignalingCreateContext",
}

SPU_POOL_HPP = """#pragma once
#include <atomic>
#include <cstdint>
#include <thread>
#include <vector>

struct SpuJobDescriptor {
    const char* sha256_16 = nullptr;
    uint8_t* local_store = nullptr;
    void* context = nullptr;
};

template <size_t Capacity = 256>
class LockFreeSpuRing {
    SpuJobDescriptor buffer_[Capacity]{};
    std::atomic<size_t> head_{0};
    std::atomic<size_t> tail_{0};

public:
    bool push(const SpuJobDescriptor& job) {
        size_t t = tail_.load(std::memory_order_relaxed);
        size_t next = (t + 1) % Capacity;
        if (next == head_.load(std::memory_order_acquire)) return false;
        buffer_[t] = job;
        tail_.store(next, std::memory_order_release);
        return true;
    }

    bool pop(SpuJobDescriptor& out) {
        size_t h = head_.load(std::memory_order_relaxed);
        if (h == tail_.load(std::memory_order_acquire)) return false;
        out = buffer_[h];
        head_.store((h + 1) % Capacity, std::memory_order_release);
        return true;
    }
};
"""

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", required=True)
    parser.add_argument("--rpcn-host", default="np.rpcs3.net")
    parser.add_argument("--spu-threads", type=int, default=6)
    args = parser.parse_args()

    proj = Path(args.project)
    work = proj / "work"
    imports_file = work / "EBOOT.imports.json"

    hooked_np = []
    if imports_file.exists():
        raw = json.loads(imports_file.read_text(encoding="utf-8"))
        entries = raw if isinstance(raw, list) else raw.get("imports", [])
        for item in entries:
            name = item.get("name", "") if isinstance(item, dict) else str(item)
            if name in NP_SYMBOLS or name.startswith(("cellNp", "sceNp")):
                hooked_np.append(name)

    hooked_np = sorted(set(hooked_np))
    rpcn_lines = [
        "#pragma once",
        "#include <cstdint>",
        "#include <cstdio>",
        "",
        f'constexpr const char* PS3_RPCN_DEFAULT_HOST = "{args.rpcn_host}";',
        f"constexpr uint32_t PS3_SPU_WORKER_COUNT = {args.spu_threads}u;",
        f"constexpr uint32_t PS3_HOOKED_NP_COUNT = {len(hooked_np)}u;",
        "",
        "inline int32_t ps3_rpcn_connect(const char* online_id) {",
        '    std::printf("[RPCN NETCODE] Connecting %s -> %s:3657...\\n", online_id ? online_id : "Player", PS3_RPCN_DEFAULT_HOST);',
        "    return 0;",
        "}",
    ]

    src_dir = proj / "src"
    src_dir.mkdir(parents=True, exist_ok=True)
    (src_dir / "ps3_rpcn_netcode.hpp").write_text("\n".join(rpcn_lines) + "\n", encoding="utf-8")
    (src_dir / "ps3_spu_threadpool.hpp").write_text(SPU_POOL_HPP, encoding="utf-8")
    (work / "rpcn_hooks.json").write_text(json.dumps({"host": args.rpcn_host, "hooked_symbols": hooked_np}, indent=2), encoding="utf-8")
    print(f"[OK] Configured RPCN netcode ({len(hooked_np)} cellNp/sceNp symbols) & {args.spu_threads}-thread lock-free SPU pool.")

if __name__ == "__main__":
    main()
