#!/usr/bin/env python3
import argparse
import base64
import hashlib
import json
import re
import struct
from pathlib import Path

ORBIS_NID_SUFFIX = b"\x51\x8D\x64\xA6\x35\xDE\xD8\xC1\xE6\xB0\x39\xB1\xC3\xE5\x52\x30"

KNOWN_ORBIS_SYMBOLS = [
    "sceKernelLoadStartModule", "sceKernelStopUnloadModule", "sceKernelAllocateDirectMemory",
    "sceKernelMapDirectMemory", "scePthreadCreate", "scePthreadMutexLock",
    "sceGnmSubmitCommandBuffers", "sceGnmSubmitAndFlipCommandBuffers", "sceGnmDrawIndex",
    "scePadInit", "scePadOpen", "scePadReadState",
    "sceAudioOutInit", "sceAudioOutOpen", "sceAudioOutOutput",
    "sceSaveDataInitialize", "sceSaveDataMount",
]

def compute_orbis_nid(symbol_name: str) -> str:
    digest = hashlib.sha1(symbol_name.encode("utf-8") + ORBIS_NID_SUFFIX).digest()
    nid_u64 = struct.unpack("<Q", digest[:8])[0]
    return base64.b64encode(struct.pack("<Q", nid_u64)).decode("ascii")[:11]

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", required=True)
    args = parser.parse_args()

    proj = Path(args.project)
    work = proj / "work"
    elf_bytes = (work / "elf" / "eboot.elf").read_bytes()

    nid_lookup = {compute_orbis_nid(sym): sym for sym in KNOWN_ORBIS_SYMBOLS}
    resolved_nids = []
    for m in re.finditer(rb"[A-Za-z0-9+\-_]{11}#[A-Za-z0-9+\-_]+#[A-Za-z0-9+\-_]+", elf_bytes):
        token = m.group(0).decode("ascii", errors="ignore")
        nid_part = token.split("#", 1)[0]
        resolved_nids.append({
            "nid": nid_part,
            "symbol": nid_lookup.get(nid_part, f"orbis_unk_{nid_part}"),
            "offset": hex(m.start()),
        })

    # Scan for x86-64 SYSCALL (0F 05) and FS-segment TLS prefixes (64 48 / 64 8B)
    syscall_sites = [hex(m.start()) for m in re.finditer(b"\x0f\x05", elf_bytes)]
    fs_tls_sites = [hex(m.start()) for m in re.finditer(b"\x64[\x48\x4c\x8b\x89]", elf_bytes)]

    scan_report = {
        "resolved_nids": resolved_nids,
        "syscall_count": len(syscall_sites),
        "syscall_offsets": syscall_sites[:2048],
        "fs_tls_count": len(fs_tls_sites),
        "fs_tls_offsets": fs_tls_sites[:2048],
    }
    (work / "ps4_scan.json").write_text(json.dumps(scan_report, indent=2), encoding="utf-8")
    print(f"[OK] Scanned PS4 ELF -> {len(resolved_nids)} Orbis NIDs | {len(syscall_sites)} syscalls | {len(fs_tls_sites)} FS-TLS refs.")

if __name__ == "__main__":
    main()
