## PSRecomp-AutoToolkits v1.1.4 — Complete 7-Console PlayStation Static Recompilation Suite

This release expands **PSRecomp-AutoToolkits** into a unified **PS1–PS5** static recompilation and binary re-linking monorepo powered by a shared C++20 runtime core and universal auto-detect launcher.

### Highlights & New Additions
* **Universal RecompStudio Hub (`Launch_RecompStudio.bat` / `recomp_studio.py`):** Auto-detects any PS1, PSP, PS Vita, PS2, PS3, PS4, or PS5 file/folder by magic bytes and headers and launches the matching pipeline.
* **Unified Controller & DualSense Feature Bridge (`common/recomp_input.hpp` & `common/recomp_sony_hid.hpp`):** Plug-and-play **XInput** plus native USB/Bluetooth **DualShock 4** and **DualSense / DualSense Edge** raw HID support (L2/R2 Adaptive Triggers, dual-actuator haptics, RGB Lightbar, 2-point capacitive touchpad, and 6-axis IMU).
* **Shared Graphics, Audio, & Performance Engine (`common/`):**
  * `recomp_gfx_upscaler.hpp`: RCAS-style spatial edge-adaptive sharpening (`240p`/`544p`/`720p` -> `4K`) + 64-bit FNV-1a VRAM texture hashing for HD texture packs.
  * `recomp_audio_dsp.hpp`: Wait-free stereo PCM ring buffer with Schroeder comb reverb and headphone HRTF crossfeed.
  * `recomp_perf.hpp`: Sub-millisecond hybrid sleep + `_mm_pause()` frame pacer for stutter-free 60/120/240 FPS.
  * `recomp_profiler.py`: Iterative runtime trace-feedback loop & HTML coverage reporter.
* **PS1 (`psx-autotoolkit`):** MIPS I `R3000A` + `COP2` GTE C++20 lifter with **PGXP sub-pixel vertex precision**, **16:9 widescreen matrix scaling**, **CD-ROM XA-ADPCM -> WAV audio extractor**, and **60 FPS VSync patcher**.
* **PS Vita (`psvita-autotoolkit`):** VPK/FSELF ingest, ARMv7 + 128-bit NEON -> SSE/AVX2 SIMD lifter, AOT `SceGxm` `.gxp` -> Vulkan SPIR-V shader compiler, **2x–4x HD resolution scaler**, `.suprx` static module linker, and Touch/Gyro mapping.
* **PS3 (`ps3-autotoolkit`):** Upgraded with recursive-descent PPU CFG + switch-table solver, **Cell SPU-to-SSE/AVX2 SIMD static lifter**, **AOT RSX Cg -> Vulkan SPIR-V shader compiler**, **RPCN online netcode auto-hook (`12_rpcn_netcode_patch.py`)**, and lock-free 6-SPU worker pool.
* **PS4 (`ps4-autotoolkit`) & PS5 (`ps5-autotoolkit`):** Orbis & Prospero x86-64 SELF/ELF binary re-linkers, 64-bit NID & syscall patchers, AOT GNM/GCN & AGC/RDNA2 Vulkan 1.3 SPIR-V shader compilers, **Trophy Toast JSON Bridge**, and **60/120 FPS `sceVideoOutSetFlipRate` patchers**.
