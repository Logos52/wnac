"""Date round-trips and balance conservation for the sqlite export."""
import datetime
import importlib.util
import io
import json
import os
import random
import sqlite3
import tempfile
import unittest
from contextlib import redirect_stdout

from tests.support import ROOT


class ImportOracleTest(unittest.TestCase):
    def test_dates_round_trip(self):
        mod = load_importer()
        day = datetime.date(1970, 1, 1)
        while day <= datetime.date(2099, 12, 31):
            number = day.year * 10000 + day.month * 100 + day.day
            assert mod.d2iso(number) == day.isoformat()
            assert mod.safe_iso(number) == day.isoformat()
            assert mod.d2iso(number) == legacy(number)
            day += datetime.timedelta(days=11)

    def test_invalid_dates_are_none(self):
        mod = load_importer()
        for bad in (20260231, 20261301, 20260001, 0, -5, None, "nope", 100000101, float("inf")):
            assert mod.safe_iso(bad) is None

    def test_random_integers_are_safe(self):
        mod = load_importer()
        rng = random.Random(9)
        for _ in range(200):
            value = rng.randint(-50000000, 25000000)
            got = mod.safe_iso(value)
            if got is None:
                continue
            assert got == legacy(value)
            datetime.date.fromisoformat(got)

    def test_balance_equals_exported_plus_omitted(self):
        mod = load_importer()
        path, expected = sample_db()
        accounts, txns = mod.load_rows(path)
        assert accounts[0]["balance_cents"] == expected["balance"]
        assert [txn["id"] for txn in txns] == expected["ids"]
        assert txns[3]["payee"] == "—"
        opening = next(txn for txn in txns if txn["id"] == "t6")
        assert opening["starting_balance"] is True
        exported = sum(txn["amount_cents"] for txn in txns)
        assert exported + expected["omitted"] == accounts[0]["balance_cents"]
        assert mod.load_rows(path) == (accounts, txns)

    def test_cli_repeat_matches_aside_from_timestamp(self):
        mod = load_importer()
        path, _expected = sample_db()
        dest = tempfile.mkdtemp(prefix="wnac-imp-")
        prev = os.environ.get("WNAC_DB")
        os.environ["WNAC_DB"] = path
        try:
            with redirect_stdout(io.StringIO()):
                mod.main(dest)
                with open(os.path.join(dest, "data.json")) as handle:
                    first = json.load(handle)
                mod.main(dest)
                with open(os.path.join(dest, "data.json")) as handle:
                    second = json.load(handle)
        finally:
            restore_db(prev)
        first.pop("generated_at")
        second.pop("generated_at")
        assert first == second
        assert first["accounts"][0]["name"] == "Sample Checking"


def load_importer():
    path = os.path.join(ROOT, "import.py")
    spec = importlib.util.spec_from_file_location("wnac_import", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("import loader missing")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def legacy(number):
    return f"{number // 10000:04d}-{(number // 100) % 100:02d}-{number % 100:02d}"


def restore_db(prev):
    if prev is None:
        os.environ.pop("WNAC_DB", None)
        return
    os.environ["WNAC_DB"] = prev


def sample_db():
    dest = tempfile.mkdtemp(prefix="wnac-db-")
    path = os.path.join(dest, "budget.sqlite")
    con = sqlite3.connect(path)
    cur = con.cursor()
    cur.executescript("""
        CREATE TABLE accounts (id TEXT, name TEXT, offbudget INTEGER, type TEXT,
                               tombstone INTEGER, sort_order INTEGER);
        CREATE TABLE transactions (id TEXT, acct TEXT, date INTEGER, amount INTEGER,
                                   starting_balance_flag INTEGER, description TEXT,
                                   tombstone INTEGER, sort_order INTEGER);
        CREATE TABLE payees (id TEXT, name TEXT);
        CREATE TABLE payee_mapping (id TEXT, targetId TEXT);
    """)
    cur.execute("INSERT INTO accounts VALUES (?,?,?,?,?,?)",
                ("a1", "Sample Checking", 0, "cash", 0, 1))
    cur.execute("INSERT INTO accounts VALUES (?,?,?,?,?,?)",
                ("a2", "Hidden", 0, "cash", 1, 2))
    cur.execute("INSERT INTO payees VALUES (?,?)", ("p1", "Cafe"))
    cur.execute("INSERT INTO payee_mapping VALUES (?,?)", ("pm1", "p1"))
    rows = [
        ("t7", "a1", 20260302, -1, 0, "pm1", 0, 5),
        ("t1", "a1", 20260302, -100, 0, "pm1", 0, 1),
        ("t6", "a1", 20260301, -3, 1, None, 0, 2),
        ("t2", "a1", 20260115, 250, 0, None, 0, 1),
        ("t3", "a1", None, -5, 0, None, 0, 1),
        ("t4", "a1", 20260231, -7, 0, None, 0, 1),
        ("t5", "a1", 20260302, -9, 0, None, 1, 1),
    ]
    cur.executemany("INSERT INTO transactions VALUES (?,?,?,?,?,?,?,?)", rows)
    con.commit()
    con.close()
    return path, {"balance": 250 - 1 - 100 - 3 - 5 - 7, "omitted": -5 + -7, "ids": ["t7", "t1", "t6", "t2"]}
