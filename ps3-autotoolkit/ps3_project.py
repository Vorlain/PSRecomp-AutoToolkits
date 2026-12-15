#!/usr/bin/env python3
"""What a PS3 project folder holds, for the window, for people and for coding agents.

  python ps3-autotoolkit/ps3_project.py list [--json]              projects this computer knows
  python ps3-autotoolkit/ps3_project.py show PROJECT [--json]      stage, counts, last run
  python ps3-autotoolkit/ps3_project.py runs PROJECT [--json]      the run history
  python ps3-autotoolkit/ps3_project.py prompt PROJECT [--run N]   a prompt for a coding agent about a run
  python ps3-autotoolkit/ps3_project.py detect INPUT [--json]      what the toolkit sees in an input
  python ps3-autotoolkit/ps3_project.py preflight [--json]         which tools the pipeline can find

Read-only, standard library only. The pipeline also writes AGENTS.md into each project with the same facts.
"""
import argparse
import importlib.util
import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent / "common"))
import recomp_projects as rp  # noqa: E402  (common/recomp_projects.py)

CONSOLE = "PS3"
AGENTS_MARK = "<!-- written by PSRecomp-AutoToolkits ps3_project.py; delete this line to keep your own edits -->"
STAGES = ["scanned", "lifted", "built", "packaged"]
PLACEHOLDER_IDS = {"UNKNOWN00", "BLUS00000"}  # what 01_ingest_decrypt.py writes when the input has no PARAM.SFO


