# -*- coding: utf-8 -*-
"""E150/E138-R3-V4 — end-to-end POST /analyze for catalogue listings.

Lesson E150: a new LLM parameter must be proven through the whole chain,
not only at the service. The fake selector answers the one tool_select
call with a hand-written TICKET (the model's real output shape); the
real tool_selector (adapter + frame check + validate), the real app
factory resolution and the danh_muc branch stay in place, and the
service itself is a capture fake. Synthetic CT1111-09..12-shaped chain:
new session, UI factory DJVN, every question asks about TMS -> 200 and
danh_muc receives factory TMS with the list / parent args the ticket's
chia_theo / doi_tuong map to (brief E151).
Run: python3 tests/test_e138r3v4_analyze_e2e.py (from Backend).
No Groq / MES / DW / Redis / DB.
"""
import os as _os_ga, sys as _sys_ga  # noqa: E402
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import copy
import io
import json
import os
import sys
import types

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

API_KEY = "khoa-thu-e150"
BASES = {"TMS": "http://172.17.0.1:19083", "DJVN": "http://172.17.0.1:19084"}
ENV = {
    "BACKEND": "groq", "API_KEYS": API_KEY, "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false",
    "MES_FACTORY_BASE_URLS": json.dumps(BASES), "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1",
    "EXTERNAL_API_PREFIX": "/api/rest/v1", "EXTERNAL_API_TOKEN": "tok-dich-vu-e150",
    "DATABASE_ENABLED": "false", "DATABASE_URL": "postgresql://e150:x@127.0.0.1:1/khong_co",
}
POP = ("MES_FACTORY_DEFAULT_PARAMS", "MES_API_TOKEN", "OEE_API_TOKEN", "MES_FACTORY_API_CODES")
SAVED = {k: os.environ.get(k) for k in list(ENV) + list(POP)}
os.environ.update(ENV)
for _k in POP:
    os.environ.pop(_k, None)

TICKET = {}

_stub = types.ModuleType("app.ai.groq_keys")
_stub.GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
_stub.has_keys = lambda: True


async def _chat_async(payload, timeout=None, *a, **k):
    return {"choices": [{"message": {"content": json.dumps(TICKET, ensure_ascii=False)},
                         "finish_reason": "stop"}]}


def _nope_sync(*a, **k):
    raise RuntimeError("e150: sync Groq must not be called")


_stub.chat_async = _chat_async
_stub.chat_sync = _nope_sync
_stub.soonest_wait = lambda: 0.0
_stub.status = lambda: {}
_stub.keys_overview = lambda: []
sys.modules["app.ai.groq_keys"] = _stub

from fastapi.testclient import TestClient  # noqa: E402
from app import app as appmod  # noqa: E402
from app import history  # noqa: E402
from app.cache import redis_cache  # noqa: E402
from app.adapters import mes_gateway, danh_muc_service  # noqa: E402
from app.ai import synthesis, llm_router  # noqa: E402
from app.planner import tool_selector, turn_record  # noqa: E402

fails = 0
total = 0


def check(name, cond, info=""):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, info)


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


class FakeCache:
    store = {}

    async def get(self, k):
        return self.store.get(k)

    async def set(self, k, v, *a, **kw):
        self.store[k] = v

    async def delete(self, k):
        self.store.pop(k, None)


FC = FakeCache()
MES_URLS = []


async def fake_mes_request(method, url, *a, **kw):
    MES_URLS.append(url)
    return mes_gateway.CachedResponse(200, json.dumps({"data": []}))


async def fake_intent(query):
    return {"intent": "statistic", "source": "e150"}


async def fake_record(**kw):
    return None


async def fake_analysis(**kw):
    return "nhan xet gia"


def fake_route(messages, *a, **kw):
    return "TRA LOI GIA"


async def fake_prior_table(session_id, token):
    return False


CAPTURE = {}


async def fake_dm_chay(plan, *a, **kw):
    CAPTURE.clear()
    CAPTURE.update(copy.deepcopy(plan))
    return {"chat_text": "danh_muc-OK", "rows": [{"code": "DM1"}]}


RC = redis_cache.cache
REAL = {"intent": appmod.intent_parser.parse, "analysis": synthesis.generate_analysis,
        "ctx": appmod.context_manager, "record": history.record_exchange,
        "route": llm_router.route_llm, "prior": turn_record.has_prior_table,
        "dm": danh_muc_service.chay, "req": mes_gateway.request,
        "enabled": tool_selector.ENABLED,
        "rc": (RC.get, RC.set, RC.delete)}


