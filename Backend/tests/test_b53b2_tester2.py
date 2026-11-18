"""
B53b2 — kiem thu doc lap vong 2 (sau sua v1). Khong Groq / MES / Redis / DB that.

T. Moc thoi gian: cap "T2..T7" ca hai dau (thuong la THU: "T2-T6" = thu 2 den thu 6) mo ho -> phai hoi lai,
   khong lang le thanh khoang thang; cap thang kem "tuan nay/sau" chac chan la thu; "T8 T9 T10" khong duoc
   lang le bo T10. Duong: "T7-T8", "T7 T8", "T12 va T1", "T07", "T2/2026 va T3/2026" van la thang.
P. nhan_dien: phu dinh bat nham chi duoc ve None (an toan), duong khong mat.
S. _so: "1.234" bo; "1,234" doc; "0.123".
K. Khoa cau cho ma hoa ':' / '%' khong trung.
C. Co bang cat session:<sid>:last_result_cat qua /analyze: limit N = so dong vs N+1, MES thieu trang, cache
   tu cat, thieu co, doi bang ghi de co, Redis get loi, xoa lich su xoa co, ghi co hong de lai co cu.
"""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import asyncio
import io
import json
import logging
import os
import sys
from datetime import date

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

API_KEY = "khoa-thu-b53b2t2"
ENV = {
    "BACKEND": "groq", "API_KEYS": API_KEY, "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://172.17.0.1:19083", "DJVN": "http://172.17.0.1:19084"}),
    "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
    "EXTERNAL_API_TOKEN": "tokB53b2t2-DichVu", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://b53b2t2:x@127.0.0.1:1/khong_co",
}
SAVED = {k: os.environ.get(k) for k in ENV}
SAVED["LAST_RESULT_CACHE_ROWS"] = os.environ.get("LAST_RESULT_CACHE_ROWS")
os.environ.update(ENV)
os.environ.pop("LAST_RESULT_CACHE_ROWS", None)

from fastapi.testclient import TestClient  # noqa: E402

from app import app as appmod  # noqa: E402
from app import history  # noqa: E402
from app.adapters import data_notes as dn  # noqa: E402
from app.adapters import mes_gateway  # noqa: E402
from app.ai import chi_ra_top as crt  # noqa: E402
from app.ai import groq_keys, llm_router, synthesis  # noqa: E402
from app.cache import redis_cache  # noqa: E402
from app.planner import time_expressions as te  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402

fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def nen(name, cond):
    # NEN SUA SAU: in ra, khong tinh la loi
    if not cond:
        print("NEN ", name)


HN = date(2026, 10, 6)


def ky(s):
    r = te.find(s, HN)
    return (r.get("key"), r.get("from"), r.get("to")) if r else None


def la_thang(r):
    return bool(r) and str(r[0]).startswith("month")


