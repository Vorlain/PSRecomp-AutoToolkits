#!/usr/bin/env python3
import argparse
import shutil
from pathlib import Path

FORBIDDEN_EXTS = {".bin", ".self", ".sprx", ".elf", ".prx", ".iso", ".pkg", ".rap", ".edat", ".sdat"}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", required=True)
    args = parser.parse_args()

    proj = Path(args.project)
    work_dir = proj / "work"
    if work_dir.exists():
        shutil.rmtree(work_dir)
        print("[CLEAN] Removed work/ staging directory.")

    removed = 0
    for f in proj.rglob("*"):
        if f.is_file() and f.suffix.lower() in FORBIDDEN_EXTS:
            f.unlink()
            removed += 1
    print(f"[CLEAN] Public tree verified ({removed} binary asset files removed).")


if __name__ == "__main__":
    main()
