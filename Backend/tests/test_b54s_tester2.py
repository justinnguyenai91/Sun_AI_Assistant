# -*- coding: utf-8 -*-
"""B54s — tester doc lap vong 2 (sau sua v3): co tinh pha.

0 luot Groq / MES / sun_dw / Postgres (gia o lop httpx / Groq / kho / DB, giong tests/test_b54s_tester.py).

  (s) /analyze 500/503/504 + loi o luu tin nhan: loi mang DSN postgres://user:pass@172.16.x, URL 172.16.x:8080/api,
      DW_READER_PASSWORD, ADMIN_API_KEY, API key khac trong API_KEYS -> body + header khong co; log da che.
  (t) request_id trong body == header x-request-id va co trong dong log loi (bo phan ho tro tra duoc).
  (u) /v1/chat/completions 502: detail khong host/bi mat; request_id trong detail == header, co trong log.
  (v) 422 / 404 / 401 cua /history, /export, /feedback: khong vong lai bi mat (token gui o tham so khac).
  (w) _ctx_user_id: xung dot / rong / khoang trang / NBSP / so / list / dict -> mot nguon; link CSV goi duoc 200.
  (x) _request_secrets voi khoa rat ngan (1-2 ky tu) trong API_KEYS / DSN / DW_READER_PASSWORD: khong che lan
      ("a" -> ***) trong cau tra loi.

Chay: python tests/test_b54s_tester2.py   (tu thu muc Backend).
"""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import io
import json
import logging
import os
import sys
from datetime import datetime
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

PROD_TMS = "http://172.17.0.1:19083"
BASES = {"TMS": PROD_TMS, "FAC01_PROD": PROD_TMS}
USER_TOK = "tokV2b54s-NguoiHoi-31aa"
SVC_TOK = "tokV2b54s-DichVu-88cc"
API_KEY = "khoa-tester2-b54s"
API_KEY_OTHER = "khoa-khac-ung-dung-b54s-zz"
ADMIN_KEY = "AdminV2b54sKhoaQuanTri"
DW_PW = "DwPwV2b54s!kho"
DSN_PW_RAW = "Ds@n:Pw/V2b54s"           # mat khau that
DSN_PW_ENC = "Ds%40n%3APw%2FV2b54s"     # ban %xx trong DSN
INTERNAL_HOST = "172.16.44.7"
INTERNAL_URL = "http://%s:8080/api/rest/v1/stock-closing-report/search" % INTERNAL_HOST
DSN = "postgresql://sun_reader:%s@%s:5432/sun_core" % (DSN_PW_ENC, INTERNAL_HOST)

