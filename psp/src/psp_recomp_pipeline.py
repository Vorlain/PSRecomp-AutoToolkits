import os, sys, zlib, shutil, struct, subprocess
from allegrex_to_cpp import PspElfRecompiler

def decompress_cso_to_iso(cso_path, iso_path):
    with open(cso_path, 'rb') as f:
        magic, hdr_sz, total_bytes, block_sz, ver, align = struct.unpack('<4sIQIBB', f.read(22))
        f.read(2)
        if magic != b'CISO': raise ValueError('Invalid CISO header')
        num_blocks = total_bytes // block_sz
        indices = struct.unpack(f'<{num_blocks + 1}I', f.read((num_blocks + 1) * 4))
        with open(iso_path, 'wb') as out:
            for b in range(num_blocks):
                idx, nxt = indices[b], indices[b + 1]
                plain = (idx & 0x80000000) != 0
                pos = (idx & 0x7FFFFFFF) << align
                end = (nxt & 0x7FFFFFFF) << align
                f.seek(pos)
                raw = f.read(end - pos)
                out.write(raw[:block_sz] if plain else zlib.decompress(raw, -15))

def extract_boot_bin_from_iso(iso_path, out_elf):
    with open(iso_path, 'rb') as f:
        f.seek(16 * 2048)
        pvd = f.read(2048)
        if pvd[1:6] != b'CD001': raise ValueError('Invalid ISO9660 volume descriptor')
        root_lba, root_sz = struct.unpack_from('<I', pvd, 158)[0], struct.unpack_from('<I', pvd, 166)[0]
        def find_entry(dir_lba, dir_sz, target):
            f.seek(dir_lba * 2048)
            buf = f.read(dir_sz)
            pos = 0
            while pos < len(buf):
                rec_len = buf[pos]
                if rec_len == 0: pos = ((pos // 2048) + 1) * 2048; continue
                lba, sz = struct.unpack_from('<I', buf, pos + 2)[0], struct.unpack_from('<I', buf, pos + 10)[0]
                name = buf[pos + 33:pos + 33 + buf[pos + 32]].decode('ascii', errors='ignore').split(';')[0]
                if name.upper() == target.upper(): return lba, sz
                pos += rec_len
            return None
        g_lba, g_sz = find_entry(root_lba, root_sz, 'PSP_GAME')
        s_lba, s_sz = find_entry(g_lba, g_sz, 'SYSDIR')
        b_lba, b_sz = find_entry(s_lba, s_sz, 'BOOT.BIN')
        f.seek(b_lba * 2048)
        open(out_elf, 'wb').write(f.read(b_sz))

def build_project(input_path, out_dir, bpr=False):
    os.makedirs(out_dir, exist_ok=True)
    elf_path = input_path
    if input_path.lower().endswith('.cso'):
        iso_tmp = os.path.join(out_dir, 'unpacked.iso')
        decompress_cso_to_iso(input_path, iso_tmp)
        elf_path = os.path.join(out_dir, 'BOOT.BIN')
        extract_boot_bin_from_iso(iso_tmp, elf_path)
    elif input_path.lower().endswith('.iso'):
        elf_path = os.path.join(out_dir, 'BOOT.BIN')
        extract_boot_bin_from_iso(input_path, elf_path)
    rec = PspElfRecompiler(elf_path)
    nf, ni = rec.generate(out_dir)
    rt_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', 'runtime'))
    rt_files = ('psp_runtime.h', 'psp_runtime.cpp', 'psp_window.h', 'psp_window.cpp', 'psp_audio_mixer.h', 'psp_audio_mixer.cpp', 'psp_vfpu.cpp', 'main.cpp')
    for fn in rt_files:
        shutil.copy2(os.path.join(rt_dir, fn), os.path.join(out_dir, fn))
    # The GE and display: BaiserPortableGE (git submodule). With bpr, BaiserPortableRenderer
    # draws on the GPU and its SDL3 window replaces psp_window.cpp's; it builds only through CMake.
    ext = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', 'external'))
    ge_dir, bpr_dir = os.path.join(ext, 'BaiserPortableGE'), os.path.join(ext, 'BaiserPortableRenderer')
    for d, f in ((ge_dir, 'src/ge.c'), (bpr_dir, 'CMakeLists.txt')):
        if (d == ge_dir or bpr) and not os.path.isfile(os.path.join(d, f)):
            raise FileNotFoundError(f'{d} is empty: run "git submodule update --init"')
    fwd = lambda path: path.replace(chr(92), '/')
    cmake = ('cmake_minimum_required(VERSION 3.20)\nproject(RecompiledPSP C CXX)\nset(CMAKE_CXX_STANDARD 20)\n'
             'add_executable(recompiled_psp main.cpp psp_runtime.cpp psp_window.cpp psp_audio_mixer.cpp psp_vfpu.cpp recompiled_game.cpp)\n'
             f'add_subdirectory("{fwd(ge_dir)}" BaiserPortableGE)\n'
             'target_link_libraries(recompiled_psp PRIVATE psprecomp)\n')
    if bpr:
        cmake += (f'set(BPR_PSPRECOMP_DIR "{fwd(ge_dir)}" CACHE PATH "" FORCE)\n'
                  'set(BPR_BUILD_TESTS OFF CACHE BOOL "" FORCE)\n'
                  f'add_subdirectory("{fwd(bpr_dir)}" BaiserPortableRenderer)\n'
                  'target_compile_definitions(recompiled_psp PRIVATE PSP_USE_BPR)\n'
                  'target_link_libraries(recompiled_psp PRIVATE baiser)\n')
    cmake += 'if(WIN32)\n  target_link_libraries(recompiled_psp PRIVATE user32 gdi32 winmm mfplat mfreadwrite mfuuid ole32)\nendif()\n'
    open(os.path.join(out_dir, 'CMakeLists.txt'), 'w', encoding='utf-8').write(cmake)
    if bpr:
        build_dir = os.path.join(out_dir, 'build')
        gen = [] if os.path.isfile(os.path.join(build_dir, 'CMakeCache.txt')) else (  # chosen once per folder
            ['-G', 'Ninja'] if shutil.which('ninja') else (['-G', 'MinGW Makefiles'] if os.name == 'nt' else []))
        subprocess.run(['cmake', '-S', out_dir, '-B', build_dir, *gen, '-DCMAKE_BUILD_TYPE=Release',
                        '-DCMAKE_C_COMPILER=gcc', '-DCMAKE_CXX_COMPILER=g++'], check=True)
        subprocess.run(['cmake', '--build', build_dir], check=True)
        exe_path = os.path.join(build_dir, 'recompiled_psp' + ('.exe' if os.name == 'nt' else ''))
    else:
        ge_objs = []
        for src in ('ge.c', 'display.c', 'render.c', 'mem.c'):
            ge_objs.append(os.path.join(out_dir, f'baiser_ge_{src[:-2]}.o'))
            subprocess.run(['gcc', '-std=c11', '-O2', '-ffp-contract=off', f'-I{ge_dir}/include', '-c',
                            os.path.join(ge_dir, 'src', src), '-o', ge_objs[-1]], check=True)
        exe_path = os.path.join(out_dir, 'recompiled_psp.exe')
        cmd = ['g++', '-O2', '-std=c++20', f'-I{out_dir}',
               os.path.join(out_dir, 'main.cpp'), os.path.join(out_dir, 'psp_runtime.cpp'),
               os.path.join(out_dir, 'psp_window.cpp'),
               os.path.join(out_dir, 'psp_audio_mixer.cpp'), os.path.join(out_dir, 'psp_vfpu.cpp'), os.path.join(out_dir, 'recompiled_game.cpp'),
               f'-I{ge_dir}/include', *ge_objs, '-luser32', '-lgdi32', '-lwinmm', '-lmfplat', '-lmfreadwrite', '-lmfuuid', '-lole32', '-o', exe_path]
        subprocess.run(cmd, check=True)
    print(f'[PSPRecomp] Built standalone executable: {exe_path} ({nf} funcs, {ni} HLE imports)')
    return exe_path

if __name__ == '__main__':
    build_project(sys.argv[1], sys.argv[2], bpr='--bpr' in sys.argv[3:])