# ============================================================================ T. moc thoi gian
def phan_t():
    # Cap ma CA HAI dau trong 2..7 (khong nam): doc la thu trong tuan duoc ("T2-T6" = thu 2 den thu 6 la cach viet
    # pho bien nhat o xuong) -> mo ho -> hoi lai, khong duoc thanh khoang thang.
    for s in ("T2-T6", "sản lượng T2-T6", "từ T2 đến T6", "T2 và T3", "sản lượng T6 T7", "T2,T3", "T3 đến T5"):
        r = ky(s)
        check("T1 %r cap T2..T7 mo ho thu/thang -> khong tu hieu khoang thang (%s)" % (s, r), not la_thang(r))
    # K7 retire: T1b removed - _chi_co_moc_thoi_gian removed 1B.5 part 3. Replacement: ky() month-span T4/T5 kept (T1/T2 above).
    # Kem "tuan nay / tuan sau" -> chac chan la thu, cang khong duoc la thang
    for s in ("sản lượng T2-T6 tuần này", "T2 T3 tuần sau", "T5 T6 tuần này", "T2 đến T6 tuần trước"):
        r = ky(s)
        check("T2 %r co 'tuan' -> khong la thang (%s)" % (s, r), not la_thang(r))
    # Liet ke 3 thang: khong duoc lang le bo T10
    r = ky("sản lượng T8 T9 T10")
    check("T3 'T8 T9 T10' khong duoc lang le thanh 08-09 (%s)" % (r,),
          r is None or r[1:] == ("2026-08-01", "2026-10-31"))
    r = ky("sản lượng T8, T9 và T10")
    check("T3b 'T8, T9 va T10' khong duoc lang le bo T10 (%s)" % (r,),
          r is None or r[1:] == ("2026-08-01", "2026-10-31"))
    # Duong
    check("T4 'T7-T8' van khoang thang", ky("sản lượng T7-T8") == ("month_span", "2026-07-01", "2026-08-31"))
    check("T5 'T7 T8' van khoang thang", ky("sản lượng T7 T8") == ("month_span", "2026-07-01", "2026-08-31"))
    check("T6 'T12 và T1' qua nam 12/2025-01/2026", (ky("T12 và T1") or ("",))[1:] == ("2025-12-01", "2026-01-31"))
    check("T7 'T07' tran = thang 7", ky("sản lượng T07") == ("month", "2026-07-01", "2026-07-31"))
    r = ky("T2/2026 và T3/2026")
    check("T8 'T2/2026 va T3/2026' co nam van la thang (%s)" % (r,), (r or ("",))[1:] == ("2026-02-01", "2026-03-31"))
    check("T9 'T2 tuần sau' khong la thang", not la_thang(ky("sản lượng T2 tuần sau")))
    check("T10 'CN' khong la moc", ky("sản lượng CN") is None)
    check("T11 'T7/26' (nam 2 so) khong doan", not la_thang(ky("sản lượng T7/26")) or
          (ky("sản lượng T7/26") or ("",))[1:] == ("2026-07-01", "2026-07-31"))
    check("T12 'T8' tran van thang 8", ky("sản lượng T8") == ("month", "2026-08-01", "2026-08-31"))
    check("T13 'LT1 T8' ma line khong thanh T1", ky("line LT1 T8") == ("month", "2026-08-01", "2026-08-31"))
    r = ky("sản lượng T9-T7")
    nen("T14 'T9-T7' nguoc chieu thanh 11 thang 09/2025-07/2026 (%s) -> nen hoi lai" % (r,),
        not r or r[1:] != ("2025-09-01", "2026-07-31"))


# ============================================================================ P. phu dinh / bat nham
def phan_p():
    nd = crt.nhan_dien
    for q in ("line nào sản lượng cao nhất không?", "line nào đạt kế hoạch cao nhất không gian",
              "line nào sản lượng cao nhất k?", "which line has the highest output, no?",
              "line nào không đạt kế hoạch nhiều nhất", "which line is below plan the most",
              "line nào underperform nhất", "line nào sản lượng cao nhất ca ngày", "line nào sản lượng cao nhất cả ngày",
              "line nào sản lượng cao nhất, giải thích", "line nào có kế hoạch cao nhất", "line nào sản lượng cao nhất kíp 2"):
        s = nd(q)
        # bat nham chi duoc ve None (di LLM), khong duoc tra chieu nguoc
        check("P1 %r -> None (%s)" % (q, s), s is None)
    for q, want in (("line nào đạt kế hoạch thấp nhất", ("asc", "dat_ke_hoach")),
                    ("Line nào có sản lượng thấp nhất?", ("asc", "san_luong")),
                    ("line nào có sản lượng cao nhất, notable?", ("desc", "san_luong")),
                    ("line nào thấp nhất so với kế hoạch", ("asc", "dat_ke_hoach")),
                    ("which line has the lowest plan achievement", ("asc", "dat_ke_hoach"))):
        s = nd(q) or {}
        check("P2 duong %r (%s)" % (q, s), (s.get("order"), s.get("metric")) == want)


