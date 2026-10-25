# -*- coding: utf-8 -*-
"""B10s2b2b — ky mo ra so MES API khi co TRA_KHO_CHAT bat (chon lai cong cu MOT lan voi tra_kho an).

(a) tool_selector: ContextVar an tra_kho (bat / tat / reset), khong ro sang task song song; co tat van an.
(b) tool_selector.select: khoa cache khac khi an; ke hoach tra_kho da nho khong tra lai khi an.
(c) tra_kho_llm: han_thang bat buoc (thieu -> TypeError), prompt co thang dong cuoi + mau loc ky.
(d) tra_kho_service: ky vat moc -> ghi chu goi y tach ky; ky mo han khong goi y.
(e) POST /analyze (TestClient; MES / Groq / kho gia): thang nay / hom nay / tuan nay / vat moc -> chon lai ra API ->
    bang so API + ghi chu, 0 so kho; chon lai ra tra_kho / chat / None / LLM loi -> duong cu + ghi chu, khong bang;
    lan 2 van TraKhoVeDuongCu -> khong lap; loi la lan 2 -> duong cu; MesAuthError lan 2 -> bao quyen; ky dong / ky
    khong ro / thieu ky / co tat -> khong chon lai; hai nha may; ContextVar khong ro qua request sau; dot bien reset.
Chay:  python tests/test_tra_kho_ky_mo_api.py   (tu thu muc Backend). 0 Groq / MES / sun_dw / Redis / DB.
"""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import contextlib
import asyncio
import inspect
import io
import json
import logging
import os
import sys
from datetime import date, datetime, timedelta, timezone

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

PROD_TMS = "http://172.17.0.1:19083"
PROD_DJVN = "http://172.17.0.1:19084"
BASES = {"TMS": PROD_TMS, "FAC01_PROD": PROD_TMS, "DJVN": PROD_DJVN, "DJVN1_PROD": PROD_DJVN,
         "FAC01": "http://113.test:9082", "DJVN1": "http://113.test:9083"}
USER_TOK = "tokB10s2b2b-Nguoi-Hoi-77cd"
API_KEY = "khoa-thu-b10s2b2b"
ENV = {
    "BACKEND": "groq", "API_KEYS": API_KEY, "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true",
    "DW_READ_ENABLED": "true", "DW_READ_DSN": "postgresql://sun_reader@sun_dw:5432/sun_core",
    "DW_READER_PASSWORD": "Pw!b10s2b2b#x", "MES_FACTORY_BASE_URLS": json.dumps(BASES),
    "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
    "EXTERNAL_API_TOKEN": "tokB10s2b2b-DichVu",
    "DATABASE_ENABLED": "false", "DATABASE_URL": "postgresql://b10s2b2b:x@127.0.0.1:1/khong_co",
}
POP = ("DW_READ_TIMEOUT_S", "MES_FACTORY_DEFAULT_PARAMS", "MES_API_TOKEN", "OEE_API_TOKEN", "TRA_KHO_CHAT",
       "MES_FACTORY_API_CODES")
os.environ.update(ENV)
for _k in POP:
    os.environ.pop(_k, None)

from fastapi.testclient import TestClient  # noqa: E402

from app import app as appmod  # noqa: E402
from app import history  # noqa: E402
from app.adapters import dw_reader, mes_gateway  # noqa: E402
from app.adapters import supply_service as ss  # noqa: E402
from app.adapters import tra_kho_llm  # noqa: E402
from app.adapters import tra_kho_service as tks  # noqa: E402
from app.adapters.errors import MesAuthError  # noqa: E402
from app.adapters.tra_kho_service import TraKhoVeDuongCu  # noqa: E402
from app.ai import groq_keys, llm_router, synthesis  # noqa: E402
from app.cache import redis_cache  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402

fails = 0
total = 0


# BAI 54 v3 — ly do khai o file nay: (d) vat moc goi thang tra_kho_service.chay(plan) (token trong plan), khong qua /analyze; ca /analyze KHONG khai (di cua vao that)
def _dich_vu(ly_do):
    """BAI 54 v3: goi THANG adapter / Planner (khong qua cua vao yeu cau /analyze) phai KHAI che do chay; plan khong
    token -> token dich vu TUONG MINH (truoc: lui im lang khi chua khai). Cay cu chua co auth_plan.dich_vu -> khong khai."""
    try:
        from app.adapters import auth_plan as _ap
    except ImportError:  # cay rat cu (truoc B62x) chua co auth_plan
        return contextlib.nullcontext()
    f = getattr(_ap, "dich_vu", None)
    return f("kiem_thu: " + ly_do) if f else contextlib.nullcontext()


def _chay_dich_vu(coro):
    """asyncio.run trong khai dich vu (asyncio.run chep ngu canh luc goi -> moi luot MES ben trong thay khai bao)."""
    with _dich_vu(os.path.basename(__file__) + ": goi thang adapter"):
        return asyncio.run(coro)


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def co(on):
    if on is None:
        os.environ.pop("TRA_KHO_CHAT", None)
    else:
        os.environ["TRA_KHO_CHAT"] = on