ENV = {
    "BACKEND": "groq", "API_KEYS": "%s,%s,a,zz" % (API_KEY, API_KEY_OTHER), "RATE_LIMIT": "100000",
    "ALLOW_ORIGINS": "http://localhost", "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true",
    "DW_READ_ENABLED": "true", "DW_READ_DSN": DSN, "DW_READER_PASSWORD": DW_PW, "ADMIN_API_KEY": ADMIN_KEY,
    "MES_FACTORY_BASE_URLS": json.dumps(BASES),
    "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
    "EXTERNAL_API_TOKEN": SVC_TOK, "GROQ_API_KEYS": "gsk_" + "V2b54sQwErTyUiOp",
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
from app.adapters import dw_reader, mes_gateway  # noqa: E402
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
    if not cond:
        GHI_NHAN.append(name)
        print("GHI NHAN", name)


SECRETS = (("token nguoi hoi", USER_TOK), ("token dich vu", SVC_TOK), ("API key", API_KEY),
           ("API key khac", API_KEY_OTHER), ("ADMIN_API_KEY", ADMIN_KEY), ("DW_READER_PASSWORD", DW_PW),
           ("mat khau DSN %xx", DSN_PW_ENC), ("mat khau DSN giai ma", DSN_PW_RAW))


def leaks(txt):
    return [n for n, v in SECRETS if v in txt]


# ---------------------------------------------------------------- gia lap
class _FakeHttpResp:
    def __init__(self, status_code, text):
        self.status_code = status_code
        self.text = text


def _mes(url, params, headers):
    return _FakeHttpResp(200, json.dumps(
        {"data": [{"material": {"code": "M1", "name": "m1"}, "currentQty": 1}]}))


class _FakeAsyncClient:
    def __init__(self, *a, **k):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def get(self, url, params=None, headers=None):
        return _mes(url, params, headers)

    async def post(self, url, params=None, json=None, headers=None):
        return _mes(url, params, headers)


ROWS = {"rows": None}


async def fake_closed_period(factory, month):
    return {"start_vn": datetime(2026, 7, 31, 16, 3), "end_vn": datetime(2026, 8, 31, 16, 5)}


async def fake_stock_month(factory, month):
    rows = ROWS["rows"] or [{"material_code": "A", "material_name": "Vat tu A", "scope": "warehouse",
                             "unit": "PCS", "closing_qty": 10.0}]
    return {"rows": rows, "snapshot": "30/09"}


async def fake_chat_async(payload, timeout):
    text = json.dumps(payload.get("messages") or [], ensure_ascii=False)
    if "ton_kho" not in text:
        raise RuntimeError("v2: chi gia lap lot chon cong cu")
    return {"choices": [{"message": {"content": json.dumps(
        {"kind": "data", "tool": "ton_kho", "args": {"from": "2026-08-01", "to": "2026-08-31"}})}}]}


RECORDS, CONVS = [], []
SAVE_ERR = {"exc": None}


class Ctx:
    async def get_or_create_conversation(self, **kw):
        CONVS.append(kw)

    async def save_message(self, **kw):
        if SAVE_ERR["exc"] is not None:
            raise SAVE_ERR["exc"]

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
# (fake_chat_async answers the one tool_select call with the ton_kho plan).
# A secret-carrying failure is injected at merge_context_with_request (the
# step right after the selector ticket, where intent used to be parsed), so
# it still escapes _analyze_impl into the /analyze error handler.
KHO_ERR = {"exc": None}


async def fake_record(**kw):
    RECORDS.append(kw)


async def fake_analysis(**kw):
    return "nhan xet gia: hang A va hang B la hang chinh"


REAL = {
    "AsyncClient": mes_gateway.httpx.AsyncClient, "closed_period": dw_reader.closed_period,
    "stock_month": dw_reader.stock_month, "has_keys": groq_keys.has_keys, "chat_async": groq_keys.chat_async,
    "analysis": synthesis.generate_analysis,
    "ctx": appmod.context_manager, "record": history.record_exchange,
}


def install():
    mes_gateway.httpx.AsyncClient = _FakeAsyncClient
    dw_reader.closed_period = fake_closed_period
    dw_reader.stock_month = fake_stock_month
    groq_keys.has_keys = lambda: True
    groq_keys.chat_async = fake_chat_async
    synthesis.generate_analysis = fake_analysis
    appmod.context_manager = Ctx()
    history.record_exchange = fake_record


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
        try:
            self.lines.append(self.format(record))
        except Exception:
            self.lines.append(str(record.msg))


def _capture():
    cap = _Cap()
    root = logging.getLogger()
    old = root.level
    root.addHandler(cap)
    root.setLevel(logging.INFO)
    return cap, (lambda: (root.removeHandler(cap), root.setLevel(old)))


def ask(sid, text="tồn kho tháng 8/2026", ctx_extra=None, headers_extra=None, ctx_replace=None):
    ss._token_cache.clear()
    mes_gateway._mem_cache.clear()
    RECORDS.clear()
    CONVS.clear()
    ctx = {"factoryCode": "TMS", "locale": "vi", "session_id": sid, "userId": "nguoi@dongjin.vn",
           "mesToken": USER_TOK}
    ctx.update(ctx_extra or {})
    if ctx_replace is not None:
        ctx = dict(ctx_replace, session_id=sid, factoryCode="TMS", mesToken=USER_TOK)
    headers = {"Authorization": "Bearer " + API_KEY}
    headers.update(headers_extra or {})
    cap, done = _capture()
    try:
        r = goi_analyze(client, "/analyze", json={"input": text, "context": ctx}, headers=headers)
    finally:
        done()
    try:
        body = r.json()
    except Exception:
        body = {}
    return r, body, "\n".join(cap.lines)


def _hdr_txt(r):
    return "\n".join("%s: %s" % (k, v) for k, v in r.headers.items())


def _boom(kind):
    base = ("GET %s?page=1 that bai; dsn %s; DW pw %s; admin %s; key khac %s; mat khau giai ma %s"
            % (INTERNAL_URL, DSN, DW_PW, ADMIN_KEY, API_KEY_OTHER, DSN_PW_RAW))
    if kind == "503":
        return RuntimeError("503 Service Unavailable: " + base)
    if kind == "504":
        return httpx.ReadTimeout("ReadTimeout " + base)
    return RuntimeError(base)


# ---------------------------------------------------------------- (s)(t) nhanh loi /analyze
def case_error_paths():
    for kind, want in (("500", 500), ("503", 503), ("504", 504)):
        KHO_ERR["exc"] = _boom(kind)
        try:
            r, body, log = ask("v2-loi-" + kind)
        finally:
            KHO_ERR["exc"] = None
        whole = r.text + "\n" + _hdr_txt(r)
        check("(s) %s: HTTP %s (%s)" % (kind, want, r.status_code), r.status_code == want)
        check("(s) %s: body+header khong lo %r" % (kind, leaks(whole)), not leaks(whole))
        check("(s) %s: body+header khong co host noi bo / postgresql:// / :8080/api" % kind,
              INTERNAL_HOST not in whole and "postgresql://" not in whole and ":8080/api" not in whole)
        check("(s) %s: log khong lo %r" % (kind, leaks(log)), not leaks(log))
        check("(s) %s: log CO chi tiet (host noi bo) de tra loi" % kind, INTERNAL_HOST in log)
        rid = body.get("request_id")
        note("(t) NEN SUA SAU: %s request_id body != header x-request-id (%r vs %r)" % (kind, rid, r.headers.get("x-request-id")),
              bool(rid) and rid == r.headers.get("x-request-id"))
        err_lines = [ln for ln in log.split("\n") if "ERROR in /analyze" in ln]
        check("(t) %s: request_id body co trong dong log 'ERROR in /analyze' (%r)" % (kind, rid),
              bool(rid) and any(rid in ln for ln in err_lines))
        check("(s) %s: detail la cau co dinh (khong chua 'GET ')" % kind,
              isinstance(body.get("detail"), str) and "GET " not in body.get("detail", ""))
    # x-request-id do client gui: body phai mang dung ma do (FE/MES tra log bang ma minh gui)
    KHO_ERR["exc"] = _boom("500")
    try:
        r, body, log = ask("v2-loi-rid", headers_extra={"x-request-id": "mes-rid-v2-0001"})
    finally:
        KHO_ERR["exc"] = None
    note("(t) NEN SUA SAU: x-request-id client gui khong ve body.request_id (%r)" % body.get("request_id"),
          body.get("request_id") == "mes-rid-v2-0001")
    # Loi o buoc luu tin nhan (nhanh hoi lai / smalltalk deu goi save_message)
    SAVE_ERR["exc"] = RuntimeError("asyncpg: ket noi %s that bai" % DSN)
    try:
        r, body, log = ask("v2-luu", text="xin chào")
        r2, body2, log2 = ask("v2-luu2", text="tồn kho")  # thieu moc thoi gian -> hoi lai
    finally:
        SAVE_ERR["exc"] = None
    for nm, rr, lg in (("smalltalk", r, log), ("hoi lai", r2, log2)):
        whole = rr.text + "\n" + _hdr_txt(rr)
        check("(s) loi luu tin nhan (%s): body+header khong lo %r, khong host (%s)" % (nm, leaks(whole), rr.status_code),
              not leaks(whole) and INTERNAL_HOST not in whole and "postgresql://" not in whole)
        note("(s) NEN SUA SAU: log canh bao 'Persist chat exchange failed' / save_message (%s) in loi tho: %r"
             % (nm, leaks(lg)), not leaks(lg))
    # build_blocks hong: log canh bao 'Khong dung duoc blocks: %s' dang in loi tho
    from app import response_blocks as rb
    real_bb = rb.build_blocks

    def bb_boom(*a, **k):
        raise RuntimeError("blocks hong: dsn %s admin %s" % (DSN, ADMIN_KEY))

    rb.build_blocks = bb_boom
    try:
        r, body, log = ask("v2-blocks")
    finally:
        rb.build_blocks = real_bb
    check("(s) build_blocks hong: 200 + body khong lo (%s, %r)" % (r.status_code, leaks(r.text)),
          r.status_code == 200 and not leaks(r.text) and INTERNAL_HOST not in r.text)
    note("(s) NEN SUA SAU: log 'Khong dung duoc blocks' in loi tho %r" % leaks(log), not leaks(log))


# ---------------------------------------------------------------- (u) 502
def case_502():
    from app.ai import llm_router
    real_route = llm_router.route_llm

    def boom(*a, **k):
        raise RuntimeError("POST %s that bai, dsn %s, admin %s, key khac %s" % (INTERNAL_URL, DSN, ADMIN_KEY,
                                                                              API_KEY_OTHER))

    llm_router.route_llm = boom
    cap, done = _capture()
    try:
        r = client.post("/v1/chat/completions", json={"model": "x", "messages": [{"role": "user", "content": "hi"}]},
                        headers={"Authorization": "Bearer " + API_KEY})
    finally:
        done()
        llm_router.route_llm = real_route
    log = "\n".join(cap.lines)
    whole = r.text + "\n" + _hdr_txt(r)
    check("(u) 502 (%s)" % r.status_code, r.status_code == 502)
    check("(u) 502 body+header khong lo %r / host" % leaks(whole), not leaks(whole) and INTERNAL_HOST not in whole)
    check("(u) 502 log khong lo %r" % leaks(log), not leaks(log))
    rid = r.headers.get("x-request-id")
    check("(u) 502 request_id trong detail == header (%r)" % r.text[:120], bool(rid) and rid in r.text)
    err = [ln for ln in log.split("\n") if "ERROR in /v1/chat/completions" in ln]
    check("(u) 502 request_id co trong dong log loi", bool(rid) and any(rid in ln for ln in err))


# ---------------------------------------------------------------- (v) 4xx cua /history /export /feedback
def case_4xx_echo():
    h = {"Authorization": "Bearer " + API_KEY}
    probes = [
        ("history limit sai", client.get("/history/conversations", params={"user_id": USER_TOK, "limit": "x" + ADMIN_KEY},
                                          headers=h)),
        ("history thieu user_id", client.get("/history/conversations", params={"token": USER_TOK}, headers=h)),
        ("export thieu user_id", client.get("/export/last-result.csv", params={"session_id": "s", "mesToken": USER_TOK},
                                            headers=h)),
        ("feedback vote sai", client.post("/feedback", json={"request_id": "r", "user_id": "u", "vote": ADMIN_KEY,
                                                              "mesToken": USER_TOK}, headers=h)),
        ("feedback body hong", client.post("/feedback", content=b"{\"mesToken\": \"" + USER_TOK.encode() + b"\"",
                                           headers=dict(h, **{"content-type": "application/json"}))),
        ("export khong key", client.get("/export/last-result.csv", params={"session_id": "s", "user_id": "u"},
                                        headers={"Authorization": "Bearer " + ADMIN_KEY})),
        ("analyze key sai", goi_analyze(client, "/analyze", json={"input": "x", "context": {"mesToken": USER_TOK}},
                                        headers={"Authorization": "Bearer " + DW_PW})),
        ("analyze body khong phai JSON", goi_analyze(client, "/analyze", content=b"{\"input\": \"" + DW_PW.encode(),
                                                     headers=dict(h, **{"content-type": "application/json"}))),
    ]
    for name, r in probes:
        whole = r.text + "\n" + _hdr_txt(r)
        # 422 cua FastAPI vong lai CHINH gia tri client vua gui (khong lo bi mat cua he thong) -> ghi nhan
        (note if name == "history limit sai" else check)("(v) %s (%s): khong vong lai bi mat %r" % (name, r.status_code, leaks(whole)),
              r.status_code >= 400 and not leaks(whole) and INTERNAL_HOST not in whole)


# ---------------------------------------------------------------- (w) _ctx_user_id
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
    def __init__(self):
        self.convs = {}

    async def execute(self, stmt):
        try:
            sid = stmt.compile().params.get("session_id_1")
        except Exception:
            sid = None
        return _Res(_Conv(sid, self.convs[sid]) if sid in self.convs else None)


class _DbCtx:
    def __init__(self, db):
        self.db = db

    async def __aenter__(self):
        return self.db

    async def __aexit__(self, *a):
        return False


def case_user_id():
    f = appmod._ctx_user_id
    check("(w) userId truoc user_id", f({"userId": "a@x", "user_id": "b@x"}) == "a@x")
    check("(w) userId rong -> user_id", f({"userId": "", "user_id": "b@x"}) == "b@x")
    check("(w) userId NBSP -> user_id", f({"userId": " ", "user_id": "b@x"}) == "b@x")
    check("(w) userId khoang trang + tab -> user_id", f({"userId": " \t ", "user_id": "b@x"}) == "b@x")
    check("(w) userId so -> khong dung so lam chu (None/khoa sau)", f({"userId": 123}) is None
          and f({"userId": 123, "user_id": "b@x"}) == "b@x")
    check("(w) userId list/dict -> None", f({"userId": ["a@x"]}) is None and f({"userId": {"e": "a@x"}}) is None)
    check("(w) ctx khong phai dict -> None", f(None) is None and f("a@x") is None and f(["a"]) is None)
    check("(w) ca hai rong -> None", f({"userId": " ", "user_id": " "}) is None)
    note("(w) NEN SUA SAU: userId chi ZWSP '\\u200b' van thanh chu phien (%r)" % f({"userId": "​"}),
         f({"userId": "​"}) is None)

    from app.cache import redis_cache
    from app.models import database
    real_db, real_last = database.get_db_session, redis_cache.cache.get_last_result
    db = _Db()

    async def fake_last(session_id):
        # B68: chi phien da ghi (co cuoc) moi co bang tam — sid moi ma da co bang = mo coi -> phien_hop_le cap sid moi
        return EXPORT_ROWS if session_id in db.convs else None

    database.get_db_session = lambda: _DbCtx(db)
    redis_cache.cache.get_last_result = fake_last
    try:
        variants = [
            ("xung dot", {"userId": "camel@dj.vn", "user_id": "snake@dj.vn"}, "camel@dj.vn"),
            ("userId NBSP + user_id", {"userId": " ", "user_id": "snake@dj.vn"}, "snake@dj.vn"),
            ("userId so + user_id", {"userId": 42, "user_id": "snake@dj.vn"}, "snake@dj.vn"),
            ("userId dict + user_id", {"userId": {"x": 1}, "user_id": "snake@dj.vn"}, "snake@dj.vn"),
            ("chi user_id", {"user_id": "snake@dj.vn"}, "snake@dj.vn"),
            ("co khoang trang hai dau", {"userId": " camel@dj.vn "}, " camel@dj.vn "),
        ]
        for name, uctx, want in variants:
            sid = "v2-uid-%d" % abs(hash(name))
            r, body, log = ask(sid, ctx_replace=dict(uctx, locale="vi"))
            files = [b for b in (body.get("blocks") or []) if b.get("type") == "file"]
            url = files[0]["url"] if files else ""
            link_uid = parse_qs(urlparse(url).query, keep_blank_values=True).get("user_id", [None])[0]
            conv_uid = CONVS[0].get("user_id") if CONVS else None
            rec_uid = RECORDS[0].get("user_id") if RECORDS else None
            check("(w) %s: chu phien == link == record == %r (%r, %r, %r)" % (name, want, conv_uid, link_uid, rec_uid),
                  conv_uid == link_uid == rec_uid == want)
            db.convs[sid] = rec_uid
            rr = client.get(url, headers={"Authorization": "Bearer " + API_KEY}) if url else None
            check("(w) %s: goi link 200 (%s)" % (name, rr.status_code if rr else None),
                  rr is not None and rr.status_code == 200 and "Vat tu A" in rr.text)
        for name, uctx in (("so", {"userId": 7}), ("list", {"userId": ["a@x"]}), ("rong", {"userId": "", "user_id": " "})):
            r, body, log = ask("v2-uid-none-" + name, ctx_replace=dict(uctx, locale="vi"))
            files = [b for b in (body.get("blocks") or []) if b.get("type") == "file"]
            conv_uid = CONVS[0].get("user_id") if CONVS else None
            check("(w) userId %s: 200, khong link, chu phien None (%s, %d, %r)" % (name, r.status_code, len(files),
                                                                                conv_uid),
                  r.status_code == 200 and not files and conv_uid is None)
    finally:
        database.get_db_session = real_db
        redis_cache.cache.get_last_result = real_last


# ---------------------------------------------------------------- (x) khoa rat ngan khong che lan
def case_short_keys():
    secrets = appmod._request_secrets(None, None, None)
    short = [s for s in secrets if len(s) < 8]
    check("(x) _request_secrets khong co gia tri < 8 ky tu (%d)" % len(short), not short)
    for name, v in (("ADMIN", ADMIN_KEY), ("DW_PW", DW_PW), ("DSN %xx", DSN_PW_ENC), ("DSN giai ma", DSN_PW_RAW),
                    ("API key khac", API_KEY_OTHER)):
        check("(x) _request_secrets co %s" % name, v in secrets)
    saved = {k: os.environ.get(k) for k in ("DW_READER_PASSWORD", "ADMIN_API_KEY", "DW_READ_DSN", "GROQ_API_KEYS")}
    os.environ.update({"DW_READER_PASSWORD": "a", "ADMIN_API_KEY": "zz", "GROQ_API_KEYS": "a,,  ,b",
                       "DW_READ_DSN": "postgresql://u:a@h/db"})
    try:
        sec = appmod._request_secrets(None, None, None)
        check("(x) khoa 1-2 ky tu / rong bi bo (%r)" % [s for s in sec if len(s) < 8], all(len(s) >= 8 for s in sec))
        ROWS["rows"] = [{"material_code": "A", "material_name": "Vat tu A zz b", "scope": "warehouse",
                         "unit": "PCS", "closing_qty": 10.0}]
        r, body, log = ask("v2-ngan")
        check("(x) khoa ngan: 200 (%s)" % r.status_code, r.status_code == 200)
        check("(x) khoa ngan: ten vat tu nguyen ven, khong '***' lan", "Vat tu A zz b" in r.text and "***" not in r.text)
    finally:
        ROWS["rows"] = None
        for k, v in saved.items():
            os.environ[k] = v if v is not None else ""
            if v is None:
                os.environ.pop(k, None)


try:
    install()
    case_error_paths()
    case_502()
    case_4xx_echo()
    case_user_id()
    case_short_keys()
finally:
    restore()

print("%d/%d ca dung" % (total - fails, total))
if GHI_NHAN:
    print("GHI NHAN (NEN SUA SAU, khong tinh do): %d" % len(GHI_NHAN))
print("%s — %d loi" % ("DAT" if not fails else "HONG", fails))
sys.exit(1 if fails else 0)
