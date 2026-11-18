# -*- coding: utf-8 -*-
"""KHOAN-MAN-HINH-DUOC-XEM-SUA-V1 — the danh_sach_man_hinh tool.

The new tool lists the MES screens the asking user may view (their own
role joined with the catalog), and answers one-screen permission in the
same branch. Expectations come from the task text, not from the product
code: the role tree and the catalog below are hand-written stubs, so a
screen that is in the catalog but outside the role, a role code outside
the catalog (GROUP node /pages/PROD), a TAB node, a no-READ node and a
duplicate code are all fixed by the task text. No real MES / LLM / DW.

Run: cd Backend && python3 tests/test_man_hinh_duoc_xem.py
"""
import asyncio
import io
import json
import os
import sys
import types

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

API_KEY = "khoa-thu-dsx"
APP_ENV = {
    "BACKEND": "groq", "API_KEYS": API_KEY, "RATE_LIMIT": "100000",
    "ALLOW_ORIGINS": "http://localhost", "PORT": "8000", "REDIS_ENABLED": "false",
    "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false",
    "MES_FACTORY_BASE_URLS": json.dumps({
        "TMS": "http://172.17.0.1:19083", "DJVN": "http://172.17.0.1:19083"}),
    "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1",
    "EXTERNAL_API_PREFIX": "/api/rest/v1", "EXTERNAL_API_TOKEN": "tok-dsx",
    "DATABASE_ENABLED": "false", "DATABASE_URL": "postgresql://x:x@127.0.0.1:1/khong_co",
}
POP = ("MES_FACTORY_DEFAULT_PARAMS", "MES_API_TOKEN", "OEE_API_TOKEN",
       "MES_FACTORY_API_CODES", "TRA_KHO_CHAT")
FLAG = "HOI_MAN_HINH"
SAVED = {k: os.environ.get(k) for k in list(APP_ENV) + list(POP) + [FLAG]}
os.environ.update(APP_ENV)
for _k in POP:
    os.environ.pop(_k, None)

from app.planner import tool_selector as ts  # noqa: E402

fails = 0
total = 0


def check(name, cond, extra=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, extra if extra is not None else "")


def set_flag(value):
    if value is None:
        os.environ.pop(FLAG, None)
    else:
        os.environ[FLAG] = value


def run(coro):
    return asyncio.run(coro)


# ------------------------------------------------------------- groq stub
_stub = types.ModuleType("app.ai.groq_keys")
_stub.GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
_stub.has_keys = lambda: False


async def _nope(*a, **k):
    raise RuntimeError("dsx: Groq must not be called")


def _nope_sync(*a, **k):
    raise RuntimeError("dsx: Groq must not be called")


_stub.chat_async = _nope
_stub.chat_sync = _nope_sync
_stub.soonest_wait = lambda: 0.0
_stub.status = lambda: {}
_stub.keys_overview = lambda: []
sys.modules["app.ai.groq_keys"] = _stub

from app.ai import khung_tra_loi as ktl  # noqa: E402
from app.mes_screens import catalog as cat  # noqa: E402
from app.mes_screens import role_screens as rs  # noqa: E402
from app.mes_screens import screen_service as svc  # noqa: E402
from app.mes_screens.role_screens import RoleScreens, RoleUnknown  # noqa: E402

EMAIL = "user@example.invalid"
HEADERS = {"Authorization": "Bearer USER-TOKEN"}


def _node(name, kind, perms, desc):
    return {"code": name.upper(), "name": name, "kind": kind,
            "permissions": perms, "description": desc}


def _role_tree():
    return [
        _node("Production Order", "MENU", ["READ"], "/pages/PP01020101"),
        _node("G/I Result", "MENU", ["READ"], "/pages/PP02010401"),
        _node("Purchase Order", "MENU", ["READ"], "/pages/MM01010201"),
        _node("Hidden", "MENU", ["READ"], "/pages/PP99999999"),
        _node("Prod Group", "GROUP", ["READ"], "/pages/PROD"),
        _node("Tab Screen", "TAB", ["READ"], "/pages/PP03010101"),
        _node("No Read", "MENU", ["WRITE"], "/pages/PP05010101"),
        _node("Dup", "MENU", ["READ"], "/pages/PP01020101"),
    ]