# ============================================================================ S. _so
def phan_s():
    so = crt._so
    check("S1 '1.234' bo", so("1.234") is None)
    check("S2 '12.345.678' bo", so("12.345.678") is None)
    check("S3 '-1.234' bo", so("-1.234") is None)
    check("S4 '1,234' = 1234", so("1,234") == 1234.0)
    check("S5 '1.5' = 1.5", so("1.5") == 1.5)
    check("S6 '1.2345' = 1.2345", so("1.2345") == 1.2345)
    check("S7 so float 1.234 (kieu so) giu", so(1.234) == 1.234)
    nen("S8 '0.123' (so 0 dau, khong mo ho) dang bi bo", so("0.123") == 0.123)
    nen("S9 '+1.234' lot qua chan mo ho (%s)" % so("+1.234"), so("+1.234") is None)
    A = {"kind": "line", "order": "desc", "metric": "san_luong"}
    t = crt.tra_loi(A, [{"lineCode": "A", "totalPlanQty": 0, "totalActualQty": "1.234"},
                        {"lineCode": "B", "totalPlanQty": 0, "totalActualQty": 1000}]) or ""
    check("S10 '1.234' bo dong va dem (%s)" % t, "B:" in t and "Bỏ qua 1 dòng" in t and "A:" not in t)
    t = crt.tra_loi(A, [{"lineCode": "A", "totalPlanQty": 0, "totalActualQty": "1,234"},
                        {"lineCode": "B", "totalPlanQty": 0, "totalActualQty": 1000}]) or ""
    check("S11 '1,234' van doc -> A (%s)" % t, "A:" in t and "Bỏ qua" not in t)


# ============================================================================ K. khoa cau cho
def phan_k():
    k = appmod._cho_ky_key
    check("K1 user 'a'+session 'b:c' != user 'a:b'+session 'c'", k("b:c", "a") != k("c", "a:b"))
    check("K2 khach session 'a:b' != user 'a'+session 'b'", k("a:b", None) != k("b", "a"))
    check("K3 '%3A' != ':'", k("b%3Ac", "a") != k("b:c", "a"))
    check("K4 khach session thuong giu khoa cu", k("s1", None) == "cho_ky:s1")
    check("K5 user unicode khac nhau khac khoa", k("s", "Tuấn") != k("s", "Tuan"))
    check("K6 khoa khong co ky tu dieu khien", all(32 <= ord(ch) < 127 for ch in (k("s:é", "Tuấn:x") or "x")))


# ============================================================================ C. co bang cat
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

    async def extract_and_save_context(self, session_id, sp, ep):
        return None


STORE = {}
FLAKY = {"get_raise": False, "set_cat_noop": False}


async def c_get(key):
    if FLAKY["get_raise"] and key.endswith(":last_result_cat"):
        raise ConnectionError("redis b53b2t2 hong")
    return STORE.get(key)


async def c_set(key, value, ttl=3600):
    if FLAKY["set_cat_noop"] and key.endswith(":last_result_cat"):
        return None  # RedisCache.set that nuot loi -> khong ghi
    STORE[key] = json.loads(json.dumps(value, ensure_ascii=False))


async def c_del(key):
    STORE.pop(key, None)


H05 = {"CA01": (12354, 10160), "MO01": (13064, 10897), "RA01": (12552, 11684), "SA01": (10636, 10636),
       "BA00": (6800, 6776)}
PO = [{"planDate": "2026-08-10", "line": {"code": k, "name": k}, "planQty": p, "actualQty": a, "defectQty": 0,
       "prodStatus": {"code": "DONE"}, "process": {"code": "P"}, "tactTime": 1} for k, (p, a) in H05.items()]


async def fake_request(method, url, **kw):
    if "productionOrder" in str(url):
        return mes_gateway.CachedResponse(200, json.dumps({"data": PO, "totalElements": len(PO)}))
    return mes_gateway.CachedResponse(200, json.dumps({"data": []}))


