#!/usr/bin/env python3
"""PSP toolkit entry point with the same -i/-o/--build options as the other consoles' toolkits.

It runs src/psp_recomp_pipeline.py, which always compiles the project it writes (with g++, or
through CMake with --bpr), so --build is accepted for RecompStudio but changes nothing.
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))
from psp_recomp_pipeline import build_project  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--input", "-i", required=True, help="Path to PSP .cso, .iso or decrypted .elf")
    parser.add_argument("--out", "-o", required=True, help="Output recompilation project directory")
    parser.add_argument("--build", action="store_true", help="Accepted for RecompStudio; the PSP pipeline always builds")
    parser.add_argument("--bpr", action="store_true", help="Draw on the GPU through BaiserPortableRenderer (builds with CMake)")
    args = parser.parse_args()
    build_project(args.input, args.out, bpr=args.bpr)


if __name__ == "__main__":
    main()