ROLE = rs.parse_role_tree({"data": {"profile": {"code": "OP", "name": "Operator",
                                                "featureGroupPermission": _role_tree()}}})


def _stub_catalog():
    out = cat.Catalog()
    for code, menu in (("PP01020101", "Production > Production Order"),
                       ("PP02010401", "Production > G/I Result"),
                       ("MM01010201", "Purchase > Purchase Order"),
                       ("PP99999999", ""),
                       ("PP03010101", "Quality > Inspection Result"),
                       ("PP05010101", "Production > Stock Report")):
        out.screens[("FAC01", code)] = cat.Screen("FAC01", code, menu, True, False)
    return out


CAT = _stub_catalog()

# The role fetch must never reach a data API: any read_screen_api call
# raises, so a single call fails the test instead of passing quietly.
READ_CALLS = []
REAL_READ = svc.read_screen_api


async def _fake_read(*a, **k):
    READ_CALLS.append(a)
    raise AssertionError("dsx: read_screen_api must not be called")


svc.read_screen_api = _fake_read

SEEN_HEADERS = []


def _role_ok(factory, email, headers):
    SEEN_HEADERS.append(dict(headers or {}))
    return ROLE


def _role_unknown(factory, email, headers):
    raise RoleUnknown("no_profile")


def _role_error(factory, email, headers):
    raise RuntimeError("boom")


def _role_none(factory, email, headers):
    return None


def _role_empty(factory, email, headers):
    return RoleScreens(role_code="E", role_name="Empty", screens={})


def _role_prod_only(factory, email, headers):
    return RoleScreens(role_code="G", role_name="Group",
                       screens={"PROD": "Prod Group"})


# ------------------------------------------------- (a) the role's own list
SEEN_HEADERS.clear()
READ_CALLS.clear()
r = run(svc.list_viewable_screens("FAC01", EMAIL, HEADERS,
                                  catalog=CAT, get_role=_role_ok))
check("(a) list: ready + no data API read", r.get("kind") == "ready" and r.get("mes_calls") == 0
      and READ_CALLS == [], r)
check("(a) list: the role's own codes only, sorted by (group, name, code)",
      [e["code"] for e in r.get("screens") or []] ==
      ["PP99999999", "PP02010401", "PP01020101", "MM01010201"],
      [e["code"] for e in r.get("screens") or []])
check("(a) list: groups and names come from menu_en",
      [(e["group"], e["name"]) for e in r.get("screens") or []] ==
      [("", None), ("Production", "G/I Result"), ("Production", "Production Order"),
       ("Purchase", "Purchase Order")],
      [(e["group"], e["name"]) for e in r.get("screens") or []])
check("(a) list: GROUP node PROD is dropped, never expanded",
      "PROD" not in [e["code"] for e in r.get("screens") or []]
      and "PP03010101" not in [e["code"] for e in r.get("screens") or []], r)
check("(a) list: the caller's own headers reach the role fetch",
      SEEN_HEADERS == [HEADERS], SEEN_HEADERS)
check("(a) parse: TAB / no-READ / duplicate were skipped by the role parser",
      dict(ROLE.skipped) == {"tab": 1, "no_read": 1, "duplicate_screen": 1},
      dict(ROLE.skipped))

# ------------------------------------------------- (b) the list is blocked
r = run(svc.list_viewable_screens("FAC01", EMAIL, HEADERS,
                                  catalog=CAT, get_role=_role_unknown))
check("(b) list: RoleUnknown -> blocked role_unknown", r.get("kind") == "blocked"
      and r.get("reason") == "role_unknown", r)
