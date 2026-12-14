#!/usr/bin/env python3
import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SCRIPTS = ROOT / "scripts"

def run_step(script_name: str, args: list[str]):
    print(f"\n{'='*60}\n[PSX PIPELINE] Running {script_name}\n{'='*60}")
    res = subprocess.run([sys.executable, str(SCRIPTS / script_name)] + args)
    if res.returncode != 0:
        sys.exit(res.returncode)

def main():
    parser = argparse.ArgumentParser(description="PS1 (PSX) Static Recompilation Auto-Toolkit")
    parser.add_argument("--input", "-i", required=True, help="Path to PS-X .exe, .bin, .cue, or .iso")
    parser.add_argument("--out", "-o", required=True, help="Output recompilation project directory")
    parser.add_argument("--pgxp", action="store_true", default=True, help="Enable PGXP sub-pixel vertex precision")
    parser.add_argument("--widescreen", action="store_true", default=True, help="Inject 16:9 GTE aspect-ratio matrix patch")
    parser.add_argument("--unlock-60fps", action="store_true", default=True, help="Scan & patch VSync frame limiters for 60 FPS")
    parser.add_argument("--build", action="store_true", help="Configure & build CMake project")
    args = parser.parse_args()

    out_dir = Path(args.out).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    run_step("01_ingest_disc.py", ["--input", args.input, "--out", str(out_dir)])
    run_step("02_bios_psyq_scan.py", ["--project", str(out_dir)])

    lift_args = ["--project", str(out_dir)]
    if args.pgxp:
        lift_args.append("--pgxp")
    if args.widescreen:
        lift_args.append("--widescreen")
    run_step("03_lift_r3000a_gte.py", lift_args)

    xa_args = ["--project", str(out_dir), "--disc", args.input]
    if args.unlock_60fps:
        xa_args.append("--enable-60fps")
    run_step("05_extract_xa_audio_60fps.py", xa_args)

    build_args = ["--project", str(out_dir)]
    if args.build:
        build_args.append("--build")
    run_step("04_scaffold_build.py", build_args)
    print(f"\n[DONE] PSX Recompilation Project ready at: {out_dir}")

if __name__ == "__main__":
    main()
