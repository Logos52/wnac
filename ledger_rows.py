"""Row and override normalization for the ledger.

Non-text and blank rules drop, and match text is stripped.
Rows and accounts that cannot be totaled are ignored.
"""


def normalize_rules(rules):
    if not isinstance(rules, list):
        return []
    out = []
    for rule in rules:
        kept = cleaned_rule(rule)
        if kept is not None:
            out.append(kept)
    return out


def cleaned_rule(rule):
    if not isinstance(rule, dict):
        return None
    raw = rule.get("match")
    category = rule.get("category")
    if not isinstance(raw, str) or not isinstance(category, str):
        return None
    raw = raw.strip()
    category = category.strip()
    if raw == "" or category == "":
        return None
    return {"match": raw, "category": category}


def usable_txn(txn):
    if not isinstance(txn, dict):
        return False
    if not hashable_id(txn):
        return False
    if "payee" not in txn or "account" not in txn or "starting_balance" not in txn:
        return False
    if not isinstance(txn.get("date"), str):
        return False
    return numeric_amount(txn.get("amount_cents"))


def hashable_id(txn):
    try:
        hash(txn["id"])
    except (KeyError, TypeError):
        return False
    return True


def numeric_amount(amount):
    if isinstance(amount, bool) or not isinstance(amount, (int, float)):
        return False
    return True


def usable_account(account):
    if not isinstance(account, dict):
        return False
    if "name" not in account or "balance_cents" not in account:
        return False
    return numeric_amount(account["balance_cents"])


def keep_usable(data):
    accounts = [row for row in data.get("accounts") or [] if usable_account(row)]
    transactions = [row for row in data.get("transactions") or [] if usable_txn(row)]
    return {"accounts": accounts, "transactions": transactions}
