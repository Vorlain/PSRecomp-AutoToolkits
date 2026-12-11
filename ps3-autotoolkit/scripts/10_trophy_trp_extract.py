#!/usr/bin/env python3
import argparse
import json
import struct
from pathlib import Path

TRP_MAGIC = b"\xDC\xA2\x4D\x00"

def unpack_trp(trp_path: Path, out_dir: Path) -> list[str]:
    data = trp_path.read_bytes()
    if len(data) < 64 or data[:4] != TRP_MAGIC:
        print(f"[WARN] {trp_path.name} is not a valid PS3 TROPHY.TRP archive.")
        return []

    version, file_size, entry_count, entry_size, dev_flag = struct.unpack(">IQIII", data[4:28])
    out_dir.mkdir(parents=True, exist_ok=True)
    extracted = []

    for i in range(entry_count):
        off = 64 + i * entry_size
        if off + 48 > len(data):
            break
        raw_name = data[off:off + 32].split(b"\x00", 1)[0].decode("utf-8", errors="ignore")
        f_off, f_size = struct.unpack(">QQ", data[off + 32:off + 48])
        if raw_name and f_off + f_size <= len(data):
            dest = out_dir / raw_name
            dest.write_bytes(data[f_off:f_off + f_size])
            extracted.append(raw_name)

    print(f"[OK] Unpacked {len(extracted)} trophy files from {trp_path.name} -> {out_dir}")
    return extracted

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", required=True)
    args = parser.parse_args()

    proj = Path(args.project)
    trp_files = list((proj / "work").rglob("*.TRP")) + list((proj / "work").rglob("*.trp"))
    seen = set()
    manifest = {}

    for trp in trp_files:
        res_key = str(trp.resolve())
        if res_key in seen:
            continue
        seen.add(res_key)
        npwr_id = trp.parent.name if trp.parent.name.startswith("NPWR") else trp.stem
        files = unpack_trp(trp, proj / "work" / "trophies" / npwr_id)
        if files:
            manifest[npwr_id] = files

    if manifest:
        (proj / "work" / "trophy_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")

if __name__ == "__main__":
    main()