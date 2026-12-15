#!/usr/bin/env python3
import json
import os
import shutil
import struct
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TEST_ROOT = ROOT / "tests" / "_selftest_tmp"

def build_synthetic_sfo(title_id: str, title_name: str) -> bytes:
    entries = [
        ("APP_VER", 0x0204, b"01.00\x00\x00\x00"),
        ("TITLE", 0x0204, title_name.encode("utf-8") + b"\x00"),
        ("TITLE_ID", 0x0204, title_id.encode("utf-8") + b"\x00"),
    ]
    key_table = bytearray()
    data_table = bytearray()
    index_table = bytearray()

    for k, fmt, val in entries:
        k_off = len(key_table)
        key_table.extend(k.encode("utf-8") + b"\x00")
        v_off = len(data_table)
        data_table.extend(val)
        while len(data_table) % 4 != 0:
            data_table.append(0)
        index_table.extend(struct.pack("<HHIII", k_off, fmt, len(val), len(val), v_off))

    while len(key_table) % 4 != 0:
        key_table.append(0)

    key_table_off = 20 + len(index_table)
    data_table_off = key_table_off + len(key_table)
    hdr = struct.pack("<IIIII", 0x46535000, 0x00000101, key_table_off, data_table_off, len(entries))
    return bytes(hdr + index_table + key_table + data_table)

def build_synthetic_spu_elf() -> bytes:
    # Minimal 32-bit Big-Endian EM_SPU (23) ELF
    hdr = bytearray(52)
    hdr[0:4] = b"\x7fELF"
    hdr[4] = 1  # ELFCLASS32
    hdr[5] = 2  # ELFDATA2MSB
    hdr[6] = 1
    struct.pack_into(">HHIIIIIHHHHHH", hdr, 16, 2, 23, 1, 0x100, 0, 52, 0, 52, 0, 0, 40, 1, 0)
    shdr = bytearray(40)
    return bytes(hdr + shdr)

IMPORTS_VA = 0x00030000
# (module, NID, name) of the synthetic EBOOT's imports, one function each
SYNTHETIC_IMPORTS = [("sys_io", 0x1CF98800, "cellPadInit"), ("sceNp", 0xBD28FDBF, "sceNpInit")]


def build_synthetic_imports() -> bytes:
    """An import table as a real EBOOT carries it, mapped at IMPORTS_VA: sys_proc_prx_param
    (size, magic, version, unk, export start/end, import start/end), then one 0x2C-byte
    lib stub entry per module, the module names, NID tables and stub tables."""
    n = len(SYNTHETIC_IMPORTS)
    entries_off = 0x40
    names_off = entries_off + n * 0x2C
    names = b""
    name_offs = []
    for mod, _, _ in SYNTHETIC_IMPORTS:
        name_offs.append(names_off + len(names))
        names += mod.encode() + b"\x00"
    nids_off = (names_off + len(names) + 3) & ~3
    stubs_off = nids_off + 4 * n
    targets_off = stubs_off + 4 * n
    blob = bytearray(targets_off + 8 * n)
    struct.pack_into(">IIIIIIII", blob, 0, 0x40, 0x1B434CEC, 4, 0, 0, 0,
                     IMPORTS_VA + entries_off, IMPORTS_VA + names_off)
    for i, (mod, nid, _) in enumerate(SYNTHETIC_IMPORTS):
        e = entries_off + i * 0x2C
        # size, unused, version, attributes, functions, variables, TLS variables
        struct.pack_into(">BBHHHHH", blob, e, 0x2C, 0, 1, 0x0009, 1, 0, 0)
        struct.pack_into(">III", blob, e + 16, IMPORTS_VA + name_offs[i],
                         IMPORTS_VA + nids_off + 4 * i, IMPORTS_VA + stubs_off + 4 * i)
        struct.pack_into(">I", blob, nids_off + 4 * i, nid)
        struct.pack_into(">I", blob, stubs_off + 4 * i, IMPORTS_VA + targets_off + 8 * i)
    blob[names_off:names_off + len(names)] = names
    return bytes(blob)


