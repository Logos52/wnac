"""Seeded conservation, override normalization, and page-breakout checks.

Fixtures are synthetic. The random stream is Random(20261221).
"""
import calendar
import datetime
import importlib.util
import json
import os
import random
import tempfile
import unittest

from brain import categorize_one
from ledger import build_insights, normalize_rules, usable_account, usable_txn
from tests.support import ROOT, render_at, sample_data, sample_ins, script_value

SEED = 20261221
CASES = 36
BLOCKED = ["Transfer", "Starting Balance", "Income", "Benefits"]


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
        data = {
            "accounts": [{"name": "Checking", "balance_cents": 1000, "type": "cash"}],
            "transactions": [
                txn("cafe", "2026-03-03", "Cafe 99", -300),
                txn("show", "2026-03-04", "Netflix Plus", -200),
                txn("other", "2026-03-05", "Mystery Shop", -50),
            ],
        }
        rules = [
            {"match": "  cafe ", "category": " Dining "},
            {"match": "cafe", "category": "Coffee"},
            {"match": "netflix", "category": "Entertainment"},
        ]
        out = build_insights(data, plain_cfg(), rules)
        assert out["categories"]["cafe"]["category"] == "Dining"
        assert out["categories"]["cafe"]["reasoning"] == "AI override: cafe"
        assert out["categories"]["cafe"]["applied"] is True
        assert out["categories"]["show"]["category"] == "Entertainment"
        assert build_insights(data, plain_cfg(), normalize_rules(rules)) == out
        assert build_insights(data, plain_cfg(), rules) == out

    def test_known_mix_conserves_spend_and_income(self):
        txns = [txn(f"c{i}", f"2026-03-{i + 1:02d}", "Cafe 99", -100) for i in range(6)]
        txns += [
            txn("pay", "2026-03-08", "Payroll Deposit", 25000),
            txn("xfer", "2026-03-09", "Transfer out", -9000),
            txn("inc", "2026-03-10", "Synth Income Co", -4000),
            txn("open", "2026-03-02", "Starting Balance", -80000, True),
            txn("bad", "2026-02-31", "Cafe 99", -99999),
        ]
        txns += junk_rows("known")
        data = {
            "accounts": [
                {"name": "Checking", "balance_cents": 150000, "type": "cash"},
                {"name": "Card", "balance_cents": -4000, "type": "credit"},
            ] + junk_accounts(),
            "transactions": txns,
        }
        cfg = plain_cfg()
        cfg["goals"] = [{"type": "paydown", "name": "Card payoff", "account": "Card",
                         "start_balance": 200, "monthly": 50}]
        rules = [
            {"match": "  synth income ", "category": " Income "},
            {"match": "", "category": "Fees"},
            {"match": "cafe", "category": "Coffee"},
        ]
        out = build_insights(data, cfg, rules)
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
        rng = random.Random(SEED)
        for index in range(CASES):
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
            check_case(index, data, cfg, rules, out)

    def test_page_is_deterministic_and_closed(self):
        payloads = [
            "zzPAYEE</script><script>alert(1)</script>zz",
            "zzPAYEE</SCRIPT>zz",
            "zzPAYEE<img src=x onerror=alert(1)>zz",
            "zzMEMO<!--break-->zz",
            "zzPAYEE&amp;zz",
            "zzQUOTE\"'\\zz",
            "zzLINE\u2028zz",
            "zzPAYEE<b>Odd</b>zz",
        ]
        rng = random.Random(SEED)
        alphabet = list("abc<>&\"'/") + ["script", "SCRIPT"]
        for _ in range(8):
            payloads.append("".join(rng.choice(alphabet) for _ in range(rng.randint(1, 24))))
        dest = tempfile.mkdtemp(prefix="wnac-inv-")
        prev = os.environ.pop("WNAC_JOURNAL", None)
        try:
            spec = attack_spec(payloads)
            html, _stale = render_at(dest, spec)
            again, _stale = render_at(dest, spec)
            pipe = pipeline_page(dest, payloads[0])
            pipe_again = pipeline_page(dest, payloads[0])
        finally:
            if prev is None:
                os.environ.pop("WNAC_JOURNAL", None)
            else:
                os.environ["WNAC_JOURNAL"] = prev
        assert html == again
        assert "\u2028" not in html
        assert "\u2029" not in html
        assert_closed(html, payloads[:8])
        decoded = script_value(html, "const DATA = ")
        payees = [row["payee"] for row in decoded["transactions"] if str(row["id"]).startswith("atk")]
        assert payees == payloads
        assert decoded["transactions"][0]["memo"] == payloads[0]
        journal = script_value(html, "const JOURNAL = ")
        assert journal[0]["title"] == "Memo"
        assert "zzPAYEE&lt;/script&gt;" in journal[0]["html"]
        assert "</script" not in journal[0]["html"].lower()
        assert pipe == pipe_again
        assert_closed(pipe, [payloads[0]])
        assert script_value(pipe, "const DATA = ")["transactions"][0]["payee"] == payloads[0]
        assert payloads[0] in script_value(pipe, "const INS = ")["narrative"]

    def test_skip_fails_the_gate(self):
        verify = load_verify()

        class Clean:
            testsRun = 4
            skipped = []
            failures = []
            errors = []

            def wasSuccessful(self):
                return True

        class Skipped(Clean):
            skipped = [("case", "reason")]

        class Empty(Clean):
            testsRun = 0

        class Failed(Clean):
            def wasSuccessful(self):
                return False

        assert verify.gate_status(Clean()) == 0
        assert verify.gate_status(Skipped()) == 1
        assert verify.gate_status(Empty()) == 1
        assert verify.gate_status(Failed()) == 1


