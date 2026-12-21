#!/usr/bin/env python3
"""WNAC import (P1) — export the wnab/Actual engine -> data.json.

P1 reads the existing wnab budget DB directly (wnab = the headless data engine behind WNAC).
Declarative CSV/QFX adapters are the next import mode (see PRD §7.1). Deterministic: no AI here.
"""
import datetime
import json
import os
import sqlite3
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ACCOUNT_SQL = """
        SELECT id, name, offbudget, type,
               (SELECT COALESCE(SUM(amount),0) FROM transactions
                WHERE acct = accounts.id AND tombstone = 0)
        FROM accounts WHERE tombstone = 0 ORDER BY sort_order"""
TXN_SQL = """
        SELECT t.id, t.acct, t.date, t.amount, t.starting_balance_flag,
               (SELECT name FROM payees WHERE id = pm.targetId)
        FROM transactions t LEFT JOIN payee_mapping pm ON pm.id = t.description
        WHERE t.tombstone=0 AND t.date IS NOT NULL
        ORDER BY t.date DESC, t.sort_order DESC"""


def d2iso(value):
    number = int(value)
    year, month, day = number // 10000, (number // 100) % 100, number % 100
    datetime.date(year, month, day)
    return f"{year:04d}-{month:02d}-{day:02d}"


def safe_iso(value):
    try:
        return d2iso(value)
    except (TypeError, ValueError, OverflowError):
        return None


def load_rows(db_path):
    con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        cur = con.cursor()
        accounts, name_of = read_accounts(cur)
        txns = read_txns(cur, name_of)
    finally:
        con.close()
    return accounts, txns


def read_accounts(cur):
    accounts, name_of = [], {}
    for aid, name, off, typ, bal in cur.execute(ACCOUNT_SQL):
        accounts.append({"id": aid, "name": name, "type": typ or "other",
                         "offbudget": bool(off), "balance_cents": bal})
        name_of[aid] = name
    return accounts, name_of


def read_txns(cur, name_of):
    txns = []
    for tid, acct, date, amt, sbf, payee in cur.execute(TXN_SQL):
        iso = safe_iso(date)
        if iso is None:
            continue
        txns.append({"id": tid, "account_id": acct, "account": name_of.get(acct),
                     "date": iso, "payee": payee or "—",
                     "amount_cents": amt, "starting_balance": bool(sbf)})
    return txns


def resolve_db(here):
    cfg_path = os.path.join(here, "budget.config.json")
    if not os.path.exists(cfg_path):
        return os.path.expanduser(os.environ.get("WNAC_DB") or "")
    with open(cfg_path) as handle:
        cfg = json.load(handle)
    return os.path.expanduser(os.environ.get("WNAC_DB") or cfg.get("db_path", ""))


def emit(out_path, rows, now):
    accounts, txns = rows
    payload = {"schema_version": 1, "generated_at": now.astimezone().isoformat(timespec="seconds"),
               "currency": "USD", "accounts": accounts, "transactions": txns}
    with open(out_path, "w") as handle:
        json.dump(payload, handle, indent=1)
    sys.stdout.write(f"wrote {out_path}: {len(accounts)} accounts, {len(txns)} transactions\n")
    for acct in accounts:
        sys.stdout.write(f"  {acct['name']:18} ${acct['balance_cents'] / 100:>10,.2f}\n")


def main(here=None):
    here = here or HERE
    db_path = resolve_db(here)
    if not db_path or not os.path.exists(db_path):
        sys.exit('WNAC import: set your data-engine DB path via $WNAC_DB or '
                 'budget.config.json:"db_path" (see budget.config.example.json). '
                 'No path is committed — your finances stay local.')
    rows = load_rows(db_path)
    emit(os.path.join(here, "data.json"), rows, datetime.datetime.now())


if __name__ == "__main__":
    main()
