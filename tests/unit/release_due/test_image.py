import unittest
from pathlib import Path
from unittest.mock import patch

from release_due import image


def match(id, name="openssl", severity="High"):
    return {
        "vulnerability": {"id": id, "severity": severity},
        "artifact": {"name": name, "version": "1"},
    }


class BaseImagesTest(unittest.TestCase):
    def test_leaves_out_scratch_and_other_stages(self):
        dockerfile = (
            "FROM --platform=linux/amd64 node:26@sha256:a AS build\n"
            "FROM scratch AS empty\nFROM build\nfrom python:3.15\n"
        )
        self.assertEqual(image.base_images(dockerfile), ["node:26@sha256:a", "python:3.15"])


class FixedSinceReleaseTest(unittest.TestCase):
    def test_reports_serious_findings_only_the_release_has(self):
        scans = {
            ("app:1.0.0", True): [
                match("A"),
                match("B"),
                match("C", severity="Medium"),
                match("A"),
            ],
            ("app:main", False): [match("B")],
        }
        with (
            patch.object(image, "_grype"),
            patch.object(image, "_scan", lambda name, config, only_fixed: scans[name, only_fixed]),
        ):
            found = image.fixed_since_release("app", "1.0.0", "main", Path())
        self.assertEqual([advisory.id for advisory in found], ["A"])