check("(b) list: RoleUnknown -> no data API read", READ_CALLS == [], READ_CALLS)
r = run(svc.list_viewable_screens("FAC01", EMAIL, HEADERS,
                                  catalog=CAT, get_role=_role_error))
check("(b) list: role error -> blocked role_error", r.get("kind") == "blocked"
      and r.get("reason") == "role_error", r)
r = run(svc.list_viewable_screens("FAC01", EMAIL, HEADERS,
                                  catalog=CAT, get_role=_role_none))
check("(b) list: no role -> blocked role_unknown", r.get("kind") == "blocked"
      and r.get("reason") == "role_unknown", r)
r = run(svc.check_one_screen("PP01020101", "FAC01", EMAIL, HEADERS,
                             catalog=CAT, get_role=_role_unknown))
check("(b) check: RoleUnknown -> blocked role_unknown", r.get("kind") == "blocked"
      and r.get("reason") == "role_unknown", r)

# ------------------------------------------------- (c) the role is empty
r = run(svc.list_viewable_screens("FAC01", EMAIL, HEADERS,
                                  catalog=CAT, get_role=_role_empty))
check("(c) list: empty role -> empty no_screens", r.get("kind") == "empty"
      and r.get("reason") == "no_screens" and r.get("screens") == [], r)

# ------------------------------------------------- (d) one screen, outside the role
r = run(svc.check_one_screen("PP05010101", "FAC01", EMAIL, HEADERS,
                             catalog=CAT, get_role=_role_ok))
check("(d) check: catalog screen outside the role -> ready, not allowed",
      r.get("kind") == "ready" and r.get("allowed") is False
      and r.get("reason") == "not_allowed" and r.get("mes_calls") == 0, r)
check("(d) check: the entry still names the screen", r.get("entry", {}).get("name") == "Stock Report"
      and r.get("entry", {}).get("code") == "PP05010101", r)
check("(d) check: no data API read", READ_CALLS == [], READ_CALLS)

# -------------------------------------- (e) a role outside the catalog
r = run(svc.list_viewable_screens("FAC01", EMAIL, HEADERS,
                                  catalog=CAT, get_role=_role_prod_only))
check("(e) list: a role outside the catalog -> empty no_catalog_match",
      r.get("kind") == "empty" and r.get("reason") == "no_catalog_match", r)
r = run(svc.check_one_screen("PROD", "FAC01", EMAIL, HEADERS,
                             catalog=CAT, get_role=_role_prod_only))
check("(e) check: a code outside the catalog -> ask unknown_screen",
      r.get("kind") == "ask" and r.get("reason") == "unknown_screen", r)

# -------------------------------------- (f) a missing menu name is not invented
r = run(svc.check_one_screen("PP99999999", "FAC01", EMAIL, HEADERS,
                             catalog=CAT, get_role=_role_ok))
check("(f) check: a missing menu_en leaves the name None",
      r.get("entry", {}).get("name") is None
      and r.get("entry", {}).get("role_path") == "Hidden", r)
LIST = run(svc.list_viewable_screens("FAC01", EMAIL, HEADERS,
                                      catalog=CAT, get_role=_role_ok))
txt = ktl.dong_bang_man_hinh_duoc_xem(LIST.get("screens") or [], "vi")
check("(f) list text: the missing-name line shows CODE (role path)",
      "PP99999999 (Hidden)" in txt, txt)

# -------------------------------------- (g) one screen, three resolutions
r = run(svc.check_one_screen("PP01020101", "FAC01", EMAIL, HEADERS,
                             catalog=CAT, get_role=_role_ok))
check("(g) check: a role screen -> ready, allowed",
      r.get("kind") == "ready" and r.get("allowed") is True
      and r.get("reason") == "allowed" and r.get("mes_calls") == 0, r)
r = run(svc.check_one_screen("Stock Report", "FAC01", EMAIL, HEADERS,
                             catalog=CAT, get_role=_role_ok))
check("(g) check: a menu label resolves to the same not-allowed answer",
      r.get("kind") == "ready" and r.get("allowed") is False
      and r.get("screen") == "PP05010101", r)
