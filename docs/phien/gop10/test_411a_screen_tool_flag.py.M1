# -*- coding: utf-8 -*-
"""KHOAN-411A — the MES screen tool (man_hinh) exists only behind HOI_MAN_HINH.

Slice A of design 4.8/4.11: tools.yaml gains a generic requires_flag key and one
man_hinh entry; tool_selector.tools() is the single live filter, so with the flag
off every prompt / schema / enum build is byte-identical to a build from the
original tools.yaml (the same document minus the new entries — chosen over a git
snapshot so the test is self-contained in any tree), and _validate accepts
man_hinh only while the flag is on, with screen checked as a verbatim span of
the question. KHOAN-MAN-HINH-DUOC-XEM-SUA-V1 adds danh_sach_man_hinh behind the
same flag, so 'original' here means minus both screen entries. Slice B (the
executor) is out of scope: with the flag on, a man_hinh turn must land on the
existing unsupported path (mes_chua_co_api), never on a 500. Questions are
synthetic. Run from Backend:
python3 tests/test_411a_screen_tool_flag.py — no Groq / MES / DW / Redis / DB.
"""
import io
import json
import os
import sys
import types

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

API_KEY = "khoa-thu-411a"
APP_ENV = {
    "BACKEND": "groq", "API_KEYS": API_KEY, "RATE_LIMIT": "100000",
    "ALLOW_ORIGINS": "http://localhost", "PORT": "8000", "REDIS_ENABLED": "false",
    "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://172.17.0.1:19083"}),
    "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1",
    "EXTERNAL_API_PREFIX": "/api/rest/v1", "EXTERNAL_API_TOKEN": "tok-411a",
    "DATABASE_ENABLED": "false", "DATABASE_URL": "postgresql://x:x@127.0.0.1:1/khong_co",
}
POP = ("MES_FACTORY_DEFAULT_PARAMS", "MES_API_TOKEN", "OEE_API_TOKEN",
       "MES_FACTORY_API_CODES", "TRA_KHO_CHAT")
FLAG = "HOI_MAN_HINH"
SAVED = {k: os.environ.get(k) for k in list(APP_ENV) + list(POP) + [FLAG]}
os.environ.update(APP_ENV)
for _k in POP:
    os.environ.pop(_k, None)

from app.planner import prompt_build, select_schema, ticket_schema  # noqa: E402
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


REAL_DOC = ts._doc()
STRIPPED = dict(REAL_DOC, tools=[t for t in (REAL_DOC.get("tools") or [])
                                 if not (isinstance(t, dict) and t.get("name") in ("man_hinh", "danh_sach_man_hinh"))])
BASE_NAMES = [str(t["name"]) for t in STRIPPED["tools"] if isinstance(t, dict) and t.get("name")]
Q_EN = "how many orders are on screen KX42 today at the TMS factory"
Q_VI = "cho toi so lenh tren man hinh tong hop hom nay o nha may TMS"


def all_builds():
    return {
        "messages": ts._build_messages(Q_VI, {"factory_code": "TMS"}, "vi"),
        "messages_khung": ts._build_messages(Q_VI, {"factory_code": "TMS"}, "vi", khung=True),
        "contract_block": ts.tool_contract_block(),
        "contract_text": prompt_build.tool_contract_text(),
        "priority_terms": prompt_build.priority_terms_text(),
        "select_schema": json.dumps(select_schema.build_select_schema(), sort_keys=True, ensure_ascii=False),
        "ticket_schema": json.dumps(ticket_schema.build_ticket_schema(), sort_keys=True, ensure_ascii=False),
        "ticket_enums": ticket_schema.ticket_enums(),
        "tools": ts.tools(),
        "entities": ts.supported_entities(),
    }


def validate_all(question=""):
    out = []
    for name in BASE_NAMES + ["man_hinh", "khong_co"]:
        out.append(ts._validate({"kind": "data", "tool": name,
                                 "args": {"factory": "TMS", "line": "fc01", "chi_so": "loi"}},
                                {}, question=question))
    return out

# ---------------------------------------------------------------- flag off == original
try:
    ts._doc = lambda: STRIPPED
    base_builds = all_builds()
    base_validate = validate_all()
finally:
    ts._doc = lambda: REAL_DOC
check("tools.yaml carries both screen entries", len(REAL_DOC.get("tools") or []) == len(STRIPPED["tools"]) + 2)
_mh = next((t for t in REAL_DOC["tools"] if isinstance(t, dict) and t.get("name") == "man_hinh"), {})
check("man_hinh entry shape (entity / flag / metrics / group_by / one extra)",
      _mh.get("entity") == "mes_screen" and _mh.get("requires_flag") == FLAG
      and _mh.get("metrics") == [] and _mh.get("group_by") == []
      and list((_mh.get("extra") or {}).keys()) == ["screen"], _mh)
