# Changelog

All notable changes to PSRecomp-AutoToolkits. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow [Semantic Versioning](https://semver.org/). Each pull request adds a line under **Unreleased**; `scripts/bump_version.py` turns that section into a release (see `RELEASING.md`). The sections from 1.0.0 to 1.1.5 were written afterwards from the tagged trees and the GitHub releases.

## [Unreleased]

### Changed
- Every console's toolkit is now `<console>-autotoolkit/`: `psp/` became `psp-autotoolkit/`, `ps2/` became `ps2-autotoolkit/`, and `psx/` moved to `psx-autotoolkit/runtime/`. Existing clones need `git submodule sync && git submodule update --init` after pulling (#17).
- One deep-blue theme for every toolkit window, shared in `common/recomp_theme.py`; the PS3 window's default output folder is now `ps3-autotoolkit/out_ps3` instead of a fixed `D:\` path (#18).
- CI runs one workflow per console, each only when that console's files change, and runs the PS3 self-test (#10).
- PS3: LV2 syscall names follow the ps3recomp runtime's numbering (#8).
- README: a route table per console (#12), screenshots (#15), PS3 online play described as it works (#16), and a PS3 README that says what the toolkit does and does not do yet and which ps3recomp it pins (#20).

### Added
- PSP and PS2 entry points (`psp_autotoolkit.py`, `ps2_autotoolkit.py`) with `-i`/`-o`/`--build`, so RecompStudio's PSP and PS2 routes run (#17).
- `Launch_<Console>_Toolkit.sh` launchers for Linux and macOS next to every `.bat` (#11, #17).
- PS3: ISO input on Linux and macOS (`7z`, `7zz`, `7za`) (#11).
- `CONTRIBUTING.md`, `CONTRIBUTORS.md` and `AGENTS.md` (#14).
- This changelog, a `VERSION` file, `recomp_studio.py --version`, `scripts/bump_version.py` and `RELEASING.md`.

### Fixed
- PS3: the import scan read the import table at the wrong offsets and found nothing; it now writes `work/EBOOT.imports.json` for the lifter's `--hle-stubs` (#7).
- PS3: a re-run of `--online psnr` now keeps the rest of `config.toml`; `run_online.sh` is executable, and only `run_online.bat` goes into the Windows zip (#6).
- PS3: the release zip held CMake's probe programs; `--build` now builds Release and stops on configure, build or lift failures (#9).
- PS3: the zip held a stale `run_online.bat` after a run without `--online`; a directly given `.elf` is staged as `EBOOT.elf`; a failed ISO extraction stops the run; the dashboard probes the executable the manifest names (#19).
- `saves/` and the self-test scratch folders are ignored (#5).

## [1.1.5] - 2026-12-14

### Added
- PS3: online play through a re-psn server, `--online psnr` (#4).
- `common/recomp_netplay.hpp`, a UDP netplay helper shared by the consoles.
- Linux and macOS launchers for RecompStudio (`launch_recomp_studio.sh`, `Launch_RecompStudio.command`).

### Fixed
- PS3: sorting mixed hex-string and integer function addresses in `04_lift_and_patch.py`; `_inject_common_input()` defined before use in `05_scaffold_build.py` (#4).
- PS Vita: a C-style literal in `05_vita_hd_scale_suprx.py`.
- CI: the syntax check uses `python -m compileall`.

## [1.1.4] - 2026-12-14

### Added
- Toolkits for PS1 (`psx-autotoolkit/`), PS Vita, PS4 and PS5, and RecompStudio (`recomp_studio.py`), which detects the console of a game file or folder and runs its toolkit.
- Shared headers in `common/`: controller input, DualSense features, upscaling, audio DSP, frame pacing, and a profiler.

## [1.1.3] - 2026-12-12

### Added
- PS2 asset toolkit (`ps2/tools/ps2_kit.py`): ISO archives, GS textures, model geometry, terrain and VAG audio.
- PSP: GE and display through BaiserPortableGE (#2), optional GPU drawing and SDL3 window through BaiserPortableRenderer (#3), Media Foundation linked for the self-test (#1).

## [1.1.2] - 2026-12-11

### Added
- The PS3 toolkit (`ps3-autotoolkit/`) and its window.
- `recomp_fault_dashboard.py`: audits a generated project, runs a short boot probe and writes an HTML fault dashboard.

## [1.1.0] - 2026-12-09

### Added
- PS2: a GS render audit scanner and its runner script.

## [1.0.0] - 2026-12-08

### Added
- First release: the PS2 and PSP toolkits, with controller support, the PS2 auto fault logger and self-tests.

[Unreleased]: https://github.com/Vorlain/PSRecomp-AutoToolkits/compare/v1.1.5...HEAD
[1.1.5]: https://github.com/Vorlain/PSRecomp-AutoToolkits/compare/v1.1.4...v1.1.5
[1.1.4]: https://github.com/Vorlain/PSRecomp-AutoToolkits/compare/v1.1.3...v1.1.4
[1.1.3]: https://github.com/Vorlain/PSRecomp-AutoToolkits/compare/v1.1.2...v1.1.3
[1.1.2]: https://github.com/Vorlain/PSRecomp-AutoToolkits/compare/v1.1.0...v1.1.2
[1.1.0]: https://github.com/Vorlain/PSRecomp-AutoToolkits/compare/v1.0.0...v1.1.0
[1.0.0]: https://github.com/Vorlain/PSRecomp-AutoToolkits/releases/tag/v1.0.0
