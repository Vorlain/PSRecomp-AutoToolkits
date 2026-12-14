#!/usr/bin/env python3
"""Generate CHANGELOG.md from git history. Do not edit CHANGELOG.md by hand: CI checks it.

  python scripts/changelog.py              # rewrite CHANGELOG.md from the tags
  python scripts/changelog.py --check      # exit 1 if CHANGELOG.md differs from what git gives
  python scripts/changelog.py --unreleased # print the changes since the last tag
  python scripts/changelog.py --notes 1.1.5  # print one version's section (for a GitHub release)

Each version is the first-parent history of main between two `vX.Y.Z` tags. A merged pull request
counts once, under its title; a commit made straight on main counts under its subject. Titles in
conventional-commit form are grouped by type:

  feat -> Added    fix -> Fixed    revert -> Removed
  docs, ci, build, refactor, perf, style, test, chore -> Changed

`type!:` or a `BREAKING CHANGE:` line marks a breaking change. Other titles go by their first word
(Add/Fix/Remove/...), and to Changed when that says nothing. Release commits made by
scripts/bump_version.py (`chore(release): X.Y.Z`) are left out.
"""
import argparse
import datetime
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CHANGELOG = ROOT / "CHANGELOG.md"
VERSION_FILE = ROOT / "VERSION"
REPO_URL = "https://github.com/Vorlain/PSRecomp-AutoToolkits"
TAG_RE = re.compile(r"^v(\d+)\.(\d+)\.(\d+)$")
CONVENTIONAL = re.compile(r"^(?P<type>[A-Za-z]+)(?:\((?P<scope>[^)]+)\))?(?P<bang>!)?:\s*(?P<desc>.+)$")
SCOPED = re.compile(r"^(?P<scope>[A-Za-z0-9 ._/-]{1,24}):\s+(?P<desc>.+)$")  # "ps3: ...", "README: ..."
MERGE_PR = re.compile(r"^Merge pull request #(?P<num>\d+) from \S+")
SQUASH_PR = re.compile(r"\s*\(#(?P<num>\d+)\)$")
RELEASE_COMMIT = re.compile(r"^chore\(release\): \d+\.\d+\.\d+$")
SECTIONS = ["Added", "Changed", "Removed", "Fixed", "Breaking changes"]
TYPE_SECTION = {"feat": "Added", "fix": "Fixed", "revert": "Removed"}
OTHER_TYPES = {"docs", "ci", "build", "refactor", "perf", "style", "test", "tests", "chore"}
VERB_SECTION = {
    "add": "Added", "adds": "Added", "added": "Added", "introduce": "Added", "integrate": "Added",
    "fix": "Fixed", "fixes": "Fixed", "fixed": "Fixed", "correct": "Fixed",
    "remove": "Removed", "removes": "Removed", "removed": "Removed", "drop": "Removed", "delete": "Removed",
}
HEADER = """# Changelog

All notable changes to PSRecomp-AutoToolkits, by release. Versions follow
[Semantic Versioning](https://semver.org/); the layout follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

This file is generated from git history by `scripts/changelog.py`: do not edit it by hand. Pull request titles and
commit subjects are the entries, so write them in conventional-commit form (`feat(ps3): ...`, `fix(gui): ...`,
`docs: ...`). To see the changes since the last release: `python scripts/changelog.py --unreleased`.
"""


def git(*args: str) -> str:
    res = subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True, encoding="utf-8")
    if res.returncode != 0:
        raise SystemExit(f"[ERROR] git {' '.join(args)}: {res.stderr.strip()}")
    return res.stdout


def version_tags() -> list[tuple[str, str]]:
    """(tag, date) of every vX.Y.Z tag on HEAD's history, oldest first."""
    tags = []
    for tag in git("tag", "--list", "v*", "--merged", "HEAD").split():
        m = TAG_RE.match(tag)
        if m:
            date = git("log", "-1", "--format=%cs", f"{tag}^{{commit}}").strip()
            tags.append((tuple(int(x) for x in m.groups()), tag, date))
    return [(t, d) for _, t, d in sorted(tags)]


def commits(rev_range: str) -> list[tuple[str, str, str]]:
    """(short sha, subject, body) on the first-parent line of rev_range, oldest first."""
    out = git("log", "--first-parent", "--reverse", "--format=%h%x1f%s%x1f%b%x1e", rev_range)
    items = []
    for rec in out.split("\x1e"):
        rec = rec.strip("\n")
        if rec:
            sha, subject, body = (rec.split("\x1f") + ["", ""])[:3]
            items.append((sha, subject.strip(), body.strip()))
    return items


