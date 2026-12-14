#!/usr/bin/env python3
import subprocess
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, scrolledtext

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent / "common"))
import recomp_theme  # noqa: E402  (common/recomp_theme.py)

class PS3ToolkitGUI(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("PS3 Recompilation Auto-Toolkit")
        self.geometry("820x640")
        self.configure(padx=12, pady=12)

        self.in_var = tk.StringVar()
        self.out_var = tk.StringVar(value=str(ROOT / "out_ps3"))
        self.upd_var = tk.StringVar()
        self.dlc_var = tk.StringVar()
        self.rap_var = tk.StringVar()
        self.rt_var = tk.StringVar(value=str(ROOT / "runtime"))

        self.ext_assets = tk.BooleanVar(value=False)
        self.upd_nids = tk.BooleanVar(value=False)
        self.skip_spu = tk.BooleanVar(value=False)
        self.do_build = tk.BooleanVar(value=False)
        self.clean_pub = tk.BooleanVar(value=False)

        self._build_ui()

    def _add_path_row(self, parent, row, label, var, mode="dir_or_file"):
        tk.Label(parent, text=label, width=18, anchor="w").grid(row=row, column=0, sticky="w", pady=3)
        tk.Entry(parent, textvariable=var, width=62).grid(row=row, column=1, padx=5, pady=3)
        btn_frame = tk.Frame(parent)
        btn_frame.grid(row=row, column=2, sticky="e")
        if mode in ("file", "dir_or_file"):
            tk.Button(btn_frame, text="File", width=5, command=lambda: self._pick_file(var)).pack(side="left", padx=1)
        if mode in ("dir", "dir_or_file"):
            tk.Button(btn_frame, text="Folder", width=6, command=lambda: self._pick_dir(var)).pack(side="left", padx=1)

    def _pick_file(self, var):
        p = filedialog.askopenfilename(filetypes=[("PS3 Packages/Discs/ELFs", "*.pkg *.iso *.bin *.elf *.rap"), ("All Files", "*.*")])
        if p:
            var.set(p)

    def _pick_dir(self, var):
        p = filedialog.askdirectory()
        if p:
            var.set(p)

    def _build_ui(self):
        form = tk.Frame(self)
        form.pack(fill="x")

        self._add_path_row(form, 0, "Base Game Input:", self.in_var, "dir_or_file")
        self._add_path_row(form, 1, "Output Project Dir:", self.out_var, "dir")
        self._add_path_row(form, 2, "Update PKG (opt):", self.upd_var, "dir_or_file")
        self._add_path_row(form, 3, "DLC Folder/PKG:", self.dlc_var, "dir_or_file")
        self._add_path_row(form, 4, "RAP License Dir:", self.rap_var, "dir_or_file")
        self._add_path_row(form, 5, "ps3recomp Runtime:", self.rt_var, "dir")

        opts = tk.LabelFrame(self, text="Pipeline Options", padx=8, pady=6)
        opts.pack(fill="x", pady=8)
        tk.Checkbutton(opts, text="Extract & Unpack PSARC Assets", variable=self.ext_assets).grid(row=0, column=0, sticky="w", padx=6)
        tk.Checkbutton(opts, text="Sync RPCS3 NID Database", variable=self.upd_nids).grid(row=0, column=1, sticky="w", padx=6)
        tk.Checkbutton(opts, text="Skip SPU Carver", variable=self.skip_spu).grid(row=0, column=2, sticky="w", padx=6)
        tk.Checkbutton(opts, text="Run CMake Build", variable=self.do_build).grid(row=1, column=0, sticky="w", padx=6)
        tk.Checkbutton(opts, text="Sanitize Public Tree (Clean)", variable=self.clean_pub).grid(row=1, column=1, sticky="w", padx=6)

        btns = tk.Frame(self)
        btns.pack(fill="x", pady=4)
        self.run_btn = tk.Button(btns, text="Run PS3 Auto-Toolkit", bg="#1f6feb", fg="white", font=("Segoe UI", 10, "bold"), command=self._start)
        self.run_btn.pack(side="left", padx=4)
        tk.Button(btns, text="Update NID DB Only", command=self._update_nids_only).pack(side="left", padx=4)

        self.log = scrolledtext.ScrolledText(self, height=18, bg="#111111", fg="#e6edf3", font=("Consolas", 9))
        self.log.pack(fill="both", expand=True, pady=6)

    def _append_log(self, text):
        self.log.insert("end", text)
        self.log.see("end")

    def _run_cmd(self, cmd):
        self.run_btn.config(state="disabled")
        self.log.delete("1.0", "end")
        self._append_log(f"> {' '.join(cmd)}\n\n")

        def worker():
            proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
            for line in proc.stdout:
                self.after(0, self._append_log, line)
            proc.wait()
            self.after(0, self._append_log, f"\n[EXIT CODE: {proc.returncode}]\n")
            self.after(0, lambda: self.run_btn.config(state="normal"))

        threading.Thread(target=worker, daemon=True).start()

    def _update_nids_only(self):
        self._run_cmd([sys.executable, str(ROOT / "scripts" / "update_nid_db.py")])

    def _start(self):
        if not self.in_var.get().strip():
            messagebox.showerror("Missing Input", "Please select a Base Game folder, PKG, ISO, or EBOOT.")
            return
        cmd = [
            sys.executable, str(ROOT / "ps3_autotoolkit.py"),
            "--input", self.in_var.get().strip(),
            "--out", self.out_var.get().strip(),
            "--runtime", self.rt_var.get().strip(),
        ]
        if self.upd_var.get().strip():
            cmd.extend(["--update", self.upd_var.get().strip()])
        if self.dlc_var.get().strip():
            cmd.extend(["--dlc", self.dlc_var.get().strip()])
        if self.rap_var.get().strip():
            cmd.extend(["--rap", self.rap_var.get().strip()])
        if self.ext_assets.get():
            cmd.append("--extract-assets")
        if self.upd_nids.get():
            cmd.append("--update-nids")
        if self.skip_spu.get():
            cmd.append("--skip-spu")
        if self.do_build.get():
            cmd.append("--build")
        if self.clean_pub.get():
            cmd.append("--clean-public")
        self._run_cmd(cmd)

if __name__ == "__main__":
    app = PS3ToolkitGUI()
    recomp_theme.apply(app, "PS3 Auto-Toolkit", "Cell PPU/SPU + RSX static recompilation project setup")
    app.mainloop()
