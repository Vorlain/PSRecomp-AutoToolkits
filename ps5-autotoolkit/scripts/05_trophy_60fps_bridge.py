#!/usr/bin/env python3
import argparse
import json
import re
from pathlib import Path

def extract_prospero_trophies(assets_dir: Path) -> list[dict]:
    trophies = []
    for ucp in list(assets_dir.rglob("*.ucp")) + list(assets_dir.rglob("*.trp")):
        raw = ucp.read_bytes()
        for m in re.finditer(rb"<name>([^<]{2,80})</name>", raw):
            trophies.append({
                "id": len(trophies),
                "name": m.group(1).decode("utf-8", errors="ignore").strip(),
                "source": ucp.name,
            })
    return trophies

def patch_prospero_fliprate(elf_path: Path, enable_unlock: bool) -> list[str]:
    if not elf_path.exists():
        return []
    data = bytearray(elf_path.read_bytes())
    patched_offsets = []

    if enable_unlock:
        pos = 0
        while True:
            idx = data.find(b"\xbe\x01\x00\x00\x00\xe8", pos)
            if idx == -1:
                break
            data[idx + 1] = 0x00  # Patch 30 FPS flipRate -> Unlocked 60/120 Hz VRR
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
    trophies = extract_prospero_trophies(work / "assets")
    patched = patch_prospero_fliprate(work / "elf" / "eboot_relinked.elf", args.unlock_fps)

    src_dir = proj / "src"
    src_dir.mkdir(parents=True, exist_ok=True)

    trophy_lines = [
        "#pragma once",
        "#include <cstdint>",
        "#include <cstdio>",
        "#include <fstream>",
        "",
        f"constexpr uint32_t PS5_TROPHY_COUNT = {len(trophies)}u;",
        f"constexpr uint32_t PS5_FLIPRATE_PATCH_COUNT = {len(patched)}u;",
        f"constexpr bool PS5_UNLOCKED_120FPS_ENABLED = {'true' if args.unlock_fps else 'false'};",
        "",
        "inline void ps5_unlock_trophy_toast(uint32_t trophy_id, const char* title) {",
        '    std::printf("[PS5 UDS TROPHY UNLOCKED] #%u - %s\\n", trophy_id, title ? title : "Trophy");',
        '    std::ofstream out("ps5_trophies_unlocked.log", std::ios::app);',
        '    if (out) out << trophy_id << ":" << (title ? title : "Trophy") << "\\n";',
        "}",
    ]
    (src_dir / "trophy_60fps_bridge.hpp").write_text("\n".join(trophy_lines) + "\n", encoding="utf-8")
    (work / "ps5_trophies_fps.json").write_text(
        json.dumps({"trophies": trophies, "fliprate_patches": patched}, indent=2), encoding="utf-8"
    )
    print(f"[OK] PS5 UDS Trophy Bridge ({len(trophies)} trophies) & FlipRate 60/120 FPS Patcher ({len(patched)} sites).")

if __name__ == "__main__":
    main()