r = run(svc.check_one_screen("ZZZ999", "FAC01", EMAIL, HEADERS,
                             catalog=CAT, get_role=_role_ok))
check("(g) check: an unknown span -> ask unknown_screen",
      r.get("kind") == "ask" and r.get("reason") == "unknown_screen"
      and r.get("allowed") is False, r)
check("(g) check: no data API read in any check", READ_CALLS == [], READ_CALLS)

# -------------------------------------- (h) the tool is registered, flag-gated
set_flag("1")
check("(h) tools: danh_sach_man_hinh is registered when the flag is on",
      any(t.get("name") == "danh_sach_man_hinh" for t in ts.tools()), ts.tools())
check("(h) tools: man_hinh is still registered (the trim did not drop it)",
      any(t.get("name") == "man_hinh" for t in ts.tools()), ts.tools())
set_flag(None)
check("(h) tools: danh_sach_man_hinh is hidden when the flag is off",
      all(t.get("name") != "danh_sach_man_hinh" for t in ts.tools()), ts.tools())
set_flag("1")

# -------------------------------------- (i) the prompt block stays small
def _sentences(contract):
    return [s.strip() for s in str(contract).split(". ") if s.strip()]


_tool_contracts = {t.get("name"): t.get("contract") for t in ts.tools()}
ds_contract = _tool_contracts.get("danh_sach_man_hinh") or ""
mh_contract = _tool_contracts.get("man_hinh") or ""
ds_sents = _sentences(ds_contract)
mh_sents = _sentences(mh_contract)
check("(i) prompt: the new contract is exactly 3 sentences", len(ds_sents) == 3, ds_sents)
check("(i) prompt: its 2nd sentence is the when-sentence",
      len(ds_sents) >= 2 and "when" in ds_sents[1], ds_sents)
check("(i) prompt: its 3rd sentence bans substitution because of man_hinh",
      len(ds_sents) >= 3 and "do not use" in ds_sents[2].lower() and "man_hinh" in ds_sents[2]
      and "because" in ds_sents[2], ds_sents)
check("(i) prompt: man_hinh keeps its own 3-sentence shape",
      len(mh_sents) == 3 and "when" in mh_sents[1] and "do not use" in mh_sents[2].lower()
      and "san_luong" in mh_sents[2] and "because" in mh_sents[2], mh_sents)
_doc = ts.tool_contract_block(ts._doc())
check("(i) prompt: the default block lists the new tool",
      "- danh_sach_man_hinh:" in _doc, _doc[:400])
check("(i) prompt: the block fits the 11400-char budget", len(_doc) <= 11400, len(_doc))
set_flag(None)
check("(i) prompt: the block hides the tool when the flag is off",
      "- danh_sach_man_hinh:" not in ts.tool_contract_block(), ts.tool_contract_block()[:400])
set_flag("1")