def ten_cong_cu():
    return [t["name"] for t in ts.tools()]


# ============================================================================ (a) ContextVar
def contextvar_cases():
    co("1")
    try:
        check("co bat, chua an: co tra_kho", "tra_kho" in ten_cong_cu())
        tok = ts.an_tra_kho(True)
        try:
            check("an: khong tra_kho trong tools()", "tra_kho" not in ten_cong_cu())
            check("an: tool_by_name(tra_kho) None", ts.tool_by_name("tra_kho") is None)
            check("an: prompt chon cong cu khong nhac tra_kho",
                  "- tra_kho:" not in ts._build_messages("x", {}, "vi")[0]["content"])
            check("an: cong cu khac van du (san_luong)", ts.tool_by_name("san_luong") is not None)
        finally:
            ts.bo_an_tra_kho(tok)
        check("reset: tra_kho tro lai", "tra_kho" in ten_cong_cu())
        tok = ts.an_tra_kho(False)
        try:
            check("an_tra_kho(False): van co tra_kho", "tra_kho" in ten_cong_cu())
        finally:
            ts.bo_an_tra_kho(tok)
        co(None)
        tok = ts.an_tra_kho(True)
        try:
            check("co tat + an: khong tra_kho", "tra_kho" not in ten_cong_cu())
        finally:
            ts.bo_an_tra_kho(tok)
        check("co tat sau reset: van khong tra_kho", "tra_kho" not in ten_cong_cu())
        co("1")

        # Hai request song song tren cung event loop: request A an tra_kho, request B (dang chay xen) phai thay
        thay = {}

        async def req_a(ev_a, ev_b):
            tok_a = ts.an_tra_kho(True)
            try:
                ev_a.set()
                await ev_b.wait()
                thay["a"] = "tra_kho" in ten_cong_cu()
            finally:
                ts.bo_an_tra_kho(tok_a)

        async def req_b(ev_a, ev_b):
            await ev_a.wait()
            thay["b"] = "tra_kho" in ten_cong_cu()
            ev_b.set()

        async def main():
            ev_a, ev_b = asyncio.Event(), asyncio.Event()
            await asyncio.gather(req_a(ev_a, ev_b), req_b(ev_a, ev_b))
            thay["sau"] = "tra_kho" in ten_cong_cu()

        asyncio.run(main())
        check("song song: A dang an thi A khong thay tra_kho (%s)" % thay, thay.get("a") is False)
        check("song song: B chay xen van thay tra_kho (%s)" % thay, thay.get("b") is True)
        check("song song: sau ca hai, context goc thay tra_kho (%s)" % thay, thay.get("sau") is True)
    finally:
        co(None)


# ============================================================================ (b) cache select
class FakeCache:
    def __init__(self):
        self.d = {}
        self.get_keys = []

    async def get(self, k):
        self.get_keys.append(k)
        return self.d.get(k)

    async def set(self, k, v, ttl=0):
        self.d[k] = v

    async def get_last_result(self, sid):
        return None


class Groq:
    """LLM gia: chi tra loi bo dinh tuyen. Thay tra_kho trong prompt -> chon tra_kho; khong thay -> Groq.lan2."""
    router = []       # moi luot dinh tuyen: True = prompt co tra_kho
    lan2 = "san_luong"

    @classmethod
    def reset(cls, lan2="san_luong"):
        cls.router, cls.lan2 = [], lan2

    @staticmethod
    async def chat_async(payload, timeout):
        sys_msg = str(((payload.get("messages") or [{}])[0]).get("content") or "")
        if "bo dinh tuyen" not in sys_msg:
            raise RuntimeError("b10s2b2b: chi duoc goi LLM chon cong cu")
        co_tk = "- tra_kho:" in sys_msg
        Groq.router.append(co_tk)
        if co_tk:
            obj = {"kind": "data", "tool": "tra_kho", "args": {}}
        elif Groq.lan2 == "loi":
            raise RuntimeError("429 gia")
        elif Groq.lan2 == "rong":
            return {"choices": [{"message": {"content": "khong phai json"}}]}
        elif Groq.lan2 == "chat":
            obj = {"kind": "chat"}
        else:
            obj = {"kind": "data", "tool": Groq.lan2, "args": {}}
        return {"choices": [{"message": {"content": json.dumps(obj)}}]}


