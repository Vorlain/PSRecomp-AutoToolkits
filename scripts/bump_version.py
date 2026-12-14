#!/usr/bin/env python3
"""Turn CHANGELOG.md's Unreleased section into a release and update VERSION.

  python scripts/bump_version.py 1.2.0              # today's date (UTC)
  python scripts/bump_version.py 1.2.0 --date 2026-12-20
  python scripts/bump_version.py 1.2.0 --dry-run    # show the new section, write nothing
  python scripts/bump_version.py --notes 1.2.0      # print a version's section (for the release text)

It only edits CHANGELOG.md and VERSION; tagging and publishing stay manual (see RELEASING.md).
"""
import argparse
import datetime
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CHANGELOG = ROOT / "CHANGELOG.md"
VERSION_FILE = ROOT / "VERSION"
SEMVER = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$")
UNRELEASED = "## [Unreleased]"
LINK_RE = re.compile(r"^\[Unreleased\]: (?P<base>\S+)/compare/v(?P<old>\S+)\.\.\.HEAD$", re.M)
LINK_DEF = re.compile(r"^\[[^\]]+\]: \S+$")  # a link definition at the bottom of the file


def parse(version: str) -> tuple[int, int, int]:
    m = SEMVER.match(version)
    if not m:
        raise SystemExit(f"[ERROR] not a version like 1.2.0: {version!r}")
    return tuple(int(x) for x in m.groups())


def section(text: str, heading_start: str) -> str:
    """The body of the first section whose heading starts with heading_start, up to the next '## ' heading."""
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if line.startswith(heading_start):
            body = []
            for nxt in lines[i + 1:]:
                if nxt.startswith("## ") or LINK_DEF.match(nxt):
                    break
                body.append(nxt)
            return "\n".join(body).strip("\n")
    raise SystemExit(f"[ERROR] CHANGELOG.md has no section starting {heading_start!r}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("version", nargs="?", help="the new version, X.Y.Z")
    parser.add_argument("--date", help="release date, YYYY-MM-DD (default: today, UTC)")
    parser.add_argument("--dry-run", action="store_true", help="print the result, write nothing")
    parser.add_argument("--notes", metavar="VERSION", help="print that version's section and exit")
    args = parser.parse_args()

    text = CHANGELOG.read_text(encoding="utf-8")
    if args.notes:
        parse(args.notes)
        print(section(text, f"## [{args.notes}]"))
        return
    if not args.version:
        parser.error("give the new version, or --notes VERSION")

    new = args.version
    current = VERSION_FILE.read_text(encoding="utf-8").strip()
    if parse(new) <= parse(current):
        raise SystemExit(f"[ERROR] {new} is not newer than VERSION ({current})")
    if f"## [{new}]" in text:
        raise SystemExit(f"[ERROR] CHANGELOG.md already has a {new} section")
    date = args.date or datetime.datetime.now(datetime.timezone.utc).date().isoformat()
    try:
        datetime.date.fromisoformat(date)
    except ValueError:
        raise SystemExit(f"[ERROR] not a date like 2026-12-20: {date!r}")

    if text.count(UNRELEASED + "\n") != 1:
        raise SystemExit(f"[ERROR] CHANGELOG.md needs exactly one '{UNRELEASED}' line")
    notes = section(text, UNRELEASED)
    if not re.search(r"^\s*[-*] ", notes, re.M):
        raise SystemExit("[ERROR] the Unreleased section has no entries")

    link = LINK_RE.search(text)
    if not link:
        raise SystemExit("[ERROR] CHANGELOG.md has no '[Unreleased]: <repo>/compare/vX.Y.Z...HEAD' link")
    if link["old"] != current:
        raise SystemExit(f"[ERROR] the Unreleased link compares from v{link['old']}, VERSION says {current}")
    base = link["base"]

    # The links first: link.start() and link.end() are offsets into the text as read.
    text = (text[:link.start()]
            + f"[Unreleased]: {base}/compare/v{new}...HEAD\n[{new}]: {base}/compare/v{current}...v{new}"
            + text[link.end():])
    text = text.replace(UNRELEASED + "\n", f"{UNRELEASED}\n\n## [{new}] - {date}\n", 1)

    if args.dry_run:
        print(f"VERSION: {current} -> {new}\n")
        print(f"## [{new}] - {date}\n{notes}")
        return
    CHANGELOG.write_text(text, encoding="utf-8")
    VERSION_FILE.write_text(new + "\n", encoding="utf-8")
    print(f"[OK] {current} -> {new} ({date}): CHANGELOG.md and VERSION updated. Next: see RELEASING.md.")


if __name__ == "__main__":
    sys.exit(main())
