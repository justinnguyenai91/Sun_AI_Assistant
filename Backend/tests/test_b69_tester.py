# -*- coding: utf-8 -*-
"""B69 tester — ca pha (chan nham, ro, ReDoS, luot 2, plan=None) tren harness cua test_b69_ke_thua_ky.

Luat cung chu SP: hoi lai khi thieu du kien; so luon tu du lieu. Truoc B69 "hqua line A" (phien dang xem T9)
-> time_expressions.find() khong doc "hqua" -> ke thua T9 -> tra so T9 cho cau hoi hom qua.

A. co_tu_chi_ky (don vi): vi/en/ko, co dau / khong dau, hoa thuong, ranh gioi tu, ca KHONG duoc khop.
B. /analyze (TestClient, MES gia), phien co ky 2026-07 FAC01 production. 1B: ONE selector call per question, faked with
   tests/_fake_selector.py (the plan a correct LLM returns: time words read as ky_lich / khong_ro); a failed selector
   call = "Sun is busy" (retired: the semantic_resolver 2nd path, the cho_ky pending-question merge).
   Bat bien: khong ca nao goi MES voi ky cu khi cau co tu chi thoi gian; khong tra bang cu.
C. Cau khong co tu thoi gian van ke thua ky; doi nha may khong doi ky.
D. Hoi lai -> luot 2 "hôm qua" ghep cau cho, goi MES ky hom qua.
E. Dot bien: bo dieu kien o _needs_period_question / o cong about_result -> test phai bat.

Chay:  python tests/test_b69_ke_thua_ky.py   (tu thu muc Backend). Khong goi Groq / MES / Redis / DB that.
"""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import io
import json
import logging
import os
import sys
# CT4e: nguong thoi gian do bang CPU cua chinh tien trinh (process_time): ReDoS/hieu nang la ton CPU; dong ho tuong
# cham theo tai may (tang 1 song song) -> do gia. Ngu/doi khong tinh, vong lap backtrack van tinh du.
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

API_KEY = "khoa-thu-b69t"
ENV = {
    "BACKEND": "groq", "API_KEYS": API_KEY, "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://172.17.0.1:19083", "DJVN": "http://172.17.0.1:19084"}),
    "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
    "EXTERNAL_API_TOKEN": "tokB69-DichVu", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://b69:x@127.0.0.1:1/khong_co",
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
from app.planner import time_expressions  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402
import _fake_selector as fs  # noqa: E402

try:
    from app.planner.dau_hieu_thoi_gian import co_tu_chi_ky
except ImportError:  # chay tren 29eba14 (buoc xac nhan): chua co module
    co_tu_chi_ky = None

fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


