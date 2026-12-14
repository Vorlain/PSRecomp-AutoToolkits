# PS2Recomp-AutoToolkit

Automated static recompilation, call-graph tracing, `.ctors` constructor extraction, Sony EE syscall symbol mapping, and self-healing bring-up toolkit for **PlayStation 2 (Emotion Engine MIPS)** to native **C/C++** ports.

## Included Tools
- **`tools/ps2_elf_recomp.py`**: Translates standalone PS2 EE MIPS ELFs into C, scans `.ctors` and data sections for function pointers, maps Sony EE syscalls, and exports `ghidra_symbols.txt`.
- **`tools/auto_recomp_engine.py` & `tools/auto_recomp_tracer.py`**: Self-healing build/boot loop with 32-call runtime ring buffer and `auto_inspect.txt` call-stack disassembly generator.
- **`tools/auto_fault_logger.ps1`**: PowerShell background watcher and timestamped fault logger.
- **`ps2_cpp/` & `ps2_baseline/`**: Generic C++ PS2 hardware core (`EE`, `MemoryBus`, `DmaController`, `Intc`, `OpenGL GS`, `CDVD`, `SIF RPC HLE`, and `--smoke-test` template).

## Legal Notice
Contains **zero copyrighted BIOS files, game ISOs, or game assets**. Users must supply their own legally dumped PS2 ELF binaries.