def build_synthetic_ppu_elf() -> bytes:
    # Build 64-bit Big-Endian PS3 ELF with PT_LOAD (.text + embedded SPU + Cg shader) and .opd section
    spu_blob = build_synthetic_spu_elf()
    cg_blob = b"CG\x00\x00" + struct.pack(">HHI", 7003, 1, 32) + (b"\x00" * 20)

    # PowerPC64 instructions: li r11, 41 (0x39600029); sc (0x44000002); blr (0x4E800020)
    text_code = struct.pack(">III", 0x39600029, 0x44000002, 0x4E800020) + spu_blob + cg_blob
    opd_data = struct.pack(">II", 0x00010100, 0x00020000)
    shstrtab = b"\x00.text\x00.opd\x00.shstrtab\x00"

    ehdr_size = 64
    phdr_size = 56
    text_off = 0x100
    opd_off = text_off + len(text_code)
    shstr_off = opd_off + len(opd_data)
    imports_blob = build_synthetic_imports()
    imports_off = (shstr_off + len(shstrtab) + 7) & ~7
    shdr_off = (imports_off + len(imports_blob) + 7) & ~7

    total_size = shdr_off + 4 * 64
    buf = bytearray(total_size)

    # ELF64 Big-Endian Header
    buf[0:4] = b"\x7fELF"
    buf[4] = 2  # ELFCLASS64
    buf[5] = 2  # ELFDATA2MSB
    buf[6] = 1
    struct.pack_into(">HHIQQQIHHHHHH", buf, 16,
        2, 21, 1, 0x00010100, ehdr_size, shdr_off, 0, ehdr_size, phdr_size, 3, 64, 4, 3
    )

    # PT_LOAD (PF_R | PF_X = 5)
    struct.pack_into(">IIQQQQQQ", buf, ehdr_size,
        1, 5, text_off, 0x00010100, 0x00010100, len(text_code), len(text_code), 0x100
    )
    # PT_LOAD (PF_R | PF_W = 6) for the import tables, and PT_PROC_PRX_PARAM pointing at them
    struct.pack_into(">IIQQQQQQ", buf, ehdr_size + phdr_size,
        1, 6, imports_off, IMPORTS_VA, IMPORTS_VA, len(imports_blob), len(imports_blob), 0x10
    )
    struct.pack_into(">IIQQQQQQ", buf, ehdr_size + 2 * phdr_size,
        0x60000002, 4, imports_off, IMPORTS_VA, IMPORTS_VA, 0x40, 0x40, 0x4
    )
    buf[imports_off:imports_off + len(imports_blob)] = imports_blob

    buf[text_off:text_off + len(text_code)] = text_code
    buf[opd_off:opd_off + len(opd_data)] = opd_data
    buf[shstr_off:shstr_off + len(shstrtab)] = shstrtab

    # Section 1: .text
    struct.pack_into(">IIQQQQIIQQ", buf, shdr_off + 1 * 64, 1, 1, 6, 0x00010100, text_off, len(text_code), 0, 0, 4, 0)
    # Section 2: .opd
    struct.pack_into(">IIQQQQIIQQ", buf, shdr_off + 2 * 64, 7, 1, 3, 0x00020000, opd_off, len(opd_data), 0, 0, 8, 0)
    # Section 3: .shstrtab
    struct.pack_into(">IIQQQQIIQQ", buf, shdr_off + 3 * 64, 12, 3, 0, 0, shstr_off, len(shstrtab), 0, 0, 1, 0)

    return bytes(buf)

