# -*- coding: utf-8 -*-
"""B69 — cau noi co tu chi thoi gian ma bo doc khong ra moc -> KHONG duoc im lang lay ky cu cua phien.

Luat cung chu SP: hoi lai khi thieu du kien; so luon tu du lieu. Truoc B69 "hqua line A" (phien dang xem T9)
-> time_expressions.find() khong doc "hqua" -> ke thua T9 -> tra so T9 cho cau hoi hom qua.

A. co_tu_chi_ky (don vi): vi/en/ko, co dau / khong dau, hoa thuong, ranh gioi tu, ca KHONG duoc khop.
B. /analyze (TestClient, MES gia), phien co ky 2026-09-01..30 FAC01 production. 1B: ONE selector call per question
   (tests/_fake_selector.py): the plan a correct LLM returns (time words read as ky_lich, or khong_ro when they
   cannot be pinned down); a failed selector call = "Sun is busy" (retired: the semantic_resolver 2nd path).
   Bat bien: khong ca nao goi MES voi ky cu khi cau co tu chi thoi gian; khong tra bang cu.
C. Cau khong co tu thoi gian van ke thua ky; doi nha may khong doi ky.
D. Hoi lai -> luot 2 "hôm qua" (selector doc ask_back) goi MES ky hom qua. (retired 1B: ghep cau cho qua cho_ky)
E. Dot bien: bo cong hoi ky (_needs_period_question) / cong bang cu -> test phai bat.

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

API_KEY = "khoa-thu-b69"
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
from app.adapters.dem_serial_service import FACTORY_CONFIG_PATH  # noqa: E402
from app.ai import groq_keys, llm_router, synthesis  # noqa: E402
from app.cache import redis_cache  # noqa: E402
from app.planner import time_expressions  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402
import _fake_selector as fs  # noqa: E402
from datetime import datetime  # noqa: E402
from app.dw import gio_vn  # noqa: E402

# E138-GHIM-GIO: pin the product clock to 10:00 VN on 2026-10-21 (a weekday
# day shift, after the 06:00 shift start) so period resolution does not
# depend on the real hour the suite runs at. Same pattern as the Clock in
# test_32r_acceptance: only a None argument is pinned, an explicit argument
# still goes through the real conversion.
_PINNED_NOW = datetime(2026, 10, 21, 10, 0, tzinfo=gio_vn.VN)
_real_bay_gio = gio_vn.bay_gio
_real_hom_nay = gio_vn.hom_nay
gio_vn.bay_gio = lambda now=None: _PINNED_NOW if now is None else _real_bay_gio(now)
gio_vn.hom_nay = lambda now=None: _PINNED_NOW.date() if now is None else _real_hom_nay(now)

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


def _is_config_call(call):
    """True when a recorded MES call is the day-start Factory Configuration read (E904)."""
    url = call[0] if isinstance(call, (list, tuple)) and len(call) > 0 else None
    return isinstance(url, str) and url.endswith(FACTORY_CONFIG_PATH)


def _mes_data_calls(calls):
    """Recorded MES calls except the day-start Factory Configuration read."""
    return [c for c in calls if not _is_config_call(c)]


def _mes_config_calls(calls):
    """Day-start Factory Configuration reads within the recorded calls (E913: at most one per turn)."""
    return [c for c in calls if _is_config_call(c)]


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
        raise RuntimeError("b69: no LLM call besides the selector")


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




async def fake_none(*a, **kw):
    return None


async def fake_analysis(**kw):
    return "nhan xet gia"


def fake_route(messages, *a, **kw):
    return "TRA LOI GIA"


FC = FakeCache()
RC = redis_cache.cache
REAL = {"get": RC.get, "set": RC.set, "delete": RC.delete, "has_keys": groq_keys.has_keys,
        "chat_async": groq_keys.chat_async, "ENABLED": ts.ENABLED,         "ctx": appmod.context_manager, "record": history.record_exchange, "route": llm_router.route_llm,
        "analysis": synthesis.generate_analysis, "request": mes_gateway.request}


def install():
    groq_keys.has_keys = lambda: True
    groq_keys.chat_async = Groq.chat_async
    fs.install(_reply_for)
    ts.ENABLED = True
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
SID = "b69-phien"
KEY = "cho_ky:" + SID
OLD = ("2026-09-01", "2026-09-30")
SV = {"last_time_from": OLD[0], "last_time_to": OLD[1], "factory_code": "FAC01", "last_entity": "production",
      "last_group_by": ["line"]}
# so dac trung cua bang cu: thay trong chat_text = da tra loi tu bang cu
SO_CU = 777123
BANG_CU = [{"line": "LA01", "totalActualQty": SO_CU}, {"line": "LB02", "totalActualQty": 5150}]

KHONG_RO = {"kieu": "khong_ro"}   # the LLM cannot pin the words to a period -> the code asks back
KHONG_CO = {"kieu": "khong_co"}   # no time words in the question -> the code keeps the period on screen


METRIC_OF = {"san_luong": "actual_production_qty", "loi": "defect_count"}  # frame chi_so key the LLM sends


def P(tool, period, **args):
    """Selector plan of a data question: tool + args + the time frame the LLM read from the question."""
    return fs.data(tool, dict({"group_by": ["line"]}, **args), period=period, chi_so=[METRIC_OF[tool]])


def vague(phrase):
    """Time words the LLM cannot turn into one period (recently, the other day, next week...)."""
    return dict(KHONG_RO, nguyen_van=phrase)


def day(phrase, pos="truoc"):
    return fs.calendar(phrase, "ngay", pos)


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
                                           [(_ky_mes(c), _nha_may_mes(c)) for c in _mes_data_calls(MES)][:3])


# Time words the old reader could not read. A correct LLM either reads them (typos of yesterday / today) -> that period,
# or says khong_ro (recently, the other day, next week) -> ask back. Either way NEVER the old period of the session.
# (text, plan, resolved) ; resolved = period key the LLM read, None = asked back
CAU_KHONG_DOC = [
    ("hum qua line A", P("san_luong", day("hum qua")), "yesterday"),
    ("sl hnay", P("san_luong", day("hnay", "nay")), "today"),
    ("hôm trước lỗi thế nào", P("loi", vague("hôm trước")), None),
    ("this morning output", P("san_luong", day("this morning", "nay")), "today"),
    ("còn DJVN hum qua", P("san_luong", day("hum qua"), factory="DJVN"), "yesterday"),
    ("tại sao hum qua line A lỗi nhiều", P("loi", day("hum qua")), "yesterday"),
    ("hôm trước sản lượng", P("san_luong", vague("hôm trước")), None),
    ("bữa qua lỗi bao nhiêu", P("loi", day("bữa qua")), "yesterday"),
    ("tối qua line A", P("san_luong", day("tối qua")), "yesterday"),
    ("HUM QUA line A", P("san_luong", day("HUM QUA")), "yesterday"),
    ("sản lượng gần đây", P("san_luong", vague("gần đây")), None),
    ("dạo này lỗi thế nào", P("loi", vague("dạo này")), None),
    ("recently output by line", P("san_luong", vague("recently")), None),
    ("최근 생산량", P("san_luong", vague("최근")), None),
]
# Time words find() reads -> the right period, never the old one
CAU_DOC_DUOC = [("어제 생산량", "san_luong", "어제", "ngay", "yesterday"),
                ("지난주 불량", "loi", "지난주", "tuan", "last_week"),
                ("còn TMS tuần trước", "san_luong", "tuần trước", "tuan", "last_week"),
                ("Yesterday output by line", "san_luong", "Yesterday", "ngay", "yesterday"),
                ("hom qua line A", "san_luong", "hom qua", "ngay", "yesterday"),
                ("tuan truoc loi the nao", "loi", "tuan truoc", "tuan", "last_week"),
                # B65-8b: viet tat / sai chinh ta
                ("hqua line A", "san_luong", "hqua", "ngay", "yesterday"),
                ("tuần trc lỗi thế nào", "loi", "tuần trc", "tuan", "last_week"),
                ("còn DJVN hqua", "san_luong", "hqua", "ngay", "yesterday"),
                ("hôm wa sản lượng", "san_luong", "hôm wa", "ngay", "yesterday"),
                ("HQUA line A", "san_luong", "HQUA", "ngay", "yesterday")]


def _ky(key):
    f = time_expressions.find({"yesterday": "hôm qua", "today": "hôm nay", "last_week": "tuần trước"}[key])
    return (f["from"], f["to"])


def phan_b():
    for text, plan, key in CAU_KHONG_DOC:
        code, body = ask(text, plan)
        m = _mo_ta(code, body)
        check("B1 %r khong goi MES ky cu (%s)" % (text, m), not goi_ky_cu())
        check("B1 %r khong tra bang cu (%s)" % (text, m), not tra_bang_cu(body))
        if key is None:
            check("B1 %r LLM khong_ro -> hoi ky, 0 MES (%s)" % (text, m),
                  code == 200 and (body.get("intent") or {}).get("source") == "period" and not MES)
            check("B1 %r LLM khong_ro -> hoi ky, 0 config reads (%d)" % (text, len(_mes_config_calls(MES))),
                  not _mes_config_calls(MES))
        else:
            check("B1 %r LLM doc %s -> MES dung ky do (%s)" % (text, key, m),
                  code == 200 and _mes_data_calls(MES) and all(_ky_mes(c) == _ky(key) for c in _mes_data_calls(MES)))
            check("B1 %r at most 1 factory config read (%d)" % (text, len(_mes_config_calls(MES))),
                  len(_mes_config_calls(MES)) <= 1)
        # selector call fails: "Sun is busy", the old period is not used either (retired 1B: semantic_resolver path)
        code, body = ask(text, None)
        m = _mo_ta(code, body)
        check("B1 %r [selector fails] busy, 0 MES, khong bang cu (%s)" % (text, m),
              code == 200 and (body.get("intent") or {}).get("source") == "llm_busy" and not MES
              and not tra_bang_cu(body))
    # about_result: "hum qua line nao cao nhat" — LLM says about_result, the frame carries yesterday, the table on
    # screen is September: it must not answer from the stale table
    # R5C: fake phai dung loai_cau hien hanh ("about_result") nhu LLM that — "ve_ket_qua" cu bi kiem_khung loai
    # ca khung nen D3 khong thay cum ky.
    code, body = ask("hum qua line nào cao nhất", fs.about_result(thoi_gian=day("hum qua"), loai_cau="about_result"))
    m = _mo_ta(code, body)
    check("B2 about_result hum qua khong tra bang cu (%s)" % m, not tra_bang_cu(body))
    check("B2 about_result hum qua khong goi MES ky cu (%s)" % m, not goi_ky_cu())
    code, body = ask("hum qua line nào cao nhất", None)
    check("B2 about_result hum qua [selector fails] busy, khong bang cu (%s)" % _mo_ta(code, body),
          (body.get("intent") or {}).get("source") == "llm_busy" and not tra_bang_cu(body))
    for text, tool, phrase, unit, key in CAU_DOC_DUOC:
        p_ = time_expressions.find(text)
        args = {"factory": "TMS"} if "TMS" in text else ({"factory": "DJVN"} if "DJVN" in text else {})
        code, body = ask(text, P(tool, fs.calendar(phrase, unit, "truoc"), **args))
        m = _mo_ta(code, body)
        check("B3 %r khong goi MES ky cu (%s)" % (text, m), not goi_ky_cu())
        # lop: hoi lai HOAC dung ky find() doc ra
        hoi = (body.get("intent") or {}).get("source") == "period"
        dung = bool(_mes_data_calls(MES)) and all(_ky_mes(c) == (p_["from"], p_["to"]) for c in _mes_data_calls(MES))
        check("B3 %r hoi lai hoac dung ky %s (%s)" % (text, key, m),
              code == 200 and p_ and p_.get("key") == key and (hoi or dung))
    # "còn TMS tuần trước" -> FAC01
    code, body = ask("còn TMS tuần trước", P("san_luong", fs.calendar("tuần trước", "tuan", "truoc"), factory="TMS"),
                     saved=dict(SV, factory_code="DJVN1"), factory="DJVN")
    check("B4 còn TMS tuần trước -> FAC01 (%s)" % _mo_ta(code, body),
          _mes_data_calls(MES) and all(_nha_may_mes(c) == "FAC01" for c in _mes_data_calls(MES)))
    check("B4 at most 1 factory config read (%d)" % len(_mes_config_calls(MES)),
          len(_mes_config_calls(MES)) <= 1)
    # ky tuong lai (ca bien 3): the period grammar has no "next", the LLM says khong_ro -> never the old period
    for text, phrase in (("sản lượng tuần sau", "tuần sau"), ("ngày mai line A", "ngày mai"),
                         ("kế hoạch tháng tới", "tháng tới"), ("next week output", "next week")):
        code, body = ask(text, P("san_luong", vague(phrase)))
        check("B5 tuong lai %r khong ky cu (%s)" % (text, _mo_ta(code, body)),
              code == 200 and not goi_ky_cu() and not tra_bang_cu(body))


def phan_c():
    # cau khong co tu thoi gian -> LLM dat khong_co -> ke thua ky cu nhu truoc
    for text, plan in (("theo line đi", P("san_luong", KHONG_CO)),
                       ("sản lượng theo ngày", P("san_luong", KHONG_CO)),
                       ("ca sáng sản lượng", fs.data("san_luong", {"group_by": ["line"]}, period=KHONG_CO, chi_so=["actual_production_qty"],
                                                    pham_vi={"ca": {"gia_tri": "ca_sang", "nguyen_van": "ca sáng"}})),
                       ("주별 생산량", P("san_luong", KHONG_CO)),
                       ("còn DJVN thì sao", P("san_luong", KHONG_CO, factory="DJVN"))):
        code, body = ask(text, plan)
        m = _mo_ta(code, body)
        if text.startswith("ca "):
            # B70a (H59): cau neu ca chua loc duoc theo khung ca -> hoi lai, khong tra so ca ky (va khong hoi ky)
            check("C1 %r B70a hoi lai ca, khong goi MES (%s)" % (text, m),
                  code == 200 and (body.get("intent") or {}).get("source") == "ca_chua_tach" and not MES)
        else:
            check("C1 %r ke thua ky cu (%s)" % (text, m),
                  code == 200 and MES and all(_ky_mes(c) == OLD for c in MES))
        code, body = ask(text, None)
        check("C1 %r [selector fails] busy, khong hoi ky, 0 MES (%s)" % (text, _mo_ta(code, body)),
              code == 200 and (body.get("intent") or {}).get("source") == "llm_busy" and not MES)
    # doi nha may khong doi ky
    code, body = ask("còn DJVN thì sao", P("san_luong", KHONG_CO, factory="DJVN"))
    check("C2 còn DJVN -> DJVN1 + ky cu (%s)" % _mo_ta(code, body),
          _mes_data_calls(MES) and all(_nha_may_mes(c) == "DJVN1" and _ky_mes(c) == OLD for c in _mes_data_calls(MES)))
    code, body = ask("còn TMS thì sao", P("san_luong", KHONG_CO, factory="TMS"), saved=dict(SV, factory_code="DJVN1"),
                     factory="DJVN")
    check("C2 còn TMS -> FAC01 + ky cu (%s)" % _mo_ta(code, body),
          _mes_data_calls(MES) and all(_nha_may_mes(c) == "FAC01" and _ky_mes(c) == OLD for c in _mes_data_calls(MES)))
    # "bang vua nay" -> dung bang cu (khong hoi ky, khong goi MES)
    code, body = ask("bảng vừa nãy line nào cao nhất", P_QA)
    check("C3 bảng vừa nãy -> bang cu (%s)" % _mo_ta(code, body),
          code == 200 and not MES and (body.get("intent") or {}).get("source") != "period")
    # "nay" dung mot minh: LLM doc la hom nay -> khong bao gio ky cu
    code, body = ask("nay", P("san_luong", day("nay", "nay")))
    check("C4 'nay' khong goi MES ky cu (%s)" % _mo_ta(code, body), not goi_ky_cu())
    # chat co tu thoi gian khong bi chan
    code, body = ask("hôm nay bạn khỏe không", fs.chat())
    check("C5 chat 'hôm nay bạn khỏe không' khong hoi ky (%s)" % _mo_ta(code, body),
          code == 200 and (body.get("intent") or {}).get("source") != "period" and not MES)
    code, body = ask("hum qua bạn khỏe không", fs.chat())
    check("C5b chat 'hum qua bạn khỏe không' khong hoi ky (%s)" % _mo_ta(code, body),
          code == 200 and (body.get("intent") or {}).get("source") != "period" and not MES)
    # phien chua co ky: khong_co -> hoi ky ; co tu "hum qua" -> LLM doc duoc -> goi MES ky hom qua
    code, body = ask("sản lượng theo line", P("san_luong", KHONG_CO), saved={}, bang=False)
    check("C6 phien chua ky, khong tu thoi gian -> hoi ky (%s)" % _mo_ta(code, body),
          code == 200 and body.get("needs_period") is True and not MES)
    code, body = ask("hum qua line A", P("san_luong", day("hum qua")), saved={}, bang=False)
    check("C6b phien chua ky, LLM doc 'hum qua' -> MES hom qua (%s)" % _mo_ta(code, body),
          code == 200 and _mes_data_calls(MES) and all(_ky_mes(c) == _ky("yesterday") for c in _mes_data_calls(MES)))
    # chuoi la: rong / rat dai / emoji -> khong 500, khong ky cu khi co tu thoi gian
    for text in ("", "🙂🙂🙂", "line A " * 300 + "hum qua", "hum qua 🙂"):
        plan = P("san_luong", day("hum qua")) if "hum qua" in text else P("san_luong", KHONG_CO)
        code, body = ask(text, plan)
        check("C7 chuoi la %r khong 500 (%s)" % (text[:20], code), code != 500)
        if "hum qua" in text:
            check("C7 chuoi la %r khong ky cu (%s)" % (text[:20], _mo_ta(code, body)), not goi_ky_cu())


def phan_d():
    # Hoi lai (khong_ro) ; luot 2 chi co ky -> selector doc ask_back, goi MES ky hom qua
    FC.store.pop(KEY, None)
    code, body = ask("hôm trước line A", P("san_luong", vague("hôm trước")))
    check("D1 hoi ky (%s)" % _mo_ta(code, body), body.get("needs_period") is True and not MES)
    check("D1 hoi ky, 0 config reads (%d)" % len(_mes_config_calls(MES)), not _mes_config_calls(MES))
    # retired 1B: the pending question stored under cho_ky:<session> and merged into the 2nd turn text; the selector
    # reads the ask_back from HISTORY now (its own contract test), so only the 2nd turn outcome is checked here.
    code, body = ask("hôm qua", P("san_luong", day("hôm qua")))
    check("D2 luot 2 goi MES ky hom qua (%s)" % _mo_ta(code, body),
          _mes_data_calls(MES) and all(_ky_mes(c) == _ky("yesterday") for c in _mes_data_calls(MES)))


# ============================================================================ E. dot bien
def phan_e():
    # mutant 1: the ask-back gate never fires -> "hôm trước" (khong_ro) must reach MES, which B1 forbids
    real = appmod._needs_period_question
    try:
        appmod._needs_period_question = lambda *a, **k: False
        ask("hôm trước lỗi thế nào", P("loi", vague("hôm trước")))
        bat = bool(MES)
    finally:
        appmod._needs_period_question = real
    check("E1 dot bien (bo cong hoi ky _needs_period_question) bi phat hien", bat)
    # mutant 2: the stale-table gate (about_result with time words the table cannot match) is off -> the September table
    # answers a question about yesterday, which B2 forbids
    real_cong = appmod._chan_bang_cu_vi_tu_ky
    try:
        appmod._chan_bang_cu_vi_tu_ky = lambda *a, **k: False  # V3: chu ky moi (tool_plan, text) nhu E1
        _c, body = ask("hum qua line nào cao nhất", fs.about_result(thoi_gian=day("hum qua")))
        bat = tra_bang_cu(body)
    finally:
        appmod._chan_bang_cu_vi_tu_ky = real_cong
    check("E2 dot bien (bo cong bang cu khac ky) bi phat hien", bat)


try:
    logging.getLogger().setLevel(logging.WARNING)
    install()
    phan_a()
    phan_b()
    phan_c()
    phan_d()
    phan_e()
finally:
    restore()

print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
print("Passed: %d/%d" % (total - fails, total))
if fails == 0:
    print("DAT — 0 loi")
sys.exit(1 if fails else 0)
