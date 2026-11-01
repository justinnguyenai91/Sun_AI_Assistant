#!/usr/bin/env python3
"""Post-deploy probe (KE-HOACH 1.4): sign in to MES as the regular `aidev` account,
then ask Sun a few questions through the FRONTEND path (nginx /analyze), the way a
real user does. Replaces the manual FE check (LUAT E5).

Safety:
  - The login file ~/.sun_ct9_mes_login (2 lines MES_USER=..., MES_PASS=...) is read
    once into memory and NEVER deleted or copied. It must be a regular file owned by
    this user with mode 600.
  - No password, token or API key is ever printed or written; the final secret scan
    checks everything this script printed.
  - MES answers 401 unauthorized_user_already_logged_in when the account has a live
    session elsewhere: the probe signs in again ONCE with removeSession: true (owner
    01/11: aidev is the owner's own account, kicking its old session is fine). Pass
    --no-remove-session to stop with exit 3 instead.

Run from the repo root with the venv python:
  .venv/bin/python Tools/aidev_probe.py --token-path data.accessToken [--role-path data.roles.*.name]

Exit codes: 0 all checks passed; 1 a check failed; 2 bad setup (args, files, URL);
3 MES refused the login (401 / 403, or already logged in with --no-remove-session); 5 the secret scan matched.
"""
import argparse
import io
import json
import os
import stat
import sys
import urllib.error
import urllib.request
from urllib.parse import urlsplit

LOGIN_FILE = os.path.expanduser("~/.sun_ct9_mes_login")
LOGIN_PATH = "/api/rest/authentication/login"
LOGIN_HEADERS = {"FeatureCode": "user.create", "ScreenId": "login"}
ALREADY_LOGGED_IN = "unauthorized_user_already_logged_in"
DEFAULT_ENV = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                           ".claude", "worktrees", "deploy", "Backend", ".env.docker")
DEFAULT_FE = "http://127.0.0.1:18081"
DEFAULT_QUESTIONS = ("xin chào", "sản lượng hôm nay của TMS", "today's output at TMS")
TIMEOUT = 120
# Answers that mean the probe did NOT reach real data: MES down, permission refused,
# token refused. Taken from the shared answer-template source (all locales), so a
# wording change there needs no change here.
ERROR_TEMPLATES = ("ds_loi_mes", "ds_khong_quyen", "token_het_han")
EXIT_OK, EXIT_FAIL, EXIT_SETUP, EXIT_LOGIN, EXIT_SECRET = 0, 1, 2, 3, 5


class Stop(Exception):
    def __init__(self, code, msg):
        super().__init__(msg)
        self.code = code


def read_kv(path):
    out = {}
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                out[k.strip()] = v.strip().strip("'\"")
    return out


def read_login(path):
    """(user, password) from the login file; refuses a file that is not a private regular file."""
    try:
        st = os.lstat(path)
    except OSError:
        raise Stop(EXIT_SETUP, "login file missing")
    if not stat.S_ISREG(st.st_mode) or st.st_uid != os.getuid() or stat.S_IMODE(st.st_mode) != 0o600:
        raise Stop(EXIT_SETUP, "login file must be a regular file of this user with mode 600")
    kv = read_kv(path)
    if not kv.get("MES_USER") or not kv.get("MES_PASS"):
        raise Stop(EXIT_SETUP, "login file needs MES_USER and MES_PASS lines")
    return kv["MES_USER"], kv["MES_PASS"]


def mes_prod_url(env):
    """TMS production base URL from MES_FACTORY_BASE_URLS (key TMS, then FAC01_PROD). Never the test URL."""
    try:
        urls = json.loads(env.get("MES_FACTORY_BASE_URLS") or "{}")
    except ValueError:
        urls = {}
    base = str(urls.get("TMS") or urls.get("FAC01_PROD") or "").strip().rstrip("/")
    parts = urlsplit(base)
    if parts.scheme not in ("http", "https") or not parts.hostname or "@" in parts.netloc or "?" in base:
        raise Stop(EXIT_SETUP, "no valid TMS production MES URL in MES_FACTORY_BASE_URLS")
    return base


def by_path(node, path):
    """Values at a dotted path; '*' walks every list item: data.roles.*.name."""
    cur = [node]
    for part in [p for p in path.split(".") if p]:
        nxt = []
        for c in cur:
            if part == "*" and isinstance(c, list):
                nxt.extend(c)
            elif isinstance(c, dict) and part in c:
                nxt.append(c[part])
        cur = nxt
    return cur


def post_json(url, payload, headers):
    """(HTTP status, parsed JSON or None). Network errors raise Stop with the error type only."""
    rq = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"), method="POST",
                                headers=dict({"Content-Type": "application/json", "Accept": "application/json"}, **headers))
    try:
        with urllib.request.urlopen(rq, timeout=TIMEOUT) as r:
            code, raw = r.status, r.read()
    except urllib.error.HTTPError as e:
        code, raw = e.code, e.read()
    except Exception as e:  # noqa: BLE001 - the message may carry the URL
        raise Stop(EXIT_FAIL, "request error %s" % type(e).__name__)
    try:
        return code, json.loads(raw.decode("utf-8"))
    except ValueError:
        return code, None


def _status(body):
    return body.get("statusCode") if isinstance(body, dict) else None


