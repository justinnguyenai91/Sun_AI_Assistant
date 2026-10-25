# -*- coding: utf-8 -*-
"""B53b1 — tester vong 1, ca bo sung (khong sua ma san pham).

Nhung ca coder chua co: hai session song song khong lan cau cho ky; Redis
NEM LOI (khong chi tat) giua luc dang cho ky; hoi lai ky 2 lan lien tiep (khoa
bi ghi de dung cau moi nhat); "T8" khong duoc nhan (xoa khoa, mat cau cho —
ghi lai dung hanh vi hien tai) / "thang nay" duoc ho tro va ghep dung; user_input
trong response HTTP la cau da ghep; about_result voi bang rong; group_by trung
ten chieu (LLM dua line hai lan) khong lam vo ham; liet ke 2 ma ro ("MO01 va
MO02"); cau tieng Han khong co tu khoa line/chuyen -> khong doan nham.

Chay:  python tests/test_b53b1_ngu_canh_tester2.py   (tu thu muc Backend).
"""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import io
import json
import logging
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

API_KEY = "khoa-thu-b53b1t2"
ENV = {
    "BACKEND": "groq", "API_KEYS": API_KEY, "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://172.17.0.1:19083", "DJVN": "http://172.17.0.1:19084"}),
    "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
    "EXTERNAL_API_TOKEN": "tokB53b1t2-DichVu", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://b53b1t2:x@127.0.0.1:1/khong_co",
}
SAVED = {k: os.environ.get(k) for k in ENV}
os.environ.update(ENV)

from fastapi.testclient import TestClient  # noqa: E402

from app import app as appmod  # noqa: E402
from app import history  # noqa: E402
from app.adapters import mes_gateway  # noqa: E402
from app.ai import groq_keys, llm_router, synthesis  # noqa: E402
from app.cache import redis_cache  # noqa: E402
from app.planner import context_manager as cm_mod  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402

fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def rec(text, gb=None, ctx=None, tool="san_luong", line=None):
    t = ts.tool_by_name(tool)
    args = {"factory": "TMS"}
    if gb is not None:
        args["group_by"] = list(gb)
    if line:
        args["line"] = line
    plan = {"kind": "data", "tool": tool, "entity": t["entity"], "args": args}
    return ts.reconcile_with_text(plan, text, ctx or {})["args"]


T78 = {"last_time_from": "2026-07-01", "last_time_to": "2026-08-31", "last_entity": "production"}


# ============================================================================ A. bo sung trich ma
def phan_a2():
    # hai ma ro rang viet lien tiep ("MO01 va MO02"): khong doan, bo line LLM
    a = rec("line MO01 và MO02 tháng 8/2026", ["line"], T78, line="MO01")
    check("TA1 'MO01 va MO02' -> khong doan (%s)" % a.get("line"), not a.get("line"))
    p = ts.hoi_sau_plan("vì sao lỗi line MO01 và MO02 tháng 9/2026 tăng?", {})
    check("TA2 hoi_sau 'MO01 va MO02' -> missing line + 2 lua chon dung thu tu (%s)" % p,
          p and p.get("missing") == ["line"] and p.get("line_options") == ["MO01", "MO02"])
    # Cau tieng Han khong co tu khoa "line"/"chuyen" -> khong trich nham ma, group_by giu nguyen
    a = rec("8월 생산량이 왜 이렇게 낮아요?", ["line"], T78)
    check("TA3 cau Han khong tu khoa line -> khong doan (%s)" % a.get("line"), not a.get("line"))


# ============================================================================ C. cau cho ky
class FakeCache:
    def __init__(self):
        self.store, self.ttl = {}, {}

    async def get(self, key):
        return self.store.get(key)

    async def set(self, key, value, ttl=3600):
        self.store[key] = json.loads(json.dumps(value, ensure_ascii=False))
        self.ttl[key] = ttl

    async def delete(self, key):
        self.store.pop(key, None)


