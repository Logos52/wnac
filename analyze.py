#!/usr/bin/env python3
"""WNAC analyze (P1): data.json + budget.config.json + brain -> insights.json.

The only nondeterministic stage. P1 uses the offline stub brain (no API key).
Computes: net worth, the flex number, the pay-down goal, spending-by-category,
the follow-the-line series (cumulative spend vs ideal pace), recent txns, narrative.
"""
import json
import os
import sys

from ledger import build_insights
from ledger_rows import usable_txn

HERE = os.path.dirname(os.path.abspath(__file__))


def load_json(path):
    with open(path) as handle:
        return json.load(handle)


def write_json(path, obj):
    with open(path, "w") as handle:
        json.dump(obj, handle, indent=1)


def load_rules(path):
    if not os.path.exists(path):
        return []
    return load_json(path).get("rules", [])


def write_report(out, data):
    worth, budget = out["net_worth"], out["budget"]
    assets, debts = worth["assets_cents"], worth["debts_cents"]
    flex, spent = budget["flex_cents"], budget["spent_cents"]
    final_delta, status = budget["final_delta_cents"], budget["status"]
    tops = ", ".join(f"{row['category']}:${row['cents'] / 100:,.0f}" for row in out["spending_by_category"][:6])
    reviewable = [txn for txn in data["transactions"] if usable_txn(txn) and not txn["starting_balance"]]
    sys.stdout.write(f"display_month={out['display_month']}  net=${(assets - debts) / 100:,.2f}  flex=${flex / 100:,.2f}  "
                     f"spent=${spent / 100:,.2f}  ({status} ${abs(final_delta) / 100:,.2f})\n")
    sys.stdout.write(f"top categories: {tops}\n")
    sys.stdout.write(f"needs_review={out['needs_review']}/{len(reviewable)}   paydown={out['paydown']}\n")


def main(here=None):
    here = here or HERE
    data = load_json(os.path.join(here, "data.json"))
    cfg = load_json(os.path.join(here, "budget.config.json"))
    out = build_insights(data, cfg, load_rules(os.path.join(here, "overrides.json")))
    write_json(os.path.join(here, "insights.json"), out)
    write_report(out, data)


if __name__ == "__main__":
    main()
