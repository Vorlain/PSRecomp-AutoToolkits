#!/usr/bin/env python3
"""The PS3 Auto-Toolkit window: a new run, the projects this computer knows, and each project's run history.

The window runs ps3_autotoolkit.py; the run records and project list it shows come from
common/recomp_projects.py, the same data `ps3_project.py ... --json` gives scripts and coding agents.
"""
import os
import re
import signal
import subprocess
import sys
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from tkinter import font as tkfont

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent / "common"))
sys.path.insert(0, str(ROOT))
import recomp_projects as rp  # noqa: E402  (common/recomp_projects.py)
import recomp_theme as th  # noqa: E402  (common/recomp_theme.py)
import ps3_project  # noqa: E402

PLAN_RE = re.compile(r"^\[PIPELINE\] Plan: (.+)$")
RUNNING_RE = re.compile(r"^\[PIPELINE\] Running (\S+)")
RECORD_RE = re.compile(r"^\[PIPELINE\] Run #(\d+): record (.+)$")
FAILED_RE = re.compile(r"^\[ERROR\] (\S+) failed with exit code")
STATUS_KIND = {"ok": "ok", "failed": "fail", "stopped": "warn", "running": "accent"}

TIPS = {
    "Game input": "A PS3_GAME folder, a .pkg, an .iso or an EBOOT.BIN / .elf of a game you own (--input).",
    "Output folder": "Where the project is written. One folder per game; a rerun updates it (--out).",
    "Update PKG (optional)": "A title update .pkg to apply over the base game (--update).",
    "DLC PKG or folder": "DLC .pkg files, or a folder of them, to list with the project (--dlc).",
    "RAP licence folder": "Your own .rap licence files for the game and its DLC (--rap).",
    "ps3recomp runtime": "The ps3recomp checkout used to lift PPU code (--runtime). Default: the pinned submodule.",
    "Extract PSARC assets": "Unpack .psarc archives into work/assets (--extract-assets). Slower; needed by asset scans.",
    "Refresh NID database": "Download the latest NID names before scanning imports (--update-nids). Needs internet.",
    "Skip SPU carving": "Do not look for SPU program images in the executable (--skip-spu).",
    "Build with CMake": "Configure and build the generated project after scaffolding (--build). "
                        "Needs CMake, Ninja and a C++ compiler.",
    "Package release zip": "Write dist/<TITLE_ID>_Windows_x64.zip from the build (--package-release).",
    "Strip for a public tree": "Remove work/, game binaries and the run history so the folder can be published "
                               "(--clean-public).",
    "scanned": "The input was read: imports, syscalls, SPU images and shaders are in work/.",
    "lifted": "PPU code was lifted to C++ by ps3recomp's ppu_lifter (src/recomp/).",
    "built": "The generated project built an executable under build/.",
    "packaged": "A release zip is in dist/.",
    "fallback lift": "ps3recomp was not found, so the lift wrote empty function bodies. "
                     "Fetch the runtime submodule and run again.",
    "agent": "Copy a prompt for a coding agent: this run's options, the step it reached, "
             "the first error and the last log lines, and what to do next. No game files are included.",
    "agent_project": "Copy a prompt for a coding agent about this project's latest run.",
    "use": "Fill the New run page with this run's inputs and options.",
}


def open_folder(path: Path):
    if sys.platform == "win32":
        os.startfile(str(path))  # noqa: S606 (a folder the user picked)
    else:
        subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(path)])


def log_box(parent):
    """A read-mostly text area with the themed scrollbar; pack its .master."""
    frame = tk.Frame(parent)
    text = tk.Text(frame, height=16, wrap="char")
    bar = ttk.Scrollbar(frame, orient="vertical", command=text.yview)
    text.configure(yscrollcommand=bar.set)
    bar.pack(side="right", fill="y")
    text.pack(side="left", fill="both", expand=True)
    return text


