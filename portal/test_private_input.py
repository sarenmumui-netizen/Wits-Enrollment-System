from contextlib import nullcontext
from io import StringIO
from unittest.mock import patch

from django.core.management.base import CommandError
from django.test import SimpleTestCase

from portal.private_input import hidden_input


class PrivateInputTests(SimpleTestCase):
    def test_windows_line_endings_preserve_spaces(self):
        stream = StringIO("  example  \r\n  example  \n")
        with patch("portal.private_input.os.name", "nt"), patch("sys.stdin", stream), \
                patch.object(stream, "isatty", return_value=True), \
                patch("portal.private_input._windows_no_echo", return_value=nullcontext()), \
                patch("sys.stderr", new_callable=StringIO) as output:
            for _ in range(2):
                self.assertEqual(hidden_input("Test: "), "  example  ")
            self.assertNotIn("example", output.getvalue())

    def test_windows_cancel_and_eof(self):
        with patch("portal.private_input.os.name", "nt"), patch("sys.stdin") as stream, \
                patch("portal.private_input._windows_no_echo") as mode, patch("sys.stderr", StringIO()):
            stream.readline.side_effect = ["", "\r\n", "\x1a\n", KeyboardInterrupt(), EOFError()]
            for _ in range(5):
                with self.assertRaises(CommandError):
                    hidden_input("Test: ")
            self.assertEqual(mode.return_value.__exit__.call_count, 5)

    def test_no_fallback_to_visible_input(self):
        with patch("sys.stdin", StringIO("example\n")):
            with self.assertRaises(CommandError):
                hidden_input("Test: ")
