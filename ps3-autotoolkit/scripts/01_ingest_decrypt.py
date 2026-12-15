#!/usr/bin/env python3
import argparse
import json
import os
import shutil
import struct
import subprocess
import sys
from pathlib import Path

TOOLKIT_ROOT = Path(__file__).resolve().parent.parent
PS3_RETAIL_PKG_KEY = bytes.fromhex("2E7B71D7C9C9A14EA3221F188828B8F8")

def find_tool(names: list[str]) -> Path | None:
    for name in names:
        local = TOOLKIT_ROOT / "bin" / name
        if local.exists():
            return local
        found = shutil.which(name)
        if found:
            return Path(found)
    return None

def sync_rap_files(sources: list[Path]) -> int:
    raps_dir = TOOLKIT_ROOT / "keys" / "raps"
    raps_dir.mkdir(parents=True, exist_ok=True)
    copied = 0
    for src in sources:
        if not src.exists():
            continue
        candidates = [src] if src.is_file() and src.suffix.lower() == ".rap" else list(src.rglob("*.rap")) if src.is_dir() else []
        for rap in candidates:
            dest = raps_dir / rap.name
            if not dest.exists() or dest.stat().st_size != rap.stat().st_size:
                shutil.copy2(rap, dest)
                print(f"[RAP] Installed license: {rap.name} -> keys/raps/")
                copied += 1
    return copied

def parse_param_sfo(sfo_path: Path) -> dict:
    if not sfo_path.exists():
        return {"TITLE_ID": "UNKNOWN00", "TITLE": "Unknown PS3 Title"}
    data = sfo_path.read_bytes()
    magic, version, key_table_off, data_table_off, num_entries = struct.unpack("<IIIII", data[:20])
    if magic != 0x46535000:
        return {"TITLE_ID": "UNKNOWN00", "TITLE": "Invalid SFO"}

    meta = {}
    for i in range(num_entries):
        entry_off = 20 + i * 16
        key_off, fmt, length, max_len, val_off = struct.unpack("<HHIII", data[entry_off:entry_off + 16])
        k_start = key_table_off + key_off
        k_end = data.find(b"\x00", k_start)
        key = data[k_start:k_end].decode("utf-8", errors="ignore")

        v_start = data_table_off + val_off
        raw_val = data[v_start:v_start + length]
        if fmt == 0x0204:
            meta[key] = raw_val.rstrip(b"\x00").decode("utf-8", errors="ignore")
        elif fmt == 0x0404 and length == 4:
            meta[key] = struct.unpack("<I", raw_val)[0]
    return meta

def inspect_pkg_header(pkg_path: Path) -> dict:
    with pkg_path.open("rb") as f:
        hdr = f.read(0x80)
    if len(hdr) < 0x80 or hdr[:4] != b"\x7fPKG":
        return {}
    pkg_rev, pkg_type = struct.unpack(">HH", hdr[0x04:0x08])
    meta_off, meta_cnt, meta_size, item_cnt = struct.unpack(">IIII", hdr[0x08:0x18])
    total_size, data_off, data_size = struct.unpack(">QQQ", hdr[0x18:0x30])
    content_id = hdr[0x30:0x60].split(b"\x00", 1)[0].decode("utf-8", errors="ignore")
    pkg_iv = hdr[0x70:0x80]
    title_id = content_id[7:16] if len(content_id) >= 16 else "UNKNOWN00"
    return {
        "CONTENT_ID": content_id,
        "TITLE_ID": title_id,
        "PKG_REV": pkg_rev,
        "PKG_TYPE": "Retail/NPDRM" if (pkg_rev & 0x8000) else "Debug",
        "ITEM_COUNT": item_cnt,
        "DATA_OFF": data_off,
        "DATA_SIZE": data_size,
        "PKG_IV": pkg_iv,
    }

