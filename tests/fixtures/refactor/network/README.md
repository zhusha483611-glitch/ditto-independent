# WP7 wire characterization fixtures

These are fixed **decrypted CSendInfo bytes**, serialized before encryption, and
expected `AcceptSendInfo` output bytes. They are not captured AES envelopes,
handshake traces, file payloads, or evidence of Windows network interoperability.
Encrypted envelope sizing is independently asserted as 508/572 bytes in the test;
actual CryptoAPI/encryption and end-to-end transfer remain Windows validation.

## Independent provenance

The byte arrays were hand-specified on 2026-12-05 from the pre-WP7 Win32 wire
contract: little endian, 4-byte int/enum/long, 2-byte short, 1-byte CHAR and default
MSVC member alignment. They were assembled by explicit numeric offsets, not by
serializing the candidate implementation or its generated test declarations.
The current source was read to characterize compatibility behavior; this is a
source-derived baseline, not a capture from a released peer.

Pre-change source SHA-256:

- `src/ServerDefines.h`: `dc7b993dcc0fc153ae40162d84075795c93afe2a546e80dfd827f82396ac6e46`
- `src/RecieveSocket.cpp`: `5ceab8d36d06ef5307af3d28c5523fdf50718602eb094ebd4a8673e963f7830c`

`SHA256SUMS` records every binary file. `manifest.tsv` records the input/output
filenames and field-level parse result; the C++ test checks both the full output
bytes and these parsed fields. Keep these expected bytes fixed across refactors.

## Fixed layout

| Field | Byte offset | Width |
| --- | ---: | ---: |
| m_nSize | 0 | 4 |
| m_Type | 4 | 4 |
| m_nVersion | 8 | 4 |
| m_cIP | 12 | 20 |
| m_cComputerName | 32 | 16 |
| m_cDesc | 48 | 250 |
| padding | 298 | 2 |
| m_lParameter1 | 300 | 4 |
| m_lParameter2 | 304 | 4 |
| m_md5 | 308 | 32 |
| m_manualSend | 340 | 1 |
| padding | 341 | 1 |
| m_respondPort | 342 | 2 |
| m_cExtra | 344 | 15 |
| V1 tail padding / V2 m_sha256 | 359 | 1 / 65 |

V1 totals 360 bytes; V2 totals 424 bytes. The 65-byte SHA field starts at byte 359,
reusing V1's one padding byte, so overall growth is 64 bytes. CDittoCF_HDROP is
44 bytes, with IP/name/port at 0/25/42. Its padding is not a fixture contract:
its constructor initializes fields, not the whole object.

## Cases

- `v1-default`, `v2-default`: all initialized bytes including padding; type START,
  parameters -1, port/manual zero, correct version and size.
- `v1-filled`, `v2-filled`: DATA_START; IP `192.0.2.10`; computer `WP7-PEER`;
  description `WP7 file payload`; parameter1 305419896; parameter2 -1234567;
  MD5 is exactly 32 ASCII bytes (no terminator); manual=1; port=23456;
  extra contains bytes 01..0f; V2 SHA contains `0123456789abcdef` repeated four
  times followed by NUL. Padding bytes are zero.
- `v1-padding`: same V1 fields but its otherwise-unused byte 359 is a5.
  Existing AcceptSendInfo copies that byte into m_sha256[0]. The expected parsed
  SHA is therefore **not empty**. This is a characterization of existing behavior,
  not a new validation rule or an endorsement; a hardening change must be separate.

V1 parse outputs remain marked size=360/version=1 inside the 424-byte receiver
object. The receiver does not rewrite protocol version or size. V2 output equals
V2 input. Rejection tests and acceptance of extra bytes/unknown version are
constructed in C++ from these frozen inputs, locking current parser behavior.

## Running

Run the WP7 Python harness supplied beside the C++ test; it extracts the actual
production definitions into a temporary `wp7_wire_under_test.h`. On Windows it
includes the original ServerDefines.h. On Linux it adapts only Windows wire type
widths (notably long=4) for a portable compatibility check. This Linux adaptation
cannot prove actual MSVC ABI, CryptoAPI behavior, native socket semantics, or
file-transfer end-to-end compatibility.
