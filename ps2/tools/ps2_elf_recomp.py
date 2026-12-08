import os, re, struct, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ps2_mips_decoder import emit_insn, is_branch, is_uncond_end, branch_cond

EXTRA_STARTS = set()
EE_SYSCALL_NAMES = {
    1: "ResetEE", 2: "SetGsCrt", 4: "Exit", 6: "LoadExecPS2",
    16: "AddIntcHandler", 17: "RemoveIntcHandler", 18: "AddDmacHandler", 19: "RemoveDmacHandler",
    20: "EnableIntc", 21: "DisableIntc", 22: "EnableDmac", 23: "DisableDmac",
    32: "CreateThread", 33: "DeleteThread", 34: "StartThread", 35: "ExitThread",
    36: "ExitDeleteThread", 37: "TerminateThread", 43: "RotateThreadReadyQueue",
    47: "GetThreadId", 50: "SleepThread", 51: "WakeupThread", 52: "iWakeupThread",
    60: "SetupThread", 61: "SetupHeap", 62: "EndOfHeap",
    64: "CreateSema", 65: "DeleteSema", 66: "SignalSema", 67: "iSignalSema",
    68: "WaitSema", 69: "PollSema", 70: "iPollSema", 100: "FlushCache",
    112: "GsGetIMR", 113: "GsPutIMR", 115: "SetVSyncFlag",
    119: "sceSifStopDma", 120: "sceSifSetDChain", 121: "sceSifSetReg", 122: "sceSifGetReg",
    127: "GetMemorySize"
}

