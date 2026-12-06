# Configuration, build, dependency, packaging review

## Confirmed defect and repair

- **P2: export can follow an ignored tracked directory symlink outside the repository.** Original `scripts/export-independent-repository.py:98-101` and `:163-165` checked only the final file. Reproduction: force-track `ignored-assets/data.txt`, ignore `ignored-assets`, replace its directory with a symlink to a sibling directory containing another `data.txt`; inventory accepts and export copies the sibling file. Ignoring the parent keeps Git's untracked-file scan from independently finding the symlink.
- Minimal repair: `reject_symbolic_links()` checks every source path component, in both inventory and the copy loop. Existing exclusion policy remains unchanged.
- Tests added in `tests/test_repository_export.py` cover the initial parent symlink and a directory replaced after inventory. Both fail with the original checks restored in memory: inventory fails to reject; full exporter incorrectly returns success. All four exporter tests pass with the repair.
- Checks: `python3 tests/test_repository_export.py` (4 passed), Python bytecode compilation, and scoped `git diff --check` passed.
- Limit: these checks reject symlinks observed at validation time; this does not establish race-free filesystem confinement against concurrent malicious path changes between validation and read.

## Other configuration conclusions

No additional confirmed build/dependency/packaging defects found. Windows/MFC builds and packaging were not executed on this Linux host. Existing removed build resources and subprojects are user migration work and were not restored or classified as bugs. Prior Windows artifact evidence in docs was read as context, not revalidated or claimed as new validation.

Current project/filter registration parity was independently checked with XML parsing: ClCompile 160, ClInclude 179, ResourceCompile 1, None 157, Image 66, Midl 1; each category has equal sets and no duplicate project entries. `src/RulerRichEditCtrl/resource.h` is absent, but no current build failure was established from that header entry alone, so it is not reported as a defect.

## Inspected surfaces

- `.github/workflows/ci.yml`, `network_wire_compat.yml`, `clip_aggregators.yml`
- `scripts/build-windows.ps1`, `package-windows.ps1`, `export-independent-repository.py`, `run-tests.py`
- `tests/test_repository_export.py`
- `CP_Main.vcxproj`, `CP_Main.vcxproj.filters`, `CP_Main_10.sln`, `vcpkg.json`, `.gitignore`, `.gitattributes`
- `docs/repository-migration.md`, `docs/ci-validation/compiler-concurrency-completion.md`
- Read-only historical subproject configurations for DittoUtil, EncryptDecrypt, focus, ICU_Loader, FocusHighlight; checked source references for FocusHighlight before declining to report its omission from ZIP as a defect.

Changed files: `scripts/export-independent-repository.py`, `tests/test_repository_export.py`. No new dependencies.