# -------------------------------------- (j) the layer-C sentences, vi/en/ko
KO = {
    "danh_sach_man_hinh": "\ub2e4\uc74c \ud654\uba74\uc744 \ubcfc \uc218 \uc788\uc2b5\ub2c8\ub2e4:",
    "danh_sach_man_hinh_rong": "\ubcfc \uc218 \uc788\ub3c4\ub85d \ud5c8\uc6a9\ub41c \ud654\uba74\uc774 \uc5c6\uc2b5\ub2c8\ub2e4.",
    "danh_sach_man_hinh_loi": "\ud654\uba74 \ubaa9\ub85d\uc744 \uac00\uc838\uc62c \uc218 \uc5c6\uc2b5\ub2c8\ub2e4.",
    "man_hinh_duoc_xem": "%(screen)s \ud654\uba74\uc744 \ubcfc \uc218 \uc788\uc2b5\ub2c8\ub2e4.",
    "man_hinh_khong_duoc_xem": "%(screen)s \ud654\uba74\uc744 \ubcfc \uc218 \uc5c6\uc2b5\ub2c8\ub2e4.",
    "man_hinh_khong_co": "\uce74\ud0c8\ub85c\uadf8\uc5d0\uc11c %(screen)s \ud654\uba74\uc744 \ucc3e\uc744 \uc218 \uc5c6\uc2b5\ub2c8\ub2e4.",
}
VI = {
    "danh_sach_man_hinh": "Bạn được xem các màn hình sau:",
    "danh_sach_man_hinh_rong": "Bạn chưa được cấp quyền xem màn hình nào.",
    "danh_sach_man_hinh_loi": "Không lấy được danh sách màn hình.",
    "man_hinh_duoc_xem": "Bạn được xem màn hình %(screen)s.",
    "man_hinh_khong_duoc_xem": "Bạn không được xem màn hình %(screen)s.",
    "man_hinh_khong_co": "Không tìm thấy màn hình %(screen)s trong danh mục.",
}
EN = {
    "danh_sach_man_hinh": "You can view the following screens:",
    "danh_sach_man_hinh_rong": "You have not been granted permission to view any screen.",
    "danh_sach_man_hinh_loi": "The screen list could not be retrieved.",
    "man_hinh_duoc_xem": "You can view screen %(screen)s.",
    "man_hinh_khong_duoc_xem": "You cannot view screen %(screen)s.",
    "man_hinh_khong_co": "Screen %(screen)s was not found in the catalog.",
}
for _key in VI:
    check("(j) sentence %s is the fixed vi/en/ko triple" % _key,
          ktl.cau(_key, "vi", screen="X") == VI[_key] % {"screen": "X"}
          and ktl.cau(_key, "en", screen="X") == EN[_key] % {"screen": "X"}
          and ktl.cau(_key, "ko", screen="X") == KO[_key] % {"screen": "X"},
          (ktl.cau(_key, "vi", screen="X"), ktl.cau(_key, "en", screen="X"),
           ktl.cau(_key, "ko", screen="X")))
check("(j) list text: exact vi text, grouped Name (CODE) lines",
      ktl.dong_bang_man_hinh_duoc_xem(LIST.get("screens") or [], "vi") ==
      "Bạn được xem các màn hình sau:\nPP99999999 (Hidden)\nProduction:\n"
      "G/I Result (PP02010401)\nProduction Order (PP01020101)\nPurchase:\n"
      "Purchase Order (MM01010201)", txt)
check("(j) builders: blocked / empty / yes / no / unknown sentences",
      ktl.cau_man_hinh_duoc_xem_chan("role_unknown", "vi") == VI["danh_sach_man_hinh_loi"]
      and ktl.cau_man_hinh_duoc_xem_rong("vi") == VI["danh_sach_man_hinh_rong"]
      and ktl.cau_man_hinh_duoc_xem_quyen("Production Order (PP01020101)", True, "vi")
      == "Bạn được xem màn hình Production Order (PP01020101)."
      and ktl.cau_man_hinh_duoc_xem_quyen("Stock Report (PP05010101)", False, "vi")
      == "Bạn không được xem màn hình Stock Report (PP05010101)."
      and ktl.cau_man_hinh_duoc_xem_khong_ro("ZZZ999", "vi")
      == "Không tìm thấy màn hình ZZZ999 trong danh mục.", "")

# -------------------------------------- (l) _validate keeps the screen
Q_LIST = "Tôi được xem những màn hình nào ở TMS?"
Q_YES = "Tôi có được xem màn hình PP01020101 ở TMS không?"
Q_NAME = "Tôi có được xem màn hình Production Order ở TMS không?"
# _validate keeps the routing key (TMS, the 411a precedent for man_hinh);
# app.py converts it to the API code (FAC01) before the role lookup.
_p = ts._validate({"kind": "data", "tool": "danh_sach_man_hinh", "args": {"factory": "TMS"}},
                  {}, question=Q_LIST)
