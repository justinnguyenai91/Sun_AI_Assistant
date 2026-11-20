# -*- coding: utf-8 -*-
"""B70a — cau neu CA ma Sun chua loc duoc theo khung ca -> hoi lai co huong dan, KHONG tra so ca ngay (luat H59).

A. dau_hieu_ca.loai_ca: >= 60 cau neu ca (vi co/khong dau, en, ko) -> co; >= 60 cau bay -> None; lop chia/cu the.
B. /analyze (TestClient, LLM/MES gia): 7 cau MUSE-Q3 (0012, 0061, 0093, 0107, 0120, 0388, 0395) x ke hoach cong
   cu / None -> source ca_chua_tach, khong goi MES, khong so cua bang trong payload, co cau huong dan; request_log
   error_code = ca_chua_tach. Cau en / ko -> cau huong dan dung ngon ngu.
C. Cho qua: chia theo ca ma ke hoach co chieu shift, tra_kho, bang cu da chia ca; tuyen chat; du bao cuoi ca.
D. >= 200 cau KHONG neu ca lay tu test_b69_tester / test_thoi_gian_chung / test_dinh_tuyen_chung -> cong tra None;
   mot mau qua /analyze: co cong va bo cong cho cung ket qua (nguon + lan goi MES).
E. Dot bien: bo cong (_chan_vi_ca -> None) / bo nhan biet (loai_ca -> None) -> cac ca B phai do.

Chay:  python tests/test_b70a_ca.py   (tu thu muc Backend). Khong goi Groq / MES / Redis / DB that.
"""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import ast
import io
import json
import os
import re
import sys
# CT4e: nguong thoi gian do bang CPU cua chinh tien trinh (process_time): ReDoS/hieu nang la ton CPU; dong ho tuong
# cham theo tai may (tang 1 song song) -> do gia. Ngu/doi khong tinh, vong lap backtrack van tinh du.
import time
from urllib.parse import urlparse

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

API_KEY = "khoa-thu-b70a"
ENV = {
    "BACKEND": "groq", "API_KEYS": API_KEY, "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://172.17.0.1:19083", "DJVN": "http://172.17.0.1:19084"}),
    "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
    "EXTERNAL_API_TOKEN": "tokB70a-DichVu", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://b70a:x@127.0.0.1:1/khong_co",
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


# ============================================================================ A. nhan biet
CO_CA = [
    # vi co dau
    "sản lượng ca đêm hôm qua", "ca ngày hôm nay line MO01 được bao nhiêu", "ca sáng nay lỗi bao nhiêu",
    "ca chiều qua dừng máy bao lâu", "ca tối hôm qua OEE", "ca khuya hôm qua", "ca trưa nay", "ca 1 hôm qua",
    "ca 2 hôm nay sản lượng", "ca 3 tuần này", "Ca 1 hôm qua", "ca A hôm qua", "ca B tháng 9", "ca III hôm qua",
    "ca này được bao nhiêu", "ca trước lỗi bao nhiêu", "ca hiện tại line FC01", "ca vừa rồi dừng máy",
    "ca trực hôm qua", "giao ca hôm qua sản lượng", "đổi ca lúc mấy giờ sản lượng", "trong ca hôm qua lỗi",
    "3 ca gần nhất sản lượng", "2 ca qua line A", "sản lượng ca1 hôm qua", "ca kế tiếp kế hoạch",
    "sản lượng theo ca hôm nay", "lỗi từng ca tháng 9", "mỗi ca dừng máy bao nhiêu", "các ca hôm qua",
    "ca làm việc hôm qua", "ca kíp hôm qua", "SẢN LƯỢNG CA ĐÊM HÔM QUA",
    # vi khong dau (MUSE-Q3)
    "ca dem hom qua line MO01 ra bao nhieu", "OP line FC01 ca dem hom qua bao nhieu",
    "yield ca dem hom qua line SA01 bao nhieu", "dung may ca dem hom qua line ASSB bao nhieu phut",
    "dung line ca dem hom qua line BA01 bao nhieu phut", "may Fusing B ca dem hom qua dung bao lau",
    "may Winding 077B ca dem hom qua dung bao nhieu lan", "san luong ca ngay line CA01 hom qua bao nhieu",
    "san luong theo tung ca hom nay line CA01", "OEE theo ca hom nay line BA01", "ca sang nay", "ca toi qua",
    "xuat kho ca dem hom qua line CA01 bao nhieu",
    # ky tu la / NFD / NBSP
    "ca\u00a0đêm hôm qua", "ca\u200b đêm hôm qua", "ca đe\u0302m hôm qua", "ca\tđêm hôm qua",
    "\uff43\uff41 đêm hôm qua", "ca đêm\x00", "ca đêm \ud800", "ca 01 hôm qua", "máy air leak test 3 ca gần nhất",
    # en
    "night shift output yesterday", "day shift production of SA01 today", "morning shift defects",
    "evening shift downtime yesterday", "graveyard shift output", "shift 1 output yesterday", "Shift 2 OEE",
    "output by shift today", "defects per shift last week", "line ARMA day shift hom qua duoc may con",
    "loi line RA01 night shift hom nay the nao", "I meant ARMB for the same shift", "nightshift output",
    "output of the last shift", "shift A yesterday", "what did the shift produce",
    # ko
    "어제 야간 근무 불량률이 어땠어", "야간조 ARMB 어제 실적 알려줘", "ARMA 라인 말이야 어제 야간 거 보여줘",
    "주간조 생산량", "오전조 실적", "오후조 불량", "1조 실적 어제", "2조 생산량", "3교대 생산량", "교대별 실적",
    "주간 근무 실적", "주야간 생산량", "A조 어제 실적",
]
BAY = [
    "", "   ", "các line hôm qua", "cá tháng 9", "cà phê", "cả ngày hôm qua sản lượng", "sản lượng cả tuần",
    "ca sĩ", "ca biên thường gặp", "ca khúc", "ca dao", "ca ngợi", "line CA01 hôm qua", "line CA3 hôm qua",
    "CAS01-110 dừng máy bao lâu", "máy CAS01-010 tháng 9", "CAM line", "CA0 tháng 9", "line CA 1 hôm qua",
    "what is the case", "cascade defects", "case study", "shift the plan to next week", "please shift it by 2 days",
    "can you shift the schedule", "hom nay ca hai nha may lam duoc bao nhieu", "OEE hom nay ca hai nha may the nao",
    "loi hom nay ca hai nha may the nao", "ton kho hien tai ca hai nha may the nao", "thang 9 ca hai nha may",
    "Q3 va Q4 line CA01 lam tong bao nhieu", "trong ca thang 9 loi bao nhieu", "het ca thang 9",
    "so sánh cả hai line", "cả ba nhà máy", "2주간 생산량", "주간 보고서", "주간 평균 불량률", "이번 주간 실적",
    "1조 원 매출", "조립 라인 생산량", "조회해 줘", "어제 생산량", "오늘 불량률", "지난주 실적", "sản lượng hôm qua",
    "OEE tháng 9 line BA01", "dừng máy tuần trước", "theo line đi", "theo ngày", "per day output", "by line",
    "yesterday output", "this morning output", "last night downtime", "tối qua dừng máy", "đêm qua sản lượng",
    "sáng nay lỗi", "line CA01 tháng 9 dừng bao lâu", "CA012 tháng 9", "cao nhất", "cách tính OEE", "cắt giảm",
    "ca", "lịch cả tuần", "sản lượng CA 01", "line CA 02 tháng 9", "model 5582-HA0 ngay 13/10 duoc may con", "time-shifted output", "shifted plan",
    None, 5, ["ca đêm"],
]


