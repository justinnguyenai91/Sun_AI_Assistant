# -*- coding: utf-8 -*-
"""B11b2 — noi hoi sau vao chat: POST /analyze THAT qua TestClient (app.app), tool_selector THAT (ENABLED).

Chi thay: groq_keys (dem luot, moi luot = loi), llm_router.route_llm (tra loi bang cu gia), intent_parser.parse,
generate_analysis, context_manager (bo nho), mes_gateway.request (kiem token: 200 / 403), dw_reader.snapshot_date
va dw_reader.hoi_sau (dem cau SQL kho; hoi_sau gia chay hs.phan_tich THAT tren run gia -> moi so tu phan_tich).
Phu: dinh tuyen bang luat (0 luot LLM), line tu cau / ngu canh, hoi lai thieu line / ky, cong token / routing /
DW tat -> about_result cu + ghi chu + 0 SQL kho, DJVN -> DJVN1, H7=a (cat / tu choi / khong cat / ban sao None),
line khong ro [45, 50], khong lui about_result / liet ke loi, regex (2000 ky tu, NBSP, khong dau, tieng Anh,
surrogate / NUL), so NaN / Inf -> None, bang rong bao ro, linh kien khong cong chung loi san pham.
Chay:  python tests/test_hoi_sau_chat.py   (tu thu muc Backend). Khong goi Groq / MES / sun_dw / Redis / DB.
"""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import asyncio
import io
import json
import logging
import math
import os
import sys
import time
from datetime import date
from decimal import Decimal

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

PROD_TMS = "http://172.17.0.1:19083"
PROD_DJVN = "http://172.17.0.1:19084"
TEST_FAC = "http://113.test:9082"
TEST_DJVN = "http://113.test:9083"
BASES = {"TMS": PROD_TMS, "FAC01_PROD": PROD_TMS, "DJVN": PROD_DJVN, "DJVN1_PROD": PROD_DJVN,
         "FAC01": TEST_FAC, "FAC01_TEST": TEST_FAC, "FAC01_CLOUD": TEST_FAC,
         "DJVN1": TEST_DJVN, "DJVN1_TEST": TEST_DJVN, "DJVN1_CLOUD": TEST_DJVN}
USER_TOK = "tokB11b2-Nguoi-Hoi-77cd"
SVC_TOK = "tokB11b2-DichVu-0000"
API_KEY = "khoa-thu-b11b2"

ENV = {
    "BACKEND": "groq", "API_KEYS": API_KEY, "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true",
    "DW_READ_ENABLED": "true", "DW_READ_DSN": "postgresql://sun_reader@sun_dw:5432/sun_core",
    "DW_READER_PASSWORD": "Pw!b11b2#x", "MES_FACTORY_BASE_URLS": json.dumps(BASES),
    "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
    "EXTERNAL_API_TOKEN": SVC_TOK,
    "DATABASE_ENABLED": "false", "DATABASE_URL": "postgresql://b11b2:x@127.0.0.1:1/khong_co",
}
POP = ("DW_READ_TIMEOUT_S", "MES_FACTORY_DEFAULT_PARAMS", "MES_API_TOKEN", "OEE_API_TOKEN")
SAVED = {k: os.environ.get(k) for k in list(ENV) + list(POP)}
os.environ.update(ENV)
for _k in POP:
    os.environ.pop(_k, None)

from fastapi.testclient import TestClient  # noqa: E402

from app import app as appmod  # noqa: E402
from app import history  # noqa: E402
from app import response_blocks as rb  # noqa: E402
from app.adapters import dw_reader, hoi_sau_service as hss, mes_gateway  # noqa: E402
from app.adapters import supply_service as ss  # noqa: E402
from app.ai import groq_keys, llm_router, synthesis  # noqa: E402
from app.dw import hoi_sau as hs  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402

fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


# ----------------------------------------------------------------------------- gia lap
class Mes:
    def __init__(self):
        self.reset()

    def reset(self):
        self.checks = []    # (url, Authorization, month)
        self.fetches = []
        self.status = 200

    async def request(self, method, url, *, params=None, headers=None, timeout=60, retries=3, cacheable=True, **kw):
        auth = (headers or {}).get("Authorization") or ""
        if url.endswith(ss.TOKEN_CHECK_PATH) and (params or {}).get("size") == 1:
            self.checks.append((url, auth, (params or {}).get("month")))
            if self.status != 200:
                return mes_gateway.CachedResponse(self.status, json.dumps({"error": "x"}))
            return mes_gateway.CachedResponse(200, json.dumps(
                {"data": [{"material": {"code": "M1", "name": "m1"}, "currentQty": 1}]}))
        self.fetches.append((url, auth))
        return mes_gateway.CachedResponse(200, json.dumps({"data": []}))


def run_gia(chi_so, mode="du"):
    """run(sql, params) gia cho hs.phan_tich: mau + tu co dinh. mode 'rong' = khong nghi pham, 'nan' = NaN o tu."""
    def run(sql, params):
        if sql == hs.sql_cham_diem(chi_so):
            rows = [("mau", None, None, True, 1000, 10, 1000), ("mau", None, None, False, 4000, 28, 4000)]
            if mode == "rong":
                return rows
            if chi_so == "loi":
                rows += [("tu", "symptom", "S1", True, 50, 5, None), ("tu", "symptom", "S1", False, 40, 4, None),
                         ("tu", "symptom", "S2", True, 5, 1, None), ("tu", "symptom", "S2", False, 40, 4, None),
                         # linh kien: so rat lon (met) -> neu xep chung se chiem dau bang loi san pham
                         ("tu", "part_material", "P1", True, 900.5, 3, None),
                         ("tu", "part_material", "P1", False, 100, 3, None)]
                if mode == "nan":
                    rows.append(("tu", "symptom", "SNAN", True, Decimal("NaN"), 1, None))
            else:
                rows += [("tu", "equipment", "E1", True, 120, 4, None), ("tu", "equipment", "E1", False, 60, 2, None),
                         ("tu", "work_station", "W1", True, 30, 1, None)]
            return rows
        if sql == hs.sql_lich():
            return [(date(2026, 9, 1), True, 480, "A,B", 30, 2, 3, 12, "A", 500)]
        return []
    return run


class Kho:
    snap = date(2026, 10, 3)
    snap_exc = None
    line_ids = None      # None = dung 1 nut (50); list = DwLineKhongRo(ids)
    mode = "du"
    hoi_exc = None
    calls = []

    @staticmethod
    async def snapshot_date(factory):
        Kho.calls.append(("snap", factory))
        if Kho.snap_exc:
            raise Kho.snap_exc
        return Kho.snap

    @staticmethod
    async def hoi_sau(factory, chi_so, line_code, model, d0, d1):
        Kho.calls.append(("hoi_sau", factory, chi_so, line_code, model, d0, d1))
        if Kho.hoi_exc:
            raise Kho.hoi_exc
        if Kho.line_ids is not None:
            raise dw_reader.DwLineKhongRo(factory, line_code, Kho.line_ids)
        out = hs.phan_tich(factory, chi_so, 50, model, d0, d1, run_gia(chi_so, Kho.mode))
        out["line_code"] = line_code
        return out


class Groq:
    calls = 0

    @staticmethod
    async def chat_async(payload, timeout):
        Groq.calls += 1
        raise RuntimeError("b11b2: hoi sau khong duoc goi LLM chon cong cu")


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


async def fake_intent(query):
    return {"intent": "statistic", "source": "b11b2"}


async def fake_record(**kw):
    return None


async def fake_analysis(**kw):
    return "nhan xet gia"


ROUTE_CALLS = []


def fake_route(messages, *a, **kw):
    ROUTE_CALLS.append(messages)
    return "TRA LOI BANG CU GIA"


class LogCap(logging.Handler):
    def __init__(self):
        super().__init__(logging.INFO)
        self.lines = []

    def emit(self, record):
        try:
            self.lines.append(record.getMessage())
        except Exception:
            self.lines.append(str(record.msg))


MES = Mes()
CAP = LogCap()
REAL = {
    "request": mes_gateway.request, "snapshot_date": dw_reader.snapshot_date, "hoi_sau": dw_reader.hoi_sau,
    "has_keys": groq_keys.has_keys, "chat_async": groq_keys.chat_async, "ENABLED": ts.ENABLED,
    "parse": appmod.intent_parser.parse, "analysis": synthesis.generate_analysis,
    "ctx": appmod.context_manager, "record": history.record_exchange, "route": llm_router.route_llm,
}


def install():
    mes_gateway.request = MES.request
    dw_reader.snapshot_date = Kho.snapshot_date
    dw_reader.hoi_sau = Kho.hoi_sau
    groq_keys.has_keys = lambda: True
    groq_keys.chat_async = Groq.chat_async
    ts.ENABLED = True
    appmod.intent_parser.parse = fake_intent
    synthesis.generate_analysis = fake_analysis
    appmod.context_manager = Ctx()
    history.record_exchange = fake_record
    llm_router.route_llm = fake_route
    logging.getLogger().addHandler(CAP)
    logging.getLogger().setLevel(logging.INFO)


