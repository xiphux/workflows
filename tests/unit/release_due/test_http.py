import io
import unittest
import urllib.error
from unittest.mock import patch

from release_due import http


class RequestTest(unittest.TestCase):
    def attempts(self, status, body=None):
        """How often a request is sent when every answer is `status`."""
        error = urllib.error.HTTPError("https://x", status, "", {}, io.BytesIO())
        with (
            patch.object(http.urllib.request, "urlopen", side_effect=error) as send,
            patch.object(http.time, "sleep"),
            self.assertRaises(urllib.error.HTTPError),
        ):
            http.request("https://x", body)
        return send.call_count

    def test_retries_a_read_the_server_failed(self):
        self.assertEqual(self.attempts(502), http.ATTEMPTS)

    def test_does_not_retry_a_refused_read(self):
        self.assertEqual(self.attempts(404), 1)

    def test_never_repeats_a_write(self):
        self.assertEqual(self.attempts(502, body={}), 1)
