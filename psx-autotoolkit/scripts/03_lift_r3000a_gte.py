#!/usr/bin/env python3
import argparse
import json
import struct
from pathlib import Path


def lift_r3000a_instruction(pc: int, insn: int, pgxp: bool, widescreen: bool) -> str:
    op = (insn >> 26) & 0x3F
    rs = (insn >> 21) & 0x1F
    rt = (insn >> 16) & 0x1F
    rd = (insn >> 11) & 0x1F
    sa = (insn >> 6) & 0x1F
    funct = insn & 0x3F
    imm = insn & 0xFFFF
    simm = imm - 0x10000 if (imm & 0x8000) else imm

    if insn == 0:
        return "/* nop */"

    if op == 0x00:
        if funct == 0x00:
            return f"ctx.r[{rd}] = ctx.r[{rt}] << {sa};"
        if funct == 0x02:
            return f"ctx.r[{rd}] = ctx.r[{rt}] >> {sa};"
        if funct == 0x03:
            return f"ctx.r[{rd}] = static_cast<uint32_t>(static_cast<int32_t>(ctx.r[{rt}]) >> {sa});"
        if funct in (0x20, 0x21):
            return f"ctx.r[{rd}] = ctx.r[{rs}] + ctx.r[{rt}];"
        if funct in (0x22, 0x23):
            return f"ctx.r[{rd}] = ctx.r[{rs}] - ctx.r[{rt}];"
        if funct == 0x24:
            return f"ctx.r[{rd}] = ctx.r[{rs}] & ctx.r[{rt}];"
        if funct == 0x25:
            return f"ctx.r[{rd}] = ctx.r[{rs}] | ctx.r[{rt}];"
        if funct == 0x26:
            return f"ctx.r[{rd}] = ctx.r[{rs}] ^ ctx.r[{rt}];"
        if funct == 0x2A:
            return f"ctx.r[{rd}] = (static_cast<int32_t>(ctx.r[{rs}]) < static_cast<int32_t>(ctx.r[{rt}])) ? 1u : 0u;"
        if funct == 0x2B:
            return f"ctx.r[{rd}] = (ctx.r[{rs}] < ctx.r[{rt}]) ? 1u : 0u;"
        if funct == 0x08:
            return f"ctx.pc = ctx.r[{rs}];"
        if funct == 0x09:
            return f"ctx.r[{rd}] = 0x{(pc + 8):08X}u; ctx.pc = ctx.r[{rs}];"

    if op in (0x08, 0x09):
        return f"ctx.r[{rt}] = ctx.r[{rs}] + ({simm});"
    if op == 0x0C:
        return f"ctx.r[{rt}] = ctx.r[{rs}] & 0x{imm:04X}u;"
    if op == 0x0D:
        return f"ctx.r[{rt}] = ctx.r[{rs}] | 0x{imm:04X}u;"
    if op == 0x0E:
        return f"ctx.r[{rt}] = ctx.r[{rs}] ^ 0x{imm:04X}u;"
    if op == 0x0F:
        return f"ctx.r[{rt}] = 0x{(imm << 16):08X}u;"
    if op == 0x23:
        pgxp_tag = f" ctx.pgxp_load_w(ctx.r[{rs}] + ({simm}), {rt});" if pgxp else ""
        return f"ctx.r[{rt}] = ctx.read32(ctx.r[{rs}] + ({simm}));{pgxp_tag}"
    if op == 0x2B:
        pgxp_tag = f" ctx.pgxp_store_w(ctx.r[{rs}] + ({simm}), {rt});" if pgxp else ""
        return f"ctx.write32(ctx.r[{rs}] + ({simm}), ctx.r[{rt}]);{pgxp_tag}"

    if op == 0x12:
        if rs == 0x00:
            return f"ctx.r[{rt}] = ctx.gte_read_data({rd});"
        if rs == 0x02:
            return f"ctx.r[{rt}] = ctx.gte_read_ctrl({rd});"
        if rs == 0x04:
            return f"ctx.gte_write_data({rd}, ctx.r[{rt}]);"
        if rs == 0x06:
            ws_hook = " if (rd == 26) ctx.apply_gte_widescreen_h();" if widescreen else ""
            return f"ctx.gte_write_ctrl({rd}, ctx.r[{rt}]);{ws_hook}"
        if rs & 0x10:
            gte_cmd = insn & 0x01FFFFFF
            return f"ctx.gte_exec(0x{gte_cmd:07X}u, {'true' if pgxp else 'false'});"

    return f"ctx.step_unimplemented(0x{pc:08X}u, 0x{insn:08X}u);"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", required=True)
    parser.add_argument("--pgxp", action="store_true")
    parser.add_argument("--widescreen", action="store_true")
    args = parser.parse_args()

    proj = Path(args.project)
    work = proj / "work"
    meta = json.loads((work / "psx_meta.json").read_text(encoding="utf-8"))
    funcs = json.loads((work / "psx_functions.json").read_text(encoding="utf-8"))
    exe_bytes = (work / meta["exe_file"]).read_bytes()[0x800:]
    base_va = meta["text_addr"]

    src_dir = proj / "src" / "recomp"
    src_dir.mkdir(parents=True, exist_ok=True)

    lines = [
        "// Auto-generated PSX (R3000A + GTE + PGXP) Static Recompilation Unit",
        '#include "../psx_runtime.hpp"',
        "#include <unordered_map>",
        "",
    ]

    for fn in funcs[:512]:
        lines.append(f"void {fn['name']}(PsxContext& ctx) {{")
        for pc in range(fn["start"], fn["end"], 4):
            off = (pc & 0x1FFFFFFF) - (base_va & 0x1FFFFFFF)
            if 0 <= off <= len(exe_bytes) - 4:
                insn = struct.unpack("<I", exe_bytes[off : off + 4])[0]
                code = lift_r3000a_instruction(pc, insn, args.pgxp, args.widescreen)
                lines.append(f"    /* {pc:08X} */ {code} ctx.r[0] = 0;")
        lines.append("}")
        lines.append("")

    lines.append("static const std::unordered_map<uint32_t, PsxFn> g_psx_dispatch = {")
    for fn in funcs[:512]:
        lines.append(f"    {{0x{fn['start']:08X}u, &{fn['name']}}},")
    lines.extend([
        "};",
        "",
        "bool psx_dispatch(uint32_t va, PsxContext& ctx) {",
        "    auto it = g_psx_dispatch.find(va | 0x80000000u);",
        "    if (it != g_psx_dispatch.end()) { it->second(ctx); return true; }",
        "    return false;",
        "}",
    ])

    (src_dir / "psx_recomp_unit.cpp").write_text("\n".join(lines), encoding="utf-8")
    print(f"[OK] Lifted {min(len(funcs), 512)} R3000A/GTE functions (PGXP={args.pgxp}, 16:9={args.widescreen}).")


if __name__ == "__main__":
    main()
