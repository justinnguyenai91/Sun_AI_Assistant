# -*- coding: utf-8 -*-
"""Screen auth path: header via auth_plan, cache by token, LOI_KHAI_BAO out.

Covers the BAI 54 screen-path fixes (KHOAN-GOP9-SUA-MAN-HINH-V2):
- the screen header is built by auth_plan.authorization (the asking
  user's token), and the gateway receives exactly that header;
- the role cache never mixes two users: two tokens fetch twice, and a
  call without a token never reuses a token user's cached role;
- a declaration error (LOI_KHAI_BAO) propagates unchanged through
  get_role_screens and answer_screen_question, never as RoleUnknown;
- a network error becomes RoleUnknown("request_error") from
  get_role_screens, and a blocked "role_unknown" answer from
  answer_screen_question.

Expectations come from the task text, not from the product code: the
MES gateway is replaced by a fake that records every call, so a
cached role fetch shows exactly one call and a fresh token shows a
second one. The cache key's third element is the fingerprint S2 fixed for this
round: sha256 of the full header value read through
auth_plan.doc_header, 16 chars - the same form as the gateway's own
fingerprint, so test_410b's expectation and this test agree. The
behaviour is pinned too (two tokens -> two fetches; no token ->
fresh fetch or a raise, never a silent reuse).

The mutation section at the end restores the broad `except Exception`
in role_screens and requires the LOI_KHAI_BAO case to go red there.
(The hand-built Bearer form cannot be caught by value: it builds the
same header string, so it is caught by the BAI 54 R1 AST scan instead.)

Run: cd Backend && python tests/test_screen_auth_header.py
"""
import asyncio
import hashlib
import importlib.util
import json
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(HERE)
sys.path.insert(0, BACKEND)
os.environ["HOI_MAN_HINH"] = "1"

from app.adapters import auth_plan, mes_gateway, mes_token  # noqa: E402
from app.adapters.auth_plan import LOI_KHAI_BAO  # noqa: E402
from app.mes_screens import catalog as cat  # noqa: E402
from app.mes_screens import role_screens as rs  # noqa: E402
from app.mes_screens import screen_service as svc  # noqa: E402

fails = 0
total = 0


def check(name, cond, detail=""):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, detail)


def run(coro):
    return asyncio.run(coro)


class FakeResponse:
    def __init__(self, status_code, text):
        self.status_code = status_code
        self.text = text
        self.url = None


class FakeGateway:
    def __init__(self, status_code=200, body=None, exc=None):
        self.calls = []
        self.status_code = status_code
        self.body = body
        self.exc = exc

    async def request(self, method, url, *, params=None, headers=None, **kw):
        self.calls.append({"method": method, "url": url,
                           "params": params, "headers": headers})
        if self.exc is not None:
            raise self.exc
        text = self.body if isinstance(self.body, str) else json.dumps(self.body)
        return FakeResponse(self.status_code, text)


REAL_REQUEST = mes_gateway.request


def install(fake):
    mes_gateway.request = fake.request


def restore():
    mes_gateway.request = REAL_REQUEST


def use_env(**kw):
    for key in ("MES_FACTORY_BASE_URLS", "MES_FACTORY_ROUTES",
                "EXTERNAL_API_BASE_URL", "EXTERNAL_API_PREFIX",
                "MES_FACTORY_DEFAULT_PARAMS"):
        os.environ.pop(key, None)
    os.environ.update(kw)


def fake_body():
    profile = {"code": "ROLE1", "name": "Operator",
               "featureGroupPermission": [
                   {"code": "X1", "name": "Production", "kind": "MENU",
                    "permissions": ["READ"], "description": "/pages/X1"}]}
    return {"data": {"profile": profile}}


EMAIL = "screen-auth-user@example.invalid"
TOKEN_A = "USER-TOKEN-AUTH-A"
TOKEN_B = "USER-TOKEN-AUTH-B"


def header_for(token):
    with auth_plan.nguoi_hoi({"mesToken": token}):
        return {"Authorization": auth_plan.authorization(None)}


def set_base_urls():
    """Fake MES base URLs: the role fetch only needs a URL to exist."""
    use_env(MES_FACTORY_BASE_URLS=json.dumps(
        {"FAC01": "http://fac01.example.invalid",
         "DJVN1": "http://djvn1.example.invalid"}),
        EXTERNAL_API_PREFIX="")