class CacheLoi:
    """Redis LOI giua luc dang co cau cho (khong phai tat han, ma nem loi khi doc/ghi)."""
    def __init__(self, loi_tren="get"):
        self.loi_tren = loi_tren
        self.store = {}

    async def get(self, key):
        if self.loi_tren == "get":
            raise ConnectionError("redis down")
        return self.store.get(key)

    async def set(self, key, value, ttl=3600):
        if self.loi_tren == "set":
            raise ConnectionError("redis down")
        self.store[key] = value

    async def delete(self, key):
        if self.loi_tren == "delete":
            raise ConnectionError("redis down")
        self.store.pop(key, None)


class Ctx:
    saved = {}
    users = []

    async def get_or_create_conversation(self, **kw):
        return None

    async def save_message(self, **kw):
        if kw.get("role") == "user":
            Ctx.users.append(kw.get("content"))

    async def get_context(self, session_id):
        return dict(Ctx.saved)

    async def update_context(self, *a, **kw):
        return None

    async def merge_context_with_request(self, session_id, request):
        return request

    async def extract_and_save_context(self, *a, **kw):
        return None


class Groq:
    plan = None
    asked = []

    @staticmethod
    async def chat_async(payload, timeout):
        msgs = payload.get("messages") or []
        if msgs and "CONG CU:" in str(msgs[0].get("content")) and Groq.plan is not None:
            Groq.asked.append(str(msgs[-1].get("content")))
            return {"choices": [{"message": {"content": json.dumps(Groq.plan)}}]}
        raise RuntimeError("b53b1t2: khong goi LLM ngoai chon cong cu")


async def fake_request(method, url, **kw):
    return mes_gateway.CachedResponse(200, json.dumps({"data": []}))


async def fake_intent(query):
    return {"intent": "statistic", "source": "b53b1t2"}


async def fake_none(*a, **kw):
    return None


async def fake_analysis(**kw):
    return "nhan xet gia"


def fake_route(messages, *a, **kw):
    return "TRA LOI GIA"


FC = FakeCache()
RC = redis_cache.cache
REAL = {"get": RC.get, "set": RC.set, "delete": RC.delete, "has_keys": groq_keys.has_keys,
        "chat_async": groq_keys.chat_async, "ENABLED": ts.ENABLED, "parse": appmod.intent_parser.parse,
        "ctx": appmod.context_manager, "record": history.record_exchange, "route": llm_router.route_llm,
        "analysis": synthesis.generate_analysis, "request": mes_gateway.request,
        "stale": cm_mod.CONTEXT_STALE_HOURS}


def cache_dung(obj):
    RC.get, RC.set, RC.delete = obj.get, obj.set, obj.delete


def install():
    groq_keys.has_keys = lambda: True
    groq_keys.chat_async = Groq.chat_async
    ts.ENABLED = True
    appmod.intent_parser.parse = fake_intent
    appmod.context_manager = Ctx()
    history.record_exchange = fake_none
    llm_router.route_llm = fake_route
    synthesis.generate_analysis = fake_analysis
    mes_gateway.request = fake_request
    cache_dung(FC)


def restore():
    cache_dung(type("R", (), {"get": staticmethod(REAL["get"]), "set": staticmethod(REAL["set"]),
                               "delete": staticmethod(REAL["delete"])})())
    groq_keys.has_keys = REAL["has_keys"]
    groq_keys.chat_async = REAL["chat_async"]
    ts.ENABLED = REAL["ENABLED"]
    appmod.intent_parser.parse = REAL["parse"]
    appmod.context_manager = REAL["ctx"]
    history.record_exchange = REAL["record"]
    llm_router.route_llm = REAL["route"]
    synthesis.generate_analysis = REAL["analysis"]
    mes_gateway.request = REAL["request"]
    cm_mod.CONTEXT_STALE_HOURS = REAL["stale"]
    for k, v in SAVED.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


client = TestClient(appmod.app, raise_server_exceptions=False)
P_SL_LINE = {"kind": "data", "tool": "san_luong", "args": {"group_by": ["line"]}}