check("(l) validate: the list ticket is accepted", _p is not None
      and _p.get("tool") == "danh_sach_man_hinh" and _p.get("entity") == "mes_screen"
      and _p.get("args", {}).get("factory") == "TMS" and "screen" not in _p.get("args", {}), _p)
_p = ts._validate({"kind": "data", "tool": "danh_sach_man_hinh",
                  "args": {"factory": "TMS", "screen": "PP01020101"}}, {}, question=Q_YES)
check("(l) validate: a verbatim code screen is kept", _p is not None
      and _p.get("args", {}).get("screen") == "PP01020101", _p)
_p = ts._validate({"kind": "data", "tool": "danh_sach_man_hinh",
                  "args": {"factory": "TMS", "screen": "Production Order"}}, {}, question=Q_NAME)
check("(l) validate: a verbatim menu-name screen is kept", _p is not None
      and _p.get("args", {}).get("screen") == "Production Order", _p)
_p = ts._validate({"kind": "data", "tool": "danh_sach_man_hinh",
                  "args": {"factory": "TMS", "screen": "ZZ99"}}, {}, question=Q_YES)
check("(l) validate: a non-verbatim screen drops to the list, not the tool", _p is not None
      and "screen" not in _p.get("args", {}), _p)
set_flag(None)
check("(l) validate: flag off drops the tool",
      ts._validate({"kind": "data", "tool": "danh_sach_man_hinh", "args": {"factory": "TMS"}},
                   {}, question=Q_LIST) is None)
set_flag("1")

# ------------------------------------------------- (k) /analyze end to end
from _goi_analyze import goi_analyze  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from app import app as appmod  # noqa: E402
from app import history  # noqa: E402
from app.adapters import mes_gateway  # noqa: E402
from app.ai import llm_router, synthesis  # noqa: E402
from app.mes_screens.catalog import load_catalog  # noqa: E402
from app.mes_screens.role_screens import clear_role_cache  # noqa: E402
from app.planner import turn_record  # noqa: E402

REAL_CAT = load_catalog()
CURRENT = {"factory": "TMS", "screen": "",
           "role_codes": {"PP01020101", "PP02010401", "MM01010201"}}


class Ctx:
    saved = {}

    async def get_or_create_conversation(self, **kw):
        return None

    async def save_message(self, **kw):
        return None

    async def get_context(self, session_id):
        return dict(Ctx.saved)

    async def update_context(self, *a, **kw):
        return None

    async def merge_context_with_request(self, session_id, request):
        return request

    async def extract_and_save_context(self, *a, **kw):
        return None

    async def recent_turns(self, *a, **kw):
        return []


class Mes:
    def __init__(self):
        self.urls = []
        self.screen_urls = []
        self.role_headers = []

    async def request(self, method, url, *a, **kw):
        self.urls.append(url)
        if "/user/email/" in url:
            nodes = []
            for code in sorted(CURRENT["role_codes"]):
                scr = REAL_CAT.get("FAC01", code) or REAL_CAT.get("DJVN1", code)
                name = str(scr.menu_en).split(">")[-1].strip() if scr else code
                nodes.append({"name": name, "kind": "PAGE", "permissions": ["READ"],
                              "description": "/pages/" + code, "subFeatures": []})
            self.role_headers.append(kw.get("headers") or {})
            body = {"data": {"profile": {"code": "RDSX", "name": "Tester",
                                          "featureGroupPermission": nodes}}}
            return mes_gateway.CachedResponse(200, json.dumps(body))
        self.screen_urls.append(url)
        return mes_gateway.CachedResponse(200, json.dumps({"rows": [], "total": 0}))


MES = Mes()
REAL_APP = {"intent": appmod.intent_parser.parse, "analysis": synthesis.generate_analysis,
            "ctx": appmod.context_manager, "record": history.record_exchange,
            "route": llm_router.route_llm, "select": ts.select,
            "prior": turn_record.has_prior_table, "req": mes_gateway.request}


async def fake_intent(query):
    return {"intent": "data", "source": "dsx"}


