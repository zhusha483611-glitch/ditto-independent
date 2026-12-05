#!/usr/bin/env python3
"""Verify the three release attachments without needing Windows or third-party modules."""
import argparse
import hashlib
import json
import re
import struct
import sys
import zipfile
from pathlib import Path, PurePosixPath

METADATA_KEYS = {'numeric_version', 'display_version', 'channel', 'tag', 'commit', 'run_id', 'run_attempt', 'zip_name', 'artifact_name', 'is_prerelease'}
REQUIRED_FILES = {'Ditto.exe', 'ICU_Loader.dll', 'focus.dll', 'Addins/DittoUtil.dll', 'tinyxml2.dll', 'zlib1.dll', 'vcruntime140.dll', 'vcruntime140_1.dll', 'msvcp140.dll', 'mfc140u.dll', 'LICENSE', 'portable', 'build-info.json'}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def metadata_valid(metadata):
    require(set(metadata) == METADATA_KEYS, 'Unexpected or missing version metadata fields')
    require(all(isinstance(metadata[k], str) for k in METADATA_KEYS - {'is_prerelease'}), 'Metadata values must be strings')
    require(re.fullmatch(r'\d+\.\d+\.\d+\.\d+', metadata['numeric_version']) is not None, 'Invalid numeric_version')
    require(all(int(p) <= 65535 for p in metadata['numeric_version'].split('.')), 'Version component exceeds WORD')
    require(re.fullmatch(r'[0-9a-f]{40}', metadata['commit']) is not None, 'Invalid commit')
    require(re.fullmatch(r'\d+', metadata['run_id']) is not None and re.fullmatch(r'[1-9]\d*', metadata['run_attempt']) is not None, 'Invalid build run identity')
    require(metadata['channel'] in ('dev', 'stable', 'rc'), 'Invalid channel')
    require(type(metadata['is_prerelease']) is bool and metadata['is_prerelease'] == (metadata['channel'] != 'stable'), 'Invalid prerelease flag')
    for key in ('zip_name', 'artifact_name'):
        require(re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._+-]*', metadata[key]) is not None, f'Unsafe {key}')
    require(metadata['zip_name'] == metadata['artifact_name'] + '.zip', 'Package and artifact names differ')
    require(bool(metadata['display_version']), 'Empty display_version')


def pe_info(data, name, expected_version=None):
    """Read PE headers and the actual RT_VERSION tree (never search arbitrary bytes)."""
    def unpack(fmt, offset):
        size = struct.calcsize(fmt)
        require(0 <= offset <= len(data) - size, f'Truncated PE: {name}')
        return struct.unpack_from(fmt, data, offset)
    require(data[:2] == b'MZ', f'Not PE: {name}')
    pe, = unpack('<I', 0x3c)
    require(data[pe:pe + 4] == b'PE\0\0', f'Invalid PE signature: {name}')
    machine, sections, _, _, _, opt_size, characteristics = unpack('<HHIIIHH', pe + 4)
    require(machine == 0x8664, f'Not x64: {name}')
    is_dll = name.lower().endswith('.dll')
    require(bool(characteristics & 0x2000) == is_dll and characteristics & 2, f'Wrong EXE/DLL characteristics: {name}')
    opt = pe + 24
    require(unpack('<H', opt)[0] == 0x20b and opt_size >= 144, f'Not PE32+: {name}')
    if not is_dll:
        require(unpack('<H', opt + 68)[0] == 2, f'Not Windows GUI subsystem: {name}')
    if expected_version is None:
        return
    def rva_offset(rva, size):
        for i in range(sections):
            base = opt + opt_size + 40 * i
            virtual_size, virtual_address, raw_size, raw_offset = unpack('<IIII', base + 8)
            if virtual_address <= rva and rva + size <= virtual_address + raw_size:
                result = raw_offset + rva - virtual_address
                require(result + size <= len(data), f'Truncated section: {name}')
                return result
        raise ValueError(f'Unmapped resource RVA: {name}')
    resource_rva, resource_size = unpack('<II', opt + 128)
    require(resource_rva and resource_size >= 16, f'Missing version resources: {name}')
    root = rva_offset(resource_rva, resource_size)
    def entries(relative):
        require(0 <= relative <= resource_size - 16, f'Invalid resource directory: {name}')
        named, ids = unpack('<HH', root + relative + 12)
        require(relative + 16 + (named + ids) * 8 <= resource_size, f'Truncated resource tree: {name}')
        return [unpack('<II', root + relative + 16 + i * 8) for i in range(named + ids)]
    versions = [target for key, target in entries(0) if key == 16]
    require(len(versions) == 1 and versions[0] & 0x80000000, f'Missing RT_VERSION: {name}')
    def leaves(relative, depth):
        require(depth <= 3, f'Invalid resource nesting: {name}')
        result = []
        for _, target in entries(relative):
            if target & 0x80000000:
                result.extend(leaves(target & 0x7fffffff, depth + 1))
            else:
                require(target + 16 <= resource_size, f'Invalid resource entry: {name}')
                rva, size = unpack('<II', root + target)
                result.append(data[rva_offset(rva, size):rva_offset(rva, size) + size])
        return result
    values = leaves(versions[0] & 0x7fffffff, 1)
    require(bool(values), f'Empty version resource: {name}')
    expected = tuple(map(int, expected_version.split('.')))
    for value in values:
        key = 'VS_VERSION_INFO\0'.encode('utf-16le')
        require(len(value) >= 6 + len(key) and value[6:6 + len(key)] == key, f'Invalid version block: {name}')
        length, value_length, kind = struct.unpack_from('<HHH', value)
        start = (6 + len(key) + 3) & ~3
        require(kind == 0 and value_length >= 52 and length <= len(value) and start + 52 <= length, f'Invalid fixed version info: {name}')
        signature, _, file_ms, file_ls, product_ms, product_ls = struct.unpack_from('<6I', value, start)
        require(signature == 0xfeef04bd, f'Invalid version signature: {name}')
        for ms, ls in ((file_ms, file_ls), (product_ms, product_ls)):
            require((ms >> 16, ms & 65535, ls >> 16, ls & 65535) == expected, f'PE version mismatch: {name}')