def select_cache_cases():
    cache = FakeCache()
    real = (redis_cache.cache, groq_keys.has_keys, groq_keys.chat_async, ts.ENABLED)
    redis_cache.cache = cache
    groq_keys.has_keys = lambda: True
    groq_keys.chat_async = Groq.chat_async
    ts.ENABLED = True
    co("1")
    q = "Tháng 8/2026 mỗi ca quét bao nhiêu lượt?"
    ctx = {"factory_code": "TMS"}
    try:
        Groq.reset()
        p1 = asyncio.run(ts.select(q, ctx, "vi"))
        check("select khong an -> tra_kho (%s)" % p1, (p1 or {}).get("tool") == "tra_kho")
        p1b = asyncio.run(ts.select(q, ctx, "vi"))
        check("select khong an lan 2 -> lay cache, 0 LLM them (%s)" % Groq.router,
              (p1b or {}).get("tool") == "tra_kho" and len(Groq.router) == 1)
        k_thuong = cache.get_keys[-1]
        tok = ts.an_tra_kho(True)
        try:
            p2 = asyncio.run(ts.select(q, ctx, "vi"))
            k_an = cache.get_keys[-1]
        finally:
            ts.bo_an_tra_kho(tok)
        check("an: khoa cache khac khoa thuong", k_an != k_thuong)
        check("an: goi LLM lai voi prompt khong tra_kho (%s)" % Groq.router, Groq.router[-1] is False
              and len(Groq.router) == 2)
        check("an: khong tra lai ke hoach tra_kho da nho (%s)" % p2, (p2 or {}).get("tool") == "san_luong")
        # Ke hoach tra_kho nam san o khoa an (vd ghi tu ban cu / dua vao tay) -> van bo qua, goi LLM
        cache.d[k_an] = {"kind": "data", "tool": "tra_kho", "entity": "warehouse_query", "args": {}}
        tok = ts.an_tra_kho(True)
        try:
            p3 = asyncio.run(ts.select(q, ctx, "vi"))
        finally:
            ts.bo_an_tra_kho(tok)
        check("an: cache chua tra_kho o khoa an -> bo qua, goi LLM (%s %s)" % (p3, Groq.router),
              (p3 or {}).get("tool") == "san_luong" and len(Groq.router) == 3)
        cache.d[k_an] = {"kind": "data", "tool": " TRA_KHO ", "args": {}}
        tok = ts.an_tra_kho(True)
        try:
            p4 = asyncio.run(ts.select(q, ctx, "vi"))
        finally:
            ts.bo_an_tra_kho(tok)
        check("an: cache ' TRA_KHO ' (hoa / khoang trang) cung bo qua (%s)" % p4,
              (p4 or {}).get("tool") == "san_luong")
        # Khong an: cache tra_kho van dung (hanh vi cu khong doi)
        p5 = asyncio.run(ts.select(q, ctx, "vi"))
        check("khong an sau do: cache tra_kho van dung", (p5 or {}).get("tool") == "tra_kho")
    finally:
        redis_cache.cache, groq_keys.has_keys, groq_keys.chat_async, ts.ENABLED = real
        co(None)


# ============================================================================ (c) tra_kho_llm
def llm_cases():
    sig = inspect.signature(tra_kho_llm.sinh_va_chay)
    check("sinh_va_chay: han_thang khong co mac dinh",
          sig.parameters["han_thang"].default is inspect.Parameter.empty)
    check("khong con _CHUA_KIEM", not hasattr(tra_kho_llm, "_CHUA_KIEM"))
    try:
        asyncio.run(tra_kho_llm.sinh_va_chay("Tồn kho tháng 8/2026?", "FAC01"))
        loi = None
    except TypeError as e:
        loi = str(e)
    check("thieu han_thang -> TypeError (%s)" % loi, loi is not None and "han_thang" in loi)
    for han in (None, "", "2026-9", "2026-13", 202609, "x"):
        r = asyncio.run(tra_kho_llm.sinh_va_chay("Tồn kho tháng 8/2026?", "FAC01", han, "2026-08-01", "2026-08-31"))
        check("han %r -> vuot_ky, 0 LLM (%s)" % (han, r), not r.get("ok") and r.get("vuot_ky") is True
              and r.get("so_lan_goi_llm") == 0)
    for han, cuoi in (("2026-09", "2026-09-30"), ("2026-12", "2026-12-31"), ("2028-02", "2028-02-29"),
                      ("2026-02", "2026-02-28"), ("2026-01", "2026-01-31")):
        u = tra_kho_llm._build_messages("q", "FAC01", None, "2026-10-10", han)[1]["content"]
        check("prompt han %s: thang dong + date <= '%s' + month = '%s' (%s)" % (han, cuoi, han, u[-160:]),
              "hết tháng %s" % han in u and "date <= '%s'" % cuoi in u and "month = '%s'" % han in u
              and "AND" in u and "không OR/NOT/<>" in u)
    for han in (None, "", "2026-13", "x"):
        u = tra_kho_llm._build_messages("q", "FAC01", None, "2026-10-10", han)[1]["content"]
        check("prompt han %r -> khong them dong goi y" % han, "Kho có số tới" not in u)
    m = tra_kho_llm._build_messages("q", "DJVN1", ("SELECT 1", "ly do"), "2026-10-10", "2026-09")
    check("prompt han + sua: van 4 luot, goi y o luot user dau",
          [x["role"] for x in m] == ["system", "user", "assistant", "user"] and "2026-09-30" in m[1]["content"])
    # sinh_va_chay chuyen han vao prompt (LLM gia ghi lai payload)
    da = []

    async def llm(payload, timeout):
        da.append(payload)
        return {"choices": [{"message": {"content": json.dumps({"sql": "", "hoi_lai": "Bạn muốn kỳ nào?"})}}]}

    real = (groq_keys.has_keys, groq_keys.chat_async, tra_kho_llm._cache_get)

    async def khong_cache(k):
        return None
    groq_keys.has_keys, groq_keys.chat_async, tra_kho_llm._cache_get = (lambda: True), llm, khong_cache
    try:
        asyncio.run(tra_kho_llm.sinh_va_chay("Tồn kho tháng 8/2026?", "FAC01", "2026-09", "2026-08-01", "2026-08-31"))
    finally:
        groq_keys.has_keys, groq_keys.chat_async, tra_kho_llm._cache_get = real
    check("sinh_va_chay dua han vao prompt (%d luot)" % len(da),
          len(da) == 1 and "2026-09-30" in da[0]["messages"][1]["content"])


