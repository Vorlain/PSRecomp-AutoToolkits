#!/usr/bin/env python3
import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SCRIPTS = ROOT / "scripts"

def run_step(script_name: str, args: list[str]):
    print(f"\n{'='*60}\n[PS5 PROSPERO PIPELINE] Running {script_name}\n{'='*60}")
    res = subprocess.run([sys.executable, str(SCRIPTS / script_name)] + args)
    if res.returncode != 0:
        sys.exit(res.returncode)

def main():
    parser = argparse.ArgumentParser(description="PS5 (Prospero Zen 2) Static Binary Re-Linker & Auto-Toolkit")
    parser.add_argument("--input", "-i", required=True, help="Path to PS5 .pkg, unpacked folder, or eboot.bin")
    parser.add_argument("--out", "-o", required=True, help="Output recompilation project directory")
    parser.add_argument("--patch-tls", action="store_true", default=True, help="Rewrite FS-relative TLS & Prospero syscalls")
    parser.add_argument("--aot-agc", action="store_true", default=True, help="Carve & AOT compile RDNA2/AGC shaders to Vulkan 1.3 SPIR-V")
    parser.add_argument("--unlock-fps", action="store_true", default=True, help="Patch sceVideoOutSetFlipRate for 60/120 FPS VRR")
    parser.add_argument("--dualsense", action="store_true", default=True, help="Enable DualSense adaptive triggers & haptics bridge")
    parser.add_argument("--build", action="store_true", help="Configure & build CMake project")
    args = parser.parse_args()

    out_dir = Path(args.out).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    run_step("01_ingest_prospero.py", ["--input", args.input, "--out", str(out_dir)])
    run_step("02_prospero_nid_scan.py", ["--project", str(out_dir)])

    relink_args = ["--project", str(out_dir)]
    if args.patch_tls:
        relink_args.append("--patch-tls")
    if args.aot_agc:
        relink_args.append("--aot-agc")
    run_step("03_relink_zen2_agc.py", relink_args)
    fps_args = ["--project", str(out_dir)]
    if args.unlock_fps:
        fps_args.append("--unlock-fps")
    run_step("05_trophy_60fps_bridge.py", fps_args)

    build_args = ["--project", str(out_dir)]
    if args.dualsense:
        build_args.append("--dualsense")
    if args.build:
        build_args.append("--build")
    run_step("04_scaffold_build.py", build_args)
    print(f"\n[DONE] PS5 Prospero Re-Link Project ready at: {out_dir}")

if __name__ == "__main__":
    main()

