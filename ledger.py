"""Budget math behind analyze.py.

Override rules are normalized once: non-text and blank rules drop, and match text is stripped.
Rows and accounts that cannot be totaled are ignored. A valid ledger keeps the same totals.
"""
import calendar
import datetime
from collections import defaultdict

import brain
from ledger_out import assemble


def dollars_to_cents(amount):
    return round(float(amount) * 100)


def parsed_day(txn):
    raw = txn.get("date")
    if not isinstance(raw, str) or len(raw) != 10 or raw[4] != "-" or raw[7] != "-":
        return None
    try:
        return datetime.date.fromisoformat(raw)
    except ValueError:
        return None


def non_spend_names(cfg):
    return set(cfg.get("non_spend_categories", ["Transfer", "Starting Balance", "Income", "Benefits"]))


def mark_applied(categories, threshold):
    for row in categories.values():
        row["applied"] = bool(row["category"]) and row["confidence"] >= threshold


def normalize_rules(rules):
    if not isinstance(rules, list):
        return []
    out = []
    for rule in rules:
        if not isinstance(rule, dict):
            continue
        raw = rule.get("match")
        category = rule.get("category")
        if not isinstance(raw, str) or not isinstance(category, str):
            continue
        raw = raw.strip()
        category = category.strip()
        if raw == "" or category == "":
            continue
        out.append({"match": raw, "category": category})
    return out


def usable_txn(txn):
    if not isinstance(txn, dict):
        return False
    try:
        hash(txn["id"])
    except (KeyError, TypeError):
        return False
    if "payee" not in txn or "account" not in txn or "starting_balance" not in txn:
        return False
    if not isinstance(txn.get("date"), str):
        return False
    amount = txn.get("amount_cents")
    if isinstance(amount, bool) or not isinstance(amount, (int, float)):
        return False
    return True


def usable_account(account):
    if not isinstance(account, dict):
        return False
    if "name" not in account or "balance_cents" not in account:
        return False
    balance = account["balance_cents"]
    if isinstance(balance, bool) or not isinstance(balance, (int, float)):
        return False
    return True


def keep_usable(data):
    accounts = [row for row in data.get("accounts") or [] if usable_account(row)]
    transactions = [row for row in data.get("transactions") or [] if usable_txn(row)]
    return {"accounts": accounts, "transactions": transactions}


def apply_overrides(data, categories, rules):
    normalized = normalize_rules(rules)
    for txn in data["transactions"]:
        chosen = override_for(txn, normalized)
        if chosen is not None:
            categories[txn["id"]] = chosen


def override_for(txn, rules):
    payee = str(txn.get("payee") or "").lower()
    for rule in rules:
        chosen = rule_hit(payee, rule)
        if chosen is not None:
            return chosen
    return None


def rule_hit(payee, rule):
    raw = rule.get("match")
    category = rule.get("category")
    if not isinstance(raw, str) or raw == "" or not isinstance(category, str) or category == "":
        return None
    if raw.lower() not in payee:
        return None
    return {"category": category, "confidence": 1.0, "applied": True, "reasoning": "AI override: " + raw}


def is_spend(txn, category, blocked):
    if txn["starting_balance"] or txn["amount_cents"] >= 0:
        return False
    if category in blocked or parsed_day(txn) is None:
        return False
    return True


def spend_by_month(data, categories, blocked):
    month_spend, month_cnt = defaultdict(int), defaultdict(int)
    for txn in data["transactions"]:
        if not is_spend(txn, categories[txn["id"]]["category"], blocked):
            continue
        month = txn["date"][:7]
        month_spend[month] += -txn["amount_cents"]
        month_cnt[month] += 1
    return month_spend, month_cnt


def display_month(month_spend, month_cnt):
    months = sorted(month_spend)
    disp = months[-1] if months else None
    if disp and month_cnt[disp] < 5 and len(months) > 1:
        return months[-2]
    return disp


