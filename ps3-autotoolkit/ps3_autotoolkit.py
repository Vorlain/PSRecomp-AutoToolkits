#!/usr/bin/env python3
import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SCRIPTS = ROOT / "scripts"

def run_step(script_name: str, args: list[str]):
    script_path = SCRIPTS / script_name
    print(f"\n{'='*60}\n[PIPELINE] Running {script_name}\n{'='*60}", flush=True)
    cmd = [sys.executable, str(script_path)] + args
    res = subprocess.run(cmd)
    if res.returncode != 0:
        print(f"[ERROR] {script_name} failed with exit code {res.returncode}")
        sys.exit(res.returncode)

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

    out_dir = Path(args.out).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    if args.update_nids:
        run_step("update_nid_db.py", ["--db", str(ROOT / "databases" / "nids.json")])

    ingest_args = ["--input", args.input, "--out", str(out_dir)]
    for u in args.update:
        ingest_args.extend(["--update", u])
    for d in args.dlc:
        ingest_args.extend(["--dlc", d])
    for r in args.rap:
        ingest_args.extend(["--rap", r])
    if args.extract_assets:
        ingest_args.append("--extract-assets")

    run_step("01_ingest_decrypt.py", ingest_args)
    run_step("10_trophy_trp_extract.py", ["--project", str(out_dir)])

    if args.extract_assets:
        run_step("07_unpack_psarc.py", ["--project", str(out_dir)])

    run_step("02_prx_nid_scan.py", ["--project", str(out_dir), "--db", str(ROOT / "databases" / "nids.json")])
    run_step("08_lv2_syscall_scan.py", ["--project", str(out_dir)])

    if not args.skip_spu:
        run_step("03_spu_carver.py", ["--project", str(out_dir)])

    run_step("09_rsx_shader_scan.py", ["--project", str(out_dir)])
    run_step("04_lift_and_patch.py", ["--project", str(out_dir), "--runtime", args.runtime])
    if args.enable_rpcn:
        run_step("12_rpcn_netcode_patch.py", ["--project", str(out_dir), "--spu-threads", str(args.spu_threads)])

    scaffold_args = ["--project", str(out_dir), "--runtime", args.runtime]
    if args.build:
        scaffold_args.append("--build")
    run_step("05_scaffold_build.py", scaffold_args)

    if args.online == "psnr":
        run_step("13_np_online.py", ["--project", str(out_dir), "--server", args.psnr_server, "--online-id", args.online_id])

    if args.package_release:
        run_step("11_package_release.py", ["--project", str(out_dir)])

    if args.clean_public:
        run_step("06_sanitize_tree.py", ["--project", str(out_dir)])

    print(f"\n[DONE] PS3 Recompilation Project ready at: {out_dir}")

if __name__ == "__main__":
    main()
