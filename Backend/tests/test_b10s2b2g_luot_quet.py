# -*- coding: utf-8 -*-
"""B10s2b2g — cau "luot quet" khi bo chon cong cu tra chat / None / ke hoach hong (T05–T07).

(a) domain_registry.chu_de_chi_kho: co dau / khong dau / hoa / tieng Anh khop; "quet ma loi", "may quet hong",
    "may quet dung" KHONG khop; None / khong phai chuoi / cau qua dai -> False.
(b) app._needs_period_question: chat / None + luot quet khong ky -> hoi ky; "xin chao" khong; ngu canh ky khong hoi lai.
(c) POST /analyze (TestClient; select / MES / kho / LLM gia):
    - T07 khong ky: co bat / tat, select chat / None / hong -> needs_period, 0 MES, 0 SQL.
    - R5A (KHOAN-E138-R5A): the post-selector warehouse-only override block is removed (1B.5). A chat / None /
      broken verdict is never rewritten into tra_kho by app code (flag on or off, question period or saved
      period, factory named in the question): no warehouse SQL / number / note / fixed warehouse-only text.
      When the selector itself returns a tra_kho plan, the warehouse still runs (closed period -> SQL + rows).
    - ke hoach data (san_luong) / about_result cua bo chon giu nguyen; cau "may quet hong" khong vao nhanh moi.
    - thieu nha may -> hoi nha may truoc (guard chay truoc nhanh moi).
Chay:  python tests/test_b10s2b2g_luot_quet.py   (tu thu muc Backend). 0 Groq / MES / sun_dw / Redis / DB.
"""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import io
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

PROD_TMS = "http://172.17.0.1:19083"
PROD_DJVN = "http://172.17.0.1:19084"
BASES = {"TMS": PROD_TMS, "FAC01_PROD": PROD_TMS, "DJVN": PROD_DJVN, "DJVN1_PROD": PROD_DJVN,
         "FAC01": "http://113.test:9082", "DJVN1": "http://113.test:9083"}
