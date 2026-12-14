#!/usr/bin/env python3
import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SCRIPTS = ROOT / "scripts"

def run_step(script_name: str, args: list[str]):
    print(f"\n{'='*60}\n[PS VITA PIPELINE] Running {script_name}\n{'='*60}")
    res = subprocess.run([sys.executable, str(SCRIPTS / script_name)] + args)
    if res.returncode != 0:
        sys.exit(res.returncode)

def main():
    parser = argparse.ArgumentParser(description="PS Vita Static Recompilation Auto-Toolkit")
    parser.add_argument("--input", "-i", required=True, help="Path to .vpk, decrypted game folder, or eboot.bin")
    parser.add_argument("--out", "-o", required=True, help="Output recompilation project directory")
    parser.add_argument("--neon-simd", action="store_true", default=True, help="Lift ARM NEON to x86 SSE/AVX2")
    parser.add_argument("--touch-map", action="store_true", default=True, help="Enable mouse/stick touch & gyro mapping")
    parser.add_argument("--res-scale", type=int, default=2, choices=[1, 2, 3, 4], help="SceGxm internal resolution multiplier (1x-4x)")
    parser.add_argument("--build", action="store_true", help="Configure & build CMake project")
    args = parser.parse_args()

    out_dir = Path(args.out).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    run_step("01_ingest_vpk.py", ["--input", args.input, "--out", str(out_dir)])
    run_step("02_arm_nid_scan.py", ["--project", str(out_dir)])

    lift_args = ["--project", str(out_dir)]
    if args.neon_simd:
        lift_args.append("--neon-simd")
    run_step("03_lift_arm_gxm.py", lift_args)

    run_step("05_vita_hd_scale_suprx.py", ["--project", str(out_dir), "--res-scale", str(args.res_scale)])

    build_args = ["--project", str(out_dir)]
    if args.touch_map:
        build_args.append("--touch-map")
    if args.build:
        build_args.append("--build")
    run_step("04_scaffold_build.py", build_args)
    print(f"\n[DONE] PS Vita Recompilation Project ready at: {out_dir}")

if __name__ == "__main__":
    main()
