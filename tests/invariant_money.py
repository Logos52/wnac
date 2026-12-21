"""Cents, calendar days, and pay-down progress for the invariant oracle."""
import datetime


def real_day(raw):
    if not isinstance(raw, str) or len(raw) != 10:
        return False
    if raw[4] != "-" or raw[7] != "-":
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
    return paydown_of(goal, accounts)


def paydown_of(goal, accounts):
    acct = next((row for row in accounts if row["name"] == goal["account"]), None)
    current = -acct["balance_cents"] if acct else 0
    start = cents(goal["start_balance"])
    progress = 0 if not start else max(0, min(1, (start - current) / start))
    return {"name": goal["name"], "start_cents": start, "current_cents": current,
            "progress": progress, "monthly_cents": cents(goal.get("monthly") or 0)}