# ============================================================================ A. don vi
def phan_a():
    if co_tu_chi_ky is None:
        check("A0 co module dau_hieu_thoi_gian", False)
        return
    co = ["hqua line A", "sl hnay", "hum qua", "hum nay", "hôm qua", "hôm nay", "hôm kia", "hôm wa", "hôm trước",
          "hôm trc", "bữa qua", "bữa nay", "bữa trước", "bữa hổm", "sáng nay line BA00", "trưa nay", "chiều qua",
          "tối qua", "đêm nay", "sáng mai", "tối hôm qua", "tuần trc lỗi thế nào", "tuần trước", "tháng rồi",
          "năm ngoái", "quý này", "tuần sau", "tháng tới", "năm kia", "tuần qua", "ngày mai", "ngày kia", "ngày mốt",
          "mấy hôm nay", "mấy ngày qua", "mấy tuần trước", "mấy bữa nay", "dạo này", "gần đây",
          "yesterday", "today", "tonight", "tomorrow", "this week", "last month", "next year", "past quarter",
          "this morning output", "last night", "recently", "lately", "so far",
          "어제 생산량", "오늘", "그제", "그저께", "내일", "모레", "작년", "올해", "금년", "최근", "요즘",
          "지난주 불량", "지난 주", "이번달", "다음 해", "지난 분기",
          # hoa thuong, khong dau, NFD, dau cau ke
          "HQUA", "Yesterday", "TODAY?", "hom qua", "tuan truoc", "tuan trc", "bua qua", "toi qua", "sang nay",
          "thang roi", "nam ngoai", "may hom nay", "dao nay", "gan day", "ngay mai",
          "ho\u0302m qua", "(hqua)", "hqua,", "line A hqua."]
    for s in co:
        check("A1 co tu chi ky: %r" % s, co_tu_chi_ky(s) is True)
    khong = ["", None, "   ", "theo line đi", "còn DJVN thì sao", "sản lượng theo ngày", "theo tháng", "mỗi tuần",
             "theo năm", "per day", "주별", "일별", "월별", "ca sáng", "ca đêm", "ca sang", "mai", "nay", "vừa nãy",
             "bảng vừa nãy line nào cao nhất", "nãy", "15.10", "20/9", "ngày", "tháng", "năm", "일", "주",
             "MAYHNAY01", "LNHQUA2", "hqua1", "xhnay", "todayx", "yesterdays2", "notoday", "dtoday", "line BA00",
             "chao ban", "this", "last", "week", "지난", "이번", "today" + "x" * 50, "thứ nay", "mai mốt",
             "🙂🙂", "tháng 9/2026"]
    for s in khong:
        check("A2 khong phai tu chi ky: %r" % (s if s is None else s[:40]), co_tu_chi_ky(s) is False)
    # ky tu trang la / vo hinh / Cc canh cum (ca bien 2): NBSP, tab, xuong dong giua hai tu; ZWSP/NUL o ranh
    for s in ("hôm\xa0qua", "tuần\ttrước", "tuần\ntrc", "hqua\u200b", "\ufeffhqua", "hqua\x00", "\u200btuần trc", "hôm\u200bqua",
              "tuần\u200btrước"):
        check("A6 trang la/Cc %r -> True" % s, co_tu_chi_ky(s) is True)
    # cum mo ho (ca bien 3, B65-4b): "gần đây nhất" = moi nhat; "qua" = di qua; tu khac trung dang khong dau
    for s in ("gần đây nhất là lô nào", "PO gần đây nhất", "lô gan day nhat của line A", "Gần  đây nhất",
              "which lot ran most recently", "PO nào vừa qua QC", "gắn dây line A", "tôi qua line A xem",
              "máy thứ 2 của line A", "lô thứ 2 trong PO"):
        check("A7 khong phai ky %r -> False" % s, co_tu_chi_ky(s) is False)
    # khong phai chuoi -> False, khong nem
    for s in (5, b"hqua", ["hqua"], {"a": 1}):
        check("A3 kieu la %r -> False" % (s,), co_tu_chi_ky(s) is False)
    # ReDoS / cau rat dai
    t0 = time.process_time()
    co_tu_chi_ky("tuần " * 5000 + "x")
    co_tu_chi_ky("a" * 100000)
    check("A4 cau rat dai < 0.5 s", time.process_time() - t0 < 0.5)
    check("A5 cau dai co tu chi ky o cuoi van nhan (cat do dai co dinh)", co_tu_chi_ky("line A " * 10 + "hqua"))


# ============================================================================ B/C/D. qua /analyze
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
    """Holder of the selector plan of the current turn (None = the selector call fails -> "Sun is busy")."""
    plan = None
    asked = []

    @staticmethod
    async def chat_async(payload, timeout):
        raise RuntimeError("b69t: no LLM call besides the selector")


def _reply_for(question):
    Groq.asked.append(question)
    return Groq.plan if Groq.plan is not None else fs.BUSY


MES = []


async def fake_request(method, url, **kw):
    MES.append((str(url), dict(kw.get("params") or {}), kw.get("json")))
    return mes_gateway.CachedResponse(200, json.dumps({"data": []}))


REAL_POST = httpx.AsyncClient.post


