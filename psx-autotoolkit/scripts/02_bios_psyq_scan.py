#!/usr/bin/env python3
import argparse
import json
import struct
from collections import deque
from pathlib import Path

BIOS_A0 = {
    0x13: "SaveState", 0x14: "RestoreState", 0x17: "strcmp", 0x19: "strcpy",
    0x25: "toupper", 0x28: "bzero", 0x2A: "memcpy", 0x2B: "memset",
    0x33: "malloc", 0x34: "free", 0x39: "InitHeap", 0x3F: "printf",
    0x44: "FlushCache", 0x54: "CdInit", 0x70: "_bu_init", 0x96: "AddCDROMDevice",
}
BIOS_B0 = {
    0x07: "DeliverEvent", 0x08: "OpenEvent", 0x0A: "WaitEvent", 0x0B: "TestEvent",
    0x0C: "EnableEvent", 0x12: "InitPAD", 0x13: "StartPAD", 0x15: "PAD_init",
    0x17: "ReturnFromException", 0x32: "open", 0x34: "read", 0x35: "write", 0x36: "close",
    0x3D: "std_out_putchar", 0x4A: "InitCARD", 0x4B: "StartCARD", 0x5B: "ChangeClearPAD",
}
BIOS_C0 = {
    0x0A: "ChangeClearRCnt", 0x0C: "InitDefInt",
}


def sign_ext(v: int, bits: int) -> int:
    if v & (1 << (bits - 1)):
        v -= 1 << bits
    return v


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", required=True)
    args = parser.parse_args()

    proj = Path(args.project)
    work = proj / "work"
    meta = json.loads((work / "psx_meta.json").read_text(encoding="utf-8"))
    exe_bytes = (work / meta["exe_file"]).read_bytes()[0x800:]

    base_va = meta["text_addr"] & 0x1FFFFFFF
    pc0 = meta["pc0"] & 0x1FFFFFFF

    def read_u32(va: int) -> int | None:
        off = (va & 0x1FFFFFFF) - base_va
        if 0 <= off <= len(exe_bytes) - 4:
            return struct.unpack("<I", exe_bytes[off : off + 4])[0]
        return None

    discovered = {pc0}
    worklist = deque([pc0])
    bios_calls = []
    funcs = []

    while worklist:
        fn_start = worklist.popleft()
        visited = set()
        q = deque([fn_start])
        max_pc = fn_start
        reg_t1 = None

        while q:
            pc = q.popleft()
            if pc in visited:
                continue
            insn = read_u32(pc)
            if insn is None:
                continue
            visited.add(pc)
            max_pc = max(max_pc, pc)

            op = (insn >> 26) & 0x3F
            rs = (insn >> 21) & 0x1F
            rt = (insn >> 16) & 0x1F
            imm = insn & 0xFFFF
            simm = sign_ext(imm, 16)
            funct = insn & 0x3F

            # Track li $t1, imm (addiu $t1, $zero, imm) for BIOS vector calls
            if op == 0x09 and rs == 0 and rt == 9:
                reg_t1 = imm

            # J / JAL
            if op in (0x02, 0x03):
                target = ((pc + 4) & 0xF0000000) | ((insn & 0x03FFFFFF) << 2)
                if (target & 0x1FFFFFFF) in (0x000000A0, 0x000000B0, 0x000000C0):
                    vec = target & 0xFF
                    tbl = BIOS_A0 if vec == 0xA0 else BIOS_B0 if vec == 0xB0 else BIOS_C0
                    fn_name = tbl.get(reg_t1, f"bios_{vec:02X}_{reg_t1 or 0:02X}")
                    bios_calls.append({"pc": hex(pc | 0x80000000), "vector": hex(vec), "call": fn_name})
                elif op == 0x03 and (target & 0x1FFFFFFF) not in discovered and read_u32(target) is not None:
                    discovered.add(target & 0x1FFFFFFF)
                    worklist.append(target & 0x1FFFFFFF)
                if op == 0x02:
                    q.append(target & 0x1FFFFFFF)
                    q.append(pc + 4)
                    continue

            # Branches (BEQ, BNE, BLEZ, BGTZ, REGIMM)
            if op in (0x01, 0x04, 0x05, 0x06, 0x07):
                target = (pc + 4 + (simm << 2)) & 0x1FFFFFFF
                q.append(target)
                q.append(pc + 4)
                q.append(pc + 8)
                continue

            # JR $ra (return + branch delay slot)
            if op == 0x00 and funct == 0x08 and rs == 31:
                max_pc = max(max_pc, pc + 4)
                continue

            q.append(pc + 4)

        funcs.append({
            "name": f"psx_sub_{(fn_start | 0x80000000):08X}",
            "start": fn_start | 0x80000000,
            "end": (max_pc + 4) | 0x80000000,
            "insn_count": len(visited),
        })

    funcs.sort(key=lambda f: f["start"])
    (work / "psx_functions.json").write_text(json.dumps(funcs, indent=2), encoding="utf-8")
    (work / "psx_bios_calls.json").write_text(json.dumps(bios_calls, indent=2), encoding="utf-8")
    print(f"[OK] Discovered {len(funcs)} R3000A functions & {len(bios_calls)} BIOS vector calls.")


if __name__ == "__main__":
    main()