def check_run_records(out_proj: Path, game_dir: Path):
    """Run history, project list, AGENTS.md and the ps3_project.py JSON entry point."""
    sys.path.insert(0, str(ROOT.parent / "common"))
    import recomp_projects as rp

    runs = rp.list_runs(out_proj)
    assert len(runs) == 1 and runs[0]["status"] == "ok", f"run record after a good run: {runs}"
    rec = runs[0]
    assert [s["name"] for s in rec["steps"]] == rec["planned"] and all(s["rc"] == 0 for s in rec["steps"]), rec
    assert rec["planned"][0] == "01_ingest_decrypt.py" and "11_package_release.py" in rec["planned"], rec["planned"]
    assert "[PIPELINE] Running 05_scaffold_build.py" in rp.run_log(out_proj, 1).read_text(encoding="utf-8")
    assert any(Path(e["path"]) == out_proj.resolve() for e in rp.load_index()), "project not in the project list"
    agents = (out_proj / "AGENTS.md").read_text(encoding="utf-8")
    assert "TEST99999" in agents and "does not enter game code" in agents, "AGENTS.md"

    tool = ROOT / "ps3_project.py"
    show = json.loads(subprocess.run([sys.executable, str(tool), "show", str(out_proj), "--json"],
                                     capture_output=True, text=True, check=True).stdout)
    assert show["title_id"] == "TEST99999" and show["stages"]["scanned"] and show["stages"]["packaged"], show
    assert show["counts"]["syscalls"] == 1 and show["last_run"]["status"] == "ok", show
    det = json.loads(subprocess.run([sys.executable, str(tool), "detect", str(game_dir.parent), "--json"],
                                    capture_output=True, text=True, check=True).stdout)
    assert det["kind"] == "game folder" and det["title_id"] == "TEST99999", det

    # A failing run is recorded with the step it stopped at, and the agent prompt says so.
    bad = subprocess.run([sys.executable, str(ROOT / "ps3_autotoolkit.py"), "--input", str(TEST_ROOT / "missing"),
                          "--out", str(out_proj)], capture_output=True, text=True)
    assert bad.returncode != 0, "pipeline accepted a missing input"
    last = rp.list_runs(out_proj)[0]
    assert last["run"] == 2 and last["status"] == "failed" and last["failed_step"] == "01_ingest_decrypt.py", last
    prompt = subprocess.run([sys.executable, str(tool), "prompt", str(out_proj)], capture_output=True, text=True,
                            check=True).stdout
    assert "Run #2 failed at 01_ingest_decrypt.py" in prompt and "Input path does not exist" in prompt, prompt
    assert "do not help decrypt" in prompt, "agent prompt lacks the game-data rule"

    # The agent prompt names the options but leaves out paths and names.
    options = next(line for line in prompt.splitlines() if line.startswith("Options:"))
    assert options == "Options: --input <given> --out <given>", options
    sys.path.insert(0, str(ROOT))
    import ps3_project
    assert ps3_project.public_options(["--out=/home/x/p", "--online-id", "me", "--build"]) == \
        "--out=<given> --online-id <given> --build"
    # An empty runtime/ folder is not a ps3recomp checkout: no pin, not the toolkit's own commit.
    empty_rt = TEST_ROOT / "empty_runtime"
    empty_rt.mkdir()
    assert ps3_project.runtime_pin(empty_rt) == "", "runtime pin taken from the enclosing repository"

    # Inputs with nothing to recompile fail at the first step with one [ERROR] line, not [DONE].
    for name, data in (("empty.elf", b""), ("short.elf", b"\x7fELF\x02\x02\x01" + bytes(0x20)),
                       ("noise.bin", b"not a ps3 file")):
        bad_in = TEST_ROOT / name
        bad_in.write_bytes(data)
        res = subprocess.run([sys.executable, str(ROOT / "ps3_autotoolkit.py"), "--input", str(bad_in),
                              "--out", str(TEST_ROOT / f"out_{name}")], capture_output=True, text=True)
        assert res.returncode != 0 and "No PS3 executable found" in res.stdout, (name, res.stdout[-800:])
        assert "Traceback" not in res.stdout + res.stderr, (name, res.stdout[-800:])

    # --build without CMake on PATH: a clear error before anything runs.
    no_tools = TEST_ROOT / "no_tools"
    no_tools.mkdir()
    res = subprocess.run([sys.executable, str(ROOT / "scripts" / "05_scaffold_build.py"), "--project", str(out_proj),
                          "--runtime", str(ROOT / "runtime"), "--build"],
                         capture_output=True, text=True, env=dict(os.environ, PATH=str(no_tools)))
    assert res.returncode == 1 and "--build needs cmake" in res.stdout and "Traceback" not in res.stderr, \
        res.stdout[-800:] + res.stderr[-800:]

    # --clean-public leaves no run history (it holds local paths) and no AGENTS.md behind.
    public = TEST_ROOT / "out_public"
    res = subprocess.run([sys.executable, str(ROOT / "ps3_autotoolkit.py"), "--input", str(game_dir),
                          "--out", str(public), "--clean-public"], capture_output=True, text=True)
    assert res.returncode == 0, res.stdout[-2000:]
    assert not (public / ".recomp").exists() and not (public / "AGENTS.md").exists(), "local state in a public tree"