set_base_urls()


# --- header built by auth_plan reaches the gateway ---------------------------
headers_a = header_for(TOKEN_A)
check("authorization(None) builds Bearer <asking user token>",
      headers_a == {"Authorization": "Bearer " + TOKEN_A}, repr(headers_a))
rs.clear_role_cache()
fake = FakeGateway(body=fake_body())
install(fake)
try:
    with auth_plan.nguoi_hoi({"mesToken": TOKEN_A}):
        got = run(rs.get_role_screens("TMS", EMAIL, headers_a))
finally:
    restore()
check("the gateway receives exactly the auth_plan header",
      len(fake.calls) == 1
      and fake.calls[0]["headers"] == {"Authorization": "Bearer " + TOKEN_A},
      repr(fake.calls))
check("the fetched role is the parsed fake role",
      got.role_code == "ROLE1" and got.screens == {"X1": "Production"},
      repr(got))

# --- cache: same token fetches once, another token fetches again -------------
rs.clear_role_cache()
fake = FakeGateway(body=fake_body())
install(fake)
try:
    run(rs.get_role_screens("TMS", EMAIL, header_for(TOKEN_A)))
    run(rs.get_role_screens("TMS", EMAIL, header_for(TOKEN_A)))
finally:
    restore()
check("two calls with the same token hit the gateway once",
      len(fake.calls) == 1, "calls=%d" % len(fake.calls))
fake_b = FakeGateway(body=fake_body())
install(fake_b)
try:
    run(rs.get_role_screens("TMS", EMAIL, header_for(TOKEN_B)))
finally:
    restore()
check("a different token does not reuse the cached role",
      len(fake_b.calls) == 1, "calls=%d" % len(fake_b.calls))
check("the cache holds two entries (one per token)",
      len(rs._ROLE_CACHE) == 2, "keys=%r" % (list(rs._ROLE_CACHE),))
want_a = hashlib.sha256(header_for(TOKEN_A)["Authorization"].encode()).hexdigest()[:16]
want_b = hashlib.sha256(header_for(TOKEN_B)["Authorization"].encode()).hexdigest()[:16]
check("the cache keys are the sha256(header)[:16] fingerprints",
      sorted(k[2] for k in rs._ROLE_CACHE) == sorted((want_a, want_b)),
      "keys=%r want=%r" % (list(rs._ROLE_CACHE), (want_a, want_b)))
key_blob = repr(list(rs._ROLE_CACHE.keys()))
check("no raw email or token appears in any cache key",
      EMAIL not in key_blob and TOKEN_A not in key_blob
      and TOKEN_B not in key_blob, key_blob)

# --- no token: never a silent reuse of a token user's cached role -----------
fake0 = FakeGateway(body=fake_body())
install(fake0)
try:
    try:
        run(rs.get_role_screens("TMS", EMAIL, {}))
        no_token_fetched = len(fake0.calls) == 1
        no_token_raised = False
    except LOI_KHAI_BAO:
        no_token_fetched = False
        no_token_raised = True
    except Exception:
        no_token_fetched = False
        no_token_raised = False
finally:
    restore()
check("a call without a token never reuses a token user's cached role",
      no_token_fetched or no_token_raised,
      "fetched=%s raised=%s" % (no_token_fetched, no_token_raised))


# --- LOI_KHAI_BAO propagates (fake gateway raises it) -----------------------
def loi_case(rs_mod):
    """Run the declaration-error case against one role_screens module.

    Returns the number of failures: 0 when TokenHong propagates
    unchanged, 1 when it is swallowed into RoleUnknown or vanishes.
    """
    rs_mod.clear_role_cache()
    fake_err = FakeGateway(exc=mes_token.TokenHong("bad token"))
    install(fake_err)
    try:
        try:
            run(rs_mod.get_role_screens("TMS", EMAIL, header_for(TOKEN_A)))
            return 1  # no error at all: the declaration error vanished
        except rs_mod.RoleUnknown:
            return 1  # swallowed: declaration error became a role failure
        except LOI_KHAI_BAO:
            return 0
        except Exception:
            return 1
    finally:
        restore()


check("TokenHong from the gateway propagates through get_role_screens",
      loi_case(rs) == 0, "loi_case returned failures")