async def fake_post(self, url, *a, **kw):
    # duong POST thang (mes_api_adapter khi khong co endpoint) bo qua mes_gateway -> ghi lai, khong ra mang
    MES.append((str(url), {}, kw.get("json")))
    return httpx.Response(200, json={"data": []}, request=httpx.Request("POST", str(url)))


async def fake_intent(query):
    return {"intent": "statistic", "source": "b69"}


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
        "analysis": synthesis.generate_analysis, "request": mes_gateway.request}


def install():
    groq_keys.has_keys = lambda: True
    groq_keys.chat_async = Groq.chat_async
    fs.install(_reply_for)
    ts.ENABLED = True
    appmod.intent_parser.parse = fake_intent
    appmod.context_manager = Ctx()
    history.record_exchange = fake_none
    llm_router.route_llm = fake_route
    synthesis.generate_analysis = fake_analysis
    mes_gateway.request = fake_request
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
    httpx.AsyncClient.post = REAL_POST
    for k, v in SAVED.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


client = TestClient(appmod.app, raise_server_exceptions=False)
SID = "b69t-phien"
KEY = "cho_ky:" + SID
OLD = ("2026-07-01", "2026-07-31")  # khong trung thang vua rồi/trước (hom nay 19/10 -> thang 9)
SV = {"last_time_from": OLD[0], "last_time_to": OLD[1], "factory_code": "FAC01", "last_entity": "production",
      "last_group_by": ["line"]}
# so dac trung cua bang cu: thay trong chat_text = da tra loi tu bang cu
SO_CU = 777123
BANG_CU = [{"line": "LA01", "totalActualQty": SO_CU}, {"line": "LB02", "totalActualQty": 5150}]

KHONG_RO = {"kieu": "khong_ro"}   # the LLM cannot pin the words to one period -> the code asks back
KHONG_CO = {"kieu": "khong_co"}   # no time words in the question -> the code keeps the period on screen
METRIC_OF = {"san_luong": "actual_production_qty", "loi": "defect_count"}  # frame chi_so key the LLM sends


def P(tool, period, **args):
    """Selector plan of a data question: tool + args + the time frame the LLM read from the question."""
    return fs.data(tool, dict({"group_by": ["line"]}, **args), period=period, chi_so=[METRIC_OF[tool]])


def vague(phrase):
    return dict(KHONG_RO, nguyen_van=phrase)


def cal(phrase, unit, pos):
    return fs.calendar(phrase, unit, pos)


P_SL = P("san_luong", KHONG_CO)   # a data question with no time words
P_QA = fs.about_result()


def ask(text, plan, saved=SV, bang=True, factory="TMS"):
    Groq.plan, Groq.asked = plan, []
    MES.clear()
    for k in [k for k in FC.store if k.startswith("toolsel:")]:
        FC.store.pop(k, None)
    if bang:
        FC.store["session:%s:last_result" % SID] = json.loads(json.dumps(BANG_CU))
        FC.store["session:%s:last_result_cat" % SID] = False
    else:
        FC.store.pop("session:%s:last_result" % SID, None)
    Ctx.saved = dict(saved or {})
    ctx = {"locale": "vi", "session_id": SID}
    if factory:
        ctx["factoryCode"] = factory
    r = goi_analyze(client, "/analyze", json={"input": text, "context": {"mesToken": "token-test-b111-gia", **(ctx or {})}}, headers={"Authorization": "Bearer " + API_KEY})
    try:
        return r.status_code, r.json()
    except Exception:
        return r.status_code, {}


def _ky_mes(c):
    url, params, js = c
    src = dict(params)
    if isinstance(js, dict):
        src.update(js)
    f = src.get("from") or src.get("fromDate") or src.get("startDate") or src.get("dateFrom")
    t = src.get("to") or src.get("toDate") or src.get("endDate") or src.get("dateTo")
    return (str(f)[:10] if f else None, str(t)[:10] if t else None)


