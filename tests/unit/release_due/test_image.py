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

    def test_resolves_arguments(self):
        dockerfile = (
            'ARG NODE=26 BASE="alpine"\nARG TAG=$NODE-${BASE}\n'
            "FROM --platform=$BUILDPLATFORM node:${TAG} AS build\nFROM python:${PY:-3.15}\n"
        )
        self.assertEqual(image.base_images(dockerfile), ["node:26-alpine", "python:3.15"])

    def test_refuses_an_argument_without_a_default(self):
        with self.assertRaisesRegex(ValueError, "TAG"):
            image.base_images("ARG TAG\nFROM node:$TAG\n")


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
