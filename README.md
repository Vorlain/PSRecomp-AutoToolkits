# PSRecomp-AutoToolkits

Automated PlayStation 2 (Emotion Engine MIPS R5900 + VU0/VU1 + GS) and PlayStation Portable (Allegrex MIPS32 + COP1 FPU + VFPU) static recompilation toolkits with clean-room C++20 virtual hardware runtimes.

## Included Toolkits
- **`ps2/` (`PS2Recomp-AutoToolkit`)**: Automated PS2 ELF/ISO static recompiler, Emotion Engine & VU0/VU1 lifter, GS OpenGL hardware renderer, IOP filesystem/memory card/WinSock2 networking runtime, and CMake build system.
- **`psp/` (`PSPRecomp-AutoToolkit`)**: Automated PSP `.cso`/`.iso`/`.elf` one-command static recompiler, `46,025+` named Sony NID resolver (`psp/data/nid_db.json`), Allegrex MIPS32/FPU/VFPU lifter, and Win32 VRAM/audio runtime.

## Native PlayStation Controller Support (All PS2 & PSP Games)
Both runtimes include built-in plug-and-play USB and Bluetooth HID support for **DualShock 3, DualShock 4, DualSense (PS5), and generic PlayStation controllers**, plus automatic XInput and Keyboard fallback across all recompiled **PS2 and PSP games**.

## Quick Start
```bash
# Run PSP automated end-to-end recompilation self-test
python psp/tests/run_self_test.py

# Recompile a user-supplied PSP CSO, ISO, or decrypted ELF
python psp/src/psp_recomp_pipeline.py path/to/game.cso build/my_psp_game

# Build & run PS2 virtual hardware & controller test suite
cmake -S ps2/ps2_cpp -B build/ps2 && cmake --build build/ps2
```

## Legal & Clean-Room Notice
This repository contains **no copyrighted Sony firmware, BIOS, or game assets**. Users must supply their own legally obtained software.
