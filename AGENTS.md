# Notes for coding agents

Read `README.md` (routes per console) and `CONTRIBUTING.md` (tests, pull requests) first. This file adds what an automated contributor most often gets wrong here.

## Layout

- `recomp_studio.py`: GUI and CLI router; detects the console and runs that console's toolkit with `-i`/`-o`/`--build`.
- `<console>-autotoolkit/` (PS1 `psx-`, PS Vita `psvita-`, PS3 `ps3-`, PS4 `ps4-`, PS5 `ps5-`): `<console>_autotoolkit.py` runs numbered steps in `scripts/` (`01_...`, `02_...`) and writes a C++ project from `templates/`.
- `psp/` and `ps2/` have their own layouts (see the README's route table).
- `common/`: headers shared by the generated projects (input, audio, netplay, tracing).
- `ps3-autotoolkit/runtime`: the [ps3recomp](https://github.com/sp00nznet/ps3recomp) runtime and lifter, a git submodule. Read it for the formats the PS3 steps must match (for example `tools/elf_parser.py`, `tools/gen_imports.py`, `runtime/syscalls/lv2_syscall_table.h`). Do not edit it here.

## Rules

- Never add or fetch Sony firmware, keys, `.rap` files, game files or decrypted game binaries, and never write code whose purpose is to obtain them. Tests build synthetic inputs.
- Keep Python compatible with 3.11 (CI's version) and with Windows paths; use `pathlib` and `sys.executable`, not a hard-coded `python`.
- A pipeline step that fails exits non-zero; `ps3_autotoolkit.py` stops on the first failing step. Do not hide failures with `check=False` without reporting them.
- Keep each file's byte-order mark and line endings. Edit with `newline=""` in Python, or the equivalent.
- Change the smallest set of files that fixes the problem. Folder renames and cross-console refactors need an issue first.

## Before you push

```bash
python -m compileall -q .
python ps3-autotoolkit/tests/run_self_test.py        # if ps3-autotoolkit/ changed
```

Run the other consoles' checks from the table in `CONTRIBUTING.md` when you change them. Report what you ran in the pull request.
