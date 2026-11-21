# -*- coding: utf-8 -*-
"""B09e1 — 6 duong doc kho: ghi chu khoang ngay co dinh + origin kho + 0 luot MES khi cache token am.

6 duong: ton chot ky (supply_service._stock_from_dw), nhap/xuat/ton ky dong (_inout_from_dw), loi thanh pham
(mes_api_adapter._defect_from_dw), lenh SX (_po_from_dw), dung may/line (oee_service._load_dw), OEE (_load_dw_oee).
Luat (kho-du-lieu-MES.md muc B09e1): moi duong kho
  (1) cache token am -> 0 luot mes_gateway.request; cache lanh -> dung 1 luot kiem token, 0 luot lay du lieu;
  (2) ghi chu co dinh (data_notes, gan vao chat_text o app.py, khong qua LLM) co "tu dd/mm/yyyy den dd/mm/yyyy" +
      ngay ban sao — ke ca khi generate_analysis gia chen ngay sai;
  (3) block source origin="kho" + snapshot_date; ban sao rong -> "khong ro ngay", snapshot_date None.
Cac lop dau vao: TMS / DJVN (production), FAC01 (MES test -> 0 doc kho), token rong / khoang trang, cache lanh / am,
1 thang / nhieu thang, ngay ban sao rong, vi / en / ko.
  (a) POST /analyze ton kho (tool_selector THAT, Groq gia chon ton_kho) — TMS/DJVN x vi/en/ko, am/lanh, FAC01,
      token rong, ban sao rong, generate_analysis chen ngay sai
  (b) POST /analyze OEE (duong facts_daily) — TMS, am -> 0 luot MES, block source origin=kho
  (c) goi thang 6 ham adapter trong data_notes.begin(): TMS/DJVN x 1/2 thang x am/lanh, ban sao rong
  (d) ghi lai hanh vi (khong sua): ket qua rong -> app.py khong gan ghi chu; kiem token lanh khong lam origin
      thanh "kho+mes_api" (mes_gateway chi mark_origin API khi cacheable)
  (e) dot bien: bo mark_origin OEE; bo mark_note lenh SX; xoa _token_cache truoc ca am (0 -> 1 luot)
Chay:  python tests/test_b09e_kho_nguon.py   (tu thu muc Backend). Khong goi Groq / MES / sun_dw / Redis / DB.
"""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import _ticket as tk  # noqa: E402  # E758: fake selector answers with a real ticket (test_dw_reader_b10f.py:24, :137-141)
import contextlib
import asyncio
import hashlib
import inspect
import io
import json
import logging
import os
import re
import sys
import textwrap
import time
from datetime import date, datetime

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

PROD_TMS = "http://172.17.0.1:19083"
PROD_DJVN = "http://172.17.0.1:19084"
TEST_FAC = "http://113.test:9082"
TEST_DJVN = "http://113.test:9083"
BASES = {"TMS": PROD_TMS, "FAC01_PROD": PROD_TMS, "DJVN": PROD_DJVN, "DJVN1_PROD": PROD_DJVN,
         "FAC01": TEST_FAC, "FAC01_TEST": TEST_FAC, "FAC01_CLOUD": TEST_FAC,
         "DJVN1": TEST_DJVN, "DJVN1_TEST": TEST_DJVN, "DJVN1_CLOUD": TEST_DJVN}
USER_TOK = "tokB09e1-Nguoi-Hoi-7c2d"
SVC_TOK = "tokB09e1-DichVu-0000"
API_KEY = "khoa-thu-b09e1"

# app.settings doc cac bien nay luc import; dat truoc moi import app.*. Giu gia tri cu de tra lai.
ENV = {
    "BACKEND": "groq", "API_KEYS": API_KEY, "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true",
    "DW_READ_ENABLED": "true", "DW_READ_DSN": "postgresql://sun_reader@sun_dw:5432/sun_core",
    "DW_READER_PASSWORD": "Pw!b09e1#x", "MES_FACTORY_BASE_URLS": json.dumps(BASES),
    "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
    "EXTERNAL_API_TOKEN": SVC_TOK,
    "DATABASE_ENABLED": "false", "DATABASE_URL": "postgresql://b09e1:x@127.0.0.1:1/khong_co",
}
POP = ("DW_READ_TIMEOUT_S", "MES_FACTORY_DEFAULT_PARAMS", "MES_API_TOKEN", "OEE_API_TOKEN")
SAVED = {k: os.environ.get(k) for k in list(ENV) + list(POP)}
os.environ.update(ENV)
for _k in POP:
    os.environ.pop(_k, None)

