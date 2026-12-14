import glob, os, re, subprocess, sys, time

proj_dir   = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.getcwd()
tools_dir  = os.path.dirname(os.path.abspath(__file__))
recomp_py  = os.path.join(tools_dir, "ps2_elf_recomp.py")
tracer_py  = os.path.join(tools_dir, "auto_recomp_tracer.py")
err_path   = os.path.join(proj_dir, "boot_err.txt")
out_log    = os.path.join(proj_dir, "boot_out.txt")
fault_log  = os.path.join(proj_dir, "fault_log.txt")

def log(msg):
    ts = time.strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{ts}] [AutoEngine] {msg}"
    print(line, flush=True)
    with open(fault_log, "a", encoding="utf-8") as f:
        f.write(line + "\n")

def find_elf_and_exe():
    elfs = [f for f in glob.glob(os.path.join(proj_dir, "GameData", "*")) if os.path.isfile(f) and not f.endswith((".bin", ".iso", ".txt", ".ini"))]
    exes = glob.glob(os.path.join(proj_dir, "build", "Release", "*.exe"))
    return (elfs[0] if elfs else None), (exes[0] if exes else None)

def ensure_extra_starts(addrs):
    if not addrs: return False
    extra_file = os.path.join(proj_dir, "extra_starts.txt")
    existing = set()
    if os.path.exists(extra_file):
        existing = {int(x.strip(), 16) for x in open(extra_file) if x.strip()}
    new_addrs = [a for a in addrs if a not in existing and (a & 3) == 0 and a >= 0x00100100]
    if not new_addrs: return False
    with open(extra_file, "w") as f:
        for a in sorted(existing | set(new_addrs)):
            f.write(f"0x{a:08X}\n")
    log(f"Auto-added {len(new_addrs)} missing function entries -> extra_starts.txt")
    return True

def rebuild(elf_path):
    log("Translating PS2 ELF -> C & building Release binary...")
    subprocess.run([sys.executable, recomp_py, elf_path, proj_dir], check=True)
    subprocess.run(["cmake", "--build", os.path.join(proj_dir, "build"), "--config", "Release", "--parallel"], check=True)

def boot_test(exe_path, timeout=4):
    log(f"Running {timeout}s watchdog boot test...")
    with open(out_log, "w") as fo, open(err_path, "w") as fe:
        p = subprocess.Popen([exe_path], cwd=proj_dir, stdout=fo, stderr=fe)
        try: p.wait(timeout=timeout)
        except subprocess.TimeoutExpired: p.kill(); p.wait()
    return open(out_log, "r", errors="ignore").read(), open(err_path, "r", errors="ignore").read()

if __name__ == "__main__":
    elf_path, exe_path = find_elf_and_exe()
    if not elf_path:
        print(f"Place your dumped PS2 ELF executable inside {os.path.join(proj_dir, 'GameData')} first.")
        sys.exit(1)
    if not exe_path or not os.path.exists(os.path.join(proj_dir, "port", "gen")):
        rebuild(elf_path)
        _, exe_path = find_elf_and_exe()

    for attempt in range(1, 5):
        out_txt, err_txt = boot_test(exe_path, 4)
        combined = out_txt + "\n" + err_txt
        m_prims = re.findall(r"gif=(\d+)\s+prims=(\d+)", err_txt)
        if m_prims and int(m_prims[-1][0]) > 0:
            log(f"RENDERING ACTIVE! gif={m_prims[-1][0]} prims={m_prims[-1][1]}")
            break
        unmapped = [int(x, 16) for x in re.findall(r"unmapped call 0x([0-9A-Fa-f]{8})", combined)]
        if unmapped and ensure_extra_starts(unmapped):
            log(f"Pass {attempt}: Auto-healed {len(unmapped)} unmapped vtable/callback calls")
            rebuild(elf_path)
            continue
        log(f"Pass {attempt}: Checkpoint reached -> generating auto_inspect.txt")
        break

    subprocess.run([sys.executable, tracer_py, proj_dir], check=False)
