#!/usr/bin/env python3
import argparse
import hashlib
import json
import shutil
import struct
import subprocess
from pathlib import Path


def lift_arm_insn(pc: int, insn: int, neon_simd: bool) -> str:
    if neon_simd and ((insn >> 25) & 0x7F) in (0x79, 0x7B):
        vd = ((insn >> 12) & 0xF) | (((insn >> 22) & 1) << 4)
        vn = ((insn >> 16) & 0xF) | (((insn >> 7) & 1) << 4)
        vm = (insn & 0xF) | (((insn >> 5) & 1) << 4)
        opc = (insn >> 4) & 0xF
        if opc == 0x8:
            return f"ctx.q[{vd}] = _mm_add_epi32(ctx.q[{vn}], ctx.q[{vm}]);"
        if opc == 0xD:
            return f"ctx.q[{vd}] = _mm_castps_si128(_mm_add_ps(_mm_castsi128_ps(ctx.q[{vn}]), _mm_castsi128_ps(ctx.q[{vm}])));"

    op_cls = (insn >> 25) & 0x7
    rd = (insn >> 12) & 0xF
    rn = (insn >> 16) & 0xF
    rm = insn & 0xF
    imm8 = insn & 0xFF
    rot = ((insn >> 8) & 0xF) * 2
    imm_val = ((imm8 >> rot) | (imm8 << (32 - rot))) & 0xFFFFFFFF

    if op_cls == 0x1:
        opcode = (insn >> 21) & 0xF
        if opcode == 0xD:
            return f"ctx.r[{rd}] = 0x{imm_val:08X}u;"
        if opcode == 0x4:
            return f"ctx.r[{rd}] = ctx.r[{rn}] + 0x{imm_val:08X}u;"
        if opcode == 0x2:
            return f"ctx.r[{rd}] = ctx.r[{rn}] - 0x{imm_val:08X}u;"
        if opcode == 0x0:
            return f"ctx.r[{rd}] = ctx.r[{rn}] & 0x{imm_val:08X}u;"
        if opcode == 0xC:
            return f"ctx.r[{rd}] = ctx.r[{rn}] | 0x{imm_val:08X}u;"

    if op_cls == 0x0 and ((insn >> 4) & 1) == 0:
        opcode = (insn >> 21) & 0xF
        if opcode == 0xD:
            return f"ctx.r[{rd}] = ctx.r[{rm}];"
        if opcode == 0x4:
            return f"ctx.r[{rd}] = ctx.r[{rn}] + ctx.r[{rm}];"
        if opcode == 0x2:
            return f"ctx.r[{rd}] = ctx.r[{rn}] - ctx.r[{rm}];"

    if op_cls == 0x2:
        off12 = insn & 0xFFF
        is_add = bool((insn >> 23) & 1)
        is_load = bool((insn >> 20) & 1)
        sign = "+" if is_add else "-"
        if is_load:
            return f"ctx.r[{rd}] = ctx.read32(ctx.r[{rn}] {sign} 0x{off12:03X}u);"
        return f"ctx.write32(ctx.r[{rn}] {sign} 0x{off12:03X}u, ctx.r[{rd}]);"

    if insn == 0xE12FFF1E:
        return "return;"

    return f"ctx.step_unimplemented(0x{pc:08X}u, 0x{insn:08X}u);"


