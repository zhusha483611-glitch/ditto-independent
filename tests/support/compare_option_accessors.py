#!/usr/bin/env python3
"""Retrospectively compare ten WP3 accessor prototypes; no product edits.

The handwritten prototype below is an independent, explicit expected specimen.
The generated prototype uses the selected current .inl rows; the macro prototype
uses the actual production macro blocks. MFC, persistence, and IDE are not run.
"""
import argparse
from pathlib import Path
import runpy
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]
PROBE = runpy.run_path(str(ROOT / "tests/test_option_production_macros.py"))
EXPECTED = [
    ("OPTION_LONG_GET", ["GetLinesPerRow", '"LinesPerRow"', "2"]),
    ("OPTION_LONG_GET_SET_BOOL", ["GetQuickPastePosition", "SetQuickPastePosition", "lPosition", '"ShowQuickPastePosition"', "POS_AT_CARET"]),
    ("OPTION_LONG_GET_SET_VOID", ["GetCopyGap", "SetCopyGap", "lGap", '"CopyGap"', "150"]),
    ("OPTION_LONG_SET_VOID", ["SetMaxEntries", "lVal", '"MaxEntries"']),
    ("OPTION_LONG_GET_SET_VOID", ["GetExpiredEntries", "SetExpiredEntries", "lVal", '"ExpiredEntries"', "5"]),
    ("OPTION_LONG_GET_SET_VOID", ["GetMainHWND", "SetMainHWND", "lhWnd", '"MainhWnd"', "0"]),
    ("OPTION_LONG_GET_SET_VOID", ["GetCaptionPos", "SetCaptionPos", "lPos", '"CaptionPos"', "CAPTION_RIGHT"]),
    ("OPTION_LONG_GET", ["GetPort", '"SendRecvPort"', "23443"]),
    ("OPTION_LONG_GET_SET_VOID", ["GetDittoRestoreClipboardDelay", "SetDittoRestoreClipboardDelay", "lDelay", '"RestoreClipboardDelay"', "750"]),
    ("OPTION_LONG_GET", ["GetToolTipTimeout", '"ToolTipTimeout"', "-1"]),
]
HAND_DECLARATIONS = '''static long GetLinesPerRow();
static long GetQuickPastePosition();
static BOOL SetQuickPastePosition(long lPosition);
static long GetCopyGap();
static void SetCopyGap(long lGap);
static void SetMaxEntries(long lVal);
static long GetExpiredEntries();
static void SetExpiredEntries(long lVal);
static long GetMainHWND();
static void SetMainHWND(long lhWnd);
static long GetCaptionPos();
static void SetCaptionPos(long lPos);
static long GetPort();
static long GetDittoRestoreClipboardDelay();
static void SetDittoRestoreClipboardDelay(long lDelay);
static long GetToolTipTimeout();'''
HAND_DEFINITIONS = '''long CGetSetOptions::GetLinesPerRow() { return GetProfileLong("LinesPerRow", 2); }
long CGetSetOptions::GetQuickPastePosition() { return GetProfileLong("ShowQuickPastePosition", POS_AT_CARET); }
BOOL CGetSetOptions::SetQuickPastePosition(long lPosition) { return SetProfileLong("ShowQuickPastePosition", lPosition); }
long CGetSetOptions::GetCopyGap() { return GetProfileLong("CopyGap", 150); }
void CGetSetOptions::SetCopyGap(long lGap) { SetProfileLong("CopyGap", lGap); }
void CGetSetOptions::SetMaxEntries(long lVal) { SetProfileLong("MaxEntries", lVal); }
long CGetSetOptions::GetExpiredEntries() { return GetProfileLong("ExpiredEntries", 5); }
void CGetSetOptions::SetExpiredEntries(long lVal) { SetProfileLong("ExpiredEntries", lVal); }
long CGetSetOptions::GetMainHWND() { return GetProfileLong("MainhWnd", 0); }
void CGetSetOptions::SetMainHWND(long lhWnd) { SetProfileLong("MainhWnd", lhWnd); }
long CGetSetOptions::GetCaptionPos() { return GetProfileLong("CaptionPos", CAPTION_RIGHT); }
void CGetSetOptions::SetCaptionPos(long lPos) { SetProfileLong("CaptionPos", lPos); }
long CGetSetOptions::GetPort() { return GetProfileLong("SendRecvPort", 23443); }
long CGetSetOptions::GetDittoRestoreClipboardDelay() { return GetProfileLong("RestoreClipboardDelay", 750); }
void CGetSetOptions::SetDittoRestoreClipboardDelay(long lDelay) { SetProfileLong("RestoreClipboardDelay", lDelay); }
long CGetSetOptions::GetToolTipTimeout() { return GetProfileLong("ToolTipTimeout", -1); }'''


