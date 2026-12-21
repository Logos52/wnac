"""Independent spend, income, and pay-down expectations for synthetic ledgers."""
import calendar

from brain import categorize_one
from ledger_rows import normalize_rules, usable_account, usable_txn
from tests.invariant_money import cents, expected_paydown, real_day
from tests.invariant_rows import junk_accounts, junk_rows


def check_case(case):
    index, data, cfg, rules, out = case
    assert_rejected(index)
    view = view_of(data, rules, cfg)
    pack = (index, cfg, view, out)
    assert_labels(pack)
    assert_budget(pack)
    assert_worth(pack)
    assert_pace(pack)


def assert_rejected(index):
    for row in junk_rows("probe"):
        assert usable_txn(row) is False, index
    for row in junk_accounts():
        assert usable_account(row) is False, index


def view_of(data, rules, cfg):
    usable = [row for row in data["transactions"] if usable_txn(row)]
    accounts = [row for row in data["accounts"] if usable_account(row)]
    infos = {row["id"]: expected_info(row, rules, cfg) for row in usable}
    blocked = set(cfg["non_spend_categories"])
    return {"usable": usable, "accounts": accounts, "infos": infos, "blocked": blocked,
            "disp": expected_month(usable, infos, blocked)}


def assert_labels(pack):
    index, _cfg, view, out = pack
    for row in view["usable"]:
        got = out["categories"][row["id"]]
        category, applied, confidence = view["infos"][row["id"]]
        assert got["category"] == category, index
        assert got["applied"] is applied, index
        assert got["confidence"] == confidence, index


def assert_budget(pack):
    index, cfg, view, out = pack
    total, bycat = spend_of((view["usable"], view["infos"], view["blocked"], view["disp"]))
    budget = out["budget"]
    assert out["display_month"] == view["disp"], index
    assert budget["spent_cents"] == total, index
    assert sum(row["cents"] for row in out["spending_by_category"]) == total, index
    assert {row["category"]: row["cents"] for row in out["spending_by_category"]} == bycat, index
    assert budget["income_cents"] == cents(cfg["income_monthly"]), index
    assert budget["fixed_cents"] == cents(sum(cfg["fixed_costs"].values())), index
    goals = sum((goal.get("monthly") or 0) for goal in cfg["goals"])
    assert budget["goal_cents"] == cents(goals), index
    flex = budget["income_cents"] - budget["fixed_cents"] - budget["goal_cents"]
    assert budget["flex_cents"] == flex, index


def assert_worth(pack):
    index, cfg, view, out = pack
    accounts = view["accounts"]
    assets = sum(row["balance_cents"] for row in accounts if row["balance_cents"] > 0)
    debts = sum(-row["balance_cents"] for row in accounts if row["balance_cents"] < 0)
    assert out["net_worth"]["assets_cents"] == assets, index
    assert out["net_worth"]["debts_cents"] == debts, index
    assert out["net_worth"]["net_cents"] == assets - debts, index
    assert out["paydown"] == expected_paydown(cfg, accounts), index


def assert_pace(pack):
    index, _cfg, view, out = pack
    points = out["monthly_line"]["points"]
    total = out["budget"]["spent_cents"]
    if view["disp"] is None:
        assert_empty_month((index, total, points, out))
        return
    assert_month_line((index, view["disp"], total, points, out))
    dates = [row["date"] for row in out["recent"]]
    assert dates == sorted(dates, reverse=True), index


def assert_empty_month(pack):
    index, total, points, out = pack
    assert total == 0, index
    assert points == [], index
    assert out["budget"]["status"] == "under", index


def assert_month_line(pack):
    index, disp, total, points, out = pack
    dim = calendar.monthrange(int(disp[:4]), int(disp[5:7]))[1]
    delta = points[-1]["ideal"] - total
    status = "under" if delta >= 0 else "over"
    assert len(points) == dim, index
    assert points[-1]["cum"] == total, index
    assert out["budget"]["final_delta_cents"] == delta, index
    assert out["budget"]["status"] == status, index


def expected_info(row, rules, cfg):
    base = categorize_one(row["payee"])
    category, confidence = base["category"], base["confidence"]
    threshold = cfg.get("high_confidence_threshold", 0.8)
    applied = bool(category) and confidence >= threshold
    chosen = first_rule(str(row.get("payee") or "").lower(), normalize_rules(rules))
    if chosen is None:
        return category, applied, confidence
    return chosen, True, 1.0


def first_rule(payee, rules):
    for rule in rules:
        if rule["match"].lower() in payee:
            return rule["category"]
    return None


def expected_month(rows, infos, blocked):
    counts = month_counts(rows, infos, blocked)
    months = sorted(counts)
    if not months:
        return None
    if counts[months[-1]] < 5 and len(months) > 1:
        return months[-2]
    return months[-1]


def month_counts(rows, infos, blocked):
    counts = {}
    for row in rows:
        if not spendish(row, infos[row["id"]][0], blocked):
            continue
        month = row["date"][:7]
        counts[month] = counts.get(month, 0) + 1
    return counts


def spend_of(pack):
    rows, infos, blocked, disp = pack
    total, bycat = 0, {}
    for row in rows:
        added = spend_cents(row, infos[row["id"]][0], (blocked, disp))
        if added == 0:
            continue
        total += added
        name = infos[row["id"]][0] or "Uncategorized"
        bycat[name] = bycat.get(name, 0) + added
    return total, bycat


def spend_cents(row, category, spec):
    blocked, disp = spec
    if not spendish(row, category, blocked):
        return 0
    if row["date"][:7] != disp:
        return 0
    return -row["amount_cents"]


def spendish(row, category, blocked):
    if row["starting_balance"] or row["amount_cents"] >= 0:
        return False
    if category in blocked or not real_day(row.get("date")):
        return False
    return True
