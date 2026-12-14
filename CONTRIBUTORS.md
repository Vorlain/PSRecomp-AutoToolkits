# Contributors

People who have contributed to PSRecomp-AutoToolkits, with their merged pull requests. Add yourself in your first pull request.

| Contributor | Work |
| :--- | :--- |
| [Vorlain](https://github.com/Vorlain) | Creator and maintainer: the seven console toolkits, RecompStudio, releases and CI |
| [vVKamiVv](https://github.com/vVKamiVv) | PSP: GE and display through BaiserPortableGE (#2), optional GPU drawing and SDL3 window through BaiserPortableRenderer (#3), Media Foundation link for the self-test (#1) |
| [undecuple](https://github.com/undecuple) | PS3: online play through re-psn (#4, #6), EBOOT import scan (#7), LV2 syscall names (#8), build and packaging fixes (#9), Linux ISO input and launcher (#11); per-console CI (#10); README routes (#12); repository ignores (#5) |

## Projects this repository builds on

| Project | Used for |
| :--- | :--- |
| [ps3recomp](https://github.com/sp00nznet/ps3recomp) by sp00nznet | PS3 runtime and PPU lifter (`ps3-autotoolkit/runtime`, a git submodule) |
| [BaiserPortableGE](https://github.com/vVKamiVv/BaiserPortableGE) and [BaiserPortableRenderer](https://github.com/vVKamiVv/BaiserPortableRenderer) by vVKamiVv | PSP GE and rendering (`psp-autotoolkit/external/`, git submodules) |
| [RPCS3](https://github.com/RPCS3/rpcs3) | Source of the PS3 NID names in `ps3-autotoolkit/databases/nids.json` (fetched by `ps3-autotoolkit/scripts/update_nid_db.py`) |