def phan_a():
    co = [s for s in CO_CA]
    check("A0 >= 60 cau neu ca (%d)" % len(co), len(co) >= 60)
    check("A0 >= 60 cau bay (%d)" % len(BAY), len(BAY) >= 60)
    for s in co:
        check("A1 neu ca: %r" % s, dau_hieu_ca.loai_ca(s) is not None)
    for s in BAY:
        check("A2 khong phai ca: %r" % (s,), dau_hieu_ca.loai_ca(s) is None)
    for s in ("sản lượng theo ca hôm nay", "lỗi từng ca tháng 9", "output by shift today", "defects per shift",
              "교대별 실적", "các ca hôm qua", "ca làm việc hôm qua"):
        check("A3 chia theo ca: %r" % s, dau_hieu_ca.loai_ca(s) == dau_hieu_ca.CHIA_THEO_CA)
    for s in ("sản lượng ca đêm theo line", "theo ca đêm", "night shift by line", "야간 교대별"):
        check("A4 co ca cu the -> cu the: %r" % s, dau_hieu_ca.loai_ca(s) == dau_hieu_ca.CA_CU_THE)
    # ReDoS / cau rat dai
    t0 = time.process_time()
    for s in ("ca " * 30000, "theo " * 20000 + "x", "a" * 100000, "shift " * 20000, "주간" * 30000, "1조" * 30000,
              "ca\u00a0" * 30000, "\u200b" * 100000):
        dau_hieu_ca.loai_ca(s)
    check("A5 cau rat dai < 2 s", time.process_time() - t0 < 2.0)
    check("A6 cau dai co ca o cuoi", dau_hieu_ca.loai_ca("line A " * 2000 + "ca đêm") is not None)
    # cau huong dan: dung ngon ngu, khong co so lieu (chi so gio vi du)
    for lc, mau in (("vi", "chưa tách được số theo ca"), ("en", "cannot split figures by shift"),
                    ("ko", "교대"), ("vi-VN", "khung giờ"), (None, "Sun chưa"), ("xx", "cannot split figures by shift")):  # BAI56 C24L: chuoi la -> en
        check("A7 cau huong dan %s" % lc, mau in dau_hieu_ca.cau_huong_dan(lc))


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
        raise RuntimeError("b70a: khong goi LLM ngoai chon cong cu")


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
        "chat_async": groq_keys.chat_async, "ENABLED": ts.ENABLED,         "ctx": appmod.context_manager, "record": history.record_exchange, "route": llm_router.route_llm,
        "analysis": synthesis.generate_analysis, "request": mes_gateway.request, "finish": meter.finish_request,
        "chan": appmod._chan_vi_ca, "loai": dau_hieu_ca.loai_ca}


def install():
    groq_keys.has_keys = lambda: True
    groq_keys.chat_async = Groq.chat_async
    ts.ENABLED = True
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
SID = "b70a-phien"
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


FACTORY_CONFIG_PATH = "/factory-configuration/search"


def is_factory_config_call(url):
    """GS E769: reading the Factory Configuration (shift configuration, cached
    per factory) is legitimate configuration data, not a business-data call.
    Match the exact endpoint path only: the parsed URL path must end with the
    configuration path as its final segment, so a different endpoint such as
    '.../factory-configuration/search-v2', a longer path, or the string
    appearing inside a query string does NOT count as a configuration call."""
    path = urlparse(str(url)).path
    return path == FACTORY_CONFIG_PATH or path.endswith("/" + FACTORY_CONFIG_PATH.lstrip("/"))


def data_mes_calls():
    """MES calls that fetch business data (every recorded call except the
    Factory Configuration read exempted by GS E769)."""
    return [entry for entry in MES if not is_factory_config_call(entry[0])]


def bi_chan(code, body):
    return (code == 200 and (body.get("intent") or {}).get("source") == "ca_chua_tach"
            and (body.get("abstain") or {}).get("reason") == "ca_chua_tach" and not data_mes_calls()
            and str(SO_MES) not in json.dumps(body, ensure_ascii=False)
            and not (body.get("planner_result") or {}).get("data"))


def _mo_ta(code, body):
    return "code=%s src=%s mes=%d" % (code, (body.get("intent") or {}).get("source"), len(data_mes_calls()))


def P(tool, gb=None):
    return {"kind": "data", "tool": tool, "args": {"group_by": list(gb or [])}}


# LLM verdicts used by several suites: threshold command (che_do=ra_lenh) and "draw a bar chart" over the table on screen
LENH = {"kind": "chat", "tool": None, "args": {}, "khung": {
    "loai_cau": "lenh_nguong", "lenh_nguong": {"che_do": "ra_lenh", "nguyen_van": "target OEE 95%"}}}
CHART = {"kind": "about_result", "khung": {"loai_cau": "about_result", "hien_thi": {"bieu_do": "bar"}}}

MUSE_Q3 = [
    ("Q3-0012", "ca dem hom qua line MO01 ra bao nhieu", "TMS", P("san_luong")),
    ("Q3-0061", "OP line FC01 ca dem hom qua bao nhieu", "DJVN", P("oee")),
    ("Q3-0093", "yield ca dem hom qua line SA01 bao nhieu", "TMS", P("loi")),
    ("Q3-0107", "dung may ca dem hom qua line ASSB bao nhieu phut", "DJVN", P("dung_may")),
    ("Q3-0120", "dung line ca dem hom qua line BA01 bao nhieu phut", "DJVN", P("dung_may")),
    ("Q3-0388", "may Fusing B ca dem hom qua dung bao lau", "DJVN", P("dung_may")),
    ("Q3-0395", "may Winding 077B ca dem hom qua dung bao nhieu lan", "DJVN", P("dung_may")),
]