def plain_cfg():
    return {"income_monthly": 1000, "fixed_costs": {"Rent": 100}, "goals": [],
            "high_confidence_threshold": 0.8, "non_spend_categories": list(BLOCKED)}


def txn(tid, date, payee, amount, start=False, account="Checking"):
    return {"id": tid, "date": date, "payee": payee, "account": account,
            "amount_cents": amount, "starting_balance": start}


def junk_rows(tag):
    return [
        "row",
        None,
        {"amount_cents": -999999},
        {"id": tag + "s", "amount_cents": "50", "date": "2026-01-01",
         "payee": "X", "account": "Checking", "starting_balance": False},
        {"id": tag + "b", "amount_cents": True, "date": "2026-01-01",
         "payee": "X", "account": "Checking", "starting_balance": False},
        {"id": [tag], "amount_cents": -9, "date": "2026-01-01",
         "payee": "X", "account": "Checking", "starting_balance": False},
        {"id": tag + "d", "amount_cents": -9, "date": None,
         "payee": "X", "account": "Checking", "starting_balance": False},
        {"id": tag + "p", "amount_cents": -9, "date": "2026-01-02",
         "account": "Checking", "starting_balance": False},
    ]


def junk_accounts():
    return [
        "acct",
        {"name": "Ghost", "balance_cents": "999999"},
        {"balance_cents": -999999},
        {"name": "Huge", "balance_cents": True},
        {"name": "Ghost", "balance_cents": None},
    ]


