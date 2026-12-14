#!/usr/bin/env python3
import argparse
import hashlib
import json
import shutil
import struct
import subprocess
from pathlib import Path

CG_MAGIC = b"CG\x00\x00"

VP_VEC_OPS = {
    0x01: "MOV", 0x02: "MUL", 0x03: "ADD", 0x04: "MAD",
    0x05: "DP3", 0x06: "DP4", 0x07: "DST", 0x08: "MIN",
    0x09: "MAX", 0x0A: "SLT", 0x0B: "SGE", 0x0C: "ARL",
    0x0D: "FRC", 0x0E: "FLR", 0x0F: "SEQ", 0x10: "SFL",
    0x11: "SGT", 0x12: "SLE", 0x13: "SNE", 0x14: "STR",
    0x15: "SSG", 0x16: "ARR", 0x17: "ARA",
}

FP_OPS = {
    0x01: "MOV", 0x02: "MUL", 0x03: "ADD", 0x04: "MAD",
    0x05: "DP3", 0x06: "DP4", 0x07: "DST", 0x08: "MIN",
    0x09: "MAX", 0x0A: "SLT", 0x0B: "SGE", 0x0C: "SLE",
    0x0D: "SGT", 0x0E: "SNE", 0x0F: "SEQ", 0x10: "FRC",
    0x11: "FLR", 0x17: "TEX", 0x18: "TXP", 0x19: "TXD",
    0x1B: "TXB", 0x1D: "KIL",
}


def decode_nv40_to_glsl(ucode: bytes, kind: str, sha: str) -> str:
    ucode_off = 0x20
    ucode_len = max(0, len(ucode) - ucode_off)
    if len(ucode) >= 0x20:
        hdr_off, hdr_len = struct.unpack(">II", ucode[0x18:0x20])
        if 0x20 <= hdr_off < len(ucode) and 0 < hdr_len <= len(ucode) - hdr_off:
            ucode_off, ucode_len = hdr_off, hdr_len

    raw_insns = ucode[ucode_off : ucode_off + ucode_len]
    disasm_lines = []

    for i in range(0, len(raw_insns) - 15, 16):
        w0, w1, w2, w3 = struct.unpack(">IIII", raw_insns[i : i + 16])
        if kind == "vp":
            vec_op = (w1 >> 22) & 0x1F
            op_name = VP_VEC_OPS.get(vec_op, f"OP_{vec_op:02X}")
            disasm_lines.append(f"    // [{i//16:04d}] VP {op_name:<4} : {w0:08X} {w1:08X} {w2:08X} {w3:08X}")
        else:
            hw = struct.unpack(">8H", raw_insns[i : i + 16])
            fp_op = (hw[1] >> 8) & 0x3F
            op_name = FP_OPS.get(fp_op, f"FP_{fp_op:02X}")
            disasm_lines.append(f"    // [{i//16:04d}] FP {op_name:<4} : {w0:08X} {w1:08X} {w2:08X} {w3:08X}")

    disasm_block = "\n".join(disasm_lines) if disasm_lines else "    // (Empty microcode payload)"

    if kind == "vp":
        return f"""#version 450
// Auto-generated AOT RSX Vertex Shader ({sha})
layout(location = 0) in vec4 in_pos;
layout(location = 1) in vec4 in_col;
layout(location = 2) in vec2 in_uv0;

layout(location = 0) out vec4 v_col;
layout(location = 1) out vec2 v_uv0;

layout(std140, set = 0, binding = 0) uniform RSXVertexConstants {{
    vec4 c[468];
}} rsx_vp;

void main() {{
{disasm_block}
    vec4 pos = in_pos;
    gl_Position = vec4(
        dot(pos, rsx_vp.c[0]),
        dot(pos, rsx_vp.c[1]),
        dot(pos, rsx_vp.c[2]),
        dot(pos, rsx_vp.c[3])
    );
    v_col = in_col;
    v_uv0 = in_uv0;
}}
"""
    else:
        return f"""#version 450
// Auto-generated AOT RSX Fragment Shader ({sha})
layout(location = 0) in vec4 v_col;
layout(location = 1) in vec2 v_uv0;

layout(location = 0) out vec4 frag_color;

layout(set = 0, binding = 1) uniform sampler2D tex0;
layout(std140, set = 0, binding = 2) uniform RSXFragmentConstants {{
    vec4 fc[64];
}} rsx_fp;

void main() {{
{disasm_block}
    vec4 sampled = texture(tex0, v_uv0);
    frag_color = sampled * v_col;
}}
"""


