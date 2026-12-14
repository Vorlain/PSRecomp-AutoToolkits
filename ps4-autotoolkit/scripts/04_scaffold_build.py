#!/usr/bin/env python3
import argparse
import json
import subprocess
from pathlib import Path

PS4_RUNTIME_HPP = """#pragma once
#include "recomp_sony_hid.hpp"
#include "recomp_netplay.hpp"
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <fstream>
#include <vector>

#ifdef _WIN32
#include <windows.h>
#endif

struct OrbisRuntime {
    std::vector<uint8_t> guest_elf;
    void* exec_base = nullptr;

    bool load_relinked_elf(const char* path) {
        std::ifstream f(path, std::ios::binary);
        if (!f) return false;
        guest_elf.assign((std::istreambuf_iterator<char>(f)), std::istreambuf_iterator<char>());
        return !guest_elf.empty();
    }

    int64_t dispatch_orbis_syscall(uint64_t num, uint64_t a1, uint64_t a2) {
        (void)a1; (void)a2;
        std::printf("[ORBIS SYSCALL] #%llu\\n", static_cast<unsigned long long>(num));
        return 0;
    }
};
"""

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", required=True)
    parser.add_argument("--build", action="store_true")
    args = parser.parse_args()

    proj = Path(args.project)
    meta = json.loads((proj / "work" / "ps4_meta.json").read_text(encoding="utf-8"))
    src_dir = proj / "src"
    src_dir.mkdir(parents=True, exist_ok=True)
    import shutil
    common_dir = Path(__file__).resolve().parents[2] / "common"
    for hdr in ("recomp_input.hpp", "recomp_sony_hid.hpp", "recomp_netplay.hpp", "recomp_execution_engine.hpp"):
        if (common_dir / hdr).exists():
            shutil.copy2(common_dir / hdr, src_dir / hdr)
    (src_dir / "ps4_runtime.hpp").write_text(PS4_RUNTIME_HPP, encoding="utf-8")

    safe_name = "".join(c if c.isalnum() else "_" for c in meta["title_id"])
    (src_dir / "main.cpp").write_text(
        f'#include "ps4_runtime.hpp"\n\n'
        f"int main() {{\n"
        f"    OrbisRuntime rt;\n"
        f'    rt.load_relinked_elf("work/elf/eboot_relinked.elf");\n'
        f'    std::printf("[PS4] Loaded {meta["title_id"]} (%zu bytes) into x86-64 Orbis host shim.\\n", rt.guest_elf.size());\n'
        f"    return 0;\n"
        f"}}\n",
        encoding="utf-8",
    )

    (proj / "CMakeLists.txt").write_text(
        f"cmake_minimum_required(VERSION 3.20)\n"
        f"project({safe_name}_PS4Recomp LANGUAGES CXX)\n"
        f"set(CMAKE_CXX_STANDARD 20)\n"
        f"add_executable(${{PROJECT_NAME}} src/main.cpp)\n",
        encoding="utf-8",
    )

    print(f"[OK] Scaffolded CMake/C++20 PS4 x86-64 host project for {meta['title_id']}.")
    if args.build:
        build_dir = proj / "build"
        subprocess.run(["cmake", "-S", str(proj), "-B", str(build_dir)], check=True)
        subprocess.run(["cmake", "--build", str(build_dir), "--config", "Release"], check=True)

if __name__ == "__main__":
    main()




