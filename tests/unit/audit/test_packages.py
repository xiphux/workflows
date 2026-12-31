import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from audit import packages


def pnpm_report(*findings, severity="high", ghsa="GHSA-a"):
    return {
        "advisories": {
            "1": {
                "id": 1,
                "github_advisory_id": ghsa,
                "severity": severity,
                "module_name": "lib",
                "title": "Bad",
                "findings": list(findings),
            }
        }
    }


class ReadPnpmTest(unittest.TestCase):
    def test_tells_what_ships_from_what_does_not(self):
        findings = [{"dev": True, "paths": ["a>lib"]}, {"dev": False, "paths": ["z>lib"]}]
        advisory = packages.read_pnpm(pnpm_report(*findings))["GHSA-a"]
        self.assertEqual(advisory.paths, ["z>lib", "a>lib"])
        self.assertEqual(advisory.shipped, {"z>lib"})

    def test_ignores_what_is_not_severe(self):
        self.assertEqual(packages.read_pnpm(pnpm_report({"paths": []}, severity="moderate")), {})

    def test_keeps_a_finding_without_a_path_or_a_ghsa(self):
        advisory = packages.read_pnpm(pnpm_report({"paths": []}, ghsa=None))["npm-1"]
        self.assertEqual(advisory.paths, ["(no path reported)"])


class ReadNpmTest(unittest.TestCase):
    def test_reads_each_advisory_at_its_own_severity(self):
        def via(id, severity):
            url = f"https://github.com/advisories/{id}"
            return {"source": 1, "name": "lib", "title": "Bad", "url": url, "severity": severity}

        report = {
            "vulnerabilities": {
                "lib": {"via": [via("GHSA-a", "high"), via("GHSA-b", "low")], "nodes": ["lib"]},
                "app": {"via": ["lib"], "nodes": ["app"]},
            }
        }
        self.assertEqual(list(packages.read_npm(report)), ["GHSA-a"])


class AuditTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.project = self.root / "app"
        self.project.mkdir()

    def audit(self, output, tool="pnpm", **options):
        """Audits with a tool that answers with this, and returns how it was run."""
        result = subprocess.CompletedProcess([], 1, stdout=output, stderr="")
        with patch.object(packages.subprocess, "run", return_value=result) as run:
            found = packages.audit(
                self.project, self.root, tool, **{"production_only": False, **options}
            )
        return found, run.call_args

    def test_reads_a_report_after_warnings(self):
        found, _ = self.audit(
            "WARN no value for ${TOKEN}\n" + json.dumps(pnpm_report({"paths": ["lib"]}))
        )
        self.assertEqual(list(found), ["GHSA-a"])

    def test_fails_without_a_report(self):
        for output in ("", "ERR", '{"error": {"code": "ENOAUDIT"}}', '{"advisories": null}'):
            with self.subTest(output), self.assertRaisesRegex(RuntimeError, "no report"):
                self.audit(output)

    def test_drops_settings_from_the_environment(self):
        settings = {"npm_config_omit": "dev", "HTTPS_PROXY": "x", "NODE_ENV": "production"}
        settings |= {"GITHUB_TOKEN": "x", "NODE_AUTH_TOKEN": "x"}
        with patch.dict(packages.os.environ, {**settings, "KEPT": "1"}):
            _, call = self.audit('{"advisories": {}}')
        self.assertFalse(settings.keys() & call.kwargs["env"].keys())
        self.assertIn("KEPT", call.kwargs["env"])

    def test_leaves_out_development_dependencies_only_if_asked(self):
        for tool, report, omit, include in (
            ("pnpm", '{"advisories": {}}', "--prod", None),
            ("npm", '{"vulnerabilities": {}}', "--omit=dev", "--include=dev"),
        ):
            with self.subTest(tool):
                self.assertNotIn(omit, self.audit(report, tool)[1].args[0])
                command = self.audit(report, tool, production_only=True)[1].args[0]
                self.assertIn(omit, command)
                self.assertNotIn(include, command)

    def test_refuses_an_npmrc_that_routes_the_audit(self):
        for directory in (self.root, self.project):
            for setting in (
                "https-proxy=http://x",
                " cafile = x",
                "ca[]=x",
                '"proxy"=x',
                "strict-ssl=false",
            ):
                with self.subTest(setting, directory=directory.name):
                    npmrc = directory / ".npmrc"
                    npmrc.write_text(f"save-exact=true\n{setting}\n")
                    with self.assertRaisesRegex(RuntimeError, r"\.npmrc sets"):
                        self.audit('{"advisories": {}}')
                    npmrc.unlink()

    def test_refuses_a_workspace_that_routes_the_audit(self):
        workspace = self.root / "pnpm-workspace.yaml"
        for setting in ("httpsProxy: http://x", "'strict-ssl': false", "ca:\n  - x"):
            with self.subTest(setting):
                workspace.write_text(f"packages: [app]\n{setting}\n")
                with self.assertRaisesRegex(RuntimeError, "workspace.yaml sets"):
                    self.audit('{"advisories": {}}')
        workspace.write_text("catalog:\n  proxy: ^1.0.0\n")
        self.audit('{"advisories": {}}')

    def test_needs_exactly_one_lockfile(self):
        with self.assertRaises(ValueError):
            packages.find_tool(self.project)
        (self.project / "package-lock.json").touch()
        self.assertEqual(packages.find_tool(self.project), "npm")
        (self.project / "pnpm-lock.yaml").touch()
        with self.assertRaises(ValueError):
            packages.find_tool(self.project)