def loi_answer_case():
    """LOI_KHAI_BAO through answer_screen_question (role step first)."""
    rs.clear_role_cache()
    fake_err = FakeGateway(exc=mes_token.TokenHong("bad token"))
    install(fake_err)
    try:
        try:
            run(svc.answer_screen_question(
                "PP02010401", "TMS", EMAIL, {}, header_for(TOKEN_A),
                catalog=cat.Catalog()))
            return 1
        except rs.RoleUnknown:
            return 1
        except LOI_KHAI_BAO:
            return 0
        except Exception:
            return 1
    finally:
        restore()


check("TokenHong propagates through answer_screen_question",
      loi_answer_case() == 0, "loi_answer_case returned failures")


# --- LOI_KHAI_BAO propagates (real gateway, no declaration) -----------------
def undeclared_case():
    """No user declared: the real gateway refuses before any HTTP call."""
    rs.clear_role_cache()
    set_base_urls()
    try:
        try:
            run(rs.get_role_screens(
                "TMS", EMAIL, {"Authorization": "Bearer " + TOKEN_A}))
            return 1
        except rs.RoleUnknown:
            return 1
        except LOI_KHAI_BAO:
            return 0
        except Exception:
            return 1
    finally:
        set_base_urls()


check("undeclared user: declaration error propagates (no gateway call)",
      undeclared_case() == 0, "undeclared_case returned failures")


# --- network error -> RoleUnknown, blocked answer ---------------------------
def network_case(rs_mod):
    rs_mod.clear_role_cache()
    fake_net = FakeGateway(exc=ConnectionError("boom"))
    install(fake_net)
    try:
        try:
            run(rs_mod.get_role_screens("TMS", EMAIL, header_for(TOKEN_A)))
            return 1
        except rs_mod.RoleUnknown as exc:
            return 0 if exc.reason == "request_error" else 1
        except LOI_KHAI_BAO:
            return 1
        except Exception:
            return 1
    finally:
        restore()


check("network error becomes RoleUnknown(request_error)",
      network_case(rs) == 0, "network_case returned failures")

rs.clear_role_cache()
fake_net = FakeGateway(exc=ConnectionError("boom"))
install(fake_net)
try:
    blocked = run(svc.answer_screen_question(
        "PP02010401", "TMS", EMAIL, {}, header_for(TOKEN_A),
        catalog=cat.Catalog()))
finally:
    restore()
check("network error answers blocked role_unknown with the reason",
      isinstance(blocked, dict) and blocked.get("kind") == "blocked"
      and blocked.get("reason") == "role_unknown"
      and blocked.get("detail") == "request_error", repr(blocked))


# --- mutation: restoring the broad except must redden the LOI case -----------
SRC = os.path.join(BACKEND, "app", "mes_screens", "role_screens.py")


def dot_bien(ten, pairs):
    src = open(SRC, encoding="utf-8").read()
    for cu, _moi in pairs:
        if src.count(cu) != 1:
            print("DOT BIEN dot bien %s: khong tim thay dung 1 cho de sua: %r"
                  % (ten, cu[:40]))
            return -1
    for cu, moi in pairs:
        src = src.replace(cu, moi)
    d = tempfile.mkdtemp(prefix="sun_rsauth_db_")
    try:
        p = os.path.join(d, "role_screens_dot_bien.py")
        with open(p, "w", encoding="utf-8") as f:
            f.write(src)
        spec = importlib.util.spec_from_file_location(
            "role_screens_dot_bien_%d" % abs(hash(ten)), p)
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        try:
            return loi_case(m)
        except Exception:
            return -1
    finally:
        shutil.rmtree(d)


MUTATIONS = [
    ("broad except swallows LOI_KHAI_BAO",
     [("    except LOI_KHAI_BAO:\n"
       "        # BAI 54 v5b (R4/R6): a declaration error surfaces unchanged, never\n"
       "        # as a role lookup failure. R6 allows only a bare re-raise here.\n"
       "        raise\n"
       "    except (OSError, httpx.RequestError):\n",
       "    except Exception:\n")]),
]
for ten, pairs in MUTATIONS:
    total += 1
    k = dot_bien(ten, pairs)
    if k <= 0:
        fails += 1
        print("DOT BIEN dot bien '%s' khong lam test HONG (%d loi)" % (ten, k))
    else:
        print("dot bien '%s': do %d ca" % (ten, k))

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
