"""Tools/aidev_probe.py (KE-HOACH 1.4): fake MES + fake FE on localhost, no real network.

Fake secret values are built by concatenation so this file itself trips no secret scanner.
"""
import contextlib
import importlib.util
import io
import json
import os
import shutil
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
_spec = importlib.util.spec_from_file_location("aidev_probe", os.path.join(ROOT, "Tools", "aidev_probe.py"))
probe = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(probe)

total = 0
fails = 0


def check(name, ok, detail=""):
    global total, fails
    total += 1
    if not ok:
        fails += 1
        print("SAI  %s %s" % (name, detail))
    else:
        print("DAT  %s" % name)


USER = "aidev" + "@example.test"
PASSWORD = "pw" + "-fake-123"
TOKEN = "tok" + "-fake-abcdef"
API_KEY = "key" + "-fake-sun-9"


class State:
    login_mode = "ok"
    answer = "Sản lượng hôm nay: 12"
    login_bodies = []
    login_headers = []
    analyze_bodies = []
    analyze_auth = []


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, obj):
        raw = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        if self.path == "/healthz":
            self._send(200, {"ok": True})
        else:
            self._send(404, {})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        if self.path == probe.LOGIN_PATH:
            State.login_bodies.append(body)
            State.login_headers.append({k: self.headers.get(k) for k in ("FeatureCode", "ScreenId")})
            if State.login_mode == "always_already" or (State.login_mode == "already" and not body.get("removeSession")):
                self._send(401, {"statusCode": "unauthorized_user_already_logged_in"})
            elif body.get("email") == USER and body.get("password") == PASSWORD:
                self._send(200, {"statusCode": "success", "data": {"accessToken": TOKEN, "roles": [{"name": "OPERATOR"}]}})
            else:
                self._send(401, {"statusCode": "unauthorized_username_not_found"})
        elif self.path == "/analyze":
            State.analyze_bodies.append(body)
            State.analyze_auth.append(self.headers.get("Authorization"))
            self._send(200, {"chat_text": State.answer})
        else:
            self._send(404, {})


srv = HTTPServer(("127.0.0.1", 0), Handler)
threading.Thread(target=srv.serve_forever, daemon=True).start()
URL = "http://127.0.0.1:%d" % srv.server_port