_ds = next((t for t in REAL_DOC["tools"] if isinstance(t, dict) and t.get("name") == "danh_sach_man_hinh"), {})
check("danh_sach_man_hinh entry shape (entity / flag / metrics / group_by / one extra)",
      _ds.get("entity") == "mes_screen" and _ds.get("requires_flag") == FLAG
      and _ds.get("metrics") == [] and _ds.get("group_by") == []
      and list((_ds.get("extra") or {}).keys()) == ["screen"], _ds)

for value in (None, "", "0", "false", "False", "off", "2", "bat"):
    set_flag(value)
    builds = all_builds()
    check("flag %r: every prompt/schema build identical to the original doc" % (value,),
          builds == base_builds)
    check("flag %r: man_hinh is no tool in any build" % (value,),
          "man_hinh" not in builds["ticket_enums"]["cong_cu"]
          and "- man_hinh:" not in builds["contract_block"]
          and '"man_hinh"' not in builds["select_schema"].split('"tool"')[1].split('"args"')[0]
          and "mes_screen" not in builds["entities"])
    check("flag %r: tool_by_name(man_hinh) is None" % (value,), ts.tool_by_name("man_hinh") is None)
    check("flag %r: _validate results identical to the original doc" % (value,),
          validate_all() == base_validate)
    check("flag %r: _validate rejects man_hinh even with a verbatim screen" % (value,),
          ts._validate({"kind": "data", "tool": "man_hinh",
                        "args": {"factory": "TMS", "screen": "KX42"}}, {}, question=Q_EN) is None)

# the pre-existing tra_kho gate is untouched by the new filter
set_flag(None)
os.environ["TRA_KHO_CHAT"] = "1"
check("TRA_KHO_CHAT on + HOI_MAN_HINH off: tra_kho listed, neither screen tool",
      "tra_kho" in [t["name"] for t in ts.tools()] and ts.tool_by_name("man_hinh") is None
      and ts.tool_by_name("danh_sach_man_hinh") is None)
os.environ.pop("TRA_KHO_CHAT", None)

# ---------------------------------------------------------------- flag on
LIVE_NAMES = [t["name"] for t in base_builds["tools"]]
for value in ("1", "true", "On", " yes "):
    set_flag(value)
    names = [t["name"] for t in ts.tools()]
    check("flag %r: tools() = original tools + the two screen tools, order kept" % (value,),
          names == LIVE_NAMES + ["man_hinh", "danh_sach_man_hinh"], names)
    others = [t for t in ts.tools() if t["name"] not in ("man_hinh", "danh_sach_man_hinh")]
    check("flag %r: every other tool entry unchanged" % (value,), others == base_builds["tools"])
    check("flag %r: tool_by_name + supported_entities see man_hinh" % (value,),
          (ts.tool_by_name("man_hinh") or {}).get("entity") == "mes_screen"
          and "mes_screen" in ts.supported_entities())
    builds = all_builds()
    check("flag %r: prompt carries man_hinh" % (value,),
          "- man_hinh:" in builds["contract_block"] and "- man_hinh:" in builds["contract_text"]
          and "man_hinh" in json.dumps(builds["messages"], ensure_ascii=False))
    check("flag %r: schemas carry man_hinh and the screen arg" % (value,),
          "man_hinh" in builds["ticket_enums"]["cong_cu"]
          and '"man_hinh"' in builds["select_schema"] and '"screen"' in builds["select_schema"])
    check("flag %r: chia_theo unchanged (man_hinh group_by is empty)" % (value,),
          builds["ticket_enums"]["chia_theo"] == base_builds["ticket_enums"]["chia_theo"])

set_flag("1")
plan = ts._validate({"kind": "data", "tool": "man_hinh", "args": {"factory": "TMS", "screen": "KX42"}},
                    {}, question=Q_EN)
check("_validate on: verbatim screen accepted",
      plan == {"kind": "data", "tool": "man_hinh", "entity": "mes_screen",
               "args": {"factory": "TMS", "screen": "KX42"}}, plan)
plan_lower = ts._validate({"kind": "data", "tool": "man_hinh", "args": {"factory": "TMS", "screen": "kx42"}},
                          {}, question=Q_EN)
check("_validate on: kept screen is the question's own span (case from the question)",
      (plan_lower or {}).get("args", {}).get("screen") == "KX42", plan_lower)
for bad in ("ZZ99", "", "scree", "KX4"):
    check("_validate on: screen %r is not a verbatim span -> tool dropped" % (bad,),
          ts._validate({"kind": "data", "tool": "man_hinh", "args": {"factory": "TMS", "screen": bad}},
                       {}, question=Q_EN) is None)
check("_validate on: missing screen -> tool dropped",
      ts._validate({"kind": "data", "tool": "man_hinh", "args": {"factory": "TMS"}}, {}, question=Q_EN) is None)
