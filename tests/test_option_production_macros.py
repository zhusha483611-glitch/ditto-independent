#!/usr/bin/env python3
"""Compile the accessor list using the macro blocks from the production files.

This intentionally avoids including the MFC-heavy Options.h/Options.cpp. It
does, however, extract those files' real macro definitions rather than copying
them into a test probe, then compiles and exercises the shared .inl list.
"""

from pathlib import Path
import os
import re
import shutil
import subprocess
import tempfile


ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
ACCESSOR_NAMES = (
    "OPTION_LONG_GET",
    "OPTION_LONG_SET_VOID",
    "OPTION_LONG_SET_BOOL",
    "OPTION_LONG_GET_SET_VOID",
    "OPTION_LONG_GET_SET_BOOL",
)


def extract_macro_block(path: Path) -> str:
    source = path.read_text(encoding="utf-8")
    start = source.find("#define OPTION_LONG_GET(")
    if start < 0:
        raise AssertionError(f"missing accessor macro block in {path}")

    include = '#include "OptionsProfileLongAccessors.inl"'
    include_at = source.find(include, start)
    if include_at < 0:
        raise AssertionError(f"macro block in {path} does not include shared accessor list")

    block = source[start : include_at + len(include)]
    for name in ACCESSOR_NAMES:
        count = len(re.findall(rf"^#define\s+{name}\(", block, flags=re.MULTILINE))
        if count != 1:
            raise AssertionError(f"expected one {name} definition in {path}; found {count}")
    return block


def parse_accessor_rows() -> list[tuple[str, list[str]]]:
    rows = []
    for line_number, line in enumerate(
        (SRC / "OptionsProfileLongAccessors.inl").read_text(encoding="utf-8").splitlines(), 1
    ):
        stripped = line.strip()
        if not stripped or stripped.startswith("//"):
            continue
        match = re.fullmatch(r"(OPTION_LONG_[A-Z_]+)\((.*)\)", stripped)
        if not match:
            raise AssertionError(f"unsupported accessor row at line {line_number}: {line}")
        # The checked-in rows contain only identifiers and quoted strings, so
        # commas are unambiguous separators for this small macro grammar.
        args = [part.strip() for part in match.group(2).split(",")]
        rows.append((match.group(1), args))
    if not rows:
        raise AssertionError("the shared accessor list is empty")
    return rows