def restore():
    mes_gateway.request = REAL["request"]
    dw_reader.snapshot_date = REAL["snapshot_date"]
    dw_reader.hoi_sau = REAL["hoi_sau"]
    groq_keys.has_keys = REAL["has_keys"]
    groq_keys.chat_async = REAL["chat_async"]
    ts.ENABLED = REAL["ENABLED"]
    appmod.intent_parser.parse = REAL["parse"]
    synthesis.generate_analysis = REAL["analysis"]
    appmod.context_manager = REAL["ctx"]
    history.record_exchange = REAL["record"]
    llm_router.route_llm = REAL["route"]
    logging.getLogger().removeHandler(CAP)
    for k, v in SAVED.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


client = TestClient(appmod.app, raise_server_exceptions=False)


def reset(snap=date(2026, 10, 3), saved=None):
    ss._token_cache.clear()
    MES.reset()
    Kho.snap, Kho.snap_exc, Kho.line_ids, Kho.mode, Kho.hoi_exc = snap, None, None, "du", None
    Kho.calls = []
    Groq.calls = 0
    CAP.lines = []
    ROUTE_CALLS.clear()
    Ctx.saved = dict(saved or {})


def ask(text, factory="TMS", tok=USER_TOK, tok_key="mesToken", snap=date(2026, 10, 3), saved=None, sid="b11b2"):
    reset(snap, saved)
    ctx = {"locale": "vi", "session_id": sid}
    if factory:
        ctx["factoryCode"] = factory
    if tok_key and tok is not None:
        ctx[tok_key] = tok
    r = goi_analyze(client, "/analyze", khong_token=not (tok_key and tok is not None), json={"input": text, "context": ctx},
                    headers={"Authorization": "Bearer " + API_KEY})
    try:
        body = r.json()
    except Exception:
        body = {}
    return r.status_code, body


def tables(body):
    return [b for b in (body.get("blocks") or []) if b.get("type") == "table"]


def suspects(body):
    return [b for b in tables(body) if b.get("role") == "suspects"]


def kho_sql():
    return len(Kho.calls)


def hoi_sau_calls():
    return [c for c in Kho.calls if c[0] == "hoi_sau"]


def text_of(body):
    return str(body.get("chat_text") or "")


def is_fallback(body):
    return ((body.get("intent") or {}).get("source") == "hoi_sau_ve_duong_cu"
            and "TRA LOI BANG CU GIA" in text_of(body))


Q9 = "vì sao lỗi line FC01 tháng 9/2026 tăng?"

