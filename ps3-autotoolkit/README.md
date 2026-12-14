# PSRecomp Auto-Toolkits (v1.1.2)

Automated PlayStation 2 (Emotion Engine MIPS R5900 + VU0/VU1 + GS), PlayStation Portable (Allegrex MIPS32 + COP1 FPU + VFPU), and PlayStation 3 (Cell Broadband Engine PPU/SPU + RSX) static recompilation toolkits with clean-room C++20 virtual hardware runtimes.

## Included Toolkits
- **`ps2-autotoolkit/` (`PS2Recomp-AutoToolkit`)**: Automated PS2 ELF/ISO static recompiler, Emotion Engine & VU0/VU1 lifter, GS OpenGL hardware renderer, IOP filesystem/memory card/WinSock2 networking runtime, and CMake build system.
- **`psp-autotoolkit/` (`PSPRecomp-AutoToolkit`)**: Automated PSP `.cso`/`.iso`/`.elf` one-command static recompiler, `46,025+` named Sony NID resolver (`psp-autotoolkit/data/nid_db.json`), Allegrex MIPS32/FPU/VFPU lifter, and Win32 VRAM/audio runtime.
- **`ps3-autotoolkit/` (`PS3Recomp-AutoToolkit`)** *(New in v1.1.2)*: Automated PS3 `.pkg`/`.iso`/`PS3_GAME`/`EBOOT.BIN` ingestion, Title Updates & DLC/`.rap` license sync, `SELF`/`SPRX` decryption (`scetool`), `1,573+` named PRX/NID resolver & HLE stub generator (`ps3-autotoolkit/databases/nids.json`), embedded Cell SPU ELF carver & registry, PPU `.opd` function discovery, `.psarc` asset unpacker, CMake/RecompLauncher scaffolding, and desktop GUI (`Launch_PS3_Toolkit.bat`).
- **`ps4/` (`PS4Recomp-AutoToolkit`)** — **Coming Soon**: Planned PKG/SELF/SPRX ingestion, x86-64 module/NID resolution, and shader/runtime scaffolding.

## Native PlayStation Controller Support (All PS2, PSP & PS3 Games)
All runtimes include built-in plug-and-play USB and Bluetooth HID support for **DualSense (PS5), DualShock 4, DualShock 3, and generic PlayStation controllers**, plus automatic **XInput** and **Keyboard & Mouse (KBM)** fallback across all recompiled **PS2, PSP, and PS3 games** (`ps3_input.hpp` / `ps3_input.cpp` in PS3 projects).

## Quick Start
```bash
# Run PSP automated end-to-end recompilation self-test
python psp-autotoolkit/tests/run_self_test.py

# Recompile a user-supplied PSP CSO, ISO, or decrypted ELF
python psp-autotoolkit/src/psp_recomp_pipeline.py path/to/game.cso build/my_psp_game

# Build & run PS2 virtual hardware & controller test suite
cmake -S ps2-autotoolkit/ps2_cpp -B build/ps2 && cmake --build build/ps2

# Launch PS3 Auto-Toolkit Desktop GUI (Windows; on Linux or macOS: sh ps3-autotoolkit/Launch_PS3_Toolkit.sh)
ps3-autotoolkit\Launch_PS3_Toolkit.bat

# Recompile a user-supplied PS3 PKG, ISO, PS3_GAME folder, or decrypted ELF via CLI
python ps3-autotoolkit/ps3_autotoolkit.py --input path/to/PS3_GAME --out build/my_ps3_game
```

## Legal & Clean-Room Notice
This repository contains **no copyrighted Sony firmware, BIOS, keys, or game assets**. Users must supply their own legally obtained software and decryption keys.

## PS3 Auto-Toolkit (`ps3-autotoolkit/`) Pipeline & Features

