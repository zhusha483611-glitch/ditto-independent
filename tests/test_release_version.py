#!/usr/bin/env python3
"""Version policy and safe generated metadata regression tests."""
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path
import tempfile
import unittest
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('release_version', ROOT / 'scripts/release_version.py')
VERSION = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(VERSION)


class ReleaseVersionTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.version = dict(major=3, minor=24, revision=238, build=3, channel='stable', rc=None)
        self.env = dict(GITHUB_SHA='a' * 40, GITHUB_RUN_ID='123', GITHUB_RUN_ATTEMPT='2')

    def resolve(self):
        (self.root / 'version.json').write_text(json.dumps(self.version))
        return VERSION.metadata(self.root, self.env)

    def test_dev_metadata(self):
        info = self.resolve()
        self.assertEqual(info['display_version'], '3.24.238.3-dev.123.2+gaaaaaaa')
        self.assertEqual(info['channel'], 'dev')
        self.assertTrue(info['is_prerelease'])
        self.assertEqual(info['zip_name'], 'Ditto-3.24.238.3-dev.123.2+gaaaaaaa-windows-x64-portable.zip')

    def test_stable_and_rc(self):
        self.env['GITHUB_REF'] = 'refs/tags/v3.24.238.3'
        self.assertFalse(self.resolve()['is_prerelease'])
        self.version.update(channel='rc', rc=2)
        self.env['GITHUB_REF'] = 'refs/tags/v3.24.238.3-rc.2'
        info = self.resolve()
        self.assertEqual(info['display_version'], '3.24.238.3-rc.2')
        self.assertTrue(info['is_prerelease'])
        self.assertIn('#define DITTO_VERSION_NUMERIC 3,24,238,3', VERSION.header(info))
        self.assertIn('DITTO_VERSION_PRERELEASE 0x2L', VERSION.header(info))

    def test_component_validation(self):
        for value in (-1, 65536, True, '3', 1.5):
            with self.subTest(value=value):
                self.version['major'] = value
                with self.assertRaises(ValueError):
                    self.resolve()
        self.version['major'] = 65535
        self.assertTrue(self.resolve()['numeric_version'].startswith('65535.'))

    def test_channel_validation(self):
        for channel, rc in [('stable', 1), ('rc', None), ('rc', 0), ('rc', True), ('dev', None)]:
            self.version.update(channel=channel, rc=rc)
            with self.subTest(channel=channel, rc=rc), self.assertRaises(ValueError):
                self.resolve()

    def test_exact_tags(self):
        for tag in ('', 'v3.24.238.4', 'v03.24.238.3', 'v3.24.238.3-rc.1', 'v3.24.238.3\ninjected=x', '3.24.238.3'):
            self.env['GITHUB_REF'] = 'refs/tags/' + tag
            with self.subTest(tag=tag), self.assertRaises(ValueError):
                self.resolve()

    def test_environment_values_cannot_inject_outputs(self):
        for key, value in [('GITHUB_SHA', 'a' * 39), ('GITHUB_SHA', 'a' * 40 + '\n'), ('GITHUB_RUN_ID', '1\nextra=x'), ('GITHUB_RUN_ATTEMPT', '0'), ('GITHUB_RUN_ID', '01')]:
            env = self.env.copy()
            self.env[key] = value
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                self.resolve()
            self.env = env

    def test_write_only_on_change(self):
        output = self.root / 'generated' / 'Version.generated.h'
        VERSION.write_changed(output, VERSION.header(self.resolve()))
        first = output.stat().st_mtime_ns
        VERSION.write_changed(output, VERSION.header(self.resolve()))
        self.assertEqual(output.stat().st_mtime_ns, first)

    def test_cli_outputs_and_fail_closed(self):
        self.resolve()
        output = self.root / 'metadata.json'
        generated = self.root / 'Version.generated.h'
        github = self.root / 'github-output'
        env = {key: value for key, value in os.environ.items() if not key.startswith('GITHUB_')}
        env.update(self.env)
        command = [sys.executable, str(ROOT / 'scripts/release_version.py'),
                   '--repo-root', str(self.root), '--output-json', str(output),
                   '--header', str(generated), '--github-output', str(github)]
        subprocess.run(command, env=env, check=True, capture_output=True)
        self.assertEqual(json.loads(output.read_text()), self.resolve())
        self.assertIn('is_prerelease=true\n', github.read_text())
        self.assertEqual(generated.read_text(), VERSION.header(self.resolve()))
        before = output.read_bytes()
        env['GITHUB_REF'] = 'refs/tags/v3.24.238.3\ninjected=true'
        result = subprocess.run(command, env=env, capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(output.read_bytes(), before)

    def test_project_resource_wiring(self):
        ns = {'m': 'http://schemas.microsoft.com/developer/msbuild/2003'}
        project = ET.parse(ROOT / 'CP_Main.vcxproj')
        target = project.find("m:Target[@Name='GenerateDittoVersion']", ns)
        self.assertEqual(target.attrib['BeforeTargets'], 'ResourceCompile')
        self.assertIn('version.json', target.attrib['Inputs'])
        self.assertIn('release_version.py', target.attrib['Inputs'])
        self.assertEqual(target.attrib['Outputs'], '$(DittoVersionHeader)')
        header = project.find(".//m:ClInclude[@Include='$(DittoVersionHeader)']", ns)
        self.assertIsNotNone(header)
        for group in project.findall('m:ItemDefinitionGroup', ns):
            if '|x64' in group.attrib.get('Condition', ''):
                self.assertEqual(group.find('m:Link/m:OutputFile', ns).text, '$(OutDir)$(TargetName)$(TargetExt)')
        rc = (ROOT / 'CP_Main.rc').read_text()
        self.assertIn('#include "Version.generated.h"', rc)
        self.assertIn('VALUE "OriginalFilename", "Ditto.exe"', rc)
        self.assertNotIn('3.24.238.2', rc)


if __name__ == '__main__':
    unittest.main()
