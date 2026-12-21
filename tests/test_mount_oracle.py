"""Dashboard edges that used to throw or render markup as HTML."""
import tempfile
import unittest

from tests.support import render_at, run_probe, sample_data, sample_ins


class MountOracleTest(unittest.TestCase):
    def setUp(self):
        self.dest = tempfile.mkdtemp(prefix="wnac-mount-")

    def test_empty_spend_line_still_mounts(self):
        ins = sample_ins()
        ins["monthly_line"] = {"points": []}
        report = self.probe(sample_data(), ins)
        assert report["mountError"] is False
        assert report["strokes"] == []

    def test_missing_paydown_still_mounts(self):
        ins = sample_ins()
        ins["paydown"] = None
        report = self.probe(sample_data(), ins)
        assert report["mountError"] is False
        assert any("No pay-down goal" in block for block in report["hero"])

    def test_zero_flex_still_mounts(self):
        ins = sample_ins()
        ins["budget"]["flex_cents"] = 0
        ins["budget"]["spent_cents"] = 0
        ins["budget"]["final_delta_cents"] = 0
        report = self.probe(sample_data(), ins)
        assert report["mountError"] is False

    def test_account_and_payee_markup_stays_text(self):
        data = sample_data()
        data["accounts"][0]["name"] = "<b>Bank</b>"
        ins = sample_ins()
        ins["recent"][0]["payee"] = "<i>Cafe</i>"
        report = self.probe(data, ins)
        assert report["accounts"][0]["name"] == "<b>Bank</b>"
        assert "<i>Cafe</i>" in report["recent"][0]["text"]

    def probe(self, data, ins):
        html, _stale = render_at(self.dest, {"data": data, "ins": ins})
        return run_probe(html)
