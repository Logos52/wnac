"""Conservation and idempotency checks for synthesized ledgers."""
import calendar
import datetime
import json
import random
import unittest

from ledger import build_insights


class LedgerOracleTest(unittest.TestCase):
    def test_random_budgets_conserve(self):
        rng = random.Random(52)
        for _ in range(25):
            data, cfg = random_budget(rng)
            check_budget(data, cfg)
            shuffled = {"accounts": data["accounts"], "transactions": data["transactions"][:]}
            rng.shuffle(shuffled["transactions"])
            left = build_insights(data, cfg, [])
            right = build_insights(shuffled, cfg, [])
            assert left["budget"]["spent_cents"] == right["budget"]["spent_cents"]
            assert left["net_worth"] == right["net_worth"]
            assert left["display_month"] == right["display_month"]

    def test_two_decimal_income_is_exact_cents(self):
        cfg = plain_cfg()
        cfg["income_monthly"] = 19.99
        cfg["fixed_costs"] = {"Rent": 10.10, "Fee": 0.29}
        out = build_insights({"accounts": [], "transactions": []}, cfg, [])
        assert out["budget"]["income_cents"] == 1999
        assert out["budget"]["fixed_cents"] == 1039


def plain_cfg():
    return {"income_monthly": 1000, "fixed_costs": {"Rent": 100}, "goals": [],
            "high_confidence_threshold": 0.8}


def random_budget(rng):
    accounts = [
        {"name": "Checking", "balance_cents": rng.randint(-1000, 400000), "type": "cash"},
        {"name": "Card", "balance_cents": -rng.randint(0, 200000), "type": "credit"},
    ]
    payees = ["Cafe", "Grocery Mart", "Payroll", "Transfer", "Pizza Place", "Mystery", "Netflix"]
    txns = []
    for index in range(rng.randint(0, 16)):
        month = rng.choice([1, 2, 3])
        day = rng.choice([rng.randint(1, 28), 31])
        txns.append({"id": f"t{index}", "date": f"2026-{month:02d}-{day:02d}",
                     "payee": rng.choice(payees), "account": rng.choice(["Checking", "Card"]),
                     "amount_cents": rng.choice([-rng.randint(1, 4000), rng.randint(0, 4000)]),
                     "starting_balance": rng.random() < 0.2})
    data = {"accounts": accounts, "transactions": txns}
    cfg = plain_cfg()
    cfg["income_monthly"] = rng.choice([0, 1000, 19.99, 4200])
    cfg["fixed_costs"] = {"Rent": rng.choice([0, 10.10, 800])}
    cfg["goals"] = [{"type": "paydown", "name": "Card payoff", "account": "Card",
                     "start_balance": rng.choice([0, 500, 19.99]),
                     "monthly": rng.choice([0, 25, None])}]
    return data, cfg


def check_budget(data, cfg):
    snapshot = json.dumps(data, sort_keys=True)
    out = build_insights(data, cfg, [])
    assert json.dumps(data, sort_keys=True) == snapshot
    assert build_insights(data, cfg, []) == out
    check_worth(out, data)
    check_flex(out, cfg)
    check_paydown(out, data, cfg)
    check_spend(out, data, cfg)
    check_line(out)
    check_applied(out, cfg)
    dates = [row["date"] for row in out["recent"]]
    assert dates == sorted(dates, reverse=True)
    assert len(out["recent"]) <= 8


def check_worth(out, data):
    assets = sum(row["balance_cents"] for row in data["accounts"] if row["balance_cents"] > 0)
    debts = sum(-row["balance_cents"] for row in data["accounts"] if row["balance_cents"] < 0)
    assert out["net_worth"]["assets_cents"] == assets
    assert out["net_worth"]["debts_cents"] == debts
    assert out["net_worth"]["net_cents"] == assets - debts


