# -*- coding: utf-8 -*-
"""B65-8c — cau co KHUNG GIO ma B70a con bo sot -> hoi lai, khong tra so ca ngay.

Mo rong dau_hieu_ca.co_khung_gio (chi NHAN BIET de hoi lai, khong doc gio — doc la viec B70b / bo doc thoi gian):
  - "between 7 and 9 am", "from 7 to 9 yesterday" (en, hai dau co the tran, can am/pm hoac tu ngay-gio canh);
  - "T7-9h hôm qua" (T7 = thu 7 hay ma -> mo ho -> hoi lai); "7.10-9.10 hôm qua" (gio 7h10 hay ngay 7/10 -> mo ho);
  - dau noi "~" "～" (toan kho) va "에서" (7시에서 9시); chu toan kho NFKC ("７ｈ－９ｈ").
A. 9 cau de x vi/en/ko: co_khung_gio True.   B. >= 30 cau doi chung KHONG bi chan nham (khoang ngay, so luong, top N...).
C. /analyze (TestClient, LLM/MES gia): cau de -> hoi lai, 0 MES; cau doi chung -> MES chay.
D. Dot bien: bo NFKC / bo dau ~ / bo lop "between..and" -> cac ca A phai do.
Chay:  python tests/test_b65_8c.py   (tu thu muc Backend). Khong goi Groq / MES / Redis / DB that.
"""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import io
import json
import os
import re
import sys
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

API_KEY = "khoa-thu-b658c"
ENV = {
    "BACKEND": "groq", "API_KEYS": API_KEY, "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://172.17.0.1:19083", "DJVN": "http://172.17.0.1:19084"}),
    "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
    "EXTERNAL_API_TOKEN": "tokB658c-DichVu", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://b658c:x@127.0.0.1:1/khong_co",
}
SAVED = {k: os.environ.get(k) for k in ENV}
os.environ.update(ENV)

import httpx  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import app as appmod  # noqa: E402
from app import history  # noqa: E402
from app.adapters import mes_gateway  # noqa: E402
from app.ai import groq_keys, llm_router, synthesis  # noqa: E402
from app.cache import redis_cache  # noqa: E402
from app.planner import dau_hieu_ca  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402
from app.usage import meter  # noqa: E402

fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


# ============================================================================ B-E. qua /analyze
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
        raise RuntimeError("b658c: khong goi LLM ngoai chon cong cu")


SO_MES = 913579      # so dac trung cua MES gia: thay trong payload = da tra so
MES = []


async def fake_request(method, url, **kw):
    MES.append((str(url), dict(kw.get("params") or {}), kw.get("json")))
    return mes_gateway.CachedResponse(200, json.dumps({"data": []}))


REAL_POST = httpx.AsyncClient.post


async def fake_post(self, url, *a, **kw):
    MES.append((str(url), {}, kw.get("json")))
    return httpx.Response(200, json={"data": []},
                          request=httpx.Request("POST", str(url)))


async def fake_intent(query):
    return {"intent": "statistic", "source": "b658c"}


async def fake_none(*a, **kw):
    return None


async def fake_analysis(**kw):
    return "nhan xet gia"


def fake_route(messages, *a, **kw):
    return "TRA LOI GIA"


LOG = []


def fake_finish(**kw):
    LOG.append(dict(kw))
    return REAL["finish"](**kw)


FC = FakeCache()
RC = redis_cache.cache
REAL = {"get": RC.get, "set": RC.set, "delete": RC.delete, "has_keys": groq_keys.has_keys,
        "chat_async": groq_keys.chat_async, "ENABLED": ts.ENABLED, "parse": appmod.intent_parser.parse,
        "ctx": appmod.context_manager, "record": history.record_exchange, "route": llm_router.route_llm,
        "analysis": synthesis.generate_analysis, "request": mes_gateway.request, "finish": meter.finish_request,
        "chan": appmod._chan_vi_ca, "loai": dau_hieu_ca.loai_ca}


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
    meter.finish_request = fake_finish
    httpx.AsyncClient.post = fake_post
    RC.get, RC.set, RC.delete = FC.get, FC.set, FC.delete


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
    mes_gateway.request = REAL["request"]
    meter.finish_request = REAL["finish"]
    appmod._chan_vi_ca = REAL["chan"]
    dau_hieu_ca.loai_ca = REAL["loai"]
    httpx.AsyncClient.post = REAL_POST
    for k, v in SAVED.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


client = TestClient(appmod.app, raise_server_exceptions=False)
SID = "b658c-phien"
SV = {"last_time_from": "2026-09-01", "last_time_to": "2026-09-30", "factory_code": "FAC01",
      "last_entity": "production", "last_group_by": ["line"]}
BANG_CU = [{"line": "LA01", "totalActualQty": SO_MES}, {"line": "LB02", "totalActualQty": 5150}]


