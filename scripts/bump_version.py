#!/usr/bin/env python3
"""Make a release commit: write VERSION and regenerate CHANGELOG.md with the new version.

  python scripts/bump_version.py 1.3.0 --dry-run   # print the new version's section, write nothing
  python scripts/bump_version.py 1.3.0             # today's date (UTC); --date YYYY-MM-DD to choose
  python scripts/bump_version.py --notes 1.2.0     # print a version's section (for the GitHub release)

The entries come from git history (scripts/changelog.py); nothing here edits them by hand. Commit the two files
as `chore(release): 1.3.0`, merge, then tag that commit `v1.3.0` (see RELEASING.md).
"""
import argparse
import datetime
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import changelog  # noqa: E402

SEMVER = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$")


def parse(version: str) -> tuple[int, int, int]:
    m = SEMVER.match(version)
    if not m:
        raise SystemExit(f"[ERROR] not a version like 1.3.0: {version!r}")
    return tuple(int(x) for x in m.groups())


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("version", nargs="?", help="the new version, X.Y.Z")
    ap.add_argument("--date", help="release date, YYYY-MM-DD (default: today, UTC)")
    ap.add_argument("--dry-run", action="store_true", help="print the new section, write nothing")
    ap.add_argument("--notes", metavar="VERSION", help="print that version's section and exit")
    a = ap.parse_args()

    if a.notes:
        parse(a.notes)
        print(changelog.version_section(changelog.CHANGELOG.read_text(encoding="utf-8"), a.notes))
        return
    if not a.version:
        ap.error("give the new version, or --notes VERSION")

    new = a.version
    current = changelog.VERSION_FILE.read_text(encoding="utf-8").strip()
    tags = changelog.version_tags()
    newest = max([parse(current)] + [parse(t[1:]) for t, _ in tags])
    if parse(new) <= newest:
        raise SystemExit(f"[ERROR] {new} is not newer than {'.'.join(map(str, newest))} (VERSION and tags)")
    date = a.date or datetime.datetime.now(datetime.timezone.utc).date().isoformat()
    try:
        datetime.date.fromisoformat(date)
    except ValueError:
        raise SystemExit(f"[ERROR] not a date like 2026-12-20: {date!r}")

    text = changelog.generate(new, date)
    section = changelog.version_section(text, new)
    if "No changes." in section.splitlines()[:1]:
        raise SystemExit("[ERROR] nothing changed since the last tag")
    if a.dry_run:
        print(f"VERSION: {current} -> {new}\n\n## [{new}] - {date}\n\n{section}")
        return
    changelog.CHANGELOG.write_text(text, encoding="utf-8", newline="\n")
    changelog.VERSION_FILE.write_text(new + "\n", encoding="utf-8")
    print(f"[OK] {current} -> {new} ({date}): CHANGELOG.md and VERSION written. "
          f"Commit them as 'chore(release): {new}', merge, then tag v{new} (RELEASING.md).")


if __name__ == "__main__":
    main()