def classify(sha: str, subject: str, body: str) -> tuple[str, str] | None:
    """(section, entry) for one first-parent commit, or None to leave it out."""
    ref = f"[{sha}]({REPO_URL}/commit/{sha})"
    m = MERGE_PR.match(subject)
    if m:
        title = body.splitlines()[0].strip() if body else subject
        ref = f"[#{m['num']}]({REPO_URL}/pull/{m['num']})"
    elif subject.startswith("Merge "):
        return None  # a merge of a branch into itself, not a change
    else:
        title = subject
        s = SQUASH_PR.search(title)
        if s:
            title = title[:s.start()]
            ref = f"[#{s['num']}]({REPO_URL}/pull/{s['num']})"
    if RELEASE_COMMIT.match(title):
        return None
    # "Release v1.1.2: Add ...", "release(v1.1.5): add ..." -> "Add ...": the version is the section heading
    title = re.sub(r"^(?:release\s*\(v?[\d.]+\)|(?:release\s+)?v\d+\.\d+\.\d+):\s*", "", title, flags=re.I)

    scope, section = "", None
    c = CONVENTIONAL.match(title)
    if c and (c["type"].lower() in TYPE_SECTION or c["type"].lower() in OTHER_TYPES):
        t = c["type"].lower()
        section = TYPE_SECTION.get(t, "Changed")
        scope, title = c["scope"] or "", c["desc"]
        if c["bang"] or "BREAKING CHANGE:" in body:
            section = "Breaking changes"
    else:
        sc = SCOPED.match(title)
        if sc and " " not in sc["scope"].strip():
            scope, title = sc["scope"], sc["desc"]
        if "BREAKING CHANGE:" in body:
            section = "Breaking changes"
    if section is None:
        first = re.split(r"[\s:,]+", title.strip(), maxsplit=1)[0].lower()
        section = VERB_SECTION.get(first, "Changed")
    title = title.strip().rstrip(".")
    title = title[:1].upper() + title[1:]
    return section, (f"**{scope}**: " if scope else "") + f"{title} ({ref})"


def section_text(heading: str, rev_range: str) -> str:
    groups: dict[str, list[str]] = {}
    for sha, subject, body in commits(rev_range):
        got = classify(sha, subject, body)
        if got:
            groups.setdefault(got[0], []).append(got[1])
    lines = [heading, ""]
    if not groups:
        lines += ["No changes.", ""]
    for name in SECTIONS:
        if name in groups:
            lines += [f"### {name}", ""] + [f"- {e}" for e in groups[name]] + [""]
    return "\n".join(lines)


def file_dates() -> dict[str, str]:
    """The date each version's heading has in CHANGELOG.md now: a release keeps the date it was made on,
    which can differ from the day its tag lands on main."""
    try:
        text = CHANGELOG.read_text(encoding="utf-8")
    except OSError:
        return {}
    return dict(re.findall(r"^## \[(\d+\.\d+\.\d+)\] - (\d{4}-\d{2}-\d{2})$", text, re.M))


def generate(next_version: str | None = None, date: str | None = None) -> str:
    """The whole file. With next_version, the changes after the last tag become that version."""
    tags = version_tags()
    dates = file_dates()
    parts, links = [HEADER], []
    versions = []  # (name, date, range, previous tag)
    prev = None
    for tag, tdate in tags:
        versions.append((tag[1:], dates.get(tag[1:], tdate), f"{prev}..{tag}" if prev else tag, prev))
        prev = tag
    if next_version:
        versions.append((next_version, date, f"{prev}..HEAD" if prev else "HEAD", prev))
    for name, vdate, rng, before in reversed(versions):
        parts.append(section_text(f"## [{name}] - {vdate}", rng))
        target = f"v{name}"
        links.append(f"[{name}]: {REPO_URL}/compare/{before}...{target}" if before
                     else f"[{name}]: {REPO_URL}/releases/tag/{target}")
    return "\n".join(parts) + "\n" + "\n".join(links) + "\n"


def version_section(text: str, version: str) -> str:
    lines, out, inside = text.splitlines(), [], False
    for line in lines:
        if line.startswith("## "):
            inside = line.startswith(f"## [{version}]")
            continue
        if inside:
            if re.match(r"^\[[^\]]+\]: ", line):
                break
            out.append(line)
    if not out:
        raise SystemExit(f"[ERROR] no {version} section")
    return "\n".join(out).strip("\n")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--check", action="store_true", help="fail if CHANGELOG.md is not what git gives")
    g.add_argument("--unreleased", action="store_true", help="print the changes since the last tag")
    g.add_argument("--notes", metavar="VERSION", help="print one version's section")
    a = ap.parse_args()

    if a.unreleased:
        tags = version_tags()
        rng = f"{tags[-1][0]}..HEAD" if tags else "HEAD"
        print(section_text("## [Unreleased]", rng))
    elif a.notes:
        print(version_section(generate(), a.notes))
    elif a.check:
        version = VERSION_FILE.read_text(encoding="utf-8").strip()
        tags = version_tags()
        last = tags[-1][0][1:] if tags else "0.0.0"
        key = lambda v: tuple(int(x) for x in v.split("."))
        if key(version) < key(last):
            print(f"[ERROR] VERSION says {version}, but the newest tag is v{last}. "
                  f"Release with scripts/bump_version.py, or set VERSION to {last}.")
            sys.exit(1)
        if key(version) > key(last):  # released in a commit, not tagged yet: the file carries that section
            want = generate(version, file_dates().get(version, ""))
        else:
            want = generate()
        have = CHANGELOG.read_text(encoding="utf-8") if CHANGELOG.exists() else ""
        if have.replace("\r\n", "\n") != want:
            print("[ERROR] CHANGELOG.md is not what scripts/changelog.py generates from git. "
                  "Run `python scripts/changelog.py` (and fetch tags: git fetch --tags).")
            sys.exit(1)
        print("[OK] CHANGELOG.md matches git history.")
    else:
        CHANGELOG.write_text(generate(), encoding="utf-8", newline="\n")
        print(f"[OK] wrote {CHANGELOG.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
