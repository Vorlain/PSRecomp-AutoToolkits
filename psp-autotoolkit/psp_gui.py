import os, subprocess, sys, threading
import tkinter as tk
from tkinter import filedialog, messagebox, scrolledtext
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent / "common"))
import recomp_theme  # noqa: E402  (common/recomp_theme.py)

class PspToolkitApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("PSPRecomp Auto-Toolkit — Allegrex + GE/GU + Multi-Channel Audio")
        self.geometry("760x500")
        self.configure(bg="#12161f")
        self.in_var = tk.StringVar()
        self.out_var = tk.StringVar(value=str(ROOT / "build_psp_game"))

        tk.Label(self, text="PSP Static Recompilation Auto-Toolkit", font=("Segoe UI", 14, "bold"), fg="#58a6ff", bg="#12161f").pack(pady=(12, 8))
        frm = tk.Frame(self, bg="#12161f")
        frm.pack(fill="x", padx=16)

        tk.Label(frm, text="PSP CSO / ISO / ELF:", fg="#e6edf3", bg="#12161f").grid(row=0, column=0, sticky="w", pady=4)
        tk.Entry(frm, textvariable=self.in_var, width=62).grid(row=0, column=1, padx=6)
        tk.Button(frm, text="Browse", command=self.browse_in).grid(row=0, column=2)

        tk.Label(frm, text="Output Folder:", fg="#e6edf3", bg="#12161f").grid(row=1, column=0, sticky="w", pady=4)
        tk.Entry(frm, textvariable=self.out_var, width=62).grid(row=1, column=1, padx=6)
        tk.Button(frm, text="Browse", command=self.browse_out).grid(row=1, column=2)

        btns = tk.Frame(self, bg="#12161f")
        btns.pack(pady=10)
        tk.Button(btns, text="Recompile & Build Game", bg="#238636", fg="white", font=("Segoe UI", 10, "bold"), padx=14, command=self.run_build).pack(side="left", padx=6)
        tk.Button(btns, text="Run Self-Test", bg="#1f6feb", fg="white", font=("Segoe UI", 10, "bold"), padx=14, command=self.run_test).pack(side="left", padx=6)

        self.log = scrolledtext.ScrolledText(self, height=18, bg="#0d1117", fg="#c9d1d9", font=("Consolas", 9))
        self.log.pack(fill="both", expand=True, padx=16, pady=(0, 14))

    def browse_in(self):
        p = filedialog.askopenfilename(filetypes=[("PSP Images/ELFs", "*.cso *.iso *.bin *.elf"), ("All", "*.*")])
        if p: self.in_var.set(p)

    def browse_out(self):
        p = filedialog.askdirectory()
        if p: self.out_var.set(p)

    def run_cmd(self, cmd):
        self.log.insert("end", f"> {' '.join(cmd)}\n")
        def worker():
            proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            for line in proc.stdout:
                self.log.insert("end", line)
                self.log.see("end")
            proc.wait()
            self.log.insert("end", f"[EXIT CODE: {proc.returncode}]\n\n")
        threading.Thread(target=worker, daemon=True).start()

    def run_build(self):
        if not self.in_var.get().strip():
            messagebox.showwarning("Missing Input", "Select a .cso, .iso, or decrypted PSP ELF first.")
            return
        self.run_cmd([sys.executable, str(ROOT / "src" / "psp_recomp_pipeline.py"), self.in_var.get().strip(), self.out_var.get().strip()])

    def run_test(self):
        self.run_cmd([sys.executable, str(ROOT / "tests" / "run_self_test.py")])

if __name__ == "__main__":
    app = PspToolkitApp()
    recomp_theme.apply(app)
    app.mainloop()