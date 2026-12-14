#!/usr/bin/env python3
import argparse
import json
import struct
from collections import deque
from pathlib import Path

VITA_NIDS = {
    0xB295EB61: "sceKernelExitProcess",
    0xC5C09B74: "sceKernelCreateThread",
    0xF08DE149: "sceKernelStartThread",
    0x6C60AC61: "sceCtrlPeekBufferPositive",
    0x169A1D58: "sceTouchPeek",
    0x57726BC1: "sceGxmInitialize",
    0x207AF96B: "sceGxmCreateContext",
    0x8734FF4E: "sceGxmShaderPatcherCreate",
    0x5C36D52F: "sceAudioOutOpenPort",
    0x9A5370C6: "sceAudioOutOutput",
}


def parse_arm_elf(data: bytes) -> tuple[int, list[tuple[int, int, int, int]]]:
    e_entry = struct.unpack("<I", data[0x18:0x1C])[0]
    e_phoff = struct.unpack("<I", data[0x1C:0x20])[0]
    e_phentsize, e_phnum = struct.unpack("<HH", data[0x2A:0x2E])
    segs = []
    for i in range(e_phnum):
        off = e_phoff + i * e_phentsize
        if off + 32 > len(data):
            continue
        p_type, p_offset, p_vaddr, _, p_filesz, p_memsz, _, _ = struct.unpack("<IIIIIIII", data[off : off + 32])
        if p_type == 1 and p_filesz > 0:
            segs.append((p_vaddr, p_memsz, p_offset, p_filesz))
    return e_entry, segs


def read_u32(data: bytes, segs: list[tuple[int, int, int, int]], va: int) -> int | None:
    for vaddr, _, offset, filesz in segs:
        if vaddr <= va <= vaddr + filesz - 4:
            return struct.unpack("<I", data[offset + (va - vaddr) : offset + (va - vaddr) + 4])[0]
    return None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", required=True)
    args = parser.parse_args()

    proj = Path(args.project)
    work = proj / "work"
    elf_bytes = (work / "elf" / "eboot.elf").read_bytes()
    e_entry, segs = parse_arm_elf(elf_bytes)

    entry_va = e_entry & ~1
    discovered = {entry_va}
    worklist = deque([entry_va])
    funcs = []

    while worklist:
        fn_start = worklist.popleft()
        visited = set()
        q = deque([fn_start])
        max_pc = fn_start

        while q:
            pc = q.popleft()
            if pc in visited:
                continue
            insn = read_u32(elf_bytes, segs, pc)
            if insn is None:
                continue
            visited.add(pc)
            max_pc = max(max_pc, pc)

            op_hi = (insn >> 24) & 0x0F
            # ARM B / BL (0xA / 0xB)
            if op_hi in (0x0A, 0x0B):
                imm24 = insn & 0x00FFFFFF
                if imm24 & 0x00800000:
                    imm24 -= 0x01000000
                target = (pc + 8 + (imm24 << 2)) & 0xFFFFFFFF
                if op_hi == 0x0B:
                    if target not in discovered and read_u32(elf_bytes, segs, target) is not None:
                        discovered.add(target)
                        worklist.append(target)
                    q.append(pc + 4)
                else:
                    q.append(target)
                    if ((insn >> 28) & 0xF) != 0xE:
                        q.append(pc + 4)
                continue

            # BX LR (0xE12FFF1E) or POP {..., PC} (0xE8BD8xxx)
            if insn == 0xE12FFF1E or (insn & 0xFFFF8000) == 0xE8BD8000:
                continue

            q.append(pc + 4)

        funcs.append({
            "name": f"vita_sub_{fn_start:08X}",
            "start": fn_start,
            "end": max_pc + 4,
            "thumb": bool(e_entry & 1) if fn_start == entry_va else False,
            "insn_count": len(visited),
        })

    # Scan for known Vita NIDs embedded in .sceLib.stub tables
    resolved_nids = []
    for nid, name in VITA_NIDS.items():
        needle = struct.pack("<I", nid)
        if elf_bytes.find(needle) != -1:
            resolved_nids.append({"nid": hex(nid), "name": name})

    funcs.sort(key=lambda f: f["start"])
    (work / "vita_functions.json").write_text(json.dumps(funcs, indent=2), encoding="utf-8")
    (work / "vita_nids.json").write_text(json.dumps(resolved_nids, indent=2), encoding="utf-8")
    print(f"[OK] Discovered {len(funcs)} ARMv7 functions & resolved {len(resolved_nids)} Vita NIDs.")


if __name__ == "__main__":
    main()
