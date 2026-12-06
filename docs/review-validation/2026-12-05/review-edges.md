# Query, ordering, layout, theme and options edge review

## Confirmed and repaired: literal contains-text search consumes backslashes

- Production owner: `src/FormatSQL.cpp:141-149`, called for description, quick-paste and full-text searches from `src/QPasteWnd.cpp:1593`, `:1609`, and `:1627`.
- Before repair, `AddToSQL` checked `m_csVariable.Find("%")`. Normal column names return `-1`, which enters the escape branch, but only `%` was escaped. SQLite therefore interpreted a Windows path backslash as the LIKE escape character and `_` as a one-character wildcard.
- Contains-text search is distinct from wildcard search (`src/QPasteWnd.cpp:3746-3755`, `:7034`, `:7079`); the existing `%` escaping also established literal matching intent.
- Minimal reproduction: insert `C:\temp\notes` and `C:tempnotes`; simple-search `C:\temp\notes`. The former was excluded and the latter returned. Searching `C:\` returned no result; searching `alpha_beta` also returned `alphaXbeta`.
- Repair: remove the incorrect column-name condition and escape `\`, `%`, `_` in that order in the simple-search branch. Quote escaping stays in `Parse` (`src/FormatSQL.cpp:32`). Wildcard and regex branches stay separate.

## Validation

- `tests/test_format_sql_search.py:92` compiles the real `FormatSQL.h` and all of `FormatSQL.cpp`, excluding only platform includes, with CString and option adapters. It executes generated predicates against real Python SQLite fixtures (`:118`).
- Against `/tmp/ditto-review/baseline-edges`, the regression failed on four independent examples: literal path, trailing backslash, underscore, and a combined path/percent/underscore/quote term. Evidence: `/tmp/ditto-review/edges-before.log`.
- After repair: `python3 tests/test_format_sql_search.py` passes, including ordinary text, `%`, `_`, apostrophe, literal `*`, Windows paths, trailing backslash, wildcard `_`, wildcard boolean terms, and regex modes.
- `python3 tests/test_clip_order_behavior.py` passes.
- Existing standalone C++ tests pass under GCC: list query builder, clip order SQL, list layout math, option manifest.
- `git diff --check -- src/FormatSQL.cpp tests/test_format_sql_search.py` passes.
- Native Windows/MFC build unavailable on this Linux host. Theme color/token standalone tests require `windows.h`, also unavailable; no native rendering claims.

## Review scope and similar patterns

- Read `src/ListQueryBuilder.h` filter, escaping, EXISTS, paging and rank helpers; production search and rank integration in `src/QPasteWnd.cpp`; `src/FormatSQL.h/.cpp`; `src/ListLayoutMath.h` geometry helpers; `src/ThemeColorMath.h`; accent/legacy derivation sections of `src/ThemeTokens.h`; `src/OptionsUtilities.h/.cpp`; related query/layout/order tests.
- `ListQueryBuilder.h:211` already escapes all literal LIKE characters, but production `CFormatSQL` did not use that helper. Fix remains at the active formatter boundary so all three callers receive it without changing wildcard semantics.
- The wildcard branch also has conditional `%` escaping; it was intentionally left outside this literal-search repair because that mode has separate wildcard syntax/behavior. No additional defect is claimed without a separate reproduction and semantic check.
- Existing dirty migration/deletion work was preserved. Changed files owned by this lane: `src/FormatSQL.cpp`, `tests/test_format_sql_search.py`.

## Follow-up repair: DragQueryFile Unicode buffer count

- Confirmed six `TCHAR[MAX_PATH]` destinations passed their byte size (520 in a Unicode build) as the `DragQueryFile` character capacity, despite holding 260 characters. Sites: `src/CF_UnicodeTextAggregator.cpp:26`, `src/CF_HDropAggregator.cpp:20`, `src/Clip.cpp:747`, `src/Clip.cpp:2000`, `src/ClipboardSaveRestore.cpp:149`, and `src/FileSend.cpp:58`.
- Each call now uses `sizeof(buffer) / sizeof(buffer[0])`. File-count queries with a null output buffer remain valid at capacity zero. Preexisting changes in Clip and the Unicode aggregator were preserved.
- Added `tests/test_hdrop_buffer_capacity.py`: compiles both complete aggregator implementations using the existing narrow Windows/MFC shim; compiles the exact production local array declarations and complete API call expressions for both Clip methods, RestoreTextOnly and FileSend.
- Its array-reference API interceptor records the actual array extent, rejects any excessive advertised count before copying, and delegates valid counts to the drop API adapter. The unchanged snapshot at `/tmp/ditto-review/baseline-hdrop` failed `--contract-only` using only an 18-character Unicode filename, with six `520 characters for a 260-character array` diagnostics. No over-length baseline filename was used and no excess-capacity copy executed. Evidence: `/tmp/ditto-review/hdrop-before.log`.
- After repair, normal, 259-character, 260-character and 343-character Unicode names exercise all six sites. Output contains at most 259 UTF-16 code units plus a null terminator, with HDROP serialization and text/CRLF outputs checked.
- `python3 tests/test_hdrop_buffer_capacity.py --sanitize`: passes under ASan/UBSan.
- `python3 tests/support/run_clip_aggregators.py --sanitize`: 42 fixture cases, zero failures.
- Scoped `git diff --check`: passes. Native Windows API integration remains outside the portable adapter's coverage.
