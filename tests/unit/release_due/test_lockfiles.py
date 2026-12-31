import unittest

from release_due.lockfiles import (
    cargo_declared,
    cargo_shipped,
    pnpm_declared,
    pnpm_shipped,
    uv_declared,
    uv_shipped,
)

CARGO_TOML = """
[package]
name = "app"
[dependencies]
direct = "1"
renamed = { package = "real", version = "1" }
[target.'cfg(unix)'.dependencies]
unix = "1"
[dev-dependencies]
tool = "1"
"""
CARGO_LOCK = """
[[package]]
name = "app"
version = "0.1.0"
dependencies = ["direct", "real", "tool", "unix"]
[[package]]
name = "direct"
version = "1.0.0"
dependencies = ["shared 2.0.0"]
[[package]]
name = "real"
version = "1.1.0"
[[package]]
name = "shared"
version = "1.0.0"
[[package]]
name = "shared"
version = "2.0.0"
dependencies = ["direct"]
[[package]]
name = "tool"
version = "3.0.0"
dependencies = ["shared 1.0.0"]
[[package]]
name = "unix"
version = "4.0.0"
"""

UV_LOCK = """
[[package]]
name = "app"
version = "0.1.0"
source = { editable = "." }
dependencies = [{ name = "server", extra = ["fast"] }]
[package.dev-dependencies]
dev = [{ name = "tool" }]
[[package]]
name = "server"
version = "1.0.0"
source = { registry = "x" }
dependencies = [{ name = "base" }]
[package.optional-dependencies]
fast = [{ name = "loop" }]
slow = [{ name = "unused" }]
[[package]]
name = "base"
version = "1.0.0"
source = { registry = "x" }
[[package]]
name = "loop"
version = "2.0.0"
source = { registry = "x" }
[[package]]
name = "unused"
version = "1.0.0"
source = { registry = "x" }
[[package]]
name = "tool"
version = "1.0.0"
source = { registry = "x" }
"""

PNPM_LOCK = """---
lockfileVersion: '9.0'

importers:

  .:
    packageManagerDependencies:
      pnpm:
        specifier: 12.0.0
        version: 12.0.0

snapshots:

  pnpm@12.0.0: {}

---
lockfileVersion: '9.0'

importers:

  .:
    dependencies:
      '@scope/direct':
        specifier: ^1.0.0
        version: 1.0.0(peer@1.0.0)
    devDependencies:
      inlined:
        specifier: ^1.0.0
        version: 1.5.0
      tool:
        specifier: ^1.0.0
        version: 1.0.0

packages:

  '@scope/direct@1.0.0':
    resolution: {integrity: sha512-abc==}
    engines: {node: '>=18'}

snapshots:

  '@scope/direct@1.0.0(peer@1.0.0)':
    dependencies:
      alias: real@2.0.0
      peer: 1.0.0
    optionalDependencies:
      native: 3.0.0
    transitivePeerDependencies:
      - tool

  inlined@1.5.0: {}

  native@3.0.0:
    optional: true

  peer@1.0.0: {}

  real@2.0.0: {}

  tool@1.0.0: {}
"""


class CargoTest(unittest.TestCase):
    def test_follows_runtime_dependencies_only(self):
        self.assertEqual(
            cargo_shipped(CARGO_LOCK, CARGO_TOML, []),
            {("direct", "1.0.0"), ("real", "1.1.0"), ("shared", "2.0.0"), ("unix", "4.0.0")},
        )

    def test_declares_every_direct_dependency(self):
        self.assertEqual(cargo_declared(CARGO_LOCK, CARGO_TOML), {"direct", "real", "tool", "unix"})

    def test_refuses_a_workspace(self):
        with self.assertRaisesRegex(ValueError, "workspaces"):
            cargo_shipped(CARGO_LOCK, "[workspace]", [])


class UvTest(unittest.TestCase):
    def test_follows_requested_extras_and_leaves_out_groups(self):
        self.assertEqual(
            uv_shipped(UV_LOCK, "", []),
            {("server", "1.0.0"), ("base", "1.0.0"), ("loop", "2.0.0")},
        )

    def test_declares_every_direct_dependency(self):
        self.assertEqual(uv_declared(UV_LOCK, ""), {"server", "tool"})

    def test_includes_a_bundled_development_dependency(self):
        self.assertIn(("tool", "1.0.0"), uv_shipped(UV_LOCK, "", ["tool"]))


