#!/usr/bin/env python3
import argparse
import json
import re
import shutil
import struct
from pathlib import Path

PS4_SELF_MAGIC = b"\x4F\x15\x3D\x1D"
PS4_PKG_MAGIC = b"\x7FCNT"

def unwrap_ps4_self(src: Path, dst_elf: Path) -> bool:
    data = src.read_bytes()
    if data[:4] == b"\x7fELF":
        dst_elf.write_bytes(data)
        return True
    elf_idx = data.find(b"\x7fELF")
    if elf_idx != -1:
        dst_elf.write_bytes(data[elf_idx:])
        return True
    return False

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    src = Path(args.input).resolve()
    proj = Path(args.out).resolve()
    work = proj / "work"
    elf_dir = work / "elf"
    assets_dir = work / "assets"
    for d in (work, elf_dir, assets_dir):
        d.mkdir(parents=True, exist_ok=True)

    title_id = "CUSA00000"
    sprx_list = []

    if src.is_dir():
        shutil.copytree(src, assets_dir, dirs_exist_ok=True)
        sfo = assets_dir / "sce_sys" / "param.sfo"
        if sfo.exists():
            m = re.search(rb"(CUSA\d{5})", sfo.read_bytes())
            if m:
                title_id = m.group(1).decode("ascii")
        eboot_src = assets_dir / "eboot.bin"
        for sprx in assets_dir.rglob("*.sprx"):
            out_s = elf_dir / f"{sprx.stem}.elf"
            if unwrap_ps4_self(sprx, out_s):
                sprx_list.append(out_s.name)
    elif src.suffix.lower() == ".pkg":
        raw = src.read_bytes()
        m = re.search(rb"(CUSA\d{5})", raw[:4096])
        if m:
            title_id = m.group(1).decode("ascii")
        eboot_src = src
    else:
        eboot_src = src

    eboot_elf = elf_dir / "eboot.elf"
    if not eboot_src.exists() or not unwrap_ps4_self(eboot_src, eboot_elf):
        raise RuntimeError(f"Could not locate decrypted PS4 ELF inside {eboot_src}")

    meta = {
        "title_id": title_id,
        "eboot_elf": "eboot.elf",
        "sprx_modules": sprx_list,
    }
    (work / "ps4_meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(f"[OK] Ingested PS4 {title_id} | EBOOT ELF={eboot_elf.stat().st_size}B | SPRX={len(sprx_list)}")

if __name__ == "__main__":
    main()
