#!/usr/bin/env python3
import argparse
import hashlib
import json
import struct
from pathlib import Path

# Sony Cg binary shader header magic ('CG\x00\x00' / 0x00004347 or NV40 ucode markers)
CG_MAGIC = b"CG\x00\x00"

def scan_cg_shaders(blob: Path, out_dir: Path) -> list[dict]:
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
        profile, revision, total_size = struct.unpack(">HHI", data[idx + 4:idx + 12])
        if 32 <= total_size <= 262144 and idx + total_size <= len(data):
            ucode = data[idx:idx + total_size]
            sha = hashlib.sha256(ucode).hexdigest()[:16]
            kind = "vp" if profile in (7003, 7004) else "fp" if profile in (7005, 7006) else "cg"
            out_file = out_dir / f"rsx_{kind}_{sha}.cgbin"
            out_file.write_bytes(ucode)
            found.append({
                "file": out_file.name,
                "source": blob.name,
                "offset": hex(idx),
                "profile": profile,
                "size": total_size,
                "sha256_16": sha
            })
            pos = idx + total_size
    return found

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", required=True)
    args = parser.parse_args()

    proj = Path(args.project)
    shader_dir = proj / "work" / "shaders"
    shader_dir.mkdir(parents=True, exist_ok=True)

    shaders = []
    for scan_root in [proj / "work" / "elf", proj / "work" / "assets"]:
        if scan_root.exists():
            for f in scan_root.rglob("*"):
                if f.is_file() and f.stat().st_size <= 128 * 1024 * 1024:
                    shaders.extend(scan_cg_shaders(f, shader_dir))

    (proj / "work" / "rsx_shaders.json").write_text(json.dumps(shaders, indent=2), encoding="utf-8")
    print(f"[OK] Carved {len(shaders)} embedded RSX Cg shader binaries -> work/shaders/")

if __name__ == "__main__":
    main()