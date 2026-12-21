"""Adversarial page fixtures. Payees and memos are synthetic."""
import os

from ledger import build_insights
from tests.invariant_rows import plain_cfg, txn
from tests.support import render_at, sample_data, sample_ins, script_value


def page_payloads(rng):
    payloads = [
        "zzPAYEE</script><script>alert(1)</script>zz",
        "zzPAYEE</SCRIPT>zz",
        "zzPAYEE<img src=x onerror=alert(1)>zz",
        "zzMEMO<!--break-->zz",
        "zzPAYEE&amp;zz",
        "zzQUOTE\"'\\zz",
        "zzLINE\u2028zz",
        "zzPAYEE<b>Odd</b>zz",
    ]
    alphabet = list("abc<>&\"'/") + ["script", "SCRIPT"]
    for _ in range(8):
        payloads.append("".join(rng.choice(alphabet) for _ in range(rng.randint(1, 24))))
    return payloads


def closed_pages(dest, payloads):
    prev = os.environ.pop("WNAC_JOURNAL", None)
    try:
        html, again, pipe, pipe_again = render_both(dest, payloads)
    finally:
        restore_journal(prev)
    assert html == again
    assert pipe == pipe_again
    return html, pipe


def render_both(dest, payloads):
    spec = attack_spec(payloads)
    html, _stale = render_at(dest, spec)
    again, _stale = render_at(dest, spec)
    pipe = pipeline_page(dest, payloads[0])
    pipe_again = pipeline_page(dest, payloads[0])
    return html, again, pipe, pipe_again


def restore_journal(prev):
    if prev is None:
        os.environ.pop("WNAC_JOURNAL", None)
        return
    os.environ["WNAC_JOURNAL"] = prev


def check_direct(html, payloads):
    assert "\u2028" not in html
    assert "\u2029" not in html
    assert_closed(html, payloads[:8])
    decoded = script_value(html, "const DATA = ")
    payees = [row["payee"] for row in decoded["transactions"] if str(row["id"]).startswith("atk")]
    assert payees == payloads
    assert decoded["transactions"][0]["memo"] == payloads[0]
    journal = script_value(html, "const JOURNAL = ")
    assert journal[0]["title"] == "Memo"
    assert "zzPAYEE&lt;/script&gt;" in journal[0]["html"]
    assert "</script" not in journal[0]["html"].lower()


def check_pipe(pipe, payload):
    assert_closed(pipe, [payload])
    data = script_value(pipe, "const DATA = ")
    assert data["transactions"][0]["payee"] == payload
    assert payload in script_value(pipe, "const INS = ")["narrative"]


def attack_spec(payloads):
    data = sample_data()
    data["accounts"] = [{**data["accounts"][0], "name": payloads[2]}] + data["accounts"][1:]
    data["transactions"] = [dict(row, memo=payloads[0]) for row in data["transactions"]]
    data["transactions"] += [txn(f"atk{i}", "2026-04-01", payload, -10) for i, payload in enumerate(payloads)]
    ins = sample_ins()
    ins["narrative"] = payloads[0]
    ins["paydown"]["name"] = payloads[1]
    ins["spending_by_category"][0]["category"] = payloads[3]
    journal = "\n## 2026-06-01 — Memo\n\nzzPAYEE</script>zz\n"
    return {"data": data, "ins": ins, "journal": journal}


def pipeline_page(dest, payload):
    data = {
        "accounts": [
            {"name": "Checking", "balance_cents": 5000, "type": "cash"},
            {"name": payload, "balance_cents": -1000, "type": "credit"},
        ],
        "transactions": [txn("p0", "2026-05-02", payload, -250)],
    }
    cfg = plain_cfg()
    cfg["goals"] = [{"type": "paydown", "name": payload, "account": "Checking",
                     "start_balance": 50, "monthly": 10}]
    ins = build_insights(data, cfg, [])
    journal = "\n## 2026-06-02 — Memo\n\n" + payload + "\n"
    html, _stale = render_at(dest, {"data": data, "ins": ins, "journal": journal})
    return html


def assert_closed(html, payloads):
    body = script_body(html)
    assert "</script" not in body.lower()
    assert "<script" not in body.lower()
    for payload in payloads:
        assert_payload_closed(body, payload)


def script_body(html):
    lower = html.lower()
    start = lower.find("<script>")
    end = lower.find("</script>", start)
    assert start != -1
    assert end != -1
    assert lower.count("</script>") == 1
    return html[start + len("<script>"):end]


def assert_payload_closed(body, payload):
    if "<" in payload:
        assert payload not in body
        return
    if "</script" in payload.lower():
        assert payload not in body
