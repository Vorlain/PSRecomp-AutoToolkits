#!/usr/bin/env python3
import argparse
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(ROOT.parent / "common"))
sys.path.insert(0, str(ROOT))
import recomp_projects  # noqa: E402  (common/recomp_projects.py)
import ps3_project  # noqa: E402

PLAN_PREFIX = "[PIPELINE] Plan: "


def run_step(script_name: str, args: list[str], log) -> int:
    """Run one step, copying its output to the console and to the run log. Returns its exit code."""
    banner = f"\n{'='*60}\n[PIPELINE] Running {script_name}\n{'='*60}\n"
    sys.stdout.write(banner)
    sys.stdout.flush()
    log.write(banner.encode("utf-8"))
    cmd = [sys.executable, str(SCRIPTS / script_name)] + args
    # UTF-8 output from every step, whatever the console code page: the window and the log read it as UTF-8.
    env = dict(os.environ, PYTHONUNBUFFERED="1", PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env)
    for raw in proc.stdout:
        sys.stdout.buffer.write(raw)
        sys.stdout.buffer.flush()
        log.write(raw)
        log.flush()
    return proc.wait()


def plan_steps(args, out_dir: Path) -> list[tuple[str, list[str]]]:
    """The steps this run takes, in order, with their arguments."""
    project = ["--project", str(out_dir)]
    steps = []
    if args.update_nids:
        steps.append(("update_nid_db.py", ["--db", str(ROOT / "databases" / "nids.json")]))

    ingest_args = ["--input", args.input, "--out", str(out_dir)]
    for u in args.update:
        ingest_args.extend(["--update", u])
    for d in args.dlc:
        ingest_args.extend(["--dlc", d])
    for r in args.rap:
        ingest_args.extend(["--rap", r])
    if args.extract_assets:
        ingest_args.append("--extract-assets")

    steps.append(("01_ingest_decrypt.py", ingest_args))
    steps.append(("10_trophy_trp_extract.py", project))
    if args.extract_assets:
        steps.append(("07_unpack_psarc.py", project))
    steps.append(("02_prx_nid_scan.py", project + ["--db", str(ROOT / "databases" / "nids.json")]))
    steps.append(("08_lv2_syscall_scan.py", project))
    if not args.skip_spu:
        steps.append(("03_spu_carver.py", project))
    steps.append(("09_rsx_shader_scan.py", project))
    steps.append(("04_lift_and_patch.py", project + ["--runtime", args.runtime]))
    if args.enable_rpcn:
        steps.append(("12_rpcn_netcode_patch.py", project + ["--spu-threads", str(args.spu_threads)]))
    steps.append(("05_scaffold_build.py", project + ["--runtime", args.runtime] + (["--build"] if args.build else [])))
    if args.online == "psnr":
        steps.append(("13_np_online.py", project + ["--server", args.psnr_server, "--online-id", args.online_id]))
    if args.package_release:
        steps.append(("11_package_release.py", project))
    if args.clean_public:
        steps.append(("06_sanitize_tree.py", project))
    return steps


def main():
    parser = argparse.ArgumentParser(description="PS3 Static Recompilation Auto-Toolkit")
    parser.add_argument("--input", "-i", required=True, help="Path to PS3_GAME folder, ISO, PKG, or EBOOT.BIN")
    parser.add_argument("--out", "-o", required=True, help="Output recompilation project directory")
    parser.add_argument("--update", "-u", action="append", default=[], help="Path(s) to game update .pkg file(s)")
    parser.add_argument("--dlc", "-d", action="append", default=[], help="Path(s) to DLC .pkg file(s) or folder")
    parser.add_argument("--rap", "-r", action="append", default=[], help="Path(s) to .rap license file(s) or folder")
    parser.add_argument("--extract-assets", action="store_true", help="Extract & unpack .psarc/data archives")
    parser.add_argument("--update-nids", action="store_true", help="Refresh NID database from RPCS3 before scanning")
    parser.add_argument("--runtime", default=str(ROOT / "runtime"), help="Path to ps3recomp runtime SDK")
    parser.add_argument("--skip-spu", action="store_true", help="Skip embedded SPU binary carving")
    parser.add_argument("--enable-rpcn", action=argparse.BooleanOptionalAction, default=True, help="Hook cellNp/sceNp NIDs to RPCN matchmaking (--no-enable-rpcn to skip)")
    parser.add_argument("--online", choices=["off", "psnr"], default="off", help="Online play: psnr writes re-psn settings and run_online launchers (13_np_online.py)")
    parser.add_argument("--psnr-server", default="", help="re-psn server for --online psnr, host or host:port (default: PSNR_SERVER at run time)")
    parser.add_argument("--online-id", default="", help="Online ID for --online psnr, 3-16 letters, digits, - or _ (optional)")
    parser.add_argument("--spu-threads", type=int, default=6, help="Host SPU worker thread count")
    parser.add_argument("--build", action="store_true", help="Run CMake configure & build after scaffolding")
    parser.add_argument("--package-release", action="store_true", help="Package compiled output into dist/<TITLE_ID>_Windows_x64.zip")
    parser.add_argument("--clean-public", action="store_true", help="Strip copyrighted/local artifacts before release")
    args = parser.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    out_dir = Path(args.out).resolve()
    steps = plan_steps(args, out_dir)
    print(PLAN_PREFIX + ", ".join(name for name, _ in steps), flush=True)
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
        rec = recomp_projects.RunRecorder(out_dir, "PS3", sys.argv[1:], vars(args), [name for name, _ in steps],
                                          runtime_pin=ps3_project.runtime_pin(Path(args.runtime)))
    except OSError as e:
        print(f"[ERROR] Cannot write to the output folder {out_dir}: {e.strerror or e}")
        sys.exit(1)
    recomp_projects.register_project(out_dir, "PS3")
    print(f"[PIPELINE] Run #{rec.record['run']}: record {rec.path}", flush=True)

    current = None
    try:
        with open(rec.log_path, "ab") as log:
            for name, step_args in steps:
                current = name
                rec.step_start(name)
                t0 = time.monotonic()
                rc = run_step(name, step_args, log)
                rec.step_end(rc, time.monotonic() - t0)
                if rc != 0:
                    msg = f"[ERROR] {name} failed with exit code {rc}\n"
                    sys.stdout.write(msg)
                    log.write(msg.encode("utf-8"))
                    rec.finish("failed", failed_step=name)
                    sys.exit(rc)
    except KeyboardInterrupt:
        rec.finish("stopped", failed_step=current)
        print(f"\n[PIPELINE] Stopped during {current}.")
        sys.exit(130)
    except SystemExit:
        raise
    except BaseException:
        rec.finish("failed", failed_step=current)  # the record must not say "running" after the pipeline is gone
        raise

    rec.finish("ok")
    if args.clean_public:
        # The run history holds local paths: a public tree goes without it (and without AGENTS.md).
        shutil.rmtree(out_dir / ".recomp", ignore_errors=True)
        print("[CLEAN] Removed .recomp/ (run history).")
    else:
        ps3_project.write_agents_md(out_dir)
    print(f"\n[DONE] PS3 Recompilation Project ready at: {out_dir}")

if __name__ == "__main__":
    main()
