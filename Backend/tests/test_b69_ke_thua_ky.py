# -*- coding: utf-8 -*-
"""B69 — cau noi co tu chi thoi gian ma bo doc khong ra moc -> KHONG duoc im lang lay ky cu cua phien.

Luat cung chu SP: hoi lai khi thieu du kien; so luon tu du lieu. Truoc B69 "hqua line A" (phien dang xem T9)
-> time_expressions.find() khong doc "hqua" -> ke thua T9 -> tra so T9 cho cau hoi hom qua.

A. co_tu_chi_ky (don vi): vi/en/ko, co dau / khong dau, hoa thuong, ranh gioi tu, ca KHONG duoc khop.
B. /analyze (TestClient, LLM/MES gia), phien co ky 2026-09-01..30 FAC01 production. Moi cau chay 2 duong:
   Groq.plan = ke hoach data (tool_selector) va Groq.plan = None (semantic_resolver).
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
from app.ai import groq_keys, llm_router, synthesis  # noqa: E402
from app.cache import redis_cache  # noqa: E402
from app.planner import time_expressions  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402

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
    plan = None
    asked = []

    @staticmethod
    async def chat_async(payload, timeout):
        msgs = payload.get("messages") or []
        if msgs and "CONG CU:" in str(msgs[0].get("content")) and Groq.plan is not None:
            Groq.asked.append(str(msgs[-1].get("content")))
            return {"choices": [{"message": {"content": json.dumps(Groq.plan)}}]}
        raise RuntimeError("b69: khong goi LLM ngoai chon cong cu")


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
SID = "b69-phien"
KEY = "cho_ky:" + SID
OLD = ("2026-09-01", "2026-09-30")
SV = {"last_time_from": OLD[0], "last_time_to": OLD[1], "factory_code": "FAC01", "last_entity": "production",
      "last_group_by": ["line"]}
# so dac trung cua bang cu: thay trong chat_text = da tra loi tu bang cu
SO_CU = 777123
BANG_CU = [{"line": "LA01", "totalActualQty": SO_CU}, {"line": "LB02", "totalActualQty": 5150}]

P_SL = {"kind": "data", "tool": "san_luong", "args": {"group_by": ["line"]}}
P_LOI = {"kind": "data", "tool": "loi", "args": {"group_by": ["line"]}}
P_QA = {"kind": "about_result"}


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


# Cau co tu chi thoi gian ma find() KHONG doc duoc
CAU_KHONG_DOC = [
    # B65-8b: "hqua", "hôm wa", "tuần trc" nay find() đọc được → chuyển sang CAU_DOC_DUOC; ở đây dùng "hum qua"/"hôm trước"
    ("hum qua line A", P_SL), ("sl hnay", P_SL), ("hôm trước lỗi thế nào", P_LOI),  # B65-8g (S1): "sáng nay" = cả ngày hôm nay, find() đọc được → bỏ khỏi đây
    ("this morning output", P_SL), ("còn DJVN hum qua", P_SL), ("tại sao hum qua line A lỗi nhiều", P_LOI),
    ("hôm trước sản lượng", P_SL), ("bữa qua lỗi bao nhiêu", P_LOI), ("tối qua line A", P_SL), ("HUM QUA line A", P_SL),
    ("sản lượng gần đây", P_SL), ("dạo này lỗi thế nào", P_LOI), ("recently output by line", P_SL),
    ("최근 생산량", P_SL),
]
# Cau co tu chi thoi gian find() doc duoc -> ky dung, khong bao gio ky cu
CAU_DOC_DUOC = [("어제 생산량", P_SL, "yesterday"), ("지난주 불량", P_LOI, "last_week"),
                ("còn TMS tuần trước", P_SL, "last_week"), ("Yesterday output by line", P_SL, "yesterday"),
                ("hom qua line A", P_SL, "yesterday"), ("tuan truoc loi the nao", P_LOI, "last_week"),
                # B65-8b: viet tat / sai chinh ta nay doc duoc
                ("hqua line A", P_SL, "yesterday"), ("tuần trc lỗi thế nào", P_LOI, "last_week"),
                ("còn DJVN hqua", P_SL, "yesterday"), ("hôm wa sản lượng", P_SL, "yesterday"),
                ("HQUA line A", P_SL, "yesterday")]   # "tại sao hqua line A lỗi nhiều" → hỏi sâu line (hoi_sau_line), không vào B3


def phan_b():
    for text, plan in CAU_KHONG_DOC:
        for ten, p in (("plan", plan), ("none", None)):
            code, body = ask(text, p)
            m = _mo_ta(code, body)
            check("B1 %r [%s] khong goi MES ky cu (%s)" % (text, ten, m), not goi_ky_cu())
            check("B1 %r [%s] khong tra bang cu (%s)" % (text, ten, m), not tra_bang_cu(body))
            check("B1 %r [%s] hoi ky (%s)" % (text, ten, m),
                  code == 200 and (body.get("intent") or {}).get("source") == "period" and not MES)
    # about_result: "hum qua line nao cao nhat" — bo chon noi about_result va CO bang cu
    for ten, p in (("plan", P_QA), ("none", None)):
        code, body = ask("hum qua line nào cao nhất", p)
        m = _mo_ta(code, body)
        check("B2 about_result hum qua [%s] khong tra bang cu (%s)" % (ten, m), not tra_bang_cu(body))
        check("B2 about_result hum qua [%s] khong goi MES ky cu (%s)" % (ten, m), not goi_ky_cu())
        check("B2 about_result hum qua [%s] hoi ky (%s)" % (ten, m),
              code == 200 and (body.get("intent") or {}).get("source") == "period")
    for text, plan, key in CAU_DOC_DUOC:
        p_ = time_expressions.find(text)
        for ten, p in (("plan", plan), ("none", None)):
            code, body = ask(text, p)
            m = _mo_ta(code, body)
            check("B3 %r [%s] khong goi MES ky cu (%s)" % (text, ten, m), not goi_ky_cu())
            # lop: hoi lai HOAC dung ky find() doc ra
            hoi = (body.get("intent") or {}).get("source") == "period"
            dung = bool(MES) and all(_ky_mes(c) == (p_["from"], p_["to"]) for c in MES)
            check("B3 %r [%s] hoi lai hoac dung ky %s (%s)" % (text, ten, key, m),
                  code == 200 and p_ and p_.get("key") == key and (hoi or dung))
    # "còn TMS tuần trước" -> FAC01
    code, body = ask("còn TMS tuần trước", P_SL, saved=dict(SV, factory_code="DJVN1"), factory="DJVN")
    check("B4 còn TMS tuần trước -> FAC01 (%s)" % _mo_ta(code, body),
          MES and all(_nha_may_mes(c) == "FAC01" for c in MES))
    # ky tuong lai (ca bien 3): doc duoc hay khong cung khong bao gio la ky cu (B65-8 lo phan "chua toi")
    for text in ("sản lượng tuần sau", "ngày mai line A", "kế hoạch tháng tới", "next week output"):
        for ten, p in (("plan", P_SL), ("none", None)):
            code, body = ask(text, p)
            check("B5 tuong lai %r [%s] khong ky cu (%s)" % (text, ten, _mo_ta(code, body)),
                  code == 200 and not goi_ky_cu() and not tra_bang_cu(body))


def phan_c():
    # cau khong co tu thoi gian -> ke thua ky cu nhu truoc
    # Duong plan=None (bo chon + rewriter khong dung duoc) co hanh vi rieng tu truoc B69 (POST khong ky, mac dinh
    # thang hien tai cho "theo ngay") — B69 khong doi duong do; o day chi khoa: KHONG bi B69 chuyen thanh hoi ky.
    for text, plan in (("theo line đi", P_SL), ("sản lượng theo ngày", P_SL), ("ca sáng sản lượng", P_SL),
                       ("주별 생산량", P_SL), ("còn DJVN thì sao", P_SL)):
        code, body = ask(text, plan)
        m = _mo_ta(code, body)
        if text.startswith("ca "):
            # B70a (H59): cau neu ca chua loc duoc theo khung ca -> hoi lai, khong tra so ca ky (va khong hoi ky)
            check("C1 %r [plan] B70a hoi lai ca, khong goi MES (%s)" % (text, m),
                  code == 200 and (body.get("intent") or {}).get("source") == "ca_chua_tach" and not MES)
        else:
            check("C1 %r [plan] ke thua ky cu (%s)" % (text, m),
                  code == 200 and MES and all(_ky_mes(c) == OLD for c in MES))
        code, body = ask(text, None)
        check("C1 %r [none] khong bi hoi ky (%s)" % (text, _mo_ta(code, body)),
              code == 200 and (body.get("intent") or {}).get("source") != "period")
    # doi nha may khong doi ky
    code, body = ask("còn DJVN thì sao", P_SL)
    check("C2 còn DJVN -> DJVN1 + ky cu (%s)" % _mo_ta(code, body),
          MES and all(_nha_may_mes(c) == "DJVN1" and _ky_mes(c) == OLD for c in MES))
    code, body = ask("còn TMS thì sao", P_SL, saved=dict(SV, factory_code="DJVN1"), factory="DJVN")
    check("C2 còn TMS -> FAC01 + ky cu (%s)" % _mo_ta(code, body),
          MES and all(_nha_may_mes(c) == "FAC01" and _ky_mes(c) == OLD for c in MES))
    # "bang vua nay" -> dung bang cu (khong hoi ky, khong goi MES)
    code, body = ask("bảng vừa nãy line nào cao nhất", P_QA)
    check("C3 bảng vừa nãy -> bang cu (%s)" % _mo_ta(code, body),
          code == 200 and not MES and (body.get("intent") or {}).get("source") != "period")
    # "nay" dung mot minh: find() doc la hom nay -> khong bao gio ky cu
    code, body = ask("nay", P_SL)
    check("C4 'nay' khong goi MES ky cu (%s)" % _mo_ta(code, body), not goi_ky_cu())
    # chat co tu thoi gian khong bi chan
    code, body = ask("hôm nay bạn khỏe không", {"kind": "chat"})
    check("C5 chat 'hôm nay bạn khỏe không' khong hoi ky (%s)" % _mo_ta(code, body),
          code == 200 and (body.get("intent") or {}).get("source") != "period" and not MES)
    code, body = ask("hum qua bạn khỏe không", {"kind": "chat"})
    check("C5b chat 'hum qua bạn khỏe không' khong hoi ky (%s)" % _mo_ta(code, body),
          code == 200 and (body.get("intent") or {}).get("source") != "period" and not MES)
    # phien chua co ky -> van hoi nhu cu
    for text in ("sản lượng theo line", "hum qua line A"):
        code, body = ask(text, P_SL, saved={}, bang=False)
        check("C6 phien chua ky %r -> hoi ky (%s)" % (text, _mo_ta(code, body)),
              code == 200 and body.get("needs_period") is True and not MES)
    # chuoi la: rong / rat dai / emoji -> khong 500, khong ky cu khi co tu thoi gian
    for text in ("", "🙂🙂🙂", "line A " * 300 + "hum qua", "hum qua 🙂"):
        code, body = ask(text, P_SL)
        check("C7 chuoi la %r khong 500 (%s)" % (text[:20], code), code != 500)
        if "hum qua" in text:
            check("C7 chuoi la %r khong ky cu (%s)" % (text[:20], _mo_ta(code, body)), not goi_ky_cu())


def phan_d():
    # Hoi lai -> luu cau cho; luot 2 chi co ky -> ghep, goi MES ky hom qua
    FC.store.pop(KEY, None)
    code, body = ask("hum qua line A", P_SL)
    check("D1 hoi ky + luu cau cho (%s / %s)" % (_mo_ta(code, body), FC.store.get(KEY)),
          body.get("needs_period") is True and FC.store.get(KEY) == "hum qua line A")
    hq = time_expressions.find("hôm qua")
    code, body = ask("hôm qua", P_SL)
    check("D2 luot 2 ghep cau: LLM nhan cau ghep (%s)" % Groq.asked,
          Groq.asked and "hum qua line A hôm qua" in Groq.asked[0])
    check("D2 luot 2 goi MES ky hom qua (%s)" % _mo_ta(code, body),
          MES and all(_ky_mes(c) == (hq["from"], hq["to"]) for c in MES))


# ============================================================================ E. dot bien
def phan_e():
    if co_tu_chi_ky is None:
        return
    real = appmod.co_tu_chi_ky
    try:
        # bo dieu kien o _needs_period_question (va cong about_result) -> B1 hong
        appmod.co_tu_chi_ky = lambda t: False
        ask("hum qua line A", P_SL)
        bat = bool(goi_ky_cu())
    finally:
        appmod.co_tu_chi_ky = real
    check("E1 dot bien (bo co_tu_chi_ky o cong hoi ky) bi phat hien", bat)
    real_cong = appmod._chan_bang_cu_vi_tu_ky
    try:
        appmod._chan_bang_cu_vi_tu_ky = lambda t: False
        _c, body = ask("hum qua line nào cao nhất", P_QA)
        bat = tra_bang_cu(body)
    finally:
        appmod._chan_bang_cu_vi_tu_ky = real_cong
    check("E2 dot bien (bo dieu kien o cong about_result) bi phat hien", bat)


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
if fails == 0:
    print("DAT — 0 loi")
sys.exit(1 if fails else 0)
