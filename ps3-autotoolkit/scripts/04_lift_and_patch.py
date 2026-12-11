#!/usr/bin/env python3
import argparse
import json
import struct
import subprocess
import sys
from pathlib import Path


def discover_ppu_functions(elf_path: Path) -> list[dict]:
    data = elf_path.read_bytes()
    if data[:4] != b"\x7fELF":
        return []

    e_entry = struct.unpack(">Q", data[0x18:0x20])[0]
    e_shoff = struct.unpack(">Q", data[0x28:0x30])[0]
    e_shentsize, e_shnum, e_shstrndx = struct.unpack(">HHH", data[0x3A:0x40])

    str_sec_off = e_shoff + e_shstrndx * e_shentsize
    shstr_offset = struct.unpack(">Q", data[str_sec_off + 24:str_sec_off + 32])[0]

    opd_off = None
    opd_size = 0
    for i in range(e_shnum):
        sec = e_shoff + i * e_shentsize
        sh_name_idx = struct.unpack(">I", data[sec:sec + 4])[0]
        name_end = data.find(b"\x00", shstr_offset + sh_name_idx)
        sec_name = data[shstr_offset + sh_name_idx:name_end].decode("utf-8", errors="ignore")
        if sec_name == ".opd":
            opd_off, opd_size = struct.unpack(">QQ", data[sec + 24:sec + 40])
            break

    funcs = []
    seen_addrs = set()

    if opd_off and opd_size > 0:
        for cursor in range(opd_off, opd_off + opd_size, 8):
            fn_addr, toc_base = struct.unpack(">II", data[cursor:cursor + 8])
            if fn_addr > 0 and fn_addr not in seen_addrs:
                seen_addrs.add(fn_addr)
                funcs.append({
                    "name": f"sub_{fn_addr:08X}",
                    "address": f"0x{fn_addr:08X}",
                    "toc": f"0x{toc_base:08X}"
                })
    else:
        funcs.append({"name": "entry_point", "address": f"0x{e_entry:08X}", "toc": "0x0"})

    return funcs


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", required=True)
    parser.add_argument("--runtime", required=True)
    args = parser.parse_args()

    proj = Path(args.project)
    runtime = Path(args.runtime)
    eboot_elf = proj / "work" / "elf" / "EBOOT.elf"

    if not eboot_elf.exists():
        print("[WARN] EBOOT.elf not found; skipping function discovery & lifting.")
        return

    funcs = discover_ppu_functions(eboot_elf)
    funcs_json = proj / "work" / "functions.json"
    funcs_json.write_text(json.dumps(funcs, indent=2), encoding="utf-8")
    print(f"[OK] Discovered {len(funcs)} PPU functions via OPD/ELF headers.")

    recomp_out = proj / "src" / "recomp"
    recomp_out.mkdir(parents=True, exist_ok=True)

    lifter = runtime / "tools" / "ppu_lifter.py"
    if lifter.exists():
        cmd = [
            sys.executable, str(lifter),
            "--elf", str(eboot_elf),
            "--functions", str(funcs_json),
            "--out", str(recomp_out)
        ]
        subprocess.run(cmd)
    else:
        stub_recomp = recomp_out / "recomp_entry.cpp"
        stub_recomp.write_text(
            "// Generated PPU Recompilation Unit\n"
            "#include <cstdint>\n\n"
            "extern \"C\" void ps3_recomp_init_table() {\n"
            f"    // Registered {len(funcs)} OPD function entries\n"
            "}\n",
            encoding="utf-8"
        )
        print(f"[INFO] Runtime lifter not found at {lifter}; generated compilable stub src/recomp/recomp_entry.cpp.")


if __name__ == "__main__":
    main()
