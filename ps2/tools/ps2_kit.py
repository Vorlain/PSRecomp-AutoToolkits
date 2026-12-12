import argparse, json, os
from ps2_toolkit.iso_archive import extract_iso
from ps2_toolkit.gs_textures import extract_gde_textures
from ps2_toolkit.gmdl_geometry import export_gde_meshes, deduplicate_obj_uvs
from ps2_toolkit.terrain_audio import decode_vag_to_wav, export_tkp_heightmap

def main():
    p = argparse.ArgumentParser(prog="ps2_kit", description="Unified PS2 ISO, GS Texture, GMDL Mesh, Audio & Terrain Toolkit")
    sub = p.add_subparsers(dest="cmd", required=True)

    p1 = sub.add_parser("extract-iso", help="Extract all files and SHA-256 manifest from a PS2 ISO-9660 image")
    p1.add_argument("iso")
    p1.add_argument("--out", default="iso_extracted")
    p1.add_argument("--manifest", default="iso_manifest.json")

    p2 = sub.add_parser("extract-gde", help="Decode GS textures and export GMDL meshes from a .GDE archive")
    p2.add_argument("gde")
    p2.add_argument("--out", required=True)

    p3 = sub.add_parser("dedup-uvs", help="Deduplicate vt coordinates across all .obj files in a folder")
    p3.add_argument("mesh_dir")

    p4 = sub.add_parser("vag-to-wav", help="Decode Sony SPU2 VAG ADPCM audio to 16-bit PCM WAV")
    p4.add_argument("vag")
    p4.add_argument("wav")

    p5 = sub.add_parser("tkp-to-png", help="Export a PS2 .TKP terrain heightmap to PNG")
    p5.add_argument("tkp")
    p5.add_argument("png")

    a = p.parse_args()
    if a.cmd == "extract-iso":
        res = extract_iso(a.iso, a.out, a.manifest)
        print(f"[OK] Extracted {res['file_count']} files -> {a.out}")
    elif a.cmd == "extract-gde":
        t = extract_gde_textures(a.gde, os.path.join(a.out, "textures"))
        m = export_gde_meshes(a.gde, a.out)
        print(f"[OK] Extracted {len(t)} textures, {m['exported']} meshes -> {a.out}")
    elif a.cmd == "dedup-uvs":
        tb = ta = 0
        for fn in sorted(os.listdir(a.mesh_dir)):
            if fn.endswith(".obj"):
                b, x = deduplicate_obj_uvs(os.path.join(a.mesh_dir, fn))
                tb += b; ta += x
        print(f"[OK] Deduplicated UVs: {tb} -> {ta}")
    elif a.cmd == "vag-to-wav":
        samples = decode_vag_to_wav(open(a.vag, "rb").read(), a.wav)
        print(f"[OK] Decoded {samples} audio samples -> {a.wav}")
    elif a.cmd == "tkp-to-png":
        w, h = export_tkp_heightmap(a.tkp, a.png)
        print(f"[OK] Exported {w}x{h} terrain heightmap -> {a.png}")

if __name__ == "__main__":
    main()