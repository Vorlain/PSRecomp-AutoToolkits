# Releasing

Versions follow [Semantic Versioning](https://semver.org/): `MAJOR.MINOR.PATCH`. Raise MINOR for new features, PATCH for fixes only, and MAJOR when a change breaks how people run the toolkits (a renamed command, option or folder that scripts depend on). The current version is in `VERSION`; `python recomp_studio.py --version` prints it.

`CHANGELOG.md` is generated from git history by `scripts/changelog.py` and checked in CI: don't edit it by hand. Each entry is a merged pull request's title or a commit subject on `main`, so write them in conventional-commit form:

| Title starts with | Section |
| :--- | :--- |
| `feat:` / `feat(ps3):` | Added |
| `fix:` / `fix(gui):` | Fixed |
| `docs:`, `ci:`, `build:`, `refactor:`, `perf:`, `test:`, `chore:` | Changed |
| `revert:` | Removed |
| `feat!:` or a `BREAKING CHANGE:` line in the body | Breaking changes |

Other titles are sorted by their first word (`Add`, `Fix`, `Remove`, ...), or under Changed. To see what the next release will contain: `python scripts/changelog.py --unreleased`.

## Making a release

1. Choose the version, then run:

   ```sh
   python scripts/bump_version.py 1.3.0 --dry-run   # check the section it will release
   python scripts/bump_version.py 1.3.0
   ```

   It writes `1.3.0` to `VERSION` and regenerates `CHANGELOG.md` with the changes since the last tag as the `1.3.0` section. It refuses a version that isn't newer than `VERSION` and the tags, and a release with no changes.
2. Commit the two files as `chore(release): 1.3.0` (left out of the changelog) and merge that to `main`. Wait for CI to pass on `main`.
3. Tag the merged commit and push the tag:

   ```sh
   git tag -a v1.3.0 -m "PSRecomp-AutoToolkits v1.3.0"
   git push origin v1.3.0
   ```
4. Publish a GitHub release from the tag, with that version's section as its text:

   ```sh
   python scripts/bump_version.py --notes 1.3.0 > notes.md
   gh release create v1.3.0 --title "PSRecomp-AutoToolkits v1.3.0" --notes-file notes.md
   ```

   Attach any packaged zips to the release. Release notes live only in `CHANGELOG.md` and the GitHub release.

If a tag is pushed without step 1, CI fails until `VERSION` matches it: run `python scripts/changelog.py` and set `VERSION` to the tag's version.
