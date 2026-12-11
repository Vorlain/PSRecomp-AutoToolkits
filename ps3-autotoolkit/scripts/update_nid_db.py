#!/usr/bin/env python3
import argparse
import hashlib
import json
import re
import urllib.request
from pathlib import Path

HOST = "raw." + "githubusercontent.com"
BASE_PATH = "/RPCS3/rpcs3/master/rpcs3/Emu/Cell/Modules/"

MODULES = [
    "cellGcmSys.cpp",
    "cellPad.cpp",
    "cellKb.cpp",
    "cellMouse.cpp",
    "cellSysutil.cpp",
    "cellSysutilMisc.cpp",
    "cellAudio.cpp",
    "cellFs.cpp",
    "cellSpurs.cpp",
    "cellResc.cpp",
    "cellPngDec.cpp",
    "cellJpgDec.cpp",
    "cellVdec.cpp",
    "cellAdec.cpp",
    "cellPamf.cpp",
    "cellDmux.cpp",
    "cellSail.cpp",
    "cellNetCtl.cpp",
    "sceNp.cpp",
    "sceNpTrophy.cpp",
    "cellSaveData.cpp",
    "cellGame.cpp",
    "cellL10n.cpp",
    "cellFont.cpp",
    "cellFontFT.cpp",
    "cellFiber.cpp",
    "cellSync.cpp",
    "cellSync2.cpp",
]

REG_PATTERN = re.compile(r'REG_FUNC\(\s*([A-Za-z0-9_]+)\s*,\s*([A-Za-z0-9_]+)\s*\)')

def calc_ps3_nid(func_name: str) -> str:
    suffix = bytes.fromhex("6759659904250490566427499489741A")
    digest = hashlib.sha1(func_name.encode("utf-8") + suffix).digest()
    nid_val = int.from_bytes(digest[:4], "little")
    return f"0x{nid_val:08X}"

def main():
    parser = argparse.ArgumentParser(description="Expand PS3 NID database from RPCS3 module sources")
    parser.add_argument("--db", default=str(Path(__file__).resolve().parent.parent / "databases" / "nids.json"))
    parser.add_argument("--local-rpcs3", help="Optional path to local RPCS3 source tree")
    args = parser.parse_args()

    db_path = Path(args.db)
    db = json.loads(db_path.read_text(encoding="utf-8-sig")) if db_path.exists() else {}

    sources = []
    if args.local_rpcs3:
        mod_dir = Path(args.local_rpcs3) / "rpcs3" / "Emu" / "Cell" / "Modules"
        for cpp in mod_dir.glob("*.cpp"):
            sources.append((cpp.name, cpp.read_text(encoding="utf-8", errors="ignore")))
    else:
        for mod_file in MODULES:
            url = f"https://{HOST}{BASE_PATH}{mod_file}"
            try:
                print(f"[FETCH] {mod_file}...")
                req = urllib.request.Request(url, headers={"User-Agent": "PS3-AutoToolkit/1.0"})
                with urllib.request.urlopen(req, timeout=15) as resp:
                    sources.append((mod_file, resp.read().decode("utf-8", errors="ignore")))
            except Exception as e:
                print(f"[WARN] Could not fetch {mod_file}: {e}")

    added = 0
    for _, text in sources:
        for mod_name, fn_name in REG_PATTERN.findall(text):
            nid_hex = calc_ps3_nid(fn_name)
            db.setdefault(mod_name, {})
            if nid_hex not in db[mod_name]:
                db[mod_name][nid_hex] = fn_name
                added += 1

    db_path.parent.mkdir(parents=True, exist_ok=True)
    db_path.write_text(json.dumps(db, indent=2, sort_keys=True), encoding="utf-8")
    total = sum(len(v) for v in db.values())
    print(f"[OK] NID database updated (+{added} new entries, {total} total) -> {db_path}")

if __name__ == "__main__":
    main()