USER_TOK = "tokB10s2b2g-Nguoi-Hoi-41ab"
API_KEY = "khoa-thu-b10s2b2g"
ENV = {
    "BACKEND": "groq", "API_KEYS": API_KEY, "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true",
    "DW_READ_ENABLED": "true", "DW_READ_DSN": "postgresql://sun_reader@sun_dw:5432/sun_core",
    "DW_READER_PASSWORD": "Pw!b10s2b2g#x", "MES_FACTORY_BASE_URLS": json.dumps(BASES),
    "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
    "EXTERNAL_API_TOKEN": "tokB10s2b2g-DichVu",
    "DATABASE_ENABLED": "false", "DATABASE_URL": "postgresql://b10s2b2g:x@127.0.0.1:1/khong_co",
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
from app.adapters import oee_service  # noqa: E402
from app.dw import gio_vn  # noqa: E402
from app.adapters import supply_service as ss  # noqa: E402
from app.adapters import tra_kho_llm  # noqa: E402
from app.ai import groq_keys, llm_router, synthesis  # noqa: E402
from app.planner import domain_registry as dr  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402

fails = 0
total = 0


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


CAU_CO_DINH = ("Số lượt quét chỉ có trong kho bản sao (kỳ đã đóng sổ); MES API không có chỉ số này và Sun chưa mở "
               "tra kho trong chat.")


# ============================================================================ (a) chu_de_chi_kho
def chu_de_cases():
    khop = [
        "Thống kê số lượt quét mỗi ca", "Hôm nay mỗi ca quét bao nhiêu lượt?", "THỐNG KÊ SỐ LƯỢT QUÉT",
        "thong ke so luot quet moi ca", "Từ tháng 9/2026 đến tháng 10/2026 mỗi ca quét bao nhiêu lượt?",
        "số lần quét tem tháng 8", "quét tem tháng trước", "Mỗi  ca   quét bao nhiêu lần?", "scan count by shift",
        "Scan counts today", "number of scans per shift", "How many scans last month?", "LUOT QUET",
        "đếm lượt quét line CA01 tháng 8/2026",
    ]
    khong = [
        "quét mã lỗi", "Quét mã lỗi tháng 8", "máy quét hỏng", "máy quét hỏng bao nhiêu lần tháng này",
        "máy quét dừng", "may quet dung bao nhieu lan", "quét lỗi hôm nay", "scanner down today", "xin chào",
        "sản lượng tháng 8/2026", "dọn dẹp quét nhà", "", "   ", None, 123, ["lượt quét"],
        "lượt quét " + "x" * 600,
    ]
    for c in khop:
        check("khop: %r" % c, dr.chu_de_chi_kho(c) is True)
    for c in khong:
        check("khong khop: %r" % (c if not isinstance(c, str) else c[:40]), dr.chu_de_chi_kho(c) is False)
    # Ky tu trang la / vo hinh / surrogate: NBSP, tab = khoang trang; zero-width giua tu -> khong chac -> khong khop
    check("NBSP giua tu van khop", dr.chu_de_chi_kho("số lượt\xa0quét hôm nay") is True)
    check("tab + xuong dong van khop", dr.chu_de_chi_kho("lượt\tquét\nmỗi ca") is True)
    check("zero-width giua tu -> khong khop", dr.chu_de_chi_kho("lượt​quét") is False)
    check("surrogate le khong nem", dr.chu_de_chi_kho("lượt quét \ud800") in (True, False))
    check("NUL khong nem", dr.chu_de_chi_kho("lượt quét\x00") in (True, False))
    # ReDoS: cau dai sat gioi han, nhieu "quet" khong co "bao nhieu" -> nhanh
    import time as _t
    _t0 = _t.time()
    dr.chu_de_chi_kho(("quét " * 99)[:499])
    check("cau 499 ky tu chay < 0.5 s", _t.time() - _t0 < 0.5)
    # registry hong -> False, khong nem
    goc = dr.get_registry
    try:
        def hong():
            raise RuntimeError("registry hong")
        dr.get_registry = hong
        check("registry hong -> False", dr.chu_de_chi_kho("lượt quét") is False)
    finally:
        dr.get_registry = goc
    # YAML: mau hong bi bo qua, registry van dung
    check("_compile_list bo mau hong", len(dr._compile_list(["(", r"\bok\b"])) == 1)
    check("_compile_list khong phai list -> []", dr._compile_list("abc") == [] and dr._compile_list(None) == [])


# ============================================================================ (b) _needs_period_question
def needs_period_cases():
    f = appmod._needs_period_question
    t07 = "Thống kê số lượt quét mỗi ca"
    check("T07 chat -> hoi ky", f(t07, {"kind": "chat"}, {}) is True)
    check("T07 None -> hoi ky", f(t07, None, {}) is True)
    check("T07 ke hoach hong -> hoi ky", f(t07, {"kind": "???"}, {}) is True)
    check("T07 khong dau -> hoi ky", f("thong ke so luot quet moi ca", {"kind": "chat"}, {}) is True)
    check("xin chao chat -> khong hoi ky", f("xin chào", {"kind": "chat"}, {}) is False)
    check("may quet hong chat -> khong hoi ky", f("máy quét hỏng", {"kind": "chat"}, {}) is False)
    check("T07 co ngu canh ky -> khong hoi lai",
          f(t07, {"kind": "chat"}, {"last_time_from": "2026-08-01", "last_time_to": "2026-08-31"}) is False)
    check("T07 co ky trong cau -> khong hoi", f(t07 + " tháng 8/2026", {"kind": "chat"}, {}) is False)
    # ke hoach data: hanh vi cu (entity cua ke hoach)
    check("data san_luong khong ky -> hoi ky (nhu cu)",
          f(t07, {"kind": "data", "entity": "production"}, {}) is True)
    check("data inbound_delivery -> khong hoi (nhu cu)",
          f(t07, {"kind": "data", "entity": "inbound_delivery"}, {}) is False)


# ============================================================================ (c) /analyze
# Fixed clock shared with the product (gio_vn): 31/10/2026 stays today
# whatever the real run date is, so the previous month stays closed and
# the current month stays open for every case below.
_FIXED_NOW = datetime(2026, 10, 31, 10, 0, tzinfo=gio_vn.VN)
_ORIG_BAY_GIO = gio_vn.bay_gio
gio_vn.bay_gio = lambda now=None: _ORIG_BAY_GIO(now if now is not None else _FIXED_NOW)
VN = timezone(timedelta(hours=7))
# Today comes from the shared fake clock, not the wall clock, so the
# previous/current month labels below stay fixed across run dates.
HOM_NAY = gio_vn.hom_nay()
SNAP = HOM_NAY.replace(day=1)          # thang truoc dong, thang nay mo
_TT = SNAP - timedelta(days=1)
THANG_TRUOC = "tháng %d/%d" % (_TT.month, _TT.year)
THANG_NAY = "tháng %d/%d" % (HOM_NAY.month, HOM_NAY.year)
SO_KHO = "777.25"


class Gia:
    sel = None           # gia tri select tra ve (moi lan goi)
    sel_calls = 0
    sinh_calls = []
    api_calls = []
    mes_calls = []
    groq_calls = 0
    saved = {}


async def fake_select(user_input, ctx, locale="vi"):
    Gia.sel_calls += 1
    v = Gia.sel
    return json.loads(json.dumps(v)) if isinstance(v, (dict, list)) else v


async def fake_sinh(cau, factory, **kw):
    Gia.sinh_calls.append((cau, factory, kw.get("han_thang")))
    return {"ok": True, "sql": "SELECT ...", "cot": ["ca", "luot_quet"], "dong": [["A", SO_KHO]],
            "so_dong": 1, "bang": ["core.fact_scan"], "co_the_bi_cat": False, "giai_thich": "Lượt quét theo ca",
            "so_lan_goi_llm": 1, "lan_sua": 0, "tu_cache": False}


async def fake_snap(code):
    return SNAP


class FakeShiftCalendar:
    # Fake for the shift calendar the table-rhythm step loads through
    # oee_service.lich_hom_nay (one /work-calendar/search call in prod).
    # Returning no segments makes that step skip the rhythm, the same
    # fallback the product uses when no calendar is available, and it
    # keeps this suite at 0 real MES calls without changing the product.
    async def lich_hom_nay(self, factory, ngay_sx, token=None, bao_loi=False):
        return None


class Svc:
    async def _token_ok(self, f, t, m):
        return True


async def fake_exec(plan):
    if str(plan.get("adapter") or "").lower() == "tra_kho":
        return await REAL["exec"](plan)
    f = plan.get("filters") or {}
    Gia.api_calls.append({"adapter": plan.get("adapter"), "entity": plan.get("entity"),
                          "factoryCode": f.get("factoryCode")})
    return [{"line": {"code": "L01", "name": "L01"}, "lineCode": "L01", "planQty": 9000, "actualQty": 4321,
             "defectQty": 0, "tactTime": 30, "prodStatus": {"code": "RUN"}, "process": {"code": "P1"}}]


async def fake_request(method, url, **kw):
    Gia.mes_calls.append(url)
    raise RuntimeError("b10s2b2g: khong duoc goi MES that")


async def fake_chat_async(payload, timeout=None):
    Gia.groq_calls += 1
    raise RuntimeError("b10s2b2g: khong duoc goi Groq")


class Ctx:
    async def get_or_create_conversation(self, **kw):
        return None

    async def save_message(self, **kw):
        return None

    async def get_context(self, session_id):
        return dict(Gia.saved)

    async def update_context(self, *a, **kw):
        return None

    async def merge_context_with_request(self, session_id, request):
        return request

    async def extract_and_save_context(self, *a, **kw):
        return None


async def fake_intent(query):
    return {"intent": "statistic", "source": "b10s2b2g"}


async def fake_record(**kw):
    return None


async def fake_analysis(**kw):
    return "nhan xet gia"


def fake_route(messages, *a, **kw):
    return "TRA LOI GIA"


REAL = {
    "request": mes_gateway.request, "has_keys": groq_keys.has_keys, "chat_async": groq_keys.chat_async,
    "ENABLED": ts.ENABLED, "select": ts.select, "parse": appmod.intent_parser.parse,
    "analysis": synthesis.generate_analysis, "ctx": appmod.context_manager, "record": history.record_exchange,
    "route": llm_router.route_llm, "sinh": tra_kho_llm.sinh_va_chay, "snap": dw_reader.snapshot_date,
    "enabled": dw_reader.enabled, "svc": ss.get_supply_service, "exec": appmod.planner.data_adapter.execute,
    "oee_get": oee_service.get_oee_service,
}


def install():
    mes_gateway.request = fake_request
    groq_keys.has_keys = lambda: True
    groq_keys.chat_async = fake_chat_async
    ts.ENABLED = True
    ts.select = fake_select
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
    oee_service.get_oee_service = lambda: FakeShiftCalendar()


def restore():
    mes_gateway.request = REAL["request"]
    groq_keys.has_keys = REAL["has_keys"]
    groq_keys.chat_async = REAL["chat_async"]
    ts.ENABLED = REAL["ENABLED"]
    ts.select = REAL["select"]
    appmod.intent_parser.parse = REAL["parse"]
    synthesis.generate_analysis = REAL["analysis"]
    appmod.context_manager = REAL["ctx"]
    history.record_exchange = REAL["record"]
    llm_router.route_llm = REAL["route"]
    tra_kho_llm.sinh_va_chay = REAL["sinh"]
    dw_reader.snapshot_date = REAL["snap"]
    dw_reader.enabled = REAL["enabled"]
    ss.get_supply_service = REAL["svc"]
    appmod.planner.data_adapter.execute = REAL["exec"]
    oee_service.get_oee_service = REAL["oee_get"]
    gio_vn.bay_gio = _ORIG_BAY_GIO


client = TestClient(appmod.app, raise_server_exceptions=False)
_sid = [0]


def ask(cau, flag=None, sel=None, factory="TMS", saved=None, locale="vi"):
    co(flag)
    Gia.sel, Gia.sel_calls, Gia.sinh_calls, Gia.api_calls, Gia.mes_calls, Gia.groq_calls = sel, 0, [], [], [], 0
    Gia.saved = dict(saved or {})
    _sid[0] += 1
    ctx = {"locale": locale, "session_id": "b10s2b2g-%d" % _sid[0], "mesToken": USER_TOK}
    if factory:
        ctx["factoryCode"] = factory
    r = goi_analyze(client, "/analyze", json={"input": cau, "context": ctx}, headers={"Authorization": "Bearer " + API_KEY})
    try:
        body = r.json()
    except Exception:
        body = {}
    return r.status_code, body


def nguon(body):
    return (body.get("intent") or {}).get("source")


def text(body):
    return str(body.get("chat_text") or "")


def sach(ten):
    """Khong cham MES that / Groq that."""
    check("%s: 0 MES that (%s)" % (ten, Gia.mes_calls), not Gia.mes_calls)
    check("%s: 0 Groq (%d)" % (ten, Gia.groq_calls), Gia.groq_calls == 0)


CHAT = {"kind": "chat"}
SAN_LUONG = {"kind": "data", "tool": "san_luong", "entity": "production", "args": {"factory": "TMS"}}


def t07_cases():
    for flag in (None, "1"):
        for sel, ten_sel in ((CHAT, "chat"), (None, "None"), ({"kind": "hong"}, "hong")):
            for cau in ("Thống kê số lượt quét mỗi ca", "thong ke so luot quet moi ca",
                        "Thống kê lần quét tem theo ca"):
                ten = "T07 %s co=%s sel=%s" % (cau[:20], flag, ten_sel)
                code, body = ask(cau, flag=flag, sel=sel)
                check("%s: HTTP 200 (%s)" % (ten, code), code == 200)
                check("%s: needs_period (%s %s)" % (ten, nguon(body), text(body)[:60]),
                      body.get("needs_period") is True and nguon(body) == "period")
                check("%s: 0 SQL, 0 API" % ten, not Gia.sinh_calls and not Gia.api_calls)
                sach(ten)
    # Cau chao khong hoi ky
    code, body = ask("xin chào", flag="1", sel=CHAT)
    check("xin chao: khong hoi ky (%s)" % nguon(body), not body.get("needs_period"))
    check("xin chao: khong cau co dinh", nguon(body) != "chu_de_chi_kho")






def selector_stands_cases():
    # R5A (KHOAN-E138-R5A): the post-selector warehouse-only override block
    # in app.py is gone (1B.5). A chat / None / broken selector verdict for
    # a scan-count question is never rewritten into a tra_kho plan by app
    # code, whatever the TRA_KHO_CHAT flag says: no warehouse SQL, no
    # warehouse number, no open-period warehouse note, no split suggestion.
    for sel, ten_sel in ((CHAT, "chat"), (None, "None"), ({"kind": "hong"}, "hong")):
        for ky, cau in (("hom nay", "Hôm nay mỗi ca quét bao nhiêu lượt?"),
                        ("thang nay so", "%s mỗi ca quét bao nhiêu lượt?" % THANG_NAY.capitalize()),
                        ("thang nay chu", "Thống kê số lượt quét mỗi ca tháng này"),
                        ("thang dong", "%s mỗi ca quét bao nhiêu lượt?" % THANG_TRUOC.capitalize()),
                        ("scan count en", "scan count by shift %s" % THANG_TRUOC)):
            ten = "R5A khong de %s sel=%s" % (ky, ten_sel)
            code, body = ask(cau, flag="1", sel=sel)
            check("%s: HTTP 200 (%s)" % (ten, code), code == 200)
            check("%s: phieu dung nguyen, khong vao kho (%s)" % (ten, nguon(body)),
                  nguon(body) not in ("chu_de_chi_kho", "tra_kho_ve_duong_cu")
                  and not Gia.sinh_calls and SO_KHO not in json.dumps(body)
                  and "chưa đóng sổ" not in text(body))
            sach(ten)
    # Range spanning the snapshot (old T05): no split suggestion from app code.
    cau = "Từ %s đến %s mỗi ca quét bao nhiêu lượt?" % (THANG_TRUOC, THANG_NAY)
    code, body = ask(cau, flag="1", sel=CHAT)
    check("R5A vat moc: khong bi de (%s)" % nguon(body),
          code == 200 and nguon(body) not in ("chu_de_chi_kho", "tra_kho_ve_duong_cu")
          and not Gia.sinh_calls and "hỏi tách" not in text(body))
    sach("R5A vat moc")
    # A factory named in the question no longer pulls a chat verdict into
    # that factory's warehouse either (old DJVN case).
    code, body = ask("%s mỗi ca quét bao nhiêu lượt DJVN" % THANG_TRUOC.capitalize(), flag="1", sel=CHAT)
    check("R5A nha may trong cau: khong bi de (%s)" % Gia.sinh_calls, not Gia.sinh_calls)
    # Saved-context periods (closed or open) no longer pull a chat verdict
    # into the warehouse either.
    _a = _TT.replace(day=1).isoformat()
    _b = _TT.isoformat()
    for ten_sv, sv in (("ky dong", {"last_time_from": _a, "last_time_to": _b, "factory_code": "TMS",
                                    "last_entity": "production"}),
                       ("ky mo", {"last_time_from": SNAP.isoformat(), "last_time_to": HOM_NAY.isoformat(),
                                  "last_entity": "production"})):
        code, body = ask("Thống kê số lượt quét mỗi ca", flag="1", sel=CHAT, saved=sv)
        check("R5A ngu canh %s: khong bi de (%s)" % (ten_sv, nguon(body)),
              code == 200 and not Gia.sinh_calls and SO_KHO not in json.dumps(body)
              and nguon(body) != "tra_kho_ve_duong_cu")
        sach("R5A ngu canh %s" % ten_sv)
    # The selector itself choosing tra_kho still runs the warehouse: a
    # closed-period plan generates SQL once (TMS -> FAC01) and returns the
    # warehouse rows.
    tk = {"kind": "data", "tool": "tra_kho", "entity": "warehouse_query",
          "args": {"factory": "TMS", "from": _a, "to": _b}}
    code, body = ask("%s mỗi ca quét bao nhiêu lượt?" % THANG_TRUOC.capitalize(), flag="1", sel=tk)
    check("R5A bo chon tra_kho: sinh SQL 1 lan TMS->FAC01 (%s)" % Gia.sinh_calls,
          len(Gia.sinh_calls) == 1 and Gia.sinh_calls[0][1] == "FAC01")
    check("R5A bo chon tra_kho: so kho trong ket qua", SO_KHO in json.dumps(body, ensure_ascii=False))
    sach("R5A bo chon tra_kho")


def flag_off_stands_cases():
    # R5A: with the override block gone, the TRA_KHO_CHAT flag no longer
    # produces the fixed warehouse-only text (source "chu_de_chi_kho") in
    # any locale: the selector verdict stands exactly as with the flag on.
    for sel, ten_sel in ((CHAT, "chat"), (None, "None"), ({"kind": "hong"}, "hong")):
        for cau in ("Hôm nay mỗi ca quét bao nhiêu lượt?", "Từ %s đến %s mỗi ca quét bao nhiêu lượt?"
                    % (THANG_TRUOC, THANG_NAY), "%s mỗi ca quét bao nhiêu lượt?" % THANG_TRUOC.capitalize(),
                    "HOM NAY MOI CA QUET BAO NHIEU LUOT"):
            ten = "R5A co tat %s sel=%s" % (cau[:24], ten_sel)
            code, body = ask(cau, flag=None, sel=sel)
            check("%s: HTTP 200 (%s)" % (ten, code), code == 200)
            check("%s: khong cau co dinh kho (%s)" % (ten, nguon(body)),
                  nguon(body) != "chu_de_chi_kho" and text(body) != CAU_CO_DINH)
            check("%s: 0 SQL kho, khong so kho" % ten,
                  not Gia.sinh_calls and SO_KHO not in json.dumps(body))
            sach(ten)
    # Saved-context period, flag off: still no fixed warehouse text.
    code, body = ask("Thống kê số lượt quét mỗi ca", flag=None, sel=CHAT,
                     saved={"last_time_from": "2026-08-01", "last_time_to": "2026-08-31",
                            "last_entity": "production"})
    check("R5A co tat ngu canh: khong cau co dinh (%s)" % nguon(body), nguon(body) != "chu_de_chi_kho")
    # English locale, flag off: no fixed English warehouse text either.
    code, body = ask("scan count by shift today", flag=None, sel=CHAT, locale="en")
    check("R5A co tat locale en: khong cau co dinh (%s)" % nguon(body),
          nguon(body) != "chu_de_chi_kho" and not text(body).startswith("Scan counts only exist"))
    # Flag on but tools.yaml has no tra_kho entry: no fixed text either;
    # the selector plan simply stands.
    real_doc = ts._doc
    doc = real_doc()
    stripped = dict(doc, tools=[x for x in doc["tools"] if x.get("name") != "tra_kho"])
    try:
        ts._doc = lambda: stripped
        code, body = ask("Hôm nay mỗi ca quét bao nhiêu lượt?", flag="1", sel=CHAT)
    finally:
        ts._doc = real_doc
    check("R5A yaml khong tra_kho: khong cau co dinh (%s)" % nguon(body),
          nguon(body) != "chu_de_chi_kho" and not Gia.sinh_calls)
    # Every off spelling of the flag behaves the same now.
    for v in ("0", "false", "", "off"):
        code, body = ask("Hôm nay mỗi ca quét bao nhiêu lượt?", flag=v, sel=CHAT)
        check("R5A co=%r -> khong cau co dinh" % v, nguon(body) != "chu_de_chi_kho")


def giu_nguyen_cases():
    for flag in (None, "1"):
        # Ke hoach data cua bo chon khong bi de. B70a: ke hoach co chieu shift (cau "mỗi ca"); khong co shift thi cong
        # ca hoi lai (H59: khong tra so ca ngay thay cho ca) — khoa o tests/test_b70a_ca.py
        code, body = ask("Hôm nay mỗi ca quét bao nhiêu lượt?", flag=flag,
                         sel=dict(SAN_LUONG, args={"factory": "TMS", "group_by": ["shift"]}))
        check("data san_luong co=%s: giu ke hoach API (%s)" % (flag, Gia.api_calls),
              len(Gia.api_calls) >= 1 and Gia.api_calls[0]["entity"] == "production")
        check("data san_luong co=%s: khong cau co dinh / 0 SQL" % flag,
              nguon(body) != "chu_de_chi_kho" and not Gia.sinh_calls)
        sach("data san_luong co=%s" % flag)
        # about_result giu nguyen
        code, body = ask("Hôm nay mỗi ca quét bao nhiêu lượt?", flag=flag, sel={"kind": "about_result"})
        check("about_result co=%s: khong nhanh moi (%s)" % (flag, nguon(body)),
              nguon(body) != "chu_de_chi_kho" and not Gia.sinh_calls)
        # Cau co chu "quet" nhung khong phai luot quet
        for cau in ("Máy quét hỏng hôm nay", "Hôm nay quét mã lỗi thế nào", "máy quét dừng bao nhiêu lần hôm nay"):
            code, body = ask(cau, flag=flag, sel=CHAT)
            check("%s co=%s: khong nhanh moi (%s)" % (cau, flag, nguon(body)),
                  nguon(body) != "chu_de_chi_kho" and not Gia.sinh_calls and nguon(body) != "tra_kho_ve_duong_cu")


def thieu_nha_may_cases():
    for flag in (None, "1"):
        for cau in ("Hôm nay mỗi ca quét bao nhiêu lượt?", "%s mỗi ca quét bao nhiêu lượt?" % THANG_TRUOC.capitalize()):
            ten = "thieu nha may co=%s %s" % (flag, cau[:20])
            code, body = ask(cau, flag=flag, sel=CHAT, factory=None)
            check("%s: hoi nha may (%s)" % (ten, text(body)[:60]), body.get("needs_factory") is True)
            check("%s: 0 SQL, 0 API" % ten, not Gia.sinh_calls and not Gia.api_calls)
            sach(ten)


def main():
    chu_de_cases()
    needs_period_cases()
    install()
    try:
        t07_cases()
        selector_stands_cases()
        flag_off_stands_cases()
        giu_nguyen_cases()
        thieu_nha_may_cases()
    finally:
        restore()
        co(None)
    print("%d/%d ca dung" % (total - fails, total))
    if fails:
        print("CO LOI — %d loi" % fails)
        sys.exit(1)
    print("DAT — 0 loi")


if __name__ == "__main__":
    main()