def extract_pkg_streaming(pkg_path: Path, stage_dir: Path, extract_assets: bool = False) -> tuple[Path, dict]:
    stage_dir.mkdir(parents=True, exist_ok=True)
    info = inspect_pkg_header(pkg_path)
    if not info:
        return stage_dir, {}

    print(f"[PKG] {pkg_path.name} -> Content ID: {info['CONTENT_ID']} | Type: {info['PKG_TYPE']} | Items: {info['ITEM_COUNT']}")

    try:
        from Crypto.Cipher import AES
        from Crypto.Util import Counter
    except ImportError:
        print("[ERROR] pycryptodome not installed. Run: python -m pip install pycryptodome")
        return stage_dir, info

    base_iv = int.from_bytes(info["PKG_IV"], "big")

    def decrypt_range(f_obj, rel_offset: int, length: int) -> bytes:
        block_idx = rel_offset // 16
        block_skip = rel_offset % 16
        ctr = Counter.new(128, initial_value=(base_iv + block_idx) & ((1 << 128) - 1))
        cipher = AES.new(PS3_RETAIL_PKG_KEY, AES.MODE_CTR, counter=ctr)
        f_obj.seek(info["DATA_OFF"] + block_idx * 16)
        raw = f_obj.read(length + block_skip)
        return cipher.decrypt(raw)[block_skip:block_skip + length]

    with pkg_path.open("rb") as f:
        item_cnt = info["ITEM_COUNT"]
        table_bytes = decrypt_range(f, 0, item_cnt * 32)
        entries = []
        max_name_end = item_cnt * 32
        for i in range(item_cnt):
            name_off, name_size, d_off, d_size, flags = struct.unpack(">IIQQI", table_bytes[i * 32:i * 32 + 28])
            entries.append((name_off, name_size, d_off, d_size, flags))
            if name_off + name_size > max_name_end:
                max_name_end = name_off + name_size

        header_blob = decrypt_range(f, 0, max_name_end)

        for name_off, name_size, d_off, d_size, flags in entries:
            raw_name = header_blob[name_off:name_off + name_size].decode("utf-8", errors="ignore").lstrip("/")
            is_dir = (flags & 0xFF) == 4
            out_path = stage_dir / raw_name
            if is_dir:
                out_path.mkdir(parents=True, exist_ok=True)
                continue

            ext = out_path.suffix.lower()
            is_core = ext in (".sfo", ".bin", ".self", ".sprx", ".edat", ".sdat", ".txt", ".trp")
            if not extract_assets and not is_core and d_size > 10 * 1024 * 1024:
                print(f"  [SKIP-ASSET] {raw_name} ({d_size / (1024**3):.2f} GB) - pass --extract-assets to unpack")
                continue

            out_path.parent.mkdir(parents=True, exist_ok=True)
            chunk_size = 8 * 1024 * 1024
            written = 0
            with out_path.open("wb") as out_f:
                while written < d_size:
                    to_read = min(chunk_size, d_size - written)
                    out_f.write(decrypt_range(f, d_off + written, to_read))
                    written += to_read
            print(f"  [EXTRACT] {raw_name} ({d_size:,} bytes)")

    for p in stage_dir.rglob("PARAM.SFO"):
        return p.parent, info
    return stage_dir, info
def decrypt_self(self_path: Path, elf_out: Path, content_id: str = "", label: str = "BASE"):
    header = self_path.read_bytes()[:4]
    if header == b"\x7fELF":
        print(f"[INFO] [{label}] {self_path.name} is already decrypted ELF -> {elf_out.name}")
        shutil.copy2(self_path, elf_out)
        return

    if header != b"SCE\x00":
        print(f"[WARN] [{label}] {self_path.name} has unknown magic {header!r}.")
        return

    scetool = find_tool(["scetool.exe"])
    if scetool:
        env = os.environ.copy()
        keys_dir = TOOLKIT_ROOT / "keys"
        env["PS3"] = str(keys_dir)
        cmd = [str(scetool), "-d", str(self_path), str(elf_out)]
        res = subprocess.run(cmd, env=env)
        if res.returncode == 0 and elf_out.exists():
            print(f"[OK] [{label}] Decrypted {self_path.name} -> {elf_out.name}")
            return
        rap_hint = f"{content_id}.rap" if content_id else "<CONTENT_ID>.rap"
        print(f"[WARN] [{label}] scetool failed on {self_path.name}. Check keys + {rap_hint} in {keys_dir}\\raps\\")
        return

    print(f"[ACTION REQUIRED] Place scetool.exe + keys in {TOOLKIT_ROOT / 'bin'} to decrypt {self_path.name}.")