async def fake_record(**kw):
    return None


async def fake_analysis(**kw):
    return "fake analysis"


def fake_route(messages, *a, **kw):
    return "FAKE REPLY"


async def fake_select(user_input, ctx, locale):
    # The ticket is handed to the branch directly: no _validate in the
    # middle, so the branch's own flag / email / factory gates are what
    # the (k) cases exercise. Like 411c, reconcile fills the period from
    # the question text, so the flag-off case (whose question carries a
    # period) passes the period gate and reaches the unsupported path.
    args = {"factory": CURRENT["factory"]}
    if CURRENT["screen"]:
        args["screen"] = CURRENT["screen"]
    plan = {"kind": "data", "tool": "danh_sach_man_hinh",
            "entity": "mes_screen", "args": args}
    return ts.reconcile_with_text(plan, user_input, ctx)


async def fake_prior(session_id, token):
    return False


def _setup(screen, role_codes):
    CURRENT.update({"screen": screen, "role_codes": set(role_codes)})
    MES.urls = []
    MES.screen_urls = []
    MES.role_headers = []
    clear_role_cache()


def _analyze(client, question, locale, session, user=True):
    context = {"mesToken": "token-test-dsx", "locale": locale,
               "session_id": session, "factoryCode": CURRENT["factory"]}
    if user:
        context["userId"] = EMAIL
    r = goi_analyze(client, "/analyze",
                    json={"input": question, "context": context},
                    headers={"Authorization": "Bearer " + API_KEY})
    try:
        body = r.json()
    except Exception:
        body = {}
    return r.status_code, body


def _text(body):
    return str(body.get("chat_text") or "")