from fastapi.testclient import TestClient  # noqa: E402

from app import app as appmod  # noqa: E402
from app import history  # noqa: E402
from app.adapters import data_notes, dw_reader, mes_gateway  # noqa: E402
from app.adapters import mes_api_adapter as maa  # noqa: E402
from app.adapters import oee_service as oe  # noqa: E402
from app.adapters.dem_serial_service import FACTORY_CONFIG_PATH  # noqa: E402
from app.adapters import supply_service as ss  # noqa: E402
from app.ai import groq_keys, synthesis  # noqa: E402
from app.planner import tool_selector  # noqa: E402

fails = 0
total = 0
QUIET = False


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        if not QUIET:
            print("SAI ", name)


def _is_config_call(call):
    """True when a recorded MES call is the day-start Factory Configuration read (E904).

    Entries here are plain URL strings (fake Mes.request appends the url); tuples
    (url, params, js) are accepted too."""
    if isinstance(call, str):
        url = call
    elif isinstance(call, (list, tuple)) and len(call) > 0:
        url = call[0] if isinstance(call[0], str) else (call[1] if len(call) > 1 else None)
    else:
        url = None
    return isinstance(url, str) and url.endswith(FACTORY_CONFIG_PATH)


def _mes_data_calls(calls):
    """Recorded MES calls except the day-start Factory Configuration read."""
    return [c for c in calls if not _is_config_call(c)]


def _mes_config_calls(calls):
    """Day-start Factory Configuration reads within the recorded calls (E913: at most one per turn)."""
    return [c for c in calls if _is_config_call(c)]


# "tu 01/11/2025 den 30/11/2025" (ky ton co them gio "16:03"); en "from .. to .." / ".. to .."
RANGE_VI = re.compile(r"từ (\d\d/\d\d/\d{4})(?: \d\d:\d\d)? đến (\d\d/\d\d/\d{4})")
RANGE_EN = re.compile(r"(\d\d/\d\d/\d{4})(?: \d\d:\d\d)? to (\d\d/\d\d/\d{4})")
# BAI56: "Cau nguoi dung chi o khung_tra_loi, day du vi/en/ko" -> ghi chu kho co ban tieng Han that ("X부터 Y까지")
RANGE_KO = re.compile(r"(\d\d/\d\d/\d{4})(?: \d\d:\d\d)?부터 (\d\d/\d\d/\d{4})(?: \d\d:\d\d)?까지")
WRONG_DATE = "từ 01/01/2020 đến 02/01/2020"


class Mes:
    """Dem MOI luot mes_gateway.request: kiem token (size=1 tren TOKEN_CHECK_PATH) va lay du lieu."""

    def __init__(self):
        self.reset()

    def reset(self):
        self.checks = []
        self.fetches = []

    def count(self):
        return len(self.checks) + len(self.fetches)

    async def request(self, method, url, *, params=None, headers=None, timeout=60, retries=3, cacheable=True, **kw):
        if url.endswith(ss.TOKEN_CHECK_PATH) and (params or {}).get("size") == 1:
            self.checks.append(url)
            return mes_gateway.CachedResponse(200, json.dumps(
                {"data": [{"material": {"code": "M1", "name": "m1"}, "currentQty": 1}]}))
        self.fetches.append(url)
        return mes_gateway.CachedResponse(200, json.dumps({"data": []}))


def _days(frm, to):
    """Ngay 1 cua moi thang trong [frm, to] (kho phai co dong moi thang, neu khong adapter ve API)."""
    out, y, m = [], frm.year, frm.month
    while (y, m) <= (to.year, to.month):
        out.append(date(y, m, 1).isoformat())
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


