#!/usr/bin/env python3
import subprocess
import sys
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent / "common"))
import recomp_theme  # noqa: E402  (common/recomp_theme.py)

def browse_input():
    path = filedialog.askopenfilename(
        title="Select PS Vita VPK or eboot.bin",
        filetypes=[("PS Vita Packages/EXEs", "*.vpk *.bin *.elf"), ("All Files", "*.*")],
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
    scale_num = scale_var.get().replace("x", "")
    cmd = [sys.executable, str(ROOT / "psvita_autotoolkit.py"), "-i", in_var.get(), "-o", out_var.get(), "--res-scale", scale_num]
    if neon_var.get():
        cmd.append("--neon-simd")
    if touch_var.get():
        cmd.append("--touch-map")
    if build_var.get():
        cmd.append("--build")
    subprocess.Popen(cmd)

root = tk.Tk()
root.title("PS Vita Static Recompilation Auto-Toolkit")
root.geometry("580x255")

in_var = tk.StringVar()
out_var = tk.StringVar(value=str(ROOT / "out_psvita"))
neon_var = tk.BooleanVar(value=True)
touch_var = tk.BooleanVar(value=True)
scale_var = tk.StringVar(value="2x")
build_var = tk.BooleanVar(value=True)

tk.Label(root, text="PS Vita .VPK / eboot.bin:").pack(anchor="w", padx=12, pady=(10, 0))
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
tk.Checkbutton(f3, text="ARM NEON -> AVX2/SSE", variable=neon_var).pack(side="left", padx=(0, 8))
tk.Checkbutton(f3, text="Touch & Gyro Map", variable=touch_var).pack(side="left", padx=(0, 8))
tk.Label(f3, text="Res:").pack(side="left")
ttk.Combobox(f3, textvariable=scale_var, values=["1x", "2x", "3x", "4x"], state="readonly", width=4).pack(side="left", padx=(2, 8))
tk.Checkbutton(f3, text="Auto-Build", variable=build_var).pack(side="left")

tk.Button(root, text="Generate PS Vita Recompilation", command=run_pipeline, height=2, bg="#0284c7", fg="white").pack(fill="x", padx=12, pady=6)
recomp_theme.apply(root, "PS Vita Auto-Toolkit", "ARMv7 static recompilation project setup")
root.mainloop()