def ask(text, plan, saved=SV, factory="TMS", locale="vi"):
    Groq.plan = plan
    MES.clear()
    LOG.clear()
    FC.store.clear()      # moi luot sach cache (chon cong cu, ket qua MES): D3 so lan goi MES giua hai lan chay
    FC.store["session:%s:last_result" % SID] = json.loads(json.dumps(BANG_CU))
    FC.store["session:%s:last_result_cat" % SID] = False
    Ctx.saved = dict(saved or {})
    ctx = {"locale": locale, "session_id": SID}
    if factory:
        ctx["factoryCode"] = factory
    r = goi_analyze(client, "/analyze", json={"input": text, "context": {"mesToken": "token-test-b111-gia", **(ctx or {})}}, headers={"Authorization": "Bearer " + API_KEY})
    try:
        return r.status_code, r.json()
    except Exception:
        return r.status_code, {}


def bi_chan(code, body):
    return (code == 200 and (body.get("intent") or {}).get("source") == "ca_chua_tach"
            and (body.get("abstain") or {}).get("reason") == "ca_chua_tach" and not MES
            and str(SO_MES) not in json.dumps(body, ensure_ascii=False)
            and not (body.get("planner_result") or {}).get("data"))


def _mo_ta(code, body):
    return "code=%s src=%s mes=%d" % (code, (body.get("intent") or {}).get("source"), len(MES))


def P(tool, gb=None):
    return {"kind": "data", "tool": tool, "args": {"group_by": list(gb or [])}}


MUSE_Q3 = [
    ("Q3-0012", "ca dem hom qua line MO01 ra bao nhieu", "TMS", P("san_luong")),
    ("Q3-0061", "OP line FC01 ca dem hom qua bao nhieu", "DJVN", P("oee")),
    ("Q3-0093", "yield ca dem hom qua line SA01 bao nhieu", "TMS", P("loi")),
    ("Q3-0107", "dung may ca dem hom qua line ASSB bao nhieu phut", "DJVN", P("dung_may")),
    ("Q3-0120", "dung line ca dem hom qua line BA01 bao nhieu phut", "DJVN", P("dung_may")),
    ("Q3-0388", "may Fusing B ca dem hom qua dung bao lau", "DJVN", P("dung_may")),
    ("Q3-0395", "may Winding 077B ca dem hom qua dung bao nhieu lan", "DJVN", P("dung_may")),
]




def kg(c):
    return dau_hieu_ca.co_khung_gio(c)


def chan_kg(code, body):
    ab = (body.get("abstain") or {}).get("reason") or ""
    return code == 200 and not MES and (ab.startswith("chua_co_cong_cu") or ab == "ca_chua_tach")


# (cau, ngon ngu). Moi cau de ghep voi mot thuoc do; co ban co ngay va ban bien the.
DE = [
    ("CA01 라인 생산량 7~9시 어제", "ko"), ("CA01 라인 어제 7~9시 생산량", "ko"), ("7~9시 어제 CA01 생산량", "ko"),
    ("CA01 라인 생산량 오후 7-9시 어제", "ko"), ("CA01 라인 생산량 오전 7시에서 9시 어제", "ko"),
    ("CA01 라인 생산량 어제 7～9시", "ko"),
    ("production of line CA01 between 7 and 9 am yesterday", "en"),
    ("production of line CA01 between 7 and 9 am", "en"), ("production of line CA01 between 7 and 9pm today", "en"),
    ("production of line CA01 between 7:30 and 9:30 yesterday", "en"),
    ("production of line CA01 from 7 to 9 yesterday", "en"), ("yesterday from 7 to 9 production of line CA01", "en"),
    ("production of line CA01 from 7 to 9 today", "en"), ("production of line CA01 from 7 to 9 this morning", "en"),
    ("sản lượng line CA01 ７ｈ－９ｈ hôm qua", "vi"), ("sản lượng line CA01 ７ｈ～９ｈ hôm qua", "vi"),
    ("sản lượng line CA01 7.10-9.10 hôm qua", "vi"), ("sản lượng line CA01 hôm qua 7.10 - 9.10", "vi"),
    ("sản lượng line CA01 T7-9h hôm qua", "vi"), ("sản lượng line CA01 T7~9h hôm qua", "vi"),
    ("san luong line CA01 hom qua toi 7h-9h", "vi"), ("san luong line CA01 toi 7h-9h hom qua", "vi"),
    ("sản lượng line CA01 hôm qua 7h~9h~11h", "vi"), ("sản lượng line CA01 hôm qua 7h～9h", "vi"),
    ("sản lượng line CA01 hôm qua 7h—9h", "vi"), ("sản lượng line CA01 hôm qua 7h–9h", "vi"),
    ("sản lượng line CA01 hôm qua từ 7 đến 9 giờ", "vi"),
]

