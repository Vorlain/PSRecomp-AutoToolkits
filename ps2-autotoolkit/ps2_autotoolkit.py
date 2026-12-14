#!/usr/bin/env python3
"""PS2 toolkit entry point with the same -i/-o/--build options as the other consoles' toolkits.

It does what Create_New_PS2_Project.bat does: copies the runtime (ps2_baseline, ps2_cpp,
CMakeLists.txt) into the project, copies an .iso to GameData/disc.iso, and runs
tools/ps2_elf_recomp.py. With --build it also configures and builds the project with CMake.
tools/auto_recomp_engine.py (Launch_PS2Recomp.bat) then boots and refines a built project.
"""
import argparse
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--input", "-i", required=True, help="Path to a PS2 .iso or SLUS_* ELF")
    parser.add_argument("--out", "-o", required=True, help="Output recompilation project directory")
    parser.add_argument("--build", action="store_true", help="Configure & build the CMake project")
    args = parser.parse_args()

    src, proj = Path(args.input), Path(args.out)
    (proj / "GameData").mkdir(parents=True, exist_ok=True)
    for d in ("ps2_baseline", "ps2_cpp"):
        shutil.copytree(ROOT / d, proj / d, dirs_exist_ok=True)
    for f in ("CMakeLists.txt", ".gitignore"):
        shutil.copy2(ROOT / f, proj / f)
    if src.suffix.lower() == ".iso":
        shutil.copy2(src, proj / "GameData" / "disc.iso")

    steps = [[sys.executable, str(ROOT / "tools" / "ps2_elf_recomp.py"), str(src), str(proj)]]
    if args.build:
        steps += [["cmake", "-S", str(proj), "-B", str(proj / "build"), "-DCMAKE_BUILD_TYPE=Release"],
                  ["cmake", "--build", str(proj / "build"), "--config", "Release"]]
    for cmd in steps:
        res = subprocess.run(cmd)
        if res.returncode != 0:
            print(f"[ERROR] {' '.join(cmd[:2])} failed with exit code {res.returncode}")
            sys.exit(res.returncode)
    print(f"[OK] PS2 project in {proj}")


if __name__ == "__main__":
    main()
