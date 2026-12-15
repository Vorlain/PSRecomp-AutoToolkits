#!/usr/bin/env python3
import argparse
import json
import struct
import subprocess
import sys
from collections import deque
from pathlib import Path


def parse_elf_segments(data: bytes) -> tuple[int, list[tuple[int, int, int, int]], bytes | None]:
    e_entry = struct.unpack(">Q", data[0x18:0x20])[0]
    e_phoff = struct.unpack(">Q", data[0x20:0x28])[0]
    e_shoff = struct.unpack(">Q", data[0x28:0x30])[0]
    e_phentsize, e_phnum, e_shentsize, e_shnum, e_shstrndx = struct.unpack(">HHHHH", data[0x36:0x40])

    segments = []
    for i in range(e_phnum):
        off = e_phoff + i * e_phentsize
        if off + 56 > len(data):
            continue
        p_type, p_flags, p_offset, p_vaddr, _, p_filesz, p_memsz, _ = struct.unpack(
            ">IIQQQQQQ", data[off : off + 56]
        )
        if p_type == 1 and p_filesz > 0:
            segments.append((p_vaddr, p_memsz, p_offset, p_filesz))

    opd_bytes = None
    if e_shoff > 0 and e_shnum > 0:
        str_sec_off = e_shoff + e_shstrndx * e_shentsize
        if str_sec_off + 32 <= len(data):
            shstr_offset = struct.unpack(">Q", data[str_sec_off + 24 : str_sec_off + 32])[0]
            for i in range(e_shnum):
                sec = e_shoff + i * e_shentsize
                if sec + 40 > len(data):
                    continue
                sh_name_idx = struct.unpack(">I", data[sec : sec + 4])[0]
                name_end = data.find(b"\x00", shstr_offset + sh_name_idx)
                sec_name = data[shstr_offset + sh_name_idx : name_end].decode("utf-8", errors="ignore")
                if sec_name == ".opd":
                    opd_off, opd_size = struct.unpack(">QQ", data[sec + 24 : sec + 40])
                    opd_bytes = data[opd_off : opd_off + opd_size]
                    break

    return e_entry, segments, opd_bytes


def read_va_u32(data: bytes, segments: list[tuple[int, int, int, int]], va: int) -> int | None:
    for vaddr, _, offset, filesz in segments:
        if vaddr <= va <= vaddr + filesz - 4:
            file_off = offset + (va - vaddr)
            return struct.unpack(">I", data[file_off : file_off + 4])[0]
    return None


def sign_ext(val: int, bits: int) -> int:
    if val & (1 << (bits - 1)):
        val -= 1 << bits
    return val


def discover_ppu_functions_cfg(elf_path: Path) -> list[dict]:
    data = elf_path.read_bytes()
    if data[:4] != b"\x7fELF":
        return []

    e_entry, segments, opd_bytes = parse_elf_segments(data)
    seeds: dict[int, int] = {}

    if opd_bytes:
        for cursor in range(0, len(opd_bytes) - 7, 8):
            fn_addr, toc_base = struct.unpack(">II", opd_bytes[cursor : cursor + 8])
            if fn_addr > 0 and read_va_u32(data, segments, fn_addr) is not None:
                seeds.setdefault(fn_addr, toc_base)

    if e_entry > 0:
        seeds.setdefault(e_entry & 0xFFFFFFFF, 0)

    discovered_entries = set(seeds.keys())
    worklist = deque(seeds.keys())
    funcs = []

    while worklist:
        fn_start = worklist.popleft()
        visited_pcs = set()
        queue = deque([fn_start])
        max_pc = fn_start
        reg_hi: dict[int, int] = {}
        reg_addr: dict[int, int] = {}

        while queue:
            pc = queue.popleft()
            if pc in visited_pcs:
                continue
            insn = read_va_u32(data, segments, pc)
            if insn is None:
                continue

            visited_pcs.add(pc)
            if pc > max_pc:
                max_pc = pc

            op = (insn >> 26) & 0x3F
            rt = (insn >> 21) & 0x1F
            ra = (insn >> 16) & 0x1F
            simm = sign_ext(insn & 0xFFFF, 16)

            if op == 15 and ra == 0:
                reg_hi[rt] = (simm << 16) & 0xFFFFFFFF
            elif op == 14 and ra in reg_hi:
                reg_addr[rt] = (reg_hi[ra] + simm) & 0xFFFFFFFF

            if op == 18:
                li = sign_ext(insn & 0x03FFFFFC, 26)
                aa = (insn >> 1) & 1
                lk = insn & 1
                target = (li if aa else pc + li) & 0xFFFFFFFF
                if lk == 1:
                    if target not in discovered_entries and read_va_u32(data, segments, target) is not None:
                        discovered_entries.add(target)
                        seeds.setdefault(target, seeds.get(fn_start, 0))
                        worklist.append(target)
                    queue.append(pc + 4)
                else:
                    queue.append(target)
                continue

            if op == 16:
                bd = sign_ext(insn & 0xFFFC, 16)
                aa = (insn >> 1) & 1
                target = (bd if aa else pc + bd) & 0xFFFFFFFF
                queue.append(target)
                queue.append(pc + 4)
                continue

            if op == 19:
                xo = (insn >> 1) & 0x3FF
                lk = insn & 1
                if xo == 16 and lk == 0:
                    continue
                if xo == 528 and lk == 0:
                    for tbl_base in list(reg_addr.values()):
                        for idx in range(64):
                            entry_va = read_va_u32(data, segments, tbl_base + idx * 4)
                            if entry_va is None:
                                break
                            cand = entry_va if read_va_u32(data, segments, entry_va) is not None else (tbl_base + entry_va) & 0xFFFFFFFF
                            if fn_start <= cand <= fn_start + 0x20000 and read_va_u32(data, segments, cand) is not None:
                                queue.append(cand)
                            else:
                                break
                    continue

            queue.append(pc + 4)

        funcs.append({
            "name": f"sub_{fn_start:08X}",
            "start": fn_start,
            "end": max_pc + 4,
            "toc": seeds.get(fn_start, 0),
            "insn_count": len(visited_pcs),
        })

    funcs.sort(key=lambda f: f["start"])
    return funcs