# ============================================================================ (d) ghi chu vat moc
def vat_moc_cases():
    now = datetime(2026, 10, 10, 10, 0, tzinfo=timezone(timedelta(hours=7)))
    real = (dw_reader.enabled, dw_reader.snapshot_date, ss.get_supply_service, tks._bay_gio)

    class Svc:
        async def _token_ok(self, f, t, m):
            return True

    async def snap(code):
        return date(2026, 10, 1)
    dw_reader.enabled, dw_reader.snapshot_date = (lambda: True), snap
    ss.get_supply_service, tks._bay_gio = (lambda: Svc()), (lambda: now)
    co("1")
    try:
        def chay(d0, d1):
            plan = {"filters": {"factoryCode": "TMS", "from": d0, "to": d1}, "auth": {"mes_token": USER_TOK},
                    "raw_query": "q"}
            try:
                _chay_dich_vu(tks.chay(plan))
            except TraKhoVeDuongCu as e:
                return e
            return None
        e = chay("2026-09-01", "2026-10-10")
        check("vat moc 9->10: ky_mo + goi y tach ky (%s)" % (e and e.vi),
              e is not None and e.ly_do == "ky_mo" and "hỏi tách" in e.vi and "09/2026" in e.vi
              and "ask separately" in e.en)
        e = chay("2026-10-01", "2026-10-10")
        check("thang mo han: ky_mo, khong goi y tach (%s)" % (e and e.vi),
              e is not None and e.ly_do == "ky_mo" and "hỏi tách" not in e.vi and "ask separately" not in e.en)
        e = chay("2026-09-30", "2026-10-01")
        check("vat moc 2 ngay qua mot thang: goi y tach", e is not None and "hỏi tách" in e.vi)
        e = chay("2025-12-01", "2026-10-10")
        check("vat moc giao nam: goi y tach", e is not None and "hỏi tách" in e.vi)
        e = chay("2026-11-01", "2026-11-30")
        check("ky tuong lai han: khong goi y tach", e is not None and "hỏi tách" not in e.vi)
        e = chay("2026-09-01", "2026-09-30")
        check("thang dong: khong TraKhoVeDuongCu (di tiep sinh_va_chay)", e is None)
    except Exception as ex:  # noqa: BLE001 — thang dong di tiep toi sinh_va_chay that (khong Groq) -> TraKhoTraLoi
        check("vat moc: khong nem la (%s)" % type(ex).__name__, type(ex).__name__ == "TraKhoTraLoi")
    finally:
        dw_reader.enabled, dw_reader.snapshot_date, ss.get_supply_service, tks._bay_gio = real
        co(None)


# ============================================================================ (e) /analyze
VN = timezone(timedelta(hours=7))
HOM_NAY = datetime.now(VN).date()
# Ban sao kho = ngay 1 thang nay -> thang truoc dong, thang nay mo (khong phu thuoc ngay chay test)
SNAP = HOM_NAY.replace(day=1)
_TT = SNAP - timedelta(days=1)  # mot ngay thang truoc
THANG_TRUOC = "tháng %d/%d" % (_TT.month, _TT.year)
THANG_NAY = "tháng %d/%d" % (HOM_NAY.month, HOM_NAY.year)
SO_KHO = {"FAC01": "111.5", "DJVN1": "222.5"}
SO_API = {"TMS": 4321, "DJVN": 8765}


class Gia:
    sinh_calls = []
    sinh_kq = None
    api_calls = []
    api_kq = None      # None -> dong mau; Exception -> nem
    snap = SNAP


async def fake_sinh(cau, factory, **kw):
    Gia.sinh_calls.append((cau, factory, kw.get("han_thang")))
    if Gia.sinh_kq is not None:
        return dict(Gia.sinh_kq)
    return {"ok": True, "sql": "SELECT ...", "cot": ["scope", "ton"], "dong": [["warehouse", SO_KHO[factory]]],
            "so_dong": 1, "bang": ["core.fact_stock_month"], "co_the_bi_cat": False, "giai_thich": "Tồn chốt kỳ",
            "so_lan_goi_llm": 1, "lan_sua": 0, "tu_cache": False}


