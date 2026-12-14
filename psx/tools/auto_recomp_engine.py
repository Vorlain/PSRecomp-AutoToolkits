#!/usr/bin/env python3
import argparse, os, shutil, subprocess
from psx_extract import extract_from_disc, parse_psx_exe
from psx_exe_recomp import lift_exe_to_cpp

def main():
    ap = argparse.ArgumentParser(description="PSX Auto-Recomp Engine")
    ap.add_argument("name", help="Project name (e.g. TinyTank)")
    ap.add_argument("input", help="Path to PS1 .BIN/.ISO or PS-X EXE")
    ap.add_argument("-o", "--out-root", default=r"D:\Recompile Projects", help="Parent output folder")
    args = ap.parse_args()

    psx_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    proj_dir = os.path.join(args.out_root, f"{args.name}_Recomp")
    game_dir = os.path.join(proj_dir, "GameData")
    src_dir  = os.path.join(proj_dir, "src")
    os.makedirs(game_dir, exist_ok=True)
    os.makedirs(src_dir, exist_ok=True)

    if args.input.lower().endswith((".bin", ".iso", ".img")):
        exe_path = extract_from_disc(args.input, game_dir)
        with open(os.path.join(game_dir, "DISC_PATH.txt"), "w", encoding="utf-8") as df:
            df.write(os.path.abspath(args.input))
    else:
        exe_path = os.path.join(game_dir, os.path.basename(args.input))
        shutil.copy2(args.input, exe_path)

    boot_exe = os.path.join(game_dir, "BOOT.EXE")
    if os.path.abspath(exe_path) != os.path.abspath(boot_exe):
        shutil.copy2(exe_path, boot_exe)

    info = parse_psx_exe(boot_exe)
    lift_exe_to_cpp(info, src_dir, os.path.join(game_dir, "overlays.json"))

    shutil.copytree(os.path.join(psx_root, "psx_baseline"), os.path.join(proj_dir, "psx_baseline"), dirs_exist_ok=True)
    with open(os.path.join(psx_root, "CMakeLists.txt"), "r", encoding="utf-8") as f:
        cmake_txt = f.read().replace("project(PSX_Recomp C CXX)", f"project({args.name}_Recomp C CXX)")
    with open(os.path.join(proj_dir, "CMakeLists.txt"), "w", encoding="utf-8") as f:
        f.write(cmake_txt)

    build_dir = os.path.join(proj_dir, "build")
    subprocess.run(["cmake", "-S", proj_dir, "-B", build_dir], check=True)
    subprocess.run(["cmake", "--build", build_dir, "--config", "Release"], check=True)
    print(f"\n[PSX_AUTO] Built {args.name}_Recomp -> {os.path.join(build_dir, 'Release', args.name + '_Recomp.exe')}")

if __name__ == "__main__":
    main()