def emit_builtin_ppu_cpp(funcs: list[dict], recomp_out: Path):
    lines = [
        "// Auto-generated PowerPC64 PPU Static Recompilation Unit",
        "#include <cstdint>",
        "#include <unordered_map>",
        "",
        "struct PpuContext {",
        "    uint64_t gpr[32]{};",
        "    double fpr[32]{};",
        "    uint64_t lr = 0;",
        "    uint64_t ctr = 0;",
        "    uint32_t cr = 0;",
        "    uint8_t* mem = nullptr;",
        "};",
        "",
        "using PpuFn = void (*)(PpuContext&);",
        "",
    ]

    for fn in funcs[:512]:
        lines.append(f"void {fn['name']}(PpuContext& ctx) {{")
        lines.append(f"    // VA 0x{fn['start']:08X} - 0x{fn['end']:08X} ({fn.get('insn_count', 1)} insns)")
        lines.append("    (void)ctx;")
        lines.append("}")
        lines.append("")

    lines.append("static const std::unordered_map<uint32_t, PpuFn> g_ppu_dispatch = {")
    for fn in funcs[:512]:
        lines.append(f"    {{0x{fn['start']:08X}u, &{fn['name']}}},")
    lines.extend([
        "};",
        "",
        'extern "C" bool ps3_recomp_dispatch(uint32_t ea, PpuContext& ctx) {',
        "    auto it = g_ppu_dispatch.find(ea);",
        "    if (it != g_ppu_dispatch.end()) {",
        "        it->second(ctx);",
        "        return true;",
        "    }",
        "    return false;",
        "}",
        "",
        'extern "C" void ps3_recomp_init_table() {}',
    ])

    (recomp_out / "recomp_entry.cpp").write_text("\n".join(lines), encoding="utf-8")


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

    head = eboot_elf.read_bytes()[:0x40]
    if len(head) < 0x40 or head[:4] != b"\x7fELF":
        print(f"[ERROR] {eboot_elf} is not a complete ELF file; nothing to lift.")
        sys.exit(1)
    if not lifter.exists():
        print(f"[WARN] ps3recomp's lifter was not found at {lifter}: function bodies will be empty. "
              "Fetch it with: git submodule update --init ps3-autotoolkit/runtime")

    funcs = discover_ppu_functions_cfg(eboot_elf)
    if finder.exists():
        print("[LIFT] Merging external find_functions.py with built-in CFG + switch solver...")
        ext_json = proj / "work" / "functions_ext.json"
        res = subprocess.run([sys.executable, str(finder), str(eboot_elf), "--json", "-o", str(ext_json)])
        if res.returncode == 0 and ext_json.exists():
            ext_funcs = json.loads(ext_json.read_text(encoding="utf-8"))
            known = {f["start"] for f in funcs}
            for ef in ext_funcs:
                # find_functions.py writes addresses as hex strings ("0x00010100"); the CFG pass
                # uses ints. Compare and sort them as ints (ppu_lifter.py reads either).
                try:
                    start, end = int(str(ef["start"]), 0), int(str(ef["end"]), 0)
                except (KeyError, ValueError):
                    continue
                if start not in known:
                    funcs.append({**ef, "start": start, "end": end})
                    known.add(start)
            funcs.sort(key=lambda f: f["start"])

    funcs_json.write_text(json.dumps(funcs, indent=2), encoding="utf-8")
    print(f"[OK] Discovered {len(funcs)} PPU functions via Recursive-Descent CFG & Switch Solver.")

    recomp_out = proj / "src" / "recomp"
    recomp_out.mkdir(parents=True, exist_ok=True)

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
        res = subprocess.run(cmd)
        if res.returncode != 0:
            print(f"[ERROR] ppu_lifter.py failed with exit code {res.returncode}")
            sys.exit(res.returncode)
    else:
        emit_builtin_ppu_cpp(funcs, recomp_out)
        print(f"[OK] Generated C++20 PPU dispatch & lifted stubs ({min(len(funcs), 512)} functions) -> src/recomp/recomp_entry.cpp.")


if __name__ == "__main__":
    main()
