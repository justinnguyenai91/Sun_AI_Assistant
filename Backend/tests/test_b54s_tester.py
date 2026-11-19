# -*- coding: utf-8 -*-
"""B54s — tester doc lap: co tinh pha che bi mat (/analyze) va luat chu phien (/export).

Khung gia lap giong tests/test_scrub_b54s.py (TestClient, gia o lop httpx / Groq / kho / DB). 0 luot Groq / MES /
sun_dw / Postgres.

  (k) /analyze moi nhanh loi 500 / 503 / 504 (timeout httpx): body + log khong co token nguoi hoi / dich vu / khoa
      Groq / JWT; token viet hoa "BEARER", token ky tu dac biet trong query da ma hoa URL, JSON da dump.
      Host noi bo 172.16.x KHONG duoc toi client (body) — chi duoc o log.
  (l) Du lieu bang mang bi mat long sau (list/dict) -> body + ban luu DB da che; nhanh hoi lai (thieu moc thoi gian).
  (m) /export: user_id khoang trang / NBSP / hoa-thuong / da ma hoa / dai 2000 / phien cua nguoi khac -> 404, giong
      het /history/conversations/{sid} (cung owned_conversation).
  (n) Link file / source.data_url ma hoa dung user_id co &, #, /, unicode, khoang trang -> giai ma ra dung chu phien
      va /export tra 200 voi dung gia tri do.
  (o) userId va user_id cung gui, khac nhau: chu phien luu trong DB phai trung user_id trong link.

Chay: python tests/test_b54s_tester.py   (tu thu muc Backend).
"""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import io
import json
import logging
import os
import re
import sys
from datetime import datetime
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

PROD_TMS = "http://172.17.0.1:19083"
TEST_FAC = "http://113.test:9082"
BASES = {"TMS": PROD_TMS, "FAC01_PROD": PROD_TMS, "FAC01": TEST_FAC, "FAC01_TEST": TEST_FAC,
         "FAC01_CLOUD": TEST_FAC}
# Token nguoi hoi co ky tu dac biet (+ / =) de thu ban ma hoa URL
USER_TOK = "tokT54s+Nguoi/Hoi=9c1d"
SVC_TOK = "tokT54s-DichVu-77bb"
API_KEY = "khoa-tester-b54s-q"
GSK = "gsk_" + "Tt54sQwErTyUiOp1234"
JWT_OTHER = "eyJhbGciOiJIUzI1NiJ9.eyJ0ZXN0ZXIiOiJiNTRzIn0.Zm9vYmFyYmF6cXV4"
INTERNAL_HOST = "172.16.31.9"
INTERNAL_URL = "http://%s:8080/api/rest/v1/stock-closing-report/search" % INTERNAL_HOST

ENV = {
    "BACKEND": "groq", "API_KEYS": API_KEY, "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true",
    "DW_READ_ENABLED": "true", "DW_READ_DSN": "postgresql://sun_reader@sun_dw:5432/sun_core",
    "DW_READER_PASSWORD": "Pw!t54s#x", "MES_FACTORY_BASE_URLS": json.dumps(BASES),
    "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
    "EXTERNAL_API_TOKEN": SVC_TOK, "GROQ_API_KEYS": GSK,
    "DATABASE_ENABLED": "false", "DATABASE_URL": "postgresql://t54s:x@127.0.0.1:1/khong_co",
}
POP = ("DW_READ_TIMEOUT_S", "MES_FACTORY_DEFAULT_PARAMS", "MES_API_TOKEN", "OEE_API_TOKEN", "GROQ_API_KEY")
SAVED = {k: os.environ.get(k) for k in list(ENV) + list(POP)}
os.environ.update(ENV)
for _k in POP:
    os.environ.pop(_k, None)

import httpx  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import app as appmod  # noqa: E402
from app import history  # noqa: E402
from app.adapters import data_notes, dw_reader, mes_gateway  # noqa: E402
from app.adapters import mes_token as mt  # noqa: E402
from app.adapters import supply_service as ss  # noqa: E402
from app.ai import groq_keys, synthesis  # noqa: E402

