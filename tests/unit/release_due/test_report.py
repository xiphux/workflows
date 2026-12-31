import json
from unittest.mock import patch

from release_due import report as report_module
from release_due.advisories import Advisory
from release_due.git import Repo
from release_due.report import Config, build
from tests.repository import NOW, RepositoryTest


def manifest(jose, vitest="^5.0.0"):
    package = {"dependencies": {"jose": jose}, "devDependencies": {"vitest": vitest}}
    return {"package.json": json.dumps(package)}


class LibraryReportTest(RepositoryTest):
    def build(self, **config):
        return build(Repo(self.root), Config(kind="library", **config), NOW)

    def test_a_published_range_is_due_once_it_has_waited(self):
        self.commit(manifest("^6.0.0"), 90, tag="v1.0.0")
        self.commit(manifest("^7.0.0"), 40)
        report = self.build()
        self.assertTrue(report.due)
        self.assertEqual(report.changes, ["`dependencies jose` `^6.0.0` → `^7.0.0`"])

    def test_a_recent_change_is_not_due(self):
        self.commit(manifest("^6.0.0"), 90, tag="v1.0.0")
        self.commit(manifest("^7.0.0"), 10)
        self.assertFalse(self.build().due)

    def test_a_reverted_change_is_not_due(self):
        self.commit(manifest("^6.0.0"), 90, tag="v1.0.0")
        self.commit(manifest("^7.0.0"), 40)
        self.commit(manifest("^6.0.0"), 5)
        self.assertFalse(self.build().due)

    def test_an_old_reverted_change_does_not_make_a_new_one_due(self):
        original = {**manifest("^6.0.0"), "a/f": "1"}
        self.commit(original, 90, tag="v1.0.0")
        self.commit(manifest("^7.0.0"), 40)
        self.commit({**original, "a/f": "2"}, 5)
        self.assertFalse(self.build(paths=["a"]).due)

    def test_development_dependencies_do_not_count(self):
        self.commit(manifest("^6.0.0"), 90, tag="v1.0.0")
        self.commit(manifest("^6.0.0", vitest="^6.0.0"), 40)
        self.assertFalse(self.build().due)

    def test_a_shipped_path_counts(self):
        self.commit({**manifest("^6.0.0"), "template/a": "1"}, 90, tag="v1.0.0")
        self.commit({"template/a": "2"}, 40)
        self.assertEqual(self.build(paths=["template"]).changes, ["`template` changed"])

    def test_changelog_entries_count_once_they_have_waited(self):
        self.commit({**manifest("^6.0.0"), "CHANGELOG.md": "## Unreleased\n"}, 90, tag="v1.0.0")
        self.commit({"CHANGELOG.md": "## Unreleased\n\n- New\n"}, 40)
        self.assertTrue(self.build().changelog_waiting)

    def test_refuses_a_path_or_manifest_that_never_existed(self):
        self.commit(manifest("^6.0.0"), 90, tag="v1.0.0")
        self.commit({}, 40)
        for config in ({"paths": ["templte"]}, {"manifests": ["pakage.json"]}):
            with self.subTest(config), self.assertRaisesRegex(ValueError, "neither"):
                self.build(**config)

    def test_accepts_a_path_added_or_removed_since_the_release(self):
        self.commit({**manifest("^6.0.0"), "old/a": "1"}, 90, tag="v1.0.0")
        self.git("rm", "-q", "-r", "old")
        self.commit({"new/a": "1"}, 40)
        changes = self.build(paths=["old", "new"]).changes
        self.assertEqual(changes, ["`new` changed", "`old` changed"])

    def test_no_release_yet(self):
        self.commit(manifest("^6.0.0"), 90)
        self.assertIsNone(self.build())

    def test_a_release_of_the_latest_commit_needs_no_image(self):
        self.commit({"Dockerfile": "FROM scratch\n"}, 1, tag="v1.0.0")
        self.assertFalse(build(Repo(self.root), Config(kind="image"), NOW).due)

    def test_refuses_an_unknown_kind(self):
        with self.assertRaisesRegex(ValueError, "kind"):
            build(Repo(self.root), Config(kind="website"), NOW)


def cargo(*dependencies, tools=()):
    """Cargo.toml and Cargo.lock for an app, every package at version 1.0.0."""
    names = [*dependencies, *tools]
    toml = '[package]\nname = "app"\n[dependencies]\n'
    toml += "".join(f'{name} = "1"\n' for name in dependencies)
    toml += "[dev-dependencies]\n" + "".join(f'{name} = "1"\n' for name in tools)
    lock = f'[[package]]\nname = "app"\nversion = "0.1.0"\ndependencies = {json.dumps(names)}\n'
    lock += "".join(
        f'[[package]]\nname = "{name}"\nversion = "1.0.0"\nsource = "x"\n' for name in names
    )
    return {"Cargo.toml": toml, "Cargo.lock": lock}


def pnpm(**development):
    """A pnpm lockfile for an app that has only development dependencies."""
    lock = "lockfileVersion: '9.0'\n\nimporters:\n\n  .:\n    devDependencies:\n"
    for name, version in development.items():
        lock += f"      {name}:\n        specifier: ^1.0.0\n        version: {version}\n"
    lock += "\nsnapshots:\n"
    lock += "".join(f"\n  {name}@{version}: {{}}\n" for name, version in development.items())
    return {"pnpm-lock.yaml": lock}


class BinaryReportTest(RepositoryTest):
    def build(self, **config):
        with patch.object(report_module.advisories, "fixed_since_release", return_value=[]):
            return build(Repo(self.root), Config(kind="binary", **config), NOW)

    def test_refuses_a_project_without_a_lockfile(self):
        self.commit({"README.md": "1"}, 90, tag="v1.0.0")
        self.commit({}, 40)
        with self.assertRaisesRegex(ValueError, "Cargo.lock"):
            self.build()

    def test_refuses_an_unknown_bundled_name(self):
        self.commit(cargo("lib", tools=["tool"]), 90, tag="v1.0.0")
        self.commit({}, 40)
        self.assertFalse(self.build(bundled=["tool"]).due)
        with self.assertRaisesRegex(ValueError, "typo"):
            self.build(bundled=["typo"])

    def test_a_package_bundled_since_the_release_counts_as_added(self):
        self.commit(pnpm(tool="1.0.0"), 90, tag="v1.0.0")
        self.commit(pnpm(tool="1.0.0", inlined="1.5.0"), 40)
        self.assertEqual(self.build(bundled=["inlined"]).changes, ["`inlined` `1.5.0` added"])


class ImageReportTest(RepositoryTest):
    def test_lists_a_finding_of_both_checks_once(self):
        lock = '[[package]]\nname = "app"\nversion = "1"\nsource = { editable = "." }\n'
        self.commit({"Dockerfile": "FROM scratch\n", "uv.lock": lock}, 5, tag="v1.0.0")
        self.commit({}, 1)
        locked = [Advisory("GHSA", "ws", "1", "HIGH", {"GHSA", "CVE"})]
        scanned = [Advisory("CVE", "ws", "1", "HIGH"), Advisory("CVE", "node", "1", "HIGH")]
        with (
            patch.object(report_module.advisories, "fixed_since_release", return_value=locked),
            patch.object(report_module.image, "fixed_since_release", return_value=scanned),
        ):
            found = build(Repo(self.root), Config(kind="image"), NOW).urgent
        self.assertEqual([(a.id, a.package) for a in found], [("GHSA", "ws"), ("CVE", "node")])
