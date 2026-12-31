import tempfile
import unittest
from itertools import pairwise
from pathlib import Path

from changelog.versions import VERSION, is_prerelease, manifest_version, precedence


class VersionTest(unittest.TestCase):
    def test_reads_versions_with_or_without_a_v(self):
        for version in ("1.2.3", "v0.0.0", "v1.0.0-alpha.1", "1.0.0-rc-1"):
            with self.subTest(version=version):
                self.assertTrue(VERSION.fullmatch(version))

    def test_refuses_anything_else(self):
        full_width = "\uff11.2.3"
        for version in ("1.2", "v01.2.3", "V1.2.3", "1.2.3-", "1.2.3+build", full_width, "1.2.3\n"):
            with self.subTest(version=version):
                self.assertFalse(VERSION.fullmatch(version))


class IsPrereleaseTest(unittest.TestCase):
    def test_only_a_version_with_a_suffix_is(self):
        self.assertTrue(is_prerelease("v1.0.0-beta.1"))
        self.assertFalse(is_prerelease("v1.0.0"))


class PrecedenceTest(unittest.TestCase):
    def test_sorts_as_semver_does(self):
        ordered = [
            "0.9.10",
            "1.0.0-alpha",
            "1.0.0-alpha.2",
            "1.0.0-alpha.10",
            "1.0.0-alpha.beta",
            "1.0.0-beta",
            "1.0.0",
            "1.0.1-alpha",
            "1.10.0",
        ]
        for older, newer in pairwise(ordered):
            with self.subTest(older=older, newer=newer):
                self.assertLess(precedence(older), precedence(newer))


class ManifestVersionTest(unittest.TestCase):
    def read(self, name, text):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / name
            path.write_text(text)
            return manifest_version(path)

    def test_reads_each_kind(self):
        for name, text in (
            ("package.json", '{"version": "1.2.3"}'),
            ("pyproject.toml", '[project]\nversion = "1.2.3"'),
            ("Cargo.toml", '[package]\nversion = "1.2.3"'),
            ("Cargo.toml", '[workspace.package]\nversion = "1.2.3"'),
        ):
            with self.subTest(text=text):
                self.assertEqual(self.read(name, text), "1.2.3")

    def test_refuses_one_without_a_version(self):
        for name, text in (
            ("package.json", "{}"),
            ("pyproject.toml", '[project]\ndynamic = ["version"]'),
            ("Cargo.toml", "[package]\nversion.workspace = true"),
            ("setup.cfg", "version = 1.2.3"),
        ):
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.read(name, text)
