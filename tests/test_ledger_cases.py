"""Regressions the ledger oracle caught, plus one known-good month."""
import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout

from analyze import main
from ledger import build_insights


class LedgerCaseTest(unittest.TestCase):
    def test_known_month_keeps_its_totals(self):
        data, cfg = known_case()
        rules = [{"match": "example coffee", "category": "Coffee"}]
        out = build_insights(data, cfg, rules)
        assert out["display_month"] == "2026-03"
        assert out["net_worth"]["net_cents"] == 170000
        assert out["budget"]["flex_cents"] == 242000
        assert out["budget"]["spent_cents"] == 4474
        assert out["budget"]["final_delta_cents"] == 237526
        assert out["budget"]["status"] == "under"
        assert out["paydown"]["progress"] == 0.2
        assert [row["cents"] for row in out["spending_by_category"]] == [1800, 1599, 825, 250]
        assert out["needs_review"] == 3
        assert out["categories"]["t6"]["category"] == "Dining"
        assert out["categories"]["t6"]["applied"] is False
        assert out["monthly_line"]["points"][-1]["cum"] == 4474
        assert [row["date"] for row in out["recent"]][0] == "2026-03-10"
        assert "Biggest category: Dining" in out["narrative"]

    def test_cli_report_is_stable(self):
        dest = tempfile.mkdtemp(prefix="wnac-an-")
        data, cfg = known_case()
        dump(dest, "data.json", data)
        dump(dest, "budget.config.json", cfg)
        dump(dest, "overrides.json", {"rules": [{"match": "example coffee", "category": "Coffee"}]})
        first = run_main(dest)
        with open(os.path.join(dest, "insights.json")) as handle:
            saved = handle.read()
        second = run_main(dest)
        with open(os.path.join(dest, "insights.json")) as handle:
            assert handle.read() == saved
        assert first == second
        assert "display_month=2026-03" in first
        assert "spent=$44.74" in first
        assert "needs_review=3/8" in first

    def test_opening_balance_is_not_spending(self):
        data = book([row("open", "2026-01-02", "Opening", "Card", -5000, True),
                     row("cafe", "2026-01-03", "Cafe", "Card", -300, False)])
        out = build_insights(data, plain_cfg(), [])
        assert out["budget"]["spent_cents"] == 300

    def test_malformed_override_is_skipped(self):
        data = book([row("cafe", "2026-01-03", "Cafe", "Checking", -300, False)])
        rules = [{}, {"match": None, "category": "Fees"}, {"match": "cafe", "category": None},
                 {"match": "cafe", "category": ""}, {"match": 3, "category": "Fees"},
                 {"category": "Fees"}, {"match": "cafe", "category": "Travel"}]
        out = build_insights(data, plain_cfg(), rules)
        assert out["categories"]["cafe"]["category"] == "Travel"
        assert out["categories"]["cafe"]["applied"] is True

    def test_blank_override_does_not_win(self):
        data = book([row("cafe", "2026-01-03", "Cafe", "Checking", -300, False)])
        rules = [{"match": "", "category": "Fees"}, {"match": "cafe", "category": "Travel"}]
        out = build_insights(data, plain_cfg(), rules)
        assert out["categories"]["cafe"]["category"] == "Travel"

    def test_override_ignores_match_case(self):
        data = book([row("z", "2026-01-04", "ExampleZap Downtown", "Checking", -100, False)])
        out = build_insights(data, plain_cfg(), [{"match": "ExampleZap", "category": "Travel"}])
        assert out["categories"]["z"]["category"] == "Travel"
        assert out["categories"]["z"]["applied"] is True

    def test_recent_is_newest_first(self):
        data = book([row("a", "2026-01-01", "Cafe", "Checking", -1, False),
                     row("b", "2026-03-01", "Cafe", "Checking", -1, False)])
        out = build_insights(data, plain_cfg(), [])
        assert [item["date"] for item in out["recent"]] == ["2026-03-01", "2026-01-01"]

    def test_impossible_day_is_left_out_of_spend(self):
        data = book([row("bad", "2026-02-31", "Cafe", "Checking", -99999, False),
                     row("ok", "2026-02-02", "Cafe", "Checking", -200, False)])
        out = build_insights(data, plain_cfg(), [])
        assert out["budget"]["spent_cents"] == 200
        assert out["monthly_line"]["points"][-1]["cum"] == 200

    def test_sparse_latest_month_steps_back(self):
        txns = cafes(3, 6) + cafes(4, 4)
        out = build_insights(book(txns), plain_cfg(), [])
        assert out["display_month"] == "2026-03"
        assert out["budget"]["spent_cents"] == 600

    def test_threshold_does_not_drop_the_guess_from_the_total(self):
        data = book([row("p", "2026-01-04", "Pizza Place", "Checking", -500, False)])
        low, high = plain_cfg(), plain_cfg()
        low["high_confidence_threshold"] = 0.7
        high["high_confidence_threshold"] = 0.9
        assert build_insights(data, low, [])["categories"]["p"]["applied"] is True
        assert build_insights(data, high, [])["categories"]["p"]["applied"] is False
        assert build_insights(data, high, [])["budget"]["spent_cents"] == 500

    def test_null_goal_monthly_is_zero(self):
        cfg = plain_cfg()
        cfg["goals"] = [{"type": "paydown", "name": "Card", "account": "Missing",
                         "start_balance": 0, "monthly": None}]
        out = build_insights({"accounts": [], "transactions": []}, cfg, [])
        assert out["budget"]["goal_cents"] == 0
        assert out["paydown"]["monthly_cents"] == 0


