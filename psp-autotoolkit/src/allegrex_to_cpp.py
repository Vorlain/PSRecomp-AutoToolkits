import os, sys, json, struct

DB_PATH = os.path.join(os.path.dirname(__file__), '..', 'data', 'nid_db.json')

def sext16(v):
    return (v ^ 0x8000) - 0x8000

def read_cstr(buf, off):
    if off is None or off < 0 or off >= len(buf):
        return None
    end = buf.find(b'\x00', off)
    if end == -1 or end - off > 128:
        return None
    s = buf[off:end]
    return s.decode('ascii') if s and all(32 <= b < 127 for b in s) else None

class PspElfRecompiler:
    def __init__(self, elf_path):
        self.elf_path = elf_path
        self.data = open(elf_path, 'rb').read()
        if self.data[:4] != b'\x7fELF':
            raise ValueError('Input is not a decrypted ELF (magic != 0x7F ELF).')
        with open(DB_PATH, 'r', encoding='utf-8') as f:
            self.db = json.load(f)

        self.entry = struct.unpack_from('<I', self.data, 0x18)[0]
        self.segments = []
        self.sections = {}
        self.imports = {}
        self.gp = 0
        self.module_name = os.path.basename(elf_path)
        self._parse_elf()

    def _v2o(self, vaddr):
        for sv, fsz, msz, soff in self.segments:
            if sv <= vaddr < sv + fsz:
                return soff + (vaddr - sv)
        return None

    def _read_u32(self, vaddr):
        off = self._v2o(vaddr)
        return struct.unpack_from('<I', self.data, off)[0] if (off is not None and off + 4 <= len(self.data)) else 0

    def _parse_elf(self):
        e_phoff = struct.unpack_from('<I', self.data, 0x1C)[0]
        e_shoff = struct.unpack_from('<I', self.data, 0x20)[0]
        e_phentsize, e_phnum, e_shentsize, e_shnum, e_shstrndx = struct.unpack_from('<HHHHH', self.data, 0x2A)

        p_paddr0 = 0
        for i in range(e_phnum):
            off = e_phoff + i * e_phentsize
            p_type, p_offset, p_vaddr, p_paddr, p_filesz, p_memsz, p_flags, p_align = struct.unpack_from('<8I', self.data, off)
            if p_type == 1:
                self.segments.append((p_vaddr, p_filesz, p_memsz, p_offset))
                if i == 0:
                    p_paddr0 = p_paddr

        if e_shoff and e_shnum and e_shstrndx < e_shnum:
            shstr_off = struct.unpack_from('<I', self.data, e_shoff + e_shstrndx * e_shentsize + 0x10)[0]
            for i in range(e_shnum):
                soff = e_shoff + i * e_shentsize
                sh_name, sh_type, sh_flags, sh_addr, sh_offset, sh_size = struct.unpack_from('<6I', self.data, soff)
                name = read_cstr(self.data, shstr_off + sh_name)
                if name:
                    self.sections[name] = (sh_addr, sh_offset, sh_size)

        modinfo_off = None
        if '.rodata.sceModuleInfo' in self.sections:
            modinfo_off = self.sections['.rodata.sceModuleInfo'][1]
        elif p_paddr0 and (p_paddr0 & 0x7FFFFFFF) + 0x34 <= len(self.data):
            modinfo_off = p_paddr0 & 0x7FFFFFFF

        if modinfo_off is not None:
            self.module_name = read_cstr(self.data, modinfo_off + 4) or self.module_name
            self.gp, ent_top, ent_end, stub_top, stub_end = struct.unpack_from('<5I', self.data, modinfo_off + 0x20)
            if '.lib.stub' in self.sections:
                _, s_top, s_sz = self.sections['.lib.stub']
                s_end = s_top + s_sz
            else:
                s_top, s_end = self._v2o(stub_top), self._v2o(stub_end)

            cur = s_top
            while cur is not None and s_end is not None and cur + 20 <= s_end:
                lib_vaddr, ver, attr, entry_len, var_cnt, func_cnt, nid_vaddr, stub_vaddr = struct.unpack_from('<IHBBHHII', self.data, cur)
                if entry_len == 0:
                    break
                lib_name = read_cstr(self.data, self._v2o(lib_vaddr)) or 'unknown'
                nid_off = self._v2o(nid_vaddr)
                if nid_off is not None and nid_off + func_cnt * 4 <= len(self.data):
                    lib_nids = self.db.get('libraries', {}).get(lib_name, {})
                    all_nids = self.db.get('nids', {})
                    for idx in range(func_cnt):
                        nid_val = struct.unpack_from('<I', self.data, nid_off + idx * 4)[0]
                        nid_hex = f'0x{nid_val:08X}'
                        fn_name = lib_nids.get(nid_hex) or all_nids.get(nid_hex, {}).get('name') or f'UNK_{lib_name}_{nid_val:08X}'
                        self.imports[stub_vaddr + idx * 8] = (lib_name, nid_hex, fn_name)
                cur += entry_len * 4

    def _code_ranges(self):
        ranges = [(a, a + sz) for s, (a, o, sz) in self.sections.items() if s in ('.text', '.init', '.fini') and sz > 0]
        return sorted(ranges) if ranges else sorted([(sv, sv + fsz) for sv, fsz, _, _ in self.segments if fsz > 0])

    def discover_functions(self):
        funcs = {self.entry}
        stubs = set(self.imports.keys())
        for start, end in self._code_ranges():
            for pc in range(start, end, 4):
                if pc in stubs or (pc - 4) in stubs: continue
                word = self._read_u32(pc)
                op = (word >> 26) & 0x3F
                if op == 0x03:
                    target = ((pc + 4) & 0xF0000000) | ((word & 0x03FFFFFF) << 2)
                    if target not in stubs: funcs.add(target)
                elif op == 0x09 and ((word >> 21) & 0x1F) == 29 and ((word >> 16) & 0x1F) == 29 and sext16(word & 0xFFFF) < 0:
                    funcs.add(pc)
        return sorted(funcs)

    def lift_insn(self, pc, word):
        op, rs, rt, rd, sa, fn = (word >> 26) & 0x3F, (word >> 21) & 0x1F, (word >> 16) & 0x1F, (word >> 11) & 0x1F, (word >> 6) & 0x1F, word & 0x3F
        imm, simm = word & 0xFFFF, sext16(word & 0xFFFF)
        if word == 0: return '/* nop */'  # not //: a branch writes its delay slot and the jump on one line
        if op == 0x00:
            tbl = {
                0x00: f'cpu.set({rd}, cpu.r[{rt}] << {sa});',
                0x02: f'cpu.set({rd}, cpu.r[{rt}] >> {sa});',
                0x03: f'cpu.set({rd}, (uint32_t)((int32_t)cpu.r[{rt}] >> {sa}));',
                0x0A: f'if (cpu.r[{rt}] == 0) cpu.set({rd}, cpu.r[{rs}]);',
                0x0B: f'if (cpu.r[{rt}] != 0) cpu.set({rd}, cpu.r[{rs}]);',
                0x0C: f'cpu.syscall({(word >> 6) & 0xFFFFF}u);',
                0x10: f'cpu.set({rd}, cpu.hi);', 0x11: f'cpu.hi = cpu.r[{rs}];',
                0x12: f'cpu.set({rd}, cpu.lo);', 0x13: f'cpu.lo = cpu.r[{rs}];',
                0x20: f'cpu.set({rd}, cpu.r[{rs}] + cpu.r[{rt}]);', 0x21: f'cpu.set({rd}, cpu.r[{rs}] + cpu.r[{rt}]);',
                0x22: f'cpu.set({rd}, cpu.r[{rs}] - cpu.r[{rt}]);', 0x23: f'cpu.set({rd}, cpu.r[{rs}] - cpu.r[{rt}]);',
                0x24: f'cpu.set({rd}, cpu.r[{rs}] & cpu.r[{rt}]);', 0x25: f'cpu.set({rd}, cpu.r[{rs}] | cpu.r[{rt}]);',
                0x26: f'cpu.set({rd}, cpu.r[{rs}] ^ cpu.r[{rt}]);', 0x27: f'cpu.set({rd}, ~(cpu.r[{rs}] | cpu.r[{rt}]));',
                0x2A: f'cpu.set({rd}, ((int32_t)cpu.r[{rs}] < (int32_t)cpu.r[{rt}]) ? 1u : 0u);',
                0x2B: f'cpu.set({rd}, (cpu.r[{rs}] < cpu.r[{rt}]) ? 1u : 0u);',
            }
            if fn in tbl: return tbl[fn]
        if op == 0x1F and fn == 0x00: return f'cpu.set({rt}, (cpu.r[{rs}] >> {sa}) & 0x{(1 << (rd + 1)) - 1:X}u);'
        if op == 0x1F and fn == 0x20 and sa == 0x10: return f'cpu.set({rd}, (uint32_t)(int32_t)(int8_t)cpu.r[{rt}]);'
        if op == 0x1F and fn == 0x20 and sa == 0x18: return f'cpu.set({rd}, (uint32_t)(int32_t)(int16_t)cpu.r[{rt}]);'
        imm_tbl = {
            0x08: f'cpu.set({rt}, cpu.r[{rs}] + (uint32_t)({simm}));', 0x09: f'cpu.set({rt}, cpu.r[{rs}] + (uint32_t)({simm}));',
            0x0C: f'cpu.set({rt}, cpu.r[{rs}] & 0x{imm:04X}u);', 0x0D: f'cpu.set({rt}, cpu.r[{rs}] | 0x{imm:04X}u);',
            0x0E: f'cpu.set({rt}, cpu.r[{rs}] ^ 0x{imm:04X}u);', 0x0F: f'cpu.set({rt}, 0x{imm:04X}0000u);',
            0x20: f'cpu.set({rt}, (uint32_t)(int32_t)(int8_t)cpu.read8(cpu.r[{rs}] + ({simm})));',
            0x21: f'cpu.set({rt}, (uint32_t)(int32_t)(int16_t)cpu.read16(cpu.r[{rs}] + ({simm})));',
            0x23: f'cpu.set({rt}, cpu.read32(cpu.r[{rs}] + ({simm})));',
            0x24: f'cpu.set({rt}, cpu.read8(cpu.r[{rs}] + ({simm})));', 0x25: f'cpu.set({rt}, cpu.read16(cpu.r[{rs}] + ({simm})));',
            0x28: f'cpu.write8(cpu.r[{rs}] + ({simm}), (uint8_t)cpu.r[{rt}]);',
            0x29: f'cpu.write16(cpu.r[{rs}] + ({simm}), (uint16_t)cpu.r[{rt}]);',
            0x2B: f'cpu.write32(cpu.r[{rs}] + ({simm}), cpu.r[{rt}]);',
        }
        return imm_tbl.get(op, f'/* op=0x{op:02X} word=0x{word:08X} @ 0x{pc:08X} */')

    def generate(self, out_dir):
        os.makedirs(out_dir, exist_ok=True)
        funcs = self.discover_functions()
        func_set, ranges, mem_meta = set(funcs), self._code_ranges(), []
        for idx, (sv, fsz, msz, soff) in enumerate(self.segments):
            open(os.path.join(out_dir, f'seg_{idx}.bin'), 'wb').write(self.data[soff:soff + fsz])
            mem_meta.append((f'seg_{idx}.bin', sv, fsz, msz))

        with open(os.path.join(out_dir, 'recompiled_game.h'), 'w', encoding='utf-8') as h:
            h.write(f'#pragma once\n#include "psp_runtime.h"\nconstexpr uint32_t PSP_GAME_ENTRY = 0x{self.entry:08X}u;\nconstexpr uint32_t PSP_GAME_GP = 0x{self.gp:08X}u;\nvoid psp_register_game_symbols(PspRuntime& rt);\n')
            for fa in funcs: h.write(f'void sub_{fa:08X}(PspCpu& cpu);\n')

        with open(os.path.join(out_dir, 'recompiled_game.cpp'), 'w', encoding='utf-8') as c:
            c.write('#include "recompiled_game.h"\nvoid psp_register_game_symbols(PspRuntime& rt) {\n')
            for fn, sv, fsz, msz in mem_meta: c.write(f'    rt.load_segment("{fn}", 0x{sv:08X}u, 0x{fsz:X}u, 0x{msz:X}u);\n')
            for spc, (lib, nid, name) in sorted(self.imports.items()): c.write(f'    rt.register_import(0x{spc:08X}u, "{lib}", "{nid}", "{name}");\n')
            for fa in funcs: c.write(f'    rt.register_func(0x{fa:08X}u, &sub_{fa:08X});\n')
            c.write('}\n')
            for idx, fa in enumerate(funcs):
                end_pc = funcs[idx + 1] if idx + 1 < len(funcs) else (fa + 0x4000)
                for rs_a, re_a in ranges:
                    if rs_a <= fa < re_a: end_pc = min(end_pc, re_a); break
                c.write(f'void sub_{fa:08X}(PspCpu& cpu) {{\n')
                pc = fa
                while pc < end_pc and pc not in self.imports:
                    w = self._read_u32(pc)
                    op, rs, rt, fn, simm = (w >> 26) & 0x3F, (w >> 21) & 0x1F, (w >> 16) & 0x1F, w & 0x3F, sext16(w & 0xFFFF)
                    c.write(f'L_{pc:08X}:\n')
                    if op == 0x02:
                        tgt = ((pc + 4) & 0xF0000000) | ((w & 0x03FFFFFF) << 2)
                        c.write(f'    {self.lift_insn(pc + 4, self._read_u32(pc + 4))}\n    ' + (f'goto L_{tgt:08X};\n' if fa <= tgt < end_pc else f'cpu.jump(0x{tgt:08X}u); return;\n'))
                        pc += 8; continue
                    if op == 0x03:
                        tgt = ((pc + 4) & 0xF0000000) | ((w & 0x03FFFFFF) << 2)
                        call_s = f'cpu.call_import(0x{tgt:08X}u);' if tgt in self.imports else (f'sub_{tgt:08X}(cpu);' if tgt in func_set else f'cpu.call(0x{tgt:08X}u);')
                        c.write(f'    {self.lift_insn(pc + 4, self._read_u32(pc + 4))}\n    cpu.r[31] = 0x{pc + 8:08X}u;\n    {call_s}\n')
                        pc += 8; continue
                    if op == 0x00 and fn == 0x08:
                        c.write(f'    {self.lift_insn(pc + 4, self._read_u32(pc + 4))}\n    ' + ('return;\n' if rs == 31 else f'cpu.jump(cpu.r[{rs}]); return;\n'))
                        pc += 8; break
                    if op in (0x04, 0x05, 0x06, 0x07, 0x01):
                        tgt = (pc + 4 + (simm << 2)) & 0xFFFFFFFF
                        cond = {0x04: f'(cpu.r[{rs}] == cpu.r[{rt}])', 0x05: f'(cpu.r[{rs}] != cpu.r[{rt}])', 0x06: f'((int32_t)cpu.r[{rs}] <= 0)', 0x07: f'((int32_t)cpu.r[{rs}] > 0)'}.get(op, f'((int32_t)cpu.r[{rs}] {"<" if rt == 0 else ">="} 0)')
                        c.write(f'    {{ bool take = {cond}; {self.lift_insn(pc + 4, self._read_u32(pc + 4))} if (take) goto L_{tgt:08X}; }}\n')
                        pc += 8; continue
                    c.write(f'    {self.lift_insn(pc, w)}\n'); pc += 4
                c.write('}\n')
        return len(funcs), len(self.imports)

