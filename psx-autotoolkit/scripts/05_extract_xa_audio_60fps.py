#!/usr/bin/env python3
import argparse
import json
import struct
import wave
from pathlib import Path

XA_FILTER_POS = (0, 60, 115, 98, 122)
XA_FILTER_NEG = (0, 0, -52, -55, -60)

def decode_xa_sector_pcm(sector_data: bytes, coding: int, prev: list[int]) -> bytes:
    """Decodes a 2324-byte Mode 2 Form 2 XA-ADPCM payload into 16-bit signed PCM."""
    is_stereo = bool(coding & 0x01)
    is_8bit = bool((coding >> 4) & 0x01)
    if is_8bit:
        return b""

    out_samples = bytearray()
    for sg in range(18):
        base = sg * 128
        if base + 128 > len(sector_data):
            break
        headers = sector_data[base + 4 : base + 12]
        for su in range(8):
            hdr = headers[su]
            shift = 12 - (hdr & 0x0F)
            if shift < 0:
                shift = 8
            filt = (hdr >> 4) & 0x03
            ch = (su & 1) if is_stereo else 0
            f_pos = XA_FILTER_POS[filt]
            f_neg = XA_FILTER_NEG[filt]

            for word_idx in range(28):
                w_off = base + 16 + word_idx * 4 + (su >> 1)
                b = sector_data[w_off]
                nib = (b >> 4) if (su & 1) else (b & 0x0F)
                if nib & 0x08:
                    nib -= 0x10
                sample = (nib << shift) + ((prev[ch * 2] * f_pos + prev[ch * 2 + 1] * f_neg + 32) >> 6)
                sample = max(-32768, min(32767, sample))
                prev[ch * 2 + 1] = prev[ch * 2]
                prev[ch * 2] = sample
                out_samples.extend(struct.pack("<h", sample))
    return bytes(out_samples)

def extract_xa_tracks(disc_path: Path, audio_out_dir: Path) -> list[dict]:
    if not disc_path or not disc_path.exists() or disc_path.suffix.lower() not in (".bin", ".iso", ".img"):
        return []

    raw = disc_path.read_bytes()
    sector_size = 2352
    sync = b"\x00\xff\xff\xff\xff\xff\xff\xff\xff\xff\xff\x00"
    if len(raw) < sector_size or not raw.startswith(sync):
        return []

    channels: dict[tuple[int, int], bytearray] = {}
    channel_meta: dict[tuple[int, int], tuple[int, int]] = {}
    prev_state: dict[tuple[int, int], list[int]] = {}

    for off in range(0, len(raw) - sector_size + 1, sector_size):
        sec = raw[off : off + sector_size]
        if sec[:12] != sync or sec[15] != 0x02:
            continue
        submode = sec[18]
        # Audio sector bit (0x04) + Form 2 bit (0x20)
        if (submode & 0x24) == 0x24:
            file_num = sec[16]
            chan_num = sec[17]
            coding = sec[19]
            key = (file_num, chan_num)
            if key not in channels:
                channels[key] = bytearray()
                prev_state[key] = [0, 0, 0, 0]
                rate = 18900 if (coding & 0x04) else 37800
                n_ch = 2 if (coding & 0x01) else 1
                channel_meta[key] = (rate, n_ch)
            pcm = decode_xa_sector_pcm(sec[24 : 24 + 2324], coding, prev_state[key])
            channels[key].extend(pcm)

    extracted = []
    for (fnum, cnum), pcm_bytes in sorted(channels.items()):
        if len(pcm_bytes) < 4096:
            continue
        rate, n_ch = channel_meta[(fnum, cnum)]
        wav_name = f"xa_file{fnum:02d}_ch{cnum:02d}.wav"
        wav_path = audio_out_dir / wav_name
        with wave.open(str(wav_path), "wb") as wf:
            wf.setnchannels(n_ch)
            wf.setsampwidth(2)
            wf.setframerate(rate)
            wf.writeframes(pcm_bytes)
        extracted.append({"file": wav_name, "sample_rate": rate, "channels": n_ch, "bytes": len(pcm_bytes)})
    return extracted

def scan_and_emit_60fps_patch(proj: Path, enable_60fps: bool) -> int:
    work = proj / "work"
    meta = json.loads((work / "psx_meta.json").read_text(encoding="utf-8"))
    exe_bytes = (work / meta["exe_file"]).read_bytes()[0x800:]
    base_va = meta["text_addr"]

    # Detect common PSYQ VSync(2) / VSync(3) setup: addiu $a0, $zero, 2/3 (0x24040002 / 0x24040003) followed shortly by jal
    patch_sites = []
    for off in range(0, len(exe_bytes) - 8, 4):
        insn = struct.unpack("<I", exe_bytes[off : off + 4])[0]
        if insn in (0x24040002, 0x24040003):
            next_insn = struct.unpack("<I", exe_bytes[off + 4 : off + 8])[0]
            if ((next_insn >> 26) & 0x3F) == 0x03:  # jal
                va = (base_va + off) | 0x80000000
                patch_sites.append({"va": hex(va), "orig_mode": insn & 0xFFFF, "patched_mode": 0})

    hdr_lines = [
        "#pragma once",
        "#include <cstdint>",
        "",
        f"constexpr bool PSX_60FPS_UNLOCK_ENABLED = {'true' if enable_60fps else 'false'};",
        f"constexpr uint32_t PSX_VSYNC_PATCH_COUNT = {len(patch_sites)}u;",
        "",
        "struct PsxVsyncPatchSite { uint32_t va; uint16_t orig_mode; uint16_t new_mode; };",
        "static const PsxVsyncPatchSite g_psx_vsync_patches[] = {",
    ]
    for site in patch_sites:
        hdr_lines.append(f"    {{{site['va']}u, {site['orig_mode']}u, {site['patched_mode']}u}},")
    hdr_lines.append("};")

    src_dir = proj / "src"
    src_dir.mkdir(parents=True, exist_ok=True)
    (src_dir / "psx_60fps_patch.hpp").write_text("\n".join(hdr_lines) + "\n", encoding="utf-8")
    (work / "psx_60fps_sites.json").write_text(json.dumps(patch_sites, indent=2), encoding="utf-8")
    return len(patch_sites)

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", required=True)
    parser.add_argument("--disc", default="")
    parser.add_argument("--enable-60fps", action="store_true")
    args = parser.parse_args()

    proj = Path(args.project)
    audio_dir = proj / "assets" / "audio"
    audio_dir.mkdir(parents=True, exist_ok=True)

    disc_path = Path(args.disc) if args.disc else None
    if disc_path and disc_path.suffix.lower() == ".cue" and disc_path.with_suffix(".bin").exists():
        disc_path = disc_path.with_suffix(".bin")

    tracks = extract_xa_tracks(disc_path, audio_dir) if disc_path else []
    (proj / "work" / "psx_xa_tracks.json").write_text(json.dumps(tracks, indent=2), encoding="utf-8")

    sites = scan_and_emit_60fps_patch(proj, args.enable_60fps)
    print(f"[OK] Extracted {len(tracks)} XA-ADPCM WAV tracks -> assets/audio/ | Found {sites} VSync 60FPS patch sites.")

if __name__ == "__main__":
    main()
