#!/usr/bin/env python3
import argparse
import struct
import zlib
from pathlib import Path

def unpack_psarc(psarc_path: Path, out_dir: Path):
    with psarc_path.open("rb") as f:
        hdr = f.read(32)
        if len(hdr) < 32 or hdr[:4] != b"PSAR":
            print(f"[WARN] {psarc_path.name} is not a valid PSARC archive.")
            return

        ver_maj, ver_min, comp_type, toc_len, toc_entry_size, toc_entries, block_size, archive_flags = struct.unpack(
            ">HH4sIIIII", hdr[4:32]
        )
        print(f"[PSARC] {psarc_path.name} | v{ver_maj}.{ver_min} | Codec: {comp_type.decode('ascii', 'ignore')} | Entries: {toc_entries}")

        toc_data = f.read(toc_len - 32)
        entries = []
        for i in range(toc_entries):
            off = i * toc_entry_size
            md5 = toc_data[off:off + 16]
            z_idx = struct.unpack(">I", toc_data[off + 16:off + 20])[0]
            orig_size = int.from_bytes(toc_data[off + 20:off + 25], "big")
            start_off = int.from_bytes(toc_data[off + 25:off + 30], "big")
            entries.append((z_idx, orig_size, start_off))

        z_table_off = toc_entries * toc_entry_size
        z_sizes = []
        pos = z_table_off
        while pos + 2 <= len(toc_data):
            z_sizes.append(struct.unpack(">H", toc_data[pos:pos + 2])[0])
            pos += 2

        # Entry 0 is the manifest listing all internal file paths
        def read_entry(idx: int) -> bytes:
            z_idx, orig_size, start_off = entries[idx]
            if orig_size == 0:
                return b""
            out = bytearray()
            cur_off = start_off
            cur_z = z_idx
            while len(out) < orig_size and cur_z < len(z_sizes):
                c_size = z_sizes[cur_z]
                if c_size == 0:
                    c_size = block_size
                f.seek(cur_off)
                chunk = f.read(c_size)
                cur_off += c_size
                cur_z += 1
                if c_size == block_size or len(out) + len(chunk) == orig_size:
                    out.extend(chunk)
                else:
                    try:
                        out.extend(zlib.decompress(chunk))
                    except zlib.error:
                        out.extend(chunk)
            return bytes(out[:orig_size])

        manifest_raw = read_entry(0).decode("utf-8", errors="ignore")
        names = [line.strip().lstrip("/") for line in manifest_raw.splitlines() if line.strip()]

        extracted = 0
        for idx, rel_name in enumerate(names, start=1):
            if idx >= len(entries):
                break
            dest = out_dir / rel_name
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(read_entry(idx))
            extracted += 1
        print(f"[OK] Unpacked {extracted} files from {psarc_path.name} -> {out_dir}")

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", required=True)
    args = parser.parse_args()

    proj = Path(args.project)
    psarcs = list((proj / "work").rglob("*.psarc"))
    if not psarcs:
        print("[INFO] No .psarc archives found in work/ staging directory.")
        return

    for p in psarcs:
        unpack_psarc(p, proj / "work" / "assets" / p.stem)

if __name__ == "__main__":
    main()