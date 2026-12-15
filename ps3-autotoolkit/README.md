# PS3 Auto-Toolkit (`ps3-autotoolkit/`)

A Python pipeline that takes a PS3 game you own (a `.pkg`, an `.iso`, a `PS3_GAME` folder or an `EBOOT.BIN`) and sets up a C++ project for porting it by static recompilation with [ps3recomp](https://github.com/sp00nznet/ps3recomp). It gathers what a port needs from the game: its imports, system calls, SPU programs, shaders and PPU functions. It then runs ps3recomp's PPU lifter and writes a CMake project around the result.

![PS3 Auto-Toolkit window (Launch_PS3_Toolkit.bat): a finished run, with the tools found, the options and each step's result next to the log](../docs/images/ps3_toolkit.png)

## What it does today, and what it does not

The toolkit is a starting point for a port, not a finished one. Each stage below is a separate milestone; the later ones need work on the generated project.

| Stage | Status |
| :--- | :--- |
| Read the game: metadata, imports, LV2 syscalls, SPU programs, RSX shader microcode, trophies | Done by the pipeline; checked by the self-test on a synthetic EBOOT |
| Lift PPU code to C with ps3recomp's `ppu_lifter.py` | Done when the runtime submodule is present; without it, a fallback writes **empty** function bodies (a dispatch table only) |
| A CMake project around the lifted code | Written; `--build` configures and builds it and stops on any failure |
| Run game code | **Not yet.** The generated `main()` sets up input, audio and the function table, then exits without entering the game. Linking the generated project with the ps3recomp runtime and calling the game's entry point is the next step of a port |
| RSX shaders | The microcode is carved and listed, as comments, inside a generic pass-through shader (position transform; texture times vertex colour), compiled to SPIR-V when `glslangValidator` is installed. The game's shader logic is not translated |
| Online play | `--online psnr` writes the settings and launchers the ps3recomp runtime reads to reach a [re-psn](https://github.com/undecuple/re-psn) server (below). Whether a given game plays online depends on that game reaching its online code |

A green self-test means the pipeline ran end to end on synthetic input. It does not mean that a game builds, boots or plays.

## How it relates to ps3recomp

[ps3recomp](https://github.com/sp00nznet/ps3recomp) is the recompiler and runtime: the PPU lifter, the HLE modules for the PS3 system libraries, and the LV2 kernel layer. This toolkit is built around it and adds the steps before and after:

- reading a game in the forms it ships in (PKG, ISO, game folder, title updates, DLC) and staging its executable;
- scanning it for what a port must cover (NID imports, syscalls, SPU images, RSX shaders, trophies, PSARC archives) and writing those reports to `work/`;
- finding PPU functions and driving ps3recomp's lifter with them and with the import list;
- generating the CMake project, input/audio/RSX-audit sources, CI workflow and launcher manifest;
- online settings for re-psn, release packaging, and a window for all of it.

### Pinned version

`ps3-autotoolkit/runtime` is a git submodule pinned to ps3recomp commit [`e85647a3`](https://github.com/sp00nznet/ps3recomp/commit/e85647a33ce5f9391788f0e3f52ab395a7fe6a89) (2026-11-22). The toolkit reads its file formats and tools at that commit: `tools/ppu_lifter.py`, `tools/gen_imports.py`, `tools/elf_parser.py` and `runtime/syscalls/lv2_syscall_table.h`. Fetch it with:

```sh
git submodule update --init --depth 1 ps3-autotoolkit/runtime
```

To use a newer ps3recomp, move the pin (`git -C ps3-autotoolkit/runtime checkout <commit>`, then commit the submodule change). Run the self-test before you commit. A source ZIP from GitHub does not include the submodule.

## Quick start

```sh
# The self-test: builds a synthetic EBOOT and runs the whole pipeline on it. No game needed.
python ps3-autotoolkit/tests/run_self_test.py

# The window (Windows: Launch_PS3_Toolkit.bat)
sh ps3-autotoolkit/Launch_PS3_Toolkit.sh

# A game you own, from the command line
python ps3-autotoolkit/ps3_autotoolkit.py --input path/to/PS3_GAME --out out_ps3/my_game
```

Common options (see `--help` for all): `--update`, `--dlc` and `--rap` add title updates, DLC and licences; `--extract-assets` unpacks PSARC archives; `--build` builds the project; `--package-release` writes `dist/<TITLE_ID>_Windows_x64.zip`; `--online psnr` sets up online play.

## The steps

`ps3_autotoolkit.py` runs these in order and stops at the first that fails:

| Step | Writes |
| :--- | :--- |
| `01_ingest_decrypt.py` | Reads the input, applies updates, lists DLC, syncs `.rap` files and stages the executable as `work/elf/EBOOT.elf`. The toolkit includes no decryption tools or keys; give it your own decrypted program |
| `10_trophy_trp_extract.py` | Trophy files |
| `07_unpack_psarc.py` | PSARC contents (with `--extract-assets`) |
| `02_prx_nid_scan.py` | The import table: `work/prx_imports.json`, `work/EBOOT.imports.json` (for the lifter) and `src/hle_stubs.cpp`, with names from `databases/nids.json` |
| `08_lv2_syscall_scan.py` | The LV2 syscalls the code makes: `work/lv2_syscalls.json`, `src/lv2_syscall_stubs.cpp` |
| `03_spu_carver.py` | Embedded SPU ELF images: `work/spu/`, `src/spu_registry.cpp` (skip with `--skip-spu`) |
| `09_rsx_shader_scan.py` | RSX shader microcode, disassembled (see the table above) |
| `04_lift_and_patch.py` | PPU functions (`work/functions.json`) and the lifted code in `src/recomp/` |
| `12_rpcn_netcode_patch.py` | `src/ps3_rpcn_netcode.hpp` (a placeholder: it does not connect to RPCN) and an SPU thread pool header (skip with `--no-enable-rpcn`) |
| `05_scaffold_build.py` | `CMakeLists.txt`, `config.toml`, input, audio and audit sources, `recomp_manifest.json`, a CI workflow; with `--build`, the build |
| `13_np_online.py` | Online settings and launchers (with `--online psnr`) |
| `11_package_release.py` | The release zip (with `--package-release`) |
| `06_sanitize_tree.py` | Removes `work/` and local files from the project (with `--clean-public`) |

## The window

`Launch_PS3_Toolkit.bat` (Windows) or `Launch_PS3_Toolkit.sh` opens it. It has three pages:

- **New run**: the inputs and options, with a tooltip on each. It shows what the toolkit sees in the input (title ID, kind), and which tools it found (ps3recomp runtime, CMake, Ninja, a compiler, 7-Zip). While the pipeline runs, it shows each step's result and time next to the log. **Stop** ends the run and everything it started. **Copy command** gives the same run as a command line.
- **Projects**: one card per output folder, with the stages reached (scanned, lifted, built, packaged), what the scans found, and the last run.
- **Run history**: every run of a project, with its options, the step it failed at and the first error line. **Use these options** fills in a new run. **Copy agent prompt** copies a prompt for a coding agent: the run's options, the step it reached, the first error, the last log lines and the next milestone. No game files are included, and the options show which paths were given, not the paths themselves.

![Projects page: a card per project with its stages, counts and last run](../docs/images/ps3_projects.png)

![Run history page: three runs of one project, one failed at 05_scaffold_build.py with its first error line](../docs/images/ps3_history.png)

## Project status for scripts and coding agents

Every pipeline run, from the window or the command line, writes:

- `<project>/.recomp/runs/NNNN.json` and `NNNN.log`: the run's options, its planned steps, each step's exit code and time, and its output. The record is updated after each step, so a stopped or crashed run still shows how far it got.
- `<project>/AGENTS.md`: what the project is, the stage it has reached, its layout, and the next milestone, for a coding agent working in that folder. A file you edited yourself (without the first marker line) is left alone.
- An entry in the list of known projects, in your settings folder (`%APPDATA%\PSRecomp-AutoToolkits` on Windows, `~/Library/Application Support/PSRecomp-AutoToolkits` on macOS, `~/.config/PSRecomp-AutoToolkits` on Linux). It is never written to the repository.

`--clean-public` removes `.recomp/` and leaves out `AGENTS.md`, since both hold local paths.

The same data, as JSON:

```sh
python ps3-autotoolkit/ps3_project.py list --json            # projects on this computer
python ps3-autotoolkit/ps3_project.py show PROJECT --json    # stages, counts, last run
python ps3-autotoolkit/ps3_project.py runs PROJECT --json    # the run history
python ps3-autotoolkit/ps3_project.py prompt PROJECT [--run N]   # the agent prompt
python ps3-autotoolkit/ps3_project.py detect INPUT --json     # what the toolkit sees in an input
python ps3-autotoolkit/ps3_project.py preflight --json       # which tools it finds
```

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

## Legal

This toolkit contains no Sony firmware, keys or game files. Use it only with games you own and are entitled to use, and keep game files, keys and decrypted binaries out of issues and commits.