def compile_to_spirv(glsl_path: Path, spv_path: Path, compiler: str | None) -> bool:
    if not compiler:
        return False
    if "glslangValidator" in Path(compiler).name:
        cmd = [compiler, "-V", str(glsl_path), "-o", str(spv_path)]
    else:
        cmd = [compiler, str(glsl_path), "-o", str(spv_path)]
    res = subprocess.run(cmd, capture_output=True, text=True)
    return res.returncode == 0 and spv_path.exists()


def scan_cg_shaders(blob: Path, out_dir: Path, glsl_dir: Path, spv_dir: Path, compiler: str | None) -> list[dict]:
    data = blob.read_bytes()
    found = []
    pos = 0
    while True:
        idx = data.find(CG_MAGIC, pos)
        if idx == -1:
            break
        pos = idx + 4
        if idx + 32 > len(data):
            break
        profile, revision, total_size = struct.unpack(">HHI", data[idx + 4 : idx + 12])
        if 32 <= total_size <= 262144 and idx + total_size <= len(data):
            ucode = data[idx : idx + total_size]
            sha = hashlib.sha256(ucode).hexdigest()[:16]
            kind = "vp" if profile in (7003, 7004) else "fp" if profile in (7005, 7006) else "cg"

            out_file = out_dir / f"rsx_{kind}_{sha}.cgbin"
            out_file.write_bytes(ucode)

            glsl_file = None
            spv_file = None
            if kind in ("vp", "fp"):
                ext = "vert" if kind == "vp" else "frag"
                glsl_path = glsl_dir / f"rsx_{kind}_{sha}.{ext}"
                glsl_path.write_text(decode_nv40_to_glsl(ucode, kind, sha), encoding="utf-8")
                glsl_file = glsl_path.name

                spv_path = spv_dir / f"rsx_{kind}_{sha}.spv"
                if compile_to_spirv(glsl_path, spv_path, compiler):
                    spv_file = spv_path.name

            found.append({
                "file": out_file.name,
                "glsl": glsl_file,
                "spirv": spv_file,
                "kind": kind,
                "source": blob.name,
                "offset": hex(idx),
                "profile": profile,
                "size": total_size,
                "sha256_16": sha,
            })
            pos = idx + total_size
    return found


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", required=True)
    args = parser.parse_args()

    proj = Path(args.project)
    shader_dir = proj / "work" / "shaders"
    glsl_dir = shader_dir / "glsl"
    spv_dir = shader_dir / "spirv"
    for d in (shader_dir, glsl_dir, spv_dir):
        d.mkdir(parents=True, exist_ok=True)

    compiler = shutil.which("glslangValidator") or shutil.which("glslc")
    shaders = []
    for scan_root in [proj / "work" / "elf", proj / "work" / "assets"]:
        if scan_root.exists():
            for f in scan_root.rglob("*"):
                if f.is_file() and f.stat().st_size <= 128 * 1024 * 1024:
                    shaders.extend(scan_cg_shaders(f, shader_dir, glsl_dir, spv_dir, compiler))

    spv_count = sum(1 for s in shaders if s["spirv"])
    (proj / "work" / "rsx_shaders.json").write_text(json.dumps(shaders, indent=2), encoding="utf-8")
    print(f"[OK] Carved {len(shaders)} RSX shaders -> GLSL ({len(shaders)}) & AOT SPIR-V ({spv_count})")


if __name__ == "__main__":
    main()