def generated(rows):
    declarations, definitions = [], []
    for kind, args in rows:
        if "GET_SET" in kind:
            getter, setter, parameter, key, default = args
        elif kind == "OPTION_LONG_GET":
            getter, key, default = args
            setter = None
        elif kind == "OPTION_LONG_SET_VOID":
            setter, parameter, key = args
            getter = None
        else:
            raise ValueError(kind)
        if getter:
            declarations.append(f"static long {getter}();")
            definitions.append(f"long CGetSetOptions::{getter}() {{ return GetProfileLong({key}, {default}); }}")
        if setter:
            result = "BOOL" if kind.endswith("BOOL") else "void"
            prefix = "return " if result == "BOOL" else ""
            declarations.append(f"static {result} {setter}(long {parameter});")
            definitions.append(f"{result} CGetSetOptions::{setter}(long {parameter}) {{ {prefix}SetProfileLong({key}, {parameter}); }}")
    return "\n".join(declarations), "\n".join(definitions)


def compare(directory):
    actual = PROBE["parse_accessor_rows"]()
    selected = [row for row in actual if row[1][0] in {args[0] for _, args in EXPECTED}]
    assert selected == EXPECTED, "selected production rows differ from frozen comparison expectations"
    assert len(actual) == 21 and len(selected) == 10
    base = PROBE["build_harness"](EXPECTED)
    header = PROBE["extract_macro_block"](ROOT / "src/Options.h")
    implementation = PROBE["extract_macro_block"](ROOT / "src/Options.cpp")
    generated_declarations, generated_definitions = generated(selected)
    assert generated_declarations == HAND_DECLARATIONS
    assert generated_definitions == HAND_DEFINITIONS
    variants = {
        "handwritten": base.replace(header, HAND_DECLARATIONS).replace(implementation, HAND_DEFINITIONS),
        "xmacro": base,
        "generated": base.replace(header, generated_declarations).replace(implementation, generated_definitions),
    }
    rows_text = "\n".join(kind + "(" + ", ".join(args) + ")" for kind, args in selected) + "\n"
    (directory / "OptionsProfileLongAccessors.inl").write_text(rows_text)
    for name, program in variants.items():
        source, binary = directory / (name + ".cpp"), directory / name
        source.write_text(program)
        command = ["g++", "-std=c++17", "-Wall", "-Wextra", "-Werror", "-pedantic", str(source), "-o", str(binary)]
        subprocess.run(command, check=True)
        subprocess.run([str(binary)], check=True)
        # Deliberately break the same default at the implementation/list boundary.
        broken = program.replace('GetProfileLong("LinesPerRow", 2)', 'GetProfileLong("LinesPerRow", WP3_INVALID_DEFAULT)')
        if name == "xmacro":
            (directory / "OptionsProfileLongAccessors.inl").write_text(rows_text.replace('"LinesPerRow", 2', '"LinesPerRow", WP3_INVALID_DEFAULT'))
        source.write_text(broken)
        diagnostic = subprocess.run(command, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        (directory / (name + ".diagnostic.txt")).write_text(diagnostic.stderr)
        assert diagnostic.returncode != 0 and "WP3_INVALID_DEFAULT" in diagnostic.stderr
        if name == "xmacro":
            assert "OptionsProfileLongAccessors.inl:1" in diagnostic.stderr
        source.write_text(program)
        (directory / "OptionsProfileLongAccessors.inl").write_text(rows_text)
        print(f"{name}: 16 signatures, 9 getter key/default calls, 7 setter key/value/return calls PASS; invalid-default diagnostic PASS")
    print("Ten real accessor families / 16 methods; current production list remains 21 rows.")
    print("Representation only: handwritten/generated 16 declarations + 16 definitions; X-macro 10 rows + shared production macro blocks.")
    print("IDE navigation, MFC/Windows call-site builds and actual INI/registry persistence: UNRUN.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, help="retain generated prototypes and diagnostics outside the repository")
    args = parser.parse_args()
    if args.output_dir:
        args.output_dir.mkdir(parents=True, exist_ok=False)
        compare(args.output_dir.resolve())
    else:
        with tempfile.TemporaryDirectory(prefix="ditto-wp3-compare-") as temporary:
            compare(Path(temporary))


if __name__ == "__main__":
    main()