def verify(directory, expected_commit=None, expected_run_id=None, expected_run_attempt=None):
    directory = Path(directory)
    manifest = json.loads((directory / 'release-manifest.json').read_text(encoding='utf-8-sig'))
    require(set(manifest) == METADATA_KEYS | {'package'}, 'Unexpected or missing manifest fields')
    metadata = {key: manifest[key] for key in METADATA_KEYS}
    metadata_valid(metadata)
    for key, expected in [('commit', expected_commit), ('run_id', expected_run_id), ('run_attempt', expected_run_attempt)]:
        require(expected is None or metadata[key] == str(expected), f'Unexpected {key}')
    package = manifest['package']
    require(isinstance(package, dict) and set(package) == {'name', 'sha256', 'size'}, 'Invalid package manifest')
    require(package['name'] == metadata['zip_name'], 'Manifest package name mismatch')
    require(type(package['size']) is int and package['size'] > 0, 'Invalid package size')
    require(isinstance(package['sha256'], str) and re.fullmatch(r'[0-9a-f]{64}', package['sha256']) is not None, 'Invalid package SHA256')
    require({p.name for p in directory.iterdir()} == {metadata['zip_name'], 'SHA256SUMS.txt', 'release-manifest.json'}, 'Expected exactly the three release attachments')
    archive_path = directory / metadata['zip_name']
    digest = hashlib.sha256(archive_path.read_bytes()).hexdigest()
    require(digest == package['sha256'] and archive_path.stat().st_size == package['size'], 'ZIP hash or size mismatch')
    require((directory / 'SHA256SUMS.txt').read_text(encoding='ascii').strip() == f'{digest}  {metadata["zip_name"]}', 'SHA256SUMS mismatch')
    with zipfile.ZipFile(archive_path) as archive:
        names = set()
        folded = set()
        for item in archive.infolist():
            name = item.filename
            path = PurePosixPath(name)
            require(name and '\\' not in name and not path.is_absolute() and all(p not in ('', '.', '..') and ':' not in p for p in name.rstrip('/').split('/')), f'Unsafe ZIP path: {name}')
            require(name.casefold() not in folded, f'Duplicate ZIP path: {name}')
            folded.add(name.casefold())
            require(((item.external_attr >> 16) & 0o170000) != 0o120000, f'ZIP symlink: {name}')
            if not item.is_dir():
                names.add(name)
        require(REQUIRED_FILES <= names, 'Missing required package files: ' + ', '.join(sorted(REQUIRED_FILES - names)))
        for folder in ('Language', 'Themes'):
            require(any(n.startswith(folder + '/') and n.lower().endswith('.xml') for n in names), f'Missing {folder} XML assets')
        info = json.loads(archive.read('build-info.json').decode('utf-8-sig'))
        require(set(info) == METADATA_KEYS | {'toolset', 'windows_sdk', 'vcpkg_baseline'}, 'Invalid build-info fields')
        require(all(info[k] == metadata[k] for k in METADATA_KEYS), 'build-info metadata mismatch')
        require(all(isinstance(info[k], str) and info[k].strip() for k in ('toolset', 'windows_sdk', 'vcpkg_baseline')), 'Missing toolchain evidence')
        require(re.fullmatch(r'[0-9a-f]{40}', info['vcpkg_baseline']) is not None, 'Invalid vcpkg baseline')
        require(not any(n.lower().endswith(('.pdb', '.ilk')) for n in names), 'Debug/linker diagnostics do not belong in the portable ZIP')
        for name in names:
            if name.lower().endswith(('.exe', '.dll')):
                pe_info(archive.read(name), name, metadata['numeric_version'] if name == 'Ditto.exe' else None)
        require(archive.testzip() is None, 'ZIP CRC failure')
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--directory', required=True)
    parser.add_argument('--expected-commit')
    parser.add_argument('--expected-run-id')
    parser.add_argument('--expected-run-attempt')
    args = parser.parse_args()
    try:
        manifest = verify(args.directory, args.expected_commit, args.expected_run_id, args.expected_run_attempt)
    except (ValueError, OSError, KeyError, TypeError, zipfile.BadZipFile, struct.error) as error:
        print(f'Package verification failed: {error}', file=sys.stderr)
        return 1
    print(f'Package verified: {manifest["zip_name"]} SHA256={manifest["package"]["sha256"]}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