def phan_b():
    for ma, cau, fac, plan in MUSE_Q3:
        # retired 1B: the [none] variant (no plan -> the old gate still blocked on the question words) is gone; with
        # one brain a failed selector call is "Sun is busy" (checked below, 7 x B2-B4 = 21 retired, B1 kept as busy).
        for ten, p in (("plan", plan), ("plan_shift", dict(plan, args={"group_by": ["shift"]})),
                       ("qa", {"kind": "about_result"})):
            code, body = ask(cau, p, factory=fac)
            check("B1 %s [%s] chan (%s)" % (ma, ten, _mo_ta(code, body)), bi_chan(code, body))
            txt = str(body.get("chat_text") or "")
            check("B2 %s [%s] co cau huong dan" % (ma, ten), "chưa tách được số theo ca" in txt and "khung giờ" in txt)
            check("B3 %s [%s] request_log error_code=ca_chua_tach answer_kind=abstain %s" % (ma, ten, LOG[-1:]),
                  bool(LOG) and LOG[-1].get("error_code") == "ca_chua_tach" and LOG[-1].get("answer_kind") == "abstain")
            blocks = body.get("blocks") or []
            check("B4 %s [%s] payload v2: blocks text = chat_text" % (ma, ten),
                  any(b.get("type") == "text" and "khung giờ" in str(b.get("content")) for b in blocks)
                  and body.get("response_version") is not None)
        code, body = ask(cau, None, factory=fac)
        check("B1 %s [busy] selector failed -> llm_busy, 0 MES, no old-table number (%s)" % (ma, _mo_ta(code, body)),
              code == 200 and (body.get("intent") or {}).get("source") == "llm_busy" and not MES
              and str(SO_MES) not in json.dumps(body, ensure_ascii=False))
    # ngon ngu: cau en / ko -> cau huong dan en / ko
    for cau, lc, mau in (("what was the night shift output of line MO01 yesterday", "en", "cannot split figures by shift"),
                         ("어제 야간 MO01 생산량", "ko", "교대"),
                         ("어제 야간 근무 MO01 실적 보여줘", "vi", "교대")):
        code, body = ask(cau, P("san_luong"), locale=lc)
        check("B5 %r -> chan + cau %s (%s)" % (cau, lc, _mo_ta(code, body)),
              bi_chan(code, body) and mau in str(body.get("chat_text") or ""))
    # cau khong co ky + neu ca -> noi ca truoc (khong hoi ky roi moi noi ca: hai luot thua), khong goi MES
    code, body = ask("sản lượng ca đêm line MO01", P("san_luong"), saved={})
    check("B6 ca khong ky -> ca_chua_tach (%s)" % _mo_ta(code, body), bi_chan(code, body))
    # chia theo ca ma ke hoach mat chieu shift (reconcile bo) / plan None -> chan
    for cau in ("sản lượng theo ca hôm qua line MO01", "dung may tung ca hom qua", "defects by shift yesterday"):
        for ten, p in (("khong_shift", P("san_luong", ["line"])), ("ton_kho", P("ton_kho"))):
            code, body = ask(cau, p)
            check("B7 chia ca %r [%s] chan (%s)" % (cau, ten, _mo_ta(code, body)), bi_chan(code, body))
        code, body = ask(cau, None)   # selector failed: busy, never the old table, 0 MES
        check("B7 chia ca %r [busy] llm_busy, 0 MES (%s)" % (cau, _mo_ta(code, body)),
              (body.get("intent") or {}).get("source") == "llm_busy" and not MES)
    # bieu do ca cu the -> khong ve bang cu (so ca ngay)
    code, body = ask("vẽ biểu đồ ca đêm", None)
    check("B8 ve bieu do ca dem khong lay bang cu (%s)" % _mo_ta(code, body),
          str(SO_MES) not in json.dumps(body, ensure_ascii=False) and (body.get("intent") or {}).get("source") != "chart")


def phan_b1_config():
    """GS E769 pin: the B1 block must still hold with 0 business-data calls
    before the block, while a Factory Configuration read is exempt. A single
    business-data call before the block must make the block check fail."""
    blocked_body = {"intent": {"source": "ca_chua_tach"},
                    "abstain": {"reason": "ca_chua_tach"}, "planner_result": {}}
    config_url = "http://172.17.0.1:19083/api/rest/v1/factory-configuration/search"
    MES.clear()
    MES.append((config_url, {}, None))
    check("B1C config-only call before block -> still blocked, 0 data calls", bi_chan(200, blocked_body))
    MES.append(("http://172.17.0.1:19083/api/rest/v1/process-defect/search-v2", {}, None))
    check("B1C config + process-defect data call before block -> not counted as blocked", not bi_chan(200, blocked_body))
    MES.clear()
    MES.append(("http://172.17.0.1:19084/api/rest/v1/production/search-v2", {}, None))
    check("B1C production data call before block -> not counted as blocked", not bi_chan(200, blocked_body))
    MES.clear()
    MES.append(("http://172.17.0.1:19083/api/rest/v1/factory-configuration/search-v2", {}, None))
    check("B1C search-v2 path is not the config endpoint -> counts as data", not bi_chan(200, blocked_body))
    MES.clear()
    MES.append(("http://172.17.0.1:19083/api/rest/v1/production/search-v2?next=/factory-configuration/search", {}, None))
    check("B1C config string inside query -> counts as data", not bi_chan(200, blocked_body))
    MES.clear()
    # end to end: a real first-factory blocked ask, then an injected data call
    code, body = ask("ca dem hom qua line MO01 ra bao nhieu", P("san_luong"), factory="TMS")
    check("B1C e2e blocked ask has 0 data calls (%s)" % _mo_ta(code, body), bi_chan(code, body))
    MES.append(("http://172.17.0.1:19083/api/rest/v1/process-defect/search-v2", {}, None))
    check("B1C e2e injected data call -> block check fails", not bi_chan(code, body))
    MES.clear()


