"""The comment gate rejects ordinary notes and accepts shebangs, URLs, and strings."""
import importlib.util
import io
import os
import tempfile
import unittest
from contextlib import redirect_stderr

from tests.support import ROOT


def load_checker():
    path = os.path.join(ROOT, "scripts", "check_no_comments.py")
    spec = importlib.util.spec_from_file_location("wnac_comments", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("comment checker missing")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class CommentGateTest(unittest.TestCase):
    def setUp(self):
        self.checker = load_checker()
        self.dest = tempfile.mkdtemp(prefix="wnac-cmt-")

    def write(self, text):
        with open(os.path.join(self.dest, "sample.py"), "w") as handle:
            handle.write(text)

    def gate(self, root=None):
        err = io.StringIO()
        with redirect_stderr(err):
            code = self.checker.main() if root is None else self.checker.main(root)
        return code, err.getvalue()

    def test_repo_passes(self):
        code, err = self.gate()
        assert code == 0
        assert err == ""

    def test_plain_comment_fails(self):
        self.write("value = 1\n# note\n")
        code, err = self.gate(self.dest)
        assert code == 1
        assert "comment is not a shebang or a URL" in err

    def test_url_comment_passes(self):
        self.write("value = 1  # see https://example.com/spec\n")
        code, err = self.gate(self.dest)
        assert code == 0
        assert err == ""

    def test_shebang_passes(self):
        self.write("#!/usr/bin/env python3\nvalue = 1\n")
        code, err = self.gate(self.dest)
        assert code == 0
        assert err == ""

    def test_hash_inside_a_string_passes(self):
        self.write('css = """\n#app{color:red}\n"""\n')
        code, err = self.gate(self.dest)
        assert code == 0
        assert err == ""

    def test_syntax_error_fails(self):
        self.write("def (\n")
        code, err = self.gate(self.dest)
        assert code == 1
        assert "SyntaxError" in err