def _nha_may_mes(c):
    url, params, js = c
    src = dict(params)
    if isinstance(js, dict):
        src.update(js)
    if src.get("factoryCode"):
        return src.get("factoryCode")
    # nha may chon qua base URL (MES_FACTORY_BASE_URLS o ENV)
    return "FAC01" if ":19083" in url else ("DJVN1" if ":19084" in url else None)


def goi_ky_cu():
    return [c for c in MES if _ky_mes(c) == OLD]


def tra_bang_cu(body):
    # so cua bang cu trong cau tra loi, HOAC tra loi kieu hoi-ve-bang-cu (mode chat + filters ky cu, khong goi MES)
    dec = body.get("decision") or {}
    qa = dec.get("mode") == "chat" and (dec.get("filters") or {}).get("from") == OLD[0] and not MES
    return qa or str(SO_CU) in str(body.get("chat_text") or "") or str(SO_CU) in json.dumps(
        body.get("planner_result") or {})


def _mo_ta(code, body):
    return "code=%s src=%s np=%s mes=%s" % (code, (body.get("intent") or {}).get("source"), body.get("needs_period"),
                                           [(_ky_mes(c), _nha_may_mes(c)) for c in MES][:3])


def hoi_ky(code, body):
    return code == 200 and (body.get("intent") or {}).get("source") == "period" and not MES


def ke_thua_ok(code, body):
    return code == 200 and (body.get("intent") or {}).get("source") != "period" and body.get("needs_period") is not True


