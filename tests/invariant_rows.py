"""Synthetic ledger rows for the seeded invariant checks."""
import calendar
import random

SEED = 20261221
CASES = 36
BLOCKED = ["Transfer", "Starting Balance", "Income", "Benefits"]
PAYEES = ["Cafe 99", "Grocery Mart", "Payroll Deposit", "Transfer out", "Pizza Place",
          "Mystery Shop", "Netflix", "Synth Income Co", "Starting Balance"]


def plain_cfg():
    return {"income_monthly": 1000, "fixed_costs": {"Rent": 100}, "goals": [],
            "high_confidence_threshold": 0.8, "non_spend_categories": list(BLOCKED)}


def txn(*fields):
    tid, date, payee, amount = fields[:4]
    start = fields[4] if len(fields) > 4 else False
    account = fields[5] if len(fields) > 5 else "Checking"
    return {"id": tid, "date": date, "payee": payee, "account": account,
            "amount_cents": amount, "starting_balance": start}


def junk_rows(tag):
    return [
        "row",
        None,
        {"amount_cents": -999999},
        bad_amount(tag + "s", "50"),
        bad_amount(tag + "b", True),
        {"id": [tag], "amount_cents": -9, "date": "2026-01-01",
         "payee": "X", "account": "Checking", "starting_balance": False},
        {"id": tag + "d", "amount_cents": -9, "date": None,
         "payee": "X", "account": "Checking", "starting_balance": False},
        {"id": tag + "p", "amount_cents": -9, "date": "2026-01-02",
         "account": "Checking", "starting_balance": False},
    ]


def bad_amount(tid, amount):
    return {"id": tid, "amount_cents": amount, "date": "2026-01-01",
            "payee": "X", "account": "Checking", "starting_balance": False}


def junk_accounts():
    return [
        "acct",
        {"name": "Ghost", "balance_cents": "999999"},
        {"balance_cents": -999999},
        {"name": "Huge", "balance_cents": True},
        {"name": "Ghost", "balance_cents": None},
    ]


def make_case(rng, index):
    accounts = base_accounts(rng) + junk_accounts()
    rows = random_rows(rng, index)
    rng.shuffle(rows)
    rng.shuffle(accounts)
    return {"accounts": accounts, "transactions": rows}, case_cfg(rng), case_rules(rng)


def base_accounts(rng):
    return [
        {"name": "Checking", "balance_cents": rng.randint(0, 400000), "type": "cash"},
        {"name": "Card", "balance_cents": -rng.randint(0, 200000), "type": "credit"},
    ]


def random_rows(rng, index):
    rows = [one_row(rng, index, n) for n in range(rng.randint(0, 18))]
    rows.append(txn(f"bad-{index}", "2026-02-31", "Cafe 99", -10_000_000))
    rows += junk_rows(f"j{index}")
    return rows


def one_row(rng, index, n):
    month = rng.choice([1, 2, 3])
    day = rng.randint(1, calendar.monthrange(2026, month)[1])
    amount = rng.choice([-rng.randint(1, 4000), rng.randint(0, 4000)])
    return txn(
        f"t{index}-{n}",
        f"2026-{month:02d}-{day:02d}",
        rng.choice(PAYEES),
        amount,
        rng.random() < 0.15,
        rng.choice(["Checking", "Card"]),
    )


def case_cfg(rng):
    cfg = plain_cfg()
    cfg["income_monthly"] = rng.choice([0, 1000, 19.99, 4200])
    cfg["fixed_costs"] = {"Rent": rng.choice([0, 10.10, 800]), "Other": rng.choice([0, 20])}
    cfg["goals"] = [{"type": "paydown", "name": "Card payoff", "account": "Card",
                     "start_balance": rng.choice([0, 200, 19.99]),
                     "monthly": rng.choice([0, 25, None])}]
    return cfg


def case_rules(rng):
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
    return rules


def seeded():
    return random.Random(SEED)
