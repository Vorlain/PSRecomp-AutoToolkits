import os, struct, zlib
from PIL import Image
from .iso_archive import safe_name

def unswizzle_psmt8(src: bytes, w: int, h: int) -> bytes:
    dst = bytearray(w * h)
    for y in range(h):
        for x in range(w):
            blk = (y & ~0x0F) * w + (x & ~0x0F) * 2
            swp = (((y + 2) >> 2) & 0x01) * 4
            py = (((y & ~3) >> 1) + (y & 1)) & 0x07
            col = py * w * 2 + ((x + swp) & 0x07) * 4
            bn = ((y >> 1) & 1) + ((x >> 2) & 2)
            swz = blk + col + bn
            if swz < len(src): dst[y * w + x] = src[swz]
    return bytes(dst)

def diff_2d(rgba: bytes, w: int, h: int) -> int:
    if w < 8 or h < 8: return 0
    d, sy, sx = 0, max(1, h // 64), max(1, w // 64)
    for y in range(0, h - 1, sy):
        for x in range(0, w - 1, sx):
            i0 = (y * w + x) * 4
            d += abs(rgba[i0]-rgba[i0+4]) + abs(rgba[i0+1]-rgba[i0+5]) + abs(rgba[i0+2]-rgba[i0+6])
            d += abs(rgba[i0]-rgba[i0+w*4]) + abs(rgba[i0+1]-rgba[i0+w*4+1]) + abs(rgba[i0+2]-rgba[i0+w*4+2])
    return d

def decode_kamu_texture(inner: bytes, preserve_alpha: bool = True):
    if len(inner) < 24 or inner[:4] != b"KAMU": return None
    _, w, h, psm_r, cpsm_r = struct.unpack_from("<IIIII", inner, 4)
    if w <= 0 or h <= 0 or w > 4096 or h > 4096: return None
    psm, cpsm, has_6hdr = psm_r & 0xFF, cpsm_r & 0xFF, (psm_r & 0x10000) != 0

    if psm == 0x13:
        cands = []
        if len(inner) >= 792 + w * h and (has_6hdr or cpsm == 0x01 or len(inner) < 1048 + w * h):
            pal, raw = inner[24:792], inner[792:792+w*h]
            for ib in (raw, unswizzle_psmt8(raw, w, h) if (w >= 32 and h >= 32) else raw):
                for c1 in (False, True):
                    out = bytearray(w * h * 4)
                    for i, v in enumerate(ib):
                        ci = ((v & ~0x18) | ((v & 0x08) << 1) | ((v & 0x10) >> 1)) if c1 else v
                        out[i*4:i*4+4] = bytes((pal[ci*3], pal[ci*3+1], pal[ci*3+2], 255))
                    cands.append(bytes(out))
        if len(inner) >= 1048 + w * h:
            clut, raw = inner[24:1048], inner[1048:1048+w*h]
            for ib in ([raw] if psm_r == 0x800013 else [raw, unswizzle_psmt8(raw, w, h)]):
                for c1 in (True, False):
                    out = bytearray(w * h * 4)
                    for i, v in enumerate(ib):
                        ci = ((v & ~0x18) | ((v & 0x08) << 1) | ((v & 0x10) >> 1)) if c1 else v
                        r, g, b, a = clut[ci*4:ci*4+4]
                        out[i*4:i*4+4] = bytes((r, g, b, (0 if a == 0 else min(255, a*2)) if preserve_alpha else 255))
                    cands.append(bytes(out))
        return Image.frombytes("RGBA", (w, h), min(cands, key=lambda r: diff_2d(r, w, h))).transpose(Image.FLIP_TOP_BOTTOM) if cands else None

    if psm == 0x14 and len(inner) >= 88 + (w * h) // 2:
        clut, pix = inner[24:88], inner[88:88+(w*h)//2]
        pal = [(clut[i*4], clut[i*4+1], clut[i*4+2], (0 if clut[i*4+3]==0 else min(255, clut[i*4+3]*2)) if preserve_alpha else 255) for i in range(16)]
        out = bytearray(w * h * 4)
        for i, b in enumerate(pix):
            out[i*8:i*8+4] = bytes(pal[b & 0x0F])
            out[i*8+4:i*8+8] = bytes(pal[(b >> 4) & 0x0F])
        return Image.frombytes("RGBA", (w, h), bytes(out)).transpose(Image.FLIP_TOP_BOTTOM)

    if psm == 0x00 and len(inner) >= 24 + w * h * 4:
        buf = bytearray(inner[24:24+w*h*4])
        for i in range(3, len(buf), 4): buf[i] = min(255, buf[i]*2) if preserve_alpha else 255
        return Image.frombytes("RGBA", (w, h), bytes(buf)).transpose(Image.FLIP_TOP_BOTTOM)
    return None

def extract_gde_textures(gde_path: str, out_dir: str, skip: set = None) -> dict:
    os.makedirs(out_dir, exist_ok=True); skip = skip or set()
    buf = open(gde_path, "rb").read()
    pos, res = 0, {}
    while pos + 32 <= len(buf):
        idx = buf.find(b"GTEX", pos)
        if idx < 0: break
        sz = struct.unpack_from("<I", buf, idx + 4)[0]
        if sz < 48 or idx + 8 + sz > len(buf): pos = idx + 4; continue
        end, tl = idx + 8 + sz, struct.unpack_from("<I", buf, idx + 8)[0]
        if tl == 0 or tl > 256 or idx + 12 + tl > end: pos = idx + 4; continue
        tpath = buf[idx+12:idx+12+tl].rstrip(b"\x00").decode("latin1")
        png = safe_name(os.path.splitext(tpath)[0]) + ".png"
        if png not in skip:
            zipt = buf.find(b"ZIPT", idx + 12 + tl, end)
            if zipt >= 0:
                inner = buf[zipt+8:end]
                if inner[:4] != b"KAMU":
                    try: inner = zlib.decompress(inner[4:])
                    except Exception: inner = b""
                im = decode_kamu_texture(inner)
                if im: im.save(os.path.join(out_dir, png)); res[tpath] = png
        pos = end
    return res