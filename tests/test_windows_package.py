import hashlib
import importlib.util
import json
import struct
import tempfile
import unittest
import zipfile
from pathlib import Path

SPEC = importlib.util.spec_from_file_location('package', Path(__file__).resolve().parents[1] / 'scripts/verify_windows_package.py')
package = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(package)


def image(dll=False):
    data = bytearray(1024)
    data[:2] = b'MZ'
    struct.pack_into('<I', data, 0x3c, 0x80)
    data[0x80:0x84] = b'PE\0\0'
    struct.pack_into('<HHIIIHH', data, 0x84, 0x8664, 1, 0, 0, 0, 240, 2 | (0x2000 if dll else 0))
    opt = 0x98
    struct.pack_into('<H', data, opt, 0x20b)
    struct.pack_into('<H', data, opt + 68, 2)
    struct.pack_into('<I', data, opt + 108, 16)
    struct.pack_into('<II', data, opt + 128, 0x1000, 256)
    struct.pack_into('<IIII', data, opt + 240 + 8, 256, 0x1000, 512, 512)
    # RT_VERSION -> name 1 -> language 1033 -> data entry.
    for offset, identifier, target in ((0, 16, 0x80000018), (24, 1, 0x80000030), (48, 1033, 72)):
        struct.pack_into('<HH', data, 512 + offset + 12, 0, 1)
        struct.pack_into('<II', data, 512 + offset + 16, identifier, target)
    key = 'VS_VERSION_INFO\0'.encode('utf-16le')
    version = bytearray(struct.pack('<HHH', 92, 52, 0) + key)
    version.extend(bytes((-len(version)) % 4))
    version.extend(struct.pack('<13I', 0xfeef04bd, 0x10000, 0x30018, 0xee0003, 0x30018, 0xee0003, 0, 0, 0, 0, 0, 0, 0))
    struct.pack_into('<II', data, 584, 0x1060, len(version))
    data[608:608 + len(version)] = version
    return bytes(data)