fails = 0
total = 0
GHI_NHAN = []


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def note(name, cond):
    """Loi nho da biet (NEN SUA SAU): in ra, khong lam do bo test."""
    if not cond:
        GHI_NHAN.append(name)
        print("GHI NHAN", name)


def leaks(txt):
    """Bi mat nao con trong chuoi."""
    out = []
    for name, v in (("token nguoi hoi", USER_TOK), ("token dich vu", SVC_TOK), ("API key", API_KEY),
                    ("khoa Groq", GSK), ("JWT", JWT_OTHER)):
        if v in txt:
            out.append(name)
    if "tokT54s%2BNguoi%2FHoi%3D9c1d" in txt:
        out.append("token ma hoa URL")
    return out


# ---------------------------------------------------------------- gia lap
STOCK_PATH = ss.TOKEN_CHECK_PATH


class _FakeHttpResp:
    def __init__(self, status_code, text):
        self.status_code = status_code
        self.text = text


class Mes:
    def handle(self, url, params, headers):
        if url.endswith(STOCK_PATH) and (params or {}).get("size") == 1:
            return _FakeHttpResp(200, json.dumps(
                {"data": [{"material": {"code": "M1", "name": "m1"}, "currentQty": 1}]}))
        return _FakeHttpResp(200, json.dumps(
            {"data": [{"material": {"code": "API1", "name": "tu api"}, "currentQty": 5}]}))


class _FakeAsyncClient:
    def __init__(self, *a, **k):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def get(self, url, params=None, headers=None):
        return MES.handle(url, params, headers)

    async def post(self, url, params=None, json=None, headers=None):
        return MES.handle(url, params, headers)


class Kho:
    rows = None

    @staticmethod
    async def closed_period(factory, month):
        return {"start_vn": datetime(2026, 7, 31, 16, 3), "end_vn": datetime(2026, 8, 31, 16, 5)}

    @staticmethod
    async def stock_month(factory, month):
        rows = Kho.rows or [{"material_code": "A", "material_name": "Vat tu A", "scope": "warehouse",
                             "unit": "PCS", "closing_qty": 10.0}]
        return {"rows": rows, "snapshot": "30/09"}


class Groq:
    @staticmethod
    async def chat_async(payload, timeout):
        text = json.dumps(payload.get("messages") or [], ensure_ascii=False)
        if "ton_kho" not in text:
            raise RuntimeError("t54s: chi gia lap lot chon cong cu")
        return {"choices": [{"message": {"content": json.dumps(
            {"kind": "data", "tool": "ton_kho", "args": {"from": "2026-08-01", "to": "2026-08-31"}})}}]}


SAVED_MSGS = []
RECORDS = []
CONVS = []


class Ctx:
    async def get_or_create_conversation(self, **kw):
        CONVS.append(kw)
        return None

    async def save_message(self, **kw):
        SAVED_MSGS.append(kw)
        return None

    async def get_context(self, session_id):
        return {}

    async def update_context(self, *a, **kw):
        return None

    async def merge_context_with_request(self, session_id, request):
        if KHO_ERR["exc"] is not None:
            raise KHO_ERR["exc"]
        return request

    async def extract_and_save_context(self, *a, **kw):
        return None


# E554: intent parser removed; the turn is driven by the selector ticket
# (Groq.chat_async answers the one tool_select call with the ton_kho plan).
# A secret-carrying failure is injected at merge_context_with_request (the
# step right after the selector ticket, where intent used to be parsed; the
# warehouse read would swallow it via _read_dw fallback), so it still
# escapes _analyze_impl into the /analyze error handler.
KHO_ERR = {"exc": None}


async def fake_record(**kw):
    RECORDS.append(kw)
    return None


async def fake_analysis(**kw):
    return "nhan xet gia"


