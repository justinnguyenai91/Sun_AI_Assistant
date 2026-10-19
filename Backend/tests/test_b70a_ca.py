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
import ast
import io
import json
import os
import re
import sys
import time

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
    t0 = time.monotonic()
    for s in ("ca " * 30000, "theo " * 20000 + "x", "a" * 100000, "shift " * 20000, "주간" * 30000, "1조" * 30000,
              "ca\u00a0" * 30000, "\u200b" * 100000):
        dau_hieu_ca.loai_ca(s)
    check("A5 cau rat dai < 2 s", time.monotonic() - t0 < 2.0)
    check("A6 cau dai co ca o cuoi", dau_hieu_ca.loai_ca("line A " * 2000 + "ca đêm") is not None)
    # cau huong dan: dung ngon ngu, khong co so lieu (chi so gio vi du)
    for lc, mau in (("vi", "chưa tách được số theo ca"), ("en", "cannot split figures by shift"),
                    ("ko", "교대"), ("vi-VN", "khung giờ"), (None, "Sun chưa"), ("xx", "Sun chưa")):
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


async def fake_intent(query):
    return {"intent": "statistic", "source": "b70a"}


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
    r = client.post("/analyze", json={"input": text, "context": ctx}, headers={"Authorization": "Bearer " + API_KEY})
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


def phan_b():
    for ma, cau, fac, plan in MUSE_Q3:
        for ten, p in (("plan", plan), ("plan_shift", dict(plan, args={"group_by": ["shift"]})), ("none", None),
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
        for ten, p in (("khong_shift", P("san_luong", ["line"])), ("none", None), ("ton_kho", P("ton_kho"))):
            code, body = ask(cau, p)
            check("B7 chia ca %r [%s] chan (%s)" % (cau, ten, _mo_ta(code, body)), bi_chan(code, body))
    # bieu do ca cu the -> khong ve bang cu (so ca ngay)
    code, body = ask("vẽ biểu đồ ca đêm", None)
    check("B8 ve bieu do ca dem khong lay bang cu (%s)" % _mo_ta(code, body),
          str(SO_MES) not in json.dumps(body, ensure_ascii=False) and (body.get("intent") or {}).get("source") != "chart")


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


phan_a()
install()
try:
    for fn in (phan_b, phan_c, phan_d, phan_e):
        fn()
finally:
    restore()
print("DAT — 0 loi / %d ca" % total if not fails else "HONG — %d loi / %d ca" % (fails, total))
sys.exit(1 if fails else 0)
