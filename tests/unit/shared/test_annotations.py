import io
import unittest
from contextlib import redirect_stdout

from shared.annotations import annotate


class AnnotateTest(unittest.TestCase):
    def annotate(self, *args):
        with redirect_stdout(io.StringIO()) as output:
            annotate(*args)
        return output.getvalue()

    def test_escapes_what_github_would_read_as_its_own(self):
        self.assertEqual(self.annotate("error", "T", "5%\r\n::"), "::error title=T::5%25%0D%0A::\n")

    def test_points_at_a_line(self):
        self.assertEqual(
            self.annotate("error", "T", "x", "A.md", 3), "::error file=A.md,line=3,title=T::x\n"
        )