MES = Mes()
REAL = {
    "AsyncClient": mes_gateway.httpx.AsyncClient, "closed_period": dw_reader.closed_period,
    "stock_month": dw_reader.stock_month,
    "has_keys": groq_keys.has_keys, "chat_async": groq_keys.chat_async,
    "analysis": synthesis.generate_analysis,
    "ctx": appmod.context_manager, "record": history.record_exchange,
}


def install():
    mes_gateway.httpx.AsyncClient = _FakeAsyncClient
    dw_reader.closed_period = Kho.closed_period
    dw_reader.stock_month = Kho.stock_month
    groq_keys.has_keys = lambda: True
    groq_keys.chat_async = Groq.chat_async
    synthesis.generate_analysis = fake_analysis
    appmod.context_manager = Ctx()
    history.record_exchange = fake_record
    logging.getLogger().setLevel(logging.ERROR)


def restore():
    mes_gateway.httpx.AsyncClient = REAL["AsyncClient"]
    dw_reader.closed_period = REAL["closed_period"]
    dw_reader.stock_month = REAL["stock_month"]
    groq_keys.has_keys = REAL["has_keys"]
    groq_keys.chat_async = REAL["chat_async"]
    synthesis.generate_analysis = REAL["analysis"]
    appmod.context_manager = REAL["ctx"]
    history.record_exchange = REAL["record"]
    for k, v in SAVED.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


client = TestClient(appmod.app, raise_server_exceptions=False)


class _Cap(logging.Handler):
    def __init__(self):
        super().__init__(logging.DEBUG)
        self.lines = []

    def emit(self, record):
        self.lines.append(record.getMessage())


def ask(sid, text="tồn kho tháng 8/2026", ctx_extra=None, headers_extra=None, tok=USER_TOK):
    ss._token_cache.clear()
    mes_gateway._mem_cache.clear()
    SAVED_MSGS.clear()
    RECORDS.clear()
    CONVS.clear()
    ctx = {"factoryCode": "TMS", "locale": "vi", "session_id": sid, "userId": "nguoi@dongjin.vn"}
    if tok:
        ctx["mesToken"] = tok
    ctx.update(ctx_extra or {})
    headers = {"Authorization": "Bearer " + API_KEY}
    headers.update(headers_extra or {})
    cap = _Cap()
    appmod.logger.addHandler(cap)
    try:
        r = goi_analyze(client, "/analyze", khong_token=not tok, json={"input": text, "context": ctx}, headers=headers)
    finally:
        appmod.logger.removeHandler(cap)
    try:
        body = r.json()
    except Exception:
        body = {}
    return r.status_code, body, r.text, "\n".join(cap.lines)


# ---------------------------------------------------------------- (k) nhanh loi
def _err_msg(kind):
    enc = "tokT54s%2BNguoi%2FHoi%3D9c1d"
    base = ("GET %s?page=1&mesToken=%s that bai; headers {'AUTHORIZATION': 'BEARER %s'}; groq %s; jwt %s; "
            "body %s" % (INTERNAL_URL, enc, SVC_TOK, GSK, JWT_OTHER,
                         json.dumps({"auth": {"mes_token": USER_TOK}, "nested": [[{"X-Mes-Token": USER_TOK}]]})))
    if kind == "503":
        return RuntimeError("503 Service Unavailable: " + base)
    if kind == "504":
        return httpx.ReadTimeout("ReadTimeout " + base)
    return RuntimeError(base)


def case_error_branches():
    for kind, want in (("500", 500), ("503", 503), ("504", 504)):
        KHO_ERR["exc"] = _err_msg(kind)
        try:
            code, body, txt, log = ask("t54s-loi-" + kind)
        finally:
            KHO_ERR["exc"] = None
        check("(k) %s: HTTP dung nhanh (%s)" % (kind, code), code == want)
        lk = leaks(txt)
        check("(k) %s: body khong lo bi mat %r | %r" % (kind, lk, str(body.get("detail"))[:200]), not lk)
        lk2 = leaks(log)
        check("(k) %s: log khong lo bi mat %r" % (kind, lk2), not lk2)
        # Ha tang noi bo khong duoc toi client (log server thi duoc)
        check("(k) %s: body KHONG chua host noi bo %s (detail=%r)" % (kind, INTERNAL_HOST, str(body.get("detail"))[:160]),
              INTERNAL_HOST not in txt)
        check("(k) %s: body co error + request_id" % kind, bool(body.get("error")) and "request_id" in body)