def make_case(rng, index):
    accounts = [
        {"name": "Checking", "balance_cents": rng.randint(0, 400000), "type": "cash"},
        {"name": "Card", "balance_cents": -rng.randint(0, 200000), "type": "credit"},
    ] + junk_accounts()
    payees = ["Cafe 99", "Grocery Mart", "Payroll Deposit", "Transfer out", "Pizza Place",
              "Mystery Shop", "Netflix", "Synth Income Co", "Starting Balance"]
    rows = []
    for n in range(rng.randint(0, 18)):
        month = rng.choice([1, 2, 3])
        day = rng.randint(1, calendar.monthrange(2026, month)[1])
        rows.append(txn(
            f"t{index}-{n}",
            f"2026-{month:02d}-{day:02d}",
            rng.choice(payees),
            rng.choice([-rng.randint(1, 4000), rng.randint(0, 4000)]),
            rng.random() < 0.15,
            rng.choice(["Checking", "Card"]),
        ))
    rows.append(txn(f"bad-{index}", "2026-02-31", "Cafe 99", -10_000_000))
    rows += junk_rows(f"j{index}")
    rng.shuffle(rows)
    rng.shuffle(accounts)
    cfg = plain_cfg()
    cfg["income_monthly"] = rng.choice([0, 1000, 19.99, 4200])
    cfg["fixed_costs"] = {"Rent": rng.choice([0, 10.10, 800]), "Other": rng.choice([0, 20])}
    cfg["goals"] = [{"type": "paydown", "name": "Card payoff", "account": "Card",
                     "start_balance": rng.choice([0, 200, 19.99]),
                     "monthly": rng.choice([0, 25, None])}]
    rules = [
        {"match": "  synth income ", "category": " Income "},
        {"match": "", "category": "Fees"},
        {"match": "   ", "category": "Dining"},
        {"match": None, "category": "Fees"},
        {"match": "cafe", "category": ""},
        "nope",
        {"match": "netflix", "category": "Entertainment"},
        {"match": "  cafe  ", "category": " Coffee "},
    ]
    rng.shuffle(rules)
    return {"accounts": accounts, "transactions": rows}, cfg, rules


def check_case(index, data, cfg, rules, out):
    for row in junk_rows("probe"):
        assert usable_txn(row) is False, index
    for row in junk_accounts():
        assert usable_account(row) is False, index
    usable = [row for row in data["transactions"] if usable_txn(row)]
    accounts = [row for row in data["accounts"] if usable_account(row)]
    infos = {row["id"]: expected_info(row, rules, cfg) for row in usable}
    for row in usable:
        got = out["categories"][row["id"]]
        category, applied, confidence = infos[row["id"]]
        assert got["category"] == category, index
        assert got["applied"] is applied, index
        assert got["confidence"] == confidence, index
    blocked = set(cfg["non_spend_categories"])
    disp = expected_month(usable, infos, blocked)
    assert out["display_month"] == disp, index
    total, bycat = spend_of(usable, infos, blocked, disp)
    assert out["budget"]["spent_cents"] == total, index
    assert sum(row["cents"] for row in out["spending_by_category"]) == total, index
    assert {row["category"]: row["cents"] for row in out["spending_by_category"]} == bycat, index
    assert out["budget"]["income_cents"] == cents(cfg["income_monthly"]), index
    assert out["budget"]["fixed_cents"] == cents(sum(cfg["fixed_costs"].values())), index
    assert out["budget"]["goal_cents"] == cents(sum((goal.get("monthly") or 0) for goal in cfg["goals"])), index
    flex = out["budget"]["income_cents"] - out["budget"]["fixed_cents"] - out["budget"]["goal_cents"]
    assert out["budget"]["flex_cents"] == flex, index
    assets = sum(row["balance_cents"] for row in accounts if row["balance_cents"] > 0)
    debts = sum(-row["balance_cents"] for row in accounts if row["balance_cents"] < 0)
    assert out["net_worth"]["assets_cents"] == assets, index
    assert out["net_worth"]["debts_cents"] == debts, index
    assert out["net_worth"]["net_cents"] == assets - debts, index
    assert out["paydown"] == expected_paydown(cfg, accounts), index
    points = out["monthly_line"]["points"]
    if disp is None:
        assert total == 0 and points == [] and out["budget"]["status"] == "under", index
        return
    dim = calendar.monthrange(int(disp[:4]), int(disp[5:7]))[1]
    assert len(points) == dim, index
    assert points[-1]["cum"] == total, index
    assert out["budget"]["final_delta_cents"] == points[-1]["ideal"] - total, index
    assert out["budget"]["status"] == ("under" if out["budget"]["final_delta_cents"] >= 0 else "over"), index
    dates = [row["date"] for row in out["recent"]]
    assert dates == sorted(dates, reverse=True), index


def expected_info(row, rules, cfg):
    base = categorize_one(row["payee"])
    category, confidence = base["category"], base["confidence"]
    threshold = cfg.get("high_confidence_threshold", 0.8)
    applied = bool(category) and confidence >= threshold
    payee = str(row.get("payee") or "").lower()
    for rule in normalize_rules(rules):
        if rule["match"].lower() in payee:
            return rule["category"], True, 1.0
    return category, applied, confidence


