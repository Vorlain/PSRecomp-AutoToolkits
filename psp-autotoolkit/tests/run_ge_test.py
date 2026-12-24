import os, sys, struct, subprocess
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))
from psp_recomp_pipeline import build_project

# A synthetic game that draws a red sprite through the GE and reports what happened:
# sceGeSetCallback -> sceDisplaySetFrameBuf -> sceGeListEnQueue (list built at run time)
# -> sceGeDrawSync -> sceDisplayWaitVblankStart -> sceKernelExitGame(result), where
# result = (finish callback's token + arg, summed over the runs) << 24 | the pixel at (15, 15) & 0xFFFFFF.
# The list runs RUNS times in a loop that ends in a branch with a nop in its delay slot.
BASE, FIN, STUBS, TABLES = 0x08804000, 0x08805800, 0x08805C00, 0x08805D00
LIST, VERTS, CBDATA, DATA = 0x08A00000, 0x08A01000, 0x08A02000, 0x08A03000
FB, STRIDE, TOKEN, ARG, RUNS = 0x04000000, 512, 9, 0x10, 2
EXPECTED = (RUNS * (TOKEN + ARG) << 24) | 0x0000FF   # red, and the framebuffer's alpha (0) kept
IMPORTS = [('sceGe_user', [0xA4FC06A4, 0xAB49E76A, 0xB287BD61]),   # SetCallback, ListEnQueue, DrawSync
           ('sceDisplay', [0x289D82FE, 0x984C27E7]),               # SetFrameBuf, WaitVblankStart
           ('LoadExecForUser', [0x05572A5F])]                       # ExitGame
SET_CB, ENQUEUE, DRAW_SYNC, SET_FB, VBLANK, EXIT = (STUBS + i * 8 for i in range(6))
A0, A1, A2, A3, V0, T0, T1, T2, T3, T4, S0, S1, SP, RA = 4, 5, 6, 7, 2, 8, 9, 10, 11, 12, 16, 17, 29, 31

def i_type(op, rs, rt, imm): return (op << 26) | (rs << 21) | (rt << 16) | (imm & 0xFFFF)
def r_type(rs, rt, rd, fn, sa=0): return (rs << 21) | (rt << 16) | (rd << 11) | (sa << 6) | fn
def lui(rt, imm): return i_type(0x0F, 0, rt, imm)
def ori(rt, rs, imm): return i_type(0x0D, rs, rt, imm)
def addiu(rt, rs, imm): return i_type(0x09, rs, rt, imm)
def bne(rs, rt, off): return i_type(0x05, rs, rt, off)
def lw(rt, off, base): return i_type(0x23, base, rt, off)
def sw(rt, off, base): return i_type(0x2B, base, rt, off)
def jal(target): return (0x03 << 26) | ((target >> 2) & 0x03FFFFFF)
def li(rt, v): return [lui(rt, v >> 16), ori(rt, rt, v & 0xFFFF)]
def store(addr, v): return li(T0, v) + [lui(T1, addr >> 16), sw(T0, addr & 0xFFFF, T1)]
def call(target, *args): return sum((li(r, v) for r, v in zip((A0, A1, A2, A3), args)), []) + [jal(target), 0]
JR_RA, NOP = 0x03E00008, 0