def _ingest_module():
    """01_ingest_decrypt.py's PARAM.SFO and PKG header readers, without copying them."""
    spec = importlib.util.spec_from_file_location("ps3_ingest", ROOT / "scripts" / "01_ingest_decrypt.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return default


def runtime_pin(runtime: Path | None = None) -> str:
    """The commit of the ps3recomp checkout, or "" when there is none. An empty runtime/ (submodule not
    fetched) has no .git of its own, and git would otherwise answer with the toolkit's own commit."""
    runtime = Path(runtime or ROOT / "runtime")
    if not (runtime / ".git").exists():
        return ""
    try:
        res = subprocess.run(["git", "-C", str(runtime), "rev-parse", "--show-toplevel", "HEAD"],
                             capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return ""
    out = res.stdout.split()
    if res.returncode != 0 or len(out) != 2 or Path(out[0]).resolve() != runtime.resolve():
        return ""
    return out[1]


# Options whose value is a local path or a personal name: an agent prompt shows the option, not the value.
PRIVATE_OPTIONS = {"--input", "-i", "--out", "-o", "--update", "-u", "--dlc", "-d", "--rap", "-r",
                   "--runtime", "--psnr-server", "--online-id"}


def public_options(argv: list[str]) -> str:
    """The run's command-line options with paths and names left out, safe to paste into an agent."""
    out, hide_next = [], False
    for a in argv:
        if hide_next:
            out.append("<given>")
            hide_next = False
        elif a in PRIVATE_OPTIONS:
            out.append(a)
            hide_next = True
        elif "=" in a and a.split("=", 1)[0] in PRIVATE_OPTIONS:
            out.append(a.split("=", 1)[0] + "=<given>")
        else:
            out.append(a)
    return " ".join(out)


# ---- what an input is -------------------------------------------------------------------

def detect_input(path: str) -> dict:
    """kind, title_id, title and a one-line note for an input path; kind 'unknown' when unreadable."""
    p = Path(path.strip()) if path else None
    if not p or not p.exists():
        return {"kind": "missing", "note": "No such file or folder"}
    ingest = _ingest_module()
    if p.is_dir():
        for sfo in (p / "PS3_GAME" / "PARAM.SFO", p / "PARAM.SFO"):
            if sfo.exists():
                meta = ingest.parse_param_sfo(sfo)
                return {"kind": "game folder", "title_id": meta.get("TITLE_ID", ""), "title": meta.get("TITLE", ""),
                        "note": "PS3_GAME folder"}
        if any(p.glob("*.pkg")):
            return {"kind": "package folder", "note": f"{len(list(p.glob('*.pkg')))} .pkg file(s)"}
        return {"kind": "unknown", "note": "Folder without PARAM.SFO or .pkg files"}
    suffix = p.suffix.lower()
    if suffix == ".pkg":
        meta = ingest.inspect_pkg_header(p)
        if not meta:
            return {"kind": "unknown", "note": "Not a PKG file (bad header)"}
        return {"kind": "package", "title_id": meta.get("TITLE_ID", ""), "content_id": meta.get("CONTENT_ID", ""),
                "note": "PKG"}
    if suffix == ".iso":
        return {"kind": "disc image", "note": "ISO: the title is read after extraction (needs 7-Zip)"}
    if p.name.upper() == "EBOOT.BIN" or suffix == ".elf":
        return {"kind": "executable", "note": "A single program: no title metadata"}
    return {"kind": "unknown", "note": "Not a PKG, ISO, PS3_GAME folder or EBOOT"}


# ---- tools the pipeline uses ------------------------------------------------------------

def preflight(runtime: Path | None = None) -> list[dict]:
    """Each tool: name, found (path or ''), needed_for, and whether the pipeline can run without it."""
    runtime = runtime or ROOT / "runtime"

    def which(*names):
        for n in names:
            hit = shutil.which(n)
            if hit:
                return hit
        return ""

    lifter = runtime / "tools" / "ppu_lifter.py"
    return [
        {"name": "Python 3.10+", "found": sys.executable if sys.version_info >= (3, 10) else "",
         "needed_for": "everything", "optional": False},
        {"name": "ps3recomp runtime", "found": str(lifter) if lifter.exists() else "",
         "needed_for": "lifting PPU code (without it: empty function bodies)", "optional": False,
         "fix": "git submodule update --init --depth 1 ps3-autotoolkit/runtime"},
        {"name": "CMake", "found": which("cmake"), "needed_for": "Build", "optional": True},
        {"name": "Ninja", "found": which("ninja"), "needed_for": "Build", "optional": True},
        {"name": "C++ compiler", "found": which("cl", "clang++", "g++", "c++"), "needed_for": "Build", "optional": True},
        {"name": "7-Zip", "found": which("7z", "7zz", "7za", "nanazipc"), "needed_for": "ISO input", "optional": True},
        {"name": "glslangValidator", "found": which("glslangValidator"), "needed_for": "SPIR-V shader files",
         "optional": True},
    ]


# ---- what a project holds ---------------------------------------------------------------

def _count(path: Path) -> int | None:
    data = _json(path, None)
    return len(data) if isinstance(data, list) else None


def _executable(project: Path) -> Path | None:
    name = _json(project / "recomp_manifest.json", {}).get("executable", "")
    build = project / "build"
    if not name or not build.is_dir():
        return None
    for cand in (name, Path(name).stem):  # Windows builds keep .exe, others do not
        for p in sorted(build.rglob(cand)):
            if p.is_file() and "CMakeFiles" not in p.relative_to(build).parts:
                return p
    return None


def summary(project: Path) -> dict:
    project = Path(project).resolve()
    work = project / "work"
    meta = _json(work / "title_meta.json", {})
    manifest = _json(project / "recomp_manifest.json", {})
    recomp = project / "src" / "recomp"
    real_lift = recomp.is_dir() and any(recomp.glob("ppu_recomp_*.cpp"))
    fallback = (recomp / "recomp_entry.cpp").exists() and not real_lift
    exe = _executable(project)
    zips = sorted((project / "dist").glob("*.zip")) if (project / "dist").is_dir() else []
    stages = {
        "scanned": (work / "prx_imports.json").exists(),
        "lifted": real_lift,
        "built": exe is not None,
        "packaged": bool(zips),
    }
    runs = rp.list_runs(project)
    last = runs[0] if runs else None
    return {
        "path": str(project),
        "exists": project.is_dir(),
        "console": CONSOLE,
        "title": meta.get("TITLE") or manifest.get("name") or project.name,
        "title_id": next((t for t in (meta.get("TITLE_ID"), manifest.get("title_id")) if t and t not in PLACEHOLDER_IDS), ""),
        "stages": stages,
        "lift": "ppu_lifter" if real_lift else ("fallback: empty function bodies" if fallback else "none"),
        "enters_game_code": False,  # the generated main() stops before the game's entry point
        "online": "[network]" in (project / "config.toml").read_text(encoding="utf-8", errors="replace")
        if (project / "config.toml").exists() else False,
        "counts": {
            "imports": _count(work / "EBOOT.imports.json"),
            "syscalls": _count(work / "lv2_syscalls.json"),
            "spu_images": _count(work / "spu_manifest.json"),
            "shaders": _count(work / "rsx_shaders.json"),
            "functions": _count(work / "functions.json"),
        },
        "executable": str(exe.relative_to(project)) if exe else "",
        "packages": [str(z.relative_to(project)) for z in zips],
        "runs": len(runs),
        "last_run": {k: last.get(k) for k in ("run", "status", "started", "ended", "failed_step")} if last else None,
    }


def next_milestone(s: dict) -> str:
    st = s["stages"]
    if not st["scanned"]:
        return "Get the pipeline through its scan steps (01, 02, 08): the input has to be read first."
    if s["lift"] != "ppu_lifter":
        return ("Lift the PPU code with ps3recomp: fetch the runtime submodule "
                "(git submodule update --init --depth 1 ps3-autotoolkit/runtime) and run the pipeline again.")
    if not st["built"]:
        return "Build the generated project: run the pipeline with --build and fix compile and link errors."
    return ("Enter game code: the generated main() sets up input, audio and the function table, then exits. "
            "Link the ps3recomp runtime and call the game's entry point, then work toward the first frame.")


# ---- a prompt for a coding agent --------------------------------------------------------

def agent_prompt(project: Path, run: int | None = None) -> str:
    project = Path(project).resolve()
    s = summary(project)
    runs = rp.list_runs(project)
    rec = next((r for r in runs if r.get("run") == run), None) if run else (runs[0] if runs else None)
    pin = (rec or {}).get("runtime_pin") or runtime_pin()
    lines = [
        f"You are helping port a PS3 game by static recompilation with PSRecomp-AutoToolkits "
        f"{(rec or {}).get('toolkit_version') or rp.toolkit_version()} (ps3recomp {pin[:8] or 'not fetched'}).",
        f"Project folder: {project}",
        f"Title: {s['title']} [{s['title_id'] or 'no title ID'}]",
        "",
    ]
    if rec:
        secs = rp.run_seconds(rec)
        took = f" after {secs:.0f} s" if secs is not None else ""
        status = rec.get("status")
        if status == "failed":
            lines.append(f"Run #{rec['run']} failed at {rec.get('failed_step')}{took}.")
        elif status == "ok":
            lines.append(f"Run #{rec['run']} finished{took}.")
        else:
            lines.append(f"Run #{rec['run']} did not finish ({status}).")
        lines.append(f"Options: {public_options(rec.get('argv') or []) or '(defaults)'}")
        done = [st["name"] for st in rec.get("steps", []) if st.get("rc") == 0]
        lines.append(f"Steps that passed: {', '.join(done) or 'none'}")
    reached = [k for k in STAGES if s["stages"][k]] or ["nothing yet"]
    lines.append(f"Reached: {', '.join(reached)}; lift: {s['lift']}; the generated main() does not enter game code.")
    c = s["counts"]
    lines.append("Counts: " + ", ".join(f"{k.replace('_', ' ')} {v}" for k, v in c.items() if v is not None))
    if rec:
        err = rp.first_error(project, rec["run"])
        if err:
            lines += ["", "First error line:", f"  {err}"]
        tail = rp.log_tail(project, rec["run"], 40)
        if tail:
            lines += ["", f"Last {len(tail)} log lines (full log: .recomp/runs/{rec['run']:04d}.log):"]
            lines += [f"  {t}" for t in tail]
    files = ["AGENTS.md", "work/functions.json", "work/EBOOT.imports.json", "src/recomp/", "CMakeLists.txt"]
    if rec and rec.get("status") == "failed" and str(rec.get("failed_step", "")).startswith("05"):
        files.insert(1, "build/ (CMake output)")
    lines += ["", "Read first: " + ", ".join(files)]
    if rec and rec.get("status") == "failed":
        lines.append(f"Goal: find why {rec.get('failed_step')} failed and fix it, in the generated project or the toolkit.")
    else:
        lines.append(f"Goal: {next_milestone(s)}")
    lines += ["",
              "Work only on the generated project and the toolkit. Do not ask for, read or handle game files beyond "
              "what is already in the project, keys or licence files, and do not help decrypt anything."]
    return "\n".join(lines)


# ---- AGENTS.md in each project ----------------------------------------------------------

def write_agents_md(project: Path) -> bool:
    """Write AGENTS.md for coding agents; leave a file the user wrote or edited alone. True if written."""
    project = Path(project)
    target = project / "AGENTS.md"
    if target.exists() and not target.read_text(encoding="utf-8", errors="replace").startswith(AGENTS_MARK):
        return False
    s = summary(project)
    reached = ", ".join(k for k in STAGES if s["stages"][k]) or "nothing yet"
    c = s["counts"]
    text = f"""{AGENTS_MARK}
# {s['title']} [{s['title_id'] or 'no title ID'}]: a PS3 recompilation project

Generated by PSRecomp-AutoToolkits {rp.toolkit_version()} (PS3 toolkit) with ps3recomp. This file is rewritten on
every pipeline run.

## Where it stands

- Reached: {reached}. PPU lift: {s['lift']}.
- The generated `src/main.cpp` sets up input, audio and the function table, then exits: it does not enter game code yet.
- Counts: {', '.join(f"{k.replace('_', ' ')} {v}" for k, v in c.items() if v is not None) or 'none yet'}.
- Next milestone: {next_milestone(s)}

## Layout

- `work/`: what the scans found (`functions.json`, `EBOOT.imports.json`, `lv2_syscalls.json`, `spu_manifest.json`,
  `rsx_shaders.json`, `title_meta.json`). Rewritten by each run.
- `src/`: generated sources; `src/recomp/` holds the lifted PPU code. A run overwrites them: keep your own code in
  new files.
- `build/`: CMake output (with `--build`). `dist/`: release zips (with `--package-release`).
- `.recomp/runs/`: one JSON record and one log per pipeline run.

## Status for tools

From the toolkit checkout, JSON for scripts and agents:

```sh
python ps3-autotoolkit/ps3_project.py show <this folder> --json
python ps3-autotoolkit/ps3_project.py runs <this folder> --json
python ps3-autotoolkit/ps3_project.py prompt <this folder>
```

## Rules

Work on the generated project and the toolkit only. Do not ask for, copy or commit game files, keys or licence
files, and do not help decrypt anything.
"""
    target.write_text(text, encoding="utf-8")
    return True


# ---- command line -----------------------------------------------------------------------

def _print(data, as_json: bool, text: str):
    print(json.dumps(data, indent=2) if as_json else text)


def main():
    if hasattr(sys.stdout, "reconfigure"):  # game titles and paths print on any Windows console code page
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description="Status of PS3 toolkit projects, for people and coding agents")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("list"); p.add_argument("--json", action="store_true")
    p = sub.add_parser("show"); p.add_argument("project"); p.add_argument("--json", action="store_true")
    p = sub.add_parser("runs"); p.add_argument("project"); p.add_argument("--json", action="store_true")
    p = sub.add_parser("prompt"); p.add_argument("project"); p.add_argument("--run", type=int)
    p = sub.add_parser("detect"); p.add_argument("input"); p.add_argument("--json", action="store_true")
    p = sub.add_parser("preflight"); p.add_argument("--json", action="store_true")
    a = ap.parse_args()

    if a.cmd == "list":
        items = [summary(Path(e["path"])) for e in rp.load_index() if e.get("console") == CONSOLE]
        text = "\n".join(f"{i['title_id'] or '-':10} {i['title'][:40]:40} {i['path']}" for i in items) or "(no projects)"
        _print(items, a.json, text)
    elif a.cmd == "show":
        s = summary(Path(a.project))
        text = "\n".join(f"{k}: {v}" for k, v in s.items())
        _print(s, a.json, text)
    elif a.cmd == "runs":
        runs = [{k: v for k, v in r.items() if k != "_file"} for r in rp.list_runs(Path(a.project))]
        text = "\n".join(f"#{r['run']:<4} {r.get('status', ''):8} {r.get('started', '')}  {r.get('failed_step') or ''}"
                         for r in runs) or "(no runs)"
        _print(runs, a.json, text)
    elif a.cmd == "prompt":
        print(agent_prompt(Path(a.project), a.run))
    elif a.cmd == "detect":
        d = detect_input(a.input)
        _print(d, a.json, "\n".join(f"{k}: {v}" for k, v in d.items()))
    elif a.cmd == "preflight":
        tools = preflight()
        text = "\n".join(f"{'ok ' if t['found'] else ('-- ' if t['optional'] else 'NO ')} {t['name']:18} "
                         f"{t['found'] or 'not found'} ({t['needed_for']})" for t in tools)
        _print(tools, a.json, text)


if __name__ == "__main__":
    main()
