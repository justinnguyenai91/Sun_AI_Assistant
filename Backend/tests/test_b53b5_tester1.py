# -*- coding: utf-8 -*-
"""B53b5 — kiem thu doc lap (tester1). Khong Groq / MES / Redis that.

LOI MOI TIM DUOC (chua co trong 57 ca cua coder):
  _lay(r, cots) chi roi qua ten SAU trong tuple khi gia tri ten TRUOC la None (`r.get(c) is not None`).
  NaN / "inf" / chuoi rac KHONG phai None -> _lay tra thang gia tri hong do, KHONG roi ve ten moi hop le
  dung sau trong tuple. Dong co ca ten cu (hong) + ten moi (hop le, dung) bi _so() loai bo HOAN TOAN (coi
  nhu "khong hop le") du so lieu that (cot moi) van tinh duoc -> line dung bi loai sai, cau tra loi "thap
  nhat" chi con line khac, SAI SO so voi su that cua bang. Day la bang co cot moi (B53b5) kem mot cot cu
  con sot lai gia tri hong (vd day dong bo cu con chay song song, migrate giua ky) — khong phai loai da
  kiem o C3/C4 (ten cu hop le thang, hoac ten cu None roi ve ten moi).

T1: ca hai ten cu (NaN) deu bi "che" tren mot dong -> dong do bi loai, tra loi SAI line.
T2: chi ten cu PLAN la NaN (actual dung ten moi, khong co ten cu) -> van bi loai vi _COT_KH da tra NaN.
T3: chi ten cu ACTUAL la chuoi "inf" (plan dung ten moi) -> van bi loai vi _COT_TT da tra inf.
T4: gioi han (limit) LON HON so dong tra ve -> KHONG duoc coi la bang bi cat, duong tat dinh van chay (qua
    /analyze thuc, kiem dung dieu kien "limit <= len(result)" chu khong phai "co limit la cat").

Chay: python tests/test_b53b5_tester1.py (tu thu muc Backend).
"""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import copy
import io
import json
import logging
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

API_KEY = "khoa-thu-b53b5t1"
ENV = {
    "BACKEND": "groq", "API_KEYS": API_KEY, "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://172.17.0.1:19083", "DJVN": "http://172.17.0.1:19084"}),
    "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
    "EXTERNAL_API_TOKEN": "tokB53b5t1-DichVu", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://b53b5t1:x@127.0.0.1:1/khong_co",
}
SAVED = {k: os.environ.get(k) for k in ENV}
os.environ.update(ENV)

from fastapi.testclient import TestClient  # noqa: E402

from app import app as appmod  # noqa: E402
from app import history  # noqa: E402
from app.adapters import mes_gateway  # noqa: E402
from app.ai import chi_ra_top as crt  # noqa: E402
from app.planner import hieu_cau as _hc  # noqa: E402

_TOOL = {"production": "san_luong", "loss_time": "dung_may", "defect": "loi", "oee": "oee"}


def _khung(cau, chi_so, chieu=None, nguyen_van=None, entity="production"):
    # Frame as the LLM would fill it for this question, validated by kiem_khung (E574).
    khung = {"loai_cau": "data"}
    if chi_so:
        khung["chi_so"] = list(chi_so)
    if chieu:
        khung["sap_xep"] = {"chieu": chieu, "nguyen_van": nguyen_van}
    return _hc.kiem_khung({"kind": "data", "tool": _TOOL.get(entity, "san_luong"), "args": {},
                           "khung": khung}, cau, {}) or {}


def _spec(mod, cau, chi_so, chieu, nguyen_van, entity="production", group_by=None):
    plan = {"khung": _khung(cau, chi_so, chieu, nguyen_van, entity)}
    if group_by:
        plan["args"] = {"group_by": list(group_by)}
    return mod.nhan_dien_tu_phieu(plan, entity)
from app.ai import groq_keys, llm_router, synthesis  # noqa: E402
from app.cache import redis_cache  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402
import _ticket as tk  # noqa: E402  (E158: phieu dung dang prod, nhu bo anh em cot_computed)

fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def hoi(cau, rows, loc="vi", ky=None):
    # T1-T3 all ask the same question; its ranking frame (E574).
    return crt.tra_loi(_spec(crt, cau, ["plan_attainment_percent"], "tang", "thấp nhất"),
                       copy.deepcopy(rows), loc, ky=ky)


