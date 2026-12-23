# Contributing

Pull requests are welcome: bug fixes, tests, documentation and new pipeline steps. For a large change, such as a new console or a rename across the tree, open an issue first so the layout can be agreed.

## What may not go into the repository

No Sony firmware, BIOS images, keys, `.rap` files, game files, or binaries decrypted or extracted from games. Tests use small synthetic inputs built by the test itself (see `ps3-autotoolkit/tests/run_self_test.py`). Keep generated projects and run-time files out of commits; `.gitignore` covers `build/`, `dist/`, `out_*/`, `_local_tests/` and `saves/`.

## Getting the code

```bash
git clone https://github.com/Vorlain/PSRecomp-AutoToolkits.git
cd PSRecomp-AutoToolkits
git submodule update --init --depth 1   # ps3recomp runtime and the PSP renderers
```

The PS3 tests need `ps3-autotoolkit/runtime`. The PSP tests need `psp-autotoolkit/external/`.

## Tests

CI runs Python 3.11 on Windows and Ubuntu. Run the checks for the part you changed:

| Change | Command | Runs on |
| :--- | :--- | :--- |
| Any Python file | `python -m compileall -q .` | any |
| `ps3-autotoolkit/` | `python ps3-autotoolkit/tests/run_self_test.py` | Windows, Linux |
| PS1, PS Vita, PS4, PS5 toolkits | the end-to-end commands in `.github/workflows/psx.yml`, `psvita.yml`, `ps4.yml`, `ps5.yml` | Windows, Linux |
| `psp-autotoolkit/` | `python psp-autotoolkit/tests/run_self_test.py`, `python psp-autotoolkit/tests/run_insn_test.py` and `python psp-autotoolkit/tests/run_ge_test.py` (need `g++`) | Windows (the runtime uses `windows.h`) |
| `ps2-autotoolkit/ps2_cpp/` | `cmake -S ps2-autotoolkit/ps2_cpp -B build/ps2 && cmake --build build/ps2` | Windows (the runtime includes `windows.h`) |

A fix should come with a test that fails without it, where the toolkit has a test to extend. In the pull request, say what you ran and on which system, and what you could not test.

CI runs each console's workflow only when that console's folder, `common/`, `recomp_studio.py` or the workflow itself changes. The syntax check runs on every push.

## Pull requests

- One topic per pull request.
- Describe the problem, the change and the test.
- Write the title in conventional-commit form, for example `fix(ps3): ...` or `feat(gui): ...`: it becomes the changelog entry. `CHANGELOG.md` is generated (`RELEASING.md`), so don't edit it.
- Keep a file's encoding and line endings as they are. Some files start with a UTF-8 byte-order mark, and a rewrite that drops it shows every line as changed.
- Code meant for ps3recomp itself (`ps3-autotoolkit/runtime`) goes to [ps3recomp](https://github.com/sp00nznet/ps3recomp); here, only the submodule pin changes. The same goes for the PSP renderers in `psp-autotoolkit/external/`.
- Add yourself to `CONTRIBUTORS.md`.

## Licence

The repository is under the MIT licence (`LICENSE`). By sending a pull request you agree that your contribution is released under it.
