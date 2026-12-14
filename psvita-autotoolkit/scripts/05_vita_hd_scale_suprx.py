#!/usr/bin/env python3
import argparse
import json
import struct
from pathlib import Path

VITA_RES_PRESETS = [
    (960, 544, "Native Vita (960x544)"),
    (720, 408, "Dynamic Scale Tier 1 (720x408)"),
    (640, 368, "Dynamic Scale Tier 2 (640x368)"),
]

def unwrap_suprx_elf(src: Path) -> bytes | None:
    data = src.read_bytes()
    if data[:4] == b"\x7fELF":
        return data
    if data[:4] == b"SCE\x00" and len(data) >= 0x40:
        elf_off = struct.unpack("<Q", data[0x10:0x18])[0]
        if 0 < elf_off < len(data) - 52 and data[elf_off : elf_off + 4] == b"\x7fELF":
            return data[elf_off:]
    idx = data.find(b"\x7fELF")
    return data[idx:] if idx != -1 else None

def link_suprx_modules(proj: Path, meta: dict) -> list[dict]:
    assets_dir = proj / "work" / "assets"
    elf_dir = proj / "work" / "elf"
    recomp_dir = proj / "src" / "recomp"
    recomp_dir.mkdir(parents=True, exist_ok=True)

    linked = []
    cpp_lines = [
        "// Auto-generated PS Vita .SUPRX Static Module Linker Unit",
        '#include "../vita_runtime.hpp"',
        "#include <unordered_map>",
        "",
    ]

    for rel in meta.get("suprx_modules", []):
        suprx_path = assets_dir / rel
        if not suprx_path.exists():
            continue
        elf_bytes = unwrap_suprx_elf(suprx_path)
        if not elf_bytes or len(elf_bytes) < 52:
            continue

        mod_stem = "".join(c if c.isalnum() else "_" for c in suprx_path.stem)
        (elf_dir / f"{mod_stem}.elf").write_bytes(elf_bytes)
        e_entry = struct.unpack("<I", elf_bytes[0x18:0x1C])[0] & ~1u
        fn_name = f"suprx_{mod_stem}_entry"

        cpp_lines.extend([
            f"void {fn_name}(VitaContext& ctx) {{",
            f"    // Static entry stub for {suprx_path.name} (VA 0x{e_entry:08X})",
            "    (void)ctx;",
            "}",
            "",
        ])
        linked.append({"module": suprx_path.name, "entry_va": hex(e_entry), "symbol": fn_name})

    cpp_lines.append("static const std::unordered_map<uint32_t, VitaFn> g_suprx_dispatch = {")
    for item in linked:
        cpp_lines.append(f"    {{{item['entry_va']}u, &{item['symbol']}}},")
    cpp_lines.extend([
        "};",
        "",
        "bool vita_suprx_dispatch(uint32_t va, VitaContext& ctx) {",
        "    auto it = g_suprx_dispatch.find(va & ~1u);",
        "    if (it != g_suprx_dispatch.end()) { it->second(ctx); return true; }",
        "    return false;",
        "}",
    ])

    (recomp_dir / "vita_suprx_modules.cpp").write_text("\n".join(cpp_lines), encoding="utf-8")
    return linked

def scan_and_emit_hd_scaler(proj: Path, scale: int) -> int:
    work = proj / "work"
    elf_bytes = (work / "elf" / "eboot.elf").read_bytes()

    res_sites = []
    for w, h, label in VITA_RES_PRESETS:
        w_bytes = struct.pack("<I", w)
        pos = 0
        while True:
            idx = elf_bytes.find(w_bytes, pos)
            if idx == -1:
                break
            pos = idx + 4
            if idx + 8 <= len(elf_bytes):
                next_u32 = struct.unpack("<I", elf_bytes[idx + 4 : idx + 8])[0]
                if next_u32 == h:
                    res_sites.append({
                        "offset": hex(idx),
                        "tier": label,
                        "orig_w": w,
                        "orig_h": h,
                        "scaled_w": w * scale,
                        "scaled_h": h * scale,
                    })

    out_w = 960 * scale
    out_h = 544 * scale
    hdr_lines = [
        "#pragma once",
        "#include <cstdint>",
        "",
        f"constexpr uint32_t VITA_HD_SCALE_FACTOR = {scale}u;",
        f"constexpr uint32_t VITA_SCALED_WIDTH = {out_w}u;",
        f"constexpr uint32_t VITA_SCALED_HEIGHT = {out_h}u;",
        f"constexpr uint32_t VITA_RES_PATCH_SITES = {len(res_sites)}u;",
        "",
        "inline void vita_scale_viewport(float& x, float& y, float& w, float& h) {",
        "    x *= static_cast<float>(VITA_HD_SCALE_FACTOR);",
        "    y *= static_cast<float>(VITA_HD_SCALE_FACTOR);",
        "    w *= static_cast<float>(VITA_HD_SCALE_FACTOR);",
        "    h *= static_cast<float>(VITA_HD_SCALE_FACTOR);",
        "}",
    ]

    src_dir = proj / "src"
    src_dir.mkdir(parents=True, exist_ok=True)
    (src_dir / "vita_hd_scaler.hpp").write_text("\n".join(hdr_lines) + "\n", encoding="utf-8")
    (work / "vita_hd_scaler.json").write_text(json.dumps(res_sites, indent=2), encoding="utf-8")
    return len(res_sites)

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", required=True)
    parser.add_argument("--res-scale", type=int, default=2, choices=[1, 2, 3, 4])
    args = parser.parse_args()

    proj = Path(args.project)
    meta = json.loads((proj / "work" / "vita_meta.json").read_text(encoding="utf-8"))

    linked = link_suprx_modules(proj, meta)
    sites = scan_and_emit_hd_scaler(proj, args.res_scale)
    (proj / "work" / "vita_suprx_linked.json").write_text(json.dumps(linked, indent=2), encoding="utf-8")
    print(f"[OK] Linked {len(linked)} .SUPRX modules & configured {args.res_scale}x HD Scaler ({960*args.res_scale}x{544*args.res_scale}, {sites} FB descriptors).")

if __name__ == "__main__":
    main()