def main():
    if TEST_ROOT.exists():
        shutil.rmtree(TEST_ROOT)
    # The project list goes to a test folder, not the user's settings (common/recomp_projects.py).
    os.environ["PSRECOMP_SETTINGS_DIR"] = str(TEST_ROOT / "settings")

    game_dir = TEST_ROOT / "mock_dump" / "PS3_GAME"
    usr_dir = game_dir / "USRDIR"
    usr_dir.mkdir(parents=True, exist_ok=True)

    (game_dir / "PARAM.SFO").write_bytes(build_synthetic_sfo("TEST99999", "PS3 AutoToolkit SelfTest"))
    (usr_dir / "EBOOT.BIN").write_bytes(build_synthetic_ppu_elf())

    out_proj = TEST_ROOT / "out_project"
    cmd = [
        sys.executable, str(ROOT / "ps3_autotoolkit.py"),
        "--input", str(game_dir),
        "--out", str(out_proj),
        "--package-release"
    ]
    res = subprocess.run(cmd)
    assert res.returncode == 0, "Pipeline exited with non-zero status"

    # Verify all generated outputs
    assert (out_proj / "CMakeLists.txt").exists(), "Missing CMakeLists.txt"
    assert (out_proj / "src" / "ps3_input.cpp").exists(), "Missing DualSense/DualShock/XInput/KBM runtime"
    assert (out_proj / "src" / "ps3_audio.cpp").exists(), "Missing 48kHz audio runtime"
    assert (out_proj / "src" / "ps3_render_audit.hpp").exists(), "Missing RSX render audit header"
    assert (out_proj / "src" / "lv2_syscall_stubs.cpp").exists(), "Missing LV2 syscall stubs"
    assert (out_proj / "dist" / "TEST99999_Windows_x64.zip").exists(), "Missing packaged release zip"

    # Packaging takes the executable recomp_manifest.json names, not the probe programs
    # CMake compiles under build/CMakeFiles/.
    exe_name = json.loads((out_proj / "recomp_manifest.json").read_text(encoding="utf-8"))["executable"]
    probe = out_proj / "build" / "CMakeFiles" / "4.0.0" / "CompilerIdCXX" / "CompilerIdCXX.exe"
    probe.parent.mkdir(parents=True, exist_ok=True)
    probe.write_bytes(b"probe")
    (out_proj / "build" / exe_name).write_bytes(b"game")
    res = subprocess.run([sys.executable, str(ROOT / "scripts" / "11_package_release.py"), "--project", str(out_proj)])
    assert res.returncode == 0, "11_package_release.py failed"
    import zipfile
    names = zipfile.ZipFile(out_proj / "dist" / "TEST99999_Windows_x64.zip").namelist()
    assert exe_name in names and not any(n.startswith("CompilerId") for n in names), f"release zip executables: {names}"
    shutil.rmtree(out_proj / "build")

    spu_manifest = json.loads((out_proj / "work" / "spu_manifest.json").read_text(encoding="utf-8"))
    assert len(spu_manifest) == 1, f"Expected 1 carved SPU ELF, found {len(spu_manifest)}"

    # 02_prx_nid_scan.py finds the imports through PT_PROC_PRX_PARAM and writes the
    # list ppu_lifter.py --hle-stubs reads.
    lifter_imports = json.loads((out_proj / "work" / "EBOOT.imports.json").read_text(encoding="utf-8"))
    got = [(e["lib"], e["nid"], e.get("name")) for e in lifter_imports]
    want = [(mod, f"0x{nid:08X}", name) for mod, nid, name in SYNTHETIC_IMPORTS]
    assert got == want, f"EBOOT.imports.json: {got}, want {want}"
    assert all(int(e["stub"], 16) >= IMPORTS_VA for e in lifter_imports), "import without its stub address"

    syscalls = json.loads((out_proj / "work" / "lv2_syscalls.json").read_text(encoding="utf-8"))
    assert any(s["id"] == 41 and s["name"] == "_sys_ppu_thread_exit" for s in syscalls), \
        f"Expected _sys_ppu_thread_exit (41) in LV2 scan: {syscalls}"

    shaders = json.loads((out_proj / "work" / "rsx_shaders.json").read_text(encoding="utf-8"))
    assert len(shaders) == 1, f"Expected 1 carved RSX shader, found {len(shaders)}"

    # Offline by default: no re-psn launchers.
    assert not (out_proj / "run_online.bat").exists(), "run_online.bat written without --online psnr"

    # --online psnr: re-psn settings in config.toml, launchers that set the runtime's environment,
    # and both launchers in the release zip.
    online_proj = TEST_ROOT / "out_online"
    res = subprocess.run([
        sys.executable, str(ROOT / "ps3_autotoolkit.py"),
        "--input", str(game_dir), "--out", str(online_proj), "--package-release",
        "--online", "psnr", "--psnr-server", "psnr.example.org:36100", "--online-id", "Self_Test",
    ])
    assert res.returncode == 0, "Pipeline with --online psnr exited with non-zero status"
    cfg = (online_proj / "config.toml").read_text(encoding="utf-8")
    assert cfg.count("[network]") == 1 and 'server = "psnr.example.org:36100"' in cfg, "config.toml lacks [network]"
    np_report = json.loads((online_proj / "work" / "np_online.json").read_text(encoding="utf-8"))
    assert np_report["np_imports"] == ["sceNpInit"], f"np_online.json imports: {np_report['np_imports']}"
    bat = (online_proj / "run_online.bat").read_text(encoding="utf-8")
    assert "set PS3_NET_ONLINE=1" in bat and "set PSNR_SERVER=psnr.example.org:36100" in bat, "run_online.bat lacks the environment"
    assert "set PS3_NP_ONLINE_ID=Self_Test" in bat
    sh = (online_proj / "run_online.sh").read_text(encoding="utf-8")
    assert "export PS3_NET_ONLINE=1" in sh and "PSNR_SERVER:-psnr.example.org:36100" in sh, "run_online.sh lacks the environment"
    import zipfile
    names = zipfile.ZipFile(online_proj / "dist" / "TEST99999_Windows_x64.zip").namelist()
    assert "run_online.bat" in names and "run_online.sh" not in names, f"Windows zip should hold run_online.bat only: {names}"
    if os.name != "nt":
        assert os.access(online_proj / "run_online.sh", os.X_OK), "run_online.sh is not executable"

    # Running the step again replaces [network] and keeps the sections around it,
    # including a header written with a trailing space or comment.
    cfg_path = online_proj / "config.toml"
    cfg_path.write_text(cfg_path.read_text(encoding="utf-8") + "\n[graphics]\nwidth = 1920\n\n[network] # old\nserver = \"x\"\n\n[audio]\nvolume = 5\n", encoding="utf-8")
    again = subprocess.run([
        sys.executable, str(ROOT / "scripts" / "13_np_online.py"),
        "--project", str(online_proj), "--server", "psnr.example.org", "--online-id", "Self_Test",
    ])
    assert again.returncode == 0, "13_np_online.py failed on a second run"
    cfg = cfg_path.read_text(encoding="utf-8")
    assert cfg.count("[network]") == 1 and 'server = "psnr.example.org"' in cfg, f"[network] not replaced:\n{cfg}"
    assert "[graphics]\nwidth = 1920" in cfg and "[audio]\nvolume = 5" in cfg, f"a section after [network] was lost:\n{cfg}"

    # A server that is not a host[:port] is refused before anything is written.
    bad = subprocess.run([
        sys.executable, str(ROOT / "scripts" / "13_np_online.py"),
        "--project", str(online_proj), "--server", "evil & del *",
    ])
    assert bad.returncode != 0, "13_np_online.py accepted a server with shell characters"

    # The same folder run again without --online: config.toml loses [network], and the earlier
    # run's run_online.bat stays in the folder but must not go into the new zip.
    offline_again = subprocess.run([
        sys.executable, str(ROOT / "ps3_autotoolkit.py"),
        "--input", str(game_dir), "--out", str(online_proj), "--package-release",
    ])
    assert offline_again.returncode == 0, "Pipeline without --online failed on a reused folder"
    assert "[network]" not in (online_proj / "config.toml").read_text(encoding="utf-8")
    names = zipfile.ZipFile(online_proj / "dist" / "TEST99999_Windows_x64.zip").namelist()
    assert "run_online.bat" not in names, f"stale run_online.bat packaged after a run without --online: {names}"

    check_run_records(out_proj, game_dir)

    # A decrypted ELF given directly, under any name, becomes work/elf/EBOOT.elf for the later steps.
    named_elf = TEST_ROOT / "my_game.elf"
    named_elf.write_bytes(build_synthetic_ppu_elf())
    elf_proj = TEST_ROOT / "out_elf"
    res = subprocess.run([
        sys.executable, str(ROOT / "scripts" / "01_ingest_decrypt.py"), "--input", str(named_elf), "--out", str(elf_proj),
    ])
    assert res.returncode == 0, "01_ingest_decrypt.py failed on a direct .elf"
    assert (elf_proj / "work" / "elf" / "EBOOT.elf").exists(), \
        f"direct .elf not staged as EBOOT.elf: {sorted(p.name for p in (elf_proj / 'work' / 'elf').iterdir())}"

    shutil.rmtree(TEST_ROOT)
    print("\n[PASS] PS3 Auto-Toolkit End-to-End Self-Test PASSED (SFO, PPU OPD, LV2 Syscalls, SPU Carver, RSX Shaders, Input/Audio/Audit Scaffolding & Release Zip).")

if __name__ == "__main__":
    main()