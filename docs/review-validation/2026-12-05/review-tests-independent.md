# Independent verification: socket and exporter lanes

## Socket repair — PASS
Reviewed src/RecieveSocket.cpp:287-339 and tests/test_network_socket_io.py:332-359, :397-432. RecieveCSendInfo now reads the V2 tail using production RecieveExactSize after V1-sized decryption fails. It no longer treats an instantaneous FIONREAD byte count as frame completeness. Prefix-success V1 behavior remains unchanged; parser rejection after successful decryption still frees output without attempting the tail. Existing timeout/error handling bounds an incomplete or wrong-password packet wait. Wrong-password V1 now waits for the configured tail timeout, an intentional tradeoff explicitly documented in the production comment.

The Python harness extracts the exact current production RecieveCSendInfo/RecieveExactSize/recv_to bodies and encrypted-size constants, compiles those bodies, and supplies scripted OS/crypto/UI boundaries. Regression scenarios include no tail initially available followed by delayed full tail, a 63-byte tail fragment followed by delayed final byte, incomplete-tail timeout, disconnect, decryption failure, and V1 success. These exercise the changed production control flow rather than a copied algorithm.

Independent RED: git show HEAD:src/RecieveSocket.cpp exactly matches initial-hashes.json SHA-256 5ceab8d36d06ef5307af3d28c5523fdf50718602eb094ebd4a8673e963f7830c. Compiled current regressions against this hash-verified initial production body in a temporary source tree. Suppressed only the earlier strict event-trace expectation for immediate-tail reception so the behavior assertion could execute. Failed with `fragmented V2 awaits delayed tail` after the original pending-byte query. No workspace production files were modified.

Fresh GREEN commands:
- python3 tests/test_network_socket_io.py — exit 0; production orchestration and host TCP loopback passed.
- python3 tests/run_network_wire_compat.py --sanitize — exit 0; combined wire fixture/layout/parser/socket tests and loopback passed with fatal UBSan/ASan instrumentation.

Limit: Windows ABI, Winsock, actual crypto, and complete peer/file transfer integration remain unverified locally. Delayed handshake cases use deterministic scripted I/O; host loopback checks lower-level production send/read bodies.

## Exporter repair — PASS
Reviewed scripts/export-independent-repository.py:62-68, :96-107, :162-174 and tests/test_repository_export.py:68-114. reject_symbolic_links walks every relative-path component before inventory reads and again before copy reads. Initial inventory validates relative paths against absolute/traversal components. Ancestor symlinks are rejected even if the leaf is a regular file. The second check rejects a parent swapped after successful inventory.

The new regressions import the real production exporter, use temporary Git repositories with explicitly tracked files underneath an ignored directory, and replace the parent directory with a symlink pointing to private outside contents. The post-inventory case calls real main() through its copy phase; it requires failure and verifies no outside file was copied into the destination.

Fresh GREEN: python3 tests/test_repository_export.py — 4 tests passed in 0.160s, exit 0.
Independent RED: replaced only the production validator in memory with its former leaf-only is_symlink behavior. Both new regressions failed (2 failures, 0 errors); the full exporter wrongly completed in the post-inventory case. The exporter baseline cannot be reconstructed from initial-hashes.json alone; current exporter hash differs from initial, and its Git HEAD version was not the initial working-tree version. This RED is an exact behavioral rollback of the changed check, not a byte-verified full-file baseline.

Limit: validation then read is not atomic; concurrent hostile filesystem changes between those operations are outside the demonstrated repair. No read-only verification edits to workspace files were made.
