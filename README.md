# PSRecomp-AutoToolkits (PS1 • PSP • PS Vita • PS2 • PS3 • PS4 • PS5)

A unified C++20 and Python static recompilation and binary re-linking monorepo covering **all seven PlayStation architectures** under one consistent `01`–`12` pipeline and universal auto-detect launcher (`Launch_RecompStudio.bat`).

## Supported PlayStation Platforms

| Console | Toolkit Folder | Target CPU / GPU | Key Features |
| :--- | :--- | :--- | :--- |
| **PS1 (PSX)** | `psx-autotoolkit/` | MIPS I `R3000A` + `COP2` GTE | Recursive-descent CFG, **PGXP sub-pixel vertex precision**, 16:9 widescreen scaling, HLE BIOS (`A0`/`B0`/`C0`) |
| **PSP** | `psp/` | MIPS `Allegrex` + VFPU + GE | End-to-end static lifter + `BaiserPortableGE` rendering pipeline |
| **PS Vita** | `psvita-autotoolkit/` | ARMv7-A + NEON + `SceGxm` | VPK/FSELF ingest, ARM/NEON -> SSE/AVX2 SIMD lifting, AOT `.gxp` -> Vulkan SPIR-V shaders, Touch & Gyro mapping |
| **PS2** | `ps2/` | MIPS `Emotion Engine` + VU0/VU1 + GS | Virtual hardware & controller runtime (`ps2_cpp`) |
| **PS3** | `ps3-autotoolkit/` | Cell BE (`PPU` + 6x `SPU`) + RSX | `.opd` + Recursive-descent PPU CFG + switch solver, **SPU-to-SSE/AVX2 SIMD lifter**, **AOT RSX Cg -> Vulkan SPIR-V**, NID/LV2/PSARC/Trophy pipeline |
| **PS4** | `ps4-autotoolkit/` | AMD Jaguar (`x86-64`) + GNM/GCN | SELF/ELF x86-64 binary re-linker, Orbis 64-bit NID & syscall patching, **AOT GCN -> Vulkan SPIR-V** |
| **PS5** | `ps5-autotoolkit/` | AMD Zen 2 (`x86-64`) + AGC/RDNA2 | Prospero SELF/ELF re-linker, **AOT RDNA2 -> Vulkan 1.3 SPIR-V**, DualSense adaptive triggers & haptics runtime |

## Quick Start

1. Double-click **`Launch_RecompStudio.bat`** (or run `python recomp_studio.py`).
2. Select any PlayStation game image, package, or executable—**RecompStudio** automatically detects the console generation and runs the matching pipeline.
3. Enable **Auto-Build CMake** to generate a standalone native C++20 executable.

## Netplay Across PSP, PS Vita, PS3, PS4 & PS5 (`common/recomp_netplay.hpp`)
* **PSP & PS Vita (`sceNetAdhoc*`):** Non-blocking 802.11 Ad-Hoc WLAN frame tunneling over UDP (`ports 3658 / 3659`).
* **PS3 (`cellNp*` / `sceNp*`):** Direct **RPCN** matchmaking (`np.rpcs3.net:3657`) and UDP P2P relay (`port 3660`).
* **PS4 & PS5 (`libSceNpMatching2` / `libSceNet`):** Orbis & Prospero PSN session hooks with UDP P2P room bridging (`ports 3661 / 3662`).