async def fake_snap(code):
    if isinstance(Gia.snap, BaseException):
        raise Gia.snap
    return Gia.snap


class Svc:
    async def _token_ok(self, f, t, m):
        return True


REAL_EXEC = appmod.planner.data_adapter.execute


async def fake_exec(plan):
    """tra_kho -> dich vu that (cong ky that); cong cu API -> ghi lai + tra dong mau (khong MES that)."""
    if str(plan.get("adapter") or "").lower() == "tra_kho":
        return await REAL_EXEC(plan)
    f = plan.get("filters") or {}
    Gia.api_calls.append({"adapter": plan.get("adapter"), "entity": plan.get("entity"),
                          "factoryCode": f.get("factoryCode"), "from": f.get("from"), "to": f.get("to")})
    if isinstance(Gia.api_kq, BaseException):
        raise Gia.api_kq
    if isinstance(Gia.api_kq, list):
        return list(Gia.api_kq)
    fc = str(f.get("factoryCode") or "")
    # Dong tho dang /productionOrder/search: planner tu cong theo template (sum(actualQty)...)
    return [{"line": {"code": "L01", "name": "L01"}, "lineCode": "L01", "planQty": 9000,
             "actualQty": SO_API.get(fc, -1), "defectQty": 0, "tactTime": 30, "prodStatus": {"code": "RUN"},
             "process": {"code": "P1"}}]


async def fake_request(method, url, **kw):
    raise RuntimeError("b10s2b2b: khong duoc goi MES that (%s)" % url)


class Ctx:
    async def get_or_create_conversation(self, **kw):
        return None

    async def save_message(self, **kw):
        return None

    async def get_context(self, session_id):
        return {}

    async def update_context(self, *a, **kw):
        return None

    async def merge_context_with_request(self, session_id, request):
        return request

    async def extract_and_save_context(self, *a, **kw):
        return None


async def fake_intent(query):
    return {"intent": "statistic", "source": "b10s2b2b"}


async def fake_record(**kw):
    return None


async def fake_analysis(**kw):
    return "nhan xet gia"


def fake_route(messages, *a, **kw):
    return "TRA LOI GIA"


REAL_E = {
    "request": mes_gateway.request, "has_keys": groq_keys.has_keys, "chat_async": groq_keys.chat_async,
    "ENABLED": ts.ENABLED, "parse": appmod.intent_parser.parse, "analysis": synthesis.generate_analysis,
    "ctx": appmod.context_manager, "record": history.record_exchange, "route": llm_router.route_llm,
    "sinh": tra_kho_llm.sinh_va_chay, "snap": dw_reader.snapshot_date, "enabled": dw_reader.enabled,
    "svc": ss.get_supply_service, "exec": appmod.planner.data_adapter.execute,
}


def install_e():
    mes_gateway.request = fake_request
    groq_keys.has_keys = lambda: True
    groq_keys.chat_async = Groq.chat_async
    ts.ENABLED = True
    appmod.intent_parser.parse = fake_intent
    synthesis.generate_analysis = fake_analysis
    appmod.context_manager = Ctx()
    history.record_exchange = fake_record
    llm_router.route_llm = fake_route
    tra_kho_llm.sinh_va_chay = fake_sinh
    dw_reader.snapshot_date = fake_snap
    dw_reader.enabled = lambda: True
    ss.get_supply_service = lambda: Svc()
    appmod.planner.data_adapter.execute = fake_exec


def restore_e():
    mes_gateway.request = REAL_E["request"]
    groq_keys.has_keys = REAL_E["has_keys"]
    groq_keys.chat_async = REAL_E["chat_async"]
    ts.ENABLED = REAL_E["ENABLED"]
    appmod.intent_parser.parse = REAL_E["parse"]
    synthesis.generate_analysis = REAL_E["analysis"]
    appmod.context_manager = REAL_E["ctx"]
    history.record_exchange = REAL_E["record"]
    llm_router.route_llm = REAL_E["route"]
    tra_kho_llm.sinh_va_chay = REAL_E["sinh"]
    dw_reader.snapshot_date = REAL_E["snap"]
    dw_reader.enabled = REAL_E["enabled"]
    ss.get_supply_service = REAL_E["svc"]
    appmod.planner.data_adapter.execute = REAL_E["exec"]


client = TestClient(appmod.app, raise_server_exceptions=False)
GHI_CHU_API = "số lấy trực tiếp từ MES (không lấy từ kho)"
# Cau phai co tu khoa du lieu ("thong ke"): "Thang nay moi ca quet bao nhieu luot?" bi cong tro chuyen chan truoc
# lop chon cong cu (co tu truoc B10s2b2b, khong lien quan tra_kho)
Q = "Thống kê số lượt quét mỗi ca %s"


