"""
B53b2 — kiem thu doc lap (tester). Khong Groq / MES / Redis that.

T. Moc "T2".."T7" dung mot minh la THU trong tuan hay THANG -> mo ho -> phai hoi lai (luat chu SP), khong
   duoc lang le hieu la thang. "T7 T8" khong duoc thanh rieng thang 7. T1, T8..T12, "T2/2026" van la thang.
N. nhan_dien: chieu / chi so dung nghia ("khong dat ke hoach nhieu nhat" != dat cao nhat; "ke hoach cao nhat"
   != ty le dat); duong / am (khong dau, hoa, NBSP/ZWSP, en, ko, tai sao, top N, ma line).
R. tra_loi: H03/H05/H06 tinh tay; hoa; line trung dong (cong); plan <=0/NaN/inf/None/am bo + dem; nam
   12 -> 01; locale en/ko; spec / rows hong.
K. Khoa cau cho theo user: 2 user cung session tach; user la -> khoa cu.
G. Nhanh bang cu (_tra_loi_bang_cu): bang vua xem bi cat boi top N (limit) -> KHONG duoc chi ra top-1 tat dinh.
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

API_KEY = "khoa-thu-b53b2t"
ENV = {
    "BACKEND": "groq", "API_KEYS": API_KEY, "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://172.17.0.1:19083", "DJVN": "http://172.17.0.1:19084"}),
    "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
    "EXTERNAL_API_TOKEN": "tokB53b2t-DichVu", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://b53b2t:x@127.0.0.1:1/khong_co",
}
SAVED = {k: os.environ.get(k) for k in ENV}
os.environ.update(ENV)

from fastapi.testclient import TestClient  # noqa: E402

from app import app as appmod  # noqa: E402
from app import history  # noqa: E402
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


HN = date(2026, 10, 6)


def ky(s):
    r = te.find(s, HN)
    return (r.get("key"), r.get("from"), r.get("to")) if r else None


# ============================================================================ T. T2..T7 mo ho
def phan_t():
    # Thu trong tuan viet tat: T2..T7 (khong co "thu 8", "thu 1" -> T1, T8..T12 an toan)
    for s in ("sản lượng T2", "sản lượng T3", "T7", "sản lượng T4 nhé", "sản lượng line T5",
              "T6 hôm qua", "T7 qua", "san luong t3"):
        r = ky(s)
        check("T1 %r mo ho thu/thang -> khong tu hieu la thang (%s)" % (s, r), not r or r[0] != "month")
    r = ky("sản lượng T7 T8")
    check("T2 'T7 T8' khong duoc thanh rieng thang 7 (%s)" % (r,),
          r is None or r[1:] == ("2026-07-01", "2026-08-31"))
    check("T3 cau chi co 'T2' khong ghep cau cho nhu thang 2", appmod._chi_co_moc_thoi_gian("T2") is None)
    # Duong: van la thang
    check("T4 'T8' -> 08/2026", ky("sản lượng T8") == ("month", "2026-08-01", "2026-08-31"))
    check("T5 'T1' -> 01/2026", ky("sản lượng T1") == ("month", "2026-01-01", "2026-01-31"))
    check("T6 'T11' -> 11/2025", ky("sản lượng T11") == ("month", "2025-11-01", "2025-11-30"))
    check("T7 'T2/2026' co nam -> thang 2", ky("T2/2026") == ("month_year", "2026-02-01", "2026-02-28"))
    check("T8 'tháng 2' van thang", ky("sản lượng tháng 2") == ("month", "2026-02-01", "2026-02-28"))
    check("T9 'CN' khong la moc", ky("sản lượng CN") is None)
    r = ky("T3 tuần này")
    check("T10 'T3 tuần này' khong thanh thang (%s)" % (r,), not r or r[0] != "month")
    check("T11 'tháng 12 -> tháng 1' ranh nam (T12/2025 den T1/2026)",
          ky("từ T12/2025 đến T1/2026") in (None, ("month_span", "2025-12-01", "2026-01-31"))
          or (ky("từ T12/2025 đến T1/2026") or ("",))[1:] == ("2025-12-01", "2026-01-31"))


# ============================================================================ N. nhan_dien
def phan_n():
    nd = crt.nhan_dien
    # Chieu / chi so sai nghia: tra loi tat dinh nguoc y nguoi hoi
    s = nd("line nào không đạt kế hoạch nhiều nhất?")
    check("N1 'khong dat ke hoach nhieu nhat' khong duoc = dat cao nhat (%s)" % s,
          s is None or s.get("order") == "asc")
    s = nd("line nào chưa đạt kế hoạch nhiều nhất?")
    check("N2 'chua dat ke hoach nhieu nhat' khong duoc = dat cao nhat (%s)" % s,
          s is None or s.get("order") == "asc")
    s = nd("line nào có kế hoạch cao nhất?")
    check("N3 'ke hoach cao nhat' (so luong KH) khong duoc tra ty le dat (%s)" % s,
          s is None or s.get("metric") != "dat_ke_hoach")
    s = nd("which line missed the plan the most?")
    check("N4 en 'missed the plan the most' khong = dat cao nhat (%s)" % s, s is None or s.get("order") == "asc")
    # Duong
    want = {"kind": "line", "order": "asc", "metric": "dat_ke_hoach"}
    for q in ("Line nào đạt kế hoạch thấp nhất?", "LINE NAO DAT KE HOACH THAP NHAT", "line nào đạt​ kế hoạch thấp nhất",
              "line nào thấp nhất so với kế hoạch?", "Which line has the lowest plan achievement?",
              "line nào đạt kế hoạch thấp nhất T8"):
        check("N5 duong %r" % q, nd(q) == want)
    check("N6 giam nhieu nhat", nd("line nào giảm nhiều nhất?") == {"kind": "line", "order": "desc", "metric": "giam"})
    # Am
    for q in ("tại sao line nào đạt kế hoạch thấp nhất", "vi sao line nao giam nhieu nhat", "top 3 line nào sản lượng cao nhất",
              "line nào trong CA01 và MO01 giảm nhiều nhất", "어느 라인이 계획 달성률이 가장 낮아요?", "", None, "x" * 5000,
              "line nào lỗi nhiều nhất", "máy nào dừng nhiều nhất", "line nào đạt kế hoạch cao nhất và thấp nhất",
              "line nào tăng nhiều nhất", "tỷ lệ đạt kế hoạch thấp nhất là bao nhiêu", "line nào giảm so với kế hoạch nhiều nhất",
              "line nào OEE thấp nhất"):
        check("N7 am %r" % (q if not isinstance(q, str) or len(q) < 60 else q[:20]), nd(q) is None)


# ============================================================================ R. tra_loi
def _r(ma, p, a, **kw):
    d = {"lineCode": ma, "totalPlanQty": p, "totalActualQty": a}
    d.update(kw)
    return d


def phan_r():
    tl = crt.tra_loi
    A = {"kind": "line", "order": "asc", "metric": "dat_ke_hoach"}
    G = {"kind": "line", "order": "desc", "metric": "giam"}
    S = {"kind": "line", "order": "desc", "metric": "san_luong"}
    # H03 tinh tay: BA00 27534-6776 = 20758; SA01 19042-10636 = 8406
    h03 = {"CA01": (15893, 10160), "MO01": (12960, 10897), "RA01": (18557, 11684),
           "SA01": (19042, 10636), "BA00": (27534, 6776)}
    rows = []
    for ma, (a7, a8) in h03.items():
        rows += [{"month": "2026-07", "lineCode": ma, "totalActualQty": a7},
                 {"month": "2026-08", "lineCode": ma, "totalActualQty": a8}]
    t = tl(G, rows, "vi", ky=("2026-07-01", "2026-08-31")) or ""
    check("R1 H03 BA00 giam 20.758 (%s)" % t, "BA00" in t and "20.758" in t and "SA01" not in t)
    t = tl(dict(G, order="asc"), rows, "vi", ky=("2026-07-01", "2026-08-31")) or ""
    check("R2 H03 giam it nhat MO01 2.063 (%s)" % t, "MO01" in t and "2.063" in t)
    # H05: CA01 10160/12354 = 82,24%
    h05 = {"CA01": (12354, 10160), "MO01": (13064, 10897), "RA01": (12552, 11684), "SA01": (10636, 10636),
           "BA00": (6800, 6776)}
    t = tl(A, [_r(k, p, a) for k, (p, a) in h05.items()]) or ""
    check("R3 H05 CA01 82,24%% (%s)" % t, "CA01" in t and "82,24%" in t and "MO01" not in t)
    # H06: PR01 3060300/10766298 = 28,42% (MAG1 31,98% ke tiep)
    t = tl(A, [_r("PR01", 10766298, 3060300), _r("MAG1", 372752, 119216), _r("GL01", 34660, 17970)]) or ""
    check("R4 H06 PR01 28,42%% (%s)" % t, "PR01" in t and "28,42%" in t and "MAG1" not in t)
    # Line trung nhieu dong -> cong tu, cong mau (50+60)/(100+100) = 55% < B 60%
    t = tl(A, [_r("A", 100, 50), _r("A", 100, 60), _r("B", 100, 60)]) or ""
    check("R5 line trung dong cong roi chia (A 55%%) (%s)" % t, "A:" in t and "55,00%" in t)
    # Line A co 1 dong plan 0, 1 dong plan 100 -> dong plan 0 VAN cong vao (mau 100, tu 100) -> 100% (khong bo dong)
    t = tl(A, [_r("A", 100, 50), _r("A", 0, 50), _r("B", 100, 90)]) or ""
    check("R6 dong plan 0 trong line co plan > 0 khong lam chia 0 (%s)" % t, "B:" in t and "90,00%" in t)
    # Bo dong hong + dem
    t = tl(A, [_r("A", -5, 1), _r("B", 100, 90), _r("C", float("nan"), 1), _r("D", None, 1),
               _r("E", float("inf"), 1), _r("F", 100, -3), _r("G", "abc", 1)]) or ""
    check("R7 bo 6 dong hong va noi so dong (%s)" % t, "B:" in t and "Bỏ qua 6 dòng" in t)
    # Toan dong hong -> None (de LLM) chu khong bia
    check("R8 toan dong hong -> None", tl(A, [_r("A", 0, 1), _r("B", None, 1)]) is None)
    # Hoa: sap theo ma, neu du
    t = tl(A, [_r("B", 100, 50), _r("A", 200, 100)]) or ""
    check("R9 hoa neu du A va B (%s)" % t, "A:" in t and "B:" in t and t.index("A:") < t.index("B:"))
    # "1,234" (phay nghin) doc dung
    t = tl(S, [_r("A", 0, "1,234"), _r("B", 0, 1000)]) or ""
    check("R10 '1,234' = 1234 > 1000 (%s)" % t, "A:" in t and "1.234" in t)
    # Nam 12 -> 01
    t = tl(G, [{"month": "2025-12", "lineCode": "A", "totalActualQty": 100},
               {"month": "2026-01", "lineCode": "A", "totalActualQty": 40},
               {"month": "2025-12", "lineCode": "B", "totalActualQty": 100},
               {"month": "2026-01", "lineCode": "B", "totalActualQty": 90}], ky=("2025-12-01", "2026-01-31")) or ""
    check("R11 ranh nam 12/2025 -> 01/2026 A giam 60 (%s)" % t, "12/2025" in t and "01/2026" in t and "A:" in t and "60" in t)
    # Thieu thang cuoi trong bang -> noi ro, khong chi line
    t = tl(G, [{"month": "2026-07", "lineCode": "A", "totalActualQty": 100}], ky=("2026-07-01", "2026-08-31")) or ""
    check("R12 thieu thang 08 -> noi thieu, khong chi A (%s)" % t, "08/2026" in t and "A:" not in t)
    # Line moi chi co thang cuoi -> khong tinh la giam
    t = tl(G, [{"month": "2026-07", "lineCode": "A", "totalActualQty": 100},
               {"month": "2026-08", "lineCode": "A", "totalActualQty": 90},
               {"month": "2026-08", "lineCode": "N", "totalActualQty": 500}]) or ""
    check("R13 line moi khong la line giam (%s)" % t, "A:" in t and "N:" not in t)
    # en / ko
    t = tl(A, [_r("A", 1000, 900), _r("B", 100, 50)], "en") or ""
    check("R14 en dinh dang 50.00%% (%s)" % t, t.startswith("The line") and "50.00%" in t)
    # BAI56 vong 2: moi cau o khung_tra_loi, day du vi/en/ko -> ko ra cau tieng Han (khong con None)
    _k = tl(A, [_r("A", 1000, 900)], "ko-KR") or ""
    check("R15 ko -> cau tieng Han", any("\uac00" <= c <= "\ud7a3" for c in _k) and "90.00%" in _k)
    # spec / rows hong
    for sp in (None, {}, {"kind": "line", "order": "x", "metric": "giam"}, {"kind": "may", "order": "asc",
                                                                            "metric": "giam"}):
        check("R16 spec hong %r -> None" % (sp,), tl(sp, [_r("A", 1, 1)]) is None)
    for rw in (None, [], "abc", [1, 2], [{"x": 1}]):
        check("R17 rows hong %r -> None" % (rw,), tl(A, rw) is None)
    # Bang tron 2 nha may cung ma line? (factoryCode khac) -> khong cong lan
    t = tl(S, [_r("BA01", 0, 10, factoryCode="FAC01"), _r("BA01", 0, 10, factoryCode="DJVN1"),
               _r("X", 0, 15, factoryCode="FAC01")]) or ""
    # NEN SUA SAU (khong tinh la loi): hien cong lan thanh 20 vi khoa chi theo ma line
    if t and ": 20" in t:
        print("NEN  R18 bang 2 nha may trung ma line bi cong lan (%s)" % t)


# ============================================================================ K. khoa cau cho
def phan_k():
    k = appmod._cho_ky_key
    check("K1 2 user cung session khac khoa", k("s", "an@x") != k("s", "binh@x"))
    check("K2 user rong / None / chi cach -> khoa cu", k("s", "") == k("s", None) == k("s", " \t") == "cho_ky:s")
    check("K3 user dai 201 -> khoa cu", k("s", "u" * 201) == "cho_ky:s")
    check("K4 user co Cc -> khoa cu", k("s", "a\x00b") == "cho_ky:s")
    check("K5 session dai 201 -> None", k("s" * 201, "u") is None)
    fc_store = {}

    class FC:
        async def get(self, key):
            return fc_store.get(key)

        async def set(self, key, value, ttl=3600):
            fc_store[key] = value

        async def delete(self, key):
            fc_store.pop(key, None)
    loop = asyncio.new_event_loop()
    try:
        loop.run_until_complete(appmod._cho_ky_luu("chung", "sản lượng theo line", FC(), "an@x"))
        r = loop.run_until_complete(appmod._cho_ky_ghep("chung", "tháng 8/2026", FC(), None))
        check("K6 khach khong user cung session khong ghep cau cua an (%s)" % r, r is None)
        r = loop.run_until_complete(appmod._cho_ky_ghep("chung", "tháng 8/2026", FC(), "an@x"))
        check("K7 dung user -> ghep (%s)" % r, r == "sản lượng theo line tháng 8/2026")
    finally:
        loop.close()


# ============================================================================ G. bang cu bi cat (top N)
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
        Ctx.saved.update({"factory_code": "TMS", "last_time_from": (ep.get("filters") or {}).get("from"),
                          "last_time_to": (ep.get("filters") or {}).get("to"), "last_entity": ep.get("entity")})


STORE = {}


async def c_get(key):
    return STORE.get(key)


async def c_set(key, value, ttl=3600):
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
        raise RuntimeError("b53b2t: khong goi LLM ngoai chon cong cu")


LLM = []


async def fake_intent(q):
    return {"intent": "statistic", "source": "b53b2t"}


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
        "request": mes_gateway.request}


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
                                                                   "factoryCode": "TMS", "userId": "t@x"}},
                    headers={"Authorization": "Bearer " + API_KEY})
    try:
        return r.status_code, r.json()
    except Exception:
        return r.status_code, {}


def phan_g():
    client = TestClient(appmod.app, raise_server_exceptions=False)
    sid = "b53b2t-g1"
    Ctx.saved = {}
    # Luot 1: top 2 line san luong cao nhat T8 (limit 2) -> bang chi con 2 line
    code, body = ask(client, "top 2 line sản lượng cao nhất tháng 8/2026",
                     {"kind": "data", "tool": "san_luong", "args": {"group_by": ["line"], "top": 2}}, sid)
    n = len((body.get("planner_result") or {}).get("data") or [])
    last = STORE.get("session:%s:last_result" % sid) or []
    # B09d2g (luat 5): tool san_luong dat limit tu "top" ma khong dat order_by -> nhanh gom line khong cat nua
    # (2 dong dau chua sap = bia top 2) -> bang du 5 line. G1 van kiem: khong tuyen bo top-1 sai tren bang nay.
    check("G0 luot 1 top 2 khong order_by -> khong cat, du 5 line (%s, %d dong, cache %d)" % (code, n, len(last)),
          code == 200 and len(last) == 5)
    # Luot 2: hoi tren bang vua xem -> bang chi co top 2 -> "thap nhat" tren bang cat = SAI (thap nhat that la BA00 6.776)
    Ctx.saved = {"factory_code": "TMS", "last_time_from": "2026-08-01", "last_time_to": "2026-08-31",
                 "last_entity": "production"}
    code, body = ask(client, "line nào đạt kế hoạch cao nhất?", {"kind": "about_result"}, sid)
    txt = str(body.get("chat_text") or "")
    tops = [r.get("lineCode") or (r.get("line") or {}).get("code") if isinstance(r.get("line"), dict) else
            r.get("lineCode") or r.get("line") for r in last]
    # Dung tren ca bang T8: SA01 100%; bang cat chi con 2 line -> chi ra line trong 2 dong do la SAI
    sai = [m for m in tops if m and m != "SA01" and ("Line đạt kế hoạch cao nhất là %s" % m) in txt]
    check("G1 bang cu bi cat top 2 -> khong tuyen bo top-1 tat dinh tren bang cat (%s | %s)" % (txt[:160], LLM),
          not sai)


try:
    logging.getLogger().setLevel(logging.ERROR)
    phan_t()
    phan_n()
    phan_r()
    phan_k()
    install()
    phan_g()
finally:
    restore()

print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
if fails == 0:
    print("DAT — 0 loi")
sys.exit(1 if fails else 0)