class Kho:
    """Gia cac ham doc cua dw_reader. snap = ngay ban sao ("dd/mm" hoac "" = khong biet)."""
    asked = []
    snap = "06/10"

    @staticmethod
    async def closed_period(factory, month):
        Kho.asked.append(("ky", factory, month))
        return {"start_vn": datetime(2026, 7, 31, 16, 3), "end_vn": datetime(2026, 8, 31, 16, 5)}

    @staticmethod
    async def stock_month(factory, month):
        Kho.asked.append(("ton", factory, month))
        return {"rows": [{"material_code": "A", "material_name": "Vat tu A", "scope": "warehouse", "unit": "PCS",
                          "closing_qty": 10.0}], "snapshot": Kho.snap}

    @staticmethod
    async def stock_period(factory, month):
        Kho.asked.append(("nxt", factory, month))
        rec = {c: 1.0 for c in dw_reader.STOCK_PERIOD_NUM}
        rec.update(material_code="A", material_name="Vat tu A", start_known=True)
        return {"rows": [rec], "snapshot": Kho.snap}

    @staticmethod
    async def calendar_range_closed(factory, frm, to, now_vn=None):
        Kho.asked.append(("lich", factory, frm, to))
        return {"start_vn": frm, "end_vn": to, "months": dw_reader.months_between(frm, to), "snapshot": Kho.snap}

    @staticmethod
    async def defect_range(factory, frm, to):
        Kho.asked.append(("loi", factory))
        return {"rows": [{"date": d, "line_code": "L1", "model_code": "M1", "symptom_code": "S1",
                          "symptom_name": "xuoc", "qty": 3.0} for d in _days(frm, to)], "snapshot": Kho.snap}

    @staticmethod
    async def po_range(factory, frm, to):
        Kho.asked.append(("po", factory))
        return {"rows": [{"plan_date": d, "line_code": "L1", "model_code": "M1", "po_count": 2.0, "plan_qty": 100.0,
                          "actual_qty": 90.0, "defect_qty": 1.0, "tact_sum": 20.0, "tact_po_count": 2.0}
                         for d in _days(frm, to)], "snapshot": Kho.snap}

    @staticmethod
    async def loss_range(factory, scope, frm, to):
        Kho.asked.append(("dung", factory, scope))
        days = _days(frm, to)
        return {"rows": [{"date": d, "line_code": "L1", "workstation_code": "", "equipment_code": "E1",
                          "equipment_name": "may 1", "process_code": "P1", "productive": True, "count": 1,
                          "minutes": 30.0} for d in days],
                "cal": [{"process_code": "P1", "line_code": "L1", "date": d, "shift": "A", "minutes": 480.0}
                        for d in days],
                "bad_rows": 0, "bad_minutes": 0.0, "cal_bad": 0, "snapshot": Kho.snap}

    @staticmethod
    async def oee_range(factory, frm, to):
        Kho.asked.append(("oee", factory))
        return {"rows": [{"date": d, "line_code": "L1", "work_minutes": 480.0, "line_loss_minutes": 30.0,
                          "out_qty": 100.0, "defect_qty_manual": 1.0, "ideal_minutes": 400.0, "no_tact_qty": 0.0}
                         for d in _days(frm, to)], "snapshot": Kho.snap}


    @staticmethod
    async def warehouse_day_marker(factory, table="defect"):
        # 5febe13f (GS E536/E537): defect/po warehouse paths also require the
        # day marker to reach the last asked day (mes_api_adapter._dw_day_covered:
        # marker >= d_to). Fake dump dated 08/10 (2026), so by the real rule
        # (snapshot minus one day) it covers through 2026-10-07 -- every month
        # this suite asks about. Same pattern as test_b09e1_tester1_bien.py:137-142.
        return date(2026, 10, 7)


class Groq:
    """Fake selector: answers with a real ticket (test_dw_reader_b10f.py:127-141).

    The ticket carries the time frame verbatim from the question, so the real
    select path (ticket_adapter -> kiem_khung) keeps the asked month instead of
    tool_selector._validate dropping from/to (E674) and defaulting to 2026-11.
    Any other tool -> error: only ton_kho / oee go via /analyze here.
    """
    calls = 0
    tool = "ton_kho"

    @staticmethod
    async def chat_async(payload, timeout):
        Groq.calls += 1
        text = json.dumps(payload.get("messages") or [], ensure_ascii=False)
        if "ton_kho" not in text:
            raise RuntimeError("b09e1: chi gia lap lot chon cong cu")
        if Groq.tool == "ton_kho":
            # Time words are copied verbatim from the question (_ticket.py
            # prompt rule). A Vietnamese verbatim in an en/ko question is
            # dropped as foreign_verbatim (hieu_cau) and the warehouse is
            # never read, so pick the month phrase the question itself uses.
            if "2026\uB144 8\uC6D4" in text:
                tf = tk.named_day("2026\uB144 8\uC6D4", month="8\uC6D4", year="2026\uB144")
            elif "August 2026" in text:
                tf = tk.named_day("August 2026", month="August", year="2026")
            else:
                tf = tk.named_day("tháng 8/2026", month="tháng 8", year="2026")
            obj = tk.ticket("ton_kho", tf=tf)
        elif Groq.tool == "oee":
            # Question carries 'thang 11/2025', grouped by line.
            obj = tk.ticket("oee", metrics=["oee"],
                            tf=tk.named_day("tháng 11/2025", month="tháng 11", year="2025"),
                            group_by=["line"])
        else:
            raise RuntimeError("b09e1: chi gia lap ton_kho / oee")
        return {"choices": [{"message": {"content": json.dumps(obj, ensure_ascii=False)}}]}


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