try:
    set_flag("1")
    appmod.intent_parser.parse = fake_intent
    synthesis.generate_analysis = fake_analysis
    appmod.context_manager = Ctx()
    history.record_exchange = fake_record
    llm_router.route_llm = fake_route
    ts.select = fake_select
    turn_record.has_prior_table = fake_prior
    mes_gateway.request = MES.request
    client = TestClient(appmod.app, raise_server_exceptions=False)

    # ---------------------------------------------------------- list (vi)
    _setup("", {"PP01020101", "PP02010401", "MM01010201"})
    st, body = _analyze(client, "Tôi được xem những màn hình nào ở TMS?", "vi", "dsx-list-vi")
    check("(k) list vi: HTTP 200", st == 200, st)
    check("(k) list vi: exact grouped text",
          _text(body) == "Bạn được xem các màn hình sau:\nPRODUCTION:\n"
          "G/I Result (PP02010401)\nProduction Order (PP01020101)\nPURCHASE:\n"
          "Purchase Order (MM01010201)", _text(body))
    check("(k) list vi: 3 entries come back",
          [e["code"] for e in (body.get("planner_result") or {}).get("data") or []] ==
          ["PP02010401", "PP01020101", "MM01010201"], body.get("planner_result"))
    check("(k) list vi: decision is a table of the screen entity",
          (body.get("decision") or {}).get("mode") == "table"
          and (body.get("decision") or {}).get("entity") == "mes_screen", body.get("decision"))
    check("(k) list vi: exactly one role fetch, no screen read",
          len(MES.urls) == 1 and MES.screen_urls == [], MES.urls)
    check("(k) list vi: the role fetch carries the asker's own token",
          MES.role_headers == [{"Authorization": "Bearer token-test-dsx"}], MES.role_headers)

    # ---------------------------------------------------------- list (ko)
    _setup("", {"PP01020101", "PP02010401", "MM01010201"})
    st, body = _analyze(client, "TMS에서 볼 수 있는 화면은?", "ko", "dsx-list-ko")
    check("(k) list ko: HTTP 200 + the Korean lead + the codes",
          st == 200 and _text(body).startswith(KO["danh_sach_man_hinh"])
          and "PP01020101" in _text(body) and "MM01010201" in _text(body), _text(body))

    # ---------------------------------------------------------- check yes
    _setup("PP01020101", {"PP01020101", "PP02010401", "MM01010201"})
    st, body = _analyze(client, "Tôi có được xem màn hình PP01020101 ở TMS không?", "vi", "dsx-yes")
    check("(k) check yes: HTTP 200 + the fixed yes sentence",
          st == 200 and _text(body) == "Bạn được xem màn hình Production Order (PP01020101).",
          _text(body))
    check("(k) check yes: no screen read", MES.screen_urls == [], MES.screen_urls)

    # ---------------------------------------------------------- check no
    _setup("PP05010101", {"PP01020101", "PP02010401", "MM01010201"})
    st, body = _analyze(client, "Tôi có được xem màn hình PP05010101 ở TMS không?", "vi", "dsx-no")
    check("(k) check no: the fixed no sentence names the screen",
          _text(body) == "Bạn không được xem màn hình Stock Report (PP05010101).", _text(body))
    check("(k) check no: no screen read", MES.screen_urls == [], MES.screen_urls)

    # ---------------------------------------------------------- check unknown
    _setup("ZZZ999", {"PP01020101", "PP02010401", "MM01010201"})
    st, body = _analyze(client, "Tôi có được xem màn hình ZZZ999 ở TMS không?", "vi", "dsx-unknown")
    check("(k) check unknown: the fixed unknown sentence",
          _text(body) == "Không tìm thấy màn hình ZZZ999 trong danh mục.", _text(body))
    check("(k) check unknown: no screen read", MES.screen_urls == [], MES.screen_urls)

    # ---------------------------------------------------------- no email
    _setup("", {"PP01020101", "PP02010401", "MM01010201"})
    st, body = _analyze(client, "Tôi được xem những màn hình nào ở TMS?", "vi", "dsx-noemail", user=False)
    check("(k) no email: the fixed unavailable sentence, no service call",
          _text(body) == "Không lấy được danh sách màn hình." and MES.urls == [],
          (_text(body), MES.urls))

    # ---------------------------------------------------------- flag off
    set_flag(None)
    _setup("", {"PP01020101", "PP02010401", "MM01010201"})
    # The question carries a period (like 411a E): without one the turn
    # stops at the period gate before it can reach the unsupported path.
    st, body = _analyze(client, "Tôi được xem những màn hình nào ở TMS từ 01/11/2026 đến 07/11/2026?",
                        "vi", "dsx-off")
    check("(k) flag off: no MES call at all", MES.urls == [], MES.urls)
    check("(k) flag off: the unsupported path answers", body.get("error") == "mes_chua_co_api", body)
    check("(k) flag off: the answer names no screen",
          "PP01020101" not in _text(body), _text(body))
    set_flag("1")

    # ---------------------------------------------------------- empty role
    _setup("", set())
    st, body = _analyze(client, "Tôi được xem những màn hình nào ở TMS?", "vi", "dsx-empty")
    check("(k) empty role: the fixed empty sentence, no screen read",
          _text(body) == "Bạn chưa được cấp quyền xem màn hình nào."
          and MES.screen_urls == [], (_text(body), MES.screen_urls))
finally:
    mes_gateway.request = REAL_APP["req"]
    appmod.intent_parser.parse = REAL_APP["intent"]
    synthesis.generate_analysis = REAL_APP["analysis"]
    appmod.context_manager = REAL_APP["ctx"]
    history.record_exchange = REAL_APP["record"]
    llm_router.route_llm = REAL_APP["route"]
    ts.select = REAL_APP["select"]
    turn_record.has_prior_table = REAL_APP["prior"]
    sys.modules.pop("app.ai.groq_keys", None)
    svc.read_screen_api = REAL_READ
    set_flag(SAVED.get(FLAG))
    for _k, _v in SAVED.items():
        if _v is None:
            os.environ.pop(_k, None)
        else:
            os.environ[_k] = _v

print("DAT" if fails == 0 else "HONG", total - fails, "/", total)
sys.exit(0 if fails == 0 else 1)
