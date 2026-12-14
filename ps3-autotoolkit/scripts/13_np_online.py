#!/usr/bin/env python3
"""Online play through re-psn (https://github.com/undecuple/re-psn), a PSN-style server for recompiled games.

The ps3recomp runtime this toolkit links (runtime/, libs/network/np_psnr.c) already answers the title's NP
calls (sign-in, Matching2 rooms, signaling) through a re-psn server. It switches that on at run time from
the environment:

  PS3_NET_ONLINE    set (any value): the network reports itself connected
  PSNR_SERVER       host or host:port of the re-psn server (port 36100 when left out)
  PS3_NP_ONLINE_ID  optional: the player's online ID, 3-16 letters, digits, - or _

This step writes those settings into the generated project: a [network] section in config.toml, and
run_online.bat / run_online.sh launchers that set them and start the executable. Nothing is patched in
the game code. A PSNR_SERVER or PS3_NP_ONLINE_ID already in the environment wins over the values written
here, so a launcher (for example the re-psn desktop app's Play) can pick the server at start.
"""
import argparse
import json
import re
import stat
from pathlib import Path

HOST_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9.-]{0,251}[A-Za-z0-9])?$")
ONLINE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{3,16}$")


def check_server(value: str) -> str:
    """host or host:port, with only the characters a host name or IPv4 address uses."""
    host, sep, port = value.partition(":")
    if not HOST_RE.match(host):
        raise ValueError(f"not a host name or IPv4 address: {host!r}")
    if sep:
        if not port.isdigit() or not 1 <= int(port) <= 65535:
            raise ValueError(f"not a port from 1 to 65535: {port!r}")
    return value


def np_imports(project: Path) -> list[str]:
    """The cellNp/sceNp functions the title imports (from 02_prx_nid_scan's list), for the report."""
    imports_file = project / "work" / "EBOOT.imports.json"
    if not imports_file.exists():
        return []
    raw = json.loads(imports_file.read_text(encoding="utf-8"))
    entries = raw if isinstance(raw, list) else raw.get("imports", [])
    names = (item.get("name", "") if isinstance(item, dict) else str(item) for item in entries)
    return sorted({n for n in names if n.startswith(("cellNp", "sceNp"))})


def executable_name(project: Path) -> str:
    manifest = project / "recomp_manifest.json"
    if manifest.exists():
        exe = json.loads(manifest.read_text(encoding="utf-8")).get("executable", "")
        if re.match(r"^[A-Za-z0-9_.-]+$", exe):
            return exe
    raise SystemExit("[ERROR] recomp_manifest.json has no usable executable name; run 05_scaffold_build.py first")


def write_launchers(project: Path, exe: str, server: str, online_id: str) -> None:
    bat = ["@echo off", "rem Starts the game online through re-psn (see config.toml, [network]).",
           "set PS3_NET_ONLINE=1"]
    sh = ["#!/bin/sh", "# Starts the game online through re-psn (see config.toml, [network]).",
          "export PS3_NET_ONLINE=1"]
    if server:
        bat.append(f"if not defined PSNR_SERVER set PSNR_SERVER={server}")
        sh.append(f'export PSNR_SERVER="${{PSNR_SERVER:-{server}}}"')
    else:
        bat.append('if not defined PSNR_SERVER (echo Set PSNR_SERVER to your re-psn server, host or host:port. & exit /b 1)')
        sh.append('[ -n "$PSNR_SERVER" ] || { echo "Set PSNR_SERVER to your re-psn server, host or host:port." >&2; exit 1; }')
        sh.append("export PSNR_SERVER")
    if online_id:
        bat.append(f"if not defined PS3_NP_ONLINE_ID set PS3_NP_ONLINE_ID={online_id}")
        sh.append(f'export PS3_NP_ONLINE_ID="${{PS3_NP_ONLINE_ID:-{online_id}}}"')
    bat.append(f'"%~dp0{exe}" %*')
    sh.append(f'exec "$(dirname "$0")/{exe.removesuffix(".exe")}" "$@"')
    (project / "run_online.bat").write_text("\r\n".join(bat) + "\r\n", encoding="utf-8")
    sh_path = project / "run_online.sh"
    sh_path.write_text("\n".join(sh) + "\n", encoding="utf-8")
    sh_path.chmod(sh_path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


SECTION_RE = re.compile(r"^\s*\[([^\]]*)\]\s*(?:#.*)?$")


def without_network_section(text: str) -> str:
    """text with every [network] section removed: its header line and the lines up to the next section header."""
    kept, skipping = [], False
    for line in text.splitlines():
        header = SECTION_RE.match(line)
        if header:
            skipping = header.group(1).strip() == "network"
        if not skipping:
            kept.append(line)
    return "\n".join(kept)


def write_config(project: Path, server: str, online_id: str) -> None:
    config = project / "config.toml"
    text = config.read_text(encoding="utf-8") if config.exists() else ""
    text = without_network_section(text).rstrip("\n")
    text += ("\n\n[network]\n"
             'backend = "re-psn"\n'
             f'server = "{server}"\n'
             f'online_id = "{online_id}"\n'
             "# The runtime reads the environment, not this file: run_online.bat / run_online.sh set\n"
             "# PS3_NET_ONLINE, PSNR_SERVER and PS3_NP_ONLINE_ID from these values.\n")
    config.write_text(text, encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--project", required=True)
    parser.add_argument("--server", default="", help="re-psn server, host or host:port (default: PSNR_SERVER at run time)")
    parser.add_argument("--online-id", default="", help="online ID, 3-16 letters, digits, - or _ (optional)")
    args = parser.parse_args()

    project = Path(args.project)
    try:
        server = check_server(args.server) if args.server else ""
    except ValueError as e:
        raise SystemExit(f"[ERROR] --psnr-server: {e}")
    if args.online_id and not ONLINE_ID_RE.match(args.online_id):
        raise SystemExit("[ERROR] --online-id: use 3-16 letters, digits, - or _")

    exe = executable_name(project)
    write_config(project, server, args.online_id)
    write_launchers(project, exe, server, args.online_id)

    imports = np_imports(project)
    report = {"backend": "re-psn", "server": server, "online_id": args.online_id, "np_imports": imports}
    (project / "work").mkdir(exist_ok=True)
    (project / "work" / "np_online.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    where = server or "PSNR_SERVER at run time"
    print(f"[OK] Online through re-psn ({where}): run_online.bat / run_online.sh; "
          f"{len(imports)} cellNp/sceNp imports found.")


if __name__ == "__main__":
    main()