def phan_c():
    # chia theo ca + ke hoach co chieu shift -> cho qua (cong cu co chieu shift tra so tung ca)
    for cau, p in (("sản lượng theo ca hôm qua line MO01", P("san_luong", ["shift"])),
                   ("dừng máy theo ca hôm qua", P("dung_may", ["shift", "line"])),
                   ("OEE by shift yesterday", P("oee", ["shift"]))):
        code, body = ask(cau, p)
        check("C1 chia ca co chieu shift %r khong chan (%s)" % (cau, _mo_ta(code, body)),
              code == 200 and (body.get("intent") or {}).get("source") != "ca_chua_tach")
    # ham thuan: tra_kho / chi kho / bang cu da chia ca / du bao cuoi ca / tuyen chat khong qua cong
    f = appmod._chan_vi_ca
    check("C2 tra_kho chia ca", f("mỗi ca quét bao nhiêu lượt tháng 8", {"kind": "data", "tool": "tra_kho"}, {}) is None)
    check("C3 chi kho chia ca", f("mỗi ca quét bao nhiêu lượt tháng 8", {"kind": "chat"}, {}, "data", True) is None)
    check("C3b chi kho chia ca, bo chon tat (plan None)", f("Thống kê số lượt quét mỗi ca", None, {}) is None)
    check("C3c chi kho nhung ke hoach API khong chia ca -> chan",
          f("Hôm nay mỗi ca quét bao nhiêu lượt?", P("san_luong"), {}) == "ca_chua_tach")
    check("C4 bang cu da chia ca", f("theo ca thì sao", {"kind": "about_result"},
                                     {"last_group_by": ["shift"]}, "about_result") is None)
    check("C5 bang cu chua chia ca -> chan", f("theo ca thì sao", {"kind": "about_result"},
                                               {"last_group_by": ["line"]}, "about_result") == "ca_chua_tach")
    check("C6 tra_kho ca cu the -> chan", f("ca đêm hôm qua quét bao nhiêu", {"kind": "data", "tool": "tra_kho"},
                                            {}) == "ca_chua_tach")
    check("C7 khong neu ca", f("sản lượng hôm qua", P("san_luong"), {}) is None)
    for cau in ("dự báo cuối ca hôm nay line MO01", "dự báo sản lượng đến cuối ca", "forecast to end of shift today"):
        check("C8 du bao cuoi ca cho qua %r" % cau, f(cau, P("san_luong"), {}) is None)
    for cau in ("dự báo sản lượng ca đêm hôm nay", "sản lượng cuối ca hôm qua", "sản lượng ca này hôm qua",
                "forecast night shift output today"):
        check("C9 khong phai du bao ca dang chay -> chan %r" % cau, f(cau, P("san_luong"), {}) == "ca_chua_tach")
    # khung gio ro (khi bo doc tra moc co gio, B65-8) -> cho qua; moc chi ngay -> chan
    real_find = appmod._time_expressions_find
    try:
        appmod._time_expressions_find = lambda t: {"from": "2026-10-18T22:00:00", "to": "2026-10-19T06:00:00"}
        check("C10 co khung gio -> cho qua", f("ca đêm từ 22h hôm qua đến 6h sáng nay", P("san_luong"), {}) is None)
        appmod._time_expressions_find = lambda t: {"from": "2026-10-18", "to": "2026-10-18"}
        check("C11 moc chi ngay -> chan", f("ca đêm hôm qua", P("san_luong"), {}) == "ca_chua_tach")
    finally:
        appmod._time_expressions_find = real_find
    # tuyen chat: cau khong lay so ("ca dem lam may gio") khong bi cong ca
    code, body = ask("ca đêm làm mấy giờ", {"kind": "chat"})
    check("C12 tuyen chat khong chan (%s)" % _mo_ta(code, body),
          code == 200 and (body.get("intent") or {}).get("source") != "ca_chua_tach")
    # kieu la trong ke hoach / ngu canh -> khong nem, chan nhu thuong
    for tp, sc in (("rac", None), ({"kind": "data", "args": "x"}, {"last_group_by": 5}),
                   ({"kind": "data", "args": {"group_by": "shift"}}, {})):
        try:
            r = f("theo ca hôm qua", tp, sc)
            check("C13 kieu la %r -> khong nem" % (tp,), r in (None, "ca_chua_tach"))
        except Exception as e:  # noqa: BLE001
            check("C13 kieu la %r nem %s" % (tp, type(e).__name__), False)
    check("C14 group_by chuoi 'shift' -> cho qua", f("theo ca hôm qua", {"kind": "data", "args": {"group_by": "shift"}},
                                                     {}) is None)


# ---- D. cau KHONG neu ca cua cac bo dinh tuyen / thoi gian / B69 -> cong khong doi gi
def _chuoi_cau(path):
    src = open(path, encoding="utf-8").read()
    out = []
    for node in ast.walk(ast.parse(src)):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            s = node.value
            # cau hoi nguoi dung: co chu, khong phai ten ca / thong diep (co dau cach, ngan hon 200, khong co "%")
            if 3 <= len(s) <= 200 and " " in s.strip() and "%" not in s and "\n" not in s and re.search(r"[^\W\d_]", s):
                out.append(s)
    return out


