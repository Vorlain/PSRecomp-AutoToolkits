#!/usr/bin/env python3
import json, os, re, struct, sys

SECTOR_RAW, SECTOR_USER = 2352, 2048

def infer_ovl_base(data):
    n = len(data) // 4
    if n == 0: return 0x80080000
    words = struct.unpack(f"<{n}I", data[:n * 4])
    j_targets = []
    for i, w in enumerate(words):
        op = (w >> 26) & 0x3F
        if op in (2, 3):  # j or jal
            t = 0x80000000 | ((w & 0x03FFFFFF) << 2)
            if 0x80010000 <= t < 0x80200000:
                j_targets.append((i * 4, t))
    # Infer base where internal jump targets land inside [base, base + size)
    best_base, best_hits = 0x80080000, -1
    for off, tgt in j_targets:
        cand = (tgt - off) & ~3
        if 0x80010000 <= cand <= 0x801F0000:
            hits = sum(1 for _, t2 in j_targets if cand <= t2 < cand + len(data))
            if hits > best_hits:
                best_hits, best_base = hits, cand
    return best_base

def extract_from_disc(image_path, out_dir):
    os.makedirs(out_dir, exist_ok=True)
    size = os.path.getsize(image_path)
    is_raw = (size % SECTOR_RAW == 0) and (size % SECTOR_USER != 0)
    sec_size, user_off = (SECTOR_RAW, 24) if is_raw else (SECTOR_USER, 0)

    with open(image_path, "rb") as f:
        f.seek(16 * sec_size + user_off)
        pvd = f.read(SECTOR_USER)
        if pvd[1:6] != b"CD001":
            raise RuntimeError("Invalid ISO9660 PVD")
        root_lba, root_size = struct.unpack_from("<IxxxxI", pvd, 158)

        files = {}
        def scan_dir(dir_lba, dir_size, prefix=""):
            f.seek(dir_lba * sec_size + user_off)
            raw = f.read(dir_size)
            pos = 0
            while pos < len(raw):
                rec_len = raw[pos]
                if rec_len == 0:
                    pos = ((pos // SECTOR_USER) + 1) * SECTOR_USER
                    continue
                ext_lba, data_len = struct.unpack_from("<IxxxxI", raw, pos + 2)
                flags, name_len = raw[pos + 25], raw[pos + 32]
                raw_name = raw[pos + 33 : pos + 33 + name_len]
                if raw_name not in (b"\x00", b"\x01"):
                    name = raw_name.decode("ascii", errors="ignore").split(";")[0].upper()
                    rel = f"{prefix}/{name}" if prefix else name
                    if flags & 0x02:
                        scan_dir(ext_lba, data_len, rel)
                    else:
                        files[rel] = (ext_lba, data_len)
                pos += rec_len

        scan_dir(root_lba, root_size)

        def dump_file(rel_path):
            lba, rem = files[rel_path]
            buf = bytearray()
            cur = lba
            while rem > 0:
                f.seek(cur * sec_size + user_off)
                chunk = f.read(min(SECTOR_USER, rem))
                buf.extend(chunk); rem -= len(chunk); cur += 1
            out_path = os.path.join(out_dir, rel_path.replace("/", os.sep))
            os.makedirs(os.path.dirname(out_path), exist_ok=True)
            with open(out_path, "wb") as out: out.write(buf)
            return bytes(buf), out_path, lba

        sys_cnf, _, _ = dump_file("SYSTEM.CNF")
        m = re.search(r"BOOT\s*=\s*cdrom:\\?([^;\s]+)", sys_cnf.decode("ascii", errors="ignore"), re.I)
        if not m: raise RuntimeError("BOOT entry not found in SYSTEM.CNF")
        boot_rel = m.group(1).replace("\\", "/").lstrip("/").upper()
        _, exe_path, _ = dump_file(boot_rel)

        overlays = []
        for rel in sorted(files.keys()):
            if rel.endswith(".OVL"):
                ovl_bytes, ovl_path, lba = dump_file(rel)
                base_addr = infer_ovl_base(ovl_bytes)
                tag = os.path.splitext(os.path.basename(rel))[0].lower()
                overlays.append({
                    "name": tag, "rel": rel, "path": ovl_path,
                    "lba": lba, "size": len(ovl_bytes), "base_addr": base_addr
                })
                print(f"[psx_extract] OVL {rel}: LBA={lba} size=0x{len(ovl_bytes):X} inferred_base=0x{base_addr:08X}")

        with open(os.path.join(out_dir, "overlays.json"), "w", encoding="utf-8") as jf:
            json.dump(overlays, jf, indent=2)

        print(f"[psx_extract] Extracted {boot_rel} + {len(overlays)} overlays -> {out_dir}")
        return exe_path

def parse_psx_exe(exe_path):
    with open(exe_path, "rb") as f: data = f.read()
    if data[:8] != b"PS-X EXE": raise RuntimeError("Not a PS-X EXE")
    pc0, gp0, t_addr, t_size = struct.unpack_from("<IIII", data, 0x10)
    sp_base, sp_off = struct.unpack_from("<II", data, 0x30)
    return {
        "pc0": pc0, "gp0": gp0, "t_addr": t_addr, "t_size": t_size,
        "sp0": (sp_base + sp_off) if sp_base else 0x801FFF00,
        "text": data[0x800 : 0x800 + t_size],
    }

if __name__ == "__main__":
    exe = extract_from_disc(sys.argv[1], sys.argv[2])
    info = parse_psx_exe(exe)
    print(f"[psx_extract] PC0=0x{info['pc0']:08X} GP0=0x{info['gp0']:08X} TEXT=0x{info['t_addr']:08X} ({info['t_size']} bytes)")