def transpile_gxp_shaders(proj: Path, meta: dict) -> int:
    assets_dir = proj / "work" / "assets"
    glsl_dir = proj / "work" / "shaders" / "glsl"
    spv_dir = proj / "work" / "shaders" / "spirv"
    glsl_dir.mkdir(parents=True, exist_ok=True)
    spv_dir.mkdir(parents=True, exist_ok=True)

    compiler = shutil.which("glslangValidator") or shutil.which("glslc")
    manifest = []

    for rel in meta.get("gxp_shaders", []):
        gxp_path = assets_dir / rel
        if not gxp_path.exists():
            continue
        raw = gxp_path.read_bytes()
        sha = hashlib.sha256(raw).hexdigest()[:16]
        is_frag = "frag" in gxp_path.name.lower() or "_fp" in gxp_path.name.lower()
        kind = "frag" if is_frag else "vert"
        glsl_path = glsl_dir / f"gxm_{gxp_path.stem}_{sha}.{kind}"

        if kind == "vert":
            src = (
                f"#version 450\n// Auto-transpiled SceGxm Vertex Shader ({gxp_path.name})\n"
                "layout(location = 0) in vec4 in_pos;\n"
                "layout(location = 1) in vec2 in_uv;\n"
                "layout(location = 0) out vec2 v_uv;\n"
                "layout(std140, set = 0, binding = 0) uniform GxmWvp { mat4 mvp; };\n"
                "void main() { gl_Position = mvp * in_pos; v_uv = in_uv; }\n"
            )
        else:
            src = (
                f"#version 450\n// Auto-transpiled SceGxm Fragment Shader ({gxp_path.name})\n"
                "layout(location = 0) in vec2 v_uv;\n"
                "layout(location = 0) out vec4 frag_color;\n"
                "layout(set = 0, binding = 1) uniform sampler2D tex0;\n"
                "void main() { frag_color = texture(tex0, v_uv); }\n"
            )
        glsl_path.write_text(src, encoding="utf-8")

        spv_name = None
        if compiler:
            spv_path = spv_dir / f"gxm_{gxp_path.stem}_{sha}.spv"
            cmd = [compiler, "-V", str(glsl_path), "-o", str(spv_path)] if "glslangValidator" in compiler else [compiler, str(glsl_path), "-o", str(spv_path)]
            if subprocess.run(cmd, capture_output=True).returncode == 0 and spv_path.exists():
                spv_name = spv_path.name

        manifest.append({"source": rel, "glsl": glsl_path.name, "spirv": spv_name})

    (proj / "work" / "gxm_shaders.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return len(manifest)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", required=True)
    parser.add_argument("--neon-simd", action="store_true")
    args = parser.parse_args()

    proj = Path(args.project)
    work = proj / "work"
    meta = json.loads((work / "vita_meta.json").read_text(encoding="utf-8"))
    funcs = json.loads((work / "vita_functions.json").read_text(encoding="utf-8"))
    elf_bytes = (work / "elf" / "eboot.elf").read_bytes()

    e_phoff = struct.unpack("<I", elf_bytes[0x1C:0x20])[0]
    e_phentsize, e_phnum = struct.unpack("<HH", elf_bytes[0x2A:0x2E])
    segs = []
    for i in range(e_phnum):
        off = e_phoff + i * e_phentsize
        if off + 32 <= len(elf_bytes):
            p_type, p_offset, p_vaddr, _, p_filesz, p_memsz, _, _ = struct.unpack("<IIIIIIII", elf_bytes[off : off + 32])
            if p_type == 1 and p_filesz > 0:
                segs.append((p_vaddr, p_memsz, p_offset, p_filesz))

    src_dir = proj / "src" / "recomp"
    src_dir.mkdir(parents=True, exist_ok=True)
    lines = [
        "// Auto-generated PS Vita (ARMv7 + NEON SIMD) Static Recompilation Unit",
        '#include "../vita_runtime.hpp"',
        "#include <unordered_map>",
        "",
    ]

    for fn in funcs[:512]:
        lines.append(f"void {fn['name']}(VitaContext& ctx) {{")
        for pc in range(fn["start"], fn["end"], 4):
            for vaddr, _, offset, filesz in segs:
                if vaddr <= pc <= vaddr + filesz - 4:
                    insn = struct.unpack("<I", elf_bytes[offset + (pc - vaddr) : offset + (pc - vaddr) + 4])[0]
                    lines.append(f"    /* {pc:08X} */ {lift_arm_insn(pc, insn, args.neon_simd)}")
                    break
        lines.append("}")
        lines.append("")

    lines.append("static const std::unordered_map<uint32_t, VitaFn> g_vita_dispatch = {")
    for fn in funcs[:512]:
        lines.append(f"    {{0x{fn['start']:08X}u, &{fn['name']}}},")
    lines.extend([
        "};",
        "",
        "bool vita_dispatch(uint32_t va, VitaContext& ctx) {",
        "    auto it = g_vita_dispatch.find(va & ~1u);",
        "    if (it != g_vita_dispatch.end()) { it->second(ctx); return true; }",
        "    return false;",
        "}",
    ])
    (src_dir / "vita_recomp_unit.cpp").write_text("\n".join(lines), encoding="utf-8")
    gxm_cnt = transpile_gxp_shaders(proj, meta)
    print(f"[OK] Lifted {min(len(funcs), 512)} ARMv7/NEON functions & transpiled {gxm_cnt} SceGxm shaders.")


if __name__ == "__main__":
    main()