def imported_image(imports=(), delayed=(), dll=False):
    data = bytearray(image(dll)) + bytearray(2048)
    struct.pack_into('<I', data, 0x98 + 240 + 16, 2560)
    name_offset = 1536
    for directory_index, dependencies, table_offset, width in ((1, imports, 1024, 20), (13, delayed, 1280, 32)):
        if not dependencies:
            continue
        struct.pack_into('<II', data, 0x98 + 112 + directory_index * 8,
                         0x1000 + table_offset - 512, (len(dependencies) + 1) * width)
        for i, dependency in enumerate(dependencies):
            value = dependency.encode() + b'\0'
            data[name_offset:name_offset + len(value)] = value
            descriptor = [0] * (width // 4)
            if directory_index == 13:
                descriptor[0] = 1
                descriptor[1] = 0x1000 + name_offset - 512
            else:
                descriptor[3] = 0x1000 + name_offset - 512
            struct.pack_into('<' + 'I' * len(descriptor), data, table_offset + width * i, *descriptor)
            name_offset += len(value)
    return bytes(data)


class PackageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)
        self.metadata = dict(numeric_version='3.24.238.3', display_version='3.24.238.3-dev.1', channel='dev', is_prerelease=True, tag='', commit='a' * 40, run_id='1', run_attempt='1', zip_name='ditto-test.zip', artifact_name='ditto-test')
        self.files = {name: image(name.endswith('.dll')) if name.endswith(('.dll', '.exe')) else b'fixture' for name in package.REQUIRED_FILES}
        self.files.update({'Language/English.xml': b'<language/>', 'Themes/Dark.xml': b'<theme/>'})
        self.info = dict(self.metadata, architecture='x64', configuration='Release', toolset='14.44', windows_sdk='10.0.26100.0', vcpkg_baseline='b' * 40)

    def write(self):
        self.files['build-info.json'] = json.dumps(self.info).encode()
        path = self.directory / self.metadata['zip_name']
        with zipfile.ZipFile(path, 'w') as archive:
            for name, value in self.files.items():
                archive.writestr(name, value)
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        manifest = dict(self.metadata, package=dict(name=path.name, size=path.stat().st_size, sha256=digest))
        (self.directory / 'release-manifest.json').write_text(json.dumps(manifest))
        (self.directory / 'SHA256SUMS.txt').write_text(f'{digest}  {path.name}\n')
        return manifest

    def test_real_generated_dev_names_with_sha_suffix(self):
        spec = importlib.util.spec_from_file_location('release_version',
            Path(__file__).resolve().parents[1] / 'scripts/release_version.py')
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.metadata = module.metadata(Path(__file__).resolve().parents[1],
            dict(GITHUB_SHA='a' * 40, GITHUB_RUN_ID='42', GITHUB_RUN_ATTEMPT='1'))
        self.info = dict(self.metadata, architecture='x64', configuration='Release', toolset='14.44', windows_sdk='10.0.26100.0', vcpkg_baseline='b' * 40)
        self.write()
        self.assertIn('+g', package.verify(self.directory)['display_version'])

    def test_valid_package(self):
        self.write()
        self.assertEqual(package.verify(self.directory, 'a' * 40, '1', '1')['numeric_version'], '3.24.238.3')

    def test_missing_required_files(self):
        for name in ('Ditto.exe', 'focus.dll', 'tinyxml2.dll', 'portable', 'Themes/Dark.xml'):
            with self.subTest(name=name):
                removed = self.files.pop(name)
                self.write()
                with self.assertRaises(ValueError):
                    package.verify(self.directory)
                self.files[name] = removed

    def test_wrong_architecture_type_subsystem_or_version(self):
        for offset, fmt, value in ((0x84, '<H', 0x14c), (0x96, '<H', 0x2002), (0x98 + 68, '<H', 3), (608 + 48, '<I', 0)):
            with self.subTest(offset=offset):
                data = bytearray(image())
                struct.pack_into(fmt, data, offset, value)
                self.files['Ditto.exe'] = data
                self.write()
                with self.assertRaises(ValueError):
                    package.verify(self.directory)

    def test_manifest_hash_size_and_metadata_mismatch(self):
        self.write()
        for key, value in (('sha256', '0' * 64), ('size', 1)):
            manifest = self.write()
            manifest['package'][key] = value
            (self.directory / 'release-manifest.json').write_text(json.dumps(manifest))
            with self.assertRaises(ValueError):
                package.verify(self.directory)
        self.info['run_attempt'] = '2'
        self.write()
        with self.assertRaises(ValueError):
            package.verify(self.directory)

    def test_context_checksum_extra_attachment_and_unsafe_zip(self):
        self.write()
        with self.assertRaises(ValueError):
            package.verify(self.directory, expected_commit='c' * 40)
        (self.directory / 'SHA256SUMS.txt').write_text('bad')
        with self.assertRaises(ValueError):
            package.verify(self.directory)
        self.write()
        extra = self.directory / 'stale.zip'
        extra.write_bytes(b'old')
        with self.assertRaises(ValueError):
            package.verify(self.directory)
        extra.unlink()
        self.files['../escape.txt'] = b'bad'
        self.write()
        with self.assertRaises(ValueError):
            package.verify(self.directory)

    def test_duplicate_zip_paths_and_diagnostics(self):
        self.files['ditto.exe'] = image()
        self.write()
        with self.assertRaises(ValueError):
            package.verify(self.directory)
        del self.files['ditto.exe']
        self.files['Ditto.pdb'] = b'debug'
        self.write()
        with self.assertRaises(ValueError):
            package.verify(self.directory)

    def test_missing_normal_and_delay_imports(self):
        for delayed in (False, True):
            with self.subTest(delayed=delayed):
                self.files['Ditto.exe'] = imported_image(**{'delayed' if delayed else 'imports': ['not-in-package.dll']})
                self.write()
                with self.assertRaisesRegex(ValueError, 'Missing imported dependency'):
                    package.verify(self.directory)

    def test_recursive_plugin_imports_case_insensitive_and_system_policy(self):
        self.files['Addins/DittoUtil.dll'] = imported_image(imports=['FoCuS.DlL', 'LOCAL.dll', 'api-ms-win-core-winrt-l1-1-0.dll', 'kernel32.dll'], dll=True)
        self.files['Addins/local.dll'] = imported_image(delayed=['transitive.dll'], dll=True)
        self.files['transitive.dll'] = image(True)
        self.write()
        with self.assertRaisesRegex(ValueError, 'Missing imported dependency: Addins/DittoUtil.dll: local.dll'):
            package.verify(self.directory)
        self.files['local.dll'] = self.files.pop('Addins/local.dll')
        del self.files['transitive.dll']
        self.write()
        with self.assertRaisesRegex(ValueError, 'Missing imported dependency: local.dll: transitive.dll'):
            package.verify(self.directory)
        self.files['transitive.dll'] = image(True)
        self.write()
        package.verify(self.directory)
        self.files['transitive.dll'] = imported_image(imports=['unknown-os.dll'], dll=True)
        self.write()
        with self.assertRaisesRegex(ValueError, 'unknown-os.dll'):
            package.verify(self.directory)

    def test_debug_runtime_names_and_imports(self):
        for name in ('vcruntime140d.dll', 'msvcp140d.dll', 'mfc140ud.dll', 'ucrtbased.dll'):
            self.files[name] = image(True)
            self.write()
            with self.assertRaisesRegex(ValueError, 'Debug runtime'):
                package.verify(self.directory)
            del self.files[name]
        self.files['Ditto.exe'] = imported_image(delayed=['MSVCP140D.dll'])
        self.write()
        with self.assertRaisesRegex(ValueError, 'Debug runtime import'):
            package.verify(self.directory)
        self.files['Ditto.exe'] = image()
        self.files['valid.dll'] = image(True)
        self.write()
        package.verify(self.directory)

    def test_malformed_import_table_rejected(self):
        data = bytearray(imported_image(imports=['kernel32.dll']))
        struct.pack_into('<I', data, 0x98 + 124, 20)  # omit terminating descriptor
        self.files['Ditto.exe'] = data
        self.write()
        with self.assertRaisesRegex(ValueError, 'Unterminated import table'):
            package.verify(self.directory)

    def test_release_target_metadata_required(self):
        for field, value in (('architecture', 'arm64'), ('configuration', 'Debug')):
            with self.subTest(field=field):
                original = self.info[field]
                self.info[field] = value
                self.write()
                with self.assertRaisesRegex(ValueError, 'Invalid release target'):
                    package.verify(self.directory)
                self.info[field] = original

    def test_build_info_and_version_resource_required(self):
        del self.info['toolset']
        self.write()
        with self.assertRaises(ValueError):
            package.verify(self.directory)
        self.info['toolset'] = '14.44'
        data = bytearray(image())
        struct.pack_into('<II', data, 0x98 + 128, 0, 0)
        self.files['Ditto.exe'] = data
        self.write()
        with self.assertRaises(ValueError):
            package.verify(self.directory)


if __name__ == '__main__':
    unittest.main()
