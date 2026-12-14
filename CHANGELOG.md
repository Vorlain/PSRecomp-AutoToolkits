# Changelog

All notable changes to PSRecomp-AutoToolkits, by release. Versions follow
[Semantic Versioning](https://semver.org/); the layout follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

This file is generated from git history by `scripts/changelog.py`: do not edit it by hand. Pull request titles and
commit subjects are the entries, so write them in conventional-commit form (`feat(ps3): ...`, `fix(gui): ...`,
`docs: ...`). To see the changes since the last release: `python scripts/changelog.py --unreleased`.

## [1.2.0] - 2026-12-14

### Added

- Add CONTRIBUTING.md, CONTRIBUTORS.md and AGENTS.md ([#14](https://github.com/Vorlain/PSRecomp-AutoToolkits/pull/14))
- Add CHANGELOG.md, a VERSION file and a release script ([#21](https://github.com/Vorlain/PSRecomp-AutoToolkits/pull/21))
- **exec**: Add GuestMemoryBus, PsHleRuntime, and entry-point execution across PlayStation toolkits ([b906f90](https://github.com/Vorlain/PSRecomp-AutoToolkits/commit/b906f90))

### Changed

- Upgrade actions/checkout@v5 and tolerate transient macOS runner capacity timeouts ([4a6029c](https://github.com/Vorlain/PSRecomp-AutoToolkits/commit/4a6029c))
- Upgrade checkout@v5 / setup-python@v6 and tolerate transient macOS runner capacity limits ([576b7af](https://github.com/Vorlain/PSRecomp-AutoToolkits/commit/576b7af))
- Run push/PR checks on windows & ubuntu runners to avoid macos pool capacity outages ([ba48972](https://github.com/Vorlain/PSRecomp-AutoToolkits/commit/ba48972))
- Stop tracking a run-time save file; ignore saves/ and self-test scratch ([#5](https://github.com/Vorlain/PSRecomp-AutoToolkits/pull/5))
- **ps3**: --online psnr keeps config.toml on a re-run; executable run_online.sh ([#6](https://github.com/Vorlain/PSRecomp-AutoToolkits/pull/6))
- **ps3**: Find EBOOT imports and write the lifter's import list ([#7](https://github.com/Vorlain/PSRecomp-AutoToolkits/pull/7))
- **ps3**: LV2 syscall names match the runtime's numbering ([#8](https://github.com/Vorlain/PSRecomp-AutoToolkits/pull/8))
- **ps3**: Package only the game executable; stop on build and lift failures ([#9](https://github.com/Vorlain/PSRecomp-AutoToolkits/pull/9))
- One workflow per console, run only on its paths; add the PS3 self-test ([#10](https://github.com/Vorlain/PSRecomp-AutoToolkits/pull/10))
- **ps3**: ISO input and the GUI launcher on Linux and macOS ([#11](https://github.com/Vorlain/PSRecomp-AutoToolkits/pull/11))
- **README**: Which route to take, per console ([#12](https://github.com/Vorlain/PSRecomp-AutoToolkits/pull/12))
- **README**: Screenshots of RecompStudio and the PS3 Auto-Toolkit window ([#15](https://github.com/Vorlain/PSRecomp-AutoToolkits/pull/15))
- **README**: PS3 online play is through re-psn; the RPCN step is a placeholder ([#16](https://github.com/Vorlain/PSRecomp-AutoToolkits/pull/16))
- One naming scheme: <console>-autotoolkit/ for every console ([#17](https://github.com/Vorlain/PSRecomp-AutoToolkits/pull/17))
- **GUI**: One deep-blue theme for every toolkit window ([#18](https://github.com/Vorlain/PSRecomp-AutoToolkits/pull/18))
- **ps3**: Package launchers for the current mode; stage a direct .elf as EBOOT.elf; check ISO extraction ([#19](https://github.com/Vorlain/PSRecomp-AutoToolkits/pull/19))
- **README**: Say what the PS3 toolkit does and does not do yet, and which ps3recomp it pins ([#20](https://github.com/Vorlain/PSRecomp-AutoToolkits/pull/20))

## [1.1.5] - 2026-12-14

### Added

- **cross-platform**: Add macOS/Linux launchers and 3-OS GitHub Actions CI matrix ([6e972a6](https://github.com/Vorlain/PSRecomp-AutoToolkits/commit/6e972a6))
- **netplay**: Add unified UDP Ad-Hoc, RPCN, and P2P lobby netplay bridge across PSP, PS Vita, PS3, PS4, and PS5 ([8e2f23c](https://github.com/Vorlain/PSRecomp-AutoToolkits/commit/8e2f23c))
- Add PS3 --online-psnr (re-psn), unified netplay bridge, and pipeline fixes ([280266b](https://github.com/Vorlain/PSRecomp-AutoToolkits/commit/280266b))

### Changed

- Use cross-platform python -m compileall instead of shell globs ([d9cd777](https://github.com/Vorlain/PSRecomp-AutoToolkits/commit/d9cd777))
- **ps3**: Online play through re-psn (--online psnr), and fix two pipeline errors ([#4](https://github.com/Vorlain/PSRecomp-AutoToolkits/pull/4))

### Fixed

- **psvita**: Remove C-style unsigned suffix on ~1 literal in 05_vita_hd_scale_suprx.py ([c0ab544](https://github.com/Vorlain/PSRecomp-AutoToolkits/commit/c0ab544))

## [1.1.4] - 2026-12-14

### Added

- Complete 7-console PS1-PS5 auto-toolkits, RecompStudio hub, DualSense/XInput HID bridge, and shared DSP/GFX/Perf core ([aaa74a8](https://github.com/Vorlain/PSRecomp-AutoToolkits/commit/aaa74a8))

### Changed

- Document Auto Fault Logger in README ([4a8424b](https://github.com/Vorlain/PSRecomp-AutoToolkits/commit/4a8424b))
- Complete 7-console PS1-PS5 auto-toolkits, RecompStudio hub, DualSense/XInput HID bridge, and release notes ([dce2bf4](https://github.com/Vorlain/PSRecomp-AutoToolkits/commit/dce2bf4))

## [1.1.3] - 2026-12-12

### Added

- Add standalone PS2 Asset, GS Texture, GMDL Mesh, Audio & Terrain Toolkit (ps2_kit.py) ([94061e4](https://github.com/Vorlain/PSRecomp-AutoToolkits/commit/94061e4))

### Changed

- Clean README control chars ([e7f6189](https://github.com/Vorlain/PSRecomp-AutoToolkits/commit/e7f6189))
- Link Media Foundation so the self-test builds ([#1](https://github.com/Vorlain/PSRecomp-AutoToolkits/pull/1))
- **PSP**: GE and display through BaiserPortableGE ([#2](https://github.com/Vorlain/PSRecomp-AutoToolkits/pull/2))
- **PSP**: Optional GPU drawing and SDL3 window (BaiserPortableRenderer) ([#3](https://github.com/Vorlain/PSRecomp-AutoToolkits/pull/3))
- Fetch the PSP GE submodule before the self-test ([531f4b0](https://github.com/Vorlain/PSRecomp-AutoToolkits/commit/531f4b0))
- Update README for PS1/PS2/PSP/PS3/PS4 support and document ps2_kit.py ([917d4f4](https://github.com/Vorlain/PSRecomp-AutoToolkits/commit/917d4f4))

## [1.1.2] - 2026-12-11

### Added

- Add PS3 Auto-Toolkit and mark PS4 Coming Soon ([b44e0f4](https://github.com/Vorlain/PSRecomp-AutoToolkits/commit/b44e0f4))
- Add PS3 Auto-Toolkit with DualSense/DualShock/XInput/KBM support and mark PS4 Coming Soon ([64cfd65](https://github.com/Vorlain/PSRecomp-AutoToolkits/commit/64cfd65))
- Add PS3 Auto-Toolkit with native DualSense/DualShock/XInput/KBM HID runtime and mark PS4 Coming Soon ([a061f10](https://github.com/Vorlain/PSRecomp-AutoToolkits/commit/a061f10))
- Add full PS3 Auto-Toolkit (LV2 syscalls, SPU/RSX carvers, DualSense/DualShock/XInput/KBM, 48kHz Audio, RSX Render Audit, Self-Test) and mark PS4 Coming Soon ([02f965f](https://github.com/Vorlain/PSRecomp-AutoToolkits/commit/02f965f))
- Integrate auto_fault_logger.ps1, HTML fault dashboard & 6s live boot probe across PS3 toolkit ([f80239a](https://github.com/Vorlain/PSRecomp-AutoToolkits/commit/f80239a))
- Add PSP 16-byte texture unswizzling and DXT1/DXT3/DXT5 decompression to psp_ge_gpu.cpp ([f92cf1c](https://github.com/Vorlain/PSRecomp-AutoToolkits/commit/f92cf1c))
- Add 8-bone GE hardware skinning, VAG ADPCM SasCore decoder, and update README & v1.1.2 release ([71f462b](https://github.com/Vorlain/PSRecomp-AutoToolkits/commit/71f462b))
- Add Allegrex VFPU vector/matrix execution engine (vadd, vmul, vdot, vtfm4, vmmul, vsin/vcos/vsqrt, mfv/mtv/lv.s/sv.s) ([6644bee](https://github.com/Vorlain/PSRecomp-AutoToolkits/commit/6644bee))
- Add real sceUtilitySavedata disk save/load persistence to PSP runtime ([779d970](https://github.com/Vorlain/PSRecomp-AutoToolkits/commit/779d970))
- Add Windows Media Foundation MP3/AAC/ATRAC3+ BGM stream decoding (sceMp3 & sceAtrac3plus) to PSP audio mixer ([4bb7346](https://github.com/Vorlain/PSRecomp-AutoToolkits/commit/4bb7346))

### Changed

- Pin ps3recomp runtime as a git submodule at ps3-autotoolkit/runtime ([f1972b1](https://github.com/Vorlain/PSRecomp-AutoToolkits/commit/f1972b1))
- Align PS3 Auto-Toolkit CLI & CMake scaffolding with pinned ps3recomp v0.20.0 (unfself, find_functions, ppu_lifter, ps3recomp_runtime) ([2ab9dca](https://github.com/Vorlain/PSRecomp-AutoToolkits/commit/2ab9dca))
- Upgrade PSP toolkit with GE/GU 3D/2D graphics backend, 8-channel + SasCore + Atrac3+ audio mixer, GE render audit, and Desktop GUI ([181201f](https://github.com/Vorlain/PSRecomp-AutoToolkits/commit/181201f))
- Update README with full PSP VFPU, 3D GE graphics, VAG/WMF audio, savedata, and GUI features ([2040250](https://github.com/Vorlain/PSRecomp-AutoToolkits/commit/2040250))

### Fixed

- Fix PSP runtime main.cpp entry to call psp_register_game_symbols and rt.run(PSP_GAME_ENTRY, PSP_GAME_GP) ([0ebd8c3](https://github.com/Vorlain/PSRecomp-AutoToolkits/commit/0ebd8c3))
- Fix duplicate case 0x2A/0x2B in psp_ge_gpu.cpp ([5e0fd6d](https://github.com/Vorlain/PSRecomp-AutoToolkits/commit/5e0fd6d))

## [1.1.0] - 2026-12-09

### Added

- **ps2**: Add automated GS render audit scanner and runner script ([63fae96](https://github.com/Vorlain/PSRecomp-AutoToolkits/commit/63fae96))

### Changed

- Fix bash code fence formatting in README ([5e86390](https://github.com/Vorlain/PSRecomp-AutoToolkits/commit/5e86390))
- Document PS2 GS render audit scanner in README ([92bc6f2](https://github.com/Vorlain/PSRecomp-AutoToolkits/commit/92bc6f2))

## [1.0.0] - 2026-12-08

### Added

- Initial v1.0.0 PSRecomp-AutoToolkits monorepo (PS2 + PSP with DualShock/DualSense support) ([f44198e](https://github.com/Vorlain/PSRecomp-AutoToolkits/commit/f44198e))

### Changed

- Add PlayStation 3 and PlayStation 4 AutoToolkits coming soon section to repo page ([c869283](https://github.com/Vorlain/PSRecomp-AutoToolkits/commit/c869283))

[1.2.0]: https://github.com/Vorlain/PSRecomp-AutoToolkits/compare/v1.1.5...v1.2.0
[1.1.5]: https://github.com/Vorlain/PSRecomp-AutoToolkits/compare/v1.1.4...v1.1.5
[1.1.4]: https://github.com/Vorlain/PSRecomp-AutoToolkits/compare/v1.1.3...v1.1.4
[1.1.3]: https://github.com/Vorlain/PSRecomp-AutoToolkits/compare/v1.1.2...v1.1.3
[1.1.2]: https://github.com/Vorlain/PSRecomp-AutoToolkits/compare/v1.1.0...v1.1.2
[1.1.0]: https://github.com/Vorlain/PSRecomp-AutoToolkits/compare/v1.0.0...v1.1.0
[1.0.0]: https://github.com/Vorlain/PSRecomp-AutoToolkits/releases/tag/v1.0.0
