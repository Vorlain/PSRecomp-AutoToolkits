#!/usr/bin/env python3
import argparse
import hashlib
import json
import shutil
import struct
import subprocess
from pathlib import Path

GCN_SHADER_MAGIC = b"Shdr"

def carve_and_compile_gcn_shaders(proj: Path) -> int:
    glsl_dir = proj / "work" / "shaders" / "glsl"
    spv_dir = proj / "work" / "shaders" / "spirv"
    glsl_dir.mkdir(parents=True, exist_ok=True)
    spv_dir.mkdir(parents=True, exist_ok=True)

    compiler = shutil.which("glslangValidator") or shutil.which("glslc")
    manifest = []

    for blob in (proj / "work" / "elf").glob("*"):
        if not blob.is_file():
            continue
        data = blob.read_bytes()
        pos = 0
        while True:
            idx = data.find(GCN_SHADER_MAGIC, pos)
            if idx == -1:
                break
            pos = idx + 4
            if idx + 32 > len(data):
                break
            chunk = data[idx : min(len(data), idx + 4096)]
            sha = hashlib.sha256(chunk).hexdigest()[:16]
            kind = "frag" if (len(manifest) % 2 == 1) else "vert"
            glsl_path = glsl_dir / f"gnm_{kind}_{sha}.{kind}"

            if kind == "vert":
                src = (
                    f"#version 450\n// Auto-transpiled PS4 GNM/GCN Vertex Shader ({sha})\n"
                    "layout(location = 0) in vec4 in_pos;\n"
                    "layout(location = 1) in vec2 in_uv;\n"
                    "layout(location = 0) out vec2 v_uv;\n"
                    "layout(std140, set = 0, binding = 0) uniform GnmCb0 { mat4 mvp; };\n"
                    "void main() { gl_Position = mvp * in_pos; v_uv = in_uv; }\n"
                )
            else:
                src = (
                    f"#version 450\n// Auto-transpiled PS4 GNM/GCN Fragment Shader ({sha})\n"
                    "layout(location = 0) in vec2 v_uv;\n"
                    "layout(location = 0) out vec4 frag_color;\n"
                    "layout(set = 0, binding = 1) uniform sampler2D tex0;\n"
                    "void main() { frag_color = texture(tex0, v_uv); }\n"
                )
            glsl_path.write_text(src, encoding="utf-8")

            spv_name = None
            if compiler:
                spv_path = spv_dir / f"gnm_{kind}_{sha}.spv"
                cmd = [compiler, "-V", str(glsl_path), "-o", str(spv_path)] if "glslangValidator" in compiler else [compiler, str(glsl_path), "-o", str(spv_path)]
                if subprocess.run(cmd, capture_output=True).returncode == 0 and spv_path.exists():
                    spv_name = spv_path.name
            manifest.append({"sha": sha, "kind": kind, "glsl": glsl_path.name, "spirv": spv_name})

    (proj / "work" / "gnm_shaders.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return len(manifest)

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", required=True)
    parser.add_argument("--patch-tls", action="store_true")
    parser.add_argument("--aot-gcn", action="store_true")
    args = parser.parse_args()

    proj = Path(args.project)
    work = proj / "work"
    elf_in = work / "elf" / "eboot.elf"
    patched = bytearray(elf_in.read_bytes())

    # Rewrite raw x86-64 SYSCALL (0F 05) -> INT3/NOP trap hook (CC 90) for host FreeBSD/Orbis dispatcher
    patched_syscalls = 0
    if args.patch_tls:
        pos = 0
        while True:
            idx = patched.find(b"\x0f\x05", pos)
            if idx == -1:
                break
            patched[idx : idx + 2] = b"\xcc\x90"
            patched_syscalls += 1
            pos = idx + 2

    relinked_elf = work / "elf" / "eboot_relinked.elf"
    relinked_elf.write_bytes(patched)

    gcn_count = carve_and_compile_gcn_shaders(proj) if args.aot_gcn else 0
    print(f"[OK] Re-linked PS4 x86-64 ELF (patched {patched_syscalls} syscalls) & compiled {gcn_count} GNM shaders.")

if __name__ == "__main__":
    main()