check("_validate on: another tool validates exactly as on the original doc",
      ts._validate({"kind": "data", "tool": "san_luong",
                    "args": {"factory": "TMS", "line": "fc01", "chi_so": "loi"}}, {})
      == base_validate[BASE_NAMES.index("san_luong")])

# ------------------------------------------------- toggling inside one process
set_flag(None)
seq = [[t["name"] for t in ts.tools()]]
set_flag("1")
seq.append([t["name"] for t in ts.tools()])
set_flag("0")
seq.append([t["name"] for t in ts.tools()])
set_flag("on")
seq.append([t["name"] for t in ts.tools()])
check("flag toggles apply at once in the same process (no import latch)",
      seq == [LIVE_NAMES, LIVE_NAMES + ["man_hinh", "danh_sach_man_hinh"],
              LIVE_NAMES, LIVE_NAMES + ["man_hinh", "danh_sach_man_hinh"]], seq)
set_flag(None)

# ------------------------------------------- requires_flag is generic (any tool)
probe_doc = dict(STRIPPED, tools=list(STRIPPED["tools"]) + [
    {"name": "zz_probe", "entity": "probe", "requires_flag": "ZZ_411A_FLAG", "group_by": []}])
try:
    ts._doc = lambda: probe_doc
    os.environ.pop("ZZ_411A_FLAG", None)
    off = [t["name"] for t in ts.tools()]
    os.environ["ZZ_411A_FLAG"] = "yes"
    on = [t["name"] for t in ts.tools()]
finally:
    ts._doc = lambda: REAL_DOC
    os.environ.pop("ZZ_411A_FLAG", None)
check("requires_flag gates any tool by its own env name",
      off == LIVE_NAMES and on == LIVE_NAMES + ["zz_probe"], (off, on))


# ---------------------------------------------------------------- (E) /analyze
_stub = types.ModuleType("app.ai.groq_keys")
_stub.GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
_stub.has_keys = lambda: False


async def _nope(*a, **k):
    raise RuntimeError("411a: Groq must not be called")


def _nope_sync(*a, **k):
    raise RuntimeError("411a: Groq must not be called")


_stub.chat_async = _nope
_stub.chat_sync = _nope_sync
_stub.soonest_wait = lambda: 0.0
_stub.status = lambda: {}
_stub.keys_overview = lambda: []
sys.modules["app.ai.groq_keys"] = _stub

from _goi_analyze import goi_analyze  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from app import app as appmod  # noqa: E402
from app import history  # noqa: E402
from app.adapters import mes_gateway  # noqa: E402
from app.ai import llm_router, synthesis  # noqa: E402
from app.planner import turn_record  # noqa: E402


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

    async def request(self, method, url, *a, **kw):
        self.urls.append(url)
        return mes_gateway.CachedResponse(200, json.dumps({"data": []}))


MES = Mes()
REAL_APP = {"intent": appmod.intent_parser.parse, "analysis": synthesis.generate_analysis,
            "ctx": appmod.context_manager, "record": history.record_exchange,
            "route": llm_router.route_llm, "select": ts.select,
            "prior": turn_record.has_prior_table, "req": mes_gateway.request}


async def fake_intent(query):
    return {"intent": "data", "source": "411a"}


async def fake_record(**kw):
    return None


async def fake_analysis(**kw):
    return "fake analysis"


def fake_route(messages, *a, **kw):
    return "FAKE REPLY"


async def fake_select(user_input, ctx, locale):
    plan = ts._validate({"kind": "data", "tool": "man_hinh",
                         "args": {"factory": "TMS", "screen": "KX42"}}, {}, question=user_input)
    if plan:
        plan = dict(plan, khung={"thoi_gian": {"kieu": "ky_lich", "nguyen_van": "today",
                                               "don_vi": "ngay", "vi_tri": "nay"}})
    return plan


async def fake_prior(session_id, token):
    return False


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
    r = goi_analyze(client, "/analyze",
                    json={"input": Q_EN, "context": {"mesToken": "token-test-411a", "locale": "vi",
                                                     "session_id": "411a-e", "factoryCode": "TMS"}},
                    headers={"Authorization": "Bearer " + API_KEY})
    try:
        body = r.json()
    except Exception:
        body = {}
    check("(E) flag on, fake LLM picks man_hinh: HTTP 200", r.status_code == 200, r.status_code)
    check("(E) the turn lands on the existing unsupported path",
          body.get("error") == "mes_chua_co_api"
          and (body.get("unsupported") or {}).get("entity") == "mes_screen", body.get("error"))
    check("(E) no traceback and no MES call", "Traceback" not in (body.get("chat_text") or "")
          and MES.urls == [], MES.urls)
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
    set_flag(None)
    for k, v in SAVED.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v

print("%s — %d loi (%d kiem)" % ("DAT" if not fails else "HONG", fails, total))
raise SystemExit(1 if fails else 0)