class PnpmTest(unittest.TestCase):
    SHIPPED = frozenset(
        {("@scope/direct", "1.0.0"), ("peer", "1.0.0"), ("real", "2.0.0"), ("native", "3.0.0")}
    )

    def test_reads_the_project_document_and_resolves_aliases_and_peers(self):
        self.assertEqual(pnpm_shipped(PNPM_LOCK, "", []), self.SHIPPED)

    def test_includes_a_bundled_development_dependency(self):
        self.assertEqual(
            pnpm_shipped(PNPM_LOCK, "", ["inlined"]), self.SHIPPED | {("inlined", "1.5.0")}
        )

    def test_declares_every_direct_dependency(self):
        self.assertEqual(pnpm_declared(PNPM_LOCK, ""), {"@scope/direct", "inlined", "tool"})

    def test_ignores_a_bundled_name_it_does_not_have_yet(self):
        self.assertEqual(pnpm_shipped(PNPM_LOCK, "", ["later"]), self.SHIPPED)

    def test_leaves_out_build_tools_that_bundled_packages_have_as_peers(self):
        lock = """lockfileVersion: '9.0'

importers:

  .:
    dependencies:
      server:
        specifier: ^1.0.0
        version: 1.0.0(checker@1.0.0)
    devDependencies:
      bundler:
        specifier: ^1.0.0
        version: 1.0.0
      checker:
        specifier: ^1.0.0
        version: 1.0.0
      framework:
        specifier: ^1.0.0
        version: 1.0.0(bundler@1.0.0)(checker@1.0.0)(schema@1.0.0)
      helper:
        specifier: ^1.0.0
        version: 1.0.0(bundler@1.0.0)

packages:

  framework@1.0.0:
    resolution: {integrity: sha512-abc==}
    peerDependencies:
      bundler: ^1.0.0 || ^2.0.0
      checker: ^1.0.0
      schema: ^1.0.0

  helper@1.0.0:
    resolution: {integrity: sha512-abc==}
    peerDependencies:
      bundler: ^1.0.0

  server@1.0.0:
    resolution: {integrity: sha512-abc==}
    peerDependencies:
      checker: ^1.0.0

snapshots:

  bundler@1.0.0:
    dependencies:
      minifier: 1.0.0

  checker@1.0.0: {}

  framework@1.0.0(bundler@1.0.0)(checker@1.0.0)(schema@1.0.0):
    dependencies:
      bundler: 1.0.0
      checker: 1.0.0
      helper: 1.0.0(bundler@1.0.0)
      schema: 1.0.0

  helper@1.0.0(bundler@1.0.0):
    dependencies:
      bundler: 1.0.0

  minifier@1.0.0: {}

  schema@1.0.0: {}

  server@1.0.0(checker@1.0.0):
    dependencies:
      checker: 1.0.0
"""

        def names(*bundled):
            return {name for name, _ in pnpm_shipped(lock, "", list(bundled))}

        # checker stays only because the server's install brings it.
        self.assertEqual(names("framework"), {"checker", "framework", "helper", "schema", "server"})
        self.assertLessEqual({"bundler", "minifier"}, names("framework", "bundler"))

    def test_reads_git_dependencies_and_long_keys(self):
        lock = """lockfileVersion: '9.0'

importers:

  .:
    dependencies:
      forked:
        specifier: github:o/forked
        version: git+https://git@github.com:o/forked.git#abc
      long:
        specifier: ^1.0.0
        version: 1.0.0(peer@1.0.0)
    devDependencies:
      tool:
        specifier: github:o/tool
        version: https://codeload.github.com/o/tool/tar.gz/abc

snapshots:

  forked@git+https://git@github.com:o/forked.git#abc:
    dependencies:
      shipped: 1.0.0

  shipped@1.0.0: {}

  tool@https://codeload.github.com/o/tool/tar.gz/abc:
    dependencies:
      unshipped: 1.0.0

  unshipped@1.0.0: {}

  ? long@1.0.0(peer@1.0.0)
  : dependencies:
      peer: 1.0.0

  peer@1.0.0: {}
"""
        self.assertEqual(
            pnpm_shipped(lock, "", []),
            {
                ("forked", "git+https://git@github.com:o/forked.git#abc"),
                ("long", "1.0.0"),
                ("peer", "1.0.0"),
                ("shipped", "1.0.0"),
            },
        )

    def test_refuses_a_workspace(self):
        linked = PNPM_LOCK.replace("version: 1.5.0", "version: link:../inlined")
        with self.assertRaisesRegex(ValueError, "workspace"):
            pnpm_shipped(linked, "", ["inlined"])
        self.assertEqual(pnpm_shipped(linked, "", []), self.SHIPPED)

        nested = "lockfileVersion: '9.0'\n\nimporters:\n\n  .: {}\n\n  packages/app: {}\n"
        with self.assertRaisesRegex(ValueError, "workspace"):
            pnpm_shipped(nested, "", [])

    def test_accepts_other_packages_beside_a_root_that_ships_only_bundled_code(self):
        lock = """lockfileVersion: '9.0'

importers:

  .:
    devDependencies:
      inlined:
        specifier: ^1.0.0
        version: 1.5.0

  packages/app: {}

snapshots:

  inlined@1.5.0: {}
"""
        self.assertEqual(pnpm_shipped(lock, "", ["inlined"]), {("inlined", "1.5.0")})

    def test_refuses_another_lockfile_version(self):
        with self.assertRaisesRegex(ValueError, "version"):
            pnpm_shipped("lockfileVersion: '10.0'\n", "", [])
