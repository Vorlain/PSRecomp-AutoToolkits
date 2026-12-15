"""Projects and run history shared by the toolkits' windows and command lines.

A project is one output folder a toolkit generated. Each pipeline run writes a record to
<project>/.recomp/runs/NNNN.json and its log to NNNN.log next to it; the record is updated after
every step, so a run that was stopped or crashed still shows how far it got.

The list of known projects is kept in the user's settings folder, never in this repository:
  Windows  %APPDATA%\\PSRecomp-AutoToolkits\\projects.json
  macOS    ~/Library/Application Support/PSRecomp-AutoToolkits/projects.json
  Linux    $XDG_CONFIG_HOME/PSRecomp-AutoToolkits/projects.json (default ~/.config)
PSRECOMP_SETTINGS_DIR overrides the folder (the self-tests use it).

Standard library only, no Tk: the command lines and agents read the same data as the windows.
"""
import datetime
import json
import os
import re
import sys
import tempfile
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
RECORD_DIR = Path(".recomp") / "runs"
_RUN_FILE = re.compile(r"^(\d{4,})\.json$")


def toolkit_version() -> str:
    try:
        return (REPO_ROOT / "VERSION").read_text(encoding="utf-8").strip()
    except OSError:
        return "unknown"


def now_iso() -> str:
    return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat()


def settings_dir() -> Path:
    env = os.environ.get("PSRECOMP_SETTINGS_DIR")
    if env:
        return Path(env)
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return base / "PSRecomp-AutoToolkits"


def _write_json(path: Path, data) -> None:
    """Write through a temporary file, so a reader never sees half a file. Each writer has its own temporary
    file, and the swap is retried briefly: on Windows it fails while another program has the file open."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(json.dumps(data, indent=2))
        for attempt in range(5):
            try:
                os.replace(tmp, path)
                return
            except PermissionError:
                if attempt == 4:
                    raise
                time.sleep(0.05 * (attempt + 1))
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def _read_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return default


# ---- the project index -------------------------------------------------------------------

def index_path() -> Path:
    return settings_dir() / "projects.json"


def load_index() -> list[dict]:
    data = _read_json(index_path(), {})
    projects = data.get("projects", []) if isinstance(data, dict) else []
    return [p for p in projects if isinstance(p, dict) and p.get("path")]


def register_project(path: Path, console: str) -> None:
    """Add path to the index (or move it to the top). A failure here never stops a pipeline."""
    path = Path(path).resolve()
    try:
        projects = [p for p in load_index() if Path(p["path"]) != path]
        projects.insert(0, {"path": str(path), "console": console, "added": now_iso()})
        _write_json(index_path(), {"projects": projects})
    except OSError as e:
        print(f"[NOTE] Could not update the project list in {settings_dir()}: {e}")


def forget_project(path: Path) -> None:
    path = Path(path).resolve()
    projects = [p for p in load_index() if Path(p["path"]) != path]
    _write_json(index_path(), {"projects": projects})


# ---- run records -------------------------------------------------------------------------

def runs_dir(project: Path) -> Path:
    return Path(project) / RECORD_DIR


def list_runs(project: Path) -> list[dict]:
    """All run records of a project, newest first."""
    d = runs_dir(project)
    if not d.is_dir():
        return []
    runs = []
    for f in d.iterdir():
        if _RUN_FILE.match(f.name):
            rec = _read_json(f, None)
            if isinstance(rec, dict):
                rec["_file"] = str(f)
                runs.append(rec)
    return sorted(runs, key=lambda r: r.get("run", 0), reverse=True)


def run_log(project: Path, run: int) -> Path:
    return runs_dir(project) / f"{run:04d}.log"


def log_tail(project: Path, run: int, lines: int = 40) -> list[str]:
    try:
        text = run_log(project, run).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    return text.splitlines()[-lines:]


def first_error(project: Path, run: int) -> str:
    """The first line of a run's log that reads like an error."""
    try:
        text = run_log(project, run).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    lines = text.splitlines()
    for line in lines:  # the toolkit's own message, when a step printed one
        if "[ERROR]" in line and "failed with exit code" not in line:
            return line.strip()
    for i, line in enumerate(lines):
        if line.startswith("Traceback"):  # a Python error: its last line names it
            for after in lines[i + 1:]:
                if after and not after.startswith((" ", "\t")):
                    return after.strip()
        if re.search(r"\berror\b|FAILED", line, re.I):
            return line.strip()
    return ""


class RunRecorder:
    """Writes one run's record as the pipeline goes. Use start(), step_start(), step_end(), finish()."""

    def __init__(self, project: Path, console: str, argv: list[str], options: dict, planned: list[str],
                 runtime_pin: str = ""):
        self.project = Path(project).resolve()
        d = runs_dir(self.project)
        d.mkdir(parents=True, exist_ok=True)
        numbers = [int(m.group(1)) for f in d.iterdir() if (m := _RUN_FILE.match(f.name))]
        n = max(numbers, default=0) + 1
        while True:  # claim the number: a second pipeline on the same folder takes the next one
            try:
                with open(d / f"{n:04d}.json", "x", encoding="utf-8"):
                    break
            except FileExistsError:
                n += 1
        self.path = d / f"{n:04d}.json"
        self.log_path = d / f"{n:04d}.log"
        self.record = {
            "run": n, "console": console, "toolkit_version": toolkit_version(), "runtime_pin": runtime_pin,
            "started": now_iso(), "ended": None, "status": "running", "pid": os.getpid(),
            "argv": argv, "options": options, "planned": planned, "steps": [], "failed_step": None,
        }
        self._save()

    def _save(self) -> None:
        if not self.path.parent.is_dir():
            return  # --clean-public removed .recomp/ during the run: it holds local paths
        try:
            _write_json(self.path, self.record)
        except OSError as e:  # the record is a convenience: never stop a pipeline over it
            print(f"[NOTE] Could not update the run record {self.path}: {e}")

    def step_start(self, name: str) -> None:
        self.record["steps"].append({"name": name, "started": now_iso(), "seconds": None, "rc": None})
        self._save()

    def step_end(self, rc: int, seconds: float) -> None:
        step = self.record["steps"][-1]
        step["rc"], step["seconds"] = rc, round(seconds, 1)
        self._save()

    def finish(self, status: str, failed_step: str | None = None) -> None:
        self.record.update(status=status, failed_step=failed_step, ended=now_iso())
        self._save()


def mark_stopped(record_file: Path) -> None:
    """Called by a window that stopped a run: the pipeline had no chance to finish its record."""
    rec = _read_json(Path(record_file), None)
    if isinstance(rec, dict) and rec.get("status") == "running":
        rec.update(status="stopped", ended=now_iso())
        _write_json(Path(record_file), rec)


def run_seconds(rec: dict) -> float | None:
    try:
        a = datetime.datetime.fromisoformat(rec["started"])
        b = datetime.datetime.fromisoformat(rec["ended"])
        return (b - a).total_seconds()
    except (KeyError, TypeError, ValueError):
        return None


def ago(iso: str | None) -> str:
    """'3 minutes ago' for an ISO time, or '' when there is none."""
    if not iso:
        return ""
    try:
        then = datetime.datetime.fromisoformat(iso)
    except ValueError:
        return ""
    s = (datetime.datetime.now(datetime.timezone.utc) - then).total_seconds()
    for unit, size in (("day", 86400), ("hour", 3600), ("minute", 60)):
        if s >= size:
            n = int(s // size)
            return f"{n} {unit}{'s' if n != 1 else ''} ago"
    return "just now"
