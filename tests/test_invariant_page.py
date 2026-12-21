"""Seeded page determinism and script-tag closure. Fixtures are synthetic."""
import tempfile
import unittest

from tests.invariant_page import check_direct, check_pipe, closed_pages, page_payloads
from tests.invariant_rows import seeded


class InvariantPageTest(unittest.TestCase):
    def test_page_is_deterministic_and_closed(self):
        payloads = page_payloads(seeded())
        dest = tempfile.mkdtemp(prefix="wnac-inv-")
        html, pipe = closed_pages(dest, payloads)
        check_direct(html, payloads)
        check_pipe(pipe, payloads[0])
