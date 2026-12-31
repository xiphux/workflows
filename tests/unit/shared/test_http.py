import http.client
import io
import unittest
import urllib.error
from unittest.mock import patch

from shared import http as subject


class RequestTest(unittest.TestCase):
    def attempts(self, failure, body=None):
        """How often a request is sent when it always fails, by status or error."""
        error = failure
        if isinstance(failure, int):
            error = urllib.error.HTTPError("https://x", failure, "", {}, io.BytesIO())
        with (
            patch.object(subject.urllib.request, "urlopen", side_effect=error) as send,
            patch.object(subject.time, "sleep"),
            self.assertRaises(type(error)),
        ):
            subject.request("https://x", body)
        return send.call_count

    def test_retries_a_read_the_server_failed(self):
        self.assertEqual(self.attempts(502), subject.ATTEMPTS)

    def test_retries_a_dropped_connection_unless_writing(self):
        for error in (http.client.RemoteDisconnected(), http.client.IncompleteRead(b"")):
            with self.subTest(error):
                self.assertEqual(self.attempts(error), subject.ATTEMPTS)
                self.assertEqual(self.attempts(error, body={}), 1)

    def test_does_not_retry_a_refused_read(self):
        self.assertEqual(self.attempts(404), 1)

    def test_never_repeats_a_write(self):
        self.assertEqual(self.attempts(502, body={}), 1)

    def test_accepts_an_empty_answer(self):
        for answer, expected in ((b"", None), (b"[1]", [1])):
            with (
                self.subTest(answer),
                patch.object(subject.urllib.request, "urlopen", return_value=io.BytesIO(answer)),
            ):
                self.assertEqual(subject.request("https://x"), expected)

    def test_shows_what_the_server_answered(self):
        body = io.BytesIO(b"Resource not accessible")
        error = urllib.error.HTTPError("https://x", 403, "", {}, body)
        with (
            patch.object(subject.urllib.request, "urlopen", side_effect=error),
            self.assertRaises(urllib.error.HTTPError) as raised,
        ):
            subject.request("https://x", {})
        self.assertEqual(
            raised.exception.__notes__, ["POST https://x answered: Resource not accessible"]
        )