def ask(text, plan, saved=None, factory="TMS", sid="b53b1t2", extra=None):
    Groq.plan, Groq.asked = plan, []
    for k in [k for k in FC.store if k.startswith("toolsel:")]:
        FC.store.pop(k, None)
    Ctx.saved, Ctx.users = dict(saved or {}), []
    ctx = {"locale": "vi", "session_id": sid}
    if factory:
        ctx["factoryCode"] = factory
    ctx.update(extra or {})
    r = goi_analyze(client, "/analyze", json={"input": text, "context": {"mesToken": "token-test-b111-gia", **(ctx or {})}}, headers={"Authorization": "Bearer " + API_KEY})
    try:
        return r.status_code, r.json()
    except Exception:
        return r.status_code, {}


def phan_c2():
    # TC1. Hai session song song: cau cho cua A khong duoc tra loi boi cau tra cua B va nguoc lai
    FC.store.clear()
    cm_mod.CONTEXT_STALE_HOURS = 8.0
    ask("sản lượng theo line", P_SL_LINE, sid="sess-A")
    ask("lỗi theo line", {"kind": "data", "tool": "loi", "args": {"group_by": ["line"]}}, sid="sess-B")
    check("TC1 ca 2 khoa cung ton tai doc lap (%s)" % sorted(FC.store),
          FC.store.get("cho_ky:sess-A") == "sản lượng theo line"
          and FC.store.get("cho_ky:sess-B") == "lỗi theo line")
    _c, _b = ask("tháng 8/2026", P_SL_LINE, sid="sess-A")
    check("TC1 tra loi A chi xoa khoa A, ghep dung cau A (%s)" % Groq.asked,
          "cho_ky:sess-A" not in FC.store and "cho_ky:sess-B" in FC.store
          and Groq.asked and Groq.asked[0].endswith("CAU HOI: sản lượng theo line tháng 8/2026"))
    _c, _b = ask("tháng 9/2026", {"kind": "data", "tool": "loi", "args": {"group_by": ["line"]}}, sid="sess-B")
    check("TC1 tra loi B dung cau B, khong lay nham cau A (%s)" % Groq.asked,
          "cho_ky:sess-B" not in FC.store
          and Groq.asked and Groq.asked[0].endswith("CAU HOI: lỗi theo line tháng 9/2026"))

    # TC2. Redis NEM LOI khi GET giua luc dang co khoa cho -> khong vo /analyze, tra 200,
    #      ngu canh coi nhu khong co cau cho (an toan hon la 500)
    cache_dung(CacheLoi("get"))
    try:
        code, body = ask("tháng 8/2026", P_SL_LINE, sid="sess-loi-get")
        check("TC2 Redis loi GET -> /analyze van 200, khong 500 (%s)" % code, code == 200)
        check("TC2 khong ghep duoc -> cau nguyen ban (%s)" % Groq.asked,
              Groq.asked and Groq.asked[0].endswith("CAU HOI: tháng 8/2026"))
    finally:
        cache_dung(FC)

    # TC3. Redis NEM LOI khi SET (luc dang luu cau cho) -> van tra 200, khong vo. Lan sau khong
    #      the ghep (vi khong luu duoc) nhung khong duoc crash.
    FC.store.clear()
    cache_dung(CacheLoi("set"))
    try:
        code, body = ask("sản lượng theo line", P_SL_LINE, sid="sess-loi-set")
        check("TC3 Redis loi SET -> van 200 (%s)" % code, code == 200)
    finally:
        cache_dung(FC)

    # TC4. Hoi lai ky 2 LAN LIEN TIEP (cau hoi sau khac cau truoc, chua tra loi lan 1):
    #      khoa phai bi GHI DE bang cau MOI NHAT, khong giu cau cu
    FC.store.clear()
    sid = "sess-2lan"
    ask("sản lượng theo line", P_SL_LINE, sid=sid)
    check("TC4 lan 1: khoa = cau 1 (%s)" % FC.store.get("cho_ky:" + sid),
          FC.store.get("cho_ky:" + sid) == "sản lượng theo line")
    ask("lỗi theo máy", {"kind": "data", "tool": "loi", "args": {"group_by": ["equipment"]}}, sid=sid)
    check("TC4 lan 2 (chua tra loi lan 1): khoa bi GHI DE thanh cau 2, khong con cau 1 (%s)"
          % FC.store.get("cho_ky:" + sid), FC.store.get("cho_ky:" + sid) == "lỗi theo máy")
    _c, _b = ask("tháng 8/2026", {"kind": "data", "tool": "loi", "args": {"group_by": ["equipment"]}}, sid=sid)
    check("TC4 tra loi ghep voi cau MOI NHAT (cau 2), khong phai cau 1 (%s)" % Groq.asked,
          Groq.asked and Groq.asked[0].endswith("CAU HOI: lỗi theo máy tháng 8/2026"))

    # TC5. "T8": truoc B53b2 viet tat nay khong co trong time_expressions nen khoa bi xoa ma khong ghep.
    #      B53b2 them "T8" vao time_expressions -> nay ghep dung nhu "tháng 8", khoa van bi xoa.
    FC.store.clear()
    sid = "sess-t8"
    ask("sản lượng theo line", P_SL_LINE, sid=sid)
    check("TC5 truoc khi tra loi: khoa ton tai (%s)" % FC.store.get("cho_ky:" + sid),
          FC.store.get("cho_ky:" + sid) == "sản lượng theo line")
    code, body = ask("T8", P_SL_LINE, sid=sid)
    check("TC5 \"T8\" ghep xong thi khoa bi xoa (%s)" % list(FC.store),
          "cho_ky:" + sid not in FC.store)
    check("TC5 \"T8\" ghep voi cau cho (B53b2) (%s)" % body.get("user_input"),
          code == 200 and body.get("user_input") == "sản lượng theo line T8")

    # TC6. "tháng này" (duoc ho tro trong time_expressions) -> ghep dung, xoa khoa
    FC.store.clear()
    sid = "sess-thangnay"
    ask("sản lượng theo line", P_SL_LINE, sid=sid)
    code, body = ask("tháng này", P_SL_LINE, sid=sid)
    check("TC6 'thang nay' -> ghep (%s)" % Groq.asked,
          Groq.asked and Groq.asked[0].endswith("CAU HOI: sản lượng theo line tháng này")
          and "cho_ky:" + sid not in FC.store)

    # TC7. user_input trong response HTTP la cau DA GHEP (khong phai cau nguoi dung go rieng)
    FC.store.clear()
    sid = "sess-userinput"
    ask("sản lượng theo line", P_SL_LINE, sid=sid)
    code, body = ask("tháng 8/2026", P_SL_LINE, sid=sid)
    check("TC7 body.user_input la cau da ghep (%s)" % body.get("user_input"),
          code == 200 and body.get("user_input") == "sản lượng theo line tháng 8/2026")