def expected_month(rows, infos, blocked):
    counts = {}
    for row in rows:
        if not spendish(row, infos[row["id"]][0], blocked):
            continue
        month = row["date"][:7]
        counts[month] = counts.get(month, 0) + 1
    months = sorted(counts)
    if not months:
        return None
    if counts[months[-1]] < 5 and len(months) > 1:
        return months[-2]
    return months[-1]


def spend_of(rows, infos, blocked, disp):
    total, bycat = 0, {}
    for row in rows:
        category = infos[row["id"]][0]
        if not spendish(row, category, blocked) or row["date"][:7] != disp:
            continue
        total += -row["amount_cents"]
        name = category or "Uncategorized"
        bycat[name] = bycat.get(name, 0) + -row["amount_cents"]
    return total, bycat


def spendish(row, category, blocked):
    if row["starting_balance"] or row["amount_cents"] >= 0:
        return False
    if category in blocked or not real_day(row.get("date")):
        return False
    return True


def real_day(raw):
    if not isinstance(raw, str) or len(raw) != 10 or raw[4] != "-" or raw[7] != "-":
        return False
    try:
        datetime.date.fromisoformat(raw)
    except ValueError:
        return False
    return True


def cents(amount):
    return round(float(amount) * 100)


def expected_paydown(cfg, accounts):
    goal = next((item for item in cfg.get("goals", []) if item.get("type") == "paydown"), None)
    if goal is None:
        return None
    acct = next((row for row in accounts if row["name"] == goal["account"]), None)
    current = -acct["balance_cents"] if acct else 0
    start = cents(goal["start_balance"])
    progress = max(0, min(1, (start - current) / start)) if start else 0
    return {"name": goal["name"], "start_cents": start, "current_cents": current,
            "progress": progress, "monthly_cents": cents(goal.get("monthly") or 0)}


def attack_spec(payloads):
    data = sample_data()
    data["accounts"] = [{**data["accounts"][0], "name": payloads[2]}] + data["accounts"][1:]
    data["transactions"] = [dict(row, memo=payloads[0]) for row in data["transactions"]]
    data["transactions"] += [
        txn(f"atk{i}", "2026-04-01", payload, -10) for i, payload in enumerate(payloads)
    ]
    ins = sample_ins()
    ins["narrative"] = payloads[0]
    ins["paydown"]["name"] = payloads[1]
    ins["spending_by_category"][0]["category"] = payloads[3]
    journal = "\n## 2026-06-01 — Memo\n\nzzPAYEE</script>zz\n"
    return {"data": data, "ins": ins, "journal": journal}


def pipeline_page(dest, payload):
    data = {
        "accounts": [
            {"name": "Checking", "balance_cents": 5000, "type": "cash"},
            {"name": payload, "balance_cents": -1000, "type": "credit"},
        ],
        "transactions": [txn("p0", "2026-05-02", payload, -250)],
    }
    cfg = plain_cfg()
    cfg["goals"] = [{"type": "paydown", "name": payload, "account": "Checking",
                     "start_balance": 50, "monthly": 10}]
    ins = build_insights(data, cfg, [])
    journal = "\n## 2026-06-02 — Memo\n\n" + payload + "\n"
    html, _stale = render_at(dest, {"data": data, "ins": ins, "journal": journal})
    return html


def assert_closed(html, payloads):
    lower = html.lower()
    start = lower.find("<script>")
    end = lower.find("</script>", start)
    assert start != -1 and end != -1
    assert lower.count("</script>") == 1
    body = html[start + len("<script>"):end]
    assert "</script" not in body.lower()
    assert "<script" not in body.lower()
    for payload in payloads:
        if "<" in payload or "</script" in payload.lower():
            assert payload not in body


def load_verify():
    path = os.path.join(ROOT, "scripts", "verify.py")
    spec = importlib.util.spec_from_file_location("wnac_verify", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("verify missing")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module
