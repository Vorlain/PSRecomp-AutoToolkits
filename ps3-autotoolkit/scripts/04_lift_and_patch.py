#!/usr/bin/env python3
import argparse
import json
import struct
import subprocess
import sys
from pathlib import Path

def discover_ppu_functions_fallback(elf_path: Path) -> list[dict]:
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
                    "start": fn_addr,
                    "end": fn_addr + 4,
                    "toc": toc_base
                })
    else:
        funcs.append({"name": "entry_point", "start": e_entry, "end": e_entry + 4, "toc": 0})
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

    funcs_json = proj / "work" / "functions.json"
    finder = runtime / "tools" / "find_functions.py"
    lifter = runtime / "tools" / "ppu_lifter.py"

    # 1. Run ps3recomp find_functions.py if available, else fallback OPD scanner
    if finder.exists():
        print("[LIFT] Discovering PPU function boundaries via ps3recomp find_functions.py...")
        res = subprocess.run([
            sys.executable, str(finder),
            str(eboot_elf),
            "--json",
            "-o", str(funcs_json)
        ])
        if res.returncode != 0 or not funcs_json.exists():
            funcs = discover_ppu_functions_fallback(eboot_elf)
            funcs_json.write_text(json.dumps(funcs, indent=2), encoding="utf-8")
    else:
        funcs = discover_ppu_functions_fallback(eboot_elf)
        funcs_json.write_text(json.dumps(funcs, indent=2), encoding="utf-8")
        print(f"[OK] Discovered {len(funcs)} PPU functions via built-in OPD scanner.")

    recomp_out = proj / "src" / "recomp"
    recomp_out.mkdir(parents=True, exist_ok=True)

    # 2. Run ps3recomp ppu_lifter.py with exact positional ELF + --functions + --hle-stubs
    if lifter.exists():
        print("[LIFT] Lifting PPU functions to C via ps3recomp ppu_lifter.py...")
        cmd = [
            sys.executable, str(lifter),
            str(eboot_elf),
            "--output", str(recomp_out),
            "--functions", str(funcs_json),
        ]
        imports_json = proj / "work" / "EBOOT.imports.json"
        if imports_json.exists():
            cmd.extend(["--hle-stubs", str(imports_json)])
        subprocess.run(cmd)
    else:
        stub_recomp = recomp_out / "recomp_entry.cpp"
        stub_recomp.write_text(
            "// Generated PPU Recompilation Unit\n"
            "#include <cstdint>\n\n"
            "extern \"C\" void ps3_recomp_init_table() {}\n",
            encoding="utf-8"
        )
        print(f"[INFO] Runtime lifter not found at {lifter}; generated compilable stub src/recomp/recomp_entry.cpp.")

if __name__ == "__main__":
    main()