try:
    install()

    # ------------------------------------------------------------------ 1. co line, token dat (TMS -> FAC01)
    code, body = ask(Q9)
    check("1 HTTP 200 (%s)" % code, code == 200)
    check("1 0 luot LLM chon cong cu (%d)" % Groq.calls, Groq.calls == 0)
    check("1 log hoi sau bang luat", any("hoi sau (nhan bang luat" in ln for ln in CAP.lines))
    check("1 1 lan kiem token qua base PROD TMS, token nguoi hoi, thang 2026-09 (%s)" % MES.checks,
          len(MES.checks) == 1 and MES.checks[0][0] == PROD_TMS + "/api/rest/v1" + ss.TOKEN_CHECK_PATH
          and MES.checks[0][1] == "Bearer " + USER_TOK and MES.checks[0][2] == "2026-09")
    hc = hoi_sau_calls()
    check("1 doc kho FAC01 loi FC01 2026-09-01..30 (%s)" % hc,
          hc == [("hoi_sau", "FAC01", "loi", "FC01", None, date(2026, 9, 1), date(2026, 9, 30))])
    check("1 0 goi API MES khac (%s)" % MES.fetches, not MES.fetches)
    sp = suspects(body)
    check("1 dung 2 bang nghi pham (%s)" % [b.get("title") for b in sp], len(sp) == 2)
    if len(sp) == 2:
        r0, r1 = sp[0]["rows"], sp[1]["rows"]
        check("1 bang 1 = loi san pham S1, S2 (khong co P1) (%s)" % [(r["code"], r["rank"]) for r in r0],
              [r["code"] for r in r0] == ["S1", "S2"])
        check("1 bang 2 = linh kien P1 rieng, hang bat dau 1", [(r["code"], r["rank"]) for r in r1] == [("P1", 1)])
        check("1 bang linh kien co cot Don vi (vat tu)", "vật tư" in str(r1[0].get("unit")))
        check("1 bang loi sp don vi sp", r0[0].get("unit") == "sp lỗi / sp")
        cols1 = [c["key"] for c in sp[1]["columns"]]
        check("1 cot unit nhan 'Đơn vị'", any(c["key"] == "unit" and c["label"] == "Đơn vị" for c in sp[1]["columns"]))
        check("1 khong lo cot section", "section" not in cols1)
        # so tu phan_tich: ty le ky S1 = 50/1000, nen 40/4000 -> chenh 0.04
        check("1 diem S1 = 0.05 - 0.01 (%r)" % r0[0].get("score"), abs(r0[0]["score"] - 0.04) < 1e-12)
        check("1 he so S1 = 5 (%r)" % r0[0].get("ratio"), abs(r0[0]["ratio"] - 5.0) < 1e-12)
        check("1 linh kien khong cong vao loi san pham: so ky S1 = 50", r0[0]["period_qty"] == 50.0)
    cal = [b for b in tables(body) if b.get("role") == "calendar_workforce"]
    check("1 co khoi lich / nhan luc (2 dong ky + nen)", len(cal) == 1 and len(cal[0]["rows"]) == 2)
    t = text_of(body)
    check("1 ghi chu nguon 'kho bản sao 03/10 (FAC01)' + 'lệch MES' (%r)" % t[:300],
          "Nguồn: kho bản sao 03/10 (FAC01)" in t and "lệch MES" in t)
    check("1 khong cat ky (d1 30/09 < ban sao 03/10)", "vượt ngày bản sao" not in t)
    check("1 log [DW] hoi sau", any("[DW] hoi sau" in ln for ln in CAP.lines))
    check("1 khong NaN trong JSON", "NaN" not in json.dumps(body))

    # ------------------------------------------------------------------ 1b. chi_so dung -> 1 bang
    code, body = ask("tại sao dừng máy line FC01 tháng 9/2026 nhiều vậy")
    sp = suspects(body)
    check("1b dung: HTTP 200, 1 bang nghi pham (%s)" % [b.get("title") for b in sp], code == 200 and len(sp) == 1)
    check("1b dung: kho goi chi_so dung", [c[2] for c in hoi_sau_calls()] == ["dung"])
    if sp:
        check("1b dung: E1 xep dau, don vi phut", sp[0]["rows"][0]["code"] == "E1"
              and "phút" in sp[0]["rows"][0]["unit"])

    # ------------------------------------------------------------------ 2. line tu ngu canh (dung 1 line)
    saved = {"factory_code": "TMS", "line_codes": ["FC01"], "last_entity": "defect",
             "last_time_from": "2026-09-01", "last_time_to": "2026-09-30"}
    code, body = ask("vì sao lỗi tăng vậy?", saved=saved)
    hc = hoi_sau_calls()
    check("2 line FC01 + ky tu ngu canh (%s)" % hc,
          code == 200 and len(hc) == 1 and hc[0][3] == "FC01" and hc[0][5:] == (date(2026, 9, 1), date(2026, 9, 30)))
    check("2 0 luot LLM", Groq.calls == 0)

    # ------------------------------------------------------------------ 3. thieu line -> hoi lai
    code, body = ask("vì sao lỗi tháng 9/2026 tăng?")
    check("3 thieu line: hoi lai (%s)" % (body.get("intent"),),
          code == 200 and (body.get("intent") or {}).get("source") == "hoi_sau_line" and "line nào" in text_of(body))
    check("3 thieu line: 0 SQL kho, 0 kiem token", kho_sql() == 0 and not MES.checks)
    saved2 = dict(saved, line_codes=["FC01", "FC02"])
    code, body = ask("vì sao lỗi tăng vậy?", saved=saved2)
    check("3 ngu canh 2 line -> hoi lai kem danh sach", (body.get("intent") or {}).get("source") == "hoi_sau_line"
          and "FC01" in text_of(body) and "FC02" in text_of(body) and kho_sql() == 0)

    # ------------------------------------------------------------------ 4. thieu ky -> hoi lai
    code, body = ask("vì sao lỗi line FC01 tăng?")
    check("4 thieu ky: needs_period (%s)" % body.get("needs_period"), code == 200 and body.get("needs_period") is True)
    check("4 thieu ky: 0 SQL kho", kho_sql() == 0)

    # ------------------------------------------------------------------ 5. ve duong cu (0 SQL kho)
    for tag, kw in (("khong token", {"tok": None}), ("token khoang trang", {"tok": "   "}),
                    ("FAC01 (MES test)", {"factory": "FAC01"}), ("DJVN1 (MES test)", {"factory": "DJVN1"})):
        code, body = ask(Q9, **kw)
        if "token" in tag:
            # B111: luat B1 — luot khong token (None / khoang trang) -> "can dang nhap MES", khong tra bang cu,
            # khong dong du lieu (truoc: tra about_result tu bang cu khi khong token)
            _pr = body.get("planner_result") or {}
            check("5 %s: HTTP 200 + mes_login_required + 'đăng nhập MES', khong bang cu, 0 dong du lieu (%r)"
                  % (tag, text_of(body)[:120]),
                  code == 200 and body.get("error") == "mes_login_required" and "đăng nhập MES" in text_of(body)
                  and not is_fallback(body) and "Phân tích nguyên nhân" not in text_of(body)
                  and not (_pr.get("data") or []))
            check("5 %s: 0 luot MES (%s)" % (tag, MES.fetches if hasattr(MES, "fetches") else "-"),
                  not getattr(MES, "fetches", []) and not MES.checks)
        else:
            check("5 %s: HTTP 200 + about_result cu + ghi chu (%r)" % (tag, text_of(body)[:160]),
                  code == 200 and is_fallback(body) and "Phân tích nguyên nhân" in text_of(body))
        check("5 %s: 0 SQL kho (%s), 0 kiem token (%s)" % (tag, Kho.calls, MES.checks),
              kho_sql() == 0 and not MES.checks)
    # B62 H72=b (chu SP 19/10): token CO ma hong -> no_permission ngay, khong chay duong cu bang token dich vu
    code, body = ask(Q9, tok="ab cd")
    check("5 token hong: no_permission (%s, %r)" % (body.get("error"), text_of(body)[:80]),
          code == 200 and body.get("error") == "no_permission")
    check("5 token hong: 0 SQL kho (%s), 0 kiem token (%s)" % (Kho.calls, MES.checks), kho_sql() == 0 and not MES.checks)
    # token bi MES tu choi: kiem TRUOC khi doc kho -> 0 SQL kho
    reset()
    MES_STATUS = 403
    ss._token_cache.clear()
    Kho.calls = []
    MES.reset()
    MES.status = 403
    r = goi_analyze(client, "/analyze", json={"input": Q9, "context": {"factoryCode": "TMS", "mesToken": USER_TOK,
                                                                 "session_id": "b11b2"}},
                    headers={"Authorization": "Bearer " + API_KEY})
    body = r.json()
    check("5 token bi tu choi (403): about_result cu + ghi chu (%r)" % text_of(body)[:120],
          r.status_code == 200 and is_fallback(body) and "MES không xác nhận quyền" in text_of(body))
    check("5 token bi tu choi: 1 lan kiem, 0 SQL kho (%s)" % Kho.calls, len(MES.checks) == 1 and kho_sql() == 0)
    # DW tat
    os.environ["DW_READ_ENABLED"] = "0"
    code, body = ask(Q9)
    os.environ["DW_READ_ENABLED"] = "true"
    check("5 DW tat: about_result cu + ghi chu, 0 SQL kho, 0 kiem token",
          code == 200 and is_fallback(body) and kho_sql() == 0 and not MES.checks)
    # kho loi
    reset()
    code, body = (None, None)
    Kho.snap_exc = dw_reader.DwUnavailable("qua thoi gian")
    ss._token_cache.clear()
    r = goi_analyze(client, "/analyze", json={"input": Q9, "context": {"factoryCode": "TMS", "mesToken": USER_TOK,
                                                                 "session_id": "b11b2"}},
                    headers={"Authorization": "Bearer " + API_KEY})
    body = r.json()
    check("5 kho loi: about_result cu + ghi chu 'Không đọc được kho' (%r)" % text_of(body)[:120],
          r.status_code == 200 and is_fallback(body) and "Không đọc được kho" in text_of(body))
    check("5 kho loi: khong goi hoi_sau sau khi snapshot loi", not hoi_sau_calls())

    # ------------------------------------------------------------------ 6. DJVN -> DJVN1 rieng; thieu nha may
    code, body = ask(Q9, factory="DJVN")
    hc = hoi_sau_calls()
    check("6 DJVN: kho doc DJVN1, kiem token qua base PROD DJVN (%s / %s)" % (hc, MES.checks),
          code == 200 and len(hc) == 1 and hc[0][1] == "DJVN1" and ("snap", "DJVN1") in Kho.calls
          and MES.checks and MES.checks[0][0].startswith(PROD_DJVN))
    check("6 DJVN: ghi chu nguon DJVN1", "(DJVN1)" in text_of(body))
    code, body = ask(Q9, factory=None)
    check("6 thieu factoryCode: hoi nha may, khong roi ve FAC01 (%s)" % body.get("needs_factory"),
          code == 200 and body.get("needs_factory") is True and kho_sql() == 0 and not MES.checks)

    # ------------------------------------------------------------------ 7. H7=a
    code, body = ask("vì sao lỗi line FC01 tháng 10/2026 tăng?", snap=date(2026, 10, 3))
    hc = hoi_sau_calls()
    t = text_of(body)
    check("7 vat qua ban sao: cat d1 = 02/10 (%s)" % hc,
          len(hc) == 1 and hc[0][5:] == (date(2026, 10, 1), date(2026, 10, 2)))
    check("7 vat qua ban sao: ghi chu ky da cat (%r)" % t[:400],
          "vượt ngày bản sao kho 03/10/2026" in t and "chỉ tính tới 02/10/2026" in t)
    check("7 thang mo: kiem token gui thang d1 2026-10 (%s)" % MES.checks,
          len(MES.checks) == 1 and MES.checks[0][2] == "2026-10")
    code, body = ask("vì sao lỗi line FC01 tháng 10/2026 tăng?", snap=date(2026, 9, 15))
    t = text_of(body)
    check("7 ca ky sau ban sao: tu choi, neu ngay ban sao, 0 hoi_sau (%r)" % t[:200],
          code == 200 and (body.get("intent") or {}).get("source") == "hoi_sau" and "15/09/2026" in t
          and "14/09/2026" in t and not hoi_sau_calls())
    code, body = ask(Q9, snap=date(2026, 10, 1))
    hc = hoi_sau_calls()
    check("7 d1 = ban sao - 1: khong cat (%s)" % hc,
          len(hc) == 1 and hc[0][6] == date(2026, 9, 30) and "vượt ngày bản sao" not in text_of(body))
    code, body = ask(Q9, snap=None)
    check("7 ban sao None: ve duong cu + ghi chu ro, 0 hoi_sau (%r)" % text_of(body)[:120],
          is_fallback(body) and "ngày bản sao" in text_of(body) and not hoi_sau_calls())

    # ------------------------------------------------------------------ 8. line khong ro [45, 50]
    reset()
    Kho.line_ids = [45, 50]
    r = goi_analyze(client, "/analyze", json={"input": Q9, "context": {"factoryCode": "DJVN", "mesToken": USER_TOK,
                                                                 "session_id": "b11b2"}},
                    headers={"Authorization": "Bearer " + API_KEY})
    body = r.json()
    check("8 line 2 nut: bao danh sach 45, 50, khong doan (%r)" % text_of(body)[:200],
          r.status_code == 200 and "45, 50" in text_of(body) and not suspects(body))
    reset()
    Kho.line_ids = []
    r = goi_analyze(client, "/analyze", json={"input": Q9, "context": {"factoryCode": "TMS", "mesToken": USER_TOK,
                                                                 "session_id": "b11b2"}},
                    headers={"Authorization": "Bearer " + API_KEY})
    check("8 line 0 nut: bao khong tim thay", "Không tìm thấy line FC01" in text_of(r.json()))

    # ------------------------------------------------------------------ 9. khong lui
    sv = {"factory_code": "TMS", "last_entity": "production", "last_time_from": "2026-09-01",
          "last_time_to": "2026-09-30"}
    p = asyncio.run(ts.select("vì sao thấp vậy?", sv))
    check("9 'vi sao thap' sau bang san luong -> about_result (%s)" % p, p == {"kind": "about_result"})
    code, body = ask("vì sao thấp vậy?", saved=sv)
    check("9 'vi sao thap' qua /analyze: tra loi bang cu, 0 SQL kho",
          code == 200 and "TRA LOI BANG CU GIA" in text_of(body) and kho_sql() == 0
          and (body.get("intent") or {}).get("source") == "rewriter")
    # E300 (E312/E554): hoi_sau selection is ticket-first; classification
    # is the LLM ticket's job, so these turns carry no hoi_sau ticket and
    # the rule-params path builds no hoi_sau plan for them.
    for q in ("liệt kê lỗi line FC01 tháng 9/2026", "top 5 lỗi tháng 9/2026 theo line", "tỷ lệ lỗi line FC01",
              "vì sao sản lượng line FC01 thấp", "tại sao số này không đúng", "vì sao phải dùng máy mới",
              "nếu tăng ca thì sao", "khắc phục lỗi NG lực thế nào"):
        check("9 khong phai hoi sau: %r" % q,
              ts._rule_tool_params({"kind": "data", "tool": "loi", "args": {}}, q, {}) is None)

    # ------------------------------------------------------------------ 10. phieu (E300)
    # E300 (E312/E554): the old regex-extraction pins now run on hand
    # tickets through _rule_tool_params; the question text varies and
    # must not change the plan. Same (chi_so, line) expectations.
    def _hs10(items, chi_so):
        return {"kind": "data", "tool": "hoi_sau", "entity": "root_cause", "args": {},
                "khung": {"chi_so": chi_so,
                          "doi_tuong": [{"loai": k, "nguyen_van": v} for k, v in items]}}
    for q, items, chi_so, want in (
            ("vì\xa0sao lỗi line\xa0FC01 tháng 9/2026", (("line", "FC01"),), ["defect_count"], ("loi", "FC01")),
            ("vi sao loi line FC01 thang 9/2026", (("line", "FC01"),), ["defect_count"], ("loi", "FC01")),
            ("tai sao dung may chuyen CA01", (("line", "CA01"),), ["downtime_hours"], ("dung", "CA01")),
            ("why did defects rise on line FC01 in September 2026", (("line", "FC01"),), ["defect_count"], ("loi", "FC01")),
            ("why so much downtime on line FC01", (("line", "FC01"),), ["downtime_hours"], ("dung", "FC01")),
            ("nguyên nhân NG tăng ở line 3", (("line", "3"),), ["defect_count"], ("loi", "3")),
            ("VÌ SAO LỖI LINE FC01 TĂNG", (("line", "FC01"),), ["defect_count"], ("loi", "FC01")),
            ("vì sao lỗi model 10109-CA0 line FC01 tăng", (("line", "FC01"), ("model", "10109-CA0")), ["defect_count"], ("loi", "FC01"))):
        p = ts._rule_tool_params(_hs10(items, chi_so), q, {})
        got = (p["args"].get("chi_so"), p["args"].get("line")) if p else None
        check("10 %r -> %s (duoc %s)" % (q, want, got), got == want)
    p = ts._rule_tool_params(_hs10((("line", "FC01"), ("model", "10109-CA0")), ["defect_count"]),
                             "vì sao lỗi model 10109-CA0 line FC01 tăng", {})
    check("10 model 10109-CA0 (%s)" % (p or {}).get("args"), p and p["args"].get("model") == "10109-CA0")
    check("10 'tang' khong bi coi la NG (phieu khong phai hoi_sau -> khong ke hoach hoi_sau)",
          ts._rule_tool_params({"kind": "data", "tool": "san_luong", "args": {}}, "vì sao sản lượng tăng", {}) is None)
    # E300 GS H64: line ask-back moved to app.py B11b2 - a bad line code
    # never enters args['line']; the planner sets no missing here, app.py
    # asks back when args.line stays empty (app.py ~5817).
    for bad in ("FC\ud80001", "\x00FC01", "FC\x0001"):
        p = ts._rule_tool_params(_hs10((("line", bad),), ["defect_count"]), "vì sao lỗi line " + bad, {})
        check("10 line hong %r -> thieu line (khong nhan ma la)" % bad,
              p is not None and p.get("tool") == "hoi_sau"
              and not str((p.get("args") or {}).get("line") or "").strip()
              and not any(bad in str(x) for x in (p.get("line_options") or [])))
    p = ts._rule_tool_params(_hs10((), ["defect_count"]), "vì sao lỗi tăng",
                             {"line_codes": ["\x00FC01", "FC\ud800"]})
    check("10 line ngu canh co NUL / surrogate -> bo, hoi lai",
          p is not None and p.get("tool") == "hoi_sau"
          and not str((p.get("args") or {}).get("line") or "").strip()
          and not any(b in str(x) for b in ("\x00FC01", "FC\ud800")
                      for x in (p.get("line_options") or [])))
    # Reverse: two valid lines in context still ask back at the planner.
    p = ts._rule_tool_params(_hs10((), ["defect_count"]), "vì sao lỗi tăng",
                             {"line_codes": ["FC01", "FC02"]})
    check("10 two valid lines in context -> ask back with 2 options",
          p is not None and p.get("missing") == ["line"]
          and p.get("line_options") == ["FC01", "FC02"])
    for long_q in ("vì sao " + "line " * 400, "a" * 2000, "line" + " " * 1996 + "x", "vì sao lỗi " + "1" * 1990,
                   "model" + "-" * 1995, "vì sao lỗi line " + "\xa0" * 1984):
        t0 = time.monotonic()
        ts._rule_tool_params(_hs10((("line", "FC01"),), ["defect_count"]), long_q, {})
        check("10 cau dai %d ky tu < 0.5 s (%.3f s)" % (len(long_q), time.monotonic() - t0),
              time.monotonic() - t0 < 0.5)
    t0 = time.monotonic()
    ts._rule_tool_params(_hs10((("line", "FC01"),), ["defect_count"]), "vì sao lỗi " + "line " * 100000, {})
    check("10 cau 500k ky tu khong doc cau, < 0.5 s", time.monotonic() - t0 < 0.5)
    code, body = ask("vì sao lỗi line FC\ud80001 tháng 9/2026")
    check("10 POST surrogate trong line: khong 500, hoi lai line (%s)" % code,
          code == 200 and (body.get("intent") or {}).get("source") == "hoi_sau_line" and kho_sql() == 0)
    code, body = ask("vì sao lỗi line FC01\x00 tháng 9/2026")
    check("10 POST NUL sau line: khong 500 (%s)" % code, code == 200)

    # ------------------------------------------------------------------ 11. so: NaN / Inf, bang rong
    reset()
    Kho.mode = "nan"
    r = goi_analyze(client, "/analyze", json={"input": Q9, "context": {"factoryCode": "TMS", "mesToken": USER_TOK,
                                                                 "session_id": "b11b2"}},
                    headers={"Authorization": "Bearer " + API_KEY})
    body = r.json()
    rows = [x for b in suspects(body) for x in b["rows"]]
    nanr = [x for x in rows if x.get("code") == "SNAN"]
    check("11 NaN trong tu: HTTP 200, khong 'NaN' trong JSON", r.status_code == 200 and "NaN" not in r.text)
    check("11 NaN -> so ky 0 (phan_tich coi NULL), khong hien NaN (%s)" % nanr,
          len(nanr) == 1 and all(not (isinstance(v, float) and not math.isfinite(v)) for v in nanr[0].values()))
    fake = {"chi_so": "loi", "line_code": "FC01", "model_code": None, "ky": [date(2026, 9, 1), date(2026, 9, 30)],
            "nen": [date(2026, 8, 4), date(2026, 8, 31)],
            "nghi_pham": [{"loai": "symptom", "ma": "X", "chenh_lech": float("nan"), "ty_le_ky": float("inf"),
                           "ty_le_nen": float("-inf"), "he_so": float("nan"), "so_ky": 1.0, "so_nen": None,
                           "du_mau": True, "bang_chung": {"walk": []}}],
            "nghi_pham_linh_kien": [], "lich_nhan_luc": {"ky": {"phut_tb_ngay_co_lich": float("nan")}, "nen": {}}}
    fr = hss.phang_hoa(fake)
    x = [r for r in fr if r["section"] == hss.SECTION_LOI_SP][0]
    check("11 phang_hoa: NaN / Inf -> None (%s)" % x,
          x["score"] is None and x["period_rate"] is None and x["baseline_rate"] is None and x["ratio"] is None)
    check("11 phang_hoa: lich NaN -> None", [r for r in fr if r["section"] == hss.SECTION_LICH][0]
          ["plan_minutes_avg"] is None)
    check("11 phang_hoa: khong nut graph -> reached_from_line None (khong phai False)", x["reached_from_line"] is None)
    blk = rb._root_cause_tables(fr)
    check("11 bang linh kien rong -> khong ve bang 0 dong (%s)" % [b["title"] for b in blk],
          [b["role"] for b in blk] == ["suspects", "calendar_workforce"])
    reset()
    Kho.mode = "rong"
    r = goi_analyze(client, "/analyze", json={"input": Q9, "context": {"factoryCode": "TMS", "mesToken": USER_TOK,
                                                                 "session_id": "b11b2"}},
                    headers={"Authorization": "Bearer " + API_KEY})
    body = r.json()
    t = text_of(body)
    check("11 khong nghi pham: 0 bang nghi pham, chi lich (%s)" % [b.get("title") for b in tables(body)],
          not suspects(body) and len(tables(body)) == 1)
    check("11 khong nghi pham: bao ro ca hai bang (%r)" % t[:300],
          "Không có nghi phạm lỗi sản phẩm" in t and "Không có nghi phạm linh kiện" in t)

    # ------------------------------------------------------------------ 12. H7 thuan
    c = hss.cat_ky(date(2026, 9, 1), date(2026, 10, 31), date(2026, 10, 3))
    check("12 cat_ky vat qua -> d1 02/10, cat", c.get("d1") == date(2026, 10, 2) and c.get("cat") is True)
    c = hss.cat_ky(date(2026, 10, 3), date(2026, 10, 5), date(2026, 10, 3))
    check("12 cat_ky d0 = ban sao -> tu choi", c.get("tu_choi") == "sau_ban_sao")
    c = hss.cat_ky(date(2026, 10, 2), date(2026, 10, 2), date(2026, 10, 3))
    check("12 cat_ky d0 = d1 = ban sao - 1 -> khong cat", c.get("d1") == date(2026, 10, 2) and c.get("cat") is False)
    check("12 cat_ky ban sao None -> khong ro", hss.cat_ky(date(2026, 9, 1), date(2026, 9, 2), None)
          == {"tu_choi": "khong_ro_ban_sao"})
    # _validate nhan chi_so cho hoi_sau, bo gia tri la / cong cu khac
    v = ts._validate({"kind": "data", "tool": "hoi_sau", "args": {"chi_so": "dung", "line": "fc01"}}, {})
    check("12 _validate hoi_sau chi_so dung (%s)" % v, v and v["args"].get("chi_so") == "dung"
          and v["entity"] == "root_cause")
    v = ts._validate({"kind": "data", "tool": "hoi_sau", "args": {"chi_so": "abc"}}, {})
    check("12 _validate chi_so la -> bo", v and "chi_so" not in v["args"])
    v = ts._validate({"kind": "data", "tool": "loi", "args": {"chi_so": "loi"}}, {})
    check("12 _validate cong cu khong khai chi_so -> bo", v and "chi_so" not in v["args"])
    # ca bien bo sung (docs/ca-bien-thuong-gap.md)
    check("13 _f chuoi hong -> None (khong phai 0)", hss._f("abc") is None and hss._f("") is None)
    check("13 _f '1e400' / 1e308*10 -> None", hss._f("1e400") is None and hss._f(1e308 * 10) is None)
    check("13 _f bool -> None, so lon giu", hss._f(True) is None and hss._f(10 ** 20) == 1e20)
    check("13 cau rong / None -> khong hoi sau", ts.hoi_sau_plan("", {}) is None and ts.hoi_sau_plan(None, {}) is None)
    p = ts.hoi_sau_plan("vì sao lỗi line​FC01 tăng", {})
    check("13 zero-width giua 'line' va ma -> khong nhan ma la, hoi lai (%s)" % p,
          p is not None and p.get("missing") == ["line"])
    p = ts.hoi_sau_plan("vì sao lỗi\tline fc01\ntăng", {})
    check("13 tab / xuong dong + ma thuong -> FC01 (%s)" % (p or {}).get("args"),
          p and str(p["args"].get("line")).upper() == "FC01")
    code, body = ask(Q9)
    check("13 token nguoi hoi khong vao log", not any(USER_TOK in ln for ln in CAP.lines))

    async def _ngay_hong():
        Kho.calls = []
        try:
            await hss.chay({"adapter": "hoi_sau", "filters": {"factoryCode": "TMS", "lineCode": "FC01",
                                                              "chiSo": "loi", "from": "2026-13-01",
                                                              "to": "2026-09-30"},
                            "auth": {"mes_token": USER_TOK}, "routing": "TMS"})
        except hss.HoiSauVeDuongCu as e:
            return e.ly_do
        except Exception as e:  # noqa: BLE001
            return "khac:%s" % type(e).__name__
        return "khong_nem"
    ly = asyncio.run(_ngay_hong())
    check("13 ngay hong '2026-13-01' -> ve duong cu, 0 SQL kho (%s)" % ly, ly == "tham_so" and kho_sql() == 0)
    sp_ = ts.to_semantic_plan({"kind": "data", "tool": "hoi_sau", "entity": "root_cause",
                               "args": {"chi_so": "loi", "line": "FC01"}}, "x")
    check("12 to_semantic_plan chiSo + lineCode", sp_["params"].get("chiSo") == "loi"
          and sp_["params"].get("lineCode") == "FC01")

    # ------------------------------------------------------------------ 14. tester B11b2 vong 1 (ca co tinh lam hong)
    # 14a. dinh tuyen
    p = ts.hoi_sau_plan("vì sao lỗi model AB12.", {})
    check("14a model cuoi cau co dau cham -> 'AB12' (khong dinh '.'; kho that 0 model co '.') (%s)"
          % (p or {}).get("args"), p and p["args"].get("model") == "AB12")
    for q in ("vì sao lỗi tăng ở chuyền FC01 và FC02 tháng 9/2026", "vì sao lỗi line FC01/FC02 tháng 9/2026",
              "vì sao lỗi line FC01, FC02 tháng 9/2026"):
        p = ts.hoi_sau_plan(q, {})
        check("14a hai line trong cau %r -> hoi lai, khong lang le chon FC01 (%s)" % (q, (p or {}).get("args")),
              p is not None and p.get("missing") == ["line"])
    p = ts.hoi_sau_plan("vì sao lỗi line FC01 và line FC02 tháng 9/2026", {})
    check("14a 'line FC01 va line FC02' -> hoi lai kem 2 lua chon",
          p and p.get("missing") == ["line"] and p.get("line_options") == ["FC01", "FC02"])
    svd = {"factory_code": "TMS", "last_entity": "defect", "line_codes": ["FC01"],
           "last_time_from": "2026-08-01", "last_time_to": "2026-08-31"}
    p = asyncio.run(ts.select("vì sao thấp vậy?", svd))
    check("14a 'vi sao thap' sau bang loi -> about_result (%s)" % p, p == {"kind": "about_result"})
    check("14a 'danh sach loi line X thang 8' -> khong phai hoi sau",
          ts.hoi_sau_plan("danh sách lỗi line FC01 tháng 8", svd) is None)
    for q, want in (("WHY DID DEFECTS RISE ON LINE fc01 IN SEPTEMBER 2026", ("loi", "FC01")),
                    ("tai sao loi line fc01 thang 9/2026 tang", ("loi", "FC01")),
                    ("vì sao lỗi line FC01 tháng 9/2026", ("loi", "FC01")),
                    ("vì sao dừng máy line\xa0CA01 tuần trước", ("dung", "CA01")),
                    (__import__("unicodedata").normalize("NFD", "vì sao lỗi line FC01 tháng 9/2026"), ("loi", "FC01"))):
        p = ts.hoi_sau_plan(q, {})
        got = (p["args"].get("chi_so"), p["args"].get("line")) if p else None
        check("14a %r -> %s (duoc %s)" % (q, want, got), got == want)
    for q in ("왜 FC01 라인 불량이 증가했나요", "vì sao ng line FC01 tăng", "lỗi line FC01 tăng do đâu", ""):
        check("14a khong nhan hoi sau, khong vo: %r" % q, ts.hoi_sau_plan(q, {}) is None)
    for long_q in ("vì sao lỗi model " + "1-" * 1000, "vì sao lỗi line " + "a1" * 1000,
                   "vì sao lỗi " + "line FC01 " * 200, "why " * 500, "vì sao lỗi " + "model 1. " * 220):
        t0 = time.monotonic()
        ts.hoi_sau_plan(long_q, {})
        check("14a ReDoS %d ky tu < 0.5 s (%.3f)" % (len(long_q), time.monotonic() - t0),
              time.monotonic() - t0 < 0.5)

    # 14b. ky / ban sao: ranh gioi nam
    # B65-8 L2: ban sao 31/12/2026 / 01/01/2027 chi co khi HOM NAY da qua ngay do. Truoc khong gia hom nay (doc gio
    # may): tu 18/10/2026 "thang 12/2026" la ky HOAN TOAN tuong lai -> Sun tra cau co dinh "chua toi" (dung), the
    # gioi gia cua test lech. Gia hom nay = 02/01/2027 cho ba cau duoi (sau ban sao ca hai ca), tra lai ngay sau.
    from app.dw import gio_vn as _gv
    import datetime as _dtm
    _bg_cu = _gv.bay_gio
    _gv.bay_gio = lambda now=None: _dtm.datetime(2027, 1, 2, 9, 0, tzinfo=_gv.VN)
    code, body = ask("vì sao lỗi line FC01 tháng 12/2026 tăng?", snap=date(2027, 1, 1))
    hc = hoi_sau_calls()
    check("14b thang 12 + ban sao 01/01/2027: khong cat, d1 31/12 (%s)" % hc,
          code == 200 and len(hc) == 1 and hc[0][5:] == (date(2026, 12, 1), date(2026, 12, 31))
          and "vượt ngày bản sao" not in text_of(body))
    check("14b token gui thang 2026-12 (%s)" % MES.checks, MES.checks and MES.checks[0][2] == "2026-12")
    code, body = ask("vì sao lỗi line FC01 tháng 12/2026 tăng?", snap=date(2026, 12, 31))
    hc = hoi_sau_calls()
    check("14b ban sao 31/12: cat d1 30/12 + ghi chu (%s)" % hc,
          len(hc) == 1 and hc[0][6] == date(2026, 12, 30) and "chỉ tính tới 30/12/2026" in text_of(body))
    code, body = ask("vì sao lỗi line FC01 tháng 1/2027 tăng?", snap=date(2027, 1, 1))
    t = text_of(body)
    check("14b thang 1/2027 ma ban sao 01/01/2027: tu choi, neu 31/12/2026, 0 hoi_sau (%r)" % t[:200],
          code == 200 and "31/12/2026" in t and "01/01/2027" in t and not hoi_sau_calls() and not suspects(body))
    _gv.bay_gio = _bg_cu
    r = hss.cat_ky(date(2026, 10, 2), date(2026, 10, 31), date(2026, 10, 3))
    check("14b d0 = ban sao - 1: chay 1 ngay (%s)" % r, r.get("d1") == date(2026, 10, 2) and r.get("cat") is True)
    r = hss.cat_ky(date(2026, 10, 3), date(2026, 10, 3), date(2026, 10, 3))
    check("14b d0 = ngay ban sao: tu choi (%s)" % r, r.get("tu_choi") == "sau_ban_sao")
    r = hss.cat_ky(date(2024, 2, 29), date(2024, 3, 31), date(2024, 3, 1))
    check("14b nam nhuan: ban sao 01/03/2024 -> d1 29/02 (%s)" % r, r.get("d1") == date(2024, 2, 29))
    code, body = ask("vì sao lỗi line FC01 năm 2026 tăng?", snap=date(2026, 10, 3))
    hc = hoi_sau_calls()
    check("14b 'nam 2026' -> 01/01..02/10 (%s)" % hc,
          len(hc) == 1 and hc[0][5:] == (date(2026, 1, 1), date(2026, 10, 2)))

    # 14c. cong
    code, body = ask(Q9, factory="djvn")
    hc = hoi_sau_calls()
    check("14c factoryCode chu thuong 'djvn' -> doc DJVN1 (%s)" % hc, code == 200 and hc and hc[0][1] == "DJVN1")
    code, body = ask(Q9, factory="DJVN1_PROD")
    hc = hoi_sau_calls()
    check("14c DJVN1_PROD -> DJVN1, kiem token base PROD DJVN (%s)" % MES.checks,
          code == 200 and hc and hc[0][1] == "DJVN1" and MES.checks and MES.checks[0][0].startswith(PROD_DJVN))
    for tag, fac in (("nha may la XYZ9", "XYZ9"), ("DJVN1_TEST", "DJVN1_TEST"), ("FAC01_CLOUD", "FAC01_CLOUD")):
        code, body = ask(Q9, factory=fac)
        check("14c %s: HTTP 200, 0 SQL kho, 0 kiem token MES prod (%s / %s)" % (tag, Kho.calls, MES.checks),
              code == 200 and kho_sql() == 0 and not any(c[0].startswith((PROD_TMS, PROD_DJVN)) for c in MES.checks))
    for st in (500, 401, 601):
        reset()
        MES.status = st
        r = goi_analyze(client, "/analyze", json={"input": Q9, "context": {"factoryCode": "TMS", "mesToken": USER_TOK,
                                                                     "session_id": "b11b2"}},
                        headers={"Authorization": "Bearer " + API_KEY})
        b = r.json()
        if st == 500:
            check("14c kiem token tra %d: HTTP 200, ve duong cu, 0 SQL kho (%s)" % (st, Kho.calls),
                  r.status_code == 200 and is_fallback(b) and kho_sql() == 0)
        else:
            # B62d: 401/601 = token nguoi dung het han -> khong lui ve duong cu (nuot loi) ma bao no_permission
            # (app.py gan nhan token_het_han cho meter), van 0 SQL kho
            check("14c kiem token tra %d: HTTP 200, no_permission, 0 SQL kho (%s / %s)" % (st, Kho.calls, b.get("error")),
                  r.status_code == 200 and b.get("error") == "no_permission" and kho_sql() == 0)
    reset()
    _req0 = mes_gateway.request

    async def _treo(*a, **kw):
        raise asyncio.TimeoutError()
    mes_gateway.request = _treo
    try:
        r = goi_analyze(client, "/analyze", json={"input": Q9, "context": {"factoryCode": "TMS", "mesToken": USER_TOK,
                                                                     "session_id": "b11b2"}},
                        headers={"Authorization": "Bearer " + API_KEY})
    finally:
        mes_gateway.request = _req0
    check("14c kiem token qua gio: HTTP 200, ve duong cu, 0 SQL kho",
          r.status_code == 200 and is_fallback(r.json()) and kho_sql() == 0)

    async def _chay(filters, auth=None):
        Kho.calls = []
        try:
            await hss.chay({"adapter": "hoi_sau", "filters": filters, "auth": auth or {"mes_token": USER_TOK}})
        except (hss.HoiSauVeDuongCu, hss.HoiSauTraLoi) as e:
            return e.ly_do
        except Exception as e:  # noqa: BLE001
            return "khac:%s" % type(e).__name__
        return "khong_nem"
    base_f = {"lineCode": "FC01", "chiSo": "loi", "from": "2026-09-01", "to": "2026-09-30"}
    reset()
    for tag, f_ in (("khong factoryCode", dict(base_f)), ("factoryCode rong", dict(base_f, factoryCode="  ")),
                    ("factoryCode None", dict(base_f, factoryCode=None)),
                    ("factoryCode so", dict(base_f, factoryCode=1))):
        ly = asyncio.run(_chay(f_))
        check("14c chay() %s -> thieu_nha_may, khong lui FAC01, 0 SQL (%s)" % (tag, ly),
              ly == "thieu_nha_may" and kho_sql() == 0 and not MES.checks)
    for tag, f_ in (("from > to", dict(base_f, factoryCode="TMS", **{"from": "2026-10-01", "to": "2026-09-01"})),
                    ("line rong", dict(base_f, factoryCode="TMS", lineCode="  ")),
                    ("line 41 ky tu", dict(base_f, factoryCode="TMS", lineCode="L" * 41)),
                    ("chiSo la", dict(base_f, factoryCode="TMS", chiSo="oee")),
                    ("model NUL", dict(base_f, factoryCode="TMS", modelCode="A\x00B"))):
        ly = asyncio.run(_chay(f_))
        check("14c chay() %s -> tham_so, 0 SQL, 0 kiem token (%s)" % (tag, ly),
              ly == "tham_so" and kho_sql() == 0 and not MES.checks)
    ly = asyncio.run(_chay(dict(base_f, factoryCode="TMS", chiSo=None), {"mes_token": USER_TOK}))
    check("14c chay() thieu chiSo + raw_query rong -> tham_so (%s)" % ly, ly == "tham_so")

    # 14d. line
    reset()
    Kho.line_ids = [7, 45, 50]
    r = goi_analyze(client, "/analyze", json={"input": Q9, "context": {"factoryCode": "DJVN", "mesToken": USER_TOK,
                                                                 "session_id": "b11b2"}},
                    headers={"Authorization": "Bearer " + API_KEY})
    t = text_of(r.json())
    check("14d line 3 nut: liet ke du 7, 45, 50, khong bang (%r)" % t[:160],
          r.status_code == 200 and "7, 45, 50" in t and not suspects(r.json()))
    p = ts.hoi_sau_plan("vì sao lỗi tăng", {"line_codes": ["FC01", "fc01", " FC01 "]})
    check("14d ngu canh ['FC01','fc01',' FC01 '] = 1 line -> FC01 (%s)" % (p or {}).get("args"),
          p and p["args"].get("line") == "FC01")
    p = ts.hoi_sau_plan("vì sao lỗi tăng", {"line_codes": "FC01"})
    check("14d ngu canh line_codes la chuoi (khong phai list) -> khong vo (%s)" % (p or {}).get("args"),
          p is not None)

    # 14e. so / bang
    from decimal import Decimal as _D
    check("14e _f Decimal NaN / Infinity -> None", hss._f(_D("NaN")) is None and hss._f(_D("-Infinity")) is None)
    check("14e _f so am giu nguyen (score am = giam)", hss._f(-0.5) == -0.5)
    fr = hss.phang_hoa({})
    check("14e phang_hoa({}) khong vo, chi 2 dong lich (%s)" % [r_["section"] for r_ in fr],
          [r_["section"] for r_ in fr] == [hss.SECTION_LICH, hss.SECTION_LICH])
    check("14e lich rong: so ngay None (khong phai 0) (%s)" % fr[0].get("days"), fr[0].get("days") is None)
    reset()
    r = goi_analyze(client, "/analyze", json={"input": Q9, "context": {"factoryCode": "TMS", "mesToken": USER_TOK,
                                                                 "session_id": "b11b2"}},
                    headers={"Authorization": "Bearer " + API_KEY})
    sp = suspects(r.json())
    if len(sp) == 2:
        sym, lk = sp[0]["rows"], sp[1]["rows"]
        check("14e bang loi sp khong chua ma linh kien P1", all(x.get("code") != "P1" for x in sym))
        check("14e bang linh kien chi P1, hang bat dau lai tu 1 (%s)" % [(x["code"], x["rank"]) for x in lk],
              [x["code"] for x in lk] == ["P1"] and lk[0]["rank"] == 1)
        check("14e hang lien tuc 1..n trong bang loi sp", [x["rank"] for x in sym] == list(range(1, len(sym) + 1)))
        check("14e moi dong linh kien co Don vi vat tu", all("vật tư" in str(x.get("unit")) for x in lk))
        check("14e bang co title khac nhau", sp[0].get("title") != sp[1].get("title"))
    else:
        check("14e loi -> 2 bang nghi pham (%d)" % len(sp), False)

    # 14f. hop dong: nhan VI/EN + tai lieu FE
    rows_all = hss.phang_hoa({
        "chi_so": "loi", "line_code": "FC01", "model_code": "M1", "ky": [date(2026, 9, 1), date(2026, 9, 30)],
        "nen": [date(2026, 8, 4), date(2026, 8, 31)],
        "nghi_pham": [{"loai": "symptom", "ma": "S", "so_ky": 1, "bang_chung": {"walk": []}}],
        "nghi_pham_linh_kien": [{"loai": "part_material", "ma": "P", "so_ky": 1}],
        "lich_nhan_luc": {"ky": {}, "nen": {}}})
    keys = sorted({k for r_ in rows_all for k in r_ if k != "section"})
    from app import columns as _columns  # BAI56 v5: mot bang nhan vi/en/ko

    thieu_vi = [k for k in keys if not (_columns.NHAN.get(k) or {}).get("vi") and k not in ("lineCode", "modelCode")]
    thieu_en = [k for k in keys if not (_columns.NHAN.get(k) or {}).get("en") and k not in ("lineCode", "modelCode")]
    thieu_ko = [k for k in keys if not (_columns.NHAN.get(k) or {}).get("ko") and k not in ("lineCode", "modelCode")]
    check("14f moi cot hoi sau co nhan VI (%s), EN (%s), KO (%s)" % (thieu_vi, thieu_en, thieu_ko),
          not thieu_vi and not thieu_en and not thieu_ko)
    _doc = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "docs",
                             "huong-dan-FE-tich-hop-Sun.md"), encoding="utf-8").read()
    thieu_doc = [k for k in keys if "`%s`" % k not in _doc]
    check("14f moi cot hoi sau co trong huong-dan-FE (%s)" % thieu_doc, not thieu_doc)
    for v in ("hoi_sau_line", "hoi_sau_ve_duong_cu", "calendar_workforce", "suspects"):
        check("14f tai lieu FE neu %r" % v, v in _doc)
    blk_en = rb._root_cause_tables(rows_all, "en")
    check("14f locale en: tieu de tieng Anh (%s)" % [b_["title"] for b_ in blk_en],
          blk_en and all(b_["title"] in [s_[3] for s_ in rb.ROOT_CAUSE_SECTIONS] for b_ in blk_en))
    blk_ko = rb._root_cause_tables(rows_all, "ko")
    check("14f locale ko: tieu de tieng Anh (khong rong)", blk_ko and all(b_["title"] for b_ in blk_ko))
    check("14f id bang t1..tn khong trung", [b_["id"] for b_ in blk_en] == ["t%d" % i for i in range(1, len(blk_en) + 1)])
    # 14g. 25 + 25 nghi pham: moi bang cat 20 rieng, planner khong cat chung (limit) lam mat bang lich
    def _run_nhieu(sql, params):
        if sql == hs.sql_cham_diem("loi"):
            rr = [("mau", None, None, True, 1000, 10, 1000), ("mau", None, None, False, 4000, 28, 4000)]
            for i in range(25):
                rr += [("tu", "symptom", "S%02d" % i, True, 50 + i, 5, None),
                       ("tu", "symptom", "S%02d" % i, False, 1, 4, None),
                       ("tu", "part_material", "P%02d" % i, True, 90 + i, 3, None)]
            return rr
        if sql == hs.sql_lich():
            return [(date(2026, 9, 1), True, 480, "A,B", 30, 2, 3, 12, "A", 500)]
        return []

    async def _hs_nhieu(factory, chi_so, line_code, model, d0, d1):
        Kho.calls.append(("hoi_sau", factory, chi_so, line_code, model, d0, d1))
        o = hs.phan_tich(factory, chi_so, 50, model, d0, d1, _run_nhieu)
        o["line_code"] = line_code
        return o
    dw_reader.hoi_sau = _hs_nhieu
    try:
        for q in (Q9, "top 3 nguyên nhân vì sao lỗi line FC01 tháng 9/2026 tăng"):
            code, body = ask(q)
            got = [(b_.get("role"), len(b_["rows"])) for b_ in tables(body)]
            check("14g %r: 20 + 20 + 2 dong, khong bang nao bi cat chung (%s)" % (q, got),
                  got == [("suspects", 20), ("suspects", 20), ("calendar_workforce", 2)])
    finally:
        dw_reader.hoi_sau = Kho.hoi_sau

    # ------------------------------------------------------------------ 15. coder vong 2 (sua 4 loi tester vong 1)
    # 15a. dau cham cuoi cau khong dinh vao model; dau cham GIUA ma van giu
    for q, want in (("vì sao lỗi model AB12. line FC01", "AB12"), ("vì sao lỗi line FC01 model AB12...", "AB12"),
                    ("vì sao lỗi line FC01 model AB1.2.", "AB1.2"), ("vì sao lỗi line FC01 model AB1.2", "AB1.2")):
        p = ts.hoi_sau_plan(q, {})
        check("15a %r -> model %r (%s)" % (q, want, (p or {}).get("args")), p and p["args"].get("model") == want)
    code, body = ask("vì sao lỗi line FC01 tháng 9/2026 model AB12.")
    hc = hoi_sau_calls()
    check("15a qua /analyze: kho nhan model 'AB12' (%s)" % hc, code == 200 and hc and hc[0][4] == "AB12")

    # 15b. liet ke nhieu ma line (va / , / '/' / & / and) -> hoi lai kem lua chon, khong chon ma dau
    for q, want in (("vì sao lỗi tăng ở chuyền FC01 và FC02 tháng 9/2026", ["FC01", "FC02"]),
                    ("vì sao lỗi line FC01/FC02 tháng 9/2026", ["FC01", "FC02"]),
                    ("vì sao lỗi line FC01, FC02 tháng 9/2026", ["FC01", "FC02"]),
                    ("vì sao lỗi line FC01 & FC02 & CA01 tháng 9/2026", ["CA01", "FC01", "FC02"]),
                    ("why did defects rise on line FC01 and FC02 in september 2026", ["FC01", "FC02"]),
                    ("vì sao lỗi chuyền 1 và 2 tháng 9/2026", ["1", "2"]),
                    ("vì sao lỗi line FC01, line FC02 tháng 9/2026", ["FC01", "FC02"]),
                    ("vì sao lỗi line FC01\xa0và\xa0FC02 tháng 9/2026", ["FC01", "FC02"]),
                    ("VI SAO LOI LINE fc01 VA fc02 THANG 9/2026", ["FC01", "FC02"])):
        p = ts.hoi_sau_plan(q, {})
        check("15b %r -> hoi lai %s (%s / %s)" % (q, want, (p or {}).get("missing"), (p or {}).get("line_options")),
              p is not None and p.get("missing") == ["line"] and p.get("line_options") == want
              and "line" not in p["args"])
    # khong lui: ngay / so luong sau dau phay khong bi doc thanh line thu hai
    for q in ("vì sao lỗi line FC01, tháng 9/2026", "vì sao lỗi line FC01 và 3 ngày gần đây",
              "vì sao lỗi line FC01, 9/2026", "vì sao lỗi line FC01 tháng 9/2026, và model AB12",
              "vì sao lỗi line FC01 vào ca3 tháng 9/2026", "vì sao lỗi line FC01 vao2 tháng 9/2026"):
        p = ts.hoi_sau_plan(q, {})
        check("15b khong lui %r -> line FC01 (%s)" % (q, (p or {}).get("args")),
              p and p["args"].get("line") == "FC01" and not p.get("missing"))
    code, body = ask("vì sao lỗi line FC01/FC02 tháng 9/2026")
    check("15b qua /analyze: hoi lai line, 0 SQL kho (%s)" % ((body.get("intent") or {}).get("source"),),
          code == 200 and (body.get("intent") or {}).get("source") == "hoi_sau_line"
          and "FC01" in text_of(body) and "FC02" in text_of(body) and kho_sql() == 0)
    for long_q in ("vì sao lỗi line FC01" + ", FC0" * 600, "vì sao lỗi line 1" + " và 1" * 500):
        t0 = time.monotonic()
        ts.hoi_sau_plan(long_q, {})
        check("15b ReDoS liet ke %d ky tu < 0.5 s (%.3f)" % (len(long_q), time.monotonic() - t0),
              time.monotonic() - t0 < 0.5)

    # 15c. hoi ve loi cua chinh Sun (khong co chu the san xuat) -> duong cu
    for q in ("tại sao báo lỗi vậy?", "vì sao tôi không dùng được chatbot, lỗi gì vậy", "why the error?",
              "tại sao lại lỗi"):
        check("15c %r -> khong phai hoi sau" % q, ts.hoi_sau_plan(q, {}) is None)
    p = asyncio.run(ts.select("tại sao báo lỗi vậy?", {"factory_code": "TMS", "last_entity": "defect"}))
    check("15c select 'tai sao bao loi vay?' khong ra hoi_sau (%s)" % p, not (p and p.get("tool") == "hoi_sau"))
    # khong lui: cau hoi sau hop le van nhan
    # KHOAN-BO-DOC-GIO-HOI-SAU (E458): ky ghim tren khung luot (phieu), khong doc cau.
    _kh_9 = {"thoi_gian": {"kieu": "ky_lich", "nguyen_van": "tháng 9/2026", "don_vi": "thang"}}
    _kh_9_en = {"thoi_gian": {"kieu": "ky_lich", "nguyen_van": "September 2026", "don_vi": "thang"}}
    _kh_tuan = {"thoi_gian": {"kieu": "gan_day", "so_nguyen_van": "1", "don_vi": "tuan"}}
    for q, ctx, want, khung in (("vì sao lỗi line FC01 tăng", {}, "loi", None), ("vì sao dừng máy nhiều", {}, "dung", None),
                         ("vì sao lỗi model AB12 tăng", {}, "loi", None),
                         ("vì sao lỗi tháng 9/2026 tăng?", {}, "loi", _kh_9),
                         ("why is machine downtime high", {}, "dung", None), ("vì sao lỗi chuyền FC01", {}, "loi", None),
                         ("vì sao lỗi tăng vậy?", {"line_codes": ["FC01"]}, "loi", None),
                         ("root cause of defects on equipment E1", {}, "loi", None)):
        p = ts.hoi_sau_plan(q, ctx, khung)
        check("15c khong lui %r -> hoi sau %s (%s)" % (q, want, (p or {}).get("args")),
              p is not None and p["args"].get("chi_so") == want)

    # 15d. ky > 366 ngay -> bao dung ly do, khong "kho loi"; 0 kiem token, 0 SQL kho. Mac dinh decision_engine kep
    # ky ve 12 thang (<= 366 ngay) nen chi lot toi khi RANGE_LIMIT_MONTHS_JSON noi rong -> dat env cho root_cause
    sv = {"factory_code": "TMS", "line_codes": ["FC01"], "last_entity": "defect",
          "last_time_from": "2025-01-01", "last_time_to": "2026-09-30"}
    _env_cu = os.environ.get("RANGE_LIMIT_MONTHS_JSON")
    os.environ["RANGE_LIMIT_MONTHS_JSON"] = '{"root_cause": 36, "default": 36}'
    try:
        code, body = ask("vì sao lỗi line FC01 tăng?", saved=sv)
        t = text_of(body)
        check("15d ky 01/01/2025-30/09/2026 (638 ngay): bao 'toi da 366 ngay', khong 'kho loi' (%r)" % t[:200],
              code == 200 and "366" in t and "638" in t and "Không đọc được kho" not in t)
        check("15d 0 SQL kho, 0 kiem token (%s / %s)" % (Kho.calls, MES.checks), kho_sql() == 0 and not MES.checks)
        for a, b, ok in (("2025-10-01", "2026-09-30", True), ("2024-01-01", "2024-12-31", True),
                         ("2025-09-29", "2026-09-30", False)):
            code, body = ask("vì sao lỗi line FC01 tăng?", saved=dict(sv, last_time_from=a, last_time_to=b))
            chay_ = len(hoi_sau_calls()) == 1
            check("15d ky %s..%s -> %s (goi kho %s)" % (a, b, "chay" if ok else "tu choi", chay_), chay_ == ok)
    finally:
        if _env_cu is None:
            os.environ.pop("RANGE_LIMIT_MONTHS_JSON", None)
        else:
            os.environ["RANGE_LIMIT_MONTHS_JSON"] = _env_cu
    # khong lui: env mac dinh -> ky 21 thang bi kep ve 12 thang va van chay (khong tu choi)
    code, body = ask("vì sao lỗi line FC01 tăng?", saved=sv)
    hc = hoi_sau_calls()
    check("15d env mac dinh: kep ve 01/10/2025..30/09/2026 va chay (%s)" % hc,
          code == 200 and len(hc) == 1 and hc[0][5:] == (date(2025, 10, 1), date(2026, 9, 30)))

    # ------------------------------------------------------------------ 16. tester vong 2: tim lui do cong "chu the"
    # 16a. cau hoi sau KHONG noi "line" nhung khung luot co ky ro -> van la hoi sau, hoi lai line (khong lot ve duong cu)
    for q, khung in (("vì sao FC01 dừng nhiều tuần trước?", _kh_tuan), ("vi sao FC01 dung may nhieu tuan truoc?", _kh_tuan),
              ("vì sao lỗi tăng tháng 9/2026?", _kh_9)):
        p = ts.hoi_sau_plan(q, {}, khung)
        check("16a %r -> hoi sau, hoi lai line (%s)" % (q, p),
              p is not None and p.get("missing") == ["line"] and "line" not in p["args"])
    code, body = ask("vì sao FC01 dừng nhiều tuần trước?")
    check("16a qua /analyze: hoi lai line, 0 SQL kho, 0 Groq (%s)" % ((body.get("intent") or {}).get("source"),),
          code == 200 and (body.get("intent") or {}).get("source") == "hoi_sau_line" and kho_sql() == 0
          and Groq.calls == 0)
    # 16b. tieng Anh / khong dau / HOA
    for q, want_cs, want_from, khung in (("why did line FC01 stop so much last week?", "dung", None, None),
                                  ("why line FC01 defects high in September 2026?", "loi", "2026-09-01", _kh_9_en),
                                  ("VI SAO LINE FC01 LOI NHIEU THANG 9/2026", "loi", "2026-09-01", _kh_9),
                                  ("vi sao line FC01 dung may nhieu thang 9/2026", "dung", "2026-09-01", _kh_9)):
        p = ts.hoi_sau_plan(q, {}, khung)
        check("16b %r -> %s line FC01 (%s)" % (q, want_cs, (p or {}).get("args")),
              p is not None and p["args"].get("line") == "FC01" and p["args"].get("chi_so") == want_cs
              and not p.get("missing") and (want_from is None or p["args"].get("from") == want_from))
    # 16c. hoi tiep trong hoi thoai: line moi trong cau thang ngu canh; khong noi line -> dung line + ky ngu canh
    ctx = {"line_codes": ["FC01"], "last_time_from": "2026-09-01", "last_time_to": "2026-09-30"}
    p = ts.hoi_sau_plan("còn line FC02 thì sao, vì sao dừng nhiều?", ctx)
    check("16c hoi tiep line FC02 thang ngu canh FC01 (%s)" % (p or {}).get("args"),
          p and p["args"].get("line") == "FC02" and p["args"].get("from") == "2026-09-01")
    p = ts.hoi_sau_plan("thế vì sao lỗi nhiều vậy?", ctx)
    check("16c hoi tiep khong noi line -> FC01, ky 09/2026 (%s)" % (p or {}).get("args"),
          p and p["args"].get("line") == "FC01" and p["args"].get("to") == "2026-09-30")
    sv16 = {"factory_code": "TMS", "line_codes": ["FC01"], "last_entity": "defect",
            "last_time_from": "2026-09-01", "last_time_to": "2026-09-30"}
    code, body = ask("thế vì sao lỗi nhiều vậy?", saved=sv16)
    hc = hoi_sau_calls()
    check("16c qua /analyze: hoi tiep chay kho line FC01 09/2026 (%s)" % hc,
          code == 200 and len(hc) == 1 and hc[0][5:] == (date(2026, 9, 1), date(2026, 9, 30)))
    # 16d. cau chung ve Sun (khong chu the san xuat, khong ky, khong ngu canh line) -> khong bi gianh
    for q in ("tại sao Sun trả lời lỗi?", "why does the chatbot show an error?", "vì sao bị lỗi đăng nhập",
              "tai sao bao loi vay", "vì sao trang bị lỗi trắng?"):
        check("16d %r -> khong phai hoi sau" % q, ts.hoi_sau_plan(q, {}) is None)
    # 16e. "va" / "and" nam trong ten model / ma lap lai -> khong thanh hai line
    for q in ("vì sao line FC01 lỗi model AB-và-12 tháng 9/2026", "vì sao line FC01 và FC01 lỗi tháng 9/2026",
              "vì sao line FC01 lỗi model VA12 tháng 9/2026", "vì sao line FC01 lỗi và 2 máy dừng tháng 9/2026",
              "vì sao line FC01 lỗi tháng 9/2026 và 10/2026", "vì sao line FC01 và máy 2 lỗi tháng 9/2026"):
        p = ts.hoi_sau_plan(q, {})
        check("16e %r -> line FC01, khong hoi lai (%s / %s)" % (q, (p or {}).get("args"), (p or {}).get("missing")),
              p and p["args"].get("line") == "FC01" and not p.get("missing"))
    p = ts.hoi_sau_plan("vì sao line FC01 lỗi model VA12 tháng 9/2026", {})
    check("16e model VA12 giu nguyen (%s)" % (p or {}).get("args"), p and p["args"].get("model") == "VA12")
    # 16f. ky tu la: fullwidth / ZWSP dinh vao ma -> khong doan line (hoi lai), khong 500
    for q in ("vì sao line ＦＣ０１ lỗi tháng 9/2026", "vì sao line​FC01 lỗi tháng 9/2026"):
        p = ts.hoi_sau_plan(q, {})
        check("16f %r -> hoi lai line (%s)" % (q, p), p is not None and p.get("missing") == ["line"])
    code, body = ask("vì sao line ＦＣ０１ lỗi tháng 9/2026")
    check("16f qua /analyze fullwidth: 200, hoi lai, 0 SQL kho", code == 200 and kho_sql() == 0)
    # 16g. ReDoS 10k ky tu (moi mau co cong / liet ke / chu the)
    for long_q in ("vì sao " + "line FC01 và " * 800 + " lỗi", "vì sao lỗi line " + "1," * 5000,
                   "vì sao lỗi line FC01" + " và" * 5000, "tại sao " + "lỗi máy " * 1500,
                   "vì sao lỗi line " + "a" * 10000, "vì sao lỗi line FC01" + "\xa0/\xa0" * 3500):
        t0 = time.monotonic()
        ts.hoi_sau_plan(long_q, {})
        dt = time.monotonic() - t0
        check("16g ReDoS %d ky tu < 0.5 s (%.3f)" % (len(long_q), dt), dt < 0.5)
    # 16h. ky dai: chan 366 ngay tinh tren ky TRUOC khi cat theo ban sao -> bao 'ky_qua_dai' chu khong 'kho loi'
    os.environ["RANGE_LIMIT_MONTHS_JSON"] = '{"root_cause": 36, "default": 36}'
    try:
        code, body = ask("vì sao lỗi line FC01 tăng?", saved=dict(sv16, last_time_from="2024-01-01",
                                                                  last_time_to="2026-09-30"))
        t = text_of(body)
        check("16h ky 1004 ngay -> bao 366, 0 SQL kho (%r)" % t[:160],
              code == 200 and "366" in t and "1004" in t and kho_sql() == 0 and "Không đọc được kho" not in t)
    finally:
        if _env_cu is None:
            os.environ.pop("RANGE_LIMIT_MONTHS_JSON", None)
        else:
            os.environ["RANGE_LIMIT_MONTHS_JSON"] = _env_cu
finally:
    restore()

print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
if fails == 0:
    print("DAT — 0 loi")
sys.exit(1 if fails else 0)
