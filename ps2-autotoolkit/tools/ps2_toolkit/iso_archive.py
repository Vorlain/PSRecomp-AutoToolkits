import hashlib, json, os, re, struct

SECTOR_SIZE = 2048

def safe_name(s: str) -> str:
    res = re.sub(r"[^A-Za-z0-9_.-]+", "_", s).strip("_") or "item"
    while "__" in res:
        res = res.replace("__", "_")
    return res

def extract_iso(iso_path: str, out_dir: str, manifest_path: str = None) -> dict:
    os.makedirs(out_dir, exist_ok=True)
    files = []
    with open(iso_path, "rb") as f:
        f.seek(16 * SECTOR_SIZE)
        pvd = f.read(SECTOR_SIZE)
        root_lba, root_size = struct.unpack_from("<II", pvd, 158)
        def walk(lba, size, prefix):
            f.seek(lba * SECTOR_SIZE)
            raw = f.read(size)
            pos = 0
            while pos < len(raw):
                rlen = raw[pos]
                if rlen == 0:
                    pos = ((pos // SECTOR_SIZE) + 1) * SECTOR_SIZE
                    if pos >= len(raw): break
                    continue
                elba = struct.unpack_from("<I", raw, pos + 2)[0]
                elen = struct.unpack_from("<I", raw, pos + 10)[0]
                flags, nlen = raw[pos + 25], raw[pos + 32]
                rname = raw[pos + 33 : pos + 33 + nlen]
                pos += rlen
                if rname in (b"\x00", b"\x01"): continue
                name = rname.decode("latin1").split(";")[0]
                rel = os.path.join(prefix, name) if prefix else name
                full = os.path.join(out_dir, rel)
                if flags & 0x02:
                    os.makedirs(full, exist_ok=True)
                    walk(elba, elen, rel)
                else:
                    os.makedirs(os.path.dirname(full), exist_ok=True)
                    cur = f.tell(); f.seek(elba * SECTOR_SIZE); data = f.read(elen); f.seek(cur)
                    open(full, "wb").write(data)
                    files.append({"path": rel.replace("\\", "/"), "lba": elba, "size": elen, "sha256": hashlib.sha256(data).hexdigest()})
        walk(root_lba, root_size, "")
    man = {"iso": os.path.abspath(iso_path), "file_count": len(files), "files": files}
    if manifest_path:
        open(manifest_path, "w", encoding="utf-8", newline="\n").write(json.dumps(man, indent=2))
    return man