def ask(cau, factory="TMS", flag="1", lan2="san_luong", api_kq=None, sinh_kq=None, snap=SNAP):
    co(flag)
    Groq.reset(lan2)
    Gia.sinh_calls, Gia.sinh_kq, Gia.api_calls, Gia.api_kq, Gia.snap = [], sinh_kq, [], api_kq, snap
    ctx = {"locale": "vi", "session_id": "b10s2b2b", "factoryCode": factory, "mesToken": USER_TOK}
    r = goi_analyze(client, "/analyze", json={"input": cau, "context": ctx}, headers={"Authorization": "Bearer " + API_KEY})
    try:
        body = r.json()
    except Exception:
        body = {}
    return r.status_code, body


def tables(body):
    return [b for b in (body.get("blocks") or []) if b.get("type") == "table"]


def nguon(body):
    return (body.get("intent") or {}).get("source")


def chua_so_kho(body):
    s = json.dumps(body, ensure_ascii=False)
    return any(v in s for v in SO_KHO.values())


def ky_mo_ra_api():
    for ky in (Q % "tháng này", Q % "hôm nay", Q % "tuần này", Q % ("từ %s đến %s" % (THANG_TRUOC, THANG_NAY))):
        for fac, ma_kho in (("TMS", "FAC01"), ("DJVN", "DJVN1")):
            ten = "%s | %s" % (ky[:28], fac)
            code, body = ask(ky, factory=fac)
            s = json.dumps(body, ensure_ascii=False)
            check("%s: HTTP 200 (%s)" % (ten, code), code == 200)
            check("%s: 2 luot dinh tuyen, lan 1 co tra_kho, lan 2 an (%s)" % (ten, Groq.router),
                  Groq.router == [True, False])
            check("%s: 0 sinh_va_chay (ky mo khong viet SQL kho) (%s)" % (ten, Gia.sinh_calls), not Gia.sinh_calls)
            check("%s: 1 lan goi API dung nha may (%s)" % (ten, Gia.api_calls),
                  len(Gia.api_calls) == 1 and Gia.api_calls[0]["factoryCode"] == fac)
            check("%s: bang co so API %s (%s)" % (ten, SO_API[fac], [t.get("rows") for t in tables(body)]),
                  len(tables(body)) == 1 and str(SO_API[fac]) in json.dumps(tables(body)))
            check("%s: khong so kho, khong so nha may kia" % ten,
                  not chua_so_kho(body) and str(SO_API["DJVN" if fac == "TMS" else "TMS"]) not in s)
            check("%s: ghi chu ky chua dong, so tu MES (%s)" % (ten, str(body.get("chat_text"))[:160]),
                  GHI_CHU_API in str(body.get("chat_text") or ""))
            check("%s: khong phai duong cu" % ten, nguon(body) != "tra_kho_ve_duong_cu")
            ds = (body.get("data_source") or {}).get("origins")
            check("%s: nguon chi kho? khong (%s)" % (ten, ds), not ds or "kho" not in ds)
    # Ky API nhan dung ca ky (vat moc: from thang truoc, to thang nay) — khong cat ve phan dong
    code, body = ask(Q % ("từ %s đến %s" % (THANG_TRUOC, THANG_NAY)))
    a = Gia.api_calls[0] if Gia.api_calls else {}
    check("vat moc: API ca ky tu thang truoc (%s)" % a,
          str(a.get("from") or "")[:7] == "%04d-%02d" % (_TT.year, _TT.month)
          and str(a.get("to") or "")[:7] == "%04d-%02d" % (HOM_NAY.year, HOM_NAY.month))