tmp = tempfile.mkdtemp(prefix="aidev_probe_")
try:
    env_file = os.path.join(tmp, "env")
    with open(env_file, "w") as f:
        f.write("API_KEYS=%s,other\nMES_FACTORY_BASE_URLS=%s\nMES_TEST_URL=http://test.invalid\n"
                % (API_KEY, json.dumps({"TMS": URL})))
    login_file = os.path.join(tmp, "login")
    with open(login_file, "w") as f:
        f.write("MES_USER=%s\nMES_PASS=%s\n" % (USER, PASSWORD))
    os.chmod(login_file, 0o600)

    def run(*extra):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = probe.main(["--token-path", "data.accessToken", "--fe-url", URL, "--env-file", env_file,
                               "--login-file", login_file] + list(extra))
        return code, buf.getvalue()

    def reset():
        State.login_mode, State.answer = "ok", "Sản lượng hôm nay: 12"
        for lst in (State.login_bodies, State.login_headers, State.analyze_bodies, State.analyze_auth):
            lst.clear()

    # 1. happy path
    reset()
    code, out = run("--role-path", "data.roles.*.name")
    check("ok: exit 0", code == 0, out)
    check("ok: 3 questions OK + healthz", out.count(" OK") == 3 and "HEALTHZ via FE: 200" in out, out)
    check("ok: role names printed", "ROLES: OPERATOR" in out, out)
    check("ok: no secret in output", not any(s in out for s in (USER, PASSWORD, TOKEN, API_KEY)), out)
    check("ok: secret scan line", "SECRET SCAN: 0 matches" in out, out)
    check("ok: login body has exactly email + password", State.login_bodies == [{"email": USER, "password": PASSWORD}],
          str(State.login_bodies))
    check("ok: login headers FeatureCode/ScreenId",
          State.login_headers == [{"FeatureCode": "user.create", "ScreenId": "login"}], str(State.login_headers))
    check("ok: analyze carries mesToken + FAC01", all(b["context"].get("mesToken") == TOKEN
          and b["context"].get("factoryCode") == "FAC01" for b in State.analyze_bodies) and len(State.analyze_bodies) == 3)
    check("ok: analyze uses the first API key", State.analyze_auth == ["Bearer " + API_KEY] * 3, str(State.analyze_auth))
    check("ok: login file kept", os.path.exists(login_file))

    # 2. already logged in: one retry with removeSession true (owner 01/11), then proceed
    reset()
    State.login_mode = "already"
    code, out = run()
    check("already: exit 0 after one removeSession retry", code == 0, out)
    check("already: exactly 2 logins, only the second with removeSession",
          len(State.login_bodies) == 2 and "removeSession" not in State.login_bodies[0]
          and State.login_bodies[1].get("removeSession") is True, str(State.login_bodies))
    check("already: no secret in output", not any(x in out for x in (USER, PASSWORD, TOKEN, API_KEY)), out)
    check("already: login file kept", os.path.exists(login_file))

    # 2b. still refused after the retry: stop, no third login, no question
    reset()
    State.login_mode = "always_already"
    code, out = run()
    check("always already: exit 3, 2 logins, no question", code == probe.EXIT_LOGIN and len(State.login_bodies) == 2
          and State.analyze_bodies == [], out)

    # 2c. --no-remove-session: stop after the first refusal
    reset()
    State.login_mode = "already"
    code, out = run("--no-remove-session")
    check("no-remove-session: exit 3, one login, no removeSession", code == probe.EXIT_LOGIN
          and len(State.login_bodies) == 1 and "removeSession" not in json.dumps(State.login_bodies), out)

    # 3. traceback in an answer fails the probe
    reset()
    State.answer = "Traceback (most recent call last): boom"
    code, out = run()
    check("traceback: exit 1", code == probe.EXIT_FAIL and "traceback_in_answer" in out, out)

    # 3b. an MES-error template answer is not a pass (all locales of the shared template)
    from app.ai import khung_tra_loi as ktl
    for loc in ("vi", "en"):
        reset()
        State.answer = ktl.cau("ds_loi_mes", loc)
        code, out = run()
        check("error answer %s: exit 1" % loc, code == probe.EXIT_FAIL and "error_answer" in out, out)

    # 4. wrong token path
    reset()
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = probe.main(["--token-path", "data.nope", "--fe-url", URL, "--env-file", env_file, "--login-file", login_file])
    check("bad token path: exit 1, no question", code == probe.EXIT_FAIL and State.analyze_bodies == [], buf.getvalue())

    # 5. login file not private -> refused before any request, file kept
    reset()
    os.chmod(login_file, 0o644)
    code, out = run()
    check("mode 644: exit 2, no login request", code == probe.EXIT_SETUP and State.login_bodies == [], out)
    check("mode 644: file kept", os.path.exists(login_file))
    os.chmod(login_file, 0o600)

    # 6. no production URL: never falls back to MES_TEST_URL
    reset()
    env2 = os.path.join(tmp, "env2")
    with open(env2, "w") as f:
        f.write("API_KEYS=%s\nMES_TEST_URL=%s\n" % (API_KEY, URL))
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = probe.main(["--token-path", "data.accessToken", "--fe-url", URL, "--env-file", env2, "--login-file", login_file])
    check("no prod URL: exit 2, test URL not used", code == probe.EXIT_SETUP and State.login_bodies == [], buf.getvalue())

    # 7. secret scan withholds output if a secret would be printed
    reset()
    code, out = run("--role-path", "data.accessToken")
    check("leak: output withheld, exit 5", code == probe.EXIT_SECRET and TOKEN not in out, out)
finally:
    srv.shutdown()
    shutil.rmtree(tmp, ignore_errors=True)

print("TONG: %d kiem, %d sai" % (total, fails))
print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
