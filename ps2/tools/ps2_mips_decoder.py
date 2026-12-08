import json, os, struct

ERX_BASE = 0x00300000
def sext16(v): return v - 0x10000 if (v & 0x8000) else v

def is_branch(w):
    op = (w >> 26) & 0x3F
    if op == 0 and (w & 0x3F) in (0x08, 0x09): return True
    if op in (0x01, 0x02, 0x03, 0x04, 0x05, 0x06, 0x07, 0x14, 0x15, 0x16, 0x17): return True
    if op == 0x11 and ((w >> 21) & 31) == 8: return True
    return False

def is_uncond_end(w):
    op = (w >> 26) & 0x3F
    return (op == 0 and (w & 0x3F) == 0x08) or (op == 0x02)

def branch_cond(pc, w):
    op = (w >> 26) & 0x3F
    rs, rt = (w >> 21) & 31, (w >> 16) & 31
    simm = sext16(w & 0xFFFF)
    tgt = (pc + 4 + (simm << 2)) & 0xFFFFFFFF
    U, S = lambda x: f'g_ee.r[{x}].u64[0]', lambda x: f'g_ee.r[{x}].s64[0]'
    if op in (0x04, 0x14): return f'{U(rs)} == {U(rt)}', tgt
    if op in (0x05, 0x15): return f'{U(rs)} != {U(rt)}', tgt
    if op in (0x06, 0x16): return f'{S(rs)} <= 0', tgt
    if op in (0x07, 0x17): return f'{S(rs)} > 0', tgt
    if op == 0x01:
        if rt in (0, 2, 16, 18): return f'{S(rs)} < 0', tgt
        if rt in (1, 3, 17, 19): return f'{S(rs)} >= 0', tgt
    if op == 0x11 and rs == 8:
        tf = (w >> 16) & 1
        return ('(g_ee.fcr31 & 0x800000u) != 0' if tf else '(g_ee.fcr31 & 0x800000u) == 0'), tgt
    return '0', tgt

