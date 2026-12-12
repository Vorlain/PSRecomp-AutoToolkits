import math, os, struct, wave, zlib
from PIL import Image

F0 = (0.0, 60.0 / 64.0, 115.0 / 64.0, 98.0 / 64.0, 122.0 / 64.0)
F1 = (0.0, 0.0, -52.0 / 64.0, -55.0 / 64.0, -60.0 / 64.0)

def decode_vag_to_wav(vag_bytes: bytes, wav_path: str, sample_rate: int = 22050) -> int:
    if vag_bytes[:4] == b"VAGp":
        sample_rate = struct.unpack_from(">I", vag_bytes, 16)[0] or sample_rate
        vag_bytes = vag_bytes[48:]
    out, s1, s2 = bytearray(), 0.0, 0.0
    for b in range(len(vag_bytes) // 16):
        off = b * 16
        ps, flags = vag_bytes[off], vag_bytes[off + 1]
        if flags == 7: break
        shift, pred = ps & 0x0F, min(4, (ps >> 4) & 0x0F)
        f0, f1 = F0[pred], F1[pred]
        for i in range(14):
            byte = vag_bytes[off + 2 + i]
            for nib in (byte & 0x0F, (byte >> 4) & 0x0F):
                val = nib - 16 if nib >= 8 else nib
                cur = ((val << 12) >> shift) + s1 * f0 + s2 * f1
                s2, s1 = s1, cur
                out.extend(struct.pack("<h", max(-32768, min(32767, int(round(cur))))))
    os.makedirs(os.path.dirname(os.path.abspath(wav_path)), exist_ok=True)
    with wave.open(wav_path, "wb") as wf:
        wf.setnchannels(1); wf.setsampwidth(2); wf.setframerate(sample_rate); wf.writeframes(bytes(out))
    return len(out) // 2

def export_tkp_heightmap(tkp_path: str, out_png: str) -> tuple:
    raw = open(tkp_path, "rb").read()
    try: data = zlib.decompress(raw)
    except Exception: data = raw
    nf = len(data) // 4
    side = int(math.sqrt(nf))
    w = h = side if side * side <= nf else 128
    vals = struct.unpack_from(f"<{w * h}f", data, len(data) - w * h * 4)
    lo, hi = min(vals), max(vals)
    span = (hi - lo) if (hi - lo) > 1e-6 else 1.0
    px = bytes(max(0, min(255, int((v - lo) / span * 255.0))) for v in vals)
    os.makedirs(os.path.dirname(os.path.abspath(out_png)), exist_ok=True)
    Image.frombytes("L", (w, h), px).save(out_png)
    return (w, h)