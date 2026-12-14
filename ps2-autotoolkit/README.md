# PS2Recomp-AutoToolkit

Automated static recompilation, call-graph tracing, `.ctors` constructor extraction, Sony EE syscall symbol mapping, and self-healing bring-up toolkit for **PlayStation 2 (Emotion Engine MIPS)** to native **C/C++** ports.

## Included Tools
- **`tools/ps2_elf_recomp.py`**: Translates standalone PS2 EE MIPS ELFs into C, scans `.ctors` and data sections for function pointers, maps Sony EE syscalls, and exports `ghidra_symbols.txt`.
- **`tools/auto_recomp_engine.py` & `tools/auto_recomp_tracer.py`**: Self-healing build/boot loop with 32-call runtime ring buffer and `auto_inspect.txt` call-stack disassembly generator.
- **`tools/auto_fault_logger.ps1`**: PowerShell background watcher and timestamped fault logger.
- **`ps2_cpp/` & `ps2_baseline/`**: Generic C++ PS2 hardware core (`EE`, `MemoryBus`, `DmaController`, `Intc`, `OpenGL GS`, `CDVD`, `SIF RPC HLE`, and `--smoke-test` template).

## Legal Notice
Contains **zero copyrighted BIOS files, game ISOs, or game assets**. Users must supply their own legally dumped PS2 ELF binaries.

## Automated PS2 GS Render Audit & Diagnostics

The PS2 toolkit includes a built-in, zero-overhead GS diagnostic scanner (`ps2_cpp/include/ps2_render_audit.hpp`) and automated test runner (`tools/auto_render_audit.ps1`) to isolate rendering issues in recompiled games:

```powershell
# Run a 50-second automated capture and generate render_audit.txt
powershell -ExecutionPolicy Bypass -File tools/auto_render_audit.ps1 -ExePath path/to/recompiled_game.exe -TimeoutSec 50
```

- **Flicker & Swap Detection**: Flags mid-frame or clear-only `SwapBuffers` triggers (`DISPFB1`, `DISPFB2`, `CSR`).
- **Frustum & Saturation-Rail Audit**: Identifies off-screen or 16-bit guard-band saturated vertices per `PRIM` opcode.
- **Color, Alpha & Texture Checks**: Detects zero-RGB texture modulation (`RGB=0,0,0` with `TME=1`) and unpopulated VRAM blocks.