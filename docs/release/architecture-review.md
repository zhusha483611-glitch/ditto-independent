# Architecture review

Architectural Status: **CLEAR**. No unresolved Critical, High, Medium or Low findings.

Reviewer: `/root/release_arch_review`; date: 2026-12-05.
Repository: `/tmp/ditto-release-work`.
Base: `c156e1efb3be455d18a580daee1638d74c0c2bc8`.
Reviewed head: `2caf3f8e5cd13aa37644360ba3b5c41659ac551b` (clean committed source).
Scope: all 21 changed files and relevant application/version/readiness/add-in callers.
Requirements: `docs/release/README.md` and `docs/release/windows-version-release-design.md`.
Configured custom review gates: none (coordinator verified CLI result).

## Evidence and findings

- One maintained application-version source: `scripts/release_version.py:15` validates version/channel/tag/source/run identity; `CP_Main.vcxproj:178` and `:1240` generate configuration/platform-specific version resources for direct MSBuild. `CP_Main.rc:1317` consumes numeric and string macros. Existing About/version callers still read executable resources.
- Final delivered bytes are checked: `scripts/package-windows.ps1:76` stages required runtimes, x64/Release/toolchain metadata and ZIP hash; `scripts/verify_windows_package.py:172` validates exactly three attachments, hashes, metadata, assets, PE architecture/version and import closure.
- Dependency policy now matches plain `LoadLibrary` in `src/DittoAddin.cpp:26`: non-system imports must exist at executable root (`scripts/verify_windows_package.py:156`), including transitive and delay imports; debug runtimes fail. The reviewer-raised importer-local acceptance issue was repaired and negative coverage added at `tests/test_windows_package.py:169`.
- The second reviewer observation, missing explicit architecture/configuration, was repaired: packaging records both; verification and negative tests reject ARM64 and Debug values.
- `scripts/test-windows-package.ps1:53` observes the original PID, responsive Ditto window, initialized SQLite database, 30 seconds of stability and normal exit.
- `scripts/prepare_release.py:32`, `scripts/verify_release_acceptance.py:13` and `.github/workflows/release.yml:32` bind publication to successful original tag CI, monotonic version, exact source/run/attempt/hash, both supported Windows systems and explicit passing operator checks. Publication uses original bytes, without rebuilding.
- `.github/workflows/ci.yml:129` validates and smoke-tests before uploading, then downloads and checks the artifact. Aggregate gating includes both Windows configurations, Linux and consumer verification.

## Strongest counterargument and trade-offs

Operator attestations can contain false claims. Static import inspection cannot prove dynamic loading or clipboard interaction, and hosted Windows runners may have components absent on clean machines. Successful CI cannot establish clean-machine acceptance. The implementation documents this trust boundary and keeps operator evidence as an independent publication prerequisite (`docs/release/README.md:40`). Dedicated clean interactive VMs would improve repeatability at the cost of infrastructure and UI automation maintenance; direct publication from hosted CI would violate the acceptance requirement. Retain the current gate.

Official loader contract supporting the repaired finding: https://learn.microsoft.com/en-us/windows/win32/dlls/dynamic-link-library-search-order

## Validation and source-bound receipt

Independently executed on final source: release-version 9, Windows-package 13, acceptance 5 and prepare-release 3 tests: **30 passed**. Baseline-package PE inspection and other static checks were coordinator evidence, not independently reproduced by this lane.

Lane complete; architecture CLEAR. Final-head Windows CI and clean Windows 10/11 operator acceptance were pending at review time. No external publication was performed. This report does not independently claim runtime acceptance or overall merge readiness.

Binary diff SHA256: `ade5412b49468467f133bf7b073a4500ff685bfaa434430da333c9f9723ebaf6`.
Changed-file manifest SHA256: `151172af2b1b2199b4a55006ee7567c9acbe6e4e8a815d88a38730ca8b091458`.

```text
9da47ec50f275352b1e2ea7096c7a673bf0e434329b382c2057ce0baa71654c3  .github/workflows/ci.yml
89a87bfc148aee66c8990dac5b8c51f6d3d451ce64dda3e10b6b83a54dbf77d9  .github/workflows/release.yml
4f67fba4cb44e4467e6e9b85cfc175b654120461474b0d4ba2a89d5797d72d41  CP_Main.rc
e3ab28a57289551fb0317d8249aa5b598dceff7258e0d5d9b2a281b20a78a323  CP_Main.vcxproj
9aa6863e40476c35d98b4e47be23db3d7b6ed5d06939de109f715dde7ab178e4  CP_Main.vcxproj.filters
da99bb4cc1afe7a875bf0b9d929d8f23a60173b84e31bc9aa6c4f5be8f191a32  docs/release/README.md
617f052e4aacd3c4456f05460ede1312f0a6850e9f4a3d0d8c4282beec1ab139  docs/release/acceptance.example.json
5083d8b5219a0b5f87dda7917ddab7662e4be91cba8d9d70135a4248deae0f5a  docs/release/plan-review.md
91ee750cc90e57c577f386694116cba738f75a1efd84debb6a5bb3f3553a9c1d  docs/release/windows-version-release-design.md
a9eb0a56570f4b38462f57315e772c920ba4dd09022f8dee872bbe333b1fcde1  docs/repository-migration.md
ffc13013cc4281149ce32f0a03b7a9f1b20a87c09a0ec9695194ea15e3b980f8  scripts/package-windows.ps1
6b440e26aa57538ffe29262a8c2e34da9a72d1f15f8ca2af806183eb5d1f6079  scripts/prepare_release.py
df6dd71827d524ad61b3efbdc856e2ea50bf1d57ca7f42bac3b19651ce46ba80  scripts/release_version.py
2e929668b312a49dc7d55861f20f7e92628f7afadb0a377a0f3b90ab653862f3  scripts/test-windows-package.ps1
4e9aabb8c8bbb472f33ae945e93237f27837bcfe458d84b647b9520a6dbc62b7  scripts/verify_release_acceptance.py
c7cd2493b19c5efe0e92e9670cd0abb94b46a32c549c92a06cd124860f016031  scripts/verify_windows_package.py
5ae5d454dc80d337b37a80d45cca62d8330d37fe8c39c34fc14cdb783bce1b69  tests/test_prepare_release.py
5f16daef18450f25c10c708f8540e934ab2535dba71ca7588f8ab0d6bb825145  tests/test_release_acceptance.py
56e0b4b7b397e24f3e0a3698adf85195dc535848505c178611b0a5377899a450  tests/test_release_version.py
dc63dc52c21898e69645e39830df195f9e57feb110a64bf7b03545ac005b31cc  tests/test_windows_package.py
8e053563ceda0fab0a3fb041c29c0073ee05261c6f176581d62969b326cb18f7  version.json
```
