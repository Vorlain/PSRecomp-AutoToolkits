#!/usr/bin/env python3
import argparse
import json
import subprocess
from pathlib import Path

PSX_RUNTIME_HPP = """#pragma once
#include "recomp_sony_hid.hpp"
#include <array>
#include <cstdint>
#include <cstring>
#include <vector>

struct PgxpVertex {
    float x = 0.0f, y = 0.0f, z = 0.0f;
    bool valid = false;
};

struct PsxContext {
    uint32_t r[32]{};
    uint32_t hi = 0, lo = 0, pc = 0;
    uint32_t gte_data[32]{};
    uint32_t gte_ctrl[32]{};
    std::vector<uint8_t> ram;
    std::array<uint8_t, 1024> scratchpad{};
    std::array<PgxpVertex, 32> pgxp_regs{};
    std::vector<PgxpVertex> pgxp_ram;

    PsxContext() : ram(2 * 1024 * 1024, 0), pgxp_ram(512 * 1024) {}

    uint32_t read32(uint32_t addr) const {
        uint32_t phys = addr & 0x1FFFFFFF;
        if (phys < ram.size() - 3) {
            uint32_t v = 0;
            std::memcpy(&v, &ram[phys], 4);
            return v;
        }
        return 0;
    }

    void write32(uint32_t addr, uint32_t val) {
        uint32_t phys = addr & 0x1FFFFFFF;
        if (phys < ram.size() - 3) {
            std::memcpy(&ram[phys], &val, 4);
        }
    }

    void pgxp_load_w(uint32_t addr, uint32_t rt) {
        uint32_t idx = (addr & 0x1FFFFF) >> 2;
        if (idx < pgxp_ram.size()) pgxp_regs[rt] = pgxp_ram[idx];
    }

    void pgxp_store_w(uint32_t addr, uint32_t rt) {
        uint32_t idx = (addr & 0x1FFFFF) >> 2;
        if (idx < pgxp_ram.size()) pgxp_ram[idx] = pgxp_regs[rt];
    }

    uint32_t gte_read_data(uint32_t rd) const { return gte_data[rd & 31]; }
    uint32_t gte_read_ctrl(uint32_t rd) const { return gte_ctrl[rd & 31]; }
    void gte_write_data(uint32_t rd, uint32_t v) { gte_data[rd & 31] = v; }
    void gte_write_ctrl(uint32_t rd, uint32_t v) { gte_ctrl[rd & 31] = v; }

    void apply_gte_widescreen_h() {
        uint32_t h = gte_ctrl[26] & 0xFFFF;
        gte_ctrl[26] = (h * 3u) / 4u; // Scale horizontal projection for 16:9
    }

    void gte_exec(uint32_t cmd, bool pgxp) { (void)cmd; (void)pgxp; }
    void step_unimplemented(uint32_t insn_pc, uint32_t insn) { (void)insn_pc; (void)insn; }
};

using PsxFn = void (*)(PsxContext&);
bool psx_dispatch(uint32_t va, PsxContext& ctx);
"""


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", required=True)
    parser.add_argument("--build", action="store_true")
    args = parser.parse_args()

    proj = Path(args.project)
    meta = json.loads((proj / "work" / "psx_meta.json").read_text(encoding="utf-8"))
    src_dir = proj / "src"
    src_dir.mkdir(parents=True, exist_ok=True)
    import shutil
    common_dir = Path(__file__).resolve().parents[2] / "common"
    for hdr in ("recomp_input.hpp", "recomp_sony_hid.hpp", "recomp_netplay.hpp", "recomp_execution_engine.hpp"):
        if (common_dir / hdr).exists():
            shutil.copy2(common_dir / hdr, src_dir / hdr)

    (src_dir / "psx_runtime.hpp").write_text(PSX_RUNTIME_HPP, encoding="utf-8")

    safe_name = "".join(c if c.isalnum() else "_" for c in meta["title_id"])
    (src_dir / "main.cpp").write_text(
        f'#include "psx_runtime.hpp"\n'
        f"#include <cstdio>\n\n"
        f"int main() {{\n"
        f"    PsxContext ctx;\n"
        f"    ctx.pc = 0x{meta['pc0']:08X}u;\n"
        f"    ctx.r[28] = 0x{meta['gp0']:08X}u;\n"
        f"    ctx.r[29] = 0x{meta['sp_init']:08X}u;\n"
        f'    std::printf("[PSX] Booting {meta["title_id"]} at 0x%08X...\\n", ctx.pc);\n'
        f"    psx_dispatch(ctx.pc, ctx);\n"
        f"    return 0;\n"
        f"}}\n",
        encoding="utf-8",
    )

    (proj / "CMakeLists.txt").write_text(
        f"cmake_minimum_required(VERSION 3.20)\n"
        f"project({safe_name}_Recomp LANGUAGES CXX)\n"
        f"set(CMAKE_CXX_STANDARD 20)\n"
        f"add_executable(${{PROJECT_NAME}} src/main.cpp src/recomp/psx_recomp_unit.cpp)\n",
        encoding="utf-8",
    )

    print(f"[OK] Scaffolded CMake/C++20 PSX project for {meta['title_id']}.")
    if args.build:
        build_dir = proj / "build"
        subprocess.run(["cmake", "-S", str(proj), "-B", str(build_dir)], check=True)
        subprocess.run(["cmake", "--build", str(build_dir), "--config", "Release"], check=True)


if __name__ == "__main__":
    main()