def check_flex(out, cfg):
    income = round(float(cfg["income_monthly"]) * 100)
    fixed = round(float(sum(cfg["fixed_costs"].values())) * 100)
    monthly = sum((goal.get("monthly") or 0) for goal in cfg.get("goals", []))
    goals = round(float(monthly) * 100)
    assert out["budget"]["income_cents"] == income
    assert out["budget"]["fixed_cents"] == fixed
    assert out["budget"]["goal_cents"] == goals
    assert out["budget"]["flex_cents"] == income - fixed - goals


def check_paydown(out, data, cfg):
    goal = next((item for item in cfg.get("goals", []) if item.get("type") == "paydown"), None)
    if goal is None:
        assert out["paydown"] is None
        return
    acct = next((row for row in data["accounts"] if row["name"] == goal["account"]), None)
    current = -acct["balance_cents"] if acct else 0
    start = round(float(goal["start_balance"]) * 100)
    progress = max(0, min(1, (start - current) / start)) if start else 0
    monthly = round(float(goal.get("monthly") or 0) * 100)
    assert out["paydown"]["current_cents"] == current
    assert out["paydown"]["start_cents"] == start
    assert out["paydown"]["progress"] == progress
    assert out["paydown"]["monthly_cents"] == monthly


def check_spend(out, data, cfg):
    blocked = set(cfg.get("non_spend_categories", ["Transfer", "Starting Balance", "Income", "Benefits"]))
    assert out["display_month"] == expected_month(data, out["categories"], blocked)
    total, bycat = spend_of((data, out["categories"], blocked), out["display_month"])
    assert out["budget"]["spent_cents"] == total
    assert sum(row["cents"] for row in out["spending_by_category"]) == total
    assert {row["category"]: row["cents"] for row in out["spending_by_category"]} == bycat


def check_line(out):
    points = out["monthly_line"]["points"]
    flex, spent = out["budget"]["flex_cents"], out["budget"]["spent_cents"]
    if not points:
        assert spent == 0
        assert out["budget"]["final_delta_cents"] == 0
        assert out["budget"]["status"] == "under"
        return
    disp = out["display_month"]
    dim = calendar.monthrange(int(disp[:4]), int(disp[5:7]))[1]
    assert len(points) == dim
    prev = 0
    for point in points:
        assert point["cum"] >= prev
        assert point["ideal"] == round(flex * point["day"] / dim)
        prev = point["cum"]
    assert points[-1]["cum"] == spent
    delta = points[-1]["ideal"] - spent
    assert out["budget"]["final_delta_cents"] == delta
    assert out["budget"]["status"] == ("under" if delta >= 0 else "over")


def check_applied(out, cfg):
    threshold = cfg.get("high_confidence_threshold", 0.8)
    for info in out["categories"].values():
        assert info["applied"] == (bool(info["category"]) and info["confidence"] >= threshold)


def expected_month(data, categories, blocked):
    counts = {}
    for txn in data["transactions"]:
        if not spendish(txn, categories[txn["id"]]["category"], blocked):
            continue
        month = txn["date"][:7]
        counts[month] = counts.get(month, 0) + 1
    months = sorted(counts)
    if not months:
        return None
    if counts[months[-1]] < 5 and len(months) > 1:
        return months[-2]
    return months[-1]


def spend_of(pack, disp):
    data, categories, blocked = pack
    total, bycat = 0, {}
    for txn in data["transactions"]:
        if not spendish(txn, categories[txn["id"]]["category"], blocked):
            continue
        if txn["date"][:7] != disp:
            continue
        total += -txn["amount_cents"]
        name = categories[txn["id"]]["category"] or "Uncategorized"
        bycat[name] = bycat.get(name, 0) + -txn["amount_cents"]
    return total, bycat


def spendish(txn, category, blocked):
    if txn["starting_balance"] or txn["amount_cents"] >= 0:
        return False
    if category in blocked or not real_day(txn.get("date")):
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
