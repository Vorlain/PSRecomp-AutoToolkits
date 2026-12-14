#!/usr/bin/env python3
import subprocess
import sys
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent / "common"))
import recomp_theme  # noqa: E402  (common/recomp_theme.py)

def browse_input():
    path = filedialog.askopenfilename(
        title="Select PS1 Executable or Disc Image",
        filetypes=[("PS1 Images/EXEs", "*.exe *.bin *.cue *.iso"), ("All Files", "*.*")],
    )
    if path:
        in_var.set(path)

def browse_out():
    path = filedialog.askdirectory(title="Select Output Directory")
    if path:
        out_var.set(path)

def run_pipeline():
    if not in_var.get() or not out_var.get():
        messagebox.showerror("Missing Paths", "Please select both an input file and output directory.")
        return
    cmd = [sys.executable, str(ROOT / "psx_autotoolkit.py"), "-i", in_var.get(), "-o", out_var.get()]
    if pgxp_var.get():
        cmd.append("--pgxp")
    if ws_var.get():
        cmd.append("--widescreen")
    if fps_var.get():
        cmd.append("--unlock-60fps")
    if build_var.get():
        cmd.append("--build")
    subprocess.Popen(cmd)

root = tk.Tk()
root.title("PSX Static Recompilation Auto-Toolkit")
root.geometry("580x250")

in_var = tk.StringVar()
out_var = tk.StringVar(value=str(ROOT / "out_psx"))
pgxp_var = tk.BooleanVar(value=True)
ws_var = tk.BooleanVar(value=True)
fps_var = tk.BooleanVar(value=True)
build_var = tk.BooleanVar(value=True)

tk.Label(root, text="PS1 Disc (.BIN/.CUE/.ISO) or PS-X EXE:").pack(anchor="w", padx=12, pady=(10, 0))
f1 = tk.Frame(root)
f1.pack(fill="x", padx=12)
tk.Entry(f1, textvariable=in_var).pack(side="left", fill="x", expand=True)
tk.Button(f1, text="Browse", command=browse_input).pack(side="right", padx=(6, 0))

tk.Label(root, text="Output Project Folder:").pack(anchor="w", padx=12, pady=(8, 0))
f2 = tk.Frame(root)
f2.pack(fill="x", padx=12)
tk.Entry(f2, textvariable=out_var).pack(side="left", fill="x", expand=True)
tk.Button(f2, text="Browse", command=browse_out).pack(side="right", padx=(6, 0))

f3 = tk.Frame(root)
f3.pack(anchor="w", padx=12, pady=10)
tk.Checkbutton(f3, text="PGXP Precision", variable=pgxp_var).pack(side="left", padx=(0, 8))
tk.Checkbutton(f3, text="16:9 Widescreen", variable=ws_var).pack(side="left", padx=(0, 8))
tk.Checkbutton(f3, text="60 FPS Unlock + XA Audio", variable=fps_var).pack(side="left", padx=(0, 8))
tk.Checkbutton(f3, text="Auto-Build", variable=build_var).pack(side="left")

tk.Button(root, text="Generate PSX Recompilation", command=run_pipeline, height=2, bg="#2563eb", fg="white").pack(fill="x", padx=12, pady=6)
recomp_theme.apply(root, "PS1 Auto-Toolkit", "MIPS R3000A static recompilation project setup")
root.mainloop()
