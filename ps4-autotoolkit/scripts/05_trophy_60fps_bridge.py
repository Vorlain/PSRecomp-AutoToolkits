#!/usr/bin/env python3
import argparse
import json
import re
from pathlib import Path

def extract_trophies(assets_dir: Path) -> list[dict]:
    trophies = []
    for trp in assets_dir.rglob("*.trp"):
        raw = trp.read_bytes()
        for m in re.finditer(rb"<name>([^<]{2,80})</name>", raw):
            trophies.append({
                "id": len(trophies),
                "name": m.group(1).decode("utf-8", errors="ignore").strip(),
                "source": trp.name,
            })
    return trophies

def patch_fliprate_30_to_unlocked(elf_path: Path, enable_unlock: bool) -> list[str]:
    if not elf_path.exists():
        return []
    data = bytearray(elf_path.read_bytes())
    patched_offsets = []

    # Match common Orbis x86-64 SysV ABI: mov esi, 1 (BE 01 00 00 00) followed by CALL rel32 (E8)
    if enable_unlock:
        pos = 0
        while True:
            idx = data.find(b"\xbe\x01\x00\x00\x00\xe8", pos)
            if idx == -1:
                break
            data[idx + 1] = 0x00  # Change flipRate = 1 (30 FPS) -> 0 (Unlocked 60/120 FPS)
            patched_offsets.append(hex(idx))
            pos = idx + 6
        elf_path.write_bytes(data)

    return patched_offsets

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", required=True)
    parser.add_argument("--unlock-fps", action="store_true")
    args = parser.parse_args()

    proj = Path(args.project)
    work = proj / "work"
    trophies = extract_trophies(work / "assets")
    patched = patch_fliprate_30_to_unlocked(work / "elf" / "eboot_relinked.elf", args.unlock_fps)

    src_dir = proj / "src"
    src_dir.mkdir(parents=True, exist_ok=True)

    trophy_lines = [
        "#pragma once",
        "#include <cstdint>",
        "#include <cstdio>",
        "#include <fstream>",
        "",
        f"constexpr uint32_t PS4_TROPHY_COUNT = {len(trophies)}u;",
        f"constexpr uint32_t PS4_FLIPRATE_PATCH_COUNT = {len(patched)}u;",
        f"constexpr bool PS4_UNLOCKED_FPS_ENABLED = {'true' if args.unlock_fps else 'false'};",
        "",
        "inline void ps4_unlock_trophy_toast(uint32_t trophy_id, const char* title) {",
        '    std::printf("[PS4 TROPHY UNLOCKED] #%u - %s\\n", trophy_id, title ? title : "Trophy");',
        '    std::ofstream out("trophies_unlocked.log", std::ios::app);',
        '    if (out) out << trophy_id << ":" << (title ? title : "Trophy") << "\\n";',
        "}",
    ]
    (src_dir / "trophy_60fps_bridge.hpp").write_text("\n".join(trophy_lines) + "\n", encoding="utf-8")
    (work / "ps4_trophies_fps.json").write_text(
        json.dumps({"trophies": trophies, "fliprate_patches": patched}, indent=2), encoding="utf-8"
    )
    print(f"[OK] PS4 Trophy Bridge ({len(trophies)} trophies) & FlipRate 60/120 FPS Patcher ({len(patched)} sites).")

if __name__ == "__main__":
    main()
