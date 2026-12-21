"""Parsing invariants for categories, journal markdown, and embedded JSON."""
import random
import tempfile
import unittest

from brain import categorize_and_narrate, categorize_one
from render_md import md2html
from tests.support import render_at, sample_data, sample_ins, script_value

TAGS = ("<p>", "</p>", "<strong>", "</strong>", "<code>", "</code>", "<h4>", "</h4>",
        "<blockquote>", "</blockquote>", "<hr>", "<ul>", "</ul>", "<li>", "</li>")


class ParseOracleTest(unittest.TestCase):
    def setUp(self):
        self.dest = tempfile.mkdtemp(prefix="wnac-parse-")

    def test_keywords_stay_on_their_categories(self):
        expect = {"Starting Balance": "Starting Balance", "Late Fee": "Fees", "Cafe Nero": "Coffee",
                  "Disney+": "Entertainment", "Grocery Mart": "Groceries", "Pizza Place": "Dining",
                  "Transfer out": "Transfer"}
        for payee, category in expect.items():
            assert categorize_one(payee)["category"] == category
        assert categorize_one("Cafe Nero") == categorize_one("cafe nero")
        assert categorize_one(None)["category"] is None
        assert categorize_one(12)["category"] is None

    def test_category_fuzz_is_deterministic(self):
        rng = random.Random(3)
        alphabet = "abcXYZ $/+|-\n\t"
        data = {"transactions": []}
        for index in range(40):
            payee = "".join(rng.choice(alphabet) for _ in range(rng.randint(0, 24)))
            assert categorize_one(payee) == categorize_one(payee)
            data["transactions"].append({"id": f"t{index}", "payee": payee})
        assert categorize_and_narrate(data) == categorize_and_narrate(data)

    def test_markdown_fuzz_stays_escaped(self):
        rng = random.Random(4)
        alphabet = "abc*`-#>[]<>&\n "
        for _ in range(80):
            text = "".join(rng.choice(alphabet) for _ in range(rng.randint(0, 50)))
            html = md2html(text)
            assert html == md2html(text)
            assert not leaked(html)

    def test_heading_at_start_of_file_is_kept(self):
        text = "## 2026-04-01 — Opened\n\nhello & <b>\n"
        html, _stale = render_at(self.dest, {"data": sample_data(), "ins": sample_ins(), "journal": text})
        found = script_value(html, "const JOURNAL = ")
        assert found[0]["date"] == "2026-04-01"
        assert found[0]["title"] == "Opened"
        assert "hello" in found[0]["html"]
        assert "&amp;" in found[0]["html"]
        assert "<b>" not in found[0]["html"]

    def test_line_separators_stay_inside_json(self):
        data = sample_data()
        data["transactions"][0]["payee"] = "Cafe\u2028next"
        ins = sample_ins()
        ins["narrative"] = "Note\u2029end"
        html, _stale = render_at(self.dest, {"data": data, "ins": ins})
        assert "\u2028" not in html
        assert "\u2029" not in html
        decoded = script_value(html, "const DATA = ")
        assert decoded["transactions"][0]["payee"] == "Cafe\u2028next"
        assert script_value(html, "const INS = ")["narrative"] == "Note\u2029end"

    def test_script_close_stays_inside_json(self):
        data = sample_data()
        data["transactions"][0]["payee"] = "</script><b>Pwn</b>"
        html, _stale = render_at(self.dest, {"data": data, "ins": sample_ins()})
        assert html.count("</script>") == 1
        assert "\\u003c/script" in html
        decoded = script_value(html, "const DATA = ")
        assert decoded["transactions"][0]["payee"] == "</script><b>Pwn</b>"


def leaked(html):
    for tag in TAGS:
        html = html.replace(tag, "")
    return "<" in html
