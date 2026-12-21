"""Chrome DevTools pipe for one long-lived headless browser."""
import json
import os
import select
import shutil
import subprocess
import sys
import time

TRAMPOLINE = (
    "import os,sys\n"
    "r=int(sys.argv[1]); w=int(sys.argv[2])\n"
    "os.dup2(r,3)\n"
    "os.dup2(w,4)\n"
    "[os.close(fd) for fd in (r,w) if fd not in (3,4)]\n"
    "os.execv(sys.argv[3], sys.argv[3:])\n"
)


def browser_call(session, method, params):
    return rpc(session, method, {"params": params, "page": False})


def page_call(session, method, params):
    return rpc(session, method, {"params": params, "page": True})


def rpc(session, method, options):
    session["nid"] += 1
    spec = {
        "session": session, "id": session["nid"], "method": method,
        "params": options["params"], "page": options["page"],
    }
    send(session, envelope(spec))
    return take_result(session, spec["id"])


def envelope(spec):
    msg = {"id": spec["id"], "method": spec["method"]}
    if spec["params"] is not None:
        msg["params"] = spec["params"]
    if spec["page"]:
        msg["sessionId"] = spec["session"]["sid"]
    return msg


def send(session, msg):
    os.write(session["write"], json.dumps(msg).encode() + b"\0")


def take_result(session, ident):
    while True:
        msg = read_msg(session)
        if msg.get("id") != ident:
            continue
        if "error" in msg:
            raise RuntimeError(err_text(session, str(msg["error"])))
        return msg["result"]


def read_msg(session):
    deadline = time.perf_counter() + 20
    pull_until_nul(session, deadline)
    raw, rest = session["buf"].split(b"\0", 1)
    session["buf"] = rest
    return json.loads(raw)


def pull_until_nul(session, deadline):
    while b"\0" not in session["buf"]:
        session["buf"] += read_chunk(session, deadline)


def read_chunk(session, deadline):
    remain = deadline - time.perf_counter()
    if remain <= 0:
        raise RuntimeError(err_text(session, "chrome probe timed out"))
    ready, _, _ = select.select([session["read"]], [], [], remain)
    if not ready:
        raise RuntimeError(err_text(session, "chrome probe timed out"))
    chunk = os.read(session["read"], 1 << 20)
    if chunk == b"":
        raise RuntimeError(err_text(session, "chrome probe closed"))
    return chunk


def err_text(session, reason):
    path = session.get("err")
    if not path or not os.path.exists(path):
        return reason
    with open(path, errors="replace") as handle:
        tail = handle.read()[-800:]
    return reason + "\n" + tail


def pipe_ends():
    read_from_chrome, write_by_chrome = os.pipe()
    read_by_chrome, write_to_chrome = os.pipe()
    os.set_inheritable(read_by_chrome, True)
    os.set_inheritable(write_by_chrome, True)
    return {
        "read": read_from_chrome, "write": write_to_chrome,
        "child_read": read_by_chrome, "child_write": write_by_chrome,
    }


def launch(pipes, profile):
    err = open(os.path.join(profile, "chrome.err"), "w")
    try:
        return subprocess.Popen(
            chrome_cmd(pipes, profile), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=err, pass_fds=(pipes["child_read"], pipes["child_write"]),
            close_fds=True, start_new_session=True,
        )
    finally:
        err.close()


def chrome_cmd(pipes, profile):
    return [
        sys.executable, "-c", TRAMPOLINE, str(pipes["child_read"]), str(pipes["child_write"]),
        chrome_bin(), "--headless=new", "--disable-gpu", "--no-sandbox", "--disable-dev-shm-usage",
        "--lang=en-US", "--user-data-dir=" + profile, "--remote-debugging-pipe",
    ]


def chrome_bin():
    candidates = (
        "/usr/bin/google-chrome-stable", "/usr/bin/google-chrome",
        "/usr/bin/chromium-browser", "/usr/bin/chromium",
    )
    for candidate in candidates:
        if os.path.exists(candidate) and os.access(candidate, os.X_OK):
            return candidate
    return chrome_on_path()


def chrome_on_path():
    for name in ("google-chrome-stable", "google-chrome", "chromium-browser", "chromium"):
        found = shutil.which(name)
        if found:
            return found
    raise RuntimeError("chrome not found")


def stop_proc(session):
    proc = session["proc"]
    if proc.poll() is not None:
        return
    proc.kill()
    wait_proc(proc)


def wait_proc(proc):
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        return