def ve_duong_cu_cases():
    q = Q % "tháng này"
    for lan2, mo_ta in (("tra_kho", "chon lai van tra_kho"), ("chat", "chon lai ra chat"),
                        ("rong", "chon lai khong doc duoc (None)"), ("loi", "LLM loi o luot chon lai"),
                        ("khong_co_cong_cu", "cong cu la"), ("hoi_sau", "hoi_sau (doc kho)")):
        code, body = ask(q, lan2=lan2)
        check("%s: HTTP 200 (%s)" % (mo_ta, code), code == 200)
        check("%s: duong cu (%s)" % (mo_ta, nguon(body)), nguon(body) == "tra_kho_ve_duong_cu")
        check("%s: ghi chu chua dong so (%s)" % (mo_ta, str(body.get("chat_text"))[:100]),
              "chưa đóng sổ" in str(body.get("chat_text") or ""))
        check("%s: khong bang, khong so kho, 0 API" % mo_ta,
              not tables(body) and not chua_so_kho(body) and not Gia.api_calls)
        check("%s: khong ghi chu 'so tu MES' (khong co so)" % mo_ta, GHI_CHU_API not in str(body.get("chat_text")))
        check("%s: dung 2 luot dinh tuyen, khong lan 3 (%s)" % (mo_ta, Groq.router),
              Groq.router[:1] == [True] and len(Groq.router) <= 2)
    # Lan 2 van TraKhoVeDuongCu -> khong lap
    code, body = ask(q, api_kq=TraKhoVeDuongCu("lan 2 vi", "lan 2 en", "ky_mo"))
    check("lan 2 TraKhoVeDuongCu: duong cu voi ghi chu LAN 1 (%s)" % str(body.get("chat_text"))[:80],
          code == 200 and nguon(body) == "tra_kho_ve_duong_cu" and "chưa đóng sổ" in str(body.get("chat_text"))
          and "lan 2 vi" not in str(body.get("chat_text")))
    check("lan 2 TraKhoVeDuongCu: 1 API, 2 dinh tuyen, khong lan 3 (%s %s)" % (Gia.api_calls, Groq.router),
          len(Gia.api_calls) == 1 and Groq.router == [True, False])
    # API lan 2 tra rong -> khong bang so, khong so kho, khong "0" bia
    code, body = ask(q, api_kq=[])
    check("lan 2 API rong: HTTP 200, khong so kho, khong bang so (%s)" % [t.get("rows") for t in tables(body)],
          code == 200 and not chua_so_kho(body) and len(Gia.api_calls) == 1
          and not any(t.get("rows") for t in tables(body)))
    # Loi la o lan 2 -> duong cu, khong 500
    logging.disable(logging.CRITICAL)
    try:
        code, body = ask(q, api_kq=ValueError("hong"))
    finally:
        logging.disable(logging.NOTSET)
    check("lan 2 loi la: HTTP 200 duong cu + ghi chu (%s %s)" % (code, nguon(body)),
          code == 200 and nguon(body) == "tra_kho_ve_duong_cu" and not tables(body))
    # Loi quyen MES o lan 2 -> bao dung su co (khong che bang ghi chu ky)
    code, body = ask(q, api_kq=MesAuthError("/productionOrder/search", "unauthorized_invalid_token"))
    check("lan 2 MesAuthError: bao quyen / token, khong bang (%s %s)" % (code, body.get("error")),
          code == 200 and body.get("error") in ("no_permission", "mes_unauthorized") and not tables(body))
    # ContextVar khong ro: request ngay sau (cung tien trinh) luot dinh tuyen dau van thay tra_kho
    for api_kq in (None, ValueError("x"), TraKhoVeDuongCu("v", "e", "ky_mo")):
        logging.disable(logging.CRITICAL)
        try:
            ask(q, api_kq=api_kq)
        finally:
            logging.disable(logging.NOTSET)
        code, body = ask(Q % THANG_TRUOC)
        check("sau request chon lai (%r): request sau thay tra_kho, doc kho (%s %s)"
              % (type(api_kq).__name__, Groq.router, Gia.sinh_calls),
              Groq.router == [True] and len(Gia.sinh_calls) == 1 and len(tables(body)) == 1)
    check("sau cac request: context test van thay tra_kho", (co("1") or True) and "tra_kho" in ten_cong_cu())


def khong_chon_lai_cases():
    # Ky dong -> tra_kho doc kho nhu cu (khong chon lai, khong ghi chu MES)
    code, body = ask(Q % THANG_TRUOC)
    check("ky dong: 1 dinh tuyen, sinh_va_chay 1 lan voi han thang truoc (%s %s)" % (Groq.router, Gia.sinh_calls),
          Groq.router == [True] and len(Gia.sinh_calls) == 1
          and Gia.sinh_calls[0][2] == "%04d-%02d" % (_TT.year, _TT.month))
    check("ky dong: bang so kho FAC01, 0 API, khong ghi chu MES",
          SO_KHO["FAC01"] in json.dumps(tables(body)) and not Gia.api_calls
          and GHI_CHU_API not in str(body.get("chat_text")))
    code, body = ask(Q % THANG_TRUOC, factory="DJVN")
    check("ky dong DJVN: so kho DJVN1", SO_KHO["DJVN1"] in json.dumps(tables(body))
          and SO_KHO["FAC01"] not in json.dumps(body))
    # sql_vuot_ky (LLM viet SQL doc ky mo du ke hoach la ky dong) -> chon lai ra API
    code, body = ask(Q % THANG_TRUOC,
                     sinh_kq={"ok": False, "vuot_ky": True, "ly_do": "ky vuot"})
    check("sql_vuot_ky: chon lai ra API, bang so API + ghi chu (%s %s)" % (Groq.router, Gia.api_calls),
          Groq.router == [True, False] and len(Gia.api_calls) == 1 and len(tables(body)) == 1
          and GHI_CHU_API in str(body.get("chat_text")) and not chua_so_kho(body))
    # Lich kho khong doc duoc (ky_khong_ro) -> khong chon lai (khong chac ky mo hay dong), duong cu nhu cu
    code, body = ask(Q % "tháng này", snap=dw_reader.DwUnavailable("x"))
    check("ky_khong_ro: khong chon lai, duong cu (%s %s)" % (Groq.router, nguon(body)),
          Groq.router == [True] and nguon(body) == "tra_kho_ve_duong_cu" and not Gia.api_calls)
    # Thieu ky -> hoi lai ky truoc tra_kho (nhu cu)
    code, body = ask("Thống kê số lượt quét mỗi ca")
    check("thieu ky: hoi lai, 0 sinh 0 API (%s)" % body.get("needs_period"),
          body.get("needs_period") is True and not Gia.sinh_calls and not Gia.api_calls)
    # Co tat: tra_kho khong ton tai -> 1 luot dinh tuyen, cong cu API chay thang, khong ghi chu ky mo
    # B70a: cau "mỗi ca" ma cong cu API khong chia ca (args khong co shift) -> cong ca hoi lai (H59, khong tra so ca
    # thang thay cho ca) -> o day dung cau khong neu ca de giu dung y ca: co tat thi API chay thang
    for v in (None, "0"):
        code, body = ask("Thống kê số lượt quét %s" % "tháng này", flag=v)
        check("co %r: 1 dinh tuyen khong tra_kho, API thang, khong ghi chu MES (%s)" % (v, Groq.router),
              code == 200 and Groq.router == [False] and len(Gia.api_calls) == 1
              and GHI_CHU_API not in str(body.get("chat_text")) and nguon(body) != "tra_kho_ve_duong_cu")