async def fake_record(**kw):
    return None


async def fake_analysis(**kw):
    # LLM "bia" khoang ngay sai: ghi chu co dinh cua kho van phai con nguyen trong chat_text
    return "Nhận xét giả %s." % WRONG_DATE


MES = Mes()
KHO_FUNCS = ("closed_period", "stock_month", "stock_period", "calendar_range_closed", "defect_range", "po_range",
             "loss_range", "oee_range", "warehouse_day_marker")
REAL = {"request": mes_gateway.request, "has_keys": groq_keys.has_keys, "chat_async": groq_keys.chat_async,
        "ENABLED": tool_selector.ENABLED,         "analysis": synthesis.generate_analysis, "ctx": appmod.context_manager, "record": history.record_exchange}
REAL.update({f: getattr(dw_reader, f) for f in KHO_FUNCS})


def install():
    mes_gateway.request = MES.request
    for f in KHO_FUNCS:
        setattr(dw_reader, f, getattr(Kho, f))
    groq_keys.has_keys = lambda: True
    groq_keys.chat_async = Groq.chat_async
    tool_selector.ENABLED = True
    synthesis.generate_analysis = fake_analysis
    appmod.context_manager = Ctx()
    history.record_exchange = fake_record
    logging.getLogger().setLevel(logging.WARNING)


def restore():
    mes_gateway.request = REAL["request"]
    for f in KHO_FUNCS:
        setattr(dw_reader, f, REAL[f])
    groq_keys.has_keys = REAL["has_keys"]
    groq_keys.chat_async = REAL["chat_async"]
    tool_selector.ENABLED = REAL["ENABLED"]
    synthesis.generate_analysis = REAL["analysis"]
    appmod.context_manager = REAL["ctx"]
    history.record_exchange = REAL["record"]
    ss._token_cache.clear()
    for k, v in SAVED.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


def warm(routing, tok=USER_TOK):
    """Cache token am: lan kiem token truoc (trong TOKEN_CHECK_S) da dat cho (token, routing key)."""
    ss._token_cache[(hashlib.sha256(tok.encode("utf-8")).hexdigest(), routing.strip().upper())] = time.monotonic()


def prep(cache, routing, snap="06/10"):
    ss._token_cache.clear()
    if cache == "am":
        warm(routing)
    MES.reset()
    Kho.asked = []
    Kho.snap = snap
    Groq.calls = 0


client = TestClient(appmod.app, raise_server_exceptions=False)


def ask(factory, question, locale="vi", cache="am", tok=USER_TOK, snap="06/10", sid="b09e1"):
    prep(cache, factory, snap)
    ctx = {"factoryCode": factory, "locale": locale, "session_id": sid}
    if tok is not None:
        ctx["mesToken"] = tok
    r = goi_analyze(client, "/analyze", khong_token=tok is None, json={"input": question, "context": ctx},
                    headers={"Authorization": "Bearer " + API_KEY})
    try:
        body = r.json()
    except Exception:
        body = {}
    src = next((b for b in (body.get("blocks") or []) if isinstance(b, dict) and b.get("type") == "source"), None)
    return r.status_code, body, src or {}


def note_range_ok(text, frm, to, en=False, ko=False):
    """Ghi chu co dinh co dung khoang [frm, to] (dd/mm/yyyy)."""
    pat = RANGE_KO if ko else (RANGE_EN if en else RANGE_VI)
    return any(m.group(1) == frm and m.group(2) == to for m in pat.finditer(text or ""))


# ---------------------------------------------------------------- (a) /analyze ton kho
# Cau co ma nha may -> router coi la cau du lieu; en can >= 2 tu chuc nang de locale_detect nhan la tieng Anh
QUESTIONS = {"vi": "tồn kho %s tháng 8/2026", "en": "show the %s stock for the month of August 2026",
             "ko": "%s 2026년 8월 재고"}