def phan_d():
    here = os.path.dirname(os.path.abspath(__file__))
    cau = []
    for ten in ("test_b69_tester.py", "test_thoi_gian_chung.py", "test_dinh_tuyen_chung.py"):
        cau += _chuoi_cau(os.path.join(here, ten))
    cau = list(dict.fromkeys(cau))
    khong_ca = [c for c in cau if dau_hieu_ca.loai_ca(c) is None]
    co_ca = [c for c in cau if dau_hieu_ca.loai_ca(c) is not None]
    print("GHI CHU D: %d chuoi, %d khong neu ca, %d co dau hieu ca: %s" % (len(cau), len(khong_ca), len(co_ca), co_ca[:40]))
    check("D1 >= 200 cau khong neu ca (%d)" % len(khong_ca), len(khong_ca) >= 200)
    plans = (P("san_luong"), None, {"kind": "about_result"}, {"kind": "chat"}, P("loi", ["shift"]))
    bad = [c for c in khong_ca for p in plans if appmod._chan_vi_ca(c, p, SV, "data") is not None]
    check("D2 cong tra None cho moi cau khong neu ca (%s)" % bad[:5], not bad)
    # mau qua /analyze: co cong va bo cong -> cung nguon + cung lan goi MES
    mau = khong_ca[::max(1, len(khong_ca) // 40)][:40]
    lech = []
    for c in mau:
        for p in (P("san_luong", ["line"]), None):
            appmod._chan_vi_ca = REAL["chan"]
            code1, b1 = ask(c, p)
            m1 = [u for u, _, _ in MES]
            appmod._chan_vi_ca = lambda *a, **k: None
            code2, b2 = ask(c, p)
            m2 = [u for u, _, _ in MES]
            appmod._chan_vi_ca = REAL["chan"]
            k1 = (code1, (b1.get("intent") or {}).get("source"), (b1.get("decision") or {}).get("mode"),
                  b1.get("chat_text"))
            k2 = (code2, (b2.get("intent") or {}).get("source"), (b2.get("decision") or {}).get("mode"),
                  b2.get("chat_text"))
            # oee_service giu cache trong tien trinh (khong qua Redis) -> lan chay sau co the goi MES it hon; chi doi
            # hoi lan sau khong goi endpoint nao lan truoc khong goi
            if k1 != k2 or not set(m2) <= set(m1):
                lech.append((c, k1[:3], k2[:3], sorted(set(m2) - set(m1))[:3]))
    check("D3 %d cau x 2 duong: co cong = bo cong (%s)" % (len(mau), lech[:3]), not lech and len(mau) >= 30)


# ---- E. dot bien
def phan_e():
    bat = 0
    try:
        appmod._chan_vi_ca = lambda *a, **k: None
        for ma, cau, fac, plan in MUSE_Q3:
            code, body = ask(cau, plan, factory=fac)
            bat += 0 if bi_chan(code, body) else 1
    finally:
        appmod._chan_vi_ca = REAL["chan"]
    check("E1 bo cong -> 7 cau MUSE-Q3 khong con bi chan (%d/7)" % bat, bat == 7)
    bat = 0
    try:
        dau_hieu_ca.loai_ca = lambda t: None
        for ma, cau, fac, plan in MUSE_Q3:
            code, body = ask(cau, plan, factory=fac)
            bat += 0 if bi_chan(code, body) else 1
    finally:
        dau_hieu_ca.loai_ca = REAL["loai"]
    check("E2 bo nhan biet -> 7 cau khong con bi chan (%d/7)" % bat, bat == 7)
    # sau khi tra lai: chan nhu cu
    code, body = ask(MUSE_Q3[0][1], MUSE_Q3[0][3])
    check("E3 tra lai cong -> chan (%s)" % _mo_ta(code, body), bi_chan(code, body))


# ---- F. vong 2 (tester HONG 35/57): duong ra so truoc cong, cau viet lai, du bao co ten ca, khung gio, tu vung
def phan_f():
    lc_ = dau_hieu_ca.loai_ca
    # F1 tu vung theo lop: hoi / tro mot ca, ca thu tu, ca + gio, ca + "hôm" co dau, ten chung + ten ca, 야근
    for s in ("ca cuối line MO01",
              "ca đầu hôm nay", "ca thứ ba hôm qua", "ca thu 2 hom qua", "ca ấy thì sao", "ca đó lỗi bao nhiêu",
              "ca hôm nay line FC01", "ca hôm qua", "ca 22:00 hôm qua", "ca 6h sáng", "ca 8 giờ tối",
              "ca làm việc đêm hôm qua", "ca kíp 2 hôm qua", "ca sản xuất ngày", "야근 실적", "어제 야근 불량"):
        check("F1 nhan biet ca cu the: %r" % s, lc_(s) == dau_hieu_ca.CA_CU_THE)
    # F2 bay: khong dau "ca hom qua / ca cuoi tuan" = "cả ..."; "theo / mỗi / các ca hôm qua", "mỗi ca 8h" = chia
    for s in ("ca hom qua san luong", "ca cuoi tuan san luong", "ca dau thang 9 loi", "ca cuoi nam", "cá nào ngon",
              "các nhà máy hôm qua", "cả hôm qua sản lượng", "cả 8h"):
        check("F2 khong phai ca cu the: %r" % s, lc_(s) != dau_hieu_ca.CA_CU_THE)
    for s in ("theo ca hôm qua", "mỗi ca hôm nay quét bao nhiêu", "các ca hôm nay", "từng ca hôm qua", "mỗi ca 8h",
              # "ca nào cao nhất" = so sanh giua cac ca: chia theo ca (cho qua khi co so tung ca)
              "ca nào lỗi nhiều nhất", "ca nao dung may lau nhat", "CA NÀO CAO NHẤT"):
        check("F2b chia theo ca: %r" % s, lc_(s) == dau_hieu_ca.CHIA_THEO_CA)
    for s in ("ca thu muc job_dem", "ca thu tu dong", "ca thu co tac dung", "ca thứ tự"):
        check("F2c 'ca thu' khong so thu tu khong phai ca: %r" % s, lc_(s) is None)
    f = appmod._chan_vi_ca
    check("F2d 'ca nào' + chieu shift -> cho qua", f("ca nào sản lượng cao nhất hôm qua", P("san_luong", ["shift"]), {}) is None)
    check("F2d 'ca nào' tren bang da chia ca -> cho qua",
          f("ca nào tệ nhất", {"kind": "about_result"}, {"last_group_by": ["shift"]}, "about_result") is None)
    check("F2d 'ca nào' khong chieu shift -> chan", f("ca nào tệ nhất", P("oee", ["line"]), {}) == "ca_chua_tach")
    # F3 du bao "cuối/hết ca" + TEN ca -> khong phai ca dang chay; "cuối ca" tron / "ca này" -> ca dang chay
    for s in ("dự báo cuối ca đêm", "dự báo cuối ca ngày hôm nay", "dự báo hết ca sáng", "dự báo cuối ca chiều",
              "dự báo cuối ca tối", "dự báo cuối ca 1", "dự báo cuối ca 3 line MO01", "dự báo cuối ca B", "dự báo cuối ca D",
              "dự báo cuối ca I", "dự báo cuối ca III", "dự báo cuối ca thứ 2", "dự báo cuối ca 8h",
              "du bao cuoi ca dem", "DỰ BÁO CUỐI CA ĐÊM", "dự báo đến hết ca đêm nay"):
        check("F3 du bao ca co ten -> khong phai ca hien tai: %r" % s, dau_hieu_ca.chi_ca_hien_tai(s) is False)
    for s in ("dự báo cuối ca hôm nay", "dự báo đến hết ca", "dự báo cuối ca này", "dự báo sản lượng đến cuối ca",
              "DỰ BÁO CUỐI CA HÔM NAY", "du bao cuoi ca hom nay", "forecast to end of shift today"):
        check("F3b du bao ca dang chay giu: %r" % s, dau_hieu_ca.chi_ca_hien_tai(s) is True)
    # F4 khung gio (hai moc gio + tu noi), vat ngay hay trong ngay
    for s in ("từ 22h hôm qua đến 6h sáng nay", "from 22:00 yesterday to 06:00 today", "từ 22 giờ tối qua tới 6 giờ sáng nay",
              "어제 22시부터 오늘 6시까지", "6am to 2pm yesterday", "từ 6h đến 14h hôm qua", "08:00-17:00 hôm qua",
              "tu 22h hom qua den 6h sang nay", "22h hôm qua ~ 6h sáng nay"):
        check("F4 khung gio: %r" % s, dau_hieu_ca.co_khung_gio(s) is True)
    for s in ("sản lượng hôm qua", "dừng 2h tháng 9", "10/10 - 12/10", "line 2 - 3h", "từ 2026-10-01 đến 2026-10-05",
              "từ tháng 1 đến tháng 3", "ca 1 - ca 2", "", None, 5, "dừng máy 3h hôm qua", "Q3 to Q4 2026"):
        check("F4b khong phai khung gio: %r" % (s,), dau_hieu_ca.co_khung_gio(s) is False)
    # ky tu la / hoa / toan kho / surrogate / cau rat dai
    for s in ("từ 22h\xa0hôm qua​ đến 6h sáng nay", "TỪ 22H HÔM QUA ĐẾN 6H SÁNG NAY", "２２h hôm qua đến 6h",
              "22h\thôm qua đến 6h", "tu 22h hom qua den 6h\ud800"):
        check("F4c khung gio ky tu la: %r" % s, dau_hieu_ca.co_khung_gio(s) is True)
    t0 = time.process_time()
    for s in ("22h " * 20000, "22h đến " * 15000, "1" * 100000, "- " * 50000, "22h" + "x" * 100000 + "đến 6h"):
        dau_hieu_ca.co_khung_gio(s)
    check("F4d cau rat dai < 2 s", time.process_time() - t0 < 2.0)
    for s in ("ca nào " * 20000, "ca thứ " * 20000, "ca hôm " * 20000, "cuối ca " * 20000):
        t0 = time.process_time()
        dau_hieu_ca.loai_ca(s)
        dau_hieu_ca.chi_ca_hien_tai(s)
        check("F4e tu vung moi cau rat dai < 2 s (%r)" % s[:8], time.process_time() - t0 < 2.0)
    # F5 cau huong dan: vi du gui lai KHONG ra so ca ngay — chia theo ca (co chieu shift -> tung ca; mat chieu -> hoi
    # lai), khong goi y khung gio (chua doc duoc); cau khung gio cung vay
    for lc in ("vi", "en", "ko"):
        for ten, txt in (("huong_dan", dau_hieu_ca.cau_huong_dan(lc)), ("khung_gio", dau_hieu_ca.cau_khung_gio(lc))):
            vd = re.findall(r"\*([^*]+)\*", txt)
            check("F5 %s %s co 2 vi du (%s)" % (lc, ten, vd), len(vd) == 2)
            check("F5 %s %s khong goi y khung gio (%s)" % (lc, ten, vd), not any(dau_hieu_ca.co_khung_gio(v) for v in vd))
            check("F5 %s %s vi du 1 la chia theo ca (%r)" % (lc, ten, vd[:1]),
                  bool(vd) and lc_(vd[0]) == dau_hieu_ca.CHIA_THEO_CA)
            check("F5 %s %s vi du 2 khong neu ca (%r)" % (lc, ten, vd[1:]), len(vd) > 1 and lc_(vd[1]) is None)
            if len(vd) == 2:
                code, body = ask(vd[0], P("san_luong", ["shift"]), locale=lc)
                check("F5 %s gui lai %r + chieu shift -> khong chan (%s)" % (lc, vd[0], _mo_ta(code, body)),
                      code == 200 and (body.get("intent") or {}).get("source") not in ("ca_chua_tach", "chua_co_cong_cu"))
                code, body = ask(vd[0], P("san_luong", ["line"]), locale=lc)
                check("F5 %s gui lai %r mat chieu shift -> hoi lai (%s)" % (lc, vd[0], _mo_ta(code, body)),
                      bi_chan(code, body))
    # F6 khung gio vat ngay qua /analyze -> chua ho tro (dung ngon ngu), khong MES, khong so bang cu
    for cau, lc, mau in (("sản lượng line MO01 từ 22h hôm qua đến 6h sáng nay", "vi", "khung giờ"),
                         ("output of line MO01 from 22:00 yesterday to 06:00 today", "en", "clock-time window"),
                         ("MO01 어제 22시부터 오늘 6시까지 생산량", "ko", "시간대")):
        code, body = ask(cau, P("san_luong"), locale=lc)
        ok = (code == 200 and not MES and (body.get("abstain") or {}).get("reason") == "chua_co_cong_cu:khung_gio"
              and mau in str(body.get("chat_text") or "") and str(SO_MES) not in json.dumps(body, ensure_ascii=False))
        check("F6 khung gio vat ngay %r -> chua ho tro (%s)" % (cau, _mo_ta(code, body)), ok)
    # khung gio da doc ra moc co gio (khi B70b xong) -> cho qua
    g = appmod._ly_do_chan_ca
    real_find = appmod._time_expressions_find
    try:
        appmod._time_expressions_find = lambda t: {"from": "2026-10-18T22:00:00", "to": "2026-10-19T06:00:00"}
        check("F6b khung gio doc duoc -> cho qua", g("sản lượng từ 22h hôm qua đến 6h sáng nay", P("san_luong"), {}) is None)
    finally:
        appmod._time_expressions_find = real_find
    # F7 cau viet lai: bat ky cau nao neu ca -> chan; kieu la khong nem
    check("F7 cau viet lai them ca dem -> chan",
          g(["còn line LB02 thì sao", "sản lượng ca đêm line LB02"], P("san_luong"), SV, "data") == "ca_chua_tach")
    check("F7b cau viet lai khong ca -> cho qua",
          g(["còn line LB02 thì sao", "sản lượng tháng 9 line LB02"], P("san_luong"), SV, "data") is None)
    for x in (None, 5, ["", None, 3], [], ("ca đêm",)):
        try:
            r = g(x, P("san_luong"), {}, "data")
            check("F7c kieu la %r -> khong nem" % (x,), r in (None, "ca_chua_tach"))
        except Exception as e:  # noqa: BLE001
            check("F7c kieu la %r nem %s" % (x, type(e).__name__), False)
    # F8 nguong gia dinh tren bang cu: neu ca -> chan (khong dem tren bang ca ky), khong neu ca -> dem nhu cu
    BANG_CU[:] = [{"line": "LA01", "oee_pct": 97.0}, {"line": "LB02", "oee_pct": 80.0}]
    try:
        # the LLM verdict for a threshold command (khung.lenh_nguong.che_do=ra_lenh); the shift gate stays code
        for cau in ("đặt target OEE 95%, ca đêm line nào đạt?", "target OEE 95% ca nào đạt", "nếu target OEE 95% thì ca 3 sao"):
            code, body = ask(cau, LENH, saved=dict(SV, last_entity="oee"))
            check("F8 nguong + ca %r -> chan (%s)" % (cau, _mo_ta(code, body)),
                  (body.get("intent") or {}).get("source") == "ca_chua_tach" and not MES
                  and "97" not in str(body.get("chat_text") or ""))
        code, body = ask("nếu target OEE 95% thì line nào đạt", LENH, saved=dict(SV, last_entity="oee"))
        check("F8b nguong khong ca -> dem tren bang cu (%s)" % _mo_ta(code, body),
              (body.get("intent") or {}).get("source") == "nguong_gia_dinh")
        code, body = ask("nếu target OEE 95% thì theo ca line nào đạt", LENH,
                         saved=dict(SV, last_entity="oee", last_group_by=["shift"]))
        check("F8c nguong + theo ca, bang da chia ca -> dem (%s)" % _mo_ta(code, body),
              (body.get("intent") or {}).get("source") == "nguong_gia_dinh")
        _g = appmod._ly_do_chan_ca
        try:
            appmod._ly_do_chan_ca = lambda *a, **k: None
            code, body = ask("đặt target OEE 95%, ca đêm line nào đạt?", LENH, saved=dict(SV, last_entity="oee"))
            check("F8d dot bien bo luat -> nguong dem tren bang cu (%s)" % _mo_ta(code, body),
                  (body.get("intent") or {}).get("source") == "nguong_gia_dinh")
        finally:
            appmod._ly_do_chan_ca = _g
        # a recount verdict (ke_lai) is not a command: nothing stored, never the shift gate's threshold path
        code, body = ask("nếu target OEE 95% thì line nào đạt", dict(LENH, khung=dict(
            LENH["khung"], lenh_nguong={"che_do": "ke_lai", "nguyen_van": "target OEE 95%"})),
            saved=dict(SV, last_entity="oee"))
        check("F8e ke_lai khong phai lenh -> khong qua nhanh nguong (%s)" % _mo_ta(code, body),
              (body.get("intent") or {}).get("source") != "nguong_gia_dinh")
    finally:
        BANG_CU[:] = [{"line": "LA01", "totalActualQty": SO_MES}, {"line": "LB02", "totalActualQty": 5150}]
    # F9 bieu do bang cu "theo ca": bang chua chia ca -> khong ve; bang da chia ca -> ve
    code, body = ask("vẽ biểu đồ theo ca", CHART)
    check("F9 ve theo ca, bang chua chia ca -> khong ve (%s)" % _mo_ta(code, body),
          (body.get("intent") or {}).get("source") != "chart" and str(SO_MES) not in json.dumps(body, ensure_ascii=False))
    code, body = ask("vẽ biểu đồ theo ca", CHART, saved=dict(SV, last_group_by=["shift"]))
    check("F9b ve theo ca, bang da chia ca -> ve (%s)" % _mo_ta(code, body),
          (body.get("intent") or {}).get("source") == "chart")
    code, body = ask("vẽ biểu đồ cột", CHART)
    check("F9c ve khong neu ca -> ve (%s)" % _mo_ta(code, body), (body.get("intent") or {}).get("source") == "chart")
    # retired 1B: F10 (6 checks) asserted that ts.reconcile_with_text keeps/drops the LLM's "shift" dimension from the
    # question words; 1B.5 removed every such override (the LLM's dimensions are authoritative, only the tool's closed
    # set is enforced). The shift-split property itself is checked end to end by B plan_shift / C1 / B7.
    # F11 dot bien: cong chi xet cau goc -> cau viet lai them "ca đêm" lot; bo nhan biet khung gio -> MES chay ca ngay
    # retired 1B: F11 (2 checks) mutated the removed query rewriter (a rewritten question adding "ca dem" slipping past
    # a gate that only reads the original); there is no rewrite step any more, the gate reads the one question.
    real_kg = dau_hieu_ca.co_khung_gio
    real_bd = appmod._bo_doc_co_khung_gio
    try:
        dau_hieu_ca.co_khung_gio = lambda t: False
        appmod._bo_doc_co_khung_gio = lambda t: False   # B66-noi-b v3: duong thu hai (bo doc chung) cung tat
        code, body = ask("sản lượng line MO01 từ 22h hôm qua đến 6h sáng nay", P("san_luong"))
        # sau gop B65-8g: lop hoi ky khac co the bat cau nay (src=period, van khong ra so ca ngay) -> dot bien chi can
        # chung minh cong B70a khong con chan
        check("F11 dot bien bo nhan biet khung gio -> MES chay hoac lop khac hoi ky (%s)" % _mo_ta(code, body), bool(MES) or "src=period" in _mo_ta(code, body))
    finally:
        dau_hieu_ca.co_khung_gio = real_kg
        appmod._bo_doc_co_khung_gio = real_bd


def phan_g():
    """B70a v3: (1) "ca nào / which shift / 어느 교대" la thuoc tinh truy vet -> khong chan; co so sanh -> van chan.
    (2) khung gio mot dau co don vi + hai moc kem ngay; khong mo duong duong tinh gia moi."""
    f = appmod._chan_vi_ca
    TRUY = ("Con hàng khách trả về hôm 20/08/2026 dùng lô vật tư nào, chạy máy nào, ca nào?",
            "Con hàng serial SN123 dùng lô vật tư nào, chạy máy nào, ca nào, ai trực?",
            "lô LOT9 sản xuất ở máy nào, ca nào?", "lo LOT9 san xuat o may nao, ca nao?",
            "which machine and which shift produced lot LOT9?", "lệnh PO12345 chạy ca nào?",
            "serial SN-88 làm ở ca nào", "로트 LOT9 어느 설비 어느 교대에서 생산?", "which lot and which shift for S/N 7781")
    for c in TRUY:
        check("G1 truy vet 'ca nao' khong chan: %r" % c, f(c, P("san_luong", ["line"]), {}) is None)
        check("G1 hoi_ca_truy_vet True: %r" % c, dau_hieu_ca.hoi_ca_truy_vet(c) is True)
    CHAN = ("ca nào cao nhất", "ca nào lỗi nhiều nhất hôm qua", "vì sao OEE tuần trước tụt ở ca nào",
            "which shift had the most defects yesterday", "lô LOT9 ca nào lỗi nhiều nhất", "lô LOT9 ca nào tệ nhất",
            "lot LOT9: which shift was worst", "어느 교대가 가장 많아?", "máy nào ca nào sản lượng giảm",
            # con dau hieu ca khac sau khi bo "ca nào" -> van chan
            "lô LOT9 chạy ca đêm máy nào, ca nào?", "serial SN1 ca nào, theo ca hôm qua")
    for c in CHAN:
        check("G2 van chan: %r" % c, f(c, P("san_luong", ["line"]), {}) == "ca_chua_tach")
    # "which shift" cung lop "ca nào": co chieu shift -> cho qua; khong -> chan (truoc la ca cu the, luon chan)
    check("G3 'which shift' = chia theo ca", dau_hieu_ca.loai_ca("which shift had the most output") == dau_hieu_ca.CHIA_THEO_CA)
    check("G3 'which shift' + chieu shift -> qua", f("which shift had the most output yesterday", P("san_luong", ["shift"]), {}) is None)
    check("G3 '어느 교대' = chia theo ca", dau_hieu_ca.loai_ca("어느 교대가 가장 많아?") == dau_hieu_ca.CHIA_THEO_CA)
    check("G3 'night shift' van cu the", dau_hieu_ca.loai_ca("night shift output") == dau_hieu_ca.CA_CU_THE)
    for x in (None, 5, "", "   ", ["ca nào"]):
        check("G4 dau vao la %r -> False" % (x,), dau_hieu_ca.hoi_ca_truy_vet(x) is False)
    # end-to-end: truy vet khong ra cau ca_chua_tach
    code, body = ask("lô LOT9 sản xuất ở máy nào, ca nào?", P("san_luong"))
    check("G5 truy vet qua /analyze khong ca_chua_tach (%s)" % _mo_ta(code, body),
          code == 200 and (body.get("intent") or {}).get("source") != "ca_chua_tach")
    # dot bien: bo mien truy vet -> cau truy vet bi chan lai (test phai bat duoc)
    real_tv = dau_hieu_ca.hoi_ca_truy_vet
    try:
        dau_hieu_ca.hoi_ca_truy_vet = lambda t: False
        check("G6 dot bien bo mien truy vet -> chan", f(TRUY[2], P("san_luong", ["line"]), {}) == "ca_chua_tach")
    finally:
        dau_hieu_ca.hoi_ca_truy_vet = real_tv

    kg = dau_hieu_ca.co_khung_gio
    MOT_DAU = ("sản lượng 7:30~9 hôm nay", "output 7-9am today", "7-9h sáng nay", "từ 7 đến 9 giờ sáng nay",
               "7h - 9 hôm nay", "từ 7h ngày 15/10/2026 đến 9h ngày 16/10/2026", "from 7am on 15/10 to 9am on 16/10",
               "7:30 ~ 9:15 hôm nay", "Từ 7H Đến 9 Hôm Nay")
    for s in MOT_DAU:
        check("G7 khung gio mot dau / co ngay: %r" % s, kg(s) is True)
    KHONG = ("từ 5g đến 10g trọng lượng", "mất 1h-2h", "kéo dài 1h - 2h", "line 2 - 3h", "ca 1 - 2h", "dừng máy 3h hôm qua - 2 lần",
             "7h - 9 ngày", "từ 15/10 đến 20/10/2026", "15-20", "lúc 14h ngày 15/10 đến 20/10", "sản lượng 7 - 9 hôm nay",
             "sau 14h hôm qua", "trước 8h sáng nay")
    for s in ("7–9h hôm nay", "7—9h", "7−9h", "7‒9h", "7-9H SÁNG NAY", "7-9h\xa0sáng​ nay"):
        check("G7b gach noi / ky tu la: %r" % s, kg(s) is True)
    KHONG += ("0.25-8h", "5.30-8h", "2-5kg hôm qua", "1,5-2h")
    for s in KHONG:
        check("G8 khong phai khung gio: %r" % s, kg(s) is False)
    for s in ("lô LOT9\xa0máy nào, ca​ nào?", "LÔ LOT9 MÁY NÀO CA NÀO", "lo LOT9 may nao ca nao\ud800"):
        check("G4b truy vet ky tu la / hoa / khong dau: %r" % s, dau_hieu_ca.hoi_ca_truy_vet(s) is True)
    for s in ("7h ngày " * 4000, "7 - " * 8000, "7h" + "1/" * 15000 + "đến 9h", "7h - 5g trong luong " * 1500, "9 " * 15000 + "-"):
        t0 = time.process_time()
        kg(s[:30000])
        check("G9 30k ky tu < 0,5 s (%r)" % s[:10], time.process_time() - t0 < 0.5)
    code, body = ask("sản lượng line MO01 từ 7h ngày 15/10/2026 đến 9h ngày 16/10/2026", P("san_luong"))
    check("G10 hai moc kem ngay khong goi MES (%s)" % _mo_ta(code, body), code == 200 and not MES)
    # dot bien: tro lai mau v2 (hai dau deu co don vi, giua khong co chu so) -> mat cac cau tren
    real_re, real_bd = dau_hieu_ca._KHUNG_GIO, appmod._bo_doc_co_khung_gio
    try:
        appmod._bo_doc_co_khung_gio = lambda t: False   # B66-noi-b v3: tat duong thu hai de dot bien chi xet regex
        g = dau_hieu_ca._GIO
        dau_hieu_ca._KHUNG_GIO = re.compile(g + r"[^\n\d]{0,30}?" + dau_hieu_ca._NOI + r"[^\n\d]{0,24}?" + g)
        check("G11 dot bien bo nhan khung mot dau -> mat", not kg("output 7-9am today") and not kg("7:30~9 hôm nay"))
        code, body = ask("sản lượng line MO01 từ 7h ngày 15/10/2026 đến 9h ngày 16/10/2026", P("san_luong"))
        # sau gop B65-8g: lop hoi ky khac co the bat cau nay (src=period, van khong ra so ca ngay) -> dot bien chi can
        # chung minh cong B70a khong con chan
        check("G11 dot bien -> MES chay hoac lop khac hoi ky (%s)" % _mo_ta(code, body), bool(MES) or "src=period" in _mo_ta(code, body))
    finally:
        dau_hieu_ca._KHUNG_GIO = real_re
        appmod._bo_doc_co_khung_gio = real_bd


phan_a()
install()
try:
    for fn in (phan_b, phan_b1_config, phan_c, phan_d, phan_e, phan_f, phan_g):
        fn()
finally:
    restore()


def phan_h():
    """STT 9 gate F (replay 7545 / 7549): a clock window the layer-4 path serves passes the gate."""
    win = {"start": "2026-11-04T06:00+07:00", "end": "bay_gio", "day": "2026-11-04",
           "detail": "trong_ngay:dau_ngay_lam_viec"}
    plan = {"kind": "data", "tool": "san_luong", "args": {"factory": "TMS", "time_window": dict(win)}}
    for q in ("hôm nay từ sáng tới giờ sản lượng là bao nhiêu", "Từ sáng tới giờ sản lượng thế nào ? hôm qua",
              "Sáng giờ TMS sản xuất thế nào ?"):
        check("H1 served window passes: %s" % q, appmod._ly_do_chan_ca(q, plan, {}) is None)
    q = "hôm nay từ sáng tới giờ sản lượng là bao nhiêu"
    check("H2 no plan -> still blocked", appmod._ly_do_chan_ca(q, None, {}) == "chua_co_cong_cu:khung_gio")
    for name, bad in (("other tool", dict(plan, tool="dung_may")),
                      ("no window", {"kind": "data", "tool": "san_luong", "args": {"factory": "TMS"}}),
                      ("window without end", dict(plan, args={"time_window": dict(win, end="")}))):
        check("H3 %s -> still blocked" % name, appmod._ly_do_chan_ca(q, bad, {}) == "chua_co_cong_cu:khung_gio")
    check("H4 layer-4 tools are one list", appmod._WINDOW_TOOLS == ("san_luong",))
    _real = appmod._plan_window_served
    appmod._plan_window_served = lambda tool_plan: False
    try:
        check("H5 mutation: no served-window pass -> H1 goes red",
              appmod._ly_do_chan_ca(q, plan, {}) == "chua_co_cong_cu:khung_gio")
    finally:
        appmod._plan_window_served = _real


phan_h()
print("DAT — 0 loi / %d ca" % total if not fails else "HONG — %d loi / %d ca" % (fails, total))
sys.exit(1 if fails else 0)
