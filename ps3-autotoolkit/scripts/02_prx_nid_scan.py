#!/usr/bin/env python3
import argparse
import json
import struct
from pathlib import Path


def load_nid_db(db_path: Path) -> dict:
    if db_path.exists():
        return json.loads(db_path.read_text(encoding="utf-8-sig"))
    return {}


def scan_elf_imports(elf_path: Path, nid_db: dict) -> list[dict]:
    data = elf_path.read_bytes()
    if len(data) < 0x40 or data[:4] != b"\x7fELF" or data[4] != 2 or data[5] != 2:
        print(f"[WARN] {elf_path.name} is not a complete 64-bit Big-Endian PS3 ELF; skipped.")
        return []

    e_phoff = struct.unpack(">Q", data[0x20:0x28])[0]
    e_phentsize, e_phnum = struct.unpack(">HH", data[0x36:0x3A])

    segments = []
    for i in range(e_phnum):
        off = e_phoff + i * e_phentsize
        if off + 56 > len(data):
            break
        p_type, p_flags, p_offset, p_vaddr, p_paddr, p_filesz, p_memsz, p_align = struct.unpack(
            ">IIQQQQQQ", data[off:off + 56]
        )
        if p_type == 1:
            segments.append((p_vaddr, p_vaddr + p_filesz, p_offset))

    def vaddr_to_offset(vaddr: int):
        for start, end, f_off in segments:
            if start <= vaddr < end:
                return f_off + (vaddr - start)
        return None

    # PT_PROC_PRX_PARAM points at sys_proc_prx_param: size, magic 0x1B434CEC, version,
    # unk, then the export table start/end and the import (lib stub) table start/end.
    # Each import entry: size u8 @0, version u16 @2, attributes u16 @4, function count
    # u16 @6, variable count u16 @8, TLS count u16 @10, name @16, NID table @20 and
    # stub table @24 (the layout the runtime's tools/elf_parser.py reads).
    imports = []
    for i in range(e_phnum):
        off = e_phoff + i * e_phentsize
        p_type, _, p_offset, p_vaddr, _, p_filesz, _, _ = struct.unpack(">IIQQQQQQ", data[off:off + 56])
        if p_type != 0x60000002 or p_filesz < 0x20:
            continue
        magic = struct.unpack(">I", data[p_offset + 4:p_offset + 8])[0]
        if magic != 0x1B434CEC:
            continue
        libstub_start, libstub_end = struct.unpack(">II", data[p_offset + 24:p_offset + 32])
        cur = vaddr_to_offset(libstub_start)
        end = vaddr_to_offset(libstub_end)
        if cur is None or end is None:
            continue
        while cur + 0x2C <= end:
            s_size = data[cur]
            if s_size == 0:
                break
            num_funcs = struct.unpack(">H", data[cur + 6:cur + 8])[0]
            name_ptr, fnid_ptr, stub_ptr = struct.unpack(">III", data[cur + 16:cur + 28])
            name_off = vaddr_to_offset(name_ptr)
            mod_name = "unknown"
            if name_off is not None:
                n_end = data.find(b"\x00", name_off)
                mod_name = data[name_off:n_end].decode("utf-8", errors="ignore")
            fnid_off = vaddr_to_offset(fnid_ptr)
            stub_off = vaddr_to_offset(stub_ptr)
            funcs = []
            if fnid_off is not None:
                for f_idx in range(num_funcs):
                    nid_val = struct.unpack(">I", data[fnid_off + f_idx * 4:fnid_off + f_idx * 4 + 4])[0]
                    nid_hex = f"0x{nid_val:08X}"
                    fn = {"nid": nid_hex, "name": nid_db.get(mod_name, {}).get(nid_hex, f"unk_{nid_val:08X}")}
                    if stub_off is not None:
                        fn["stub"] = "0x%08X" % struct.unpack(">I", data[stub_off + f_idx * 4:stub_off + f_idx * 4 + 4])[0]
                    funcs.append(fn)
            imports.append({"module": mod_name, "functions": funcs})
            cur += s_size
    return imports


def generate_stubs_cpp(imports: list[dict], out_cpp: Path):
    lines = [
        "// Auto-generated PS3 HLE Module & NID Stubs",
        "#include <cstdio>",
        "#include <cstdint>",
        "",
        "extern \"C\" {",
        ""
    ]
    seen = set()
    for mod in imports:
        mod_name = mod["module"]
        lines.append(f"// Module: {mod_name}")
        for fn in mod["functions"]:
            sym = f"{mod_name}_{fn['name']}"
            if sym in seen:
                continue
            seen.add(sym)
            lines.append(f"int64_t {sym}() {{")
            lines.append(f"    std::printf(\"[HLE-STUB] {mod_name}::{fn['name']} ({fn['nid']}) called\\n\");")
            lines.append("    return 0;")
            lines.append("}")
        lines.append("")
    lines.append("} // extern \"C\"")
    out_cpp.write_text("\n".join(lines), encoding="utf-8-sig")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", required=True)
    parser.add_argument("--db", required=True)
    args = parser.parse_args()

    proj = Path(args.project)
    nid_db = load_nid_db(Path(args.db))
    elf_dir = proj / "work" / "elf"

    all_imports = []
    for elf in sorted(elf_dir.glob("*.elf")):
        print(f"[SCAN] Inspecting PRX/NID imports in {elf.name}...")
        found = scan_elf_imports(elf, nid_db)
        all_imports.extend(found)
        if elf.name == "EBOOT.elf":
            # The list ppu_lifter.py --hle-stubs reads (04_lift_and_patch.py), and that
            # 12_rpcn_netcode_patch.py and 13_np_online.py report from: one entry per
            # imported function, with its stub address.
            lifter_list = []
            for mod in found:
                for fn in mod["functions"]:
                    if "stub" not in fn:
                        continue
                    entry = {"lib": mod["module"], "nid": fn["nid"], "stub": fn["stub"]}
                    if not fn["name"].startswith("unk_"):
                        entry["name"] = fn["name"]
                    lifter_list.append(entry)
            (proj / "work" / "EBOOT.imports.json").write_text(json.dumps(lifter_list, indent=1), encoding="utf-8")

    report_path = proj / "work" / "prx_imports.json"
    report_path.write_text(json.dumps(all_imports, indent=2), encoding="utf-8-sig")

    src_dir = proj / "src"
    src_dir.mkdir(parents=True, exist_ok=True)
    generate_stubs_cpp(all_imports, src_dir / "hle_stubs.cpp")
    n_funcs = sum(len(m["functions"]) for m in all_imports)
    print(f"[OK] Cataloged {len(all_imports)} PRX modules, {n_funcs} imported functions -> src/hle_stubs.cpp")


if __name__ == "__main__":
    main()