def case_stock_analyze(tag=""):
    Groq.tool = "ton_kho"  # ticket carries the Aug 2026 frame; no legacy args
    for fac, code in (("TMS", "FAC01"), ("DJVN", "DJVN1")):
        for lang, q in QUESTIONS.items():
            st, body, src = ask(fac, q % fac, locale=lang)
            name = "%s(a) ton %s %s am" % (tag, fac, lang)
            ct = body.get("chat_text") or ""
            check("%s: HTTP 200 (%s)" % (name, st), st == 200)
            check("%s: doc kho %s (%s)" % (name, code, Kho.asked), ("ton", code, "2026-08") in Kho.asked)
            check("%s: 0 luot MES (kiem %d, lay %d)" % (name, len(MES.checks), len(_mes_data_calls(MES.fetches))),
                  not MES.checks and not _mes_data_calls(MES.fetches))
            check("%s: at most 1 factory config read (%d)" % (name, len(_mes_config_calls(MES.fetches))),
                  len(_mes_config_calls(MES.fetches)) <= 1)
            en = lang != "vi"
            check("%s: ghi chu co khoang ky 31/07/2026 -> 31/08/2026" % name,
                  note_range_ok(ct, "31/07/2026", "31/08/2026", en, lang == "ko"))
            check("%s: ghi chu co ngay ban sao 06/10" % name,
                  ("06/10 사본" in ct) if lang == "ko" else (("bản sao 06/10" in ct) if not en else ("copy of 06/10" in ct)))
            check("%s: block source origin=kho (%s)" % (name, src.get("origin")), src.get("origin") == "kho")
            check("%s: block source snapshot_date 06/10 (%s)" % (name, src.get("snapshot_date")),
                  src.get("snapshot_date") == "06/10")
            check("%s: nhan xet gia van o chat_text (gia lap dung duong LLM)" % name, WRONG_DATE in ct)

    # Cache lanh: dung 1 luot kiem token, 0 luot lay du lieu; origin van "kho" (kiem token khong phai so API)
    st, body, src = ask("TMS", QUESTIONS["vi"] % "TMS", cache="lanh")
    check("%s(a) ton TMS lanh: 1 luot kiem token (%d)" % (tag, len(MES.checks)), len(MES.checks) == 1)
    check("%s(a) ton TMS lanh: 0 luot lay du lieu (%s)" % (tag, _mes_data_calls(MES.fetches)), not _mes_data_calls(MES.fetches))
    check("%s(a) ton TMS lanh: at most 1 factory config read (%d)" % (tag, len(_mes_config_calls(MES.fetches))),
          len(_mes_config_calls(MES.fetches)) <= 1)
    check("%s(a) ton TMS lanh: origin van 'kho', khong 'kho+mes_api' (%s)" % (tag, src.get("origin")),
          src.get("origin") == "kho")
    check("%s(a) ton TMS lanh: cache am sau lan kiem" % tag,
          (hashlib.sha256(USER_TOK.encode()).hexdigest(), "TMS") in ss._token_cache)

    # Ban sao khong ro ngay: ghi "khong ro ngay", source snapshot_date None (khong bia ngay)
    st, body, src = ask("TMS", QUESTIONS["vi"] % "TMS", snap="")
    ct = body.get("chat_text") or ""
    check("%s(a) ban sao rong: 'không rõ ngày' trong ghi chu" % tag, "bản sao không rõ ngày" in ct)
    check("%s(a) ban sao rong: origin kho, snapshot_date None (%s)" % (tag, src),
          src.get("origin") == "kho" and src.get("snapshot_date") is None)


def case_stock_not_kho():
    Groq.tool = "ton_kho"  # ticket carries the Aug 2026 frame; no legacy args
    # FAC01 = MES test: 0 doc kho, 0 kiem token, du cache am
    warm("FAC01")
    st, body, src = ask("FAC01", QUESTIONS["vi"] % "FAC01", cache="am")
    check("(a) FAC01: 0 doc kho (%s)" % Kho.asked, not Kho.asked)
    check("(a) FAC01: 0 kiem token (%d)" % len(MES.checks), not MES.checks)
    check("(a) FAC01: origin khong phai kho (%s)" % src.get("origin"), "kho" not in str(src.get("origin") or ""))
    # Token rong / khoang trang: khong doc kho
    for tok, nm in ((None, "khong token"), ("", "token rong"), ("   ", "token khoang trang")):
        st, body, src = ask("TMS", QUESTIONS["vi"] % "TMS", tok=tok)
        check("(a) TMS %s: 0 doc kho, 0 kiem token (%s / %d)" % (nm, Kho.asked, len(MES.checks)),
              not Kho.asked and not MES.checks)
        check("(a) TMS %s: origin khong co kho (%s)" % (nm, src.get("origin")),
              "kho" not in str(src.get("origin") or ""))