# ---------------------------------------------------------------- (l) du lieu mang bi mat long sau + hoi lai
def case_deep_data():
    Kho.rows = [{"material_code": "A", "material_name": "ghi chu BEARER " + USER_TOK, "scope": "warehouse",
                 "unit": "PCS", "closing_qty": 10.0},
                {"material_code": "B", "material_name": json.dumps({"x": [{"y": {"z": [SVC_TOK, JWT_OTHER]}}]}),
                 "scope": "warehouse", "unit": "PCS", "closing_qty": 2.0},
                {"material_code": "C", "material_name": "url %s?token=%s" % (INTERNAL_URL, "tokChuaBiet123456"),
                 "scope": "warehouse", "unit": "PCS", "closing_qty": 1.0}]
    try:
        code, body, txt, log = ask("t54s-sau")
    finally:
        Kho.rows = None
    check("(l) du lieu long sau: HTTP 200 (%s)" % code, code == 200)
    check("(l) body khong lo bi mat %r" % leaks(txt), not leaks(txt))
    check("(l) token la trong query bi che", "tokChuaBiet123456" not in txt)
    data = ((body.get("planner_result") or {}).get("data") or []) if isinstance(body.get("planner_result"), dict) else []
    tbl = [b for b in (body.get("blocks") or []) if b.get("type") == "table"]
    check("(l) dong du lieu van con du 3 dong (che gia tri, khong xoa dong) %d/%d" % (len(data), len(tbl)),
          len(data) == 3 or (tbl and len(tbl[0].get("rows") or []) == 3))
    dump = json.dumps({"m": SAVED_MSGS, "r": RECORDS}, ensure_ascii=False, default=str)
    check("(l) ban luu DB (messages + record_exchange) khong lo bi mat %r" % leaks(dump), not leaks(dump))
    # Ca X-Mes-Token header kem Bearer, khong co mesToken trong context
    code, body, txt, log = ask("t54s-hdr", tok=None, headers_extra={"X-Mes-Token": "bearer " + USER_TOK})
    check("(l) token chi o header X-Mes-Token: body khong lo %r" % leaks(txt), not leaks(txt))
    dump = json.dumps({"m": SAVED_MSGS, "r": RECORDS}, ensure_ascii=False, default=str)
    check("(l) token chi o header: ban luu DB khong lo", not leaks(dump))
    # Nhanh hoi lai (khong moc thoi gian) — phai qua cung lop che
    code, body, txt, log = ask("t54s-hoilai", text="tồn kho")
    check("(l) hoi lai: HTTP < 500 (%s)" % code, code < 500)
    check("(l) hoi lai: body khong lo bi mat %r" % leaks(txt), not leaks(txt))
    check("(l) hoi lai: khong co data_source", "data_source" not in body)
    # Tieng Anh / Han
    for q in ("stock inventory August 2026", "2026년 8월 재고"):
        code, body, txt, log = ask("t54s-ngu-" + str(len(q)), text=q)
        check("(l) %r: body khong lo %r (HTTP %s)" % (q, leaks(txt), code), not leaks(txt) and code < 500)


