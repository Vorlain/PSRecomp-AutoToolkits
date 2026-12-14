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
        title="Select PS4 PKG or eboot.bin",
        filetypes=[("PS4 Packages/ELFs", "*.pkg *.bin *.elf"), ("All Files", "*.*")],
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
    cmd = [sys.executable, str(ROOT / "ps4_autotoolkit.py"), "-i", in_var.get(), "-o", out_var.get()]
    if tls_var.get():
        cmd.append("--patch-tls")
    if gcn_var.get():
        cmd.append("--aot-gcn")
    if build_var.get():
        cmd.append("--build")
    subprocess.Popen(cmd)

root = tk.Tk()
root.title("PS4 Static Binary Re-Linker & Auto-Toolkit")
root.geometry("540x240")

in_var = tk.StringVar()
out_var = tk.StringVar(value=str(ROOT / "out_ps4"))
tls_var = tk.BooleanVar(value=True)
gcn_var = tk.BooleanVar(value=True)
build_var = tk.BooleanVar(value=True)

tk.Label(root, text="PS4 .PKG / eboot.bin:").pack(anchor="w", padx=12, pady=(10, 0))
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
tk.Checkbutton(f3, text="Patch Syscalls & FS-TLS", variable=tls_var).pack(side="left", padx=(0, 12))
tk.Checkbutton(f3, text="AOT GNM/GCN -> SPIR-V", variable=gcn_var).pack(side="left", padx=(0, 12))
tk.Checkbutton(f3, text="Auto-Build CMake", variable=build_var).pack(side="left")

tk.Button(root, text="Generate PS4 Binary Re-Link", command=run_pipeline, height=2, bg="#1d4ed8", fg="white").pack(fill="x", padx=12, pady=6)
recomp_theme.apply(root, "PS4 Auto-Toolkit", "x86-64 binary re-linking project setup")
root.mainloop()