def phan_d2():
    # TD1. about_result voi BANG RONG (last_result = []) -> filters van tu ngu canh, khong vo, khong "0"
    FC.store.clear()
    sv = dict(T78, factory_code="TMS", last_group_by=["month"])
    FC.store["session:sess-rong:last_result"] = []
    code, body = ask("giảm bao nhiêu?", {"kind": "about_result"}, saved=sv, sid="sess-rong")
    dec = body.get("decision") or {}
    check("TD1 bang rong -> van 200 (%s)" % code, code == 200)
    check("TD1 bang rong -> filters van TMS T7-T8, khong bia (%s)" % dec.get("filters"),
          dec.get("filters") == {"factoryCode": "TMS", "from": "2026-07-01", "to": "2026-08-31"})


def phan_b2():
    # TB1. group_by LLM dua TRUNG ten chieu ("line" hai lan): ham khong duoc crash; ghi lai ket qua
    #      thuc te (khong doan truoc dung/sai) de phat hien doi hanh vi ngoai y muon ve sau.
    a = rec("line nào giảm nhiều nhất?", ["line", "line"], T78)
    gb = a.get("group_by")
    check("TB1 group_by trung ten chay khong crash (%s)" % gb, gb is not None)


try:
    logging.getLogger().setLevel(logging.WARNING)
    phan_a2()
    install()
    phan_c2()
    phan_d2()
finally:
    restore()
phan_b2()

print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
if fails == 0:
    print("DAT — 0 loi")
sys.exit(1 if fails else 0)