def process_ps3_game_dir(ps3_game: Path, work_elf: Path, content_id: str = "", label: str = "BASE") -> dict:
    sfo_meta = parse_param_sfo(ps3_game / "PARAM.SFO")
    if content_id and "CONTENT_ID" not in sfo_meta:
        sfo_meta["CONTENT_ID"] = content_id
    if sfo_meta.get("TITLE_ID") != "UNKNOWN00":
        print(f"[META] [{label}] Title: {sfo_meta.get('TITLE')} | Title ID: {sfo_meta.get('TITLE_ID')} | Ver: {sfo_meta.get('APP_VER', '01.00')}")

    usrdir = ps3_game / "USRDIR"
    eboot = usrdir / "EBOOT.BIN"
    if eboot.exists():
        decrypt_self(eboot, work_elf / "EBOOT.elf", content_id, label=label)

    if usrdir.exists():
        for sprx in usrdir.rglob("*.sprx"):
            decrypt_self(sprx, work_elf / f"{sprx.stem}.prx", content_id, label=label)
    return sfo_meta

def collect_pkgs(paths: list[str]) -> list[Path]:
    result = []
    for p_str in paths:
        p = Path(p_str).resolve()
        if p.is_file() and p.suffix.lower() == ".pkg":
            result.append(p)
        elif p.is_dir():
            result.extend(sorted(p.rglob("*.pkg")))
    return result

