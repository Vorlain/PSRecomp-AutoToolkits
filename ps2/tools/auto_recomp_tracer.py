import glob, os, re, sys

proj_dir = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.getcwd()
err_path = os.path.join(proj_dir, "boot_err.txt")
out_log  = os.path.join(proj_dir, "boot_out.txt")
out_path = os.path.join(proj_dir, "auto_inspect.txt")

gen_files = sorted(glob.glob(os.path.join(proj_dir, "**", "*.c"), recursive=True))
gen_files = [f for f in gen_files if ("\\port\\gen\\" in f or "\\gen\\" in f)]

fn_index = {}
for fp in gen_files:
    lines = open(fp, "r", errors="ignore").readlines()
    for i, line in enumerate(lines):
        m = re.match(r"void (?:ps2_fn|fn)_([0-9A-Fa-f]{8})\(void\)", line)
        if m: fn_index[m.group(1).upper()] = (fp, i, lines)

def dump_fn(addr, max_lines=45):
    addr = addr.upper()
    if addr not in fn_index: return f"[Function 0x{addr} NOT REGISTERED]\n\n"
    fp, start, lines = fn_index[addr]
    out = [f"=== FUNCTION 0x{addr} ({os.path.basename(fp)}:{start+1}) ==="]
    for ln in lines[start : start + max_lines]:
        out.append(ln.rstrip())
        if ln.strip() == "}": break
    return "\n".join(out) + "\n\n"

combined = ""
for p in (out_log, err_path):
    if os.path.exists(p): combined += open(p, "r", errors="ignore").read() + "\n"

seen, recent = set(), []
for a in reversed(re.findall(r"0x([0-9A-Fa-f]{8})", combined)):
    au = a.upper()
    if au in fn_index and au not in seen and au != "00000000":
        seen.add(au); recent.append(au)
    if len(recent) >= 8: break

with open(out_path, "w") as out:
    out.write(f"=== PS2 AUTO-TRACER REPORT ({proj_dir}) ===\n\n")
    for label, p in (("boot_out.txt", out_log), ("boot_err.txt", err_path)):
        if os.path.exists(p):
            lns = open(p, "r", errors="ignore").readlines()[-25:]
            if lns: out.write(f"--- {label} (Last 25 Lines) ---\n"); out.writelines(lns); out.write("\n")
    for addr in reversed(recent): out.write(dump_fn(addr, 45))
print(f"[Auto-Tracer] Wrote call-stack disassembly -> {out_path}")
