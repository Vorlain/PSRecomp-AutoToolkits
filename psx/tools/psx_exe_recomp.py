#!/usr/bin/env python3
import argparse, json, os, struct
from psx_extract import extract_from_disc, parse_psx_exe
from psx_decoder import decode_insn

def recompile_blob(name, base_addr, data, entry_points, out_c, out_h, ovl_tag=""):
    n_words = len(data) // 4
    words = struct.unpack(f"<{n_words}I", data[:n_words * 4])
    end_addr = base_addr + n_words * 4
    funcs = set(entry_points)
    for ufile in ("unmapped_calls.txt", os.path.join(os.path.dirname(out_c), "..", "unmapped_calls.txt")):
        if os.path.exists(ufile):
            for ln in open(ufile):
                ln = ln.strip()
                if ln.startswith("0x"): funcs.add(int(ln, 16))
    for i, w in enumerate(words):
        pc = base_addr + i * 4
        if ((w >> 26) & 0x3F) == 3:
            t = ((pc + 4) & 0xF0000000) | ((w & 0x03FFFFFF) << 2)
            if base_addr <= t < end_addr: funcs.add(t)
        if ((w >> 26) & 0x3F) == 9 and ((w >> 21) & 0x1F) == 29 and ((w >> 16) & 0x1F) == 29 and (w & 0x8000):
            funcs.add(pc)
        if ((w & 0xFC1FFFFF) == 0x00000008 or ((w >> 26) & 0x3F) == 2) and i + 2 < len(words):
            nxt = i + 2
            while nxt < len(words) and words[nxt] == 0: nxt += 1
            if nxt < len(words): funcs.add(base_addr + nxt * 4)
        if w == 0x03E00008 and i + 2 < len(words):
            nxt = i + 2
            while nxt < len(words) and words[nxt] == 0: nxt += 1
            if nxt < len(words): funcs.add(base_addr + nxt * 4)
        if base_addr <= w < end_addr and (w & 3) == 0:
            funcs.add(w)
    lui_vals = {}
    for i, w in enumerate(words):
        op, rs, rt, imm = (w >> 26) & 0x3F, (w >> 21) & 0x1F, (w >> 16) & 0x1F, w & 0xFFFF
        if op == 0x0F: lui_vals[rt] = (imm << 16)
        elif op in (0x08, 0x09) and rs in lui_vals:
            simm = imm - 0x10000 if (imm & 0x8000) else imm
            cand = (lui_vals[rs] + simm) & 0xFFFFFFFF
            if base_addr <= cand < end_addr and (cand & 3) == 0: funcs.add(cand)
        elif op == 0x0D and rs in lui_vals:
            cand = (lui_vals[rs] | imm) & 0xFFFFFFFF
            if base_addr <= cand < end_addr and (cand & 3) == 0: funcs.add(cand)
    sorted_funcs = sorted(f for f in funcs if base_addr <= f < end_addr)
    print(f"[{name}] base=0x{base_addr:08X} size=0x{len(data):X} -> {len(sorted_funcs)} functions")
    with open(out_h, "w", encoding="utf-8") as hf:
        hf.write('#pragma once\n#include "psx_cpu.h"\n')
        for f in sorted_funcs: hf.write(f"void sub_{ovl_tag}{f:08X}(PSXContext *ctx);\n")
        hf.write('#ifdef __cplusplus\nextern "C"\n#endif\n' + f"void psx_register_{name}(PSXContext *ctx, uint32_t load_base);\n")
    with open(out_c, "w", encoding="utf-8") as cf:
        cf.write(f'#include "{os.path.basename(out_h)}"\n\n')
        for idx, fstart in enumerate(sorted_funcs):
            fend = sorted_funcs[idx + 1] if idx + 1 < len(sorted_funcs) else end_addr
            labels = set()
            for pc in range(fstart, fend, 4):
                kind, _, dest = decode_insn(pc, words[(pc - base_addr) // 4])
                if kind in ("branch", "branch_link", "j", "jal", "jalr"): labels.add(pc + 8)
                if kind in ("branch", "branch_link", "j") and isinstance(dest, int) and fstart <= dest < fend: labels.add(dest)
            cf.write(f"void sub_{ovl_tag}{fstart:08X}(PSXContext *ctx) {{\n")
            for pc in range(fstart, fend, 4):
                if pc in labels: cf.write(f"L_{pc:08X}: ;\n")
                kind, cond, dest = decode_insn(pc, words[(pc - base_addr) // 4])
                if kind in ("branch", "branch_link", "j", "jal", "jr", "jalr"):
                    d_stmt = ""
                    if pc + 4 < end_addr:
                        dk, _, _ = decode_insn(pc + 4, words[(pc + 4 - base_addr) // 4])
                        if dk not in ("nop", "branch", "branch_link", "j", "jal", "jr", "jalr"): d_stmt = dk
                    if kind == "branch":
                        cf.write(f"  {{ int take = ({cond}); {d_stmt} if (take) " + (f"goto L_{dest:08X}; else goto L_{pc+8:08X}; }}\n" if isinstance(dest, int) and fstart <= dest < fend else f"{{ psx_call_indirect(ctx, 0x{dest:08X}u); return; }} else goto L_{pc+8:08X}; }}\n"))
                    elif kind == "branch_link":
                        cf.write(f"  {{ int take = ({cond}); {d_stmt} if (take) {{ ctx->r[31] = 0x{pc+8:08X}u; psx_call_indirect(ctx, 0x{dest:08X}u); }} goto L_{pc+8:08X}; }}\n")
                    elif kind == "j":
                        cf.write(f"  {d_stmt} " + (f"goto L_{dest:08X};\n" if isinstance(dest, int) and fstart <= dest < fend else f"psx_call_indirect(ctx, 0x{dest:08X}u); return;\n"))
                    elif kind == "jal":
                        cf.write(f"  {d_stmt} ctx->r[31] = 0x{pc+8:08X}u; psx_call_indirect(ctx, 0x{dest:08X}u); goto L_{pc+8:08X};\n")
                    elif kind == "jr":
                        cf.write(f"  {{ uint32_t tgt = {dest}; {d_stmt} if (tgt == ctx->r[31]) return; psx_call_indirect(ctx, tgt); return; }}\n")
                    elif kind == "jalr":
                        cf.write(f"  {{ uint32_t tgt = {dest}; {d_stmt} " + (f"ctx->r[{cond}] = 0x{pc+8:08X}u; " if cond != 0 else "") + f"psx_call_indirect(ctx, tgt); goto L_{pc+8:08X}; }}\n")
                else:
                    if kind != "nop": cf.write(f"  {kind}\n")
            cf.write(f"L_{fend:08X}: ;\nL_{fend+4:08X}: ;\n" + (f"  sub_{ovl_tag}{fend:08X}(ctx);\n" if idx + 1 < len(sorted_funcs) else "") + "}\n\n")
        cf.write('extern "C" ' + f"void psx_register_{name}(PSXContext *ctx, uint32_t load_base) {{\n")
        cf.write(f"  uint32_t base = load_base ? load_base : 0x{base_addr:08X}u;\n")
        for f in sorted_funcs:
            cf.write(f"  psx_bind_func(ctx, base + 0x{f - base_addr:X}u, sub_{ovl_tag}{f:08X});\n")
        cf.write("}\n")

def lift_exe_to_cpp(info, out_dir, ovl_json_path=None):
    os.makedirs(out_dir, exist_ok=True)
    recompile_blob("lifted_functions", info["t_addr"], info["text"], [info["pc0"]],
                   os.path.join(out_dir, "recomp_funcs.cpp"), os.path.join(out_dir, "recomp_funcs.h"))
    with open(os.path.join(out_dir, "recomp_config.h"), "w", encoding="utf-8") as f:
        f.write(f"#pragma once\n#define PSX_ENTRY_PC 0x{info['pc0']:08X}u\n#define PSX_INIT_GP 0x{info['gp0']:08X}u\n"
                f"#define PSX_INIT_SP 0x{info['sp0']:08X}u\n#define PSX_TEXT_ADDR 0x{info['t_addr']:08X}u\n#define PSX_TEXT_SIZE 0x{info['t_size']:08X}u\n")

    overlays = []
    if ovl_json_path and os.path.exists(ovl_json_path):
        with open(ovl_json_path, "r", encoding="utf-8") as jf:
            overlays = json.load(jf)

    for ovl in overlays:
        with open(ovl["path"], "rb") as of:
            ovl_data = of.read()
        tag = f"ovl_{ovl['name']}_"
        recompile_blob(f"ovl_{ovl['name']}", ovl["base_addr"], ovl_data, [ovl["base_addr"]],
                       os.path.join(out_dir, f"recomp_ovl_{ovl['name']}.cpp"),
                       os.path.join(out_dir, f"recomp_ovl_{ovl['name']}.h"), tag)

    with open(os.path.join(out_dir, "recomp_overlays.cpp"), "w", encoding="utf-8") as df:
        df.write('#include "psx_cpu.h"\n#include <stdio.h>\n')
        for ovl in overlays:
            df.write(f'#include "recomp_ovl_{ovl["name"]}.h"\n')
        df.write("\nvoid psx_on_cdrom_dma3(PSXContext* ctx, uint32_t start_lba, uint32_t dst_addr, uint32_t byte_len) {\n")
        df.write("    (void)byte_len;\n")
        for ovl in overlays:
            df.write(f"    if (start_lba == {ovl['lba']}u) {{ printf(\"[PSX_OVL] Activated {ovl['name']} at 0x%08X (LBA=%u)\\n\", dst_addr, start_lba); psx_register_ovl_{ovl['name']}(ctx, dst_addr); return; }}\n")
        df.write("}\n")

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("input")
    ap.add_argument("-o", "--out", required=True)
    args = ap.parse_args()
    gd = os.path.join(args.out, "GameData")
    exe = extract_from_disc(args.input, gd) if args.input.lower().endswith((".bin",".iso",".img")) else args.input
    lift_exe_to_cpp(parse_psx_exe(exe), os.path.join(args.out, "src"), os.path.join(gd, "overlays.json"))




