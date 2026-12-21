"""One headless Chrome process for every dashboard probe in this run."""
import atexit
import json
import os
import shutil
import tempfile
import time

from tests.browser_pipe import browser_call, err_text, launch, page_call, pipe_ends, stop_proc

PROBE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "probe.js")
_OPEN = {}
with open(PROBE) as handle:
    PROBE_JS = handle.read()


def probe_page(page_html):
    return read_probe(live_session(), page_html)


def live_session():
    current = _OPEN.get("session")
    if current is not None and current["proc"].poll() is None:
        return current
    if current is not None:
        close_session()
    return start_session()


def start_session():
    hook()
    session = open_session()
    _OPEN["session"] = session
    return session


def hook():
    if _OPEN.get("hooked"):
        return
    atexit.register(close_session)
    _OPEN["hooked"] = True


def open_session():
    pipes = pipe_ends()
    profile = tempfile.mkdtemp(prefix="wnac-chrome-")
    proc = launch(pipes, profile)
    os.close(pipes["child_read"])
    os.close(pipes["child_write"])
    return boot_or_stop(session_record(pipes, profile, proc))


def session_record(pipes, profile, proc):
    return {
        "proc": proc, "write": pipes["write"], "read": pipes["read"], "buf": b"",
        "nid": 0, "sid": None, "token": 0, "profile": profile,
        "err": os.path.join(profile, "chrome.err"),
    }


def boot_or_stop(session):
    try:
        boot(session)
    except (OSError, RuntimeError, json.JSONDecodeError, KeyError):
        stop_proc(session)
        shutil.rmtree(session["profile"], ignore_errors=True)
        raise
    return session


def boot(session):
    browser_call(session, "Browser.getVersion", None)
    created = browser_call(session, "Target.createTarget", {"url": "about:blank"})
    attached = browser_call(session, "Target.attachToTarget", attach_params(created))
    session["sid"] = attached["sessionId"]
    page_call(session, "Page.enable", None)
    page_call(session, "Runtime.enable", None)


def attach_params(created):
    return {"targetId": created["targetId"], "flatten": True}


def close_session():
    session = _OPEN.pop("session", None)
    if session is None:
        return
    stop_proc(session)
    shutil.rmtree(session["profile"], ignore_errors=True)


def read_probe(session, page_html):
    token = next_token(session)
    path = write_page(page_html, token)
    try:
        page_call(session, "Page.navigate", {"url": "file://" + path})
        text = poll_probe(session, token)
    finally:
        shutil.rmtree(os.path.dirname(path), ignore_errors=True)
    return json.loads(text)


def next_token(session):
    session["token"] += 1
    return "p" + str(session["token"])


def write_page(page_html, token):
    dest = tempfile.mkdtemp(prefix="wnac-probe-")
    path = os.path.join(dest, "page.html")
    with open(path, "w") as handle:
        handle.write(bake(page_html, token))
    return path


def bake(page_html, token):
    prefix = "window.__wnacProbeToken=" + json.dumps(token) + ";\n"
    block = "<script>\n" + prefix + PROBE_JS + "\n</script></body>"
    return page_html.replace("</body>", block, 1)


def poll_probe(session, token):
    expr = probe_expr(token)
    deadline = time.perf_counter() + 20
    while time.perf_counter() < deadline:
        value = evaluate(session, expr)
        if isinstance(value, str):
            return value
        time.sleep(0.005)
    raise RuntimeError(err_text(session, "probe missing"))


def probe_expr(token):
    lit = json.dumps(token)
    ready = "window.__wnacProbeToken===" + lit + "&&document.getElementById('probe')"
    return "(" + ready + ")?document.getElementById('probe').textContent:null"


def evaluate(session, expr):
    result = page_call(session, "Runtime.evaluate", {"expression": expr, "returnByValue": True})
    if result.get("exceptionDetails") is not None:
        return None
    return result["result"].get("value")