# ============================================================================ T1-T3: ten cu hong "che" ten moi
def phan_t_don_vi():
    # T1: ca hai ten cu la NaN tren line A -> A bi loai du plan_qty/actual_production_qty hop le (50%, thap
    # hon B 90%) -> dap an DUNG phai la A, nhung _lay roi ve NaN (khong phai None) nen khong doc ten moi.
    rows = [{"lineCode": "A", "planQty": float("nan"), "plan_qty": 100, "actualQty": float("nan"),
             "actual_production_qty": 50},
            {"lineCode": "B", "plan_qty": 100, "actual_production_qty": 90}]
    t = hoi("line nào đạt kế hoạch thấp nhất?", rows)
    check("T1 ten cu NaN che ten moi hop le -> PHAI la A 50%% nhung code tra (%s)" % t,
          # coder2: dieu kien goc `"A" in t and "A" not in t.replace("B", "")` luon sai (bo "B" khong bo "A")
          # -> doi sang y dinh ro va CHAT hon: dung A, dung 50%, khong nhac B
          bool(t) and "A:" in t and "50,00%" in t and "B:" not in t)
    # T2: chi PLAN cu la NaN (A khong co actualQty cu, chi co actual_production_qty moi)
    rows = [{"lineCode": "A", "planQty": float("nan"), "plan_qty": 100, "actual_production_qty": 50},
            {"lineCode": "B", "plan_qty": 100, "actual_production_qty": 90}]
    t = hoi("line nào đạt kế hoạch thấp nhất?", rows)
    check("T2 chi planQty cu NaN cung che plan_qty moi -> PHAI la A nhung code tra (%s)" % t,
          bool(t) and "A" in t)
    # T3: chi ACTUAL cu la chuoi "inf" (B khong co gi cu)
    rows = [{"lineCode": "A", "actualQty": "inf", "plan_qty": 100, "actual_production_qty": 50},
            {"lineCode": "B", "plan_qty": 100, "actual_production_qty": 90}]
    t = hoi("line nào đạt kế hoạch thấp nhất?", rows)
    check("T3 chi actualQty cu \"inf\" cung che actual_production_qty moi -> PHAI la A nhung code tra (%s)" % t,
          bool(t) and "A" in t)


# ============================================================================ T4: limit > so dong -> khong cat
class FakeCache:
    def __init__(self):
        self.store = {}

    async def get(self, key):
        return self.store.get(key)

    async def set(self, key, value, ttl=3600):
        self.store[key] = json.loads(json.dumps(value, ensure_ascii=False))

    async def delete(self, key):
        self.store.pop(key, None)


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


class Groq:
    plan = None

    @staticmethod
    async def chat_async(payload, timeout):
        msgs = payload.get("messages") or []
        if msgs and "CONG CU:" in str(msgs[0].get("content")) and Groq.plan is not None:
            return {"choices": [{"message": {"content": json.dumps(Groq.plan)}}]}
        raise RuntimeError("b53b5t1: khong goi LLM ngoai chon cong cu")


H05 = [
    {"lineCode": "BA00", "actual_production_qty": 6776.0, "plan_qty": 6800.0, "factoryCode": "TMS"},
    {"lineCode": "CA01", "actual_production_qty": 10160.0, "plan_qty": 12354.0, "factoryCode": "TMS"},
    {"lineCode": "MO01", "actual_production_qty": 10897.0, "plan_qty": 13064.0, "factoryCode": "TMS"},
    {"lineCode": "RA01", "actual_production_qty": 11684.0, "plan_qty": 12552.0, "factoryCode": "TMS"},
    {"lineCode": "SA01", "actual_production_qty": 10636.0, "plan_qty": 10636.0, "factoryCode": "TMS"},
]
DECISION_H05 = {"type": "computed", "entity": "production", "action": "statistic", "group_by": ["line"],
                "filters": {"factoryCode": "TMS", "from": "2026-08-01", "to": "2026-08-31"},
                "metrics": ["plan_qty", "plan_attainment_percent"], "viz": "table"}


class Planner:
    rows = H05
    decision = DECISION_H05

    @staticmethod
    async def execute(request):
        return {"data": copy.deepcopy(Planner.rows), "count": len(Planner.rows),
                "_execution_plan": copy.deepcopy(Planner.decision), "_semantic_plan": None}


async def fake_intent(query):
    return {"intent": "statistic", "source": "b53b5t1"}


async def fake_none(*a, **kw):
    return None


async def fake_request(method, url, **kw):
    return mes_gateway.CachedResponse(200, json.dumps({"data": []}))


LLM_GOI = []


async def fake_analysis(**kw):
    LLM_GOI.append("analysis")
    return "nhan xet gia"


async def fake_about(*a, **kw):
    LLM_GOI.append("about")
    return "tra loi bang cu gia"


