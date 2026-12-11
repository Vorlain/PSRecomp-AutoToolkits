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
    if data[:4] != b"\x7fELF" or data[4] != 2 or data[5] != 2:
        print(f"[WARN] {elf_path.name} is not a 64-bit Big-Endian PS3 ELF.")
        return []

    e_phoff = struct.unpack(">Q", data[0x20:0x28])[0]
    e_phentsize, e_phnum = struct.unpack(">HH", data[0x36:0x3A])

    segments = []
    for i in range(e_phnum):
        off = e_phoff + i * e_phentsize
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

    imports = []
    for i in range(e_phnum):
        off = e_phoff + i * e_phentsize
        p_type, _, p_offset, p_vaddr, _, p_filesz, _, _ = struct.unpack(">IIQQQQQQ", data[off:off + 56])
        if p_type == 0x60000002:
            magic, ver = struct.unpack(">II", data[p_offset:p_offset + 8])
            if magic == 0x1B434CEC:
                _, _, _, _, libstub_start, libstub_end = struct.unpack(">IIIIII", data[p_offset + 8:p_offset + 32])
                cur = vaddr_to_offset(libstub_start)
                end = vaddr_to_offset(libstub_end)
                if cur is not None and end is not None:
                    while cur + 44 <= end:
                        hdr = struct.unpack(">BBHIIIIIIIII", data[cur:cur + 44])
                        s_size = hdr[0]
                        num_funcs = hdr[3]
                        name_ptr = hdr[6]
                        fnid_ptr = hdr[7]
                        name_off = vaddr_to_offset(name_ptr)
                        mod_name = "unknown"
                        if name_off:
                            n_end = data.find(b"\x00", name_off)
                            mod_name = data[name_off:n_end].decode("utf-8", errors="ignore")
                        fnid_off = vaddr_to_offset(fnid_ptr)
                        nids = []
                        if fnid_off:
                            for f_idx in range(num_funcs):
                                nid_val = struct.unpack(">I", data[fnid_off + f_idx * 4:fnid_off + (f_idx + 1) * 4])[0]
                                nid_hex = f"0x{nid_val:08X}"
                                fn_name = nid_db.get(mod_name, {}).get(nid_hex, f"unk_{nid_val:08X}")
                                nids.append({"nid": nid_hex, "name": fn_name})
                        imports.append({"module": mod_name, "functions": nids})
                        cur += s_size if s_size > 0 else 44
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
    for elf in elf_dir.glob("*.elf"):
        print(f"[SCAN] Inspecting PRX/NID imports in {elf.name}...")
        all_imports.extend(scan_elf_imports(elf, nid_db))

    report_path = proj / "work" / "prx_imports.json"
    report_path.write_text(json.dumps(all_imports, indent=2), encoding="utf-8-sig")

    src_dir = proj / "src"
    src_dir.mkdir(parents=True, exist_ok=True)
    generate_stubs_cpp(all_imports, src_dir / "hle_stubs.cpp")
    print(f"[OK] Cataloged {len(all_imports)} PRX modules -> src/hle_stubs.cpp")


if __name__ == "__main__":
    main()