# ---------------------------------------------------------------- (b) /analyze OEE (facts_daily)
def case_oee_analyze(tag=""):
    Groq.tool = "oee"  # ticket carries the Nov 2025 frame + group_by line; no legacy args
    st, body, src = ask("TMS", "OEE theo line tháng 11/2025")
    ct = body.get("chat_text") or ""
    name = "%s(b) OEE TMS am" % tag
    check("%s: HTTP 200 (%s)" % (name, st), st == 200)
    check("%s: doc kho oee (%s)" % (name, Kho.asked), ("oee", "FAC01") in Kho.asked)
    check("%s: 0 luot MES (kiem %d, lay %s)" % (name, len(MES.checks), _mes_data_calls(MES.fetches)),
          not MES.checks and not _mes_data_calls(MES.fetches))
    check("%s: at most 1 factory config read (%d)" % (name, len(_mes_config_calls(MES.fetches))),
          len(_mes_config_calls(MES.fetches)) <= 1)
    check("%s: ghi chu 'OEE từ 01/11/2025 đến 30/11/2025'" % name, "OEE từ 01/11/2025 đến 30/11/2025" in ct)
    check("%s: ghi chu ban sao 06/10" % name, "kho bản sao 06/10" in ct)
    check("%s: block source origin=kho (%s)" % (name, src.get("origin")), src.get("origin") == "kho")
    check("%s: block source snapshot_date 06/10 (%s)" % (name, src.get("snapshot_date")),
          src.get("snapshot_date") == "06/10")


# ---------------------------------------------------------------- (c) 6 ham adapter
def _plan(routing, tok=USER_TOK, **kw):
    p = {"filters": {"factoryCode": routing}, "auth": {"mes_token": tok} if tok else {}}
    p.update(kw)
    return p


# BAI 54 v4: token nguoi hoi chi o khai bao -> tham so `token` de _chay_dich_vu khai nguoi hoi (plan["auth"] bi bo qua)
async def _p_stock(routing, frm, to, token=USER_TOK):
    return await ss.get_supply_service()._stock_from_dw(_plan(routing, tok=token), routing, frm.strftime("%Y-%m"))


async def _p_inout(routing, frm, to, token=USER_TOK):
    return await ss.get_supply_service()._inout_from_dw(_plan(routing, tok=token), routing, frm.strftime("%Y-%m"))


async def _p_defect(routing, frm, to, token=USER_TOK):
    p = _plan(routing, tok=token, template_id="quality.defect.symptom.line", action="statistic", group_by=["line"])
    return await maa.ApiDataAdapter()._defect_from_dw(p, {"from": frm.isoformat(), "to": to.isoformat()})


async def _p_po(routing, frm, to, token=USER_TOK):
    p = _plan(routing, tok=token, template_id="prod.stat.line", action="statistic", group_by=["line"])
    return await maa.ApiDataAdapter()._po_from_dw(p, {"from": frm.isoformat(), "to": to.isoformat()})


async def _p_loss(routing, frm, to, token=USER_TOK):
    return await oe.OeeService()._load_dw(_plan(routing, tok=token), routing, frm.isoformat(), to.isoformat(),
                                          "loss_machine", ["equipment"])


async def _p_oee(routing, frm, to, token=USER_TOK):
    return await oe.OeeService()._load_dw_oee(_plan(routing, tok=token), routing, frm.isoformat(), to.isoformat(), ["line"])


# (ten, ham, ky co dinh?) — ton / nhap-xuat-ton theo ky INVENTORY (Kho.closed_period), con lai theo [frm, to]
PATHS = (("ton", _p_stock, True), ("nhap_xuat_ton", _p_inout, True), ("loi", _p_defect, False),
         ("lenh_sx", _p_po, False), ("dung_may", _p_loss, False), ("oee", _p_oee, False))


from _khai_auth import chay_khai, hai_ca_v5  # noqa: E402 — BAI 54 v5: khai nguoi hoi TUONG MINH, khong doc frame


def run_path(fn, routing, frm, to, cache="am", snap="06/10"):
    prep(cache, routing, snap)
    data_notes.begin()
    res = chay_khai(fn(routing, frm, to), token=USER_TOK)
    return res, data_notes.snapshot(), data_notes.warnings(True, False)