class Groq:
    plan = None

    @staticmethod
    async def chat_async(payload, timeout):
        msgs = payload.get("messages") or []
        if msgs and "CONG CU:" in str(msgs[0].get("content")) and Groq.plan is not None:
            return {"choices": [{"message": {"content": json.dumps(Groq.plan)}}]}
        raise RuntimeError("b53b2t2: khong goi LLM ngoai chon cong cu")


LLM = []


async def fake_intent(q):
    return {"intent": "statistic", "source": "b53b2t2"}


async def fake_none(*a, **kw):
    return None


async def fake_analysis(**kw):
    LLM.append("analysis")
    return "nhan xet gia"


async def fake_about(*a, **kw):
    LLM.append("about")
    return "tra loi bang cu gia"


RC = redis_cache.cache
REAL = {"get": RC.get, "set": RC.set, "delete": RC.delete, "has_keys": groq_keys.has_keys,
        "chat_async": groq_keys.chat_async, "ENABLED": ts.ENABLED, "parse": appmod.intent_parser.parse,
        "ctx": appmod.context_manager, "record": history.record_exchange, "route": llm_router.route_llm,
        "analysis": synthesis.generate_analysis, "about": synthesis.answer_about_result,
        "request": mes_gateway.request, "snapshot": dn.snapshot}


def install():
    groq_keys.has_keys = lambda: True
    groq_keys.chat_async = Groq.chat_async
    ts.ENABLED = True
    appmod.intent_parser.parse = fake_intent
    appmod.context_manager = Ctx()
    history.record_exchange = fake_none
    llm_router.route_llm = lambda *a, **kw: "TRA LOI GIA"
    synthesis.generate_analysis = fake_analysis
    synthesis.answer_about_result = fake_about
    mes_gateway.request = fake_request
    RC.get, RC.set, RC.delete = c_get, c_set, c_del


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
    dn.snapshot = REAL["snapshot"]
    for k, v in SAVED.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


def ask(client, text, plan, sid):
    Groq.plan = plan
    for k in [k for k in STORE if k.startswith("toolsel:")]:
        STORE.pop(k, None)
    LLM.clear()
    r = goi_analyze(client, "/analyze", json={"input": text, "context": {"mesToken": "token-test-b111-gia", "locale": "vi", "session_id": sid,
                                                                   "factoryCode": "TMS", "userId": "t2@x"}},
                    headers={"Authorization": "Bearer " + API_KEY})
    try:
        return r.status_code, r.json()
    except Exception:
        return r.status_code, {}


P_DU = {"kind": "data", "tool": "san_luong", "args": {"group_by": ["line"]}}
SAU = {"factory_code": "TMS", "last_time_from": "2026-08-01", "last_time_to": "2026-08-31",
       "last_entity": "production"}
HOI = "line nào đạt kế hoạch cao nhất?"


def cat(sid):
    return STORE.get("session:%s:last_result_cat" % sid, "THIEU")


def luot1(client, sid, plan=P_DU, text="sản lượng tháng 8/2026 theo line"):
    Ctx.saved = {}
    return ask(client, text, plan, sid)


def luot2(client, sid):
    Ctx.saved = dict(SAU)
    code, body = ask(client, HOI, {"kind": "about_result"}, sid)
    return code, str(body.get("chat_text") or ""), list(LLM)


def tat_dinh(txt, llm):
    return "SA01" in txt and "about" not in llm


def top(n):
    return {"kind": "data", "tool": "san_luong", "args": {"group_by": ["line"], "top": n}}


