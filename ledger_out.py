"""Narrative, recent rows, and the insights object."""
import calendar


def recent_rows(data, categories):
    rows = [txn for txn in data["transactions"] if not txn["starting_balance"]]
    rows.sort(key=lambda txn: txn["date"], reverse=True)
    return [recent_row(txn, categories) for txn in rows[:8]]


def recent_row(txn, categories):
    info = categories[txn["id"]]
    return {"date": txn["date"], "payee": txn["payee"], "account": txn["account"],
            "amount_cents": txn["amount_cents"], "category": info["category"], "applied": info["applied"]}


def review_count(data, categories):
    rows = [txn for txn in data["transactions"] if not txn["starting_balance"]]
    return sum(1 for txn in rows if not categories[txn["id"]]["applied"])


def narrate(facts):
    worth, paydown = facts["worth"], facts["paydown"]
    assets, debts = worth["assets_cents"], worth["debts_cents"]
    disp = facts["disp"]
    mname = (calendar.month_name[int(disp[5:7])] + " " + disp[:4]) if disp else "this month"
    top = facts["by_category"][0]["category"] if facts["by_category"] else "—"
    pd_name = paydown["name"] if paydown else "debt account"
    current = paydown["current_cents"] if paydown else 0
    spent, flex = facts["spent"], facts["flex"]
    final_delta, status = facts["final_delta"], facts["status"]
    return (f"Net worth is ${(assets - debts) / 100:,.0f} — ${assets / 100:,.0f} cash vs "
            f"${debts / 100:,.0f} card debt. In {mname} you spent ${spent / 100:,.0f} against a "
            f"${flex / 100:,.0f} flex target, finishing ${abs(final_delta) / 100:,.0f} {status}. "
            f"Biggest category: {top}. The {pd_name} "
            f"(${current / 100:,.0f}) is the pay-down goal — "
            f"every flex dollar you skip goes at it.")


def assemble(facts, categories):
    data = facts["data"]
    return {"schema_version": 1, "display_month": facts["disp"], "net_worth": facts["worth"],
            "budget": {"income_cents": facts["income"], "fixed_cents": facts["fixed_total"],
                       "goal_cents": facts["goal_total"], "flex_cents": facts["flex"],
                       "spent_cents": facts["spent"], "final_delta_cents": facts["final_delta"],
                       "status": facts["status"]},
            "paydown": facts["paydown"], "spending_by_category": facts["by_category"],
            "monthly_line": {"points": facts["points"]}, "recent": recent_rows(data, categories),
            "needs_review": review_count(data, categories), "narrative": narrate(facts),
            "categories": categories}