def path_ok(name, fn, fixed, routing, frm, to, snap="06/10", tag=""):
    res, sn, warns = run_path(fn, routing, frm, to, snap=snap)
    text = "\n".join(warns)
    nm = "%s(c) %s %s %s..%s" % (tag, name, routing, frm, to)
    check("%s: doc duoc kho (khong ve API)" % nm, bool(res))
    check("%s: 0 luot MES (kiem %d, lay %d)" % (nm, len(MES.checks), len(_mes_data_calls(MES.fetches))),
          not MES.checks and not _mes_data_calls(MES.fetches))
    check("%s: at most 1 factory config read (%d)" % (nm, len(_mes_config_calls(MES.fetches))),
          len(_mes_config_calls(MES.fetches)) <= 1)
    check("%s: origins == ['kho'] (%s)" % (nm, sn.get("origins")), sn.get("origins") == ["kho"])
    check("%s: snapshot_date %r (%s)" % (nm, snap or None, sn.get("snapshot_date")),
          sn.get("snapshot_date") == (snap or None))
    if fixed:
        rng = ("31/07/2026", "31/08/2026")
    else:
        rng = (frm.strftime("%d/%m/%Y"), to.strftime("%d/%m/%Y"))
    check("%s: ghi chu 'tu %s den %s'" % (nm, rng[0], rng[1]), note_range_ok(text, *rng))
    check("%s: ghi chu ngay ban sao '%s'" % (nm, snap or "không rõ ngày"),
          ("bản sao %s" % (snap or "không rõ ngày")) in text)
    return res, sn, text


def case_paths(tag="", only=None):
    one = (date(2025, 11, 1), date(2025, 11, 30))
    two = (date(2025, 10, 1), date(2025, 11, 30))
    for name, fn, fixed in PATHS:
        if only and name not in only:
            continue
        for routing in ("TMS", "DJVN"):
            path_ok(name, fn, fixed, routing, *one, tag=tag)
            if not fixed:
                path_ok(name, fn, fixed, routing, *two, tag=tag)
        path_ok(name, fn, fixed, "TMS", *one, snap="", tag=tag)
        # snapshot None (kho tra thieu khoa / NULL) cung la "khong ro ngay", khong vo, khong bia ngay
        path_ok(name, fn, fixed, "TMS", *one, snap=None, tag=tag)
        # Cache lanh: dung 1 luot kiem token, 0 luot lay du lieu, origin van chi 'kho'
        res, sn, _w = run_path(fn, "TMS", *one, cache="lanh")
        check("%s(c) %s lanh: 1 kiem token, 0 lay du lieu (%d / %d)" % (tag, name, len(MES.checks),
                                                                       len(_mes_data_calls(MES.fetches))),
              len(MES.checks) == 1 and not _mes_data_calls(MES.fetches))
        check("%s(c) %s lanh: at most 1 factory config read (%d)" % (tag, name, len(_mes_config_calls(MES.fetches))),
              len(_mes_config_calls(MES.fetches)) <= 1)
        check("%s(c) %s lanh: origins ['kho'] (%s)" % (tag, name, sn.get("origins")), sn.get("origins") == ["kho"])
        # FAC01 (MES test): 0 doc kho, 0 luot MES, khong ghi origin kho
        res, sn, _w = run_path(fn, "FAC01", *one)
        check("%s(c) %s FAC01: khong doc kho (%s)" % (tag, name, Kho.asked), res is None and not Kho.asked)
        check("%s(c) %s FAC01: khong origin kho (%s)" % (tag, name, sn.get("origins")),
              "kho" not in sn.get("origins"))


def case_paths_en_ko():
    one = (date(2025, 11, 1), date(2025, 11, 30))
    for name, fn, fixed in PATHS:
        prep("am", "TMS")
        data_notes.begin()
        chay_khai(fn("TMS", *one), token=USER_TOK)
        en = "\n".join(data_notes.warnings(False, False, lang="en"))
        ko = "\n".join(data_notes.warnings(False, False, lang="ko"))
        rng = ("31/07/2026", "31/08/2026") if fixed else ("01/11/2025", "30/11/2025")
        check("(c) %s en: khoang ngay + 'copy of 06/10'" % name, note_range_ok(en, *rng, en=True) and "06/10" in en)
        # BAI56: ghi chu kho co ban ko that (khong con lui ve en), khoang ngay van con. Vong 3 (yeu cau "oee_service:
        # 14 mark_note chua co ko -> chuyen qua ghi_cau"): dung_may / oee cung co ban ko -> ko cho moi duong kho
        check("(c) %s ko: khoang ngay van co (%s)" % (name, ko[:60]), note_range_ok(ko, *rng, ko=True))


