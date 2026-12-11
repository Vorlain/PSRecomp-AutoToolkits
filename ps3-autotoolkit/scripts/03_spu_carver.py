#!/usr/bin/env python3
import argparse
import hashlib
import json
import struct
from pathlib import Path

ELF_MAGIC = b"\x7fELF"
EM_SPU = 23

def carve_spu_images(blob_path: Path, spu_out_dir: Path) -> list[dict]:
    data = blob_path.read_bytes()
    found = []
    pos = 0
    while True:
        idx = data.find(ELF_MAGIC, pos)
        if idx == -1:
            break
        pos = idx + 4
        if idx == 0:
            continue
        if idx + 52 > len(data):
            break

        ei_class = data[idx + 4]
        ei_data = data[idx + 5]
        if ei_class == 1 and ei_data == 2:
            e_type, e_machine = struct.unpack(">HH", data[idx + 16:idx + 20])
            if e_machine == EM_SPU:
                e_shoff = struct.unpack(">I", data[idx + 32:idx + 36])[0]
                e_shentsize, e_shnum = struct.unpack(">HH", data[idx + 46:idx + 50])
                est_size = e_shoff + (e_shentsize * e_shnum)
                if 64 <= est_size <= 262144 and idx + est_size <= len(data):
                    spu_bytes = data[idx:idx + est_size]
                    sha = hashlib.sha256(spu_bytes).hexdigest()[:16]
                    out_file = spu_out_dir / f"spu_{sha}.elf"
                    out_file.write_bytes(spu_bytes)
                    found.append({
                        "file": out_file.name,
                        "source": blob_path.name,
                        "offset": hex(idx),
                        "size": est_size,
                        "sha256_16": sha
                    })
                    pos = idx + est_size
    return found

def generate_spu_registry_cpp(carved: list[dict], out_cpp: Path):
    lines = [
        "// Auto-generated Cell SPU Image Fingerprint Registry",
        "#include <cstdint>",
        "#include <cstdio>",
        "",
        "struct SpuImageEntry {",
        "    const char* sha256_16;",
        "    uint32_t size;",
        "};",
        "",
        "static const SpuImageEntry g_spu_images[] = {"
    ]
    for item in carved:
        lines.append(f'    {{"{item["sha256_16"]}", {item["size"]}u}},')
    lines.extend([
        "};",
        "",
        "extern \"C\" uint32_t ps3_spu_get_image_count() {",
        f"    return {len(carved)}u;",
        "}"
    ])
    out_cpp.parent.mkdir(parents=True, exist_ok=True)
    out_cpp.write_text("\n".join(lines), encoding="utf-8")

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", required=True)
    args = parser.parse_args()

    proj = Path(args.project)
    spu_dir = proj / "work" / "spu"
    spu_dir.mkdir(parents=True, exist_ok=True)

    carved = []
    for target in (proj / "work" / "elf").glob("*"):
        if target.is_file():
            carved.extend(carve_spu_images(target, spu_dir))

    manifest = proj / "work" / "spu_manifest.json"
    manifest.write_text(json.dumps(carved, indent=2), encoding="utf-8")
    generate_spu_registry_cpp(carved, proj / "src" / "spu_registry.cpp")
    print(f"[OK] Carved {len(carved)} embedded SPU ELF images -> work/spu/ & src/spu_registry.cpp")

if __name__ == "__main__":
    main()