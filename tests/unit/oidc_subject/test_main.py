import base64
import json
import unittest

from oidc_subject.main import claims


class ClaimsTest(unittest.TestCase):
    def test_reads_a_payload_of_any_length(self):
        for length in range(4):
            with self.subTest(length=length):
                # ">>>" and "???" encode to the characters that differ in a URL.
                expected = {"sub": ">>>???" + "x" * length}
                encoded = base64.urlsafe_b64encode(json.dumps(expected).encode()).decode()
                self.assertEqual(claims(f"header.{encoded.rstrip('=')}.signature"), expected)