def login(base, user, password, token_path, role_path, remove_session=True, out=None):
    code, body = post_json(base + LOGIN_PATH, {"email": user, "password": password}, LOGIN_HEADERS)
    if code != 200 and _status(body) == ALREADY_LOGGED_IN:
        if not remove_session:
            raise Stop(EXIT_LOGIN, "MES: aidev already logged in elsewhere; stopped (--no-remove-session)")
        if out is not None:
            out.write("LOGIN: already logged in elsewhere, retrying once with removeSession\n")
        code, body = post_json(base + LOGIN_PATH, {"email": user, "password": password, "removeSession": True},
                               LOGIN_HEADERS)
    if code != 200:
        raise Stop(EXIT_LOGIN, "MES login refused: HTTP %d %s" % (code, _status(body)))
    tokens = [t for t in by_path(body, token_path) if isinstance(t, str) and t.strip()]
    if len(tokens) != 1:
        raise Stop(EXIT_FAIL, "expected exactly one token string at --token-path, found %d" % len(tokens))
    roles = [str(r) for r in by_path(body, role_path)] if role_path else []
    return tokens[0].strip(), roles


def error_texts():
    """Every locale's text of ERROR_TEMPLATES; empty when the Backend source is not importable."""
    backend = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "Backend")
    if backend not in sys.path:
        sys.path.insert(0, backend)
    try:
        from app.ai import khung_tra_loi as ktl
    except Exception:  # noqa: BLE001
        return []
    texts = []
    for key in ERROR_TEMPLATES:
        for t in ktl._CAU.get(key, ()):
            if isinstance(t, str) and t.strip():
                texts.append(t.split("%(")[0].strip())
    return [t for t in texts if len(t) >= 12]


def ask(fe, api_key, token, question, errors=()):
    """One /analyze call through nginx; returns a list of failed check names."""
    code, body = post_json(fe + "/analyze", {"input": question, "context": {
        "factoryCode": "FAC01", "mesToken": token, "locale": "vi"}}, {"Authorization": "Bearer " + api_key})
    fails = []
    if code != 200:
        fails.append("http_%d" % code)
    if not isinstance(body, dict):
        fails.append("not_json")
    else:
        text = body.get("chat_text")
        if not isinstance(text, str) or not text.strip():
            fails.append("empty_chat_text")
        elif "Traceback" in text:
            fails.append("traceback_in_answer")
        elif any(e in text for e in errors):
            fails.append("error_answer")
    return fails


def healthz(fe):
    try:
        with urllib.request.urlopen(fe + "/healthz", timeout=30) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code
    except Exception:  # noqa: BLE001
        return 0


def run(args, out, secrets):
    env = read_kv(args.env_file)
    keys = [k.strip() for k in str(env.get("API_KEYS") or "").split(",") if k.strip()]
    if not keys:
        raise Stop(EXIT_SETUP, "no API_KEYS in the env file")
    secrets.append(keys[0])
    base = mes_prod_url(env)
    user, password = read_login(args.login_file)
    secrets.extend([user, password])
    token, roles = login(base, user, password, args.token_path, args.role_path, not args.no_remove_session, out)
    secrets.append(token)
    if args.role_path:
        out.write("ROLES: %s\n" % (", ".join(roles) or "(none)"))
    failed = 0
    hz = healthz(args.fe_url)
    out.write("HEALTHZ via FE: %d\n" % hz)
    if hz != 200:
        failed += 1
    errors = error_texts()
    if not errors:
        out.write("NOTE: error templates not loaded, error answers are not detected\n")
    for i, q in enumerate(args.question or DEFAULT_QUESTIONS, 1):
        fails = ask(args.fe_url, keys[0], token, q, errors)
        out.write("Q%d %s%s\n" % (i, "OK" if not fails else "FAIL ", ",".join(fails)))
        failed += bool(fails)
    out.write("SUMMARY: %d failed\n" % failed)
    return EXIT_OK if not failed else EXIT_FAIL


def scan(text, secrets):
    """Number of secret values found in the printed text (values themselves are never shown)."""
    return sum(1 for s in secrets if s and len(s) >= 3 and s in text)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--token-path", required=True, help="dotted JSON path to the token in the login answer")
    ap.add_argument("--role-path", default="", help="dotted JSON path to role names (optional, '*' for lists)")
    ap.add_argument("--fe-url", default=DEFAULT_FE)
    ap.add_argument("--env-file", default=DEFAULT_ENV)
    ap.add_argument("--login-file", default=LOGIN_FILE)
    ap.add_argument("--no-remove-session", action="store_true", help="stop instead of kicking an existing session")
    ap.add_argument("--question", action="append", help="question to ask (repeatable); default 3 fixed questions")
    args = ap.parse_args(argv)
    out, secrets = io.StringIO(), []
    try:
        code = run(args, out, secrets)
    except Stop as e:
        out.write("STOP: %s\n" % e)
        code = e.code
    finally:
        text = out.getvalue()
        hits = scan(text, secrets)
        secrets.clear()
    if hits:
        print("SECRET SCAN: %d match(es) - output withheld" % hits)
        return EXIT_SECRET
    sys.stdout.write(text)
    print("SECRET SCAN: 0 matches")
    return code


if __name__ == "__main__":
    sys.exit(main())
