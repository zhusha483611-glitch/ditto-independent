# Clipboard aggregator regression fixtures

Run from the repository root:

```sh
python3 tests/support/run_clip_aggregators.py
python3 tests/support/run_clip_aggregators.py --sanitize
python3 tests/support/run_clip_aggregators.py --source-dir /path/to/pre-refactor/src
```

The runner requires Python 3 and g++ with C++17. It uses `-fshort-wchar` to
represent Windows UTF-16 code units. Its small CString substitute stores code
units in a vector; it never calls the host's incompatible wchar_t string ABI.
Build products live in a temporary directory and are removed on completion.
The optional source directory supplies the six aggregator `.cpp` files only;
headers and the helper still come from this checkout. Non-default source
runs skip new AddClip assertions for sizes that were undefined in the baseline.

## Provenance and coverage

These fixed binary pairs are **source-derived expectations, verified by running
real pre-refactor method bodies against a simulated Windows/MFC boundary**.
They are not captures from a Windows clipboard session. The pre-refactor HEAD
was `adc1978478b30ecb000e6bd1bec9efa838b4aa3d`; `baseline-sources.sha256` records
the exact six source snapshots tested before and after the extraction.
No fixture output is generated or updated by the regression runner.

`manifest.tsv` maps each case to its aggregator, separator bytes, input binaries,
format IDs, expected AddClip return values, output binary (or `NULL`), and
coverage boundary. `-` means no clips. The numeric private format IDs 49152,
49153 and 49154 identify RTF, HTML and PNG only inside the test; they are not
assumed to be the IDs assigned by RegisterClipboardFormat on Windows.
Each output comparison checks null/non-null, total byte length and every byte.
The output allocator tracks copies, frees and duplicate frees. Input buffers for
TEXT, UNICODETEXT and HDROP must remain byte-identical. HDROP input lock/unlock
*call counts* are compared; no Windows lock semantics are emulated.

The runner removes only host-only include directives from all six actual
aggregator `.cpp` files and compiles their method bodies. The actual
`CFileRecieve::CreateCF_HDROPBuffer[AsString]` method bodies are also compiled;
network, receive-dialog and application dependencies are excluded. MFC string,
Tokenizer and array operations, Global memory, DragQueryFile and GDI are test
substitutes. This proves production aggregator control flow and buffer behavior
under those stated contracts, not that the substitutes implement every Windows
or MFC edge case.

Covered cases include zero clips, one/multiple clips, empty items, invalid
termination, the original-position separator rule when the final item fails,
bytes after the first NUL, odd Unicode byte counts, ANSI high-byte preservation,
RTF mutation, CF_HTML serialization and malformed-HTML success returns, ANSI and
wide HDROP inputs, path order, per-filename NUL and final double-NUL termination,
and output allocation failure. Separators containing NUL freeze both the first
complete HGLOBAL and the shorter repeated GetHGlobal result caused by the
original CString ReleaseBuffer behavior. Pure helpers are separately exercised
with std::string and std::u16string. Zero/negative/incomplete-character sizes are
checked only against the changed AddClip bodies because their old behavior was
an out-of-bounds read, not a defined error return.

## Explicit boundaries and preserved defects

- `ansi-byte.bin` freezes `caf` + 0xE9 + NUL unchanged. Aggregators do not perform
  ANSI conversion; conversion occurs at the caller and in Windows shell APIs.
  This test does not claim to validate CP_ACP, UnicodeToAnsi or non-ASCII
  DragQueryFileA conversion. The original working tree lacks Shared/TextConvert.
- DIB/PNG cases invoke real image AddClip/GetHGlobal code and check format IDs,
  order, copied input payloads, output handoff, success cleanup and failure
  ownership. `image-result-sentinel.bin` is intentionally **not image data**:
  the fake bitmap helper returns that controlled byte sequence. Its equality
  check proves handoff only. No image decoding, dimensions, pixel composition,
  GDI object lifetime or DIB pixel equivalence is established.
- Existing HDROP paths call GlobalLock without GlobalUnlock. Tests preserve the
  call-count baseline; they do not certify leak-free native handle usage.
- Existing image GetHGlobal failure retains its copied input allocations.
  The test observes that count and explicitly frees those test-owned allocations
  afterward so sanitizer output remains useful. This refactor does not repair it.
- The format-selection/intersection path and IClipAggregator interface are
  unchanged by this extraction; these standalone tests do not drive the database
  or actual OLE format registration.

## Required Windows acceptance still outstanding

On a complete Windows checkout with MFC and vcpkg, build the x64 Release
application, run the project/resource consistency checks, and exercise real
clipboard paste into Notepad, a rich-text editor, an HTML-capable target and
Explorer. Capture format sets, GlobalSize/payload bytes, errors and native
resource counts for the old and new executables. Include CP_ACP conversion,
non-ASCII filenames, CF_DIB/PNG decode and horizontal/vertical image composition,
HDROP order/double NUL, empty data and failed image decode. This Linux harness
must not be used as evidence that those native build/paste gates have passed.