def fake_route(messages, *a, **kw):
    return "TRA LOI GIA"


GFC = FakeCache()
RC = redis_cache.cache
REAL = {"get": RC.get, "set": RC.set, "delete": RC.delete, "has_keys": groq_keys.has_keys,
        "chat_async": groq_keys.chat_async, "ENABLED": ts.ENABLED, "parse": appmod.intent_parser.parse,
        "ctx": appmod.context_manager, "record": history.record_exchange, "route": llm_router.route_llm,
        "analysis": synthesis.generate_analysis, "about": synthesis.answer_about_result,
        "request": mes_gateway.request, "planner": appmod.planner}


def install():
    groq_keys.has_keys = lambda: True
    groq_keys.chat_async = Groq.chat_async
    ts.ENABLED = True
    appmod.intent_parser.parse = fake_intent
    appmod.context_manager = Ctx()
    history.record_exchange = fake_none
    llm_router.route_llm = fake_route
    synthesis.generate_analysis = fake_analysis
    synthesis.answer_about_result = fake_about
    mes_gateway.request = fake_request
    appmod.planner = Planner
    RC.get, RC.set, RC.delete = GFC.get, GFC.set, GFC.delete


def restore():
    RC.get, RC.set, RC.delete = REAL["get"], REAL["set"], REAL["delete"]
    groq_keys.has_keys = REAL["has_keys"]
    groq_keys.chat_async = REAL["chat_async"]
    ts.ENABLED = REAL["ENABLED"]
    appmod.intent_parser.parse = REAL["parse"]
    appmod.context_manager = REAL["ctx"]
    history.record_exchange = REAL["record"]
    llm_router.route_llm = REAL["route"]
    synthesis.generate_analysis = REAL["analysis"]
    synthesis.answer_about_result = REAL["about"]
    mes_gateway.request = REAL["request"]
    appmod.planner = REAL["planner"]
    for k, v in SAVED.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


def ask(client, text, plan, sid):
    Groq.plan = plan
    for k in [k for k in GFC.store if k.startswith("toolsel:")]:
        GFC.store.pop(k, None)
    LLM_GOI.clear()
    r = goi_analyze(client, "/analyze", json={"input": text, "context": {"mesToken": "token-test-b111-gia", "locale": "vi", "session_id": sid,
                                                                   "factoryCode": "TMS"}},
                    headers={"Authorization": "Bearer " + API_KEY})
    try:
        return r.status_code, r.json()
    except Exception:
        return r.status_code, {}


# E158: the deterministic top-1 path reads its spec from the turn ticket
# (chi_ra_top.nhan_dien_tu_phieu reads plan["khung"] / the turn frame); a legacy
# {kind, tool, args} reply carries no frame, so no spec can ever be derived from
# it whatever the limit is. Use the production ticket shape, as the sibling
# cot_computed suite does; the T4 expectations below are unchanged.
_T8 = tk.named_day("tháng 8/2026", month="tháng 8", year="2026")
P_KH = tk.ticket("san_luong", metrics=["plan_attainment_percent"], tf=_T8, group_by=["line"],
                 sort={"chieu": "tang", "so_luong_nguyen_van": "thấp nhất"})


def phan_t4():
    client = TestClient(appmod.app, raise_server_exceptions=False)
    # limit = 10 > 5 dong tra ve -> KHONG duoc coi la bang bi cat -> van tra loi tat dinh (CA01 82,24%)
    Planner.rows, Planner.decision = H05, dict(DECISION_H05, limit=10)
    code, body = ask(client, "line nào thấp nhất so với kế hoạch tháng 8/2026?", P_KH, "b53b5t1-t4a")
    txt = str(body.get("chat_text") or "")
    check("T4a limit 10 > 5 dong -> van tat dinh CA01 (%s | %s)" % (txt[:160], LLM_GOI),
          code == 200 and "CA01" in txt and "82,24%" in txt and LLM_GOI == [])
    # limit = 5 == 5 dong tra ve -> PHAI coi la bang bi cat -> LLM nhan xet, khong tu bia top-1
    Planner.rows, Planner.decision = H05, dict(DECISION_H05, limit=5)
    code, body = ask(client, "line nào thấp nhất so với kế hoạch tháng 8/2026?", P_KH, "b53b5t1-t4b")
    check("T4b limit 5 == 5 dong -> bi cat, di LLM (%s)" % LLM_GOI, code == 200 and "analysis" in LLM_GOI)


try:
    logging.getLogger().setLevel(logging.WARNING)
    phan_t_don_vi()
    install()
    phan_t4()
finally:
    restore()

print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
