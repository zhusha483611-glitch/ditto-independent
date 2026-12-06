# Sorting correctness repair plan

## Requirements and boundaries

Repair the sorting defects identified in the current working tree without reverting
the user's existing refactor or changing unrelated clipboard/UI behavior. Keep the
existing sticky/type/order priorities and add a deterministic `lID DESC` final key.
Sorting values remain in SQLite; INI/registry option semantics remain unchanged.

Baseline copies of the affected existing files were saved outside the repository
at `/tmp/ditto-sort-baseline` before implementation for task-specific review.

## Scope, priority, impact and acceptance

| Priority | Scope and source | Root cause / impact | Acceptance standard |
|---|---|---|---|
| P1 | Partial cache, `QPasteWnd.cpp:4788` and `QPasteWndThread.cpp:207` | Local sorting cannot update SQL page ranks; duplicates/omissions | After every ordering action, cached loaded IDs match the current SQL at the same positions; selected IDs survive reload |
| P1 | Async query lifecycle, `QPasteWndThread.cpp:166` | Stop checked after commit, shared SQL and unversioned messages | Old requests, commits and COUNT/ROW messages cannot change a new query; synchronized shared-state access |
| P1 | Selection identity, `QPasteWnd.cpp:5301` | Row-number selection survives ID permutation | Unpin/reorder then paste/delete still targets the selected ID, including multiple pages |
| P1 | Duplicate detection, `Clip.cpp:853` | CRC32 treated as content identity | Colliding distinct content is saved; true duplicates retain configured behavior and existing normalization |
| P1 | Sticky repair, `DatabaseUtilities.cpp:190` | Wrong normalization domain, leaf omission and zero-value reuse | Global/group order preserved, leaf groups processed, repeated repair identical, failure rolls back |
| P1 | Script group sticky, `Clip.cpp:816` | Group value written to global field | Top/Last/Replace update the intended domain and preserve the other domain |
| P2 | SQL/comparators and positioning, `ListQueryBuilder.h:70,492`, `QPasteWnd.h:62` | Missing unique key; tied RANK is not an item position | SQL/C++ IDs agree; lookup index identifies every target including ties and fractional keys |
| P2 | Visible movement, `Clip.cpp:1100,1200` | Neighbor search omits view filter; midpoint persistence loses precision | One move crosses one eligible visible neighbor; repeated moves remain effective and persisted order matches UI |
| P2 | UI actions, `QPasteWnd.cpp:1273,4935,5266` | Shortcut refresh omission and inconsistent batch traversal | Menu/shortcut equivalent; batch relative order maintained; sticky/main/group context consistent |
| P2 | Script enum, `DittoChaiScript.cpp:210` | Top calls Last | Top/Last/Replace produce distinct expected outcomes |
| P2 | Administration sorting, `DeleteClipData.cpp:768,815` | Missing ascending comparator, global direction flag | Every column toggles direction; column switch/new instance has explicit default |
| P2 | Bounded performance improvements | Full window rank and repeated cache scans | Position lookup uses complete-key range counting; reload once per batch; no full-cache sorting |

## Implementation sequence

1. Establish deterministic ordering, initialize cached fields and define query/selection protocol.
2. In parallel implement bounded changes in Clip, UI actions, async loader, query builder,
   sticky repair/scripts, and administration sorting. File/method ownership is explicit.
3. Replace old-behavior snapshots with ID/result assertions; add real SQLite and extracted
   production-code regressions for collision, paging, repair, lookup and UI orchestration.
4. Run targeted tests, review task-specific diffs independently, fix integration issues,
   then run the applicable portable suite and static/project consistency checks.
5. Record exact commands, evidence, and Windows-only validation gaps in the final report.

## Risks and mitigations

- MFC/MSBuild are unavailable on this Linux host: do not claim a Windows build or GUI pass.
  Exercise production logic using portable C++/SQLite tests and retain an explicit Windows checklist.
- Ordering reload and selection restoration are asynchronous: cover partial caches, multiple
  selected pages, old messages, and query cancellation rather than only first-page selection.
- Preserve clipboard normalization in duplicate equality checks; CRC remains a candidate filter.
- Use SQLite savepoints where atomic repair/movement can be called within a transaction.
- Keep OFFSET paging and dense cache representation initially. A keyset/sparse-cache redesign
  is not required to fix correctness and needs separate scalability validation.
- Malformed historic databases (NULL/nonfinite/extreme keys) need explicit tests; do not
  silently broaden schema migrations or reinterpret legitimate sticky zero values.

## Final validation checklist

- [x] SQL and C++ main/group ordering produce identical ID sequences, including equal keys (portable regressions).
- [x] Target positions match ID identity for ties, fractions and filtered-out records (SQLite).
- [x] Explicit ordering/deletion actions invalidate partial caches and restore selection; no-refresh/frozen-view pagination remains a documented exception.
- [x] Query changes reject old cache commits and old COUNT/ROW messages (deterministic loader harness).
- [x] Multi-selection and original focus survive reload (production helpers); native paste/delete GUI verification remains outstanding.
- [x] Hidden neighbors and filters do not swallow movement; repeated movement remains effective (SQLite).
- [x] CRC collisions are distinct and normalized true duplicates remain duplicates; actual CRC malformed-text paths pass ASan/UBSan.
- [x] Sticky repair preserves order, covers leaves, is idempotent and rolls back failures (SQLite).
- [x] Copy scripts target the correct global/group fields; Top/Last/Replace call paths checked.
- [x] Every administration column toggles and resets direction consistently (extracted comparator harness).
- [x] Applicable portable tests and Python equivalents of project/resource consistency checks pass; native PowerShell scripts outstanding.
- [x] Windows Debug/Release builds, actual GUI, restart/upgrade and representative large-database timing explicitly outstanding.

Results, evidence limits and remaining P1/P2 risks: [sorting-repair-results.md](sorting-repair-results.md).