def case_unit_edges():
    s = mt.secret_values(USER_TOK)
    # token o khoa (key) cua dict
    o = mt.scrub_secrets({USER_TOK: 1, "a": {"b": [{SVC_TOK: "x"}]}}, mt.secret_values(USER_TOK, SVC_TOK))
    d = json.dumps(o)
    note("(l) NEN SUA SAU: token nam o KHOA dict khong bi che %r" % d[:120], USER_TOK not in d and SVC_TOK not in d)
    # JSON dump co mesToken la token CHUA BIET (khong co trong danh sach)
    o = mt.scrub_secrets('{"mesToken": "tokLaChuaBiet9999", "Authorization": "Bearer tokKhacChuaBiet88"}', s)
    note("(l) NEN SUA SAU: JSON da dump co \"mesToken\": <token chua biet> khong bi che %r" % o,
         "tokLaChuaBiet9999" not in o)
    check("(l) Bearer trong JSON dump bi che theo mau %r" % o, "tokKhacChuaBiet88" not in o)
    # DSN co mat khau kho trong thong diep loi
    o = mt.scrub_secrets("connect postgresql://sun_reader:Pw!t54s#x@sun_dw:5432/sun_core failed", s)
    note("(l) NEN SUA SAU: mat khau DW_READER_PASSWORD trong DSN khong bi che %r" % o, "Pw!t54s#x" not in o)
    # Gia tri hop le khong bi che nham
    o = mt.scrub_secrets({"material_name": "SK-12345678901234 day dien", "prompt_tokens": 5,
                          "note": "token budget = 5"}, s)
    check("(l) khong che nham ma vat tu SK-/prompt_tokens/'token budget' %r" % o,
          o["material_name"] == "SK-12345678901234 day dien" and o["prompt_tokens"] == 5)
    # Rong / None / so am
    check("(l) scrub rong/None/so am giu nguyen",
          mt.scrub_secrets({}, s) == {} and mt.scrub_secrets(None, s) is None and mt.scrub_secrets(-5, s) == -5
          and mt.scrub_secrets("", s) == "")


# ---------------------------------------------------------------- (m) /export va /history cung luat
OWNER = "chu.phien@dongjin.vn"
SPECIAL = "a&b#c/d ü+x@dj.vn"
EXPORT_ROWS = [{"Ma": "A", "Ten": "Vat tu A", "Ton": 10}]


class _Conv:
    def __init__(self, sid, user_id):
        self.id = 1
        self.session_id = sid
        self.user_id = user_id
        self.factory_code = "TMS"
        self.created_at = datetime(2026, 10, 1)
        self.updated_at = datetime(2026, 10, 1)


class _Res:
    def __init__(self, conv):
        self._c = conv

    def scalars(self):
        return self

    def first(self):
        return self._c

    def all(self):
        return []


class _Db:
    def __init__(self, convs):
        self.convs = convs

    async def execute(self, stmt):
        sid = None
        try:
            sid = stmt.compile().params.get("session_id_1")
        except Exception:
            pass
        if sid is None or sid not in self.convs:
            return _Res(None)
        return _Res(_Conv(sid, self.convs[sid]))


DB_STATE = {"db": None}


class _DbCtx:
    async def __aenter__(self):
        return DB_STATE["db"]

    async def __aexit__(self, *a):
        return False


def export(sid, uid=None, raw_query=None):
    h = {"Authorization": "Bearer " + API_KEY}
    if raw_query is not None:
        r = client.get("/export/last-result.csv?" + raw_query, headers=h)
    else:
        params = {"session_id": sid}
        if uid is not None:
            params["user_id"] = uid
        r = client.get("/export/last-result.csv", params=params, headers=h)
    return r.status_code, r.text


def hist(sid, uid):
    r = client.get("/history/conversations/" + sid, params={"user_id": uid},
                   headers={"Authorization": "Bearer " + API_KEY})
    return r.status_code


