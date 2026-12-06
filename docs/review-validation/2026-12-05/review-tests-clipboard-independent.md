# Independent clipboard capacity verification

## Verdict: PASS
All six repaired DragQueryFile output-buffer capacity arguments correctly count TCHAR array elements: sizeof(file) / sizeof(file[0]) (or filePath equivalent). The enclosing declarations are TCHAR[MAX_PATH]. CP_Main.vcxproj selects Unicode for every declared configuration; each old sizeof(file) advertised 520 characters for a 260-wide-character array. In an ANSI build the same repaired formula remains correct.

Authoritative API evidence: Microsoft DragQueryFileW reference, https://learn.microsoft.com/en-us/windows/win32/api/shellapi/nf-shellapi-dragqueryfilew (fetched during verification). Parameter cch: `The size, in characters, of the lpszFile buffer.` Return count excludes the terminating null character. The fix passes storage capacity including room for the terminator, and does not change the existing MAX_PATH truncation policy.

Reviewed calls:
- src/CF_UnicodeTextAggregator.cpp:26
- src/CF_HDropAggregator.cpp:20
- src/Clip.cpp:747 and :2000
- src/ClipboardSaveRestore.cpp:149
- src/FileSend.cpp:58

## Regression assessment
Reviewed all tests/test_hdrop_buffer_capacity.py and tests/support/clip_aggregator_shim.h:343-358. The test compiles the complete current Unicode-text and HDROP aggregator implementations, plus the exact production local array declarations and complete DragQueryFile expressions from the other four sites. A forwarding array-reference wrapper measures the real array extent and rejects excessive advertised capacity before a simulated API copy. All six calls are counted per case. Cases exercise short (18 UTF-16 units), exactly fitting (259), first truncating (260), and long (343) filenames, including non-ASCII characters. Assertions cover aggregator output, preserved bounded filename prefixes, termination, call count, and allocation cleanup. The real production HDROP serialization builder supplies test inputs.

Independent RED: copied the five current production files into a temporary source directory and reverted only the six capacity argument expressions to sizeof(array). `python3 tests/test_hdrop_buffer_capacity.py --source-dir <temporary-dir> --contract-only` exited 1. All six sites independently emitted `DragQueryFile advertised 520 characters for a 260-character array`; oversized copies were prevented by the wrapper. No workspace files were modified.

Fresh GREEN:
- `python3 tests/test_hdrop_buffer_capacity.py --sanitize`: exit 0, `six production HDROP sites: Unicode path capacity/truncation passed`.
- `python3 tests/support/run_clip_aggregators.py --sanitize`: exit 0, `42 aggregator fixture cases, 0 failures`.

## Limits
The portable harness emulates UTF-16/Windows boundaries with -fshort-wchar and an API shim; it does not execute native shell32 DragQueryFileW or interactive Windows clipboard flows. The four non-aggregator sites are extracted declaration/call snippets, so their enclosing description, file-send, save/restore, and file-read flows are not end-to-end tested. The test asserts bounded truncation according to the existing shim; it does not add support for paths longer than MAX_PATH or establish full native long-path behavior. Full Windows build remains unverified on this Linux host. No correctness regression found in the six argument repairs.