def net_worth(accounts):
    assets = sum(row["balance_cents"] for row in accounts if row["balance_cents"] > 0)
    debts = sum(-row["balance_cents"] for row in accounts if row["balance_cents"] < 0)
    return {"assets_cents": assets, "debts_cents": debts, "net_cents": assets - debts}


def budget_parts(cfg):
    income = dollars_to_cents(cfg["income_monthly"])
    fixed_total = dollars_to_cents(sum(cfg["fixed_costs"].values()))
    monthly = (goal.get("monthly") or 0 for goal in cfg.get("goals", []))
    goal_total = dollars_to_cents(sum(monthly))
    return income, fixed_total, goal_total, income - fixed_total - goal_total


def paydown_block(cfg, accounts):
    for goal in cfg.get("goals", []):
        if goal.get("type") == "paydown":
            return one_paydown(goal, accounts)
    return None


def one_paydown(goal, accounts):
    acct = next((row for row in accounts if row["name"] == goal["account"]), None)
    current = -acct["balance_cents"] if acct else 0
    start = dollars_to_cents(goal["start_balance"])
    progress = max(0, min(1, (start - current) / start)) if start else 0
    monthly = dollars_to_cents(goal.get("monthly") or 0)
    return {"name": goal["name"], "start_cents": start, "current_cents": current,
            "progress": progress, "monthly_cents": monthly}


def category_rows(pack, disp):
    data, categories, blocked = pack
    totals = defaultdict(int)
    if not disp:
        return []
    for txn in data["transactions"]:
        if not is_spend(txn, categories[txn["id"]]["category"], blocked) or txn["date"][:7] != disp:
            continue
        name = categories[txn["id"]]["category"] or "Uncategorized"
        totals[name] += -txn["amount_cents"]
    rows = [{"category": key, "cents": value} for key, value in totals.items()]
    rows.sort(key=lambda row: -row["cents"])
    return rows


def monthly_points(pack, disp, flex):
    if not disp:
        return [], 0
    dim = calendar.monthrange(int(disp[:4]), int(disp[5:7]))[1]
    daily = daily_spend(pack, disp)
    points, cum = [], 0
    for day in range(1, dim + 1):
        cum += daily.get(day, 0)
        points.append({"day": day, "cum": cum, "ideal": round(flex * day / dim)})
    return points, points[-1]["ideal"] - points[-1]["cum"]


def daily_spend(pack, disp):
    data, categories, blocked = pack
    daily = defaultdict(int)
    for txn in data["transactions"]:
        if not is_spend(txn, categories[txn["id"]]["category"], blocked) or txn["date"][:7] != disp:
            continue
        daily[int(txn["date"][8:10])] += -txn["amount_cents"]
    return daily


def build_insights(data, cfg, rules=None):
    data = keep_usable(data)
    threshold = cfg.get("high_confidence_threshold", 0.8)
    categories = brain.categorize_and_narrate(data)["categories"]
    mark_applied(categories, threshold)
    apply_overrides(data, categories, rules or [])
    blocked = non_spend_names(cfg)
    month_spend, month_cnt = spend_by_month(data, categories, blocked)
    disp = display_month(month_spend, month_cnt)
    worth = net_worth(data["accounts"])
    income, fixed_total, goal_total, flex = budget_parts(cfg)
    spent = month_spend.get(disp, 0)
    paydown = paydown_block(cfg, data["accounts"])
    pack = (data, categories, blocked)
    by_category = category_rows(pack, disp)
    points, final_delta = monthly_points(pack, disp, flex)
    status = "under" if final_delta >= 0 else "over"
    facts = {"worth": worth, "disp": disp, "spent": spent, "flex": flex, "final_delta": final_delta,
             "status": status, "by_category": by_category, "paydown": paydown, "data": data,
             "income": income, "fixed_total": fixed_total, "goal_total": goal_total, "points": points}
    return assemble(facts, categories)