# Doi chung: KHONG phai khung gio -> co_khung_gio False
DOI = [
    "production of line CA01 from 7 to 9 October", "production of line CA01 from 7 to 9 Oct", "from 7 to 9 October line CA01",
    "between 7 and 9 lines which has the most output", "top 7 to 9 lines by output", "production of line CA01 between 7 and 9 pieces",
    "show lines 7 to 9", "from 7 to 9 stations", "between 3 and 5 defects yesterday per line",
    "sản lượng 7-9 kg hôm qua", "sản lượng từ ngày 7 đến 9 tháng 10", "sản lượng 7-9/10", "sản lượng line CA01 7.10-9.10",
    "sản lượng từ 7/10 đến 9/10 line CA01", "sản lượng 7 đến 9 line", "sản lượng T7 hôm qua line CA01",
    "sản lượng thứ 7 tuần trước", "sản lượng T7-T9 line CA01", "mã vật tư T7-91 còn bao nhiêu", "tối ưu kế hoạch line CA01",
    "sản lượng top 7-9 line hôm qua", "sản lượng line CA01 hôm qua 7-9 lần dừng", "máy CAS01-110 hôm qua",
    "sản lượng line CA01 từ 5g đến 10g trọng lượng", "dừng máy mất 1h-2h hôm qua line CA01", "sản lượng line CA01 tuần 7 đến tuần 9",
    "CA01 라인 생산량 7월~9월", "CA01 라인 생산량 7~9일", "CA01 라인 1조 생산량 어제", "output of line CA01 yesterday",
    "output of line CA01 from 2026-10-07 to 2026-10-09", "sản lượng quý 3 line CA01", "what changed between version 7 and 9",
    "sản lượng line CA01 từ tháng 7 đến tháng 9", "FAC01 DJVN1 hôm qua 15.10", "sản lượng 7.5-9.5 kg hôm qua",
]


def phan_a():
    for cau, lc in DE:
        check("A khung gio nhan duoc [%s] %r" % (lc, cau), kg(cau))
    for c in DOI:
        check("B doi chung khong chan %r" % c, not kg(c))
    check("A khong phai chuoi", kg(None) is False and kg(5) is False and kg("") is False)
    for s in ("between " + "7 and " * 4000, "from 7 to " * 4000, "7.10-" * 8000, "T7-" * 8000):
        t0 = time.monotonic()
        kg(s[:30000])
        check("A ReDoS 30k < 0,5 s (%r)" % s[:10], time.monotonic() - t0 < 0.5)


def phan_c():
    for cau, lc in DE:
        code, body = ask(cau, P("san_luong"), locale=lc)
        check("C /analyze hoi lai [%s] %r (%s)" % (lc, cau, _mo_ta(code, body)), chan_kg(code, body))
    for c in ("production of line CA01 from 7 to 9 October", "top 7 to 9 lines by output yesterday",
              "sản lượng line CA01 7-9 kg hôm qua", "sản lượng line CA01 T7 hôm qua", "sản lượng line CA01 từ 7/10 đến 9/10",
              "sản lượng line CA01 hôm qua"):
        code, body = ask(c, P("san_luong"))
        ab = (body.get("abstain") or {}).get("reason") or ""
        check("C /analyze doi chung khong chan khung gio %r (%s)" % (c, _mo_ta(code, body)),
              code == 200 and ab != "chua_co_cong_cu:khung_gio" and ab != "ca_chua_tach")


def phan_d():
    cac_a = [c for c, _ in DE]
    real = (dau_hieu_ca._chuan, dau_hieu_ca._KHUNG_GIO, dau_hieu_ca._KHUNG_EN)
    try:
        # bo NFKC: chu toan kho khong con ve ASCII
        dau_hieu_ca._chuan = lambda t: re.sub(r"\s", " ", t).translate(dau_hieu_ca._AN)
        check("D1 bo NFKC -> mat ca toan kho", not kg("sản lượng line CA01 ７ｈ－９ｈ hôm qua"))
        dau_hieu_ca._chuan = real[0]
        # bo dau ~ / ～
        dau_hieu_ca._KHUNG_GIO = dau_hieu_ca._xay_khung_gio(dau_hieu_ca._xay_noi("-‒–—−"))
        check("D2 bo dau ~ -> mat ca '7h~9h~11h' va '7~9시'",
              not kg("sản lượng line CA01 hôm qua 7h~9h~11h") and not kg("CA01 라인 생산량 7~9시 어제"))
        dau_hieu_ca._KHUNG_GIO = real[1]
        # bo lop between..and
        dau_hieu_ca._KHUNG_EN = re.compile(r"(?!x)x")
        check("D3 bo lop between..and -> mat ca en",
              not kg("production of line CA01 between 7 and 9 am yesterday") and not kg("from 7 to 9 yesterday"))
    finally:
        dau_hieu_ca._chuan, dau_hieu_ca._KHUNG_GIO, dau_hieu_ca._KHUNG_EN = real
    check("D0 hoan nguyen", all(kg(c) for c in cac_a if "T7" not in c))


phan_a()
install()
try:
    for fn in (phan_c,):
        fn()
finally:
    restore()
phan_d()
print("DAT — 0 loi / %d ca" % total if not fails else "HONG — %d loi / %d ca" % (fails, total))
sys.exit(1 if fails else 0)