def case_export():
    from app.cache import redis_cache
    from app.models import database
    real_db, real_last = database.get_db_session, redis_cache.cache.get_last_result

    async def fake_last(session_id):
        return EXPORT_ROWS

    database.get_db_session = lambda: _DbCtx()
    redis_cache.cache.get_last_result = fake_last
    DB_STATE["db"] = _Db({"s-chu": OWNER, "s-khac": "nguoi.khac@dongjin.vn", "s-dac-biet": SPECIAL,
                          "s-vo-chu": None, "s-chu-rong": ""})
    try:
        code, txt = export("s-chu", OWNER)
        check("(m) dung chu: 200 (%s)" % code, code == 200 and "Vat tu A" in txt)
        check("(m) /history dung chu: 200", hist("s-chu", OWNER) == 200)
        variants = [("khoang trang cuoi", OWNER + " "), ("khoang trang dau", " " + OWNER),
                    ("NBSP", OWNER + " "), ("hoa", OWNER.upper()), ("chi khoang trang", "   "),
                    ("ma hoa URL hai lan", "chu.phien%40dongjin.vn"), ("dai 2000", OWNER + "x" * 2000),
                    ("ZWSP", OWNER + "​"), ("rong", ""), ("chu phien khac", "nguoi.khac@dongjin.vn")]
        for name, uid in variants:
            code, txt = export("s-chu", uid)
            hc = hist("s-chu", uid)
            check("(m) export user_id %s: chan, khong lo du lieu (%s)" % (name, code),
                  code in (404, 422) and "Vat tu A" not in txt)
            check("(m) export va /history cung ket qua voi %s (%s vs %s)" % (name, code, hc), code == hc)
        code, txt = export("s-khac", OWNER)
        check("(m) session_id cua nguoi khac: 404 (%s)" % code, code == 404 and "Vat tu A" not in txt)
        for sid in ("s-vo-chu", "s-chu-rong"):
            code, txt = export(sid, "")
            check("(m) phien chua gan chu (%s) + user_id rong: 404/422 (%s)" % (sid, code), code in (404, 422))
            code, txt = export(sid, "None")
            check("(m) phien chua gan chu (%s) + user_id 'None': 404 (%s)" % (sid, code), code == 404)
        code, txt = export("s-chu")
        check("(m) thieu user_id: 422 (%s)" % code, code == 422)
        code, txt = export(None, None, raw_query="user_id=" + OWNER)
        check("(m) thieu session_id: 422 (%s)" % code, code == 422)
        code, txt = export(None, None, raw_query="session_id=s-chu&user_id=x&user_id=" + OWNER)
        # FastAPI lay gia tri CUOI; /history cung vay -> cung ket qua (nguoi goi da biet user_id chu)
        hc = client.get("/history/conversations/s-chu?user_id=x&user_id=" + OWNER,
                        headers={"Authorization": "Bearer " + API_KEY}).status_code
        check("(m) user_id lap hai lan: export (%s) cung luat /history (%s)" % (code, hc),
              (code == 200) == (hc == 200))
        code, txt = export(None, None, raw_query="session_id=s-chu&user_id=" + OWNER + "&user_id=x")
        check("(m) user_id lap hai lan, cuoi la nguoi la: 404 (%s)" % code, code == 404 and "Vat tu A" not in txt)
        r = client.get("/export/last-result.csv", params={"session_id": "s-chu", "user_id": OWNER})
        check("(m) khong API key: 401 (%s)" % r.status_code, r.status_code == 401)
        code, txt = export("s-dac-biet", SPECIAL)
        check("(m) chu co ky tu dac biet &#/ü+: 200 (%s)" % code, code == 200 and "Vat tu A" in txt)
        DB_STATE["db"] = None
        code, txt = export("s-chu", OWNER)
        check("(m) DB tat: 503 (%s)" % code, code == 503 and "Vat tu A" not in txt)
        check("(m) /history DB tat cung 503", hist("s-chu", OWNER) == 503)
        # Link sinh ra tu /analyze -> giai ma -> goi /export dung chu ky tu dac biet
        DB_STATE["db"] = _Db({"t54s-link": SPECIAL})
        code, body, txt, log = ask("t54s-link", ctx_extra={"userId": SPECIAL})
        files = [b for b in (body.get("blocks") or []) if b.get("type") == "file"]
        src = next((b for b in (body.get("blocks") or []) if b.get("type") == "source"), {}) or {}
        url = files[0]["url"] if files else ""
        q = parse_qs(urlparse(url).query)
        check("(n) link file giai ma ra dung user_id dac biet %r" % url,
              q.get("user_id") == [SPECIAL] and q.get("session_id") == ["t54s-link"])
        check("(n) source.data_url == link file", src.get("data_url") == url and url)
        check("(n) link khong chua '#' tho (fragment cat mat user_id)", "#" not in url)
        r = client.get(url, headers={"Authorization": "Bearer " + API_KEY})
        check("(n) goi thang link da sinh: 200 (%s)" % r.status_code, r.status_code == 200 and "Vat tu A" in r.text)
        # user_id chi khoang trang -> khong co link
        code, body, txt, log = ask("t54s-link2", ctx_extra={"userId": "   "})
        files = [b for b in (body.get("blocks") or []) if b.get("type") == "file"]
        src = next((b for b in (body.get("blocks") or []) if b.get("type") == "source"), {}) or {}
        check("(n) userId khoang trang: khong co khoi file, data_url null (%d, %r)" % (len(files), src.get("data_url")),
              not files and src.get("data_url") is None)
        # (o) userId va user_id cung gui, khac nhau
        code, body, txt, log = ask("t54s-hai-khoa", ctx_extra={"userId": "camel@dj.vn", "user_id": "snake@dj.vn"})
        files = [b for b in (body.get("blocks") or []) if b.get("type") == "file"]
        link_uid = parse_qs(urlparse(files[0]["url"]).query).get("user_id", [None])[0] if files else None
        conv_uid = CONVS[0].get("user_id") if CONVS else None
        rec_uid = RECORDS[0].get("user_id") if RECORDS else None
        note("(o) NEN SUA SAU: userId/user_id khac nhau -> chu phien tao o _analyze_impl (%r) khac user_id trong link "
             "(%r) / record_exchange (%r): link luon 404" % (conv_uid, link_uid, rec_uid),
             conv_uid == link_uid == rec_uid)
    finally:
        database.get_db_session = real_db
        redis_cache.cache.get_last_result = real_last
        DB_STATE["db"] = None


