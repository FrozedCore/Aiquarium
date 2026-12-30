import support  # noqa: F401  (puts src/ on sys.path)

import io
import unittest
from contextlib import redirect_stdout

import aiquarium
from aiquarium import cli


class ScaffoldTests(unittest.TestCase):
    def test_version_is_exposed(self):
        self.assertEqual(aiquarium.__version__, "0.1.0")

    def test_no_command_prints_help(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = cli.main([])
        self.assertEqual(code, 0)
        self.assertIn("aiquarium", buf.getvalue())
        self.assertIn("usage", buf.getvalue().lower())

    def test_version_flag_exits_zero(self):
        buf = io.StringIO()
        with redirect_stdout(buf), self.assertRaises(SystemExit) as ctx:
            cli.main(["--version"])
        self.assertEqual(ctx.exception.code, 0)
        self.assertIn("aiquarium 0.1.0", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
