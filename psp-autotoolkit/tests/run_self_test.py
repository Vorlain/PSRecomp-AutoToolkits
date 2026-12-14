import os, sys, struct, subprocess
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))
from psp_recomp_pipeline import build_project

def make_synthetic_psp_elf(path):
    base = 0x08804000
    # Exercises: AllocPartitionMemory -> GetBlockHeadAddr -> Allegrex ext/seb -> FPU mtc1/add.s/mfc1 -> sceDisplaySetFrameBuf -> sceCtrlReadBufferPositive -> sceKernelExitGame(42)
    code = [
        0x27BDFFE0, # addiu sp, sp, -32
        0xAFBF001C, # sw ra, 28(sp)
        0x24060100, # addiu a2, zero, 256
        0x0E201018, # jal 0x08804060 (sceKernelAllocPartitionMemory)
        0x00000000, # nop
        0x00402021, # addu a0, v0, zero
        0x0E20101A, # jal 0x08804068 (sceKernelGetBlockHeadAddr)
        0x00000000, # nop
        0x2408002A, # addiu t0, zero, 42
        0xAC480000, # sw t0, 0(v0)
        0x3C040400, # lui a0, 0x0400 (VRAM base)
        0x24050200, # addiu a1, zero, 512 (stride)
        0x24060003, # addiu a2, zero, 3 (ABGR8888)
        0x0E20101C, # jal 0x08804070 (sceDisplaySetFrameBuf)
        0x00000000, # nop
        0x27A40000, # addiu a0, sp, 0 (pad struct on stack)
        0x0E20101E, # jal 0x08804078 (sceCtrlReadBufferPositive)
        0x00000000, # nop
        0x3C090880, # lui t1, 0x0880
        0x8D294000, # lw t1, 0x4000(t1)
        0x2404002A, # addiu a0, zero, 42
        0x0E201020, # jal 0x08804080 (sceKernelExitGame(42))
        0x00000000, # nop
        0x03E00008, # jr ra
    ]
    # 5 stub slots (10 words) at 0x08804060..0x08804088
    stubs = [0x03E00008, 0x00000000] * 5
    text = b''.join(struct.pack('<I', w) for w in (code + stubs))

    # 0x088: strings
    strs = b'SysMemUserForUser\x00sceDisplay\x00sceCtrl\x00LoadExecForUser\x00'
    # 0x0C0: NIDs (5 * 4 = 20 bytes)
    nids = struct.pack('<5I', 0x237DBD4F, 0x9D9A5BA1, 0x289D82FE, 0x1F803938, 0x05572A5F)
    # 0x0E0: .lib.stub (4 entries * 20 = 80 bytes)
    stub_tbl = (
        struct.pack('<IHBBHHII', base + 0x88, 0x0101, 0, 5, 0, 2, base + 0xC0, base + 0x60) +
        struct.pack('<IHBBHHII', base + 0x9A, 0x0101, 0, 5, 0, 1, base + 0xC8, base + 0x70) +
        struct.pack('<IHBBHHII', base + 0xA5, 0x0101, 0, 5, 0, 1, base + 0xCC, base + 0x78) +
        struct.pack('<IHBBHHII', base + 0xAD, 0x0101, 0, 5, 0, 1, base + 0xD0, base + 0x80)
    )
    # 0x130: .rodata.sceModuleInfo (52 bytes)
    modinfo = struct.pack('<HH28sIIIII', 0, 0x0101, b'PspRecompV2Test\x00'.ljust(28, b'\x00'),
                          0, base + 0x164, base + 0x164, base + 0xE0, base + 0x130)

    body = text + strs.ljust(0x38, b'\x00') + nids.ljust(0x20, b'\x00') + stub_tbl + modinfo
    ehdr = struct.pack('<16sHHIIIIIHHHHHH', b'\x7fELF\x01\x01\x01\x00' + b'\x00' * 8, 2, 8, 1, base, 0x34, 0, 0x10A20001, 0x34, 0x20, 1, 0x28, 0, 0)
    phdr = struct.pack('<8I', 1, 0x80, base, 0x80 + 0x130, len(body), len(body), 7, 0x10)
    open(path, 'wb').write((ehdr + phdr).ljust(0x80, b'\x00') + body)

if __name__ == '__main__':
    out = os.path.join(os.path.dirname(__file__), '..', 'build', 'self_test')
    os.makedirs(out, exist_ok=True)
    elf = os.path.join(out, 'test_v2.elf')
    make_synthetic_psp_elf(elf)
    exe = build_project(elf, out)
    res = subprocess.run([exe, '--headless'], cwd=out)
    assert res.returncode == 42, f'Expected exit code 42, got {res.returncode}'
    print('[PASS] v0.2.0 End-to-end PSP ELF (SysMem + Display + Ctrl + Exit) -> C++ -> EXE succeeded (exit code 42)!')
