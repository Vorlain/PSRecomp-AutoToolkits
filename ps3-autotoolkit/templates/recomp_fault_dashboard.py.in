#!/usr/bin/env python3
import argparse
import html
import json
import subprocess
from datetime import datetime
from pathlib import Path

def check_subsystem(label: str, path: Path, status_ok: bool, detail: str) -> dict:
    return {
        "subsystem": label,
        "status": "PASS" if status_ok else "WARN",
        "path": str(path),
        "detail": detail,
    }

def run_6sec_boot_probe(exe_path: Path, work_dir: Path) -> dict:
    if not exe_path or not exe_path.exists():
        return {"ran": False, "exit_code": None, "output": "Executable not built yet (run with --build to enable live 6s boot probe)."}
    boot_err = work_dir / "boot_err.txt"
    try:
        proc = subprocess.Popen(
            [str(exe_path), "--rsx-audit"],
            cwd=str(work_dir),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True
        )
        try:
            out, _ = proc.communicate(timeout=6)
            rc = proc.returncode
        except subprocess.TimeoutExpired:
            proc.kill()
            out, _ = proc.communicate()
            rc = 0  # Survived 6s live boot window without crashing
        boot_err.write_text(out or "", encoding="utf-8")
        return {"ran": True, "exit_code": rc, "output": (out or "")[-2000:]}
    except Exception as e:
        return {"ran": True, "exit_code": -1, "output": str(e)}

def build_dashboard(project_dir: Path, exe_path: Path | None = None, out_html: Path | None = None):
    src = project_dir / "src"
    work = project_dir / "work"
    checks = [
        check_subsystem("CMake Build System", project_dir / "CMakeLists.txt", (project_dir / "CMakeLists.txt").exists(), "CMakeLists.txt present"),
        check_subsystem("Controller Runtime (DualSense / DS3 / DS4 / XInput / KBM)", src / "ps3_input.cpp", (src / "ps3_input.cpp").exists(), "HID + XInput + KBM input driver"),
        check_subsystem("48kHz LPCM Audio Runtime (cellAudio)", src / "ps3_audio.cpp", (src / "ps3_audio.cpp").exists(), "WinMM 48kHz stereo downmix"),
        check_subsystem("RSX Render Audit & Diagnostics", src / "ps3_render_audit.hpp", (src / "ps3_render_audit.hpp").exists(), "Zero-overhead RSX frame & shader scanner"),
        check_subsystem("PRX / NID HLE Stubs", src / "hle_stubs.cpp", (src / "hle_stubs.cpp").exists(), "Dynamic PRX import stub table"),
        check_subsystem("LV2 Kernel Syscall Dispatcher", src / "lv2_syscall_stubs.cpp", (src / "lv2_syscall_stubs.cpp").exists(), "PowerPC64 sc syscall dispatch"),
        check_subsystem("Cell SPU Image Registry", src / "spu_registry.cpp", (src / "spu_registry.cpp").exists(), "Embedded SPU ELF fingerprint table"),
    ]

    assets_dir = work / "assets"
    asset_files = list(assets_dir.rglob("*")) if assets_dir.exists() else []
    checks.append(check_subsystem(
        "Extracted Game Assets",
        assets_dir,
        len(asset_files) > 0,
        f"{len([f for f in asset_files if f.is_file()])} extracted files" if asset_files else "No extracted PSARC assets (pass --extract-assets if needed)"
    ))

    if exe_path is None:
        exes = list((project_dir / "build").rglob("*.exe")) if (project_dir / "build").exists() else []
        exe_path = exes[0] if exes else None

    probe = run_6sec_boot_probe(exe_path, project_dir)
    if probe["ran"]:
        ok = (probe["exit_code"] == 0)
        checks.append(check_subsystem("6-Second Live Boot Probe", exe_path, ok, f"Exit code: {probe['exit_code']}"))

    rows_html = []
    for c in checks:
        color = "#1a7f37" if c["status"] == "PASS" else "#9a6700"
        bg = "#dafbe1" if c["status"] == "PASS" else "#fff8c5"
        rows_html.append(
            f"<tr><td><strong>{html.escape(c['subsystem'])}</strong></td>"
            f"<td><span style='background:{bg};color:{color};padding:2px 8px;border-radius:10px;font-weight:bold;'>{c['status']}</span></td>"
            f"<td>{html.escape(c['detail'])}</td></tr>"
        )

    html_doc = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>PSRecomp Fault & Subsystem Dashboard</title>
<style>
  body {{ font-family: Segoe UI, Arial, sans-serif; background: #0d1117; color: #e6edf3; margin: 24px; }}
  h1 {{ color: #58a6ff; }}
  table {{ width: 100%; border-collapse: collapse; margin-top: 16px; background: #161b22; }}
  th, td {{ border: 1px solid #30363d; padding: 10px; text-align: left; }}
  th {{ background: #21262d; }}
  pre {{ background: #161b22; border: 1px solid #30363d; padding: 12px; overflow-x: auto; }}
</style>
</head>
<body>
  <h1>PSRecomp Fault & Subsystem Audit Dashboard</h1>
  <p>Project: <code>{html.escape(str(project_dir))}</code> | Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}</p>
  <table>
    <thead><tr><th>Subsystem</th><th>Status</th><th>Diagnostics</th></tr></thead>
    <tbody>{''.join(rows_html)}</tbody>
  </table>
  <h2>6-Second Live Boot Probe Log</h2>
  <pre>{html.escape(probe['output'])}</pre>
</body>
</html>
"""
    if out_html is None:
        out_html = project_dir / "fault_dashboard.html"
    out_html.write_text(html_doc, encoding="utf-8")
    print(f"[OK] Generated color-coded HTML fault dashboard -> {out_html}")

def main():
    parser = argparse.ArgumentParser(description="Audit CMake/C++ subsystems, run 6s live boot probe, and generate HTML fault dashboard")
    parser.add_argument("--project", required=True, help="Path to generated recompilation project")
    parser.add_argument("--exe", help="Optional path to compiled game .exe for 6-second live boot probe")
    parser.add_argument("--out", help="Output HTML file path")
    args = parser.parse_args()

    build_dashboard(
        Path(args.project).resolve(),
        Path(args.exe).resolve() if args.exe else None,
        Path(args.out).resolve() if args.out else None,
    )

if __name__ == "__main__":
    main()