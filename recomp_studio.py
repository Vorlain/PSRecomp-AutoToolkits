#!/usr/bin/env python3
import argparse
import re
import subprocess
import sys
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "common"))
import recomp_theme  # noqa: E402  (common/recomp_theme.py)

TOOLKIT_MAP = {
    "PS1 (PSX)": ROOT / "psx-autotoolkit" / "psx_autotoolkit.py",
    "PSP": ROOT / "psp-autotoolkit" / "psp_autotoolkit.py",
    "PS Vita": ROOT / "psvita-autotoolkit" / "psvita_autotoolkit.py",
    "PS2": ROOT / "ps2-autotoolkit" / "ps2_autotoolkit.py",
    "PS3": ROOT / "ps3-autotoolkit" / "ps3_autotoolkit.py",
    "PS4": ROOT / "ps4-autotoolkit" / "ps4_autotoolkit.py",
    "PS5": ROOT / "ps5-autotoolkit" / "ps5_autotoolkit.py",
}

def detect_console(target: Path) -> str:
    name_up = target.name.upper()
    ext = target.suffix.lower()

    if ext == ".vpk" or re.search(r"PCS[A-Z]\d{5}", name_up):
        return "PS Vita"
    if re.search(r"PPSA\d{5}", name_up):
        return "PS5"
    if re.search(r"CUSA\d{5}", name_up):
        return "PS4"
    if re.search(r"B[CL][EUJ][SM]\d{5}", name_up):
        return "PS3"
    if re.search(r"U[CL][EUJ][SM]\d{5}", name_up) or ext == ".cso":
        return "PSP"
    if re.search(r"S[CL][EUJ][SM]_\d{3}\.\d{2}", name_up):
        return "PS1 (PSX)"

    if target.is_dir():
        if (target / "PS3_GAME").exists() or (target / "PARAM.SFO").exists():
            return "PS3"
        if (target / "sce_sys" / "param.json").exists():
            return "PS5"
        if (target / "sce_sys" / "param.sfo").exists():
            sfo_raw = (target / "sce_sys" / "param.sfo").read_bytes()
            if b"CUSA" in sfo_raw:
                return "PS4"
            if b"PCS" in sfo_raw:
                return "PS Vita"
        if (target / "PSP_GAME").exists():
            return "PSP"
        if (target / "SYSTEM.CNF").exists():
            cnf = (target / "SYSTEM.CNF").read_text(errors="ignore").upper()
            return "PS2" if "BOOT2" in cnf else "PS1 (PSX)"

    if target.is_file():
        head = target.read_bytes()[:65536]
        if head.startswith(b"PS-X EXE") or b"BOOT = CDROM:\\" in head.upper():
            return "PS1 (PSX)"
        if b"BOOT2 = CDROM0:\\" in head.upper():
            return "PS2"
        if b"PPSA" in head:
            return "PS5"
        if b"CUSA" in head:
            return "PS4"
        if b"PCSG" in head or b"PCSE" in head or b"PCSA" in head or b"PCSB" in head:
            return "PS Vita"
        if head.startswith(b"SCE\x00"):
            return "PS3"

    return "PS3"

def launch_gui():
    root = tk.Tk()
    root.title("PSRecomp Studio — Universal PS1–PS5 Auto-Toolkit")
    root.geometry("580x270")

    in_var = tk.StringVar()
    out_var = tk.StringVar(value=str(ROOT / "_local_tests" / "recomp_out"))
    console_var = tk.StringVar(value="PS1 (PSX)")
    build_var = tk.BooleanVar(value=True)

    def on_pick_file():
        p = filedialog.askopenfilename(title="Select Any PlayStation Game File (PS1–PS5)")
        if p:
            in_var.set(p)
            console_var.set(detect_console(Path(p)))

    def on_pick_dir():
        p = filedialog.askdirectory(title="Select Extracted PlayStation Game Folder")
        if p:
            in_var.set(p)
            console_var.set(detect_console(Path(p)))

    def on_pick_out():
        p = filedialog.askdirectory(title="Select Output Project Directory")
        if p:
            out_var.set(p)

    def on_run():
        if not in_var.get() or not out_var.get():
            messagebox.showerror("Missing Input", "Select a game file/folder and output path first.")
            return
        script = TOOLKIT_MAP.get(console_var.get())
        if not script or not script.exists():
            messagebox.showerror("Toolkit Not Found", f"Could not find script for {console_var.get()}:\n{script}")
            return
        cmd = [sys.executable, str(script), "-i", in_var.get(), "-o", out_var.get()]
        if build_var.get():
            cmd.append("--build")
        subprocess.Popen(cmd)

    tk.Label(root, text="Game File or Folder (Auto-Detects PS1 / PSP / Vita / PS2 / PS3 / PS4 / PS5):").pack(anchor="w", padx=12, pady=(10, 0))
    f1 = tk.Frame(root)
    f1.pack(fill="x", padx=12)
    tk.Entry(f1, textvariable=in_var).pack(side="left", fill="x", expand=True)
    tk.Button(f1, text="File", command=on_pick_file).pack(side="right", padx=(4, 0))
    tk.Button(f1, text="Folder", command=on_pick_dir).pack(side="right", padx=(4, 0))

    tk.Label(root, text="Detected Target Console:").pack(anchor="w", padx=12, pady=(8, 0))
    f_sys = tk.Frame(root)
    f_sys.pack(fill="x", padx=12)
    ttk.Combobox(f_sys, textvariable=console_var, values=list(TOOLKIT_MAP.keys()), state="readonly", width=24).pack(side="left")
    tk.Checkbutton(f_sys, text="Auto-Build CMake Output", variable=build_var).pack(side="left", padx=16)

    tk.Label(root, text="Output Recompilation Project Directory:").pack(anchor="w", padx=12, pady=(8, 0))
    f2 = tk.Frame(root)
    f2.pack(fill="x", padx=12)
    tk.Entry(f2, textvariable=out_var).pack(side="left", fill="x", expand=True)
    tk.Button(f2, text="Browse", command=on_pick_out).pack(side="right", padx=(6, 0))

    tk.Button(root, text="Launch Auto-Recompilation Pipeline", command=on_run, height=2, bg="#1d4ed8", fg="white").pack(fill="x", padx=12, pady=12)
    recomp_theme.apply(root, "RecompStudio", "PS1 to PS5: pick a game file or folder; the console is detected for you.")
    root.mainloop()

def read_version() -> str:
    try:
        return (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    except OSError:
        return "unknown"

def main():
    if len(sys.argv) == 1:
        launch_gui()
        return
    parser = argparse.ArgumentParser(description="PSRecomp Studio Universal Router")
    parser.add_argument("--input", "-i", required=True)
    parser.add_argument("--out", "-o", required=True)
    parser.add_argument("--console", choices=list(TOOLKIT_MAP.keys()))
    parser.add_argument("--build", action="store_true")
    parser.add_argument("--version", action="version", version=f"PSRecomp-AutoToolkits {read_version()}")
    args = parser.parse_args()

    target = Path(args.input).resolve()
    console = args.console or detect_console(target)
    script = TOOLKIT_MAP[console]
    print(f"[RECOMP STUDIO] Auto-detected {console} -> {script}")
    cmd = [sys.executable, str(script), "-i", str(target), "-o", args.out]
    if args.build:
        cmd.append("--build")
    sys.exit(subprocess.run(cmd).returncode)

if __name__ == "__main__":
    main()