def ge(op, arg): return (op << 24) | (arg & 0xFFFFFF)
def game_code():
    words = [ge(0x10, (VERTS >> 8) & 0xFF0000), ge(0x9C, FB & 0xFFFFFF), ge(0x9D, ((FB >> 8) & 0xFF0000) | STRIDE),
             ge(0x12, (7 << 2) | (2 << 7) | (1 << 23)), ge(0x01, VERTS & 0xFFFFFF),   # VTYPE: 8888, 16-bit, through
             ge(0x04, (6 << 16) | 2), ge(0x0F, TOKEN), ge(0x0C, 0)]                    # 2-vertex sprite, FINISH, END
    verts = [0xFF0000FF, 10 | 10 << 16, 0, 0xFF0000FF, 20 | 20 << 16, 0]               # colour, x | y << 16, z
    code = [addiu(SP, SP, -32), sw(RA, 28, SP)]
    for i, w in enumerate(words): code += store(LIST + i * 4, w)
    for i, w in enumerate(verts): code += store(VERTS + i * 4, w)
    for i, w in enumerate([0, 0, FIN, ARG]): code += store(CBDATA + i * 4, w)          # signal func/arg, finish func/arg
    code += call(SET_CB, CBDATA) + [r_type(V0, 0, S0, 0x21)]                            # s0 = callback id
    code += call(SET_FB, FB, STRIDE, 3, 1)
    run = li(A0, LIST) + li(A1, 0) + [r_type(S0, 0, A2, 0x21)] + li(A3, 0) + [jal(ENQUEUE), NOP]
    run += call(DRAW_SYNC, 0) + [addiu(S1, S1, -1)]
    code += [addiu(S1, 0, RUNS)] + run + [bne(S1, 0, -len(run) - 1), NOP]
    code += call(VBLANK)
    code += [lui(T0, DATA >> 16), lw(T1, DATA & 0xFFFF, T0), r_type(0, T1, T1, 0x00, 24)]        # t1 = sum << 24
    code += [lui(T2, FB >> 16), lw(T3, ((15 * STRIDE + 15) * 4) & 0xFFFF, T2)] + li(T4, 0x00FFFFFF)
    code += [r_type(T3, T4, T3, 0x24), r_type(T1, T3, A0, 0x25), jal(EXIT), NOP]                 # a0 = t1 | (t3 & t4)
    code += [lw(RA, 28, SP), addiu(SP, SP, 32), JR_RA, NOP]
    fin = [addiu(SP, SP, -8), lui(T0, DATA >> 16), lw(T1, DATA & 0xFFFF, T0), r_type(T1, A0, T1, 0x21),
           r_type(T1, A1, T1, 0x21), sw(T1, DATA & 0xFFFF, T0), addiu(SP, SP, 8), JR_RA, NOP]   # sum += token + arg
    return code, fin

def make_elf(path, code, fin):   # code at BASE (the entry), fin at FIN
    assert len(code) * 4 <= FIN - BASE and len(fin) * 4 <= STUBS - FIN
    body = bytearray(TABLES - BASE)
    body[0:len(code) * 4] = struct.pack(f'<{len(code)}I', *code)
    body[FIN - BASE:FIN - BASE + len(fin) * 4] = struct.pack(f'<{len(fin)}I', *fin)
    body[STUBS - BASE:STUBS - BASE + 6 * 8] = struct.pack('<12I', *([JR_RA, NOP] * 6))
    names, nids, table, stub = b'', b'', b'', STUBS
    names_at, nids_at = TABLES, TABLES + 0x40
    for lib, lib_nids in IMPORTS:
        table += struct.pack('<IHBBHHII', names_at + len(names), 0x0101, 0, 5, 0, len(lib_nids), nids_at + len(nids), stub)
        names += lib.encode() + b'\0'
        nids += struct.pack(f'<{len(lib_nids)}I', *lib_nids)
        stub += len(lib_nids) * 8
    table_at = nids_at + 0x20
    modinfo_at = table_at + len(table)
    body += names.ljust(0x40, b'\0') + nids.ljust(0x20, b'\0') + table
    body += struct.pack('<HH28sIIIII', 0, 0x0101, b'PspGeTest'.ljust(28, b'\0'), 0, modinfo_at + 52, modinfo_at + 52, table_at, modinfo_at)
    ehdr = struct.pack('<16sHHIIIIIHHHHHH', b'\x7fELF\x01\x01\x01\x00' + b'\x00' * 8, 2, 8, 1, BASE, 0x34, 0, 0x10A20001, 0x34, 0x20, 1, 0x28, 0, 0)
    phdr = struct.pack('<8I', 1, 0x80, BASE, 0x80 + modinfo_at - BASE, len(body), len(body), 7, 0x10)
    open(path, 'wb').write((ehdr + phdr).ljust(0x80, b'\x00') + body)

if __name__ == '__main__':
    bpr = '--bpr' in sys.argv[1:]   # BaiserPortableRenderer: the GPU draws, VRAM is copied back for the read
    out = os.path.join(os.path.dirname(__file__), '..', 'build', 'ge_test_bpr' if bpr else 'ge_test')
    os.makedirs(out, exist_ok=True)
    elf = os.path.join(out, 'ge_test.elf')
    make_elf(elf, *game_code())
    exe = build_project(elf, out, bpr=bpr)
    res = subprocess.run([exe, '--headless'], cwd=out, timeout=60)   # a loop that never ends fails too
    got = res.returncode & 0xFFFFFFFF
    assert got == EXPECTED, f'Expected 0x{EXPECTED:08X} (callback token + arg, summed over {RUNS} runs, << 24 | pixel), got 0x{got:08X}'
    print(f'[PASS] GE: sprite drawn into VRAM and finish callback run (0x{got:08X})')
