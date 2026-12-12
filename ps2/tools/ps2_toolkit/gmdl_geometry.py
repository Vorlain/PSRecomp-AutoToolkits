import math, os, struct
from PIL import Image
from .iso_archive import safe_name

def decode_strip_slice(indices, st_off: int, st_cnt: int, v_count: int) -> list:
    faces, run = [], []
    for raw_idx in indices[st_off : min(len(indices), st_off + st_cnt)]:
        if raw_idx == 0xFFFF:
            run = []; continue
        v, adc = raw_idx & 0x7FFF, (raw_idx & 0x8000) != 0
        run.append(v)
        if not adc and len(run) >= 3:
            a, b, c = run[-3], run[-2], run[-1]
            if a != b and b != c and a != c and max(a, b, c) < v_count:
                faces.append((a + 1, b + 1, c + 1) if (len(run) % 2) == 1 else (b + 1, a + 1, c + 1))
    return faces

def export_gde_meshes(gde_path: str, bundle_dir: str, skip_objs: set = None) -> dict:
    skip_objs = skip_objs or set()
    mesh_dir, orig_dir = os.path.join(bundle_dir, "meshes"), os.path.join(bundle_dir, "_orig_mtl")
    os.makedirs(mesh_dir, exist_ok=True); os.makedirs(orig_dir, exist_ok=True)
    buf = open(gde_path, "rb").read()

    gmat_to_tex, pos = {}, 0
    while pos + 16 <= len(buf):
        idx = buf.find(b"GMAT", pos)
        if idx < 0: break
        sz = struct.unpack_from("<I", buf, idx + 4)[0]
        if 24 <= sz <= 16384 and idx + 8 + sz <= len(buf):
            end, cur = idx + 8 + sz, idx + 8
            l1 = struct.unpack_from("<I", buf, cur)[0]
            if l1 == 0: cur += 4; l1 = struct.unpack_from("<I", buf, cur)[0]
            if 0 < l1 < 128 and cur + 8 + l1 <= end:
                gdm = buf[cur+4:cur+4+l1].rstrip(b"\x00").decode("latin1"); cur += 4 + l1
                l2 = struct.unpack_from("<I", buf, cur)[0]
                if 0 < l2 < 128 and cur + 4 + l2 <= end:
                    mat = buf[cur+4:cur+4+l2].rstrip(b"\x00").decode("latin1")
                    gsub = buf.find(b"GTEX", cur + 4 + l2, end)
                    if gsub >= 0:
                        tl = struct.unpack_from("<I", buf, gsub + 4)[0]
                        if 0 < tl < 128 and gsub + 8 + tl <= end:
                            tpath = buf[gsub+8:gsub+8+tl].rstrip(b"\x00").decode("latin1")
                            gmat_to_tex[f"{gdm}::{mat}"] = safe_name(os.path.splitext(tpath)[0]) + ".png"
            pos = end
        else:
            pos = idx + 4

    pos, count = 0, 0
    while pos + 16 <= len(buf):
        idx = buf.find(b"GMDL", pos)
        if idx < 0: break
        sz = struct.unpack_from("<I", buf, idx + 4)[0]
        if sz < 64 or idx + 8 + sz > len(buf): pos = idx + 4; continue
        end, cur = idx + 8 + sz, idx + 8
        l1 = struct.unpack_from("<I", buf, cur)[0]
        if l1 == 0: cur += 4; l1 = struct.unpack_from("<I", buf, cur)[0]
        if l1 == 0 or l1 > 256 or cur + 8 + l1 > end: pos = idx + 4; continue
        gdm = buf[cur+4:cur+4+l1].rstrip(b"\x00").decode("latin1"); cur += 4 + l1
        l2 = struct.unpack_from("<I", buf, cur)[0]
        if l2 == 0 or l2 > 256 or cur + 4 + l2 > end: pos = idx + 4; continue
        obj = buf[cur+4:cur+4+l2].rstrip(b"\x00").decode("latin1"); cur += 4 + l2

        base = f"{safe_name(os.path.splitext(os.path.basename(gdm))[0])}__{safe_name(obj)}"
        if (base + ".obj") in skip_objs: pos = end; continue
        posi_i, strp_i = buf.find(b"POSI", cur, end), buf.find(b"STRP", cur, end)
        if posi_i < 0 or strp_i < 0: pos = end; continue
        vc = struct.unpack_from("<I", buf, posi_i - 4)[0]
        if vc == 0 or struct.unpack_from("<I", buf, posi_i + 4)[0] != vc * 12: pos = end; continue

        verts = [struct.unpack_from("<3f", buf, posi_i + 8 + i * 12) for i in range(vc)]
        nrm_i = buf.find(b"NORM", posi_i, end)
        norms = [struct.unpack_from("<3f", buf, nrm_i + 8 + i * 12) for i in range(vc)] if (nrm_i >= 0 and struct.unpack_from("<I", buf, nrm_i + 4)[0] == vc * 12) else []
        uv_i = buf.find(b"UVUV", posi_i, end)
        uvs = [struct.unpack_from("<2f", buf, uv_i + 8 + i * 8) for i in range(vc)] if (uv_i >= 0 and struct.unpack_from("<I", buf, uv_i + 4)[0] == vc * 8) else []

        mats, mats_i = [], buf.find(b"MATS", cur, end)
        if mats_i >= 0:
            mc, me = mats_i + 12, mats_i + 8 + struct.unpack_from("<I", buf, mats_i + 4)[0]
            while mc + 12 <= me and buf[mc:mc+4] == b"GMAT":
                ml1 = struct.unpack_from("<I", buf, mc + 4)[0]
                mg = buf[mc+8:mc+8+ml1].rstrip(b"\x00").decode("latin1"); mc += 8 + ml1
                ml2 = struct.unpack_from("<I", buf, mc)[0]
                mn = buf[mc+4:mc+4+ml2].rstrip(b"\x00").decode("latin1"); mc += 4 + ml2
                mats.append(f"{mg}::{mn}")

        sc = struct.unpack_from("<I", buf, strp_i + 8)[0]
        sarr = struct.unpack_from(f"<{sc}H", buf, strp_i + 12)
        subs, sset_i = [], buf.find(b"SSET", cur, end)
        if sset_i >= 0:
            ssz, cnt = struct.unpack_from("<II", buf, sset_i + 4)
            p, se = sset_i + 12, min(end, sset_i + 8 + ssz)
            for _ in range(cnt):
                if p + 32 > se: break
                mi, _, _, _, _, po, pc, ns = struct.unpack_from("<8I", buf, p)
                p += 32 + ns * 28
                subs.append((mi, min(po, sc), min(pc, max(0, sc - po))))

        used = {}
        with open(os.path.join(mesh_dir, base + ".obj"), "w", encoding="utf-8", newline="\n") as f:
            f.write(f"mtllib {base}.mtl\n")
            for x, y, z in verts: f.write(f"v {x:.6f} {y:.6f} {z:.6f}\n")
            for u, v in uvs: f.write(f"vt {u:.6f} {v:.6f}\n")
            for nx, ny, nz in norms: f.write(f"vn {nx:.6f} {ny:.6f} {nz:.6f}\n")
            for si, (mi, po, pc) in enumerate(subs if subs else [(0, 0, sc)]):
                mk = mats[mi] if mi < len(mats) else f"mat_{mi}"
                mt = f"{safe_name(mk)}_MAT{si}"
                used[mt] = gmat_to_tex.get(mk, "")
                faces = decode_strip_slice(sarr, po, pc, vc) if pc > 0 else []
                if faces:
                    f.write(f"usemtl {mt}\n")
                    for a, b, c in faces:
                        if uvs and norms: f.write(f"f {a}/{a}/{a} {b}/{b}/{b} {c}/{c}/{c}\n")
                        elif uvs: f.write(f"f {a}/{a} {b}/{b} {c}/{c}\n")
                        else: f.write(f"f {a} {b} {c}\n")
        me_l, mo_l = [], []
        for mt, png in used.items():
            me_l.append(f"newmtl {mt}\nKd 1.0 1.0 1.0\n")
            mo_l.append(f"newmtl {mt}\nKd 1.0 1.0 1.0\n")
            if png:
                me_l.append(f"map_Kd ..\\textures\\{png}\n")
                mo_l.append(f"map_Kd {png}\n")
        open(os.path.join(mesh_dir, base + ".mtl"), "w", encoding="utf-8", newline="\n").writelines(me_l)
        open(os.path.join(orig_dir, base + ".mtl"), "w", encoding="utf-8", newline="\n").writelines(mo_l)
        count += 1; pos = end
    return {"exported": count}

def deduplicate_obj_uvs(obj_path: str) -> tuple:
    lines = open(obj_path, "r", encoding="utf-8", errors="ignore").readlines()
    vts = [ln for ln in lines if ln.startswith("vt ")]
    if len(vts) < 2: return (len(vts), len(vts))
    uniq, vmap, o2n = [], {}, [0] * (len(vts) + 1)
    for i, ln in enumerate(vts, 1):
        k = ln.strip()
        if k not in vmap: uniq.append(ln); vmap[k] = len(uniq)
        o2n[i] = vmap[k]
    if len(uniq) == len(vts): return (len(vts), len(uniq))
    out, done = [], False
    for ln in lines:
        if ln.startswith("vt "):
            if not done: out.extend(uniq); done = True
            continue
        if ln.startswith("f "):
            nt = []
            for t in ln.split()[1:]:
                p = t.split("/")
                if len(p) >= 2 and p[1]: p[1] = str(o2n[int(p[1])])
                nt.append("/".join(p))
            out.append("f " + " ".join(nt) + "\n"); continue
        out.append(ln)
    open(obj_path, "w", encoding="utf-8", newline="\n").writelines(out)
    return (len(vts), len(uniq))