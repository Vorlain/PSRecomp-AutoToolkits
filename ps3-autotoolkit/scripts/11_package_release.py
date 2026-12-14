#!/usr/bin/env python3
import argparse
import json
import re
import shutil
import zipfile
from pathlib import Path

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", required=True)
    args = parser.parse_args()

    proj = Path(args.project)
    meta_file = proj / "work" / "title_meta.json"
    meta = json.loads(meta_file.read_text(encoding="utf-8")) if meta_file.exists() else {}

    title_id = meta.get("TITLE_ID", "BLUS00000").strip()
    title_name = meta.get("TITLE", proj.name).strip()

    dist_dir = proj / "dist"
    stage = dist_dir / f"{title_id}_Windows_x64"
    if stage.exists():
        shutil.rmtree(stage)
    stage.mkdir(parents=True, exist_ok=True)

    # Copy the game executable if it was built: the one recomp_manifest.json names. A
    # plain *.exe search also finds the probe programs CMake compiles under CMakeFiles/.
    manifest_file = proj / "recomp_manifest.json"
    exe_name = json.loads(manifest_file.read_text(encoding="utf-8")).get("executable", "") if manifest_file.exists() else ""
    build_dir = proj / "build"
    built = []
    if exe_name and build_dir.exists():
        built = sorted((p for p in build_dir.rglob(exe_name) if "CMakeFiles" not in p.relative_to(build_dir).parts),
                       key=lambda p: len(p.parts))
    if built:
        shutil.copy2(built[0], stage / exe_name)
    elif build_dir.exists():
        print(f"[WARN] {exe_name or 'the executable'} not found under build/; the zip holds no executable.")

    # The zip is the Windows x64 build, so it takes run_online.bat; run_online.sh starts a
    # binary without .exe, which this step does not package.
    # run_online.bat belongs to --online psnr, which adds a [network] section to config.toml.
    # 05_scaffold_build.py writes config.toml afresh on every run, so after a run without
    # --online the section is gone while an earlier run's launcher is still in the folder.
    config = proj / "config.toml"
    online = config.exists() and re.search(r"^\s*\[network\]", config.read_text(encoding="utf-8"), re.M)
    for cfg in ("config.toml", "recomp_manifest.json") + (("run_online.bat",) if online else ()):
        if (proj / cfg).exists():
            shutil.copy2(proj / cfg, stage / cfg)

    audit_script = proj / "tools" / "auto_rsx_audit.ps1"
    if audit_script.exists():
        (stage / "tools").mkdir(exist_ok=True)
        shutil.copy2(audit_script, stage / "tools" / "auto_rsx_audit.ps1")

    readme_rel = (
        f"# {title_name} ({title_id}) — Static Recompilation Release\n\n"
        "## Clean-Room Notice\n"
        "This release contains **no copyrighted Sony firmware, keys, or game assets**.\n"
        "Supply your own legally dumped game files in the `game_data/` folder alongside the executable.\n\n"
        "## Controls\n"
        "- **DualSense (PS5) / DualShock 4 / DualShock 3**: Plug-and-play USB/Bluetooth HID\n"
        "- **Xbox / XInput Controllers**: Automatic fallback\n"
        "- **Keyboard & Mouse**: WASD (Left Stick), IJKL (Face Buttons), Q/E (L1/R1), 1/3 or Left Click (L2/R2), Space (Start)\n"
    )
    (stage / "README_RELEASE.md").write_text(readme_rel, encoding="utf-8")

    zip_path = dist_dir / f"{title_id}_Windows_x64.zip"
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for f in stage.rglob("*"):
            if f.is_file():
                zf.write(f, f.relative_to(stage))

    print(f"[OK] Packaged release archive -> {zip_path}")

if __name__ == "__main__":
    main()