def install():
    appmod.intent_parser.parse = fake_intent
    synthesis.generate_analysis = fake_analysis
    appmod.context_manager = Ctx()
    history.record_exchange = fake_record
    llm_router.route_llm = fake_route
    turn_record.has_prior_table = fake_prior_table
    danh_muc_service.chay = fake_dm_chay
    mes_gateway.request = fake_mes_request
    tool_selector.ENABLED = True
    RC.get, RC.set, RC.delete = FC.get, FC.set, FC.delete


def restore():
    RC.get, RC.set, RC.delete = REAL["rc"]
    mes_gateway.request = REAL["req"]
    appmod.intent_parser.parse = REAL["intent"]
    synthesis.generate_analysis = REAL["analysis"]
    appmod.context_manager = REAL["ctx"]
    history.record_exchange = REAL["record"]
    llm_router.route_llm = REAL["route"]
    turn_record.has_prior_table = REAL["prior"]
    danh_muc_service.chay = REAL["dm"]
    tool_selector.ENABLED = REAL["enabled"]
    sys.modules.pop("app.ai.groq_keys", None)
    for k, v in SAVED.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


def ticket(chia, objs):
    return {"loai_cau": "du_lieu", "cong_cu": "danh_muc", "chi_so": [], "y_dinh": "",
            "nha_may": "TMS", "nha_may_nguyen_van": "nhà máy TMS",
            "thoi_gian": {"kieu": "", "nguyen_van": ""},
            "doi_tuong": [{"loai": l, "nguyen_van": v} for l, v in objs],
            "pham_vi": [], "chia_theo": chia,
            "sap_xep": {"chieu": "", "so_luong_nguyen_van": ""},
            "phep_tinh": {"loai": "", "muc_tieu_nguyen_van": ""},
            "hien_thi": {"ten_ma": "", "bieu_do": "", "an_cot": []},
            "nguong": {"che_do": "", "nguyen_van": []},
            "tham_chieu": "khong", "thieu": [], "chua_hieu": []}


client = TestClient(appmod.app, raise_server_exceptions=False)


def ask(text, tk):
    global TICKET
    TICKET = copy.deepcopy(tk)
    CAPTURE.clear()
    MES_URLS.clear()
    FC.store.clear()
    Ctx.saved = {}
    r = goi_analyze(client, "/analyze",
                    json={"input": text, "context": {"mesToken": "token-test-e150", "locale": "vi",
                                                     "session_id": "e150-new", "factoryCode": "DJVN"}},
                    headers={"Authorization": "Bearer " + API_KEY})
    try:
        return r.status_code, r.json()
    except Exception:
        return r.status_code, {}


CASES = [
    ("09 lines of the factory", "Nhà máy TMS có những line nào?",
     ticket(["line"], []), "line", None),
    ("10 stations of a named line", "Line LX01 của nhà máy TMS có những trạm nào?",
     ticket(["work_station"], [("line", "LX01")]), "tram", "LX01"),
    ("11 machines of a named line", "Line LX01 của nhà máy TMS có những máy nào?",
     ticket(["equipment"], [("line", "LX01")]), "may", "LX01"),
    ("12 machines at a named station", "Trạm ST01 của nhà máy TMS có những máy nào?",
     ticket(["equipment"], [("tram", "ST01")]), "may", "ST01"),
]

install()
try:
    for name, question, tk, want_list, want_parent in CASES:
        code, body = ask(question, tk)
        args = CAPTURE.get("args") or {}
        check("%s: HTTP 200" % name, code == 200, code)
        check("%s: danh_muc branch reached" % name,
              (body.get("intent") or {}).get("source") == "danh_muc", body.get("intent"))
        check("%s: service factory is TMS (UI was DJVN)" % name,
              (CAPTURE.get("filters") or {}).get("factoryCode") == "TMS", CAPTURE.get("filters"))
        check("%s: args.list" % name, args.get("list") == want_list, args)
        check("%s: args.parent" % name, args.get("parent") == want_parent, args)
finally:
    restore()

print("%s — %d loi / %d ca" % ("HONG" if fails else "DAT", fails, total))
raise SystemExit(1 if fails else 0)

