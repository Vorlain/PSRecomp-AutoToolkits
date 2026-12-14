#!/usr/bin/env python3
import argparse
import json
import re
import shutil
from pathlib import Path

def unwrap_prospero_self(src: Path, dst_elf: Path) -> bool:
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

    title_id = "PPSA00000"
    prx_list = []

    if src.is_dir():
        shutil.copytree(src, assets_dir, dirs_exist_ok=True)
        param_json = assets_dir / "sce_sys" / "param.json"
        if param_json.exists():
            try:
                pdata = json.loads(param_json.read_text(encoding="utf-8"))
                title_id = pdata.get("titleId", title_id)
            except Exception:
                pass
        eboot_src = assets_dir / "eboot.bin"
        for prx in assets_dir.rglob("*.prx"):
            out_p = elf_dir / f"{prx.stem}.elf"
            if unwrap_prospero_self(prx, out_p):
                prx_list.append(out_p.name)
    elif src.suffix.lower() == ".pkg":
        raw = src.read_bytes()
        m = re.search(rb"(PPSA\d{5})", raw[:8192])
        if m:
            title_id = m.group(1).decode("ascii")
        eboot_src = src
    else:
        eboot_src = src

    eboot_elf = elf_dir / "eboot.elf"
    if not eboot_src.exists() or not unwrap_prospero_self(eboot_src, eboot_elf):
        raise RuntimeError(f"Could not extract decrypted PS5 ELF inside {eboot_src}")

    meta = {
        "title_id": title_id,
        "eboot_elf": "eboot.elf",
        "prx_modules": prx_list,
    }
    (work / "ps5_meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(f"[OK] Ingested PS5 {title_id} | EBOOT ELF={eboot_elf.stat().st_size}B | PRX={len(prx_list)}")

if __name__ == "__main__":
    main()
