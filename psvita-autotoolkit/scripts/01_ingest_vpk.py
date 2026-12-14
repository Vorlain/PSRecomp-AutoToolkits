#!/usr/bin/env python3
import argparse
import json
import re
import shutil
import struct
import zipfile
from pathlib import Path


def parse_sfo_title_id(sfo_path: Path) -> str:
    if not sfo_path.exists():
        return "PCSG00000"
    raw = sfo_path.read_bytes()
    m = re.search(rb"(PCS[A-Z]\d{5})", raw)
    return m.group(1).decode("ascii") if m else "PCSG00000"


def unwrap_fself_to_elf(src_bin: Path, dst_elf: Path) -> bool:
    data = src_bin.read_bytes()
    if data[:4] == b"\x7fELF":
        dst_elf.write_bytes(data)
        return True
    if data[:4] == b"SCE\x00" and len(data) >= 0x40:
        elf_off = struct.unpack("<Q", data[0x10:0x18])[0]
        if 0 < elf_off < len(data) - 52 and data[elf_off : elf_off + 4] == b"\x7fELF":
            dst_elf.write_bytes(data[elf_off:])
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
    assets_dir = work / "assets"
    elf_dir = work / "elf"
    for d in (work, assets_dir, elf_dir):
        d.mkdir(parents=True, exist_ok=True)

    if src.is_file() and src.suffix.lower() == ".vpk":
        with zipfile.ZipFile(src, "r") as zf:
            zf.extractall(assets_dir)
        eboot_src = assets_dir / "eboot.bin"
        sfo_src = assets_dir / "sce_sys" / "param.sfo"
    elif src.is_dir():
        eboot_src = src / "eboot.bin"
        sfo_src = src / "sce_sys" / "param.sfo"
        shutil.copytree(src, assets_dir, dirs_exist_ok=True)
    else:
        eboot_src = src
        sfo_src = src.parent / "sce_sys" / "param.sfo"

    title_id = parse_sfo_title_id(sfo_src)
    eboot_elf = elf_dir / "eboot.elf"
    if not eboot_src.exists() or not unwrap_fself_to_elf(eboot_src, eboot_elf):
        raise RuntimeError(f"Could not extract valid ARM ELF from {eboot_src}")

    gxp_files = [str(p.relative_to(assets_dir)) for p in assets_dir.rglob("*.gxp")]
    suprx_files = [str(p.relative_to(assets_dir)) for p in assets_dir.rglob("*.suprx")]

    meta = {
        "title_id": title_id,
        "eboot_elf": "eboot.elf",
        "gxp_shaders": gxp_files,
        "suprx_modules": suprx_files,
    }
    (work / "vita_meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(f"[OK] Ingested PS Vita {title_id} | ELF={eboot_elf.stat().st_size}B | GXP={len(gxp_files)} | SUPRX={len(suprx_files)}")


if __name__ == "__main__":
    main()