def extract_elf_from_iso(iso_path, out_dir):
    with open(iso_path, "rb") as f:
        f.seek(16 * 2048)
        pvd = f.read(2048)
        root_lba, root_sz = struct.unpack("<I4xI", pvd[158:170])
        def find_entry(dir_lba, dir_sz, target):
            f.seek(dir_lba * 2048)
            data = f.read(dir_sz)
            off = 0
            while off < len(data):
                rlen = data[off]
                if rlen == 0:
                    off = ((off // 2048) + 1) * 2048
                    continue
                elba = struct.unpack("<I", data[off+2:off+6])[0]
                esz  = struct.unpack("<I", data[off+10:off+14])[0]
                nlen = data[off+32]
                name = data[off+33:off+33+nlen].decode(errors="ignore").split(";")[0]
                if name.upper() == target.upper():
                    return elba, esz
                off += rlen
            return None
        cnf_loc = find_entry(root_lba, root_sz, "SYSTEM.CNF")
        if not cnf_loc: raise RuntimeError("SYSTEM.CNF not found in ISO")
        f.seek(cnf_loc[0] * 2048)
        cnf_txt = f.read(cnf_loc[1]).decode(errors="ignore")
        m = re.search(r"BOOT2\s*=\s*cdrom0:\\?([^\s;]+)", cnf_txt, re.I)
        if not m: raise RuntimeError("BOOT2 entry not found in SYSTEM.CNF")
        parts = m.group(1).replace("/", "\\").lstrip("\\").split("\\")
        cur_lba, cur_sz = root_lba, root_sz
        for p in parts:
            res = find_entry(cur_lba, cur_sz, p)
            if not res: raise RuntimeError(f"Boot ELF not found: {p}")
            cur_lba, cur_sz = res
        gd = os.path.join(out_dir, "GameData")
        os.makedirs(gd, exist_ok=True)
        elf_out = os.path.join(gd, parts[-1])
        f.seek(cur_lba * 2048)
        open(elf_out, "wb").write(f.read(cur_sz))
        print(f"[PS2Recomp] Auto-extracted {parts[-1]} ({cur_sz} bytes) from ISO")
        return elf_out

def build_ps2_elf(input_path, out_dir):
    os.makedirs(os.path.join(out_dir, "GameData"), exist_ok=True)
    elf_path = extract_elf_from_iso(input_path, out_dir) if input_path.lower().endswith(".iso") else input_path

    ram = bytearray(0x02000000)
    sdata = open(elf_path, "rb").read()
    e_entry, e_phoff, e_shoff, _, _, e_phentsize, e_phnum, e_shentsize, e_shnum, e_shstrndx = struct.unpack("<III IHHHHHH", sdata[24:52])
    for i in range(e_phnum):
        off = e_phoff + i * e_phentsize
        ptype, poff, pva, _, pfsz, _, _, _ = struct.unpack("<IIIIIIII", sdata[off:off+32])
        if ptype == 1 and pfsz > 0:
            ram[pva : pva + pfsz] = sdata[poff : poff + pfsz]

    shstr_off = struct.unpack("<I", sdata[e_shoff + e_shstrndx*e_shentsize + 16 : e_shoff + e_shstrndx*e_shentsize + 20])[0]
    code_ranges, data_ranges, ctors_list = [], [], []
    for i in range(e_shnum):
        sh_name_idx, sh_type, sh_flags, sh_addr, sh_off, sh_size = struct.unpack("<IIIIII", sdata[e_shoff + i*e_shentsize : e_shoff + i*e_shentsize + 24])
        name = sdata[shstr_off + sh_name_idx : sdata.find(b"\x00", shstr_off + sh_name_idx)].decode(errors="ignore")
        if sh_addr >= 0x100000 and sh_size > 0:
            if (sh_flags & 0x4) or name == ".text": code_ranges.append((sh_addr, sh_addr + sh_size))
            elif sh_type == 1:
                data_ranges.append((sh_addr, sh_addr + sh_size))
                if "ctor" in name.lower() or "init" in name.lower():
                    for off in range(0, sh_size, 4):
                        fn = struct.unpack("<I", sdata[sh_off+off:sh_off+off+4])[0]
                        if 0x00100100 <= fn < 0x00800000 and (fn & 3) == 0: ctors_list.append(fn)

    ef = os.path.join(out_dir, "extra_starts.txt")
    file_starts = {int(x.strip(), 16) for x in open(ef) if x.strip()} if os.path.exists(ef) else set()
    starts = {e_entry} | EXTRA_STARTS | file_starts | set(ctors_list)
    syscalls_found = {}

    for c_start, c_end in code_ranges:
        for pc in range(c_start, c_end, 4):
            w = struct.unpack("<I", ram[pc:pc+4])[0]
            if pc >= c_start + 8 and struct.unpack("<I", ram[pc-8:pc-4])[0] == 0x03E00008 and w != 0: starts.add(pc)
            if ((w >> 26) & 0x3F) == 0x03:
                tgt = ((pc + 4) & 0xF0000000) | ((w & 0x03FFFFFF) << 2)
                if any(a <= tgt < b for a, b in code_ranges): starts.add(tgt)
            if w == 0x0000000C and pc >= c_start + 4:
                prev = struct.unpack("<I", ram[pc-4:pc])[0]
                if (prev & 0xFFFF0000) == 0x24030000:
                    sc_num = prev & 0xFFFF
                    if sc_num & 0x8000: sc_num = (0x10000 - sc_num)
                    syscalls_found[pc - 4] = f"sce_ee_{EE_SYSCALL_NAMES.get(sc_num, f'Syscall_{sc_num}')}"
                    starts.add(pc - 4)

    for d_start, d_end in data_ranges + code_ranges:
        for dp in range(d_start, d_end - 4, 4):
            ptr = struct.unpack("<I", ram[dp:dp+4])[0]
            if ptr >= 0x00100100 and (ptr & 3) == 0 and any(a <= ptr < b for a, b in code_ranges): starts.add(ptr)

    starts = sorted(starts)
    gen_dir = os.path.join(out_dir, "port", "gen")
    os.makedirs(gen_dir, exist_ok=True)
    open(os.path.join(out_dir, "GameData", "ps2_image.bin"), "wb").write(ram)
    sif_bind_fns, sif_call_fns = set(), set()

    with open(os.path.join(gen_dir, "ps2_recomp.h"), "w") as hf:
        hf.write(f'#ifndef PS2_RECOMP_H\n#define PS2_RECOMP_H\n#include <math.h>\n#include "ps2_ee.h"\n#include "ps2_bridge.h"\n#define PS2_ENTRY_ADDR 0x{e_entry:08X}u\n')
        hf.write('void ps2_syscall(void);\nvoid ps2_erx_stub_call(uint32_t stub_addr);\nextern void ps2_trace_pc(uint32_t pc);\n')
        for s in starts: hf.write(f'void ps2_fn_{s:08X}(void);\n')
        hf.write('void ps2_recomp_register_all(void);\nvoid ps2_run_global_ctors(void);\n#endif\n')

    chunks = 64
    per = (len(starts) + chunks - 1) // chunks
    start_set = set(starts)
    for cid in range(chunks):
        sub = starts[cid*per : (cid+1)*per]
        with open(os.path.join(gen_dir, f"ps2_funcs_{cid:02d}.c"), "w") as cf:
            cf.write('#include <stdio.h>\n#include "ps2_sdk_hle.h"\n#include <string.h>\n#include "ps2_recomp.h"\n\n')
            for idx_s, s in enumerate(sub):
                gi = cid * per + idx_s
                reg_end = next((b for a, b in code_ranges if a <= s < b), s + 4)
                end_pc = min(starts[gi + 1], reg_end) if gi + 1 < len(starts) and starts[gi + 1] > s else reg_end
                fn_words = [struct.unpack("<I", ram[p:p+4])[0] for p in range(s, end_pc, 4)]
                if 0x3C048000 in fn_words and 0x34840009 in fn_words and len(fn_words) < 90:
                    sif_bind_fns.add(s); syscalls_found[s] = "sceSifBindRpc"
                    cf.write(f'void ps2_fn_{s:08X}(void) {{ extern void ps2_hle_sif_bind(void); ps2_hle_sif_bind(); }}\n\n'); continue
                if 0x3C048000 in fn_words and 0x3484000A in fn_words and len(fn_words) < 120:
                    sif_call_fns.add(s); syscalls_found[s] = "sceSifCallRpc"
                    cf.write(f'void ps2_fn_{s:08X}(void) {{ extern void ps2_hle_sif_call(void); ps2_hle_sif_call(); }}\n\n'); continue

                cf.write(f'void ps2_fn_{s:08X}(void) {{ g_last_call_pc = 0x{s:08X}u; ps2_trace_pc(0x{s:08X}u);\n')
                emitted = set(range(s, end_pc, 4))
                for tpc in range(s, end_pc - 4, 4):
                    if is_branch(struct.unpack("<I", ram[tpc:tpc+4])[0]): emitted.discard(tpc + 4)
                pc, ended_uncond = s, False
                while pc < end_pc:
                    w = struct.unpack("<I", ram[pc:pc+4])[0]; op = (w >> 26) & 0x3F
                    cf.write(f'L_{pc:08X}: ')
                    if is_branch(w) and pc + 4 < reg_end:
                        dw = struct.unpack("<I", ram[pc+4:pc+8])[0]; ds = emit_insn(pc + 4, dw)
                        ended_uncond = is_uncond_end(w) and (pc + 8 >= end_pc)
                        if op == 0 and (w & 0x3F) == 0x08:
                            rs = (w >> 21) & 31
                            cf.write(f'{ds} ' + ('return;\n' if rs == 31 else f'ps2_ee_call(g_ee.r[{rs}].u32[0]); return;\n'))
                        elif op == 0 and (w & 0x3F) == 0x09:
                            rs, rd = (w >> 21) & 31, (w >> 11) & 31
                            cf.write(f'{{ uint32_t t = g_ee.r[{rs}].u32[0]; {ds} g_ee.r[{rd}].u64[0] = 0x{pc+8:08X}u; ps2_ee_call(t); }}\n')
                        elif op == 0x03:
                            tgt = ((pc+4)&0xF0000000)|((w&0x03FFFFFF)<<2)
                            cf.write(f'{ds} g_ee.r[31].u64[0] = 0x{pc+8:08X}u; ' + (f'ps2_fn_{tgt:08X}();\n' if tgt in start_set else f'ps2_ee_call(0x{tgt:08X}u);\n'))
                        elif op == 0x02:
                            tgt = ((pc+4)&0xF0000000)|((w&0x03FFFFFF)<<2)
                            cf.write(f'{ds} ' + (f'goto L_{tgt:08X};\n' if tgt in emitted else f'ps2_ee_call(0x{tgt:08X}u); return;\n'))
                        else:
                            cond, tgt = branch_cond(pc, w)
                            if tgt in emitted: cf.write(f'if ({cond}) {{ {ds} goto L_{tgt:08X}; }} else {{ {ds} }}\n')
                            else: cf.write(f'if ({cond}) {{ {ds} ps2_ee_call(0x{tgt:08X}u); return; }} else {{ {ds} }}\n')
                        pc += 8; continue
                    ended_uncond = False
                    cf.write(f'{emit_insn(pc, w)}\n'); pc += 4
                cf.write(f'    ps2_fn_{end_pc:08X}();\n}}\n\n' if (not ended_uncond and end_pc in start_set) else '    ;\n}\n\n')

    with open(os.path.join(out_dir, "ghidra_symbols.txt"), "w") as sf:
        for s in starts: sf.write(f"0x{s:08X} {syscalls_found.get(s, 'ctor_init' if s in ctors_list else f'fn_{s:08X}')}\n")

    with open(os.path.join(gen_dir, "ps2_recomp_reg.c"), "w") as rf:
        rf.write('#include <stdio.h>\n#include "ps2_sdk_hle.h"\n#include <string.h>\n#include "ps2_recomp.h"\nvoid ps2_recomp_register_all(void) {\n')
        for s in starts: rf.write(f'    ps2_ee_register(0x{s:08X}u, ps2_fn_{s:08X});\n')
        rf.write('}\nvoid ps2_run_global_ctors(void) {\n')
        for c in ctors_list: rf.write(f'    ps2_fn_{c:08X}();\n')
        rf.write('}\n')
    print(f"[PS2Recomp] Generated {len(starts)} funcs, {len(ctors_list)} .ctors, {len(syscalls_found)} syscalls, {len(sif_bind_fns)+len(sif_call_fns)} SIF RPC handlers")

if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("Usage: python ps2_elf_recomp.py <path_to_ps2_elf_or_iso> <output_project_dir>")
        sys.exit(1)
    build_ps2_elf(sys.argv[1], sys.argv[2])