# ---------------------------------------------------------------- (d) ghi lai hanh vi
def case_record():
    # Ket qua rong -> app.py chi gan ghi chu khi result la list khac rong (app.py ~2226): kho tra 0 dong thi adapter
    # ve API (khong co ghi chu kho), nen khong co ca "kho rong ma thieu ghi chu". Ghi lai: kho 0 dong -> None.
    real = dw_reader.oee_range

    async def empty(factory, frm, to):
        return {"rows": [], "snapshot": "06/10"}
    dw_reader.oee_range = empty
    try:
        res, sn, warns = run_path(_p_oee, "TMS", date(2025, 11, 1), date(2025, 11, 30))
        check("(d) kho 0 dong -> None (ve API), khong origin kho, khong ghi chu (%s)" % sn.get("origins"),
              res is None and sn.get("origins") == [] and not warns)
    finally:
        dw_reader.oee_range = real


# ---------------------------------------------------------------- (e) dot bien
def _mut(fn, old, new, ns_mod):
    src = textwrap.dedent(inspect.getsource(fn))
    if src.count(old) != 1:
        return None
    ns = dict(vars(ns_mod))
    exec(compile(src.replace(old, new), "<dot_bien>", "exec"), ns)  # noqa: S102
    return ns[fn.__name__]


def caught(fn):
    """Chay fn im lang; True = co it nhat mot check hong (dot bien bi bat)."""
    global fails, total, QUIET
    f0, t0 = fails, total
    QUIET = True
    try:
        fn()
        return fails > f0
    finally:
        fails, total, QUIET = f0, t0, False


def case_mutants():
    # 1. Bo mark_origin o duong OEE (lo hong truoc B09e1)
    real = oe.OeeService.__dict__["_load_dw_oee"]
    m = _mut(real, "data_notes.mark_origin(data_notes.ORIGIN_KHO, snap)", "pass", oe)
    check("(e) tao duoc dot bien bo mark_origin OEE", m is not None)
    if m is not None:
        oe.OeeService._load_dw_oee = m
        try:
            check("(e) dot bien bo mark_origin OEE -> (c) bat duoc", caught(lambda: case_paths(only=("oee",))))
            check("(e) dot bien bo mark_origin OEE -> (b) bat duoc", caught(case_oee_analyze))
        finally:
            oe.OeeService._load_dw_oee = real

    # 2. Bo ghi chu khoang ngay o duong lenh SX
    real = maa.ApiDataAdapter.__dict__["_po_from_dw"]
    # BAI56: ghi chu di qua data_notes.ghi_cau(ma, ...) (cau nam trong khung_tra_loi), khong con mark_note(vi, en)
    m = _mut(real, "data_notes.ghi_cau(", "(lambda *a, **k: None)(", maa)
    check("(e) tao duoc dot bien bo mark_note lenh SX", m is not None)
    if m is not None:
        maa.ApiDataAdapter._po_from_dw = m
        try:
            check("(e) dot bien bo mark_note lenh SX -> (c) bat duoc", caught(lambda: case_paths(only=("lenh_sx",))))
        finally:
            maa.ApiDataAdapter._po_from_dw = real

    # 3. Xoa _token_cache truoc ca "am" -> 0 luot thanh 1 luot kiem token, phai bi bat
    real_warm = globals()["warm"]

    def no_warm(routing, tok=USER_TOK):
        ss._token_cache.clear()
    globals()["warm"] = no_warm
    try:
        check("(e) dot bien xoa _token_cache -> (c) bat duoc", caught(lambda: case_paths(only=("loi",))))
        check("(e) dot bien xoa _token_cache -> (a) bat duoc", caught(case_stock_analyze))
    finally:
        globals()["warm"] = real_warm


try:
    install()
    case_stock_analyze()
    case_stock_not_kho()
    case_oee_analyze()
    case_paths()
    case_paths_en_ko()
    case_record()
    case_mutants()
finally:
    restore()

# BAI 54 v5: hai ca bat buoc cua bo (khai A + plan/tham so khong mang A -> MES nhan A; tham so B -> Tron)
for _t, _ok, _info in hai_ca_v5('api', 'supply', 'oee'):
    check(_t, _ok)
print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
print("Passed: %d/%d" % (total - fails, total))
if fails == 0:
    print("DAT — 0 loi")
sys.exit(1 if fails else 0)