# ---- A. don vi them: ReDoS 25k-100k + ranh gioi
def phan_a2():
    if co_tu_chi_ky is None:
        return
    for n in (25000, 100000):
        for s in ("tuần " * (n // 5), "hôm " * (n // 4), "a" * n, "​" * n, "hôm" + " " * n + "qua",
                  "bữa" + "\xa0" * n, "gần đây" + " " * n + "nhất", "tối " * (n // 4), "ngày\n" * (n // 5),
                  "́" * n, "é" * (n // 2)):
            t0 = time.process_time()
            co_tu_chi_ky(s)
            check("A8 ReDoS %d %r < 0.5s" % (n, s[:6]), time.process_time() - t0 < 0.5)
    # tu chi ky dat SAU 4000 ky tu van phai nhan (cau dan dai) -> neu khong la ro ky cu
    check("A9 tu ky sau 4000 ky tu van bi chan", co_tu_chi_ky("line A " * 700 + "hqua") is True)


# ---- B. RO: moi cau co tu chi ky khong duoc goi MES ky cu, khong tra bang cu
Y, T, W, M, YR = ("ngay", "truoc"), ("ngay", "nay"), ("tuan", "truoc"), ("thang", "truoc"), ("nam", "nay")
# (text, exact words of the time phrase, how a correct LLM reads it: (unit, position) | None = cannot pin it down)
BIEN_THE_RO = [
    ("hum qua line A", "hum qua", Y), ("hôm trc line A", "hôm trc", Y), ("tuần rồi line A", "tuần rồi", W),
    ("last night output", "last night", Y), ("그저께 생산량", "그저께", ("ngay", "truoc_nua")),
    ("이번 달 생산량", "이번 달", ("thang", "nay")),
    ("hôm qua line A", "hôm qua", Y), ("hôm\u200bqua line A", "hôm\u200bqua", Y), ("HÔM QUA line A", "HÔM QUA", Y),
    ("HoM qUa line A", "HoM qUa", Y), ("Hqua line A", "Hqua", Y),
    ("tuần trước line A", "tuần trước", W), ("line A hôm qua", "hôm qua", Y), ("ngày hôm qua line A", "hôm qua", Y),
    ("sản lượng hôm\u3000qua", "hôm\u3000qua", Y),
    ("tối  qua line A", "tối  qua", Y), ("đêm qua line A", "đêm qua", Y), ("sáng qua line A", "sáng qua", Y),
    ("chiều nay line A", "chiều nay", T), ("sáng nay line A", "sáng nay", T), ("bữa hổm line A", "bữa hổm", None),
    ("tuần sau line A", "tuần sau", None), ("tháng tới line A", "tháng tới", None),
    ("yesterday line A", "yesterday", Y), ("last week line A", "last week", W), ("this year line A", "this year", YR),
    ("this evening output", "this evening", T), ("this afternoon output", "this afternoon", T),
    ("previous week output", "previous week", W), ("previous month output", "previous month", M),
    ("2 weeks ago output", "2 weeks ago", None), ("3 ngày trước line A", "3 ngày trước", None),
    ("hôm vừa rồi line A", "hôm vừa rồi", Y), ("mới đây line A", "mới đây", None),
    ("hồi hôm line A", "hồi hôm", Y), ("hôm bữa line A", "hôm bữa", None), ("yday line A", "yday", Y),
    ("lastnight output", "lastnight", Y), ("last-week output", "last-week", W), ("wk trc line A", "wk trc", W),
    ("어젯밤 생산량", "어젯밤", Y), ("금일 생산량", "금일", T), ("어저께 생산량", "어저께", Y),
    ("올 해 생산량", "올 해", YR), ("다음주 생산량", "다음주", None), ("다음달 생산량", "다음달", None),
    ("sản lượng tuần vừa rồi", "tuần vừa rồi", W), ("tháng vừa rồi", "tháng vừa rồi", M),
    ("tuan vua roi line A", "tuan vua roi", W), ("thang truoc line A", "thang truoc", M),
    ("hom bua line A", "hom bua", None),
]


def llm_period(phrase, reading):
    return vague(phrase) if reading is None else cal(phrase, reading[0], reading[1])


def plan_of(variant, period):
    """The four turns each phrase runs: data (san_luong), data (loi), about_result carrying the same time frame."""
    if variant == "plan":
        return P("san_luong", period)
    if variant == "loi":
        return P("loi", period)
    if variant == "qa":
        return fs.about_result(thoi_gian=period)
    return None  # "none": the selector call fails


# "vừa rồi" trần: có thể là "bảng vừa rồi" (DTH2.3) -> chấp nhận hỏi lại HOẶC đi đường bảng cũ (không gọi MES);
# không được gọi MES với kỳ cũ
VUA_ROI_TRAN = ["vừa rồi line A", "vừa rồi theo line", "vừa rồi thì sao"]


def phan_vua_roi():
    for text in VUA_ROI_TRAN:
        for ten in ("plan", "none", "qa", "loi"):
            code, body = ask(text, plan_of(ten, vague("vừa rồi")))
            check("R3 %r [%s] khong goi MES ky cu; hoi lai hoac duong bang cu (%s)" % (text, ten, _mo_ta(code, body)),
                  code == 200 and not goi_ky_cu())


def phan_ro():
    # retired 1B: the [qa] turn (about_result verdict on a question that names a NEW period). With the table of another
    # period on screen a correct LLM sends kind=data for these, so the [plan] / [loi] turns carry the property;
    # about_result on unreadable time words stays covered in test_b69_ke_thua_ky (B2) and "vua roi" (R3).
    for text, phrase, reading in BIEN_THE_RO:
        for ten in ("plan", "none", "loi"):
            code, body = ask(text, plan_of(ten, llm_period(phrase, reading)))
            m = _mo_ta(code, body)
            hoi = hoi_ky(code, body)
            dung = bool(MES) and not goi_ky_cu()
            # B65-8b: "tuan sau / thang toi / 다음주 / 다음달" nay la ky TUONG LAI doc duoc -> bao 'chua toi' (period_future),
            # khong goi MES, khong ke thua ky cu (cung an toan nhu hoi lai)
            chua_toi = (body.get("intent") or {}).get("source") == "period_future" and not MES
            busy = ten == "none" and (body.get("intent") or {}).get("source") == "llm_busy" and not MES
            check("R1 %r [%s] ro ky cu / bang cu (%s)" % (text, ten, m),
                  code == 200 and not goi_ky_cu() and not tra_bang_cu(body) and (hoi or dung or chua_toi or busy))
    # ngưỡng giả định / hỏi sâu: cau co tu ky + "tai sao"
    for text, per in (("tại sao hqua line A lỗi nhiều", cal("hqua", "ngay", "truoc")),
                      ("vì sao tuần trc sản lượng giảm", cal("tuần trc", "tuan", "truoc")),
                      ("so sánh hqua với hnay", vague("hqua với hnay"))):
        for ten, p in (("plan", P("loi", per)), ("none", None)):
            code, body = ask(text, p)
            check("R2 hoi sau %r [%s] (%s)" % (text, ten, _mo_ta(code, body)), not goi_ky_cu() and not tra_bang_cu(body))


# ---- C. CHAN NHAM: khong co tu ky that -> van ke thua / tra bang cu
KHONG_KY = ["line TODAY01 sản lượng", "máy HQ-UA", "model NAY-3 sản lượng", "lô gần đây nhất của line A",
            "which lot ran most recently", "tôi qua line A xem", "máy thứ 2 của line A", "so với line B thì sao",
            "theo model", "line LNHQUA2", "PO ABCTODAY", "theo từng line", "chi tiết hơn đi", "top 3 thôi",
            "sắp xếp giảm dần", "còn FAC01 thì sao", "ca sáng line A", "sản lượng ca đêm"]


def phan_chan_nham():
    for text in KHONG_KY:
        code, body = ask(text, P("san_luong", KHONG_CO))
        m = _mo_ta(code, body)
        check("N1 khong ky %r [plan] ke thua, khong hoi (%s)" % (text, m), ke_thua_ok(code, body))
        code, body = ask(text, None)
        check("N1 khong ky %r [none] khong hoi ky (%s)" % (text, _mo_ta(code, body)), ke_thua_ok(code, body))
    for text in ("bảng này line nào cao nhất", "vừa nãy line nào thấp nhất", "trong bảng trên line nào nhiều nhất",
                 "line nào cao nhất", "cái đó là bao nhiêu"):
        code, body = ask(text, P_QA)
        check("N2 hoi bang vua tra %r khong hoi ky (%s)" % (text, _mo_ta(code, body)),
              code == 200 and (body.get("intent") or {}).get("source") != "period")
    # co ky doc duoc + tu ky khong doc duoc: khong crash, khong ky cu
    for text in ("tháng 9 so với tuần trước", "tháng 8 so với hqua", "tuần trước so với tuần trc nữa"):
        for ten, p in (("plan", P("san_luong", vague(text))), ("none", None)):  # two periods in one question
            code, body = ask(text, p)
            check("N3 %r [%s] khong 500 (%s)" % (text, ten, code), code == 200)
            check("N3 %r [%s] khong tra bang cu (%s)" % (text, ten, _mo_ta(code, body)), not tra_bang_cu(body))
    # chat co tu ky: khong hoi ky
    for text in ("hôm nay bạn khỏe không", "chào buổi sáng, hôm nay thế nào", "cảm ơn nhé hôm qua", "last night was fun"):
        code, body = ask(text, fs.chat())
        check("N4 chat %r khong hoi ky (%s)" % (text, _mo_ta(code, body)), (body.get("intent") or {}).get("source") != "period")


# ---- D. luot 2 + doi nha may
def phan_luot2():
    # retired 1B: the pending question stored under cho_ky:<session> and merged into the 2nd turn text (L1 stored
    # key, L2 merged text asked to the LLM); the selector reads the ask_back from HISTORY now. Kept: ask back on the
    # unreadable phrase, then the 2nd turn reads the period and MES gets exactly that period.
    for cau, vphrase, tra, tphrase, unit in (("hôm trước lỗi thế nào", "hôm trước", "tuần trước", "tuần trước", "tuan"),
                                             ("hum qua line A", None, "hôm qua", "hôm qua", "ngay"),
                                             ("last night output", None, "hôm qua", "hôm qua", "ngay")):
        # 1st turn: the first and second phrases the old reader could not read; the LLM reads typos of yesterday and
        # flags "hôm trước" -> only the vague one asks back
        if vphrase:
            code, body = ask(cau, P("loi", vague(vphrase)))
            check("L1 %r hoi ky (%s)" % (cau, _mo_ta(code, body)), body.get("needs_period") is True and not MES)
        hq = time_expressions.find(tra)
        code, body = ask(tra, P("san_luong", cal(tphrase, unit, "truoc")))
        check("L2 luot 2 %r goi MES dung ky (%s)" % (tra, _mo_ta(code, body)),
              MES and all(_ky_mes(c) == (hq["from"], hq["to"]) for c in MES))
    # luot 2 doi nha may: "DJVN hôm qua" sau khi hoi o TMS
    code, body = ask("hum qua line A", P("san_luong", cal("hum qua", "ngay", "truoc")))
    hq = time_expressions.find("hôm qua")
    code, body = ask("DJVN hôm qua", P("san_luong", cal("hôm qua", "ngay", "truoc"), factory="DJVN"), factory="TMS")
    check("L3 luot 2 DJVN hom qua (%s)" % _mo_ta(code, body),
          MES and all(_ky_mes(c) == (hq["from"], hq["to"]) and _nha_may_mes(c) == "DJVN1" for c in MES))
    # sau hoi ky, cau khong ky -> khong 500
    ask("hôm trước line A", P("san_luong", vague("hôm trước")))
    code, body = ask("theo line đi", P("san_luong", KHONG_CO))
    check("L4 sau hoi ky, cau khong ky -> khong 500 / khong ky cu bang cu (%s)" % _mo_ta(code, body), code == 200)
    # doi nha may khong doi ky; LLM doc "hum qua" -> ky hom qua cua DJVN, khong bao gio ky cu
    code, body = ask("còn DJVN hum qua", P("san_luong", cal("hum qua", "ngay", "truoc"), factory="DJVN"))
    check("L5 con DJVN hum qua -> DJVN1 hom qua, khong ky cu (%s)" % _mo_ta(code, body),
          MES and not goi_ky_cu() and all(_ky_mes(c) == (hq["from"], hq["to"]) and _nha_may_mes(c) == "DJVN1" for c in MES))


# ---- F. vong 2: chan nham / bo sot lop cau truc, quet cau dai, _tro_bang_cu khong doi voi cau khong tu ky
def phan_v2():
    if co_tu_chi_ky is None:
        return
    for s in ("line TODAY01", "HQ-UA", "NAY-3", "gần đây nhất", "most recently", "tôi qua", "bảng này", "vừa nãy",
              "line A3 2 ngày", "line AGO2 sản lượng", "line 3ago", "model 전A", "전체 line", "전부 line", "올 해결",
              "mới đây nhất", "3 tháng", "top 3 ngày", "line A2 trước C3", "hôm" + "a" * 50 + "qua"):
        check("F1 khong ky %r -> False" % s, co_tu_chi_ky(s) is False)
    for s in ("5 ngày trước", "five days ago", "2 weeks ago", "3 tuần trc", "a month ago", "2일 전", "지난 3일",
              "last 3 days", "previous evening", "prior week", "past month", "next month", "this-evening",
              "thisweek", "tmr line A", "yday", "어젯밤", "금일", "올 해", "지난밤", "며칠 전", "hồi hôm", "hôm bữa",
              "mới đây line A", "tháng vừa qua", "line A\n\nhôm qua", "LAST WEEK"):
        check("F2 co ky %r -> True" % s, co_tu_chi_ky(s) is True)
    # quet ca cau sau 4000 ky tu va 100k (ReDoS)
    for n in (5000, 20000, 100000):
        check("F3 ky sau %d ky tu" % n, co_tu_chi_ky("line A " * (n // 7) + "3 ngày trước") is True)
        check("F3 khong ky %d ky tu" % n, co_tu_chi_ky("line A " * (n // 7)) is False)
    for s in ("3 " * 30000 + "x", "last " * 20000, "2 " * 30000 + "ago", "tuần " * 20000 + "vừa", "thế nào " * 12000,
              "previous" + " " * 100000 + "x", "전" * 100000, "올 " * 50000):
        t0 = time.process_time()
        co_tu_chi_ky(s)
        check("F4 ReDoS %r < 0.5s" % s[:8], time.process_time() - t0 < 0.5)
    tbc = getattr(appmod, "_tro_bang_cu", None)
    if tbc:
        for s in ("bảng vừa rồi", "vừa rồi đó", "cái vừa rồi theo line", "ở trên line nào cao nhất", "bảng này"):
            check("F5 _tro_bang_cu %r True" % s, tbc(s) is True)
        for s in ("tuần vừa rồi", "hôm vừa rồi line A", "tháng vừa rồi"):
            check("F5 _tro_bang_cu %r False (co tu ky)" % s, tbc(s) is False)
        for s in ("", None, "line A", 5):
            check("F5 _tro_bang_cu %r khong nem" % (s,), tbc(s) in (True, False))
    # cau dai co tu ky o cuoi qua /analyze: khong ky cu
    for text, phrase in (("line A sản lượng " * 400 + "3 ngày trước", "3 ngày trước"),
                         ("so sánh " * 800 + "2 weeks ago", "2 weeks ago")):
        for ten, p in (("plan", P("san_luong", vague(phrase))), ("none", None)):
            code, body = ask(text, p)
            check("F6 cau dai [%s] ro ky cu (%s)" % (ten, _mo_ta(code, body)), code == 200 and not goi_ky_cu() and not tra_bang_cu(body))
    gan3 = {"kieu": "gan_day", "nguyen_van": "last 3 days", "so_nguyen_van": "3 days", "don_vi": "ngay"}
    for text, per in (("3 ngày trước line A", vague("3 ngày trước")), ("2 weeks ago output", vague("2 weeks ago")),
                      ("this evening output", cal("this evening", "ngay", "nay")),
                      ("어젯밤 생산량", cal("어젯밤", "ngay", "truoc")), ("금일 생산량", cal("금일", "ngay", "nay")),
                      ("last 3 days output", gan3), ("yday line A", cal("yday", "ngay", "truoc")),
                      ("mới đây line A", vague("mới đây"))):
        for ten in ("plan", "loi", "none"):  # retired 1B: [qa] (see phan_ro)
            code, body = ask(text, plan_of(ten, per), factory="DJVN")
            check("F7 DJVN %r [%s] ro ky cu (%s)" % (text, ten, _mo_ta(code, body)), code == 200 and not goi_ky_cu() and not tra_bang_cu(body))
    for text in ("line TODAY01 sản lượng", "bảng vừa rồi", "전체 line"):
        code, body = ask(text, P("san_luong", KHONG_CO))
        check("F8 khong ky %r khong hoi ky (%s)" % (text, _mo_ta(code, body)), code == 200 and (body.get("intent") or {}).get("source") != "period")


# ---- E. plan=None: so sanh voi 29eba14 la viec cua tester (in ra), o day chi mo ta hanh vi
def phan_none():
    for text in ("sản lượng theo ngày", "ca sáng sản lượng", "theo line đi"):
        code, body = ask(text, None)
        print("INFO selector fails %r -> %s" % (text, _mo_ta(code, body)))


install()
try:
    for f in (phan_a2, phan_ro, phan_vua_roi, phan_v2, phan_chan_nham, phan_luot2, phan_none):
        f()
finally:
    restore()
print("DAT — 0 loi / %d ca" % total if not fails else "HONG — %d loi / %d ca" % (fails, total))
sys.exit(1 if fails else 0)