![PS3 Auto-Toolkit window (Launch_PS3_Toolkit.bat): inputs, update, DLC, RAP folder, runtime path and pipeline options](../docs/images/ps3_toolkit.png)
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
- **PRX / NID Resolver & HLE Stubs (`02_prx_nid_scan.py`)**: Reads the import tables of 64-bit big-endian PS3 ELFs (through `PT_PROC_PRX_PARAM`), names them from `databases/nids.json` (`1,573+` RPCS3-synced entries), emits `src/hle_stubs.cpp`, and writes `work/EBOOT.imports.json`, the import list with stub addresses that `ppu_lifter.py --hle-stubs` reads.
- **Cell SPU Carver & Registry (`03_spu_carver.py`)**: Scans binaries for embedded `EM_SPU` ELF images (`spu_<sha>.elf`) and generates `src/spu_registry.cpp`.
- **PPU `.opd` Discovery & Scaffolding (`04_lift_and_patch.py`, `05_scaffold_build.py`)**: Extracts Official Procedure Descriptors (`functions.json`), invokes `ppu_lifter.py`, and generates `CMakeLists.txt`, `config.toml`, `ps3_input.hpp`/`.cpp` (native DualSense, DualShock 3/4 HID, XInput & KBM), `recomp_manifest.json`, and GitHub Actions CI.
- **PSARC Unpacker & Public Tree Sanitizer (`07_unpack_psarc.py`, `06_sanitize_tree.py`)**: Unpacks `.psarc` archives on demand (`--extract-assets`) and purges staging binaries (`--clean-public`) before pushing generated projects to GitHub.

## PS3 Online Play through re-psn (`--online psnr`)

The ps3recomp runtime (`ps3-autotoolkit/runtime`) answers a title's NP calls (sign-in, Matching2 rooms, signaling) through a [re-psn](https://github.com/undecuple/re-psn) server when it is started with `PS3_NET_ONLINE` and `PSNR_SERVER` set. `--online psnr` sets that up in the generated project:

```powershell
python ps3-autotoolkit/ps3_autotoolkit.py --input path/to/PS3_GAME --out build/my_ps3_game `
  --online psnr --psnr-server psnr.example.org:36100 --online-id Player_1
```

- **`13_np_online.py`**: Adds a `[network]` section to `config.toml`, and writes `run_online.bat` and `run_online.sh`, which set `PS3_NET_ONLINE=1`, `PSNR_SERVER` and (if given) `PS3_NP_ONLINE_ID`, then start the executable in the same folder: use them from the release folder, next to the built executable. `--package-release` puts `run_online.bat` in the Windows zip. Running the step again replaces the `[network]` section and keeps the rest of `config.toml`. `work/np_online.json` lists the title's `cellNp`/`sceNp` imports.
- A `PSNR_SERVER` or `PS3_NP_ONLINE_ID` already in the environment wins over the values written by the step, so the re-psn desktop app (or any launcher) can pick the server at start. Without `--psnr-server`, the launchers require `PSNR_SERVER` to be set.
- `--psnr-server` takes `host` or `host:port` (port 36100 when left out). `--online-id` takes 3-16 letters, digits, `-` or `_`.
- The default is `--online off`, which writes nothing. No game code is patched.

## Automated PS2 GS Render Audit & Diagnostics

The PS2 toolkit includes a built-in, zero-overhead GS diagnostic scanner (`ps2-autotoolkit/ps2_cpp/include/ps2_render_audit.hpp`) and automated test runner (`ps2-autotoolkit/tools/auto_render_audit.ps1`) to isolate rendering issues in recompiled games:

```powershell
# Run a 50-second automated capture and generate render_audit.txt
powershell -ExecutionPolicy Bypass -File ps2-autotoolkit/tools/auto_render_audit.ps1 -ExePath path/to/recompiled_game.exe -TimeoutSec 50
```

- **Flicker & Swap Detection**: Flags mid-frame or clear-only `SwapBuffers` triggers (`DISPFB1`, `DISPFB2`, `CSR`).
- **Frustum & Saturation-Rail Audit**: Identifies off-screen or 16-bit guard-band saturated vertices per `PRIM` opcode.
- **Color, Alpha & Texture Checks**: Detects zero-RGB texture modulation (`RGB=0,0,0` with `TME=1`) and unpopulated VRAM blocks.