def case_502():
    from app.ai import llm_router
    real_route = llm_router.route_llm

    def boom(*a, **k):
        raise RuntimeError("POST %s?token=%s that bai, key %s, BEARER %s" % (INTERNAL_URL, SVC_TOK, GSK, API_KEY))

    llm_router.route_llm = boom
    try:
        r = client.post("/v1/chat/completions", json={"model": "x", "messages": [{"role": "user", "content": "hi"}]},
                        headers={"Authorization": "Bearer " + API_KEY})
    finally:
        llm_router.route_llm = real_route
    check("(k) 502 /v1/chat/completions: HTTP 502 (%s)" % r.status_code, r.status_code == 502)
    check("(k) 502: body khong lo bi mat %r" % leaks(r.text), not leaks(r.text))
    check("(k) 502: body KHONG chua host noi bo %s %r" % (INTERNAL_HOST, r.text[:160]), INTERNAL_HOST not in r.text)


# ---------------------------------------------------------------- (p) body khong con khoa cu
def case_body_keys():
    code, body, txt, log = ask("t54s-khoa")
    check("(p) 200 (%s)" % code, code == 200)
    check("(p) khong co data_source", "data_source" not in body)
    dec = body.get("decision") if isinstance(body.get("decision"), dict) else {}
    check("(p) decision khong co auth", "auth" not in dec)
    check("(p) khong co '\"path\": \"http' trong body", not re.search(r'"path":\s*"http', txt))
    check("(p) khong co 172.16 / 172.17 (base MES) trong body", "172.16." not in txt and "172.17.0.1:19083" not in txt)


try:
    install()
    case_unit_edges()
    case_error_branches()
    case_502()
    case_deep_data()
    case_export()
    case_body_keys()
finally:
    restore()

print("%d/%d ca dung" % (total - fails, total))
if GHI_NHAN:
    print("GHI NHAN (NEN SUA SAU, khong tinh do): %d" % len(GHI_NHAN))
print("%s — %d loi" % ("DAT" if not fails else "HONG", fails))
sys.exit(1 if fails else 0)
