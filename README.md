# PSRecomp Auto-Toolkits (v1.1.2)

Automated PlayStation 2 (Emotion Engine MIPS R5900 + VU0/VU1 + GS), PlayStation Portable (Allegrex MIPS32 + COP1 FPU + VFPU), and PlayStation 3 (Cell Broadband Engine PPU/SPU + RSX) static recompilation toolkits with clean-room C++20 virtual hardware runtimes.

## Included Toolkits
- **`ps2/` (`PS2Recomp-AutoToolkit`)**: Automated PS2 ELF/ISO static recompiler, Emotion Engine & VU0/VU1 lifter, GS OpenGL hardware renderer, IOP filesystem/memory card/WinSock2 networking runtime, and CMake build system.
- **psp/ (PSPRecomp-AutoToolkit)**: Automated PSP .cso / .iso / .elf one-command static recompiler, 46,025+ named Sony NID resolver (psp/data/nid_db.json), full Allegrex MIPS32/FPU/VFPU vector & matrix lifter (vadd, vmul, vdot, vtfm4, vhtfm4, vmmul, vsin/vcos/vsqrt, lv.q/sv.q), GE display lists, callbacks and sceDisplay through [BaiserPortableGE](https://github.com/vVKamiVv/BaiserPortableGE) (psprecomp's GE interpreter and software rasterizer as a C library, in psp/external; --ge-audit writes its statistics; with --bpr, [BaiserPortableRenderer](https://github.com/vVKamiVv/BaiserPortableRenderer) draws on the GPU through Direct3D 12 or Vulkan in an SDL3 window; the PSP runtime builds on Windows only), 8-channel + VAG ADPCM sceSasCore + Windows Media Foundation MP3/AAC/ATRAC3+ BGM audio mixer, real sceUtilitySavedata disk persistence, and Desktop GUI (psp/Launch_PSP_Toolkit.bat).
- **`ps3-autotoolkit/` (`PS3Recomp-AutoToolkit`)** *(New in v1.1.2)*: Automated PS3 `.pkg`/`.iso`/`PS3_GAME`/`EBOOT.BIN` ingestion, Title Updates & DLC/`.rap` license sync, `SELF`/`SPRX` decryption (`scetool`), `1,573+` named PRX/NID resolver & HLE stub generator (`ps3-autotoolkit/databases/nids.json`), embedded Cell SPU ELF carver & registry, PPU `.opd` function discovery, `.psarc` asset unpacker, CMake/RecompLauncher scaffolding, and desktop GUI (`Launch_PS3_Toolkit.bat`).
- **`ps4/` (`PS4Recomp-AutoToolkit`)** - **Coming Soon**: Planned PKG/SELF/SPRX ingestion, x86-64 module/NID resolution, and shader/runtime scaffolding.

## Native PlayStation Controller Support (All PS2, PSP & PS3 Games)
All runtimes include built-in plug-and-play USB and Bluetooth HID support for **DualSense (PS5), DualShock 4, DualShock 3, and generic PlayStation controllers**, plus automatic **XInput** and **Keyboard & Mouse (KBM)** fallback across all recompiled **PS2, PSP, and PS3 games** (`ps3_input.hpp` / `ps3_input.cpp` in PS3 projects).

## Quick Start
```bash
# Fetch the submodules (BaiserPortableGE for PSP, ps3recomp for PS3)
git submodule update --init

# Run PSP automated end-to-end recompilation self-test, and the GE test
python psp/tests/run_self_test.py
python psp/tests/run_ge_test.py

# Recompile a user-supplied PSP CSO, ISO, or decrypted ELF
python psp/src/psp_recomp_pipeline.py path/to/game.cso build/my_psp_game

# The same, drawn on the GPU in BaiserPortableRenderer's window (builds with CMake and Ninja or MinGW Makefiles; its first configure downloads SDL3, miniz, bcdec and Basis Universal)
python psp/src/psp_recomp_pipeline.py path/to/game.cso build/my_psp_game --bpr

# Build & run PS2 virtual hardware & controller test suite
cmake -S ps2/ps2_cpp -B build/ps2 && cmake --build build/ps2

# Launch PS3 Auto-Toolkit Desktop GUI (Windows)
ps3-autotoolkit\Launch_PS3_Toolkit.bat

# Recompile a user-supplied PS3 PKG, ISO, PS3_GAME folder, or decrypted ELF via CLI
python ps3-autotoolkit/ps3_autotoolkit.py --input path/to/PS3_GAME --out build/my_ps3_game
```

## Legal & Clean-Room Notice
This repository contains **no copyrighted Sony firmware, BIOS, keys, or game assets**. Users must supply their own legally obtained software and decryption keys.

## PS3 Auto-Toolkit (`ps3-autotoolkit/`) Pipeline & Features
The PS3 toolkit automates end-to-end static recompilation project setup for Cell Broadband Engine titles:

```powershell
# Full PS3 pipeline with Title Update, DLC packages, .rap licenses, and PSARC asset extraction
python ps3-autotoolkit/ps3_autotoolkit.py `
  --input "path/to/BaseGame.pkg" `
  --update "path/to/Patch_1.01.pkg" `
  --dlc "path/to/DLC_Folder" `
  --rap "path/to/exdata_raps" `
  --extract-assets `
  --out "build/my_ps3_game"
```

- **PKG / ISO / Update / DLC & `.rap` Ingestion (`01_ingest_decrypt.py`)**: Streams retail/debug `.pkg` files and `.iso` images, parses `PARAM.SFO`, auto-syncs `.rap` licenses to `keys/raps/`, applies title updates over base binaries, catalogs DLC `.edat`/`.sdat` packages, and decrypts `SELF`/`SPRX` files via user-supplied `scetool.exe`.
- **PRX / NID Resolver & HLE Stubs (`02_prx_nid_scan.py`)**: Scans 64-bit big-endian PS3 ELFs for dynamic PRX imports against `databases/nids.json` (`1,573+` RPCS3-synced entries) and emits `src/hle_stubs.cpp`.
- **Cell SPU Carver & Registry (`03_spu_carver.py`)**: Scans binaries for embedded `EM_SPU` ELF images (`spu_<sha>.elf`) and generates `src/spu_registry.cpp`.
- **PPU `.opd` Discovery & Scaffolding (`04_lift_and_patch.py`, `05_scaffold_build.py`)**: Extracts Official Procedure Descriptors (`functions.json`), invokes `ppu_lifter.py`, and generates `CMakeLists.txt`, `config.toml`, `ps3_input.hpp`/`.cpp` (native DualSense, DualShock 3/4 HID, XInput & KBM), `recomp_manifest.json`, and GitHub Actions CI.
- **PSARC Unpacker & Public Tree Sanitizer (`07_unpack_psarc.py`, `06_sanitize_tree.py`)**: Unpacks `.psarc` archives on demand (`--extract-assets`) and purges staging binaries (`--clean-public`) before pushing generated projects to GitHub.

## Automated PS2 GS Render Audit & Diagnostics

The PS2 toolkit includes a built-in, zero-overhead GS diagnostic scanner (`ps2/ps2_cpp/include/ps2_render_audit.hpp`) and automated test runner (`ps2/tools/auto_render_audit.ps1`) to isolate rendering issues in recompiled games:

```powershell
# Run a 50-second automated capture and generate render_audit.txt
powershell -ExecutionPolicy Bypass -File ps2/tools/auto_render_audit.ps1 -ExePath path/to/recompiled_game.exe -TimeoutSec 50
```

- **Flicker & Swap Detection**: Flags mid-frame or clear-only `SwapBuffers` triggers (`DISPFB1`, `DISPFB2`, `CSR`).
- **Frustum & Saturation-Rail Audit**: Identifies off-screen or 16-bit guard-band saturated vertices per `PRIM` opcode.
- **Color, Alpha & Texture Checks**: Detects zero-RGB texture modulation (`RGB=0,0,0` with `TME=1`) and unpopulated VRAM blocks.
