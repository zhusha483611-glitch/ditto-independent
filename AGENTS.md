# Repository Guidelines

## Project Structure

Ditto is a Windows clipboard manager written in C++17 with MFC. The main application code is in `src/`; shared code used by multiple projects belongs in `Shared/`. Standalone C++ tests are in `tests/` and are named `test_<feature>.cpp`. Language and theme definitions live in `Debug/Language/` and `Debug/Themes/`; icons and other UI assets are in `res/`. Add-ins and installer assets are in `Addins/` and `DittoSetup/`. The main Visual Studio solution is `CP_Main_10.sln`, with dependencies declared in `vcpkg.json`.

## Build, Test, and Development

Build from a Visual Studio Developer PowerShell with MSBuild and vcpkg available:

```powershell
msbuild CP_Main_10.sln /p:Configuration=Release /p:Platform=x64
```

This produces `Release64\Ditto.exe`. Standalone tests can be compiled and run individually; for example:

```powershell
cl /nologo /std:c++17 /W4 /EHsc /I src tests\test_theme_colors.cpp /Fe:test_theme_colors.exe
.\test_theme_colors.exe
```

Repeat for each `tests\test_*.cpp`. The XML parity test also needs the vcpkg `x64-windows` tinyxml2 package and the language/theme directories. CI additionally runs `scripts\check-vcxproj-consistency.ps1` and `scripts\check-resource-ids.ps1`.

## Code and Test Conventions

Match nearby C++ formatting and names: PascalCase source/header names and APIs, with `C` prefixes for MFC classes. Keep reusable logic independent of MFC when practical so it can be covered by a standalone test. Tests use `test_<feature>.cpp` and explicit expected values. Visual Studio projects do not glob new files: register each added source or header in `CP_Main.vcxproj` and `CP_Main.vcxproj.filters`.

## Commits and Pull Requests

Recent history uses short Conventional Commit-style subjects, such as `fix(theme): ...`, `feat(xml): ...`, and `build: ...`. Keep each commit focused and describe the behavior change. Pull requests should explain the user-visible effect, link the related issue when available, and report the build and tests run. Include screenshots for UI changes.