if __name__ == '__main__':
    rec = PspElfRecompiler(sys.argv[1])
    nf, ni = rec.generate(sys.argv[2])
    print(f'[PSPRecomp] Lifted {nf} functions and {ni} Sony OS imports -> {sys.argv[2]}')

    def _code_ranges(self):
        r = [(a, a + sz) for s, (a, o, sz) in self.sections.items() if s in ('.text', '.init', '.fini') and sz > 0]
        return sorted(r) if r else sorted([(sv, sv + fsz) for sv, fsz, _, _ in self.segments if fsz > 0])

    def discover_functions(self):
        funcs, stubs = {self.entry}, set(self.imports.keys())
        for start, end in self._code_ranges():
            for pc in range(start, end, 4):
                if pc in stubs or (pc - 4) in stubs: continue
                w = self._read_u32(pc)
                op = (w >> 26) & 0x3F
                if op == 0x03:
                    t = ((pc + 4) & 0xF0000000) | ((w & 0x03FFFFFF) << 2)
                    if t not in stubs: funcs.add(t)
                elif op == 0x09 and ((w >> 21) & 0x1F) == 29 and ((w >> 16) & 0x1F) == 29 and sext16(w & 0xFFFF) < 0:
                    funcs.add(pc)
        return sorted(funcs)

    def lift_insn(self, pc, w):
        op, rs, rt, rd, sa, fn = (w >> 26) & 0x3F, (w >> 21) & 0x1F, (w >> 16) & 0x1F, (w >> 11) & 0x1F, (w >> 6) & 0x1F, w & 0x3F
        imm, simm = w & 0xFFFF, sext16(w & 0xFFFF)
        if w == 0: return '/* nop */'  # not //: a branch writes its delay slot and the jump on one line
        if op == 0x00:
            t = {
                0x00: f'cpu.set({rd}, cpu.r[{rt}] << {sa});', 0x02: f'cpu.set({rd}, cpu.r[{rt}] >> {sa});',
                0x03: f'cpu.set({rd}, (uint32_t)((int32_t)cpu.r[{rt}] >> {sa}));',
                0x04: f'cpu.set({rd}, cpu.r[{rt}] << (cpu.r[{rs}] & 0x1F));',
                0x06: f'cpu.set({rd}, cpu.r[{rt}] >> (cpu.r[{rs}] & 0x1F));',
                0x07: f'cpu.set({rd}, (uint32_t)((int32_t)cpu.r[{rt}] >> (cpu.r[{rs}] & 0x1F)));',
                0x0A: f'if (cpu.r[{rt}] == 0) cpu.set({rd}, cpu.r[{rs}]);',
                0x0B: f'if (cpu.r[{rt}] != 0) cpu.set({rd}, cpu.r[{rs}]);',
                0x0C: f'cpu.syscall({(w >> 6) & 0xFFFFF}u);',
                0x10: f'cpu.set({rd}, cpu.hi);', 0x11: f'cpu.hi = cpu.r[{rs}];',
                0x12: f'cpu.set({rd}, cpu.lo);', 0x13: f'cpu.lo = cpu.r[{rs}];',
                0x18: f'{{ int64_t p = (int64_t)(int32_t)cpu.r[{rs}] * (int32_t)cpu.r[{rt}]; cpu.lo = (uint32_t)p; cpu.hi = (uint32_t)(p >> 32); }}',
                0x19: f'{{ uint64_t p = (uint64_t)cpu.r[{rs}] * cpu.r[{rt}]; cpu.lo = (uint32_t)p; cpu.hi = (uint32_t)(p >> 32); }}',
                0x1A: f'if (cpu.r[{rt}] != 0) {{ cpu.lo = (uint32_t)((int32_t)cpu.r[{rs}] / (int32_t)cpu.r[{rt}]); cpu.hi = (uint32_t)((int32_t)cpu.r[{rs}] % (int32_t)cpu.r[{rt}]); }}',
                0x1B: f'if (cpu.r[{rt}] != 0) {{ cpu.lo = cpu.r[{rs}] / cpu.r[{rt}]; cpu.hi = cpu.r[{rs}] % cpu.r[{rt}]; }}',
                0x20: f'cpu.set({rd}, cpu.r[{rs}] + cpu.r[{rt}]);', 0x21: f'cpu.set({rd}, cpu.r[{rs}] + cpu.r[{rt}]);',
                0x22: f'cpu.set({rd}, cpu.r[{rs}] - cpu.r[{rt}]);', 0x23: f'cpu.set({rd}, cpu.r[{rs}] - cpu.r[{rt}]);',
                0x24: f'cpu.set({rd}, cpu.r[{rs}] & cpu.r[{rt}]);', 0x25: f'cpu.set({rd}, cpu.r[{rs}] | cpu.r[{rt}]);',
                0x26: f'cpu.set({rd}, cpu.r[{rs}] ^ cpu.r[{rt}]);', 0x27: f'cpu.set({rd}, ~(cpu.r[{rs}] | cpu.r[{rt}]));',
                0x2A: f'cpu.set({rd}, ((int32_t)cpu.r[{rs}] < (int32_t)cpu.r[{rt}]) ? 1u : 0u);',
                0x2B: f'cpu.set({rd}, (cpu.r[{rs}] < cpu.r[{rt}]) ? 1u : 0u);',
                0x2C: f'cpu.set({rd}, ((int32_t)cpu.r[{rs}] > (int32_t)cpu.r[{rt}]) ? cpu.r[{rs}] : cpu.r[{rt}]);',
                0x2D: f'cpu.set({rd}, ((int32_t)cpu.r[{rs}] < (int32_t)cpu.r[{rt}]) ? cpu.r[{rs}] : cpu.r[{rt}]);',
            }
            if fn in t: return t[fn]
        if op == 0x1F:
            if fn == 0x00: return f'cpu.set({rt}, (cpu.r[{rs}] >> {sa}) & 0x{(1 << (rd + 1)) - 1:X}u);'
            if fn == 0x04:
                m = ((1 << ((rd - sa) + 1)) - 1) << sa
                return f'cpu.set({rt}, (cpu.r[{rt}] & ~0x{m:08X}u) | ((cpu.r[{rs}] << {sa}) & 0x{m:08X}u));'
            if fn == 0x20 and sa == 0x10: return f'cpu.set({rd}, (uint32_t)(int32_t)(int8_t)cpu.r[{rt}]);'
            if fn == 0x20 and sa == 0x18: return f'cpu.set({rd}, (uint32_t)(int32_t)(int16_t)cpu.r[{rt}]);'
            if fn == 0x20 and sa == 0x02: return f'cpu.set({rd}, ((cpu.r[{rt}] & 0x00FF00FFu) << 8) | ((cpu.r[{rt}] >> 8) & 0x00FF00FFu));'
            if fn == 0x20 and sa == 0x03: return f'cpu.set({rd}, __builtin_bswap32(cpu.r[{rt}]));'
        if op == 0x11:  # COP1 FPU
            if rs == 0x00: return f'cpu.set({rt}, std::bit_cast<uint32_t>(cpu.f[{rd}]));'
            if rs == 0x02: return f'cpu.set({rt}, cpu.fcr31);'
            if rs == 0x04: return f'cpu.f[{rd}] = std::bit_cast<float>(cpu.r[{rt}]);'
            if rs == 0x06: return f'cpu.fcr31 = cpu.r[{rt}];'
            if rs == 0x10:
                ft = {
                    0x00: f'cpu.f[{sa}] = cpu.f[{rd}] + cpu.f[{rt}];', 0x01: f'cpu.f[{sa}] = cpu.f[{rd}] - cpu.f[{rt}];',
                    0x02: f'cpu.f[{sa}] = cpu.f[{rd}] * cpu.f[{rt}];', 0x03: f'cpu.f[{sa}] = cpu.f[{rd}] / cpu.f[{rt}];',
                    0x04: f'cpu.f[{sa}] = std::sqrt(cpu.f[{rd}]);', 0x05: f'cpu.f[{sa}] = std::fabs(cpu.f[{rd}]);',
                    0x06: f'cpu.f[{sa}] = cpu.f[{rd}];', 0x07: f'cpu.f[{sa}] = -cpu.f[{rd}];',
                    0x24: f'cpu.f[{sa}] = std::bit_cast<float>((int32_t)cpu.f[{rd}]);',
                    0x32: f'cpu.fcond = (cpu.f[{rd}] == cpu.f[{rt}]);', 0x3C: f'cpu.fcond = (cpu.f[{rd}] < cpu.f[{rt}]);',
                    0x3E: f'cpu.fcond = (cpu.f[{rd}] <= cpu.f[{rt}]);',
                }
                if fn in ft: return ft[fn]
            if rs == 0x14 and fn == 0x20: return f'cpu.f[{sa}] = (float)std::bit_cast<int32_t>(cpu.f[{rd}]);'
        if op == 0x12:  # COP2 VFPU mfv / mtv
            vreg = w & 0x7F
            if rs == 0x03: return f'cpu.set({rt}, std::bit_cast<uint32_t>(cpu.v[{vreg}]));'
            if rs == 0x07: return f'cpu.v[{vreg}] = std::bit_cast<float>(cpu.r[{rt}]);'
            return f'cpu.vfpu_exec(0x{w:08X}u);'
        if op in (0x32, 0x3A):  # VFPU lv.s / sv.s
            vreg = ((w & 3) << 5) | rt
            off = sext16(w & 0xFFFC)
            return f'cpu.v[{vreg}] = std::bit_cast<float>(cpu.read32(cpu.r[{rs}] + ({off})));' if op == 0x32 else f'cpu.write32(cpu.r[{rs}] + ({off}), std::bit_cast<uint32_t>(cpu.v[{vreg}]));'
        if op in (0x36, 0x3E):  # VFPU lv.q / sv.q
            vt = ((w & 3) << 5) | rt
            off = sext16(w & 0xFFFC)
            return f'cpu.vfpu_load_q({vt}, cpu.r[{rs}] + ({off}));' if op == 0x36 else f'cpu.vfpu_store_q({vt}, cpu.r[{rs}] + ({off}));'
        if op in (0x18, 0x19, 0x1A, 0x1B, 0x3C): return f'cpu.vfpu_exec(0x{w:08X}u);'
        imm_t = {
            0x08: f'cpu.set({rt}, cpu.r[{rs}] + (uint32_t)({simm}));', 0x09: f'cpu.set({rt}, cpu.r[{rs}] + (uint32_t)({simm}));',
            0x0A: f'cpu.set({rt}, ((int32_t)cpu.r[{rs}] < {simm}) ? 1u : 0u);',
            0x0B: f'cpu.set({rt}, (cpu.r[{rs}] < (uint32_t)({simm})) ? 1u : 0u);',
            0x0C: f'cpu.set({rt}, cpu.r[{rs}] & 0x{imm:04X}u);', 0x0D: f'cpu.set({rt}, cpu.r[{rs}] | 0x{imm:04X}u);',
            0x0E: f'cpu.set({rt}, cpu.r[{rs}] ^ 0x{imm:04X}u);', 0x0F: f'cpu.set({rt}, 0x{imm:04X}0000u);',
            0x20: f'cpu.set({rt}, (uint32_t)(int32_t)(int8_t)cpu.read8(cpu.r[{rs}] + ({simm})));',
            0x21: f'cpu.set({rt}, (uint32_t)(int32_t)(int16_t)cpu.read16(cpu.r[{rs}] + ({simm})));',
            0x23: f'cpu.set({rt}, cpu.read32(cpu.r[{rs}] + ({simm})));',
            0x24: f'cpu.set({rt}, cpu.read8(cpu.r[{rs}] + ({simm})));', 0x25: f'cpu.set({rt}, cpu.read16(cpu.r[{rs}] + ({simm})));',
            0x28: f'cpu.write8(cpu.r[{rs}] + ({simm}), (uint8_t)cpu.r[{rt}]);',
            0x29: f'cpu.write16(cpu.r[{rs}] + ({simm}), (uint16_t)cpu.r[{rt}]);',
            0x2B: f'cpu.write32(cpu.r[{rs}] + ({simm}), cpu.r[{rt}]);',
            0x31: f'cpu.f[{rt}] = std::bit_cast<float>(cpu.read32(cpu.r[{rs}] + ({simm})));',
            0x39: f'cpu.write32(cpu.r[{rs}] + ({simm}), std::bit_cast<uint32_t>(cpu.f[{rt}]));',
        }
        return imm_t.get(op, f'/* op=0x{op:02X} word=0x{w:08X} @ 0x{pc:08X} */')

    def generate(self, out_dir):
        os.makedirs(out_dir, exist_ok=True)
        funcs = self.discover_functions()
        func_set, ranges, mem_meta = set(funcs), self._code_ranges(), []
        for idx, (sv, fsz, msz, soff) in enumerate(self.segments):
            open(os.path.join(out_dir, f'seg_{idx}.bin'), 'wb').write(self.data[soff:soff + fsz])
            mem_meta.append((f'seg_{idx}.bin', sv, fsz, msz))

        with open(os.path.join(out_dir, 'recompiled_game.h'), 'w', encoding='utf-8') as h:
            h.write(f'#pragma once\n#include "psp_runtime.h"\nconstexpr uint32_t PSP_GAME_ENTRY = 0x{self.entry:08X}u;\nconstexpr uint32_t PSP_GAME_GP = 0x{self.gp:08X}u;\nvoid psp_register_game_symbols(PspRuntime& rt);\n')
            for fa in funcs: h.write(f'void sub_{fa:08X}(PspCpu& cpu);\n')

        with open(os.path.join(out_dir, 'recompiled_game.cpp'), 'w', encoding='utf-8') as c:
            c.write('#include "recompiled_game.h"\n#include <bit>\n#include <cmath>\nvoid psp_register_game_symbols(PspRuntime& rt) {\n')
            for fn, sv, fsz, msz in mem_meta: c.write(f'    rt.load_segment("{fn}", 0x{sv:08X}u, 0x{fsz:X}u, 0x{msz:X}u);\n')
            for spc, (lib, nid, name) in sorted(self.imports.items()): c.write(f'    rt.register_import(0x{spc:08X}u, "{lib}", "{nid}", "{name}");\n')
            for fa in funcs: c.write(f'    rt.register_func(0x{fa:08X}u, &sub_{fa:08X});\n')
            c.write('}\n')
            for idx, fa in enumerate(funcs):
                end_pc = funcs[idx + 1] if idx + 1 < len(funcs) else (fa + 0x4000)
                for rs_a, re_a in ranges:
                    if rs_a <= fa < re_a: end_pc = min(end_pc, re_a); break
                c.write(f'void sub_{fa:08X}(PspCpu& cpu) {{\n')
                pc = fa
                while pc < end_pc and pc not in self.imports:
                    w = self._read_u32(pc)
                    op, rs, rt, rd, fn, simm = (w >> 26) & 0x3F, (w >> 21) & 0x1F, (w >> 16) & 0x1F, (w >> 11) & 0x1F, w & 0x3F, sext16(w & 0xFFFF)
                    c.write(f'L_{pc:08X}:\n')
                    if op == 0x02:
                        tgt = ((pc + 4) & 0xF0000000) | ((w & 0x03FFFFFF) << 2)
                        c.write(f'    {self.lift_insn(pc + 4, self._read_u32(pc + 4))}\n    ' + (f'goto L_{tgt:08X};\n' if fa <= tgt < end_pc else f'cpu.jump(0x{tgt:08X}u); return;\n'))
                        pc += 8; continue
                    if op == 0x03:
                        tgt = ((pc + 4) & 0xF0000000) | ((w & 0x03FFFFFF) << 2)
                        call_s = f'cpu.call_import(0x{tgt:08X}u);' if tgt in self.imports else (f'sub_{tgt:08X}(cpu);' if tgt in func_set else f'cpu.call(0x{tgt:08X}u);')
                        c.write(f'    {self.lift_insn(pc + 4, self._read_u32(pc + 4))}\n    cpu.r[31] = 0x{pc + 8:08X}u;\n    {call_s}\n')
                        pc += 8; continue
                    if op == 0x00 and fn == 0x08:
                        c.write(f'    {self.lift_insn(pc + 4, self._read_u32(pc + 4))}\n    ' + ('return;\n' if rs == 31 else f'cpu.jump(cpu.r[{rs}]); return;\n'))
                        pc += 8; break
                    if op == 0x00 and fn == 0x09:
                        c.write(f'    {{ uint32_t tgt = cpu.r[{rs}]; {self.lift_insn(pc + 4, self._read_u32(pc + 4))} cpu.set({rd}, 0x{pc + 8:08X}u); cpu.call(tgt); }}\n')
                        pc += 8; continue
                    if op in (0x04, 0x05, 0x06, 0x07, 0x01) or (op == 0x11 and rs == 0x08):
                        tgt = (pc + 4 + (simm << 2)) & 0xFFFFFFFF
                        if op == 0x11: cond = '(!cpu.fcond)' if (rt & 1) == 0 else '(cpu.fcond)'
                        else: cond = {0x04: f'(cpu.r[{rs}] == cpu.r[{rt}])', 0x05: f'(cpu.r[{rs}] != cpu.r[{rt}])', 0x06: f'((int32_t)cpu.r[{rs}] <= 0)', 0x07: f'((int32_t)cpu.r[{rs}] > 0)'}.get(op, f'((int32_t)cpu.r[{rs}] {"<" if rt == 0 else ">="} 0)')
                        c.write(f'    {{ bool take = {cond}; {self.lift_insn(pc + 4, self._read_u32(pc + 4))} if (take) goto L_{tgt:08X}; }}\n')
                        pc += 8; continue
                    c.write(f'    {self.lift_insn(pc, w)}\n'); pc += 4
                c.write('}\n')
        return len(funcs), len(self.imports)

if __name__ == '__main__':
    rec = PspElfRecompiler(sys.argv[1])
    nf, ni = rec.generate(sys.argv[2])
    print(f'[PSPRecomp] Lifted {nf} functions and {ni} Sony OS imports -> {sys.argv[2]}')