def phan_c():
    client = TestClient(appmod.app, raise_server_exceptions=False)
    # C1 bang du -> co False -> tat dinh SA01 (100%)
    sid = "t2-c1"
    luot1(client, sid)
    check("C1 bang du -> co False (%r)" % cat(sid), cat(sid) is False)
    code, txt, llm = luot2(client, sid)
    check("C1b luot 2 tat dinh SA01 (%s | %s)" % (txt[:100], llm), code == 200 and tat_dinh(txt, llm))
    # C2 limit N = so dong (top 5 tren 5 line): khong biet con line thu 6 -> coi la cat
    sid = "t2-c2"
    luot1(client, sid, top(5), "top 5 line sản lượng cao nhất tháng 8/2026")
    n = len(STORE.get("session:%s:last_result" % sid) or [])
    check("C2 top 5 = 5 dong -> co True (%r, %d dong)" % (cat(sid), n), n == 5 and cat(sid) is True)
    code, txt, llm = luot2(client, sid)
    check("C2b luot 2 -> LLM (%s)" % llm, code == 200 and "about" in llm)
    # C3 limit N+1 (top 6, chi 5 line) -> bang du -> tat dinh
    sid = "t2-c3"
    luot1(client, sid, top(6), "top 6 line sản lượng cao nhất tháng 8/2026")
    check("C3 top 6 > 5 dong -> co False (%r)" % cat(sid), cat(sid) is False)
    code, txt, llm = luot2(client, sid)
    check("C3b luot 2 tat dinh (%s | %s)" % (txt[:100], llm), code == 200 and tat_dinh(txt, llm))
    # C4 MES thieu trang -> co True
    sid = "t2-c4"

    def snap_cat():
        s = REAL["snapshot"]()
        s["truncated"] = [{"path": "/productionOrder/search", "pages": 2, "total_pages": 5, "reason": "max_pages"}]
        return s
    dn.snapshot = snap_cat
    try:
        luot1(client, sid)
    finally:
        dn.snapshot = REAL["snapshot"]
    check("C4 MES thieu trang -> co True (%r)" % cat(sid), cat(sid) is True)
    code, txt, llm = luot2(client, sid)
    check("C4b luot 2 -> LLM (%s)" % llm, code == 200 and "about" in llm)
    # C5 cache tu cat (LAST_RESULT_CACHE_ROWS=3 < 5 dong)
    sid = "t2-c5"
    os.environ["LAST_RESULT_CACHE_ROWS"] = "3"
    try:
        luot1(client, sid)
    finally:
        os.environ.pop("LAST_RESULT_CACHE_ROWS", None)
    check("C5 cache tu cat -> co True (%r)" % cat(sid), cat(sid) is True)
    code, txt, llm = luot2(client, sid)
    check("C5b luot 2 -> LLM (%s)" % llm, code == 200 and "about" in llm)
    # C5c LAST_RESULT_CACHE_ROWS = 5 dung bang so dong -> khong cat
    sid = "t2-c5c"
    os.environ["LAST_RESULT_CACHE_ROWS"] = "5"
    try:
        luot1(client, sid)
    finally:
        os.environ.pop("LAST_RESULT_CACHE_ROWS", None)
    check("C5c cache giu dung 5/5 dong -> co False (%r)" % cat(sid), cat(sid) is False)
    # C5d ranh N+1: giu 4 / 5 dong -> cat
    sid = "t2-c5d"
    os.environ["LAST_RESULT_CACHE_ROWS"] = "4"
    try:
        luot1(client, sid)
    finally:
        os.environ.pop("LAST_RESULT_CACHE_ROWS", None)
    check("C5d cache giu 4/5 dong -> co True (%r)" % cat(sid), cat(sid) is True)
    # C6 thieu co (cache cu truoc ban nay) -> LLM
    sid = "t2-c6"
    luot1(client, sid)
    STORE.pop("session:%s:last_result_cat" % sid, None)
    code, txt, llm = luot2(client, sid)
    check("C6 thieu co -> LLM (%s)" % llm, code == 200 and "about" in llm)
    # C6b co la chuoi "false" (khong phai bool) -> khong chac -> LLM
    STORE["session:%s:last_result_cat" % sid] = "false"
    code, txt, llm = luot2(client, sid)
    check("C6b co 'false' chuoi -> LLM (%s)" % llm, code == 200 and "about" in llm)
    # C7 doi bang: bang du (False) roi top 2 -> co ghi de True -> LLM
    sid = "t2-c7"
    luot1(client, sid)
    luot1(client, sid, top(2), "top 2 line sản lượng cao nhất tháng 8/2026")
    check("C7 doi bang top 2 ghi de co -> True (%r)" % cat(sid), cat(sid) is True)
    code, txt, llm = luot2(client, sid)
    check("C7b luot 2 -> LLM (%s)" % llm, code == 200 and "about" in llm)
    # C7c nguoc lai: top 2 (True) roi bang du -> False -> tat dinh
    sid = "t2-c7c"
    luot1(client, sid, top(2), "top 2 line sản lượng cao nhất tháng 8/2026")
    luot1(client, sid)
    check("C7c bang du ghi de co -> False (%r)" % cat(sid), cat(sid) is False)
    # C8 Redis get co loi -> khong no, LLM
    sid = "t2-c8"
    luot1(client, sid)
    FLAKY["get_raise"] = True
    try:
        code, txt, llm = luot2(client, sid)
    finally:
        FLAKY["get_raise"] = False
    check("C8 Redis get loi -> 200 + LLM (%s %s)" % (code, llm), code == 200 and "about" in llm)
    # C9 ghi co hong (RedisCache.set nuot loi) sau khi bang moi da ghi -> co cu False con lai tren bang top 2
    sid = "t2-c9"
    luot1(client, sid)
    FLAKY["set_cat_noop"] = True
    try:
        luot1(client, sid, top(2), "top 2 line sản lượng cao nhất tháng 8/2026")
    finally:
        FLAKY["set_cat_noop"] = False
    code, txt, llm = luot2(client, sid)
    nen("C9 ghi co hong -> co cu False con tren bang top 2 -> tra top-1 tat dinh tren bang cat (%s | %s); "
        "nen xoa/ghi co True TRUOC set_last_result" % (txt[:80], llm), "about" in llm)


