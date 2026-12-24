import os, sys, json, struct
from bisect import bisect_right, insort
from collections import Counter, defaultdict

DB_PATH = os.path.join(os.path.dirname(__file__), '..', 'data', 'nid_db.json')

def sext16(v):
    return (v ^ 0x8000) - 0x8000

def lowers_sp(w):   # addiu sp, sp, -N
    return w >> 16 == 0x27BD and w & 0x8000 != 0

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
        self.code = []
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
                if sh_flags & 4 and sh_size: self.code.append((sh_addr, sh_addr + sh_size))   # SHF_EXECINSTR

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
        return sorted(self.code or [(sv, sv + fsz) for sv, fsz, _, _ in self.segments if fsz > 0])

    def discover_functions(self):
        """{start: (statements, run_on)}. Functions start at the entry and at jal targets, then, in code that is in none
        of those, at the targets of other jumps and branches and at each addiu sp, sp, -N."""
        starts, lowers, ranges = {self.entry}, [], self._code_ranges()
        in_code = lambda pc: pc not in self.imports and any(a <= pc < b for a, b in ranges)
        for start, end in ranges:
            for pc in range(start, end, 4):
                if pc in self.imports or pc - 4 in self.imports: continue
                w = self._read_u32(pc)
                if w >> 26 == 0x03:
                    target = self._call_target(pc, w)
                    if target != pc + 8 and in_code(target): starts.add(target)
                elif lowers_sp(w): lowers.append(pc)
        bounds, funcs, inside = sorted(starts | {end for _, end in ranges}), {}, set()
        for todo in (sorted(starts), lowers):
            for fa in todo:   # grows as it goes
                if fa in funcs or (fa in inside and fa not in starts): continue
                i = bisect_right(bounds, fa)
                pcs, end, run_on = self._statements(fa, bounds[i] if i < len(bounds) else fa + 4)
                funcs[fa] = pcs, run_on
                if fa not in starts: insort(bounds, fa)   # keeps data read as code from piling up
                inside.update(range(fa, end, 4))
                targets = (find(pc, self._read_u32(pc)) for pc in pcs for find in (self._branch_target, self._call_target))
                todo.extend(t for t in targets if t is not None and t not in inside and in_code(t))
        return dict(sorted(funcs.items()))

    def lift_insn(self, pc, w):
        op, rs, rt, rd, sa, fn = (w >> 26) & 0x3F, (w >> 21) & 0x1F, (w >> 16) & 0x1F, (w >> 11) & 0x1F, (w >> 6) & 0x1F, w & 0x3F
        imm, simm = w & 0xFFFF, sext16(w & 0xFFFF)
        if w == 0: return '/* nop */'  # not //: a branch writes its delay slot and the jump on one line
        if op == 0x00:
            if fn == 0x02 and rs == 1: return f'cpu.set({rd}, std::rotr(cpu.r[{rt}], {sa}));'
            if fn == 0x06 and sa == 1: return f'cpu.set({rd}, std::rotr(cpu.r[{rt}], (int)(cpu.r[{rs}] & 0x1F)));'
            t = {
                0x00: f'cpu.set({rd}, cpu.r[{rt}] << {sa});', 0x02: f'cpu.set({rd}, cpu.r[{rt}] >> {sa});',
                0x03: f'cpu.set({rd}, (uint32_t)((int32_t)cpu.r[{rt}] >> {sa}));',
                0x04: f'cpu.set({rd}, cpu.r[{rt}] << (cpu.r[{rs}] & 0x1F));',
                0x06: f'cpu.set({rd}, cpu.r[{rt}] >> (cpu.r[{rs}] & 0x1F));',
                0x07: f'cpu.set({rd}, (uint32_t)((int32_t)cpu.r[{rt}] >> (cpu.r[{rs}] & 0x1F)));',
                0x0A: f'if (cpu.r[{rt}] == 0) cpu.set({rd}, cpu.r[{rs}]);',
                0x0B: f'if (cpu.r[{rt}] != 0) cpu.set({rd}, cpu.r[{rs}]);',
                0x0C: f'cpu.syscall({(w >> 6) & 0xFFFFF}u);', 0x0D: f'cpu.trap(0x{pc:08X}u);', 0x0F: '/* sync */',
                0x10: f'cpu.set({rd}, cpu.hi);', 0x11: f'cpu.hi = cpu.r[{rs}];',
                0x12: f'cpu.set({rd}, cpu.lo);', 0x13: f'cpu.lo = cpu.r[{rs}];',
                0x16: f'cpu.set({rd}, (uint32_t)std::countl_zero(cpu.r[{rs}]));', 0x17: f'cpu.set({rd}, (uint32_t)std::countl_one(cpu.r[{rs}]));',
                0x18: f'{{ int64_t p = (int64_t)(int32_t)cpu.r[{rs}] * (int32_t)cpu.r[{rt}]; cpu.lo = (uint32_t)p; cpu.hi = (uint32_t)(p >> 32); }}',
                0x19: f'{{ uint64_t p = (uint64_t)cpu.r[{rs}] * cpu.r[{rt}]; cpu.lo = (uint32_t)p; cpu.hi = (uint32_t)(p >> 32); }}',
                0x1A: f'if (cpu.r[{rt}] != 0) {{ cpu.lo = (uint32_t)((int64_t)(int32_t)cpu.r[{rs}] / (int32_t)cpu.r[{rt}]); cpu.hi = (uint32_t)((int64_t)(int32_t)cpu.r[{rs}] % (int32_t)cpu.r[{rt}]); }} else {{ cpu.lo = (int32_t)cpu.r[{rs}] < 0 ? 1u : 0xFFFFFFFFu; cpu.hi = cpu.r[{rs}]; }}',
                0x1B: f'if (cpu.r[{rt}] != 0) {{ cpu.lo = cpu.r[{rs}] / cpu.r[{rt}]; cpu.hi = cpu.r[{rs}] % cpu.r[{rt}]; }} else {{ cpu.lo = cpu.r[{rs}] > 0xFFFF ? 0xFFFFFFFFu : 0xFFFFu; cpu.hi = cpu.r[{rs}]; }}',
                0x1C: f'cpu.add_hilo((uint64_t)((int64_t)(int32_t)cpu.r[{rs}] * (int32_t)cpu.r[{rt}]));', 0x1D: f'cpu.add_hilo((uint64_t)cpu.r[{rs}] * cpu.r[{rt}]);',
                0x2E: f'cpu.add_hilo(0 - (uint64_t)((int64_t)(int32_t)cpu.r[{rs}] * (int32_t)cpu.r[{rt}]));', 0x2F: f'cpu.add_hilo(0 - (uint64_t)cpu.r[{rs}] * cpu.r[{rt}]);',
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
            if fn == 0x04 and rd >= sa:  # else data read as code
                m = ((1 << ((rd - sa) + 1)) - 1) << sa
                return f'cpu.set({rt}, (cpu.r[{rt}] & ~0x{m:08X}u) | ((cpu.r[{rs}] << {sa}) & 0x{m:08X}u));'
            if fn == 0x20 and sa == 0x10: return f'cpu.set({rd}, (uint32_t)(int32_t)(int8_t)cpu.r[{rt}]);'
            if fn == 0x20 and sa == 0x18: return f'cpu.set({rd}, (uint32_t)(int32_t)(int16_t)cpu.r[{rt}]);'
            if fn == 0x20 and sa == 0x02: return f'cpu.set({rd}, ((cpu.r[{rt}] & 0x00FF00FFu) << 8) | ((cpu.r[{rt}] >> 8) & 0x00FF00FFu));'
            if fn == 0x20 and sa == 0x03: return f'cpu.set({rd}, __builtin_bswap32(cpu.r[{rt}]));'
            if fn == 0x20 and sa == 0x14: return f'cpu.set({rd}, cpu.bitrev(cpu.r[{rt}]));'
        if op == 0x11:  # COP1 FPU
            if rs == 0x00: return f'cpu.set({rt}, std::bit_cast<uint32_t>(cpu.f[{rd}]));'
            if rs == 0x02 and rd != 31: return f'cpu.set({rt}, {0x3351 if rd == 0 else 0}u);'   # the version, and nothing
            if rs == 0x02: return f'cpu.set({rt}, (cpu.fcr31 & ~0x800000u) | (cpu.fcond ? 0x800000u : 0u));'  # bit 23: the compare flag
            if rs == 0x04: return f'cpu.f[{rd}] = std::bit_cast<float>(cpu.r[{rt}]);'
            if rs == 0x06 and rd != 31: return '/* ctc1 to a read-only register */'
            if rs == 0x06: return f'cpu.fcr31 = cpu.r[{rt}] & 0x181FFFFu; cpu.fcond = (cpu.fcr31 & 0x800000u) != 0;'
            if rs == 0x10 and fn >= 0x30:   # c.cond.s: one bit each for less, equal and unordered (a NaN)
                a, b = f'cpu.f[{rd}]', f'cpu.f[{rt}]'
                tests = [t for bit, t in ((4, f'{a} < {b}'), (2, f'{a} == {b}'), (1, f'std::isunordered({a}, {b})')) if fn & bit]
                return f'cpu.fcond = {" || ".join(tests) or "false"};'
            if rs == 0x10:
                ft = {
                    0x00: f'cpu.f[{sa}] = cpu.f[{rd}] + cpu.f[{rt}];', 0x01: f'cpu.f[{sa}] = cpu.f[{rd}] - cpu.f[{rt}];',
                    0x02: f'cpu.f[{sa}] = cpu.f[{rd}] * cpu.f[{rt}];', 0x03: f'cpu.f[{sa}] = cpu.f[{rd}] / cpu.f[{rt}];',
                    0x04: f'cpu.f[{sa}] = std::sqrt(cpu.f[{rd}]);', 0x05: f'cpu.f[{sa}] = std::fabs(cpu.f[{rd}]);',
                    0x06: f'cpu.f[{sa}] = cpu.f[{rd}];', 0x07: f'cpu.f[{sa}] = -cpu.f[{rd}];',
                    0x0C: f'cpu.f[{sa}] = cpu.to_word(std::nearbyint(cpu.f[{rd}]));', 0x0D: f'cpu.f[{sa}] = cpu.to_word(std::trunc(cpu.f[{rd}]));',
                    0x0E: f'cpu.f[{sa}] = cpu.to_word(std::ceil(cpu.f[{rd}]));', 0x0F: f'cpu.f[{sa}] = cpu.to_word(std::floor(cpu.f[{rd}]));',
                    0x24: f'{{ float s = cpu.f[{rd}]; uint32_t rm = cpu.fcr31 & 3; cpu.f[{sa}] = cpu.to_word(rm == 0 ? std::nearbyint(s) : rm == 1 ? std::trunc(s) : rm == 2 ? std::ceil(s) : std::floor(s)); }}',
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
            0x22: f'cpu.lwl({rt}, cpu.r[{rs}] + ({simm}));', 0x26: f'cpu.lwr({rt}, cpu.r[{rs}] + ({simm}));',
            0x24: f'cpu.set({rt}, cpu.read8(cpu.r[{rs}] + ({simm})));', 0x25: f'cpu.set({rt}, cpu.read16(cpu.r[{rs}] + ({simm})));',
            0x28: f'cpu.write8(cpu.r[{rs}] + ({simm}), (uint8_t)cpu.r[{rt}]);',
            0x29: f'cpu.write16(cpu.r[{rs}] + ({simm}), (uint16_t)cpu.r[{rt}]);',
            0x2B: f'cpu.write32(cpu.r[{rs}] + ({simm}), cpu.r[{rt}]);',
            0x2A: f'cpu.swl({rt}, cpu.r[{rs}] + ({simm}));', 0x2E: f'cpu.swr({rt}, cpu.r[{rs}] + ({simm}));',
            0x2F: '/* cache */', 0x33: '/* pref */',
            0x30: f'cpu.llbit = true; cpu.set({rt}, cpu.read32(cpu.r[{rs}] + ({simm})));',
            0x38: f'if (cpu.llbit) cpu.write32(cpu.r[{rs}] + ({simm}), cpu.r[{rt}]); cpu.set({rt}, cpu.llbit);',
            0x31: f'cpu.f[{rt}] = std::bit_cast<float>(cpu.read32(cpu.r[{rs}] + ({simm})));',
            0x39: f'cpu.write32(cpu.r[{rs}] + ({simm}), std::bit_cast<uint32_t>(cpu.f[{rt}]));',
        }
        return imm_t.get(op, f'/* op=0x{op:02X} word=0x{w:08X} @ 0x{pc:08X} */')

    def _branch_target(self, pc, w):
        op, rs, rt = (w >> 26) & 0x3F, (w >> 21) & 0x1F, (w >> 16) & 0x1F
        if op == 0x02: return ((pc + 4) & 0xF0000000) | ((w & 0x03FFFFFF) << 2)
        if op in (0x04, 0x05, 0x06, 0x07, 0x14, 0x15, 0x16, 0x17) or (op == 0x01 and rt < 4) or (op == 0x11 and rs == 0x08):
            return (pc + 4 + (sext16(w & 0xFFFF) << 2)) & 0xFFFFFFFF
        return None

    def _call_target(self, pc, w):   # of jal, and of bltzal, bgezal, bltzall and bgezall
        if w >> 26 == 0x03: return ((pc + 4) & 0xF0000000) | ((w & 0x03FFFFFF) << 2)
        if w >> 26 == 0x01 and (w >> 16) & 0x1C == 0x10: return (pc + 4 + (sext16(w & 0xFFFF) << 2)) & 0xFFFFFFFF
        return None

    def _statements(self, fa, bound):
        """A function's instructions without delay slots, the address after them, and the address it runs on to (or None).

        It ends at a jump or return that no branch before it goes past. It also ends at an addiu sp, sp, -N after a
        call (a function makes its stack frame before it calls, so that call does not return) and at one right behind
        a jump or return and any nops that align it, if no branch before it leads there."""
        pcs, targets, last, called, call, behind, pc = [], set(), fa, False, False, False, fa
        while pc < bound and pc not in self.imports:
            w = self._read_u32(pc)
            op, rs, rt, fn, tgt = (w >> 26) & 0x3F, (w >> 21) & 0x1F, (w >> 16) & 0x1F, w & 0x3F, self._branch_target(pc, w)
            if lowers_sp(w) and (called and last < pc or behind and pc not in targets): return pcs, pc, None
            linked = self._call_target(pc, w)
            call = (op == 0x00 and fn == 0x09) or (linked not in (None, pc + 8) and (op == 0x03 or (rs == 0 and rt & 1)))
            always = (op in (0x04, 0x14) and rs == rt) or (op == 0x01 and rt in (1, 3) and rs == 0)
            leaves = op == 0x02 or (op == 0x00 and fn == 0x08) or always
            slot = call or leaves or tgt is not None or linked is not None
            called = called or call
            behind = leaves or (behind and w == 0 and pc not in targets)   # nothing runs on to here
            pcs.append(pc)
            pc += 8 if slot else 4
            if tgt is not None and tgt < bound and not (op == 0x02 and lowers_sp(self._read_u32(tgt))):   # that j calls a function
                last = max(last, tgt)
                targets.add(tgt)
            if leaves and last < pc: return pcs, pc, None
        return pcs, pc, None if call else pc   # nor does a call at the very end

    def _groups(self, funcs):
        """Lists of the functions to write as one, with each function in one list, and the addresses inside functions that
        code jumps or calls to from another function, or calls from the same one.

        Hand-written code does that. Functions that do and that lead back to each other are written as one: they may be a
        loop, or one may call another that jumps back into it and returns for it."""
        owner = {pc: fa for fa, (pcs, _) in funcs.items() for pc in pcs}
        leads, back, middle, pairs, size = defaultdict(set), defaultdict(set), set(), set(), Counter()
        for fa, (pcs, run_on) in funcs.items():
            words = [(pc, self._read_u32(pc)) for pc in pcs]
            jumps = {t for pc, w in words if owner.get(t := self._branch_target(pc, w)) != fa}
            calls = {t for pc, w in words if (t := self._call_target(pc, w)) != pc + 8}
            for t in (jumps | calls | {run_on}) & owner.keys():
                leads[fa].add(owner[t])
                back[owner[t]].add(fa)
                if t not in funcs:
                    middle.add(t)
                    if owner[t] != fa: pairs.add((fa, owner[t]))
        # Kosaraju's algorithm: functions that lead to each other get the same first one.
        order, seen, first, todo = [], set(), {}, [(fa, False) for fa in funcs]
        while todo:
            fa, done = todo.pop()
            if done: order.append(fa)
            elif fa not in seen:
                seen.add(fa)
                todo += [(fa, True)] + [(t, False) for t in leads[fa]]
        for fa in reversed(order):
            todo = [fa]
            for f in todo:   # grows as it goes
                if f in first: continue
                first[f] = fa
                size[fa] += len(funcs[f][0])
                todo.extend(back[f])
        # shortcut: a larger group stays apart, so nothing in it returns for its caller. g++ would take too long on it, and
        # so far only data read as code makes one.
        join = {first[a] for a, b in pairs if first[a] == first[b] and size[first[a]] <= 10000}
        groups = defaultdict(list)
        for fa in funcs: groups[first[fa] if first[fa] in join else fa].append(fa)
        return list(groups.values()), middle

    def generate(self, out_dir):
        os.makedirs(out_dir, exist_ok=True)
        funcs = self.discover_functions()
        groups, middle = self._groups(funcs)
        entries = sorted(middle.union(funcs))
        mem_meta = []
        for idx, (sv, fsz, msz, soff) in enumerate(self.segments):
            open(os.path.join(out_dir, f'seg_{idx}.bin'), 'wb').write(self.data[soff:soff + fsz])
            mem_meta.append((f'seg_{idx}.bin', sv, fsz, msz))

        with open(os.path.join(out_dir, 'recompiled_game.h'), 'w', encoding='utf-8') as h:
            h.write(f'#pragma once\n#include "psp_runtime.h"\nconstexpr uint32_t PSP_GAME_ENTRY = 0x{self.entry:08X}u;\nconstexpr uint32_t PSP_GAME_GP = 0x{self.gp:08X}u;\nvoid psp_register_game_symbols(PspRuntime& rt);\n')
            for fa in entries: h.write(f'void sub_{fa:08X}(PspCpu& cpu);\n')

        with open(os.path.join(out_dir, 'recompiled_game.cpp'), 'w', encoding='utf-8') as c:
            c.write('#include "recompiled_game.h"\n#include <bit>\n#include <cmath>\nvoid psp_register_game_symbols(PspRuntime& rt) {\n')
            for fn, sv, fsz, msz in mem_meta: c.write(f'    rt.load_segment("{fn}", 0x{sv:08X}u, 0x{fsz:X}u, 0x{msz:X}u);\n')
            for spc, (lib, nid, name) in sorted(self.imports.items()): c.write(f'    rt.register_import(0x{spc:08X}u, "{lib}", "{nid}", "{name}");\n')
            for fa in entries: c.write(f'    rt.register_func(0x{fa:08X}u, &sub_{fa:08X});\n')
            c.write('}\n')
            for group in groups:
                fa, pcs = group[0], [pc for f in group for pc in funcs[f][0]]
                labels, ends = set(pcs), {funcs[f][0][-1]: funcs[f][1] for f in group}
                own = sorted(labels & middle | set(group))
                several, leave, back = len(own) > 1, '', 'return;'
                goto = lambda t: f'goto L_{t:08X};' if t in labels else f'{{ cpu.jump(0x{t:08X}u); {leave}{back} }}'
                if several:
                    c.write(f'static void from_{fa:08X}(PspCpu& cpu, uint32_t at) {{\n    switch (at) {{\n')
                    for a in own: c.write(f'    case 0x{a:08X}u: goto L_{a:08X};\n')
                    c.write('    }\n')
                    # Calls inside are gotos, and so are the returns from them. All others are C++ calls and return as such.
                    # shortcut: a function outside that is called from here cannot come back in and return for its caller, and
                    # one that is jumped to may not change ra in the delay slot of its return. Both would need the address of
                    # every return.
                    returns = {pc + 8 for pc in pcs if self._call_target(pc, self._read_u32(pc)) in labels} & (labels | middle | funcs.keys())
                    if returns:
                        leave, back = 'at = cpu.r[31]; ', 'goto back;'
                        c.write('back: switch (at) {\n')
                        for a in sorted(returns): c.write(f'    case 0x{a:08X}u: {goto(a)}\n')
                        c.write('    default: return;\n    }\n')
                else: c.write(f'void sub_{fa:08X}(PspCpu& cpu) {{\n')
                for pc in pcs:
                    w = self._read_u32(pc)
                    op, rs, rt, rd, fn = (w >> 26) & 0x3F, (w >> 21) & 0x1F, (w >> 16) & 0x1F, (w >> 11) & 0x1F, w & 0x3F
                    slot, tgt = self.lift_insn(pc + 4, self._read_u32(pc + 4)), self._branch_target(pc, w)
                    likely = op >= 0x14 or (op in (0x01, 0x11) and rt & 2)   # the delay slot runs only if taken
                    zero = f'((int32_t)cpu.r[{rs}] {">=" if rt & 1 else "<"} 0)'   # of bltz, bgez and their other forms
                    c.write(f'L_{pc:08X}:;\n')
                    callee = self._call_target(pc, w)
                    if callee is not None:   # to the next instruction, it only reads the address
                        call_s = '{}' if callee == pc + 8 else goto(callee) if several and callee in labels else f'cpu.call_import(0x{callee:08X}u);' if callee in self.imports else (f'sub_{callee:08X}(cpu);' if callee in funcs else f'cpu.call(0x{callee:08X}u);')
                    if op == 0x02: c.write(f'    {slot}\n    {goto(tgt)}\n')
                    elif op == 0x03: c.write(f'    cpu.r[31] = 0x{pc + 8:08X}u;\n    {slot}\n    {call_s}\n')
                    elif callee is not None:   # these set ra even if not taken
                        c.write(f'    {{ bool take = {zero}; cpu.r[31] = 0x{pc + 8:08X}u; ' + (f'if (take) {{ {slot} {call_s} }} }}\n' if likely else f'{slot} if (take) {call_s} }}\n'))
                    elif op == 0x00 and fn == 0x08:
                        c.write(f'    {leave}{slot}\n    {back}\n' if rs == 31 else f'    {{ uint32_t tgt = cpu.r[{rs}]; {slot} cpu.jump(tgt); {leave}{back} }}\n')
                    elif op == 0x00 and fn == 0x09:
                        c.write(f'    {{ uint32_t tgt = cpu.r[{rs}]; cpu.set({rd}, 0x{pc + 8:08X}u); {slot} cpu.call(tgt); }}\n')
                    elif tgt is not None:
                        if op == 0x11: cond = '(cpu.fcond)' if rt & 1 else '(!cpu.fcond)'
                        else: cond = {0x04: f'(cpu.r[{rs}] == cpu.r[{rt}])', 0x05: f'(cpu.r[{rs}] != cpu.r[{rt}])', 0x06: f'((int32_t)cpu.r[{rs}] <= 0)', 0x07: f'((int32_t)cpu.r[{rs}] > 0)'}.get(op & 0x0F, zero)
                        if likely: c.write(f'    if {cond} {{ {slot} {goto(tgt)} }}\n')
                        else: c.write(f'    {{ bool take = {cond}; {slot} if (take) {goto(tgt)} }}\n')
                    else: c.write(f'    {self.lift_insn(pc, w)}\n')
                    if pc in ends: c.write(f'    {"return;" if ends[pc] is None else goto(ends[pc])}\n')
                c.write('}\n')
                if several:
                    for a in own: c.write(f'void sub_{a:08X}(PspCpu& cpu) {{ from_{fa:08X}(cpu, 0x{a:08X}u); }}\n')
        return len(funcs), len(self.imports)

if __name__ == '__main__':
    rec = PspElfRecompiler(sys.argv[1])
    nf, ni = rec.generate(sys.argv[2])
    print(f'[PSPRecomp] Lifted {nf} functions and {ni} Sony OS imports -> {sys.argv[2]}')