class Scroll(tk.Frame):
    """A vertically scrolling area: put widgets into .inner."""

    def __init__(self, parent):
        super().__init__(parent)
        self.canvas = tk.Canvas(self, highlightthickness=0, bd=0, bg=th.BG)
        bar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.inner = tk.Frame(self.canvas)
        self.inner.bind("<Configure>", lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        win = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(win, width=e.width))
        self.canvas.configure(yscrollcommand=bar.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        bar.pack(side="right", fill="y")
        self.canvas.bind("<Enter>", lambda e: self.canvas.bind_all("<MouseWheel>", self._wheel))
        self.canvas.bind("<Leave>", lambda e: self.canvas.unbind_all("<MouseWheel>"))
        self.canvas.bind_all("<Button-4>", lambda e: self.canvas.yview_scroll(-3, "units"))
        self.canvas.bind_all("<Button-5>", lambda e: self.canvas.yview_scroll(3, "units"))

    def _wheel(self, e):
        self.canvas.yview_scroll(int(-e.delta / (120 if sys.platform == "win32" else 1)), "units")

    def clear(self):
        for w in self.inner.winfo_children():
            w.destroy()
        self.canvas.yview_moveto(0)


class PS3ToolkitGUI(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("PS3 Recompilation Auto-Toolkit")
        base = tkfont.nametofont("TkDefaultFont").actual()
        self.f_title = (base["family"], max(base["size"], 10) + 8, "bold")
        self.f_head = (base["family"], max(base["size"], 10) + 2, "bold")
        self.f_bold = (base["family"], max(base["size"], 10), "bold")

        self.in_var = tk.StringVar()
        self.out_var = tk.StringVar(value=str(ROOT / "out_ps3"))
        self._auto_out = self.out_var.get()
        self.upd_var = tk.StringVar()
        self.dlc_var = tk.StringVar()
        self.rap_var = tk.StringVar()
        self.rt_var = tk.StringVar(value=str(ROOT / "runtime"))
        self.ext_assets = tk.BooleanVar(value=False)
        self.upd_nids = tk.BooleanVar(value=False)
        self.skip_spu = tk.BooleanVar(value=False)
        self.do_build = tk.BooleanVar(value=False)
        self.do_package = tk.BooleanVar(value=False)
        self.clean_pub = tk.BooleanVar(value=False)

        self.proc = None
        self.record_file = None
        self.step_rows = {}
        self.history_project = None
        self._detect_job = None

        self._build_shell()
        self._build_run_page()
        self._build_projects_page()
        self._build_history_page()
        for v in (self.in_var,):
            v.trace_add("write", lambda *_: self._schedule_detect())
        for v in (self.do_build, self.rt_var):
            v.trace_add("write", lambda *_: self._refresh_preflight())
        self.bind("<Control-r>", lambda e: self._start())
        self.bind("<Escape>", lambda e: self._stop())

    # ---- frame and navigation ------------------------------------------------------------

    def _build_shell(self):
        side = tk.Frame(self, width=190, padx=10, pady=14)
        side._recomp_theme_bg = th.PANEL
        side.pack(side="left", fill="y")
        side.pack_propagate(False)
        tk.Label(side, text="PS3 Auto-Toolkit", font=self.f_head).pack(anchor="w")
        th.label(side, "PSRecomp-AutoToolkits", muted=True).pack(anchor="w", pady=(0, 16))
        self.nav = {}
        for key, text in (("run", "New run"), ("projects", "Projects"), ("history", "Run history")):
            b = ttk.Button(side, text=text, style="Nav.TButton", command=lambda k=key: self.show(k))
            b.pack(fill="x", pady=2)
            self.nav[key] = b
        pin = ps3_project.runtime_pin()
        th.label(side, f"v{rp.toolkit_version()}\nps3recomp {pin[:8] or 'not fetched'}", muted=True,
                 justify="left").pack(side="bottom", anchor="w")
        self.content = tk.Frame(self, padx=18, pady=14)
        self.content.pack(side="left", fill="both", expand=True)
        self.pages = {}

    def _page(self, key, title, subtitle):
        page = tk.Frame(self.content)
        head = tk.Frame(page)
        head.pack(fill="x")
        tk.Label(head, text=title, font=self.f_title).pack(side="left", anchor="w")
        actions = tk.Frame(head)
        actions.pack(side="right")
        th.label(page, subtitle, muted=True).pack(anchor="w", pady=(0, 10))
        self.pages[key] = page
        return page, actions

    def show(self, key):
        for k, p in self.pages.items():
            p.pack_forget()
        self.pages[key].pack(fill="both", expand=True)
        for k, b in self.nav.items():
            b.configure(style="NavOn.TButton" if k == key else "Nav.TButton")
        if key == "projects":
            self._refresh_projects()
        elif key == "history":
            self._refresh_history()
        elif key == "run":
            self._refresh_preflight()

    # ---- new run ---------------------------------------------------------------------------

    def _build_run_page(self):
        page, actions = self._page("run", "New run", "Read a game you own and set up a ps3recomp project for it")
        self.run_btn = th.tip(ttk.Button(actions, text="Run", style="Accent.TButton", command=self._start),
                              "Run the pipeline (Ctrl+R)")
        self.run_btn.pack(side="left", padx=3)
        self.stop_btn = th.tip(ttk.Button(actions, text="Stop", command=self._stop, state="disabled"),
                               "Stop the running pipeline and everything it started (Esc)")
        self.stop_btn.pack(side="left", padx=3)
        th.tip(ttk.Button(actions, text="Copy command", command=self._copy_command),
               "Copy the same run as a command line, for scripts or a bug report").pack(side="left", padx=3)
        th.tip(ttk.Button(actions, text="Update NID DB", command=self._update_nids_only),
               "Only refresh databases/nids.json; no game is read").pack(side="left", padx=3)

        top = tk.Frame(page)
        top.pack(fill="x")
        form = tk.Frame(top)
        form.pack(side="left", fill="x", expand=True)
        rows = [("Game input", self.in_var, "dir_or_file"), ("Output folder", self.out_var, "dir"),
                ("Update PKG (optional)", self.upd_var, "dir_or_file"), ("DLC PKG or folder", self.dlc_var, "dir_or_file"),
                ("RAP licence folder", self.rap_var, "dir_or_file"), ("ps3recomp runtime", self.rt_var, "dir")]
        for i, (label, var, mode) in enumerate(rows):
            self._path_row(form, i + 1 if i else 0, label, var, mode)
            if i == 0:
                self.detect_box = tk.Frame(form)
                self.detect_box.grid(row=1, column=1, columnspan=3, sticky="w", padx=5, pady=(0, 6))
        form.columnconfigure(1, weight=1)

        self.pre_box = tk.LabelFrame(top, text="Tools", padx=8, pady=6)
        self.pre_box.pack(side="left", fill="y", padx=(12, 0))

        opts = tk.LabelFrame(page, text="Options", padx=8, pady=6)
        opts.pack(fill="x", pady=8)
        for i, (text, var) in enumerate([("Extract PSARC assets", self.ext_assets),
                                         ("Refresh NID database", self.upd_nids),
                                         ("Skip SPU carving", self.skip_spu),
                                         ("Build with CMake", self.do_build),
                                         ("Package release zip", self.do_package),
                                         ("Strip for a public tree", self.clean_pub)]):
            th.tip(ttk.Checkbutton(opts, text=text, variable=var), TIPS.get(text, "")).grid(
                row=i // 3, column=i % 3, sticky="w", padx=(4, 24), pady=2)

        body = tk.Frame(page)
        body.pack(fill="both", expand=True)
        steps = tk.LabelFrame(body, text="Steps", padx=8, pady=6, width=280)
        steps.pack(side="left", fill="y")
        steps.pack_propagate(False)
        self.steps_inner = tk.Frame(steps)
        self.steps_inner.pack(fill="both", expand=True)
        th.label(self.steps_inner, "The steps appear when a run starts.", muted=True, wraplength=240,
                 justify="left").pack(anchor="w")
        self.log = log_box(body)
        self.log.master.pack(side="left", fill="both", expand=True, padx=(10, 0))

    def _path_row(self, parent, row, label, var, mode):
        th.tip(tk.Label(parent, text=label, anchor="w"), TIPS.get(label, "")).grid(row=row, column=0, sticky="w", pady=3)
        ttk.Entry(parent, textvariable=var).grid(row=row, column=1, sticky="ew", padx=5, pady=3)
        # File and Folder keep their own columns, so the buttons line up on every row.
        if mode in ("file", "dir_or_file"):
            ttk.Button(parent, text="File", width=7, command=lambda: self._pick_file(var)).grid(
                row=row, column=2, padx=2, pady=3)
        if mode in ("dir", "dir_or_file"):
            ttk.Button(parent, text="Folder", width=7, command=lambda: self._pick_dir(var)).grid(
                row=row, column=3, padx=2, pady=3)

    def _pick_file(self, var):
        p = filedialog.askopenfilename(filetypes=[("PS3 packages, discs, programs", "*.pkg *.iso *.bin *.elf *.rap"),
                                                  ("All files", "*.*")])
        if p:
            var.set(p)

    def _pick_dir(self, var):
        p = filedialog.askdirectory()
        if p:
            var.set(p)

    def _schedule_detect(self):
        if self._detect_job:
            self.after_cancel(self._detect_job)
        self._detect_job = self.after(400, self._detect)

    def _detect(self):
        for w in self.detect_box.winfo_children():
            w.destroy()
        text = self.in_var.get().strip()
        if not text:
            return
        d = ps3_project.detect_input(text)
        kind = "fail" if d["kind"] in ("missing", "unknown") else "ok"
        th.pill(self.detect_box, d["kind"], kind).pack(side="left")
        bits = [b for b in (d.get("title_id"), d.get("title"), d.get("note")) if b]
        th.label(self.detect_box, "  " + " · ".join(bits), muted=True).pack(side="left")
        th.restyle(self.detect_box)
        # Suggest an output folder per title until the user picks one.
        if self.out_var.get() == self._auto_out and kind == "ok":
            name = d.get("title_id") or Path(text).stem
            self._auto_out = str(ROOT / "out_ps3" / name)
            self.out_var.set(self._auto_out)
        self._refresh_preflight()

    def _refresh_preflight(self):
        if not hasattr(self, "pre_box"):
            return
        for w in self.pre_box.winfo_children():
            w.destroy()
        runtime = Path(self.rt_var.get().strip() or ROOT / "runtime")
        is_iso = self.in_var.get().strip().lower().endswith(".iso")
        for i, t in enumerate(ps3_project.preflight(runtime)):
            needed = (not t["optional"]) or (t["needed_for"] == "Build" and self.do_build.get()) \
                or (t["needed_for"] == "ISO input" and is_iso)
            if t["found"]:
                kind, word = "ok", "found"
            elif needed:
                kind, word = "fail", "missing"
            else:
                kind, word = "muted", "not needed"
            th.pill(self.pre_box, word, kind, width=10).grid(row=i, column=0, sticky="w", pady=1)
            lab = th.label(self.pre_box, f"{t['name']}", muted=not needed)
            lab.grid(row=i, column=1, sticky="w", padx=6)
            where = f"\nFound: {t['found']}" if t["found"] else (f"\nTo fix: {t['fix']}" if t.get("fix") else "")
            th.tip(lab, f"Needed for: {t['needed_for']}{where}")
        th.restyle(self.pre_box)

    def _missing_needed(self):
        runtime = Path(self.rt_var.get().strip() or ROOT / "runtime")
        is_iso = self.in_var.get().strip().lower().endswith(".iso")
        out = []
        for t in ps3_project.preflight(runtime):
            needed = (not t["optional"]) or (t["needed_for"] == "Build" and self.do_build.get()) \
                or (t["needed_for"] == "ISO input" and is_iso)
            if needed and not t["found"]:
                out.append(f"{t['name']}: {t['needed_for']}" + (f"\n    {t['fix']}" if t.get("fix") else ""))
        return out

    def _command(self):
        cmd = [sys.executable, str(ROOT / "ps3_autotoolkit.py"), "--input", self.in_var.get().strip(),
               "--out", self.out_var.get().strip(), "--runtime", self.rt_var.get().strip()]
        for flag, var in (("--update", self.upd_var), ("--dlc", self.dlc_var), ("--rap", self.rap_var)):
            if var.get().strip():
                cmd += [flag, var.get().strip()]
        for flag, var in (("--extract-assets", self.ext_assets), ("--update-nids", self.upd_nids),
                          ("--skip-spu", self.skip_spu), ("--build", self.do_build),
                          ("--package-release", self.do_package), ("--clean-public", self.clean_pub)):
            if var.get():
                cmd.append(flag)
        return cmd

    def _copy_command(self):
        cmd = self._command()
        text = subprocess.list2cmdline(cmd) if sys.platform == "win32" else " ".join(
            a if re.fullmatch(r"[\w./:=+-]+", a) else "'" + a.replace("'", "'\\''") + "'" for a in cmd)
        self._copy(text, "Command copied")

    def _copy(self, text, what="Copied"):
        self.clipboard_clear()
        self.clipboard_append(text)
        self.title(f"PS3 Recompilation Auto-Toolkit · {what}")
        self.after(2000, lambda: self.title("PS3 Recompilation Auto-Toolkit"))

    def _start(self):
        if self.proc:
            return
        if not self.in_var.get().strip():
            messagebox.showerror("No input", "Choose a PS3_GAME folder, PKG, ISO or EBOOT first.")
            return
        missing = self._missing_needed()
        if missing and not messagebox.askyesno("Tools missing", "The run needs:\n\n" + "\n".join(missing)
                                               + "\n\nRun anyway?"):
            return
        self._run_cmd(self._command())

    def _update_nids_only(self):
        self._run_cmd([sys.executable, str(ROOT / "scripts" / "update_nid_db.py")])

    def _append_log(self, text):
        self.log.insert("end", text)
        self.log.see("end")

    def _set_steps(self, names):
        for w in self.steps_inner.winfo_children():
            w.destroy()
        self.step_rows = {}
        for name in names:
            row = tk.Frame(self.steps_inner)
            row.pack(fill="x", pady=1)
            p = th.pill(row, "waiting", "muted", width=8)
            p.pack(side="left")
            tk.Label(row, text=name.removesuffix(".py"), anchor="w").pack(side="left", padx=6)
            secs = th.label(row, "", muted=True)
            secs.pack(side="right")
            self.step_rows[name] = (row, p, secs, None)
        th.restyle(self.steps_inner)

    def _mark_step(self, name, word, kind):
        if name in self.step_rows:
            row, old, secs, started = self.step_rows[name]
            new = th.pill(row, word, kind, width=8)
            new.pack(side="left", before=old)
            old.destroy()
            if word == "running":
                started = time.monotonic()
            elif started is not None:
                secs.configure(text=f"{time.monotonic() - started:.1f} s")
            self.step_rows[name] = (row, new, secs, started)

    def _on_line(self, line):
        self._append_log(line)
        s = line.rstrip()
        if m := PLAN_RE.match(s):
            self._set_steps([n.strip() for n in m[1].split(",")])
        elif m := RECORD_RE.match(s):
            self.record_file = Path(m[2])
        elif m := RUNNING_RE.match(s):
            for name, (row, p, *_rest) in list(self.step_rows.items()):
                if p.cget("text").strip() == "running":
                    self._mark_step(name, "done", "ok")
            self._mark_step(m[1], "running", "accent")
        elif m := FAILED_RE.match(s):
            self._mark_step(m[1], "failed", "fail")

    def _run_cmd(self, cmd):
        self.run_btn.config(state="disabled")
        self.stop_btn.config(state="normal")
        self.log.delete("1.0", "end")
        self.record_file = None
        self._append_log(f"> {' '.join(cmd)}\n\n")
        kw = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if sys.platform == "win32" \
            else {"start_new_session": True}
        env = dict(os.environ, PYTHONUNBUFFERED="1", PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
        self.proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                     encoding="utf-8", errors="replace", bufsize=1, env=env, **kw)

        def worker(proc):
            for line in proc.stdout:
                self.after(0, self._on_line, line)
            proc.wait()
            self.after(0, self._finished, proc.returncode)

        threading.Thread(target=worker, args=(self.proc,), daemon=True).start()

    def _finished(self, rc):
        for name, (row, p, *_rest) in list(self.step_rows.items()):
            state = p.cget("text").strip()
            if state == "running":
                self._mark_step(name, "done" if rc == 0 else "stopped", "ok" if rc == 0 else "warn")
            elif state == "waiting" and rc != 0:
                self._mark_step(name, "skipped", "muted")
        self._append_log(f"\n[EXIT CODE: {rc}]\n")
        self.proc = None
        self.run_btn.config(state="normal")
        self.stop_btn.config(state="disabled")

    def _stop(self):
        proc = self.proc
        if not proc:
            return
        if sys.platform == "win32":
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True)
        else:
            try:
                os.killpg(proc.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
        if self.record_file:
            rp.mark_stopped(self.record_file)
        self._append_log("\n[STOPPED]\n")

    # ---- projects ---------------------------------------------------------------------------

    def _build_projects_page(self):
        page, actions = self._page("projects", "Projects", "Output folders the toolkit has made on this computer")
        ttk.Button(actions, text="Refresh", command=self._refresh_projects).pack(side="left", padx=3)
        bar = tk.Frame(page)
        bar.pack(fill="x", pady=(0, 8))
        self.filter_var = tk.StringVar()
        self.filter_var.trace_add("write", lambda *_: self._refresh_projects())
        ttk.Entry(bar, textvariable=self.filter_var, width=40).pack(side="left")
        th.label(bar, "  filter by title, title ID or folder", muted=True).pack(side="left")
        self.proj_count = th.label(bar, "", muted=True)
        self.proj_count.pack(side="right")
        self.proj_scroll = Scroll(page)
        self.proj_scroll.pack(fill="both", expand=True)

    def _refresh_projects(self):
        self.proj_scroll.clear()
        q = self.filter_var.get().strip().lower()
        items = [ps3_project.summary(Path(e["path"])) for e in rp.load_index() if e.get("console") == "PS3"]
        shown = [s for s in items if not q or q in f"{s['title']} {s['title_id']} {s['path']}".lower()]
        self.proj_count.configure(text=f"{len(shown)} of {len(items)} projects")
        grid = self.proj_scroll.inner
        grid.columnconfigure(0, weight=1, uniform="c")
        grid.columnconfigure(1, weight=1, uniform="c")
        if not items:
            th.label(grid, "No projects yet. Start one on the New run page; projects made from the command line "
                           "appear here too.", muted=True, wraplength=600, justify="left").grid(sticky="w")
        for i, s in enumerate(shown):
            self._project_card(grid, s).grid(row=i // 2, column=i % 2, sticky="nsew", padx=6, pady=6)
        th.restyle(grid)

    def _project_card(self, parent, s):
        c = th.card(parent)
        head = tk.Frame(c)
        head.pack(fill="x")
        tk.Label(head, text=s["title"], font=self.f_head).pack(side="left")
        if s["title_id"]:
            th.pill(head, s["title_id"], "muted").pack(side="right")
        th.label(c, s["path"], muted=True, wraplength=420, justify="left").pack(anchor="w")
        if not s["exists"]:
            th.pill(c, "folder missing", "fail").pack(anchor="w", pady=6)
            th.tip(ttk.Button(c, text="Forget", command=lambda: (rp.forget_project(Path(s["path"])),
                                                              self._refresh_projects())),
                   "Remove this entry from the list; nothing on disk is touched").pack(anchor="w")
            return c
        stages = tk.Frame(c)
        stages.pack(fill="x", pady=6)
        for st in ps3_project.STAGES:
            th.tip(th.pill(stages, st, "ok" if s["stages"][st] else "muted"), TIPS[st]).pack(side="left", padx=(0, 4))
        if s["lift"].startswith("fallback"):
            th.tip(th.pill(stages, "fallback lift", "warn"), TIPS["fallback lift"]).pack(side="left")
        counts = [f"{v} {k.replace('_', ' ')}" for k, v in s["counts"].items() if v is not None]
        if counts:
            th.label(c, " · ".join(counts), muted=True).pack(anchor="w")
        last = s["last_run"]
        row = tk.Frame(c)
        row.pack(fill="x", pady=(6, 0))
        if last:
            th.pill(row, last["status"], STATUS_KIND.get(last["status"], "muted")).pack(side="left")
            where = f" at {last['failed_step']}" if last.get("failed_step") else ""
            th.label(row, f"  run #{last['run']}{where} · {rp.ago(last.get('ended') or last.get('started'))}",
                     muted=True).pack(side="left")
        else:
            th.label(row, "no runs recorded", muted=True).pack(side="left")
        btns = tk.Frame(c)
        btns.pack(fill="x", pady=(8, 0))
        ttk.Button(btns, text="History", command=lambda: self._open_history(s["path"])).pack(side="left", padx=(0, 6))
        ttk.Button(btns, text="Open folder", command=lambda: open_folder(Path(s["path"]))).pack(side="left", padx=6)
        th.tip(ttk.Button(btns, text="Copy agent prompt",
                          command=lambda: self._copy(ps3_project.agent_prompt(Path(s["path"])), "Agent prompt copied")),
               TIPS["agent_project"]).pack(side="left", padx=6)
        return c

    def _open_history(self, path):
        self.history_project = path
        self.show("history")

    # ---- run history ------------------------------------------------------------------------

    def _build_history_page(self):
        page, actions = self._page("history", "Run history", "Every pipeline run of a project, newest first")
        ttk.Button(actions, text="Refresh", command=self._refresh_history).pack(side="left", padx=3)
        bar = tk.Frame(page)
        bar.pack(fill="x", pady=(0, 8))
        tk.Label(bar, text="Project").pack(side="left")
        self.hist_choice = ttk.Combobox(bar, state="readonly", width=70)
        self.hist_choice.pack(side="left", padx=8)
        self.hist_choice.bind("<<ComboboxSelected>>", lambda e: self._pick_history())
        self.hist_scroll = Scroll(page)
        self.hist_scroll.pack(fill="both", expand=True)

    def _pick_history(self):
        i = self.hist_choice.current()
        if 0 <= i < len(self._hist_paths):
            self.history_project = self._hist_paths[i]
            self._refresh_history()

    def _refresh_history(self):
        entries = [e for e in rp.load_index() if e.get("console") == "PS3"]
        self._hist_paths = [e["path"] for e in entries]
        labels = []
        for e in entries:
            s = ps3_project.summary(Path(e["path"]))
            labels.append(f"{s['title_id'] or '-'}  {s['title']}  ({e['path']})")
        self.hist_choice["values"] = labels
        if self.history_project not in self._hist_paths:
            self.history_project = self._hist_paths[0] if self._hist_paths else None
        self.hist_scroll.clear()
        if not self.history_project:
            th.label(self.hist_scroll.inner, "No projects yet.", muted=True).pack(anchor="w")
            th.restyle(self.hist_scroll.inner)
            return
        self.hist_choice.current(self._hist_paths.index(self.history_project))
        project = Path(self.history_project)
        runs = rp.list_runs(project)
        if not runs:
            th.label(self.hist_scroll.inner, "No runs recorded for this project.", muted=True).pack(anchor="w")
        for rec in runs:
            self._run_card(self.hist_scroll.inner, project, rec).pack(fill="x", padx=4, pady=5)
        th.restyle(self.hist_scroll.inner)

    def _run_card(self, parent, project, rec):
        c = th.card(parent)
        head = tk.Frame(c)
        head.pack(fill="x")
        tk.Label(head, text=f"#{rec['run']}", font=self.f_head).pack(side="left")
        status = rec.get("status", "?")
        if status == "running" and not self.proc:
            status = "did not finish"
        secs = rp.run_seconds(rec)
        th.pill(head, f"{status}" + (f" · {secs:.0f} s" if secs is not None else ""),
                STATUS_KIND.get(rec.get("status"), "warn")).pack(side="left", padx=8)
        flags = [a for a in rec.get("argv", []) if a.startswith("--") and a not in ("--input", "--out", "--runtime")]
        for f in flags:
            th.pill(head, f.removeprefix("--"), "muted").pack(side="left", padx=2)
        th.label(head, rp.ago(rec.get("started")), muted=True).pack(side="right")
        if rec.get("failed_step"):
            msg = tk.Label(c, text=f"Failed at {rec['failed_step']}", fg=th.FAIL, anchor="w")
            msg._recomp_theme_fg = "#ff7b72"
            msg.pack(anchor="w", pady=(4, 0))
            err = rp.first_error(project, rec["run"])
            if err:
                th.label(c, err[:160], muted=True, anchor="w", justify="left", wraplength=800).pack(anchor="w")
        steps = rec.get("steps", [])
        done = sum(1 for s in steps if s.get("rc") == 0)
        th.label(c, f"{done} of {len(rec.get('planned', []))} steps passed · toolkit {rec.get('toolkit_version', '?')}"
                    f" · ps3recomp {str(rec.get('runtime_pin', ''))[:8] or '-'}", muted=True).pack(anchor="w", pady=(4, 0))
        btns = tk.Frame(c)
        btns.pack(fill="x", pady=(8, 0))
        ttk.Button(btns, text="View log", command=lambda: self._show_log(project, rec["run"])).pack(side="left", padx=(0, 6))
        th.tip(ttk.Button(btns, text="Copy agent prompt",
                          command=lambda: self._copy(ps3_project.agent_prompt(project, rec["run"]), "Agent prompt copied")),
               TIPS["agent"]).pack(side="left", padx=6)
        th.tip(ttk.Button(btns, text="Use these options", command=lambda: self._load_options(rec)),
               TIPS["use"]).pack(side="left", padx=6)
        return c

    def _show_log(self, project, run):
        win = tk.Toplevel(self)
        win.title(f"Run #{run} log")
        win.geometry("900x560")
        t = log_box(win)
        t.master.pack(fill="both", expand=True)
        try:
            t.insert("1.0", rp.run_log(project, run).read_text(encoding="utf-8", errors="replace"))
        except OSError:
            t.insert("1.0", "(no log for this run)")
        t.see("end")
        th.restyle(win)

    def _load_options(self, rec):
        o = rec.get("options", {})
        self.in_var.set(o.get("input", ""))
        self.out_var.set(o.get("out", ""))
        self._auto_out = ""
        self.rt_var.set(o.get("runtime", str(ROOT / "runtime")))
        for var, key in ((self.upd_var, "update"), (self.dlc_var, "dlc"), (self.rap_var, "rap")):
            vals = o.get(key) or []
            var.set(vals[0] if vals else "")
        for var, key in ((self.ext_assets, "extract_assets"), (self.upd_nids, "update_nids"),
                         (self.skip_spu, "skip_spu"), (self.do_build, "build"),
                         (self.do_package, "package_release"), (self.clean_pub, "clean_public")):
            var.set(bool(o.get(key)))
        self.show("run")


if __name__ == "__main__":
    app = PS3ToolkitGUI()
    th.apply(app)
    app.geometry("1180x800")
    app.minsize(980, 640)
    app.show("run")
    app.mainloop()