# ============================================================================ D. xoa lich su xoa co
class _Scal:
    def __init__(self, v):
        self.v = v

    def scalars(self):
        return self

    def first(self):
        return self.v


class _Conv:
    id = 7
    user_id = "t2@x"


class _DB:
    n = 0

    async def execute(self, stmt):
        _DB.n += 1
        return _Scal(_Conv())


class _Ctxm:
    async def __aenter__(self):
        return _DB()

    async def __aexit__(self, *a):
        return False


def phan_d():
    import app.models.database as mdb
    real = mdb.get_db_session
    mdb.get_db_session = lambda: _Ctxm()
    sid = "t2-d1"
    for suf in ("", ":last_result", ":last_result_cat"):
        STORE["session:%s%s" % (sid, suf)] = False if suf.endswith("cat") else [1]
    STORE["session:t2-d1x:last_result_cat"] = False
    loop = asyncio.new_event_loop()
    try:
        r = loop.run_until_complete(history.delete_conversation(sid, user_id="t2@x",
                                                                authorization="Bearer " + API_KEY))
    except Exception as e:  # noqa: BLE001
        r = repr(e)
    finally:
        loop.close()
        mdb.get_db_session = real
    check("D1 xoa lich su ok (%s)" % (r,), isinstance(r, dict) and r.get("ok"))
    check("D2 xoa lich su xoa co bang cat", "session:%s:last_result_cat" % sid not in STORE)
    check("D3 khong xoa co session khac", "session:t2-d1x:last_result_cat" in STORE)


try:
    logging.getLogger().setLevel(logging.ERROR)
    phan_t()
    phan_p()
    phan_s()
    phan_k()
    install()
    phan_c()
    phan_d()
finally:
    restore()

print("%d/%d ca dung" % (total - fails, total))
print("DAT — 0 loi" if fails == 0 else "HONG — %d loi" % fails)
sys.exit(1 if fails else 0)
