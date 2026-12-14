#!/usr/bin/env python3
import argparse
import json
import re
import shutil
import struct
from pathlib import Path

PSX_EXE_MAGIC = b"PS-X EXE"


def extract_from_raw_image(img_path: Path, work_dir: Path) -> tuple[Path | None, str, str]:
    data = img_path.read_bytes()
    boot_name = "SLUS_000.00"
    region = "NTSC-U"

    cnf_idx = data.find(b"BOOT = cdrom:\\")
    if cnf_idx != -1:
        snippet = data[cnf_idx : cnf_idx + 120].decode("ascii", errors="ignore")
        m = re.search(r"BOOT\s*=\s*cdrom:\\+([A-Za-z0-9_.\-]+)", snippet)
        if m:
            boot_name = m.group(1).strip()
        if "PAL" in snippet.upper() or boot_name.upper().startswith(("SCES", "SLES")):
            region = "PAL"
        elif boot_name.upper().startswith(("SCPS", "SLPS", "SLPM")):
            region = "NTSC-J"

    exe_idx = data.find(PSX_EXE_MAGIC)
    if exe_idx == -1:
        return None, boot_name, region

    t_size = struct.unpack("<I", data[exe_idx + 0x1C : exe_idx + 0x20])[0]
    total_len = min(len(data) - exe_idx, 0x800 + t_size)
    out_exe = work_dir / f"{boot_name}.exe"
    out_exe.write_bytes(data[exe_idx : exe_idx + total_len])
    return out_exe, boot_name, region


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    src = Path(args.input).resolve()
    proj = Path(args.out).resolve()
    work_dir = proj / "work"
    work_dir.mkdir(parents=True, exist_ok=True)

    if src.suffix.lower() == ".cue":
        bin_cand = src.with_suffix(".bin")
        if bin_cand.exists():
            src = bin_cand

    raw = src.read_bytes()
    if raw[:8] == PSX_EXE_MAGIC:
        boot_exe = work_dir / src.name
        shutil.copy2(src, boot_exe)
        title_id = src.stem
        region = "NTSC-U"
    else:
        boot_exe, title_id, region = extract_from_raw_image(src, work_dir)
        if not boot_exe:
            raise RuntimeError(f"Could not locate PS-X EXE payload inside {src}")

    hdr = boot_exe.read_bytes()[:0x800]
    pc0, gp0, t_addr, t_size = struct.unpack("<IIII", hdr[0x10:0x20])
    sp_base, sp_off = struct.unpack("<II", hdr[0x30:0x38])

    meta = {
        "title_id": title_id,
        "region": region,
        "exe_file": boot_exe.name,
        "pc0": pc0,
        "gp0": gp0,
        "text_addr": t_addr,
        "text_size": t_size,
        "sp_init": (sp_base + sp_off) if sp_base else 0x801FFFF0,
    }
    (work_dir / "psx_meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(f"[OK] Ingested {title_id} ({region}) | Entry PC=0x{pc0:08X} | Load=0x{t_addr:08X} ({t_size} bytes)")


if __name__ == "__main__":
    main()
