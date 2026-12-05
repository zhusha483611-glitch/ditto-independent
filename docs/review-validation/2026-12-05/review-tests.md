# Test runner review and repair

## Confirmed finding (fixed)
P1: UBSan diagnostics could produce green test/CI status because default undefined-behavior sanitizer recovery exits zero when the harness otherwise succeeds. Affected paths: scripts/run-tests.py:88, tests/support/run_clip_aggregators.py:71, tests/run_network_wire_compat.py:119. CI runs all three via .github/workflows/ci.yml:30 and focused manual workflows. No inherited CI UBSAN_OPTIONS or fail-fast flags were present.

Fresh reproduction: g++ 13.3.0 on Ubuntu 24.04, compile a signed-overflow probe with the original -fsanitize=address,undefined -fno-omit-frame-pointer -g flags. Runtime printed `runtime error: signed integer overflow: 1 + 2147483647 cannot be represented in type int` and exited 0.

Minimal repair: added -fno-sanitize-recover=undefined to the three sanitizer build paths. No production feature code changed. Added tests/test_sanitizer_enforcement.py with 3 behavior tests. Each captures the actual compiler command built by one runner, uses its sanitizer options to build an intentional overflow probe, and requires both the UBSan signed-overflow diagnostic and nonzero process status. Removes inherited UBSAN_OPTIONS to avoid masking a defective build configuration. Runtime probes explicitly skip Windows and hosts without g++.

## Verification
- Baseline full Linux suite: `python3 scripts/run-tests.py --jobs 4`: 13 passed, 0 failed, 4 deferred; 50.9 seconds. Log: /tmp/ditto-review-tests.log.
- RED before changing compilation flags: `python3 tests/test_sanitizer_enforcement.py`: 3 failures, all specifically process exit status 0 after a UBSan overflow report. Log: /tmp/ditto-sanitizer-red.log.
- GREEN: `python3 tests/test_sanitizer_enforcement.py`: 3 passed in 0.788 seconds.
- Full sanitized suite: `python3 scripts/run-tests.py --sanitize --jobs 4`: 14 passed, 0 failed, 4 deferred; 61.7 seconds. Log: /tmp/ditto-review-tests-sanitized.log.

## Remaining coverage limits
- Windows native tests and full application build cannot run on this Linux host. The CI Windows job runs native tests on Release and both Debug/Release app builds; fresh CI evidence is unavailable locally.
- scripts/run-tests.py:125-127 explicitly leaves standalone Python extraction harnesses uninstrumented; this is accurately disclosed. The dedicated network harness additionally exercises socket bodies under sanitizers, but other Python-extracted production methods retain only behavior checks.
- tests/test_xml_parity.cpp:713-752 writes generated goldens into a fresh output directory and never compares these with checked-in expected baselines; scripts/run-tests.py:107 creates that fresh directory. It does check corpus counts, successful parsing and selected writer round trips, but cannot establish full byte/semantic parity with an independent previous implementation. This is a coverage limitation, not a confirmed current app regression. Restoring a historical golden baseline would require validated intended outputs and is beyond the bounded fail-fast repair.

## Inspected files
scripts/run-tests.py; .github/workflows/ci.yml; .github/workflows/clip_aggregators.yml; .github/workflows/network_wire_compat.yml; tests/run_network_wire_compat.py; tests/support/run_clip_aggregators.py; tests/test_sanitizer_enforcement.py; tests/test_repository_export.py; tests/test_xml_parity.cpp; assertion/execution structure in tests/test_option_production_macros.py, tests/test_clip_order_behavior.py, tests/test_wp6_ui_actions.py, tests/test_network_socket_io.py. Discovered all tests/test_*.cpp and tests/test_*.py paths; the complete portable suite was executed.