def plain_cfg():
    return {"income_monthly": 1000, "fixed_costs": {"Rent": 100}, "goals": [],
            "high_confidence_threshold": 0.8,
            "non_spend_categories": ["Transfer", "Starting Balance", "Income", "Benefits"]}


def row(*fields):
    tid, date, payee, account, amount, start = fields
    return {"id": tid, "date": date, "payee": payee, "account": account,
            "amount_cents": amount, "starting_balance": start}


def book(txns):
    return {"accounts": [{"name": "Checking", "balance_cents": 1000, "type": "cash"},
                         {"name": "Card", "balance_cents": -5000, "type": "credit"}],
            "transactions": txns}


def cafes(month, count):
    return [row(f"m{month}-{i}", f"2026-{month:02d}-{i + 1:02d}", "Cafe", "Checking", -100, False)
            for i in range(count)]


def known_case():
    txns = [
        row("t8", "2026-03-10", "Example Coffee", "Sample Checking", -375, False),
        row("t7", "2026-03-09", "Transfer to savings", "Sample Checking", -5000, False),
        row("t6", "2026-03-08", "Pizza Place", "Sample Checking", -1800, False),
        row("t5", "2026-03-06", "City Transit", "Sample Checking", -250, False),
        row("t4", "2026-03-04", "Netflix.com", "Sample Card", -1599, False),
        row("t3", "2026-03-03", "Cafe 99", "Sample Checking", -450, False),
        row("sb", "2026-03-02", "Starting Balance", "Sample Card", -80000, True),
        row("t2", "2026-02-11", "Grocery Mart", "Sample Checking", -3200, False),
        row("t1", "2026-01-05", "Payroll Deposit", "Sample Checking", 200000, False),
    ]
    data = {"accounts": [{"name": "Sample Checking", "balance_cents": 250000, "type": "cash"},
                         {"name": "Sample Card", "balance_cents": -80000, "type": "credit"}],
            "transactions": txns}
    cfg = plain_cfg()
    cfg["income_monthly"] = 4200
    cfg["fixed_costs"] = {"Rent": 1500, "Insurance": 80}
    cfg["goals"] = [{"type": "paydown", "name": "Sample Card payoff", "account": "Sample Card",
                     "start_balance": 1000, "monthly": 200}]
    return data, cfg


def dump(dest, name, obj):
    with open(os.path.join(dest, name), "w") as handle:
        json.dump(obj, handle)


def run_main(dest):
    out = io.StringIO()
    with redirect_stdout(out):
        main(dest)
    return out.getvalue()