def can_bang_reset_cases():
    """Moi lan an tra_kho trong /analyze phai reset dung token do (ca khi lan 2 loi). TestClient chay moi request
    trong context rieng nen ro khong lo qua request sau -> dem truc tiep: so lan dat == so lan reset, cung token."""
    goc_dat, goc_bo = ts.an_tra_kho, ts.bo_an_tra_kho
    dat, bo = [], []

    def dem_dat(b=True):
        t = goc_dat(b)
        dat.append(t)
        return t

    def dem_bo(t):
        bo.append(t)
        goc_bo(t)
    ts.an_tra_kho, ts.bo_an_tra_kho = dem_dat, dem_bo
    try:
        logging.disable(logging.CRITICAL)
        for kw in ({}, {"lan2": "chat"}, {"lan2": "loi"}, {"api_kq": ValueError("x")},
                   {"api_kq": TraKhoVeDuongCu("v", "e", "ky_mo")}, {"api_kq": MesAuthError("/x", "y")}):
            ask(Q % "tháng này", **kw)
    finally:
        logging.disable(logging.NOTSET)
        ts.an_tra_kho, ts.bo_an_tra_kho = goc_dat, goc_bo
    check("dat an %d lan = reset %d lan, cung token" % (len(dat), len(bo)), len(dat) == 6 and dat == bo)


def dot_bien_cases():
    """Bo reset ContextVar -> request sau mat tra_kho: bo test phai bat."""
    goc = ts.bo_an_tra_kho
    ts.bo_an_tra_kho = lambda tok: None
    try:
        ask(Q % "tháng này")
        ask(Q % THANG_TRUOC)
        lo = Groq.router == [True]
    finally:
        ts.bo_an_tra_kho = goc
    # TestClient chay moi request trong context rieng nen ro co the khong lo ra o day; kiem ca muc ham
    tok = ts.an_tra_kho(True)
    co("1")
    try:
        ts.bo_an_tra_kho(tok)
        thay = "tra_kho" in ten_cong_cu()
    finally:
        co(None)
    check("reset that su tra lai co (dot bien no-op -> request sau %s)" % ("van thay" if lo else "mat tra_kho"),
          thay)
    # Dot bien: loc ContextVar trong tools() hong (tra_kho van hien khi an) -> lop kiem ten o app.py van chan:
    # chon lai ra tra_kho -> duong cu, 0 SQL kho, khong lan 3
    goc_tools = ts.tools
    day_du = [t for t in (ts._doc().get("tools") or []) if isinstance(t, dict) and t.get("name")]
    ts.tools = lambda: list(day_du)
    try:
        code, body = ask(Q % "tháng này")
    finally:
        ts.tools = goc_tools
    check("dot bien loc an hong: chon lai ra tra_kho van bi chan bang ten (%s %s)" % (nguon(body), Groq.router),
          nguon(body) == "tra_kho_ve_duong_cu" and not Gia.sinh_calls and not tables(body)
          and Groq.router == [True, True] and not Gia.api_calls)


def main():
    contextvar_cases()
    select_cache_cases()
    llm_cases()
    vat_moc_cases()
    install_e()
    try:
        ky_mo_ra_api()
        ve_duong_cu_cases()
        khong_chon_lai_cases()
        can_bang_reset_cases()
        dot_bien_cases()
    finally:
        restore_e()
        co(None)
    print("%d/%d ca dung" % (total - fails, total))
    if fails:
        print("CO LOI — %d loi" % fails)
        sys.exit(1)
    print("DAT — 0 loi")


if __name__ == "__main__":
    main()