def emit_insn(pc, w):
    op = (w >> 26) & 0x3F
    rs, rt, rd = (w >> 21) & 31, (w >> 16) & 31, (w >> 11) & 31
    sa, fn = (w >> 6) & 31, w & 0x3F
    imm = w & 0xFFFF; simm = sext16(imm)
    R, S = lambda x: f'g_ee.r[{x}].u64[0]', lambda x: f'g_ee.r[{x}].s64[0]'
    U32, S32 = lambda x: f'g_ee.r[{x}].u32[0]', lambda x: f'g_ee.r[{x}].s32[0]'
    if w == 0: return '/* nop */'
    if op == 0:
        if fn == 0x00: return f'{R(rd)} = (int64_t)(int32_t)({U32(rt)} << {sa});'
        if fn == 0x02: return f'{R(rd)} = (int64_t)(int32_t)({U32(rt)} >> {sa});'
        if fn == 0x03: return f'{R(rd)} = (int64_t)({S32(rt)} >> {sa});'
        if fn == 0x04: return f'{R(rd)} = (int64_t)(int32_t)({U32(rt)} << ({U32(rs)} & 31));'
        if fn == 0x06: return f'{R(rd)} = (int64_t)(int32_t)({U32(rt)} >> ({U32(rs)} & 31));'
        if fn == 0x07: return f'{R(rd)} = (int64_t)({S32(rt)} >> ({U32(rs)} & 31));'
        if fn == 0x0A: return f'if ({R(rt)} == 0) {R(rd)} = {R(rs)};'
        if fn == 0x0B: return f'if ({R(rt)} != 0) {R(rd)} = {R(rs)};'
        if fn == 0x0C: return 'ps2_syscall();'
        if fn == 0x10: return f'{R(rd)} = g_ee.hi;'
        if fn == 0x11: return f'g_ee.hi = {R(rs)};'
        if fn == 0x12: return f'{R(rd)} = g_ee.lo;'
        if fn == 0x13: return f'g_ee.lo = {R(rs)};'
        if fn == 0x18: return f'{{ int64_t p = (int64_t){S32(rs)} * (int64_t){S32(rt)}; g_ee.lo = (int32_t)p; g_ee.hi = (int32_t)(p >> 32); {R(rd)} = g_ee.lo; }}'
        if fn == 0x19: return f'{{ uint64_t p = (uint64_t){U32(rs)} * (uint64_t){U32(rt)}; g_ee.lo = (int32_t)p; g_ee.hi = (int32_t)(p >> 32); {R(rd)} = g_ee.lo; }}'
        if fn == 0x1A: return f'if ({S32(rt)}) {{ g_ee.lo = (int32_t)({S32(rs)} / {S32(rt)}); g_ee.hi = (int32_t)({S32(rs)} % {S32(rt)}); }}'
        if fn == 0x1B: return f'if ({U32(rt)}) {{ g_ee.lo = (int32_t)({U32(rs)} / {U32(rt)}); g_ee.hi = (int32_t)({U32(rs)} % {U32(rt)}); }}'
        if fn in (0x20, 0x21): return f'{R(rd)} = (int64_t)(int32_t)({U32(rs)} + {U32(rt)});'
        if fn in (0x22, 0x23): return f'{R(rd)} = (int64_t)(int32_t)({U32(rs)} - {U32(rt)});'
        if fn == 0x24: return f'{R(rd)} = {R(rs)} & {R(rt)};'
        if fn == 0x25: return f'{R(rd)} = {R(rs)} | {R(rt)};'
        if fn == 0x26: return f'{R(rd)} = {R(rs)} ^ {R(rt)};'
        if fn == 0x27: return f'{R(rd)} = ~({R(rs)} | {R(rt)});'
        if fn == 0x2A: return f'{R(rd)} = ({S(rs)} < {S(rt)}) ? 1 : 0;'
        if fn == 0x2B: return f'{R(rd)} = ({R(rs)} < {R(rt)}) ? 1 : 0;'
        if fn in (0x2C, 0x2D): return f'{R(rd)} = {R(rs)} + {R(rt)};'
        if fn in (0x2E, 0x2F): return f'{R(rd)} = {R(rs)} - {R(rt)};'
        if fn == 0x38: return f'{R(rd)} = {R(rt)} << {sa};'
        if fn == 0x3A: return f'{R(rd)} = {R(rt)} >> {sa};'
        if fn == 0x3B: return f'{R(rd)} = (uint64_t)({S(rt)} >> {sa});'
        if fn == 0x3C: return f'{R(rd)} = {R(rt)} << ({sa} + 32);'
        if fn == 0x3E: return f'{R(rd)} = {R(rt)} >> ({sa} + 32);'
        if fn == 0x3F: return f'{R(rd)} = (uint64_t)({S(rt)} >> ({sa} + 32));'
    if op == 0x10: # COP0 (mfc0, mtc0, di, ei)
        if rs == 0: return f'{R(rt)} = (int64_t)(int32_t)g_ee.cop0[{rd}];'
        if rs == 4: return f'g_ee.cop0[{rd}] = {U32(rt)};'
        if rs == 16:
            if fn == 0x38: return 'g_ee.cop0[12] |= 0x10000u;'
            if fn == 0x39: return 'g_ee.cop0[12] &= ~0x10000u;'
        return '/* cop0 */'
    if op == 0x1C:
        if fn == 0x09 and sa == 0x13: # pceqb
            return f'for (int _i = 0; _i < 16; _i++) g_ee.r[{rd}].u8[_i] = (g_ee.r[{rs}].u8[_i] == g_ee.r[{rt}].u8[_i]) ? 0xFFu : 0x00u;'
        if fn == 0x08 and sa == 0x13: # pcgtb
            return f'for (int _i = 0; _i < 16; _i++) g_ee.r[{rd}].u8[_i] = (g_ee.r[{rs}].s8[_i] > g_ee.r[{rt}].s8[_i]) ? 0xFFu : 0x00u;'
        if fn == 0x09 and sa == 0x09: # pceqh
            return f'for (int _i = 0; _i < 8; _i++) g_ee.r[{rd}].u16[_i] = (g_ee.r[{rs}].u16[_i] == g_ee.r[{rt}].u16[_i]) ? 0xFFFFu : 0x0000u;'
        if fn == 0x09 and sa == 0x01: # pceqw
            return f'for (int _i = 0; _i < 4; _i++) g_ee.r[{rd}].u32[_i] = (g_ee.r[{rs}].u32[_i] == g_ee.r[{rt}].u32[_i]) ? 0xFFFFFFFFu : 0x00000000u;'
        if fn == 0x10: return f'{R(rd)} = g_ee.hi1;'
        if fn == 0x11: return f'g_ee.hi1 = {R(rs)};'
        if fn == 0x12: return f'{R(rd)} = g_ee.lo1;'
        if fn == 0x13: return f'g_ee.lo1 = {R(rs)};'
        if fn == 0x28:
            if sa == 0x12: return f'g_ee.r[{rd}].u64[0] = g_ee.r[{rs}].u64[0] | g_ee.r[{rt}].u64[0]; g_ee.r[{rd}].u64[1] = g_ee.r[{rs}].u64[1] | g_ee.r[{rt}].u64[1];'
            if sa == 0x13: return f'g_ee.r[{rd}].u64[0] = g_ee.r[{rs}].u64[0] ^ g_ee.r[{rt}].u64[0]; g_ee.r[{rd}].u64[1] = g_ee.r[{rs}].u64[1] ^ g_ee.r[{rt}].u64[1];'
            if sa == 0x0E: return f'g_ee.r[{rd}].u64[0] = g_ee.r[{rt}].u64[0]; g_ee.r[{rd}].u64[1] = g_ee.r[{rs}].u64[0];'
        if fn == 0x29:
            if sa == 0x12: return f'g_ee.r[{rd}].u64[0] = g_ee.r[{rs}].u64[0] & g_ee.r[{rt}].u64[0]; g_ee.r[{rd}].u64[1] = g_ee.r[{rs}].u64[1] & g_ee.r[{rt}].u64[1];'
            if sa == 0x13: return f'g_ee.r[{rd}].u64[0] = ~(g_ee.r[{rs}].u64[0] | g_ee.r[{rt}].u64[0]); g_ee.r[{rd}].u64[1] = ~(g_ee.r[{rs}].u64[1] | g_ee.r[{rt}].u64[1]);'
            if sa == 0x0E: return f'g_ee.r[{rd}].u64[0] = g_ee.r[{rt}].u64[1]; g_ee.r[{rd}].u64[1] = g_ee.r[{rs}].u64[1];'
    if op == 0x11:
        if rs == 0: return f'{R(rt)} = (int64_t)*(int32_t*)&g_ee.f[{rd}];'
        if rs == 4: return f'*(uint32_t*)&g_ee.f[{rd}] = {U32(rt)};'
        if rs == 6: return f'g_ee.fcr31 = {U32(rt)};'
        if rs == 16:
            if fn == 0x00: return f'g_ee.f[{sa}] = g_ee.f[{rd}] + g_ee.f[{rt}];'
            if fn == 0x01: return f'g_ee.f[{sa}] = g_ee.f[{rd}] - g_ee.f[{rt}];'
            if fn == 0x02: return f'g_ee.f[{sa}] = g_ee.f[{rd}] * g_ee.f[{rt}];'
            if fn == 0x03: return f'g_ee.f[{sa}] = g_ee.f[{rd}] / g_ee.f[{rt}];'
            if fn == 0x05: return f'g_ee.f[{sa}] = fabsf(g_ee.f[{rd}]);'
            if fn == 0x06: return f'g_ee.f[{sa}] = g_ee.f[{rd}];'
            if fn == 0x07: return f'g_ee.f[{sa}] = -g_ee.f[{rd}];'
            if fn == 0x24: return f'*(int32_t*)&g_ee.f[{sa}] = (int32_t)g_ee.f[{rd}];'
            if fn == 0x32: return f'g_ee.fcr31 = (g_ee.f[{rd}] == g_ee.f[{rt}]) ? (g_ee.fcr31 | 0x800000u) : (g_ee.fcr31 & ~0x800000u);'
            if fn == 0x34: return f'g_ee.fcr31 = (g_ee.f[{rd}] < g_ee.f[{rt}]) ? (g_ee.fcr31 | 0x800000u) : (g_ee.fcr31 & ~0x800000u);'
            if fn == 0x36: return f'g_ee.fcr31 = (g_ee.f[{rd}] <= g_ee.f[{rt}]) ? (g_ee.fcr31 | 0x800000u) : (g_ee.fcr31 & ~0x800000u);'
        if rs == 20 and fn == 0x20: return f'g_ee.f[{sa}] = (float)(*(int32_t*)&g_ee.f[{rd}]);'
    if op in (0x08, 0x09): return f'{R(rt)} = (int64_t)(int32_t)({U32(rs)} + {simm});'
    if op == 0x0A: return f'{R(rt)} = ({S(rs)} < {simm}) ? 1 : 0;'
    if op == 0x0B: return f'{R(rt)} = ({R(rs)} < (uint64_t)(int64_t){simm}) ? 1 : 0;'
    if op == 0x0C: return f'{R(rt)} = {R(rs)} & 0x{imm:04X}u;'
    if op == 0x0D: return f'{R(rt)} = {R(rs)} | 0x{imm:04X}u;'
    if op == 0x0E: return f'{R(rt)} = {R(rs)} ^ 0x{imm:04X}u;'
    if op == 0x0F: return f'{R(rt)} = (int64_t)(int32_t)(0x{imm:04X}0000u);'
    if op in (0x18, 0x19): return f'{R(rt)} = {R(rs)} + (uint64_t)(int64_t){simm};'
    if op == 0x1E: return f'g_ee.r[{rt}] = ps2_rd128({U32(rs)} + {simm});'
    if op == 0x1F: return f'ps2_wr128({U32(rs)} + {simm}, g_ee.r[{rt}]);'
    if op == 0x20: return f'{R(rt)} = (int64_t)(int8_t)ps2_rd8({U32(rs)} + {simm});'
    if op == 0x21: return f'{R(rt)} = (int64_t)(int16_t)ps2_rd16({U32(rs)} + {simm});'
    if op == 0x22: return f'{{ uint32_t _a = {U32(rs)} + {simm}, _s = (_a & 3) * 8; uint32_t _m = 0x00FFFFFFu >> _s; uint32_t _v = ((uint32_t)ps2_rd8(_a) << 24) | ((uint32_t)ps2_rd8(_a-1) << 16) | ((uint32_t)ps2_rd8(_a-2) << 8) | ps2_rd8(_a-3); {R(rt)} = (int64_t)(int32_t)(({U32(rt)} & _m) | (_v << (24 - _s))); }}'
    if op == 0x26: return f'{{ uint32_t _a = {U32(rs)} + {simm}, _s = (_a & 3) * 8; uint32_t _m = 0xFFFFFF00u << (24 - _s); uint32_t _v = ((uint32_t)ps2_rd8(_a+3) << 24) | ((uint32_t)ps2_rd8(_a+2) << 16) | ((uint32_t)ps2_rd8(_a+1) << 8) | ps2_rd8(_a); {R(rt)} = (int64_t)(int32_t)(({U32(rt)} & _m) | (_v >> _s)); }}'
    if op == 0x2A: return f'{{ uint32_t _a = {U32(rs)} + {simm}; int _n = (_a & 3) + 1; for (int _k = 0; _k < _n; _k++) ps2_wr8(_a - _k, (uint8_t)({U32(rt)} >> (24 - _k * 8))); }}'
    if op == 0x2E: return f'{{ uint32_t _a = {U32(rs)} + {simm}; int _n = 4 - (_a & 3); for (int _k = 0; _k < _n; _k++) ps2_wr8(_a + _k, (uint8_t)({U32(rt)} >> (_k * 8))); }}'
    if op == 0x23: return f'{R(rt)} = (int64_t)(int32_t)ps2_rd32({U32(rs)} + {simm});'
    if op == 0x24: return f'{R(rt)} = (uint64_t)ps2_rd8({U32(rs)} + {simm});'
    if op == 0x25: return f'{R(rt)} = (uint64_t)ps2_rd16({U32(rs)} + {simm});'
    if op == 0x27: return f'{R(rt)} = (uint64_t)ps2_rd32({U32(rs)} + {simm});'
    if op == 0x28: return f'ps2_wr8({U32(rs)} + {simm}, (uint8_t){U32(rt)});'
    if op == 0x29: return f'ps2_wr16({U32(rs)} + {simm}, (uint16_t){U32(rt)});'
    if op == 0x2B: return f'ps2_wr32({U32(rs)} + {simm}, {U32(rt)});'
    if op == 0x37: return f'{R(rt)} = ps2_rd64({U32(rs)} + {simm});'
    if op == 0x3F: return f'ps2_wr64({U32(rs)} + {simm}, {R(rt)});'
    if op == 0x31: return f'*(uint32_t*)&g_ee.f[{rt}] = ps2_rd32({U32(rs)} + {simm});'
    if op == 0x39: return f'ps2_wr32({U32(rs)} + {simm}, *(uint32_t*)&g_ee.f[{rt}]);'
    return f'/* op=0x{op:02X} w=0x{w:08X} */'