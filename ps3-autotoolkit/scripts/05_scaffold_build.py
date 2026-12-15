#!/usr/bin/env python3
import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

TOOLKIT_ROOT = Path(__file__).resolve().parent.parent

def render_template(tpl_path: Path, dest_path: Path, subs: dict):
    text = tpl_path.read_text(encoding="utf-8")
    for k, v in subs.items():
        text = text.replace(f"{{{{{k}}}}}", str(v))
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    dest_path.write_text(text, encoding="utf-8")

# Copy shared DualSense / DualShock 4 / XInput controller headers into generated PS3 project
def _inject_common_input(proj_dir):
    import shutil
    common_dir = Path(__file__).resolve().parents[2] / "common"
    src_dir = Path(proj_dir) / "src"
    src_dir.mkdir(parents=True, exist_ok=True)
    for hdr in ("recomp_input.hpp", "recomp_sony_hid.hpp", "recomp_netplay.hpp", "recomp_execution_engine.hpp"):
        if (common_dir / hdr).exists():
            shutil.copy2(common_dir / hdr, src_dir / hdr)

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", required=True)
    parser.add_argument("--runtime", required=True)
    parser.add_argument("--build", action="store_true")
    args = parser.parse_args()

    proj = Path(args.project)
    meta_file = proj / "work" / "title_meta.json"
    meta = json.loads(meta_file.read_text(encoding="utf-8")) if meta_file.exists() else {}

    title_id = meta.get("TITLE_ID", "BLUS00000").strip()
    title_name = meta.get("TITLE", proj.name).strip()
    target_name = "".join(c if c.isalnum() else "_" for c in title_name) or "ps3_recomp_app"

    subs = {
        "TARGET_NAME": target_name,
        "TITLE_ID": title_id,
        "TITLE_NAME": title_name,
        "RUNTIME_DIR": Path(args.runtime).as_posix(),
    }

    tpl_dir = TOOLKIT_ROOT / "templates"
    render_template(tpl_dir / "CMakeLists.txt.in", proj / "CMakeLists.txt", subs)
    render_template(tpl_dir / "config.toml.in", proj / "config.toml", subs)
    render_template(tpl_dir / "main.cpp.in", proj / "src" / "main.cpp", subs)
    render_template(tpl_dir / "ps3_input.hpp.in", proj / "src" / "ps3_input.hpp", subs)
    render_template(tpl_dir / "ps3_input.cpp.in", proj / "src" / "ps3_input.cpp", subs)
    render_template(tpl_dir / "ps3_audio.hpp.in", proj / "src" / "ps3_audio.hpp", subs)
    render_template(tpl_dir / "ps3_audio.cpp.in", proj / "src" / "ps3_audio.cpp", subs)
    render_template(tpl_dir / "ps3_render_audit.hpp.in", proj / "src" / "ps3_render_audit.hpp", subs)
    render_template(tpl_dir / "auto_rsx_audit.ps1.in", proj / "tools" / "auto_rsx_audit.ps1", subs)
    render_template(tpl_dir / "auto_fault_logger.ps1.in", proj / "tools" / "auto_fault_logger.ps1", subs)
    render_template(tpl_dir / "recomp_fault_dashboard.py.in", proj / "tools" / "recomp_fault_dashboard.py", subs)
    render_template(tpl_dir / "recomp_manifest.json.in", proj / "recomp_manifest.json", subs)
    render_template(
        tpl_dir / ".github" / "workflows" / "build-windows.yml.in",
        proj / ".github" / "workflows" / "build-windows.yml",
        subs
    )

    shutil.copy2(tpl_dir / "gitignore.in", proj / ".gitignore")
    _inject_common_input(proj)
    print("[OK] Scaffolded CMakeLists.txt, Input, Audio, RSX Render Audit, Auto Fault Logger, RecompLauncher manifest & GitHub CI.")

    if args.build:
        missing = [tool for tool in ("cmake", "ninja") if shutil.which(tool) is None]
        if missing:
            print(f"[ERROR] --build needs {' and '.join(missing)} on PATH. Install CMake and Ninja "
                  "(and a C++ compiler), or run without --build.")
            sys.exit(1)
        build_dir = proj / "build"
        # Ninja is a single-configuration generator: the build type is chosen when
        # configuring (--config only matters to multi-configuration generators).
        steps = [
            ["cmake", "-S", str(proj), "-B", str(build_dir), "-G", "Ninja", "-DCMAKE_BUILD_TYPE=Release"],
            ["cmake", "--build", str(build_dir), "--config", "Release"],
        ]
        for cmd in steps:
            res = subprocess.run(cmd)
            if res.returncode != 0:
                print(f"[ERROR] {' '.join(cmd[:2])} failed with exit code {res.returncode}")
                sys.exit(res.returncode)

    # Generate color-coded HTML fault dashboard & run 6-second live boot probe if built
    subprocess.run([sys.executable, str(proj / "tools" / "recomp_fault_dashboard.py"), "--project", str(proj)], check=False)

if __name__ == "__main__":
    main()


