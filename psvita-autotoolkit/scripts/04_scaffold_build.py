#!/usr/bin/env python3
import argparse
import json
import subprocess
from pathlib import Path

VITA_RUNTIME_HPP = """#pragma once
#include "recomp_sony_hid.hpp"
#include "recomp_netplay.hpp"
#include <cstdint>
#include <cstring>
#include <immintrin.h>
#include <vector>

struct VitaTouchPoint {
    int16_t x = 0, y = 0;
    uint8_t id = 0;
    bool pressed = false;
};

struct VitaContext {
    uint32_t r[16]{};
    __m128i q[16]{};
    uint32_t cpsr = 0;
    std::vector<uint8_t> ram;
    VitaTouchPoint front_touch{};
    VitaTouchPoint back_touch{};
    float gyro[3]{};

    VitaContext() : ram(512 * 1024 * 1024, 0) {}

    uint32_t read32(uint32_t va) const {
        uint32_t off = va & 0x1FFFFFFFu;
        if (off < ram.size() - 3) {
            uint32_t v = 0;
            std::memcpy(&v, &ram[off], 4);
            return v;
        }
        return 0;
    }

    void write32(uint32_t va, uint32_t val) {
        uint32_t off = va & 0x1FFFFFFFu;
        if (off < ram.size() - 3) {
            std::memcpy(&ram[off], &val, 4);
        }
    }

    void step_unimplemented(uint32_t pc, uint32_t insn) { (void)pc; (void)insn; }
};

using VitaFn = void (*)(VitaContext&);
bool vita_dispatch(uint32_t va, VitaContext& ctx);
"""


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", required=True)
    parser.add_argument("--touch-map", action="store_true")
    parser.add_argument("--build", action="store_true")
    args = parser.parse_args()

    proj = Path(args.project)
    meta = json.loads((proj / "work" / "vita_meta.json").read_text(encoding="utf-8"))
    funcs = json.loads((proj / "work" / "vita_functions.json").read_text(encoding="utf-8"))
    entry_va = funcs[0]["start"] if funcs else 0x81000000

    src_dir = proj / "src"
    src_dir.mkdir(parents=True, exist_ok=True)
    import shutil
    common_dir = Path(__file__).resolve().parents[2] / "common"
    for hdr in ("recomp_input.hpp", "recomp_sony_hid.hpp", "recomp_netplay.hpp", "recomp_execution_engine.hpp"):
        if (common_dir / hdr).exists():
            shutil.copy2(common_dir / hdr, src_dir / hdr)
    (src_dir / "vita_runtime.hpp").write_text(VITA_RUNTIME_HPP, encoding="utf-8")

    safe_name = "".join(c if c.isalnum() else "_" for c in meta["title_id"])
    (src_dir / "main.cpp").write_text(
        f'#include "vita_runtime.hpp"\n'
        f"#include <cstdio>\n\n"
        f"int main() {{\n"
        f"    VitaContext ctx;\n"
        f"    ctx.r[13] = 0x88000000u;\n"
        f"    ctx.r[15] = 0x{entry_va:08X}u;\n"
        f'    std::printf("[PS VITA] Booting {meta["title_id"]} at 0x%08X (TouchMap={"ON" if args.touch_map else "OFF"})...\\n", ctx.r[15]);\n'
        f"    vita_dispatch(ctx.r[15], ctx);\n"
        f"    return 0;\n"
        f"}}\n",
        encoding="utf-8",
    )

    (proj / "CMakeLists.txt").write_text(
        f"cmake_minimum_required(VERSION 3.20)\n"
        f"project({safe_name}_VitaRecomp LANGUAGES CXX)\n"
        f"set(CMAKE_CXX_STANDARD 20)\n"
        f"add_executable(${{PROJECT_NAME}} src/main.cpp src/recomp/vita_recomp_unit.cpp src/recomp/vita_suprx_modules.cpp)\n",
        encoding="utf-8",
    )

    print(f"[OK] Scaffolded CMake/C++20 PS Vita project for {meta['title_id']}.")
    if args.build:
        build_dir = proj / "build"
        subprocess.run(["cmake", "-S", str(proj), "-B", str(build_dir)], check=True)
        subprocess.run(["cmake", "--build", str(build_dir), "--config", "Release"], check=True)


if __name__ == "__main__":
    main()





