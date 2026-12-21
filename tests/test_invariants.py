"""Seeded conservation and override normalization.

Fixtures are synthetic. The random stream is Random(20261221).
"""
import importlib.util
import json
import os
import unittest

from ledger import build_insights
from ledger_rows import normalize_rules
from tests.invariant_expect import check_case
from tests.invariant_rows import CASES, junk_accounts, junk_rows, make_case, plain_cfg, seeded, txn
from tests.support import ROOT


class InvariantTest(unittest.TestCase):
    def test_override_normalization_is_idempotent(self):
        messy = [
            {"match": "  Cafe  ", "category": " Coffee "},
            {"match": "", "category": "Fees"},
            {"match": "   ", "category": "Dining"},
            "nope",
            {"match": None, "category": "Fees"},
            {"match": "cafe", "category": ""},
            {"match": "Netflix", "category": "Entertainment"},
            {"category": "Fees"},
        ]
        expect = [
            {"match": "Cafe", "category": "Coffee"},
            {"match": "Netflix", "category": "Entertainment"},
        ]
        assert normalize_rules(messy) == expect
        assert normalize_rules(expect) == expect
        assert normalize_rules(normalize_rules(messy)) == expect
        out = build_insights(cafe_book(), plain_cfg(), cafe_rules())
        assert out["categories"]["cafe"]["category"] == "Dining"
        assert out["categories"]["cafe"]["reasoning"] == "AI override: cafe"
        assert out["categories"]["cafe"]["applied"] is True
        assert out["categories"]["show"]["category"] == "Entertainment"
        assert build_insights(cafe_book(), plain_cfg(), normalize_rules(cafe_rules())) == out
        assert build_insights(cafe_book(), plain_cfg(), cafe_rules()) == out

    def test_known_mix_conserves_spend_and_income(self):
        out = build_insights(known_book(), known_cfg(), known_rules())
        assert out["display_month"] == "2026-03"
        assert out["budget"]["income_cents"] == 100000
        assert out["budget"]["fixed_cents"] == 10000
        assert out["budget"]["goal_cents"] == 5000
        assert out["budget"]["flex_cents"] == 85000
        assert out["budget"]["spent_cents"] == 600
        assert out["net_worth"]["assets_cents"] == 150000
        assert out["net_worth"]["debts_cents"] == 4000
        assert out["net_worth"]["net_cents"] == 146000
        assert out["paydown"]["progress"] == 0.8
        assert out["paydown"]["current_cents"] == 4000
        assert out["monthly_line"]["points"][-1]["cum"] == 600
        assert sum(row["cents"] for row in out["spending_by_category"]) == 600
        assert out["categories"]["inc"]["category"] == "Income"
        assert out["categories"]["bad"]["category"] == "Coffee"

    def test_seeded_rows_conserve_spend_and_income(self):
        rng = seeded()
        for index in range(CASES):
            check_one(rng, index)

    def test_skip_fails_the_gate(self):
        verify = load_verify()
        assert verify.gate_status(Clean()) == 0
        assert verify.gate_status(Skipped()) == 1
        assert verify.gate_status(Empty()) == 1
        assert verify.gate_status(Failed()) == 1


class Clean:
    testsRun = 4
    skipped = []
    failures = []
    errors = []

    def wasSuccessful(self) -> bool:
        return True


class Skipped(Clean):
    skipped = [("case", "reason")]


class Empty(Clean):
    testsRun = 0


class Failed(Clean):
    def wasSuccessful(self) -> bool:
        return False


def check_one(rng, index):
    data, cfg, rules = make_case(rng, index)
    snapshot = json.dumps(data, sort_keys=True, default=str)
    rules_snapshot = json.dumps(rules, sort_keys=True, default=str)
    out = build_insights(data, cfg, rules)
    again = build_insights(data, cfg, rules)
    normalized = build_insights(data, cfg, normalize_rules(rules))
    assert again == out, index
    assert normalized == out, index
    assert json.dumps(again, indent=1) == json.dumps(out, indent=1), index
    assert normalize_rules(normalize_rules(rules)) == normalize_rules(rules), index
    assert json.dumps(data, sort_keys=True, default=str) == snapshot, index
    assert json.dumps(rules, sort_keys=True, default=str) == rules_snapshot, index
    check_case((index, data, cfg, rules, out))


def cafe_book():
    return {
        "accounts": [{"name": "Checking", "balance_cents": 1000, "type": "cash"}],
        "transactions": [
            txn("cafe", "2026-03-03", "Cafe 99", -300),
            txn("show", "2026-03-04", "Netflix Plus", -200),
            txn("other", "2026-03-05", "Mystery Shop", -50),
        ],
    }


def cafe_rules():
    return [
        {"match": "  cafe ", "category": " Dining "},
        {"match": "cafe", "category": "Coffee"},
        {"match": "netflix", "category": "Entertainment"},
    ]


def known_book():
    txns = [txn(f"c{i}", f"2026-03-{i + 1:02d}", "Cafe 99", -100) for i in range(6)]
    txns += [
        txn("pay", "2026-03-08", "Payroll Deposit", 25000),
        txn("xfer", "2026-03-09", "Transfer out", -9000),
        txn("inc", "2026-03-10", "Synth Income Co", -4000),
        txn("open", "2026-03-02", "Starting Balance", -80000, True),
        txn("bad", "2026-02-31", "Cafe 99", -99999),
    ]
    txns += junk_rows("known")
    return {
        "accounts": [
            {"name": "Checking", "balance_cents": 150000, "type": "cash"},
            {"name": "Card", "balance_cents": -4000, "type": "credit"},
        ] + junk_accounts(),
        "transactions": txns,
    }


def known_cfg():
    cfg = plain_cfg()
    cfg["goals"] = [{"type": "paydown", "name": "Card payoff", "account": "Card",
                     "start_balance": 200, "monthly": 50}]
    return cfg


def known_rules():
    return [
        {"match": "  synth income ", "category": " Income "},
        {"match": "", "category": "Fees"},
        {"match": "cafe", "category": "Coffee"},
    ]


def load_verify():
    path = os.path.join(ROOT, "scripts", "verify.py")
    spec = importlib.util.spec_from_file_location("wnac_verify", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("verify missing")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module
