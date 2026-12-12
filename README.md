# PSRecomp-AutoToolkits

Automated static recompilation toolkits, asset extractors, texture/geometry decoders, and runtime utilities spanning the PlayStation ecosystem (**PS1 / PS2 / PSP / PS3 / PS4**).

---

## Supported Consoles & Directory Layout

| Console | Directory | Status | Key Capabilities |
| :--- | :--- | :--- | :--- |
| **PS1** | `ps1/` | Supported | Executable analysis, binary lifting helpers, and asset extraction utilities |
| **PS2** | `ps2/` | Active (`ps2_kit.py`) | Unified ISO/archive unpacking, GS texture/CLUT unswizzling, GMDL geometry & terrain/audio tools |
| **PSP** | `psp/` | Supported | PRX/ELF extraction, Allegrex MIPS recompilation helpers, and texture/audio pipelines |
| **PS3** | `ps3/` | Supported | PPU/SPU binary inspection, SELF/PKG utilities, and asset conversion helpers |
| **PS4** | `ps4/` | Supported | Orbis ELF/PKG inspection, shader/asset extraction, and recompilation utilities |

---

## PlayStation 2 Unified Toolkit (`ps2/tools/ps2_kit.py`)

A standalone Python toolkit built for PS2 static recompilation workflows and asset extraction pipelines.

### Modules (`ps2/tools/ps2_toolkit/`)
* **`iso_archive.py`** — Parses PS2 ISO images and extracts packed game archives/bundles.
* **`gs_textures.py`** — Decodes PlayStation 2 Graphics Synthesizer (GS) textures and CLUT palettes (including `PSMT4` and `PSMT8` unswizzling) into standard PC formats.
* **`gmdl_geometry.py`** — Extracts and converts 3D mesh, submesh, vertex, and UV data (`GMDL` / world bundles) for modern PC rendering backends (DirectX 11 / OpenGL).
* **`terrain_audio.py`** — Extracts level terrain layouts, scene placement data, and PS2 ADPCM/SPU2 audio streams.

### Quick Usage
```bash
# Run the unified PS2 toolkit CLI
python ps2/tools/ps2_kit.py --help
```

---


---

## Auto Fault Logger

Automated crash, exception, and runtime fault-logging utility for static recompilation builds:
* Captures unhandled exceptions, register dumps, call stacks, and memory/PC fault addresses during native execution.
* Generates structured diagnostic logs to streamline debugging recompilation boot loops and runtime traps.
---

## Requirements

* **Python 3.10+**
* Standard image/numerics dependencies (e.g., `Pillow`, `numpy`).

---

## Legal & Disclaimer

This repository contains clean-room analysis, extraction, and static recompilation tooling only. **No copyrighted game files, BIOS dumps, firmware images, or decryption keys are included.** Users must supply legally obtained backups from media they own.

