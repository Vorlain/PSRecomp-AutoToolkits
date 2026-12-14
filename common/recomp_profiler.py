#!/usr/bin/env python3
import argparse
import json
from collections import Counter
from pathlib import Path

def main():
    parser = argparse.ArgumentParser(description="Universal PS1-PS5 Trace-Feedback & HTML Coverage Reporter")
    parser.add_argument("--project", "-p", required=True, help="Generated recompilation project directory")
    args = parser.parse_args()

    proj = Path(args.project).resolve()
    trace_file = proj / "trace_misses.jsonl"
    if not trace_file.exists():
        print(f"[INFO] No trace_misses.jsonl found in {proj}; run the compiled executable first to record runtime misses.")
        return

    events = []
    for line in trace_file.read_text(encoding="utf-8").splitlines():
        if line.strip():
            events.append(json.loads(line))

    counts = Counter(e["kind"] for e in events)
    new_indirect_pcs = sorted({int(e["pc"], 16) for e in events if e["kind"] == "indirect_jump"})

    # Feed discovered indirect jump targets back into work/*functions*.json if present
    fed_back = 0
    for fn_json in (proj / "work").glob("*functions*.json"):
        funcs = json.loads(fn_json.read_text(encoding="utf-8"))
        known = {f["start"] for f in funcs}
        for pc in new_indirect_pcs:
            if pc not in known:
                funcs.append({"name": f"sub_traced_{pc:08X}", "start": pc, "end": pc + 4, "insn_count": 1})
                fed_back += 1
        funcs.sort(key=lambda f: f["start"])
        fn_json.write_text(json.dumps(funcs, indent=2), encoding="utf-8")

    rows = "\n".join(
        f"<tr><td>{e['console']}</td><td>{e['kind']}</td><td><code>{e['pc']}</code></td><td><code>{e['detail']}</code></td></tr>"
        for e in events[:500]
    )
    html = f"""<!doctype html>
<html><head><meta charset="utf-8"><title>PSRecomp Trace Report</title>
<style>body{{font-family:system-ui,sans-serif;background:#0f172a;color:#e2e8f0;padding:24px}}
table{{border-collapse:collapse;width:100%}}th,td{{border:1px solid #334155;padding:8px;text-align:left}}
th{{background:#1e293b}}</style></head>
<body><h1>PSRecomp Trace &amp; Coverage Report</h1>
<p>Total Unique Misses: <b>{len(events)}</b> | Breakdown: {dict(counts)} | Indirect Targets Fed Back: <b>{fed_back}</b></p>
<table><tr><th>Console</th><th>Type</th><th>PC</th><th>Opcode / Syscall</th></tr>{rows}</table>
</body></html>"""

    report_path = proj / "coverage_report.html"
    report_path.write_text(html, encoding="utf-8")
    print(f"[OK] Processed {len(events)} trace misses -> Fed back {fed_back} new jump targets & wrote {report_path.name}.")

if __name__ == "__main__":
    main()
