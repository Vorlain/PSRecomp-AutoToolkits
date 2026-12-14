# Releasing

Versions follow [Semantic Versioning](https://semver.org/): `MAJOR.MINOR.PATCH`. Raise MINOR for new features, PATCH for fixes only, and MAJOR when a change breaks how people run the toolkits (a renamed command, option or folder that scripts depend on). The current version is in `VERSION`; `python recomp_studio.py --version` prints it.

## While developing

Every pull request adds a line to the **Unreleased** section of `CHANGELOG.md`, under `Added`, `Changed`, `Fixed` or `Removed`, ending with the pull request number, e.g. `(#21)`.

## Making a release

1. Choose the version, then run:

   ```sh
   python scripts/bump_version.py 1.2.0 --dry-run   # check the section it will release
   python scripts/bump_version.py 1.2.0
   ```

   It moves the Unreleased entries into a `## [1.2.0] - <date>` section, updates the compare links at the bottom of `CHANGELOG.md`, and writes `1.2.0` to `VERSION`. It refuses a version that isn't newer than `VERSION`, and an empty Unreleased section.
2. Commit the two files (`Release 1.2.0`) and merge that to `main`. Wait for CI to pass on `main`.
3. Tag the merged commit and push the tag:

   ```sh
   git tag -a v1.2.0 -m "PSRecomp-AutoToolkits v1.2.0"
   git push origin v1.2.0
   ```
4. Publish a GitHub release from the tag, with that version's section as its text:

   ```sh
   python scripts/bump_version.py --notes 1.2.0 > notes.md
   gh release create v1.2.0 --title "PSRecomp-AutoToolkits v1.2.0" --notes-file notes.md
   ```

   Attach any packaged zips to the release. `CHANGELOG.md` replaces the per-release `RELEASE_NOTES_vX.Y.Z.md` files; the existing ones stay for reference.