def usable_elfs(work_elf: Path) -> list[Path]:
    """ELF files in work/elf/ with at least a complete ELF header: the later steps have something to read."""
    found = []
    for p in sorted(work_elf.glob("*.elf")):
        try:
            with open(p, "rb") as f:
                head = f.read(0x40)
        except OSError:
            continue
        if len(head) == 0x40 and head[:4] == b"\x7fELF":
            found.append(p)
    return found


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--update", action="append", default=[])
    parser.add_argument("--dlc", action="append", default=[])
    parser.add_argument("--rap", action="append", default=[])
    parser.add_argument("--extract-assets", action="store_true")
    args = parser.parse_args()

    src = Path(args.input).resolve()
    if not src.exists():
        print(f"[ERROR] Input path does not exist: {src}")
        sys.exit(1)
    if not os.access(src, os.R_OK):
        print(f"[ERROR] Cannot read the input (check its permissions): {src}")
        sys.exit(1)

    out = Path(args.out).resolve()
    work_elf = out / "work" / "elf"
    work_elf.mkdir(parents=True, exist_ok=True)

    rap_scan_dirs = [Path(r).resolve() for r in args.rap]
    rap_scan_dirs.append(src if src.is_dir() else src.parent)
    for u in args.update:
        up = Path(u).resolve()
        rap_scan_dirs.append(up if up.is_dir() else up.parent)
    for d in args.dlc:
        dp = Path(d).resolve()
        rap_scan_dirs.append(dp if dp.is_dir() else dp.parent)
    sync_rap_files(rap_scan_dirs)

    sfo_meta = {"TITLE_ID": "BLUS00000", "TITLE": src.stem}

    if src.is_dir():
        pkgs = sorted(src.glob("*.pkg"))
        if pkgs and not (src / "PS3_GAME").exists() and not (src / "PARAM.SFO").exists():
            src = pkgs[0]
            print(f"[INFO] Auto-selected base package: {src.name}")
        else:
            ps3_game = src / "PS3_GAME" if (src / "PS3_GAME").exists() else src
            sfo_meta = process_ps3_game_dir(ps3_game, work_elf, label="BASE")

    if src.is_file():
        ext = src.suffix.upper()
        if ext == ".PKG":
            pkg_stage = out / "work" / "pkg_extract"
            game_root, pkg_info = extract_pkg_streaming(src, pkg_stage, args.extract_assets)
            sfo_meta = process_ps3_game_dir(game_root, work_elf, pkg_info.get("CONTENT_ID", ""), label="BASE")
            if pkg_info.get("TITLE_ID") and sfo_meta.get("TITLE_ID") == "UNKNOWN00":
                sfo_meta["TITLE_ID"] = pkg_info["TITLE_ID"]
        elif ext in (".BIN", ".SELF"):
            decrypt_self(src, work_elf / f"{src.stem}.elf", label="BASE")
        elif ext == ".ELF":
            # The later steps read the main executable as work/elf/EBOOT.elf, whatever the input was named.
            shutil.copy2(src, work_elf / "EBOOT.elf")
        elif ext == ".ISO":
            # Windows: 7-Zip or NanaZip; Linux and macOS: p7zip or 7-Zip's own 7zz.
            extractor = find_tool(["7z.exe", "nanazipc.exe", "7z", "7zz", "7za"])
            if not extractor:
                print("[ERROR] No 7-Zip found (7z.exe or nanazipc.exe on Windows; 7z, 7zz or 7za elsewhere).")
                sys.exit(1)
            iso_stage = out / "work" / "iso_extract"
            iso_stage.mkdir(parents=True, exist_ok=True)
            res = subprocess.run([
                str(extractor), "x", str(src), f"-o{iso_stage}",
                "PS3_GAME/PARAM.SFO", "PS3_GAME/USRDIR/EBOOT.BIN", "*.sprx", "-r", "-y"
            ], check=False)
            if res.returncode != 0 or not (iso_stage / "PS3_GAME" / "USRDIR" / "EBOOT.BIN").exists():
                print(f"[ERROR] Extracting PS3_GAME from {src.name} failed (exit code {res.returncode}).")
                sys.exit(1)
            sfo_meta = process_ps3_game_dir(iso_stage / "PS3_GAME", work_elf, label="BASE")

    if not usable_elfs(work_elf):
        print(f"[ERROR] No PS3 executable found in {src.name}. Give a PS3_GAME folder, a .pkg, an .iso, "
              "or a decrypted EBOOT (.elf or .bin); the toolkit includes no decryption tools.")
        sys.exit(1)

    update_pkgs = collect_pkgs(args.update)
    applied_updates = []
    for idx, up_pkg in enumerate(update_pkgs, 1):
        up_stage = out / "work" / "updates" / f"patch_{idx:02d}"
        up_root, up_info = extract_pkg_streaming(up_pkg, up_stage, args.extract_assets)
        up_meta = process_ps3_game_dir(up_root, work_elf, up_info.get("CONTENT_ID", ""), label=f"UPDATE-{idx:02d}")
        if up_meta.get("APP_VER"):
            sfo_meta["APP_VER"] = up_meta["APP_VER"]
        applied_updates.append({"pkg": up_pkg.name, "content_id": up_info.get("CONTENT_ID", ""), "app_ver": up_meta.get("APP_VER", "")})
    if applied_updates:
        sfo_meta["APPLIED_UPDATES"] = applied_updates

    dlc_pkgs = collect_pkgs(args.dlc)
    dlc_manifest = []
    for idx, dlc_pkg in enumerate(dlc_pkgs, 1):
        dlc_info = inspect_pkg_header(dlc_pkg)
        cid = dlc_info.get("CONTENT_ID") or f"dlc_{idx:02d}"
        dlc_stage = out / "work" / "dlc" / cid
        dlc_root, _ = extract_pkg_streaming(dlc_pkg, dlc_stage, extract_assets=True)
        process_ps3_game_dir(dlc_root, work_elf, cid, label=f"DLC-{cid}")

        edats = [str(p.relative_to(dlc_stage)) for p in dlc_stage.rglob("*") if p.suffix.lower() in (".edat", ".sdat")]
        sprxs = [p.name for p in dlc_stage.rglob("*.sprx")]
        dlc_manifest.append({
            "content_id": cid,
            "pkg": dlc_pkg.name,
            "rap_present": (TOOLKIT_ROOT / "keys" / "raps" / f"{cid}.rap").exists(),
            "edat_files": edats,
            "sprx_modules": sprxs,
        })

    if dlc_manifest:
        (out / "work" / "dlc_manifest.json").write_text(json.dumps(dlc_manifest, indent=2), encoding="utf-8")
        print(f"[OK] Processed {len(dlc_manifest)} DLC package(s) -> work/dlc_manifest.json")

    meta_file = out / "work" / "title_meta.json"
    meta_file.write_text(json.dumps(sfo_meta, indent=2), encoding="utf-8")

if __name__ == "__main__":
    main()