def build_harness(rows: list[tuple[str, list[str]]]) -> str:
    header_macros = extract_macro_block(SRC / "Options.h")
    implementation_macros = extract_macro_block(SRC / "Options.cpp")
    if '#include "OptionsProfileLongAccessors.inl"' not in header_macros:
        raise AssertionError("Options.h accessor macro expansion is not included")

    checks = []
    for macro, args in rows:
        if macro == "OPTION_LONG_GET":
            name, key, default = args
            checks.append(
                f"static_assert(std::is_same<decltype(&CGetSetOptions::{name}), long(*)()>::value, \"{name} signature\");"
            )
            checks.append(
                f"if (CGetSetOptions::{name}() != ({default}) || CGetSetOptions::lastReadKey != {key} || CGetSetOptions::lastReadDefault != ({default})) return __LINE__;"
            )
        elif macro == "OPTION_LONG_SET_VOID":
            name, _parameter, key = args
            checks.append(
                f"static_assert(std::is_same<decltype(&CGetSetOptions::{name}), void(*)(long)>::value, \"{name} signature\");"
            )
            checks.append(
                f"CGetSetOptions::{name}(987); if (CGetSetOptions::lastWriteKey != {key} || CGetSetOptions::lastWriteValue != 987) return __LINE__;"
            )
        elif macro == "OPTION_LONG_SET_BOOL":
            name, _parameter, key = args
            checks.append(
                f"static_assert(std::is_same<decltype(&CGetSetOptions::{name}), BOOL(*)(long)>::value, \"{name} signature\");"
            )
            checks.append(
                f"if (CGetSetOptions::{name}(987) != 1 || CGetSetOptions::lastWriteKey != {key} || CGetSetOptions::lastWriteValue != 987) return __LINE__;"
            )
        elif macro == "OPTION_LONG_GET_SET_VOID":
            getter, setter, _parameter, key, default = args
            checks.append(
                f"static_assert(std::is_same<decltype(&CGetSetOptions::{getter}), long(*)()>::value, \"{getter} signature\");"
            )
            checks.append(
                f"static_assert(std::is_same<decltype(&CGetSetOptions::{setter}), void(*)(long)>::value, \"{setter} signature\");"
            )
            checks.append(
                f"if (CGetSetOptions::{getter}() != ({default}) || CGetSetOptions::lastReadKey != {key} || CGetSetOptions::lastReadDefault != ({default})) return __LINE__;"
            )
            checks.append(
                f"CGetSetOptions::{setter}(987); if (CGetSetOptions::lastWriteKey != {key} || CGetSetOptions::lastWriteValue != 987) return __LINE__;"
            )
        elif macro == "OPTION_LONG_GET_SET_BOOL":
            getter, setter, _parameter, key, default = args
            checks.append(
                f"static_assert(std::is_same<decltype(&CGetSetOptions::{getter}), long(*)()>::value, \"{getter} signature\");"
            )
            checks.append(
                f"static_assert(std::is_same<decltype(&CGetSetOptions::{setter}), BOOL(*)(long)>::value, \"{setter} signature\");"
            )
            checks.append(
                f"if (CGetSetOptions::{getter}() != ({default}) || CGetSetOptions::lastReadKey != {key} || CGetSetOptions::lastReadDefault != ({default})) return __LINE__;"
            )
            checks.append(
                f"if (CGetSetOptions::{setter}(987) != 1 || CGetSetOptions::lastWriteKey != {key} || CGetSetOptions::lastWriteValue != 987) return __LINE__;"
            )
        else:
            raise AssertionError(f"unsupported accessor macro: {macro}")

    return "\n".join(
        [
            "#include <string>",
            "#include <type_traits>",
            "using BOOL = int;",
            "#define POS_AT_CARET 1",
            "#define CAPTION_RIGHT 1",
            "#define TOGGLES_ALLWAYS_ON_TOP 1",
            "class CGetSetOptions {",
            "public:",
            "  static std::string lastReadKey;",
            "  static long lastReadDefault;",
            "  static std::string lastWriteKey;",
            "  static long lastWriteValue;",
            "  static long GetProfileLong(const char* key, long defaultValue) { lastReadKey = key; lastReadDefault = defaultValue; return defaultValue; }",
            "  static BOOL SetProfileLong(const char* key, long value) { lastWriteKey = key; lastWriteValue = value; return 1; }",
            header_macros,
            "};",
            "std::string CGetSetOptions::lastReadKey;",
            "long CGetSetOptions::lastReadDefault = 0;",
            "std::string CGetSetOptions::lastWriteKey;",
            "long CGetSetOptions::lastWriteValue = 0;",
            "#undef OPTION_LONG_GET",
            "#undef OPTION_LONG_SET_VOID",
            "#undef OPTION_LONG_SET_BOOL",
            "#undef OPTION_LONG_GET_SET_VOID",
            "#undef OPTION_LONG_GET_SET_BOOL",
            implementation_macros,
            "int main() {",
            *checks,
            '  return 0;\n}',
            "",
        ]
    )


def main() -> int:
    windows = os.name == "nt"
    compiler = shutil.which("cl" if windows else "g++")
    if not compiler:
        raise RuntimeError("cl (Windows) or g++ (Linux) is required for the production accessor macro harness")

    harness = build_harness(parse_accessor_rows())
    with tempfile.TemporaryDirectory(prefix="ditto-option-macros-") as temporary:
        directory = Path(temporary)
        source = directory / "option_production_macros.cpp"
        binary = directory / ("option_production_macros.exe" if windows else "option_production_macros")
        source.write_text(harness, encoding="utf-8")
        command = [compiler, "/nologo", "/std:c++17", "/EHsc", "/W4", "/utf-8",
                   "/I" + str(SRC), str(source), "/Fe:" + str(binary)] if windows else [
            compiler,
            "-std=c++17",
            "-Wall",
            "-Wextra",
            "-Werror",
            "-I",
            str(SRC),
            str(source),
            "-o",
            str(binary),
        ]
        subprocess.run(command, cwd=directory, check=True)
        subprocess.run([str(binary)], cwd=ROOT, check=True)

    print("production accessor macro expansions compiled and passed signature/key/default checks")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
