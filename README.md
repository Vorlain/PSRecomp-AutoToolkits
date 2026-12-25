# PSRecomp-AutoToolkits (PS1 • PSP • PS Vita • PS2 • PS3 • PS4 • PS5)

A unified C++20 and Python static recompilation and binary re-linking monorepo covering **all seven PlayStation architectures** under one consistent `01`–`12` pipeline and universal auto-detect launcher (`Launch_RecompStudio.bat`).

## Supported PlayStation Platforms

| Console | Toolkit Folder | Target CPU / GPU | Key Features |
| :--- | :--- | :--- | :--- |
| **PS1 (PSX)** | `psx-autotoolkit/` | MIPS I `R3000A` + `COP2` GTE | Recursive-descent CFG, **PGXP sub-pixel vertex precision**, 16:9 widescreen scaling, HLE BIOS (`A0`/`B0`/`C0`) |
| **PSP** | `psp-autotoolkit/` | MIPS `Allegrex` + VFPU + GE | End-to-end static lifter + `BaiserPortableGE` rendering pipeline |
| **PS Vita** | `psvita-autotoolkit/` | ARMv7-A + NEON + `SceGxm` | VPK/FSELF ingest, ARM/NEON -> SSE/AVX2 SIMD lifting, AOT `.gxp` -> Vulkan SPIR-V shaders, Touch & Gyro mapping |
| **PS2** | `ps2-autotoolkit/` | MIPS `Emotion Engine` + VU0/VU1 + GS | Virtual hardware & controller runtime (`ps2_cpp`) |
| **PS3** | `ps3-autotoolkit/` | Cell BE (`PPU` + 6x `SPU`) + RSX | PPU function discovery and lifting with [ps3recomp](https://github.com/sp00nznet/ps3recomp), SPU image carving, RSX shader microcode carving, NID/LV2/PSARC/trophy scans, re-psn online settings ([status](ps3-autotoolkit/README.md#what-it-does-today-and-what-it-does-not)) |
| **PS4** | `ps4-autotoolkit/` | AMD Jaguar (`x86-64`) + GNM/GCN | SELF/ELF x86-64 binary re-linker, Orbis 64-bit NID & syscall patching, **AOT GCN -> Vulkan SPIR-V** |
| **PS5** | `ps5-autotoolkit/` | AMD Zen 2 (`x86-64`) + AGC/RDNA2 | Prospero SELF/ELF re-linker, **AOT RDNA2 -> Vulkan 1.3 SPIR-V**, DualSense adaptive triggers & haptics runtime |

Generated code, a successful build, a game that boots and a game that plays are separate milestones. Each console's README says which of them its toolkit reaches today.

## Quick Start

![RecompStudio window: game file or folder, detected console, Auto-Build CMake Output, output project directory](docs/images/recomp_studio.png)

1. Double-click **`Launch_RecompStudio.bat`** (Windows), or run `./launch_recomp_studio.sh` (Linux) or `Launch_RecompStudio.command` (macOS). With no arguments, `recomp_studio.py` opens its window (Python with Tkinter).
2. Select any PlayStation game image, package, or executable—**RecompStudio** automatically detects the console generation and runs the matching pipeline.
3. Enable **Auto-Build CMake** to generate a standalone native C++20 executable.

## Which Route to Take

There are two ways in. **RecompStudio** (`recomp_studio.py`) takes a game file or folder, guesses the console and runs that console's toolkit. Each console's **own toolkit** can also be run directly; every one takes `-i`/`-o` and lists its options with `--help`.

RecompStudio guesses the console from a title ID in the name (for example `BLUS12345` for PS3), then from the folder's contents (`PS3_GAME`, `sce_sys/param.sfo`, `PSP_GAME`, `SYSTEM.CNF`), then from the file's first bytes. When nothing matches it picks PS3. Pick the console yourself with `--console` on the command line or the drop-down in the window.

| Console | Through RecompStudio | Own toolkit (command line) | Own window | Input |
| :--- | :--- | :--- | :--- | :--- |
| PS1 (PSX) | Yes | `python psx-autotoolkit/psx_autotoolkit.py -i GAME -o OUT` | `psx-autotoolkit/Launch_PSX_Toolkit.bat` | PS-X `.exe`, `.bin`, `.cue` or `.iso` |
| PSP | Yes | `python psp-autotoolkit/psp_autotoolkit.py -i GAME -o OUT` (always builds; needs `g++`) | `psp-autotoolkit/Launch_PSP_Toolkit.bat` | `.cso`, `.iso` or decrypted `.elf` |
| PS Vita | Yes | `python psvita-autotoolkit/psvita_autotoolkit.py -i GAME -o OUT` | `psvita-autotoolkit/Launch_PSVita_Toolkit.bat` | `.vpk`, decrypted game folder or `eboot.bin` |
| PS2 | Yes | `python ps2-autotoolkit/ps2_autotoolkit.py -i GAME -o OUT`, then `ps2-autotoolkit/Launch_PS2Recomp.bat OUT` to boot and refine the built project | (none) | `.iso` or `SLUS_*` ELF |
| PS3 | Yes | `python ps3-autotoolkit/ps3_autotoolkit.py -i GAME -o OUT` | `ps3-autotoolkit/Launch_PS3_Toolkit.bat` | `PS3_GAME` folder, `.iso`, `.pkg` or `EBOOT.BIN` |
| PS4 | Yes | `python ps4-autotoolkit/ps4_autotoolkit.py -i GAME -o OUT` | `ps4-autotoolkit/Launch_PS4_Toolkit.bat` | `.pkg`, unpacked folder or `eboot.bin` |
| PS5 | Yes | `python ps5-autotoolkit/ps5_autotoolkit.py -i GAME -o OUT` | `ps5-autotoolkit/Launch_PS5_Toolkit.bat` | `.pkg`, unpacked folder or `eboot.bin` |

Each route writes a C++ project into `OUT`. `--build` (RecompStudio's **Auto-Build CMake** box) also configures and builds it with CMake. You supply the game files yourself; nothing from Sony is included. Per-console details: [`ps2-autotoolkit/README.md`](ps2-autotoolkit/README.md), [`ps3-autotoolkit/README.md`](ps3-autotoolkit/README.md).

The toolkits are Python and also run on Linux and macOS. Each `Launch_<Console>_Toolkit.bat` has a `Launch_<Console>_Toolkit.sh` next to it for Linux and macOS.

## Netplay Across PSP, PS Vita, PS3, PS4 & PS5 (`common/recomp_netplay.hpp`)
* **PSP & PS Vita (`sceNetAdhoc*`):** Non-blocking 802.11 Ad-Hoc WLAN frame tunneling over UDP (`ports 3658 / 3659`).
* **PS3 (`cellNp*` / `sceNp*`):** Online play through a [re-psn](https://github.com/undecuple/re-psn) server with `--online psnr`: the ps3recomp runtime answers the title's NP calls (sign-in, Matching2 rooms, signaling) through it (see [`ps3-autotoolkit/README.md`](ps3-autotoolkit/README.md#ps3-online-play-through-re-psn---online-psnr)). Step 12 (`--enable-rpcn`, on by default) writes `ps3_rpcn_netcode.hpp` with an RPCN host (`np.rpcs3.net:3657`), but its `ps3_rpcn_connect()` only prints a message and returns 0: it does not connect to RPCN. `recomp_netplay.hpp` sets aside UDP port 3660 for PS3 P2P.
* **PS4 & PS5 (`libSceNpMatching2` / `libSceNet`):** Orbis & Prospero PSN session hooks with UDP P2P room bridging (`ports 3661 / 3662`).

## Support
[![PayPal](https://shields.io)](https://paypal.me/DurstTerr)
