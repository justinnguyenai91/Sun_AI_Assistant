# -*- coding: utf-8 -*-
"""B54s: body /analyze va ban luu DB khong mang bi mat; data_source (URL MES noi bo) khong lot ra body.

Di qua POST /analyze THAT (TestClient), gia o lop httpx (giu mes_gateway.request that), khung giong
tests/test_source_block_b54a1_integration.py. 0 luot Groq / MES / sun_dw.

  (a) scrub_secrets don vi: ten khoa (moi kieu viet), auth dict vs "auth": "bearer", token trong URL / Bearer /
      khoa Groq / JWT trong chuoi, gia tri ngan khong thay, khong sua obj goc, cau truc sau.
  (b) kho + mesToken: toan bo JSON tra ve khong co token nguoi hoi, khong co decision.auth; decision van con.
  (c) API (token dich vu): toan bo JSON khong co token dich vu / API key.
  (d) bang bi cat: block source van co so trang; body khong co data_source, khong co "path" / 172.16.
  (e) loi 500: chi tiet loi kem URL ?token= va token nguoi hoi -> da che.
  (f) DB: save_message (messages.execution_plan) va record_exchange khong nhan token.
  (g) dot bien: go _scrub_response -> token lot lai body (test phai do) ; khong pop data_source -> co lai.

Chay: python tests/test_scrub_b54s.py   (tu thu muc Backend).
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

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

PROD_TMS = "http://172.17.0.1:19083"
TEST_FAC = "http://113.test:9082"
BASES = {"TMS": PROD_TMS, "FAC01_PROD": PROD_TMS, "FAC01": TEST_FAC, "FAC01_TEST": TEST_FAC,
         "FAC01_CLOUD": TEST_FAC}
USER_TOK = "tokB54s-Nguoi-Hoi-7f3a9c"
SVC_TOK = "tokB54s-DichVu-0000aa"
API_KEY = "khoa-thu-b54s-zz"
INTERNAL_URL = "http://172.16.20.7:8080/api/rest/v1/stock-closing-report/search"

ENV = {
    "BACKEND": "groq", "API_KEYS": API_KEY, "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true",
    "DW_READ_ENABLED": "true", "DW_READ_DSN": "postgresql://sun_reader@sun_dw:5432/sun_core",
    "DW_READER_PASSWORD": "Pw!b54s#x", "MES_FACTORY_BASE_URLS": json.dumps(BASES),
    "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
    "EXTERNAL_API_TOKEN": SVC_TOK,
    "DATABASE_ENABLED": "false", "DATABASE_URL": "postgresql://b54s:x@127.0.0.1:1/khong_co",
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
from app.adapters import mes_token as mt  # noqa: E402
from app.adapters import supply_service as ss  # noqa: E402
from app.ai import groq_keys, synthesis  # noqa: E402

fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


# ---------------------------------------------------------------- (a) don vi
def case_unit():
    jwt = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTYifQ.abcDEF123456_-x"
    gsk = "gsk_" + "A1b2C3d4E5f6G7h8I9j0K1"
    src = {
        "decision": {"entity": "stock", "auth": {"mes_token": USER_TOK, "token": USER_TOK},
                     "filters": {"factoryCode": "TMS"}},
        "context": {"mesToken": USER_TOK, "mes_token": USER_TOK, "X-Mes-Token": USER_TOK,
                    "Authorization": "Bearer " + API_KEY, "Cookie": "sid=abc", "api_key": gsk, "userId": "a@b.c"},
        "blocks": [{"type": "file", "url": "/export/last-result.csv?session_id=s1", "auth": "bearer"}],
        "detail": "GET %s?page=2&token=%s&size=50 loi; Authorization: Bearer %s; key %s; jwt %s"
                  % (INTERNAL_URL, "abcXYZ987654", USER_TOK, gsk, jwt),
        "usage": {"prompt_tokens": 12, "completion_tokens": 3, "total_tokens": 15},
        "rows": ({"line": "L1", "note": "ma ngan " + USER_TOK[:5]},),
    }
    before = json.dumps(src, ensure_ascii=False, default=list)
    out = mt.scrub_secrets(src, mt.secret_values(USER_TOK, "Bearer " + API_KEY, "   ", None, 12345, "ngan"))
    dump = json.dumps(out, ensure_ascii=False)
    check("(a) khong sua obj goc", json.dumps(src, ensure_ascii=False, default=list) == before)
    check("(a) khong con token nguoi hoi", USER_TOK not in dump)
    check("(a) khong con API key", API_KEY not in dump)
    check("(a) khong con khoa Groq / JWT / token query", gsk not in dump and jwt not in dump
          and "abcXYZ987654" not in dump)
    check("(a) decision.auth (dict) bi bo, decision con entity/filters %r" % out["decision"],
          "auth" not in out["decision"] and out["decision"]["entity"] == "stock"
          and out["decision"]["filters"] == {"factoryCode": "TMS"})
    check("(a) moi kieu ten khoa token bi bo, userId giu %r" % out["context"],
          out["context"] == {"userId": "a@b.c"})
    check("(a) khoi file giu auth=bearer va url %r" % out["blocks"],
          out["blocks"] == [{"type": "file", "url": "/export/last-result.csv?session_id=s1", "auth": "bearer"}])
    check("(a) query giu tham so khac, chi che token %r" % out["detail"][:120],
          "page=2&token=***&size=50" in out["detail"])
    check("(a) usage (prompt_tokens...) khong bi nham la bi mat", out["usage"] == src["usage"])
    check("(a) tuple -> list, gia tri ngan (5 ky tu) khong bi thay %r" % out["rows"],
          out["rows"] == [{"line": "L1", "note": "ma ngan " + USER_TOK[:5]}])
    # Token A la chuoi con cua token B: thay B truoc, khong de duoi cua B
    a, b = "abcdefgh12", "abcdefgh12-XYZWV"
    o2 = mt.scrub_secrets({"x": "t=" + b}, mt.secret_values(a, b))
    check("(a) token long nhau: thay ban dai truoc %r" % o2, o2 == {"x": "t=***"})
    # Rong / khong phai chuoi / qua sau: khong vo
    check("(a) secret_values bo rong, so, chuoi ngan", mt.secret_values("", None, 5, "   ", "1234567") == [])
    deep = cur = {}
    for _ in range(60):
        cur["n"] = {}
        cur = cur["n"]
    try:
        mt.scrub_secrets(deep, [])
        ok = True
    except RecursionError:
        ok = False
    check("(a) cau truc 60 tang khong tran stack", ok)
    # Token co Bearer + khoang trang / ky tu vo hinh o mep: secret_values phai che ca ban da lam sach
    zw = chr(0x200b)
    sv = mt.secret_values(zw + " Bearer " + USER_TOK + " " + chr(0xa0))
    check("(a) token kem Bearer/ZWSP/NBSP o mep -> che ban sach %r" % (sv,), USER_TOK in sv)
    # Bearer trong chuoi khong co gia tri da biet van bi che theo mau
    o3 = mt.scrub_secrets("header Authorization: bearer QWERTY12345abc", [])
    check("(a) Bearer theo mau %r" % o3, "QWERTY12345abc" not in o3 and "bearer ***" in o3.lower())
    # _truncated_public: chi pages / total_pages / reason
    tp = appmod._truncated_public([{"path": INTERNAL_URL, "pages": 3, "total_pages": 9, "reason": "cap"}, "rac",
                                   None])
    check("(a) _truncated_public bo path %r" % tp, tp == [{"pages": 3, "total_pages": 9, "reason": "cap"}])
    check("(a) _truncated_public None -> []", appmod._truncated_public(None) == [])


# ---------------------------------------------------------------- gia lap (giong B54a1 integration)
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
    truncate = False

    @staticmethod
    async def closed_period(factory, month):
        return {"start_vn": datetime(2026, 7, 31, 16, 3), "end_vn": datetime(2026, 8, 31, 16, 5)}

    @staticmethod
    async def stock_month(factory, month):
        if Kho.truncate:
            # Gia lap mot duong doc bi cat: path la URL noi bo kem token -> khong duoc ra body
            data_notes.mark_truncated(INTERNAL_URL + "?token=" + USER_TOK, 3, 10)
        return {"rows": [{"material_code": "A", "material_name": "Vat tu A", "scope": "warehouse", "unit": "PCS",
                          "closing_qty": 10.0}], "snapshot": "30/09"}


class Groq:
    @staticmethod
    async def chat_async(payload, timeout):
        text = json.dumps(payload.get("messages") or [], ensure_ascii=False)
        if "ton_kho" not in text:
            raise RuntimeError("b54s: chi gia lap lot chon cong cu")
        return {"choices": [{"message": {"content": json.dumps(
            {"kind": "data", "tool": "ton_kho", "args": {"from": "2026-08-01", "to": "2026-08-31"}})}}]}


SAVED_MSGS = []
RECORDS = []


class Ctx:
    async def get_or_create_conversation(self, **kw):
        return None

    async def save_message(self, **kw):
        SAVED_MSGS.append(kw)
        return None

    async def get_context(self, session_id):
        return {}

    async def update_context(self, *a, **kw):
        return None

    async def merge_context_with_request(self, session_id, request):
        if KHO_ERR["msg"]:
            raise RuntimeError(KHO_ERR["msg"])
        return request

    async def extract_and_save_context(self, *a, **kw):
        return None


# E554: intent parser removed; the turn is driven by the selector ticket
# (Groq.chat_async answers the one tool_select call with the ton_kho plan).
# A secret-carrying failure is injected at merge_context_with_request (the
# step right after the selector ticket, where intent used to be parsed), so
# it still escapes _analyze_impl into the /analyze error handler.
KHO_ERR = {"msg": None}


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
    "scrub": appmod._scrub_response,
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
    appmod._scrub_response = REAL["scrub"]
    for k, v in SAVED.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


client = TestClient(appmod.app, raise_server_exceptions=False)


def ask(tok, sid, extra_headers=None):
    ss._token_cache.clear()
    mes_gateway._mem_cache.clear()
    SAVED_MSGS.clear()
    RECORDS.clear()
    ctx = {"factoryCode": "TMS", "locale": "vi", "session_id": sid, "userId": "nguoi@dongjin.vn"}
    if tok:
        ctx["mesToken"] = tok
    headers = {"Authorization": "Bearer " + API_KEY}
    headers.update(extra_headers or {})
    r = goi_analyze(client, "/analyze", khong_token=not tok, json={"input": "tồn kho tháng 8/2026", "context": ctx}, headers=headers)
    try:
        body = r.json()
    except Exception:
        body = {}
    src = next((b for b in (body.get("blocks") or []) if b.get("type") == "source"), None)
    return r.status_code, body, src, r.text


def case_kho():
    code, body, src, txt = ask(USER_TOK, "b54s-kho", {"X-Mes-Token": USER_TOK})
    check("(b) kho: HTTP 200 (%s)" % code, code == 200)
    check("(b) kho: toan bo body khong co token nguoi hoi", USER_TOK not in txt)
    check("(b) kho: body khong co API key", API_KEY not in txt)
    dec = body.get("decision") if isinstance(body.get("decision"), dict) else {}
    check("(b) kho: decision con (entity %r), khong co auth" % dec.get("entity"),
          bool(dec.get("entity")) and "auth" not in dec)
    check("(b) kho: block source van origin=kho (%s)" % (src or {}).get("origin"),
          src is not None and src.get("origin") == "kho")
    check("(b) kho: data_source khong ra body", "data_source" not in body)
    # (f) DB
    eps = [m.get("execution_plan") for m in SAVED_MSGS if m.get("execution_plan")]
    check("(f) save_message co execution_plan (%d) va khong mang token" % len(eps),
          eps and USER_TOK not in json.dumps(eps, ensure_ascii=False, default=str)
          and all("auth" not in e for e in eps))
    check("(f) record_exchange khong nhan token (%d)" % len(RECORDS),
          RECORDS and USER_TOK not in json.dumps(RECORDS, ensure_ascii=False, default=str))


def case_api():
    # B111 (luat B1): truoc day ca nay hoi KHONG token -> /analyze chay che do dich vu (token dich vu). Nay khong token
    # = can dang nhap MES, 0 luot MES -> khong co khoi source. (Duong origin=mes_api cu chi co o che do dich vu nay;
    # co token thi bo nay di kho - da kiem o (b).)
    code, body, src, txt = ask(None, "b54s-api")
    check("(c) api khong token: HTTP 200 (%s)" % code, code == 200)
    check("(c) api khong token: mes_login_required, khong khoi source (%s, %s)" % (body.get("error"), src),
          body.get("error") == "mes_login_required" and src is None)
    check("(c) api khong token: body khong co token dich vu / API key", SVC_TOK not in txt and API_KEY not in txt)


def case_truncated():
    Kho.truncate = True
    try:
        code, body, src, txt = ask(USER_TOK, "b54s-cat")
    finally:
        Kho.truncate = False
    cov = (src or {}).get("coverage") or {}
    check("(d) cat: coverage complete=false, 3/10 trang %r" % cov,
          cov.get("complete") is False and cov.get("pages_read") == 3 and cov.get("total_pages") == 10)
    # "path" duy nhat duoc phep: duong dan man hinh MES cua khoi link ("/pages/...")
    check("(d) cat: khong co URL noi bo / path API trong body",
          "172.16." not in txt and not re.search(r'"path":\s*"(?!/pages/)', txt))
    check("(d) cat: data_source khong ra body", "data_source" not in body)
    dw = body.get("data_warnings")
    check("(d) cat: data_warnings chi so trang %r" % dw,
          dw == [{"pages": 3, "total_pages": 10, "reason": "cap"}])
    check("(d) cat: khong co token", USER_TOK not in txt)


def case_error():
    KHO_ERR["msg"] = "GET %s?mesToken=%s that bai; Authorization: Bearer %s" % (INTERNAL_URL, USER_TOK, SVC_TOK)
    try:
        code, body, src, txt = ask(USER_TOK, "b54s-loi")
    finally:
        KHO_ERR["msg"] = None
    check("(e) loi: HTTP 500 (%s)" % code, code == 500)
    check("(e) loi: body co error (%s)" % body.get("error"), body.get("error") == "internal_error")
    check("(e) loi: body khong mang token nguoi hoi / dich vu", USER_TOK not in txt and SVC_TOK not in txt)
    # v3: detail la cau co dinh, khong ghep str(e) -> khong lo host / duong dan API noi bo.
    check("(e) loi: detail la cau chung, khong co host noi bo %r" % str(body.get("detail"))[:160],
          body.get("detail") == appmod._PUBLIC_ERROR_DETAIL["internal_error"] and "172.16." not in txt
          and "/api/rest/" not in txt and "request_id" in body)


def case_mutants():
    # Go che bi mat -> token nguoi hoi phai lot lai body (chung minh case_kho bat duoc that, khong xanh gia)
    appmod._scrub_response = lambda payload, *a, **k: payload
    try:
        code, body, src, txt = ask(USER_TOK, "b54s-dotbien")
    finally:
        appmod._scrub_response = REAL["scrub"]
    # BAI 54 v4 (doi ky vong, can S2 duyet): plan / response KHONG con ban chep token (plan["auth"] bo tan noi sinh)
    # -> bo che van khong co token nao de lot: dot bien nay tuong duong tren cay v4. Che van duoc phu o (e) (loi mang
    # token) va (z) (che theo gia tri).
    from app.adapters import auth_plan as _ap
    V4 = hasattr(_ap, "authorization")
    if V4:
        check("(g) v4: bo che -> body van khong co token (plan khong mang token nguoi hoi)", USER_TOK not in txt)
    else:
        check("(g) dot bien bo che: token lot lai body (test do duoc)", USER_TOK in txt)
    # Bo che o tang mes_token -> ca ban luu messages.execution_plan cung mang lai token (case_kho (f) do duoc)
    real = mt.scrub_secrets
    mt.scrub_secrets = lambda obj, secrets=None, _depth=0: obj
    try:
        ask(USER_TOK, "b54s-dotbien-db")
    finally:
        mt.scrub_secrets = real
    _luu = json.dumps([m.get("execution_plan") for m in SAVED_MSGS], ensure_ascii=False, default=str)
    if V4:
        check("(g) v4: bo che mes_token -> execution_plan luu DB van khong co token", USER_TOK not in _luu)
    else:
        check("(g) dot bien bo che: execution_plan luu DB mang lai token", USER_TOK in _luu)


# ---------------------------------------------------------------- (h) B54a2: /export chi cho chu phien
OWNER = "chu.phien@dongjin.vn"
EXPORT_ROWS = [{"Ma": "A", "Ten": "Vat tu A", "Ton": 10}]


class _Conv:
    def __init__(self, user_id):
        self.id = 1
        self.user_id = user_id


class _Res:
    def __init__(self, conv):
        self._c = conv

    def scalars(self):
        return self

    def first(self):
        return self._c


class _Db:
    def __init__(self, convs):
        self.convs = convs  # session_id -> user_id chu

    async def execute(self, stmt):
        sid = None
        try:
            sid = stmt.compile().params.get("session_id_1")
        except Exception:
            pass
        uid = self.convs.get(sid, "__khong_co__")
        return _Res(None if uid == "__khong_co__" else _Conv(uid))


DB_STATE = {"db": None}


class _DbCtx:
    async def __aenter__(self):
        return DB_STATE["db"]

    async def __aexit__(self, *a):
        return False


def _fake_db_session():
    return _DbCtx()


def export(sid, uid=None, key=API_KEY):
    params = {"session_id": sid}
    if uid is not None:
        params["user_id"] = uid
    r = client.get("/export/last-result.csv", params=params, headers={"Authorization": "Bearer " + key})
    return r.status_code, r.text


def case_export():
    from app.cache import redis_cache
    from app.models import database
    real_db, real_last = database.get_db_session, redis_cache.cache.get_last_result

    async def fake_last(session_id):
        return EXPORT_ROWS

    database.get_db_session = _fake_db_session
    redis_cache.cache.get_last_result = fake_last
    DB_STATE["db"] = _Db({"s-chu": OWNER, "s-vo-chu": None})
    try:
        code, txt = export("s-chu", OWNER)
        check("(h) export dung chu: 200 + co du lieu (%s)" % code, code == 200 and "Vat tu A" in txt)
        code, txt = export("s-chu", "ke.khac@dongjin.vn")
        check("(h) export khac chu: 404, khong lo du lieu (%s)" % code, code == 404 and "Vat tu A" not in txt)
        code, txt = export("s-chu")
        check("(h) export thieu user_id: bi chan (%s)" % code, code in (403, 404, 422) and "Vat tu A" not in txt)
        code, txt = export("s-chu", "")
        check("(h) export user_id rong: bi chan (%s)" % code, code in (403, 404, 422) and "Vat tu A" not in txt)
        code, txt = export("s-vo-chu", "")
        check("(h) phien chua gan chu + user_id rong: bi chan (%s)" % code, code in (403, 404, 422))
        code, txt = export("s-khong-co", OWNER)
        check("(h) phien khong ton tai: 404 (%s)" % code, code == 404)
        code, txt = export("s-chu", OWNER, key="sai-khoa")
        check("(h) sai API key: bi chan (%s)" % code, code in (401, 403) and "Vat tu A" not in txt)
        DB_STATE["db"] = None
        code, txt = export("s-chu", OWNER)
        check("(h) DB tat: 503, khong tra du lieu (%s)" % code, code == 503 and "Vat tu A" not in txt)
        DB_STATE["db"] = _Db({"s-chu": OWNER})
        # Dot bien: bo kiem chu -> nguoi khac tai duoc (test tren phai do)
        real_owned = history.owned_conversation

        async def no_check(db, session_id, user_id):
            return None

        history.owned_conversation = no_check
        try:
            code, txt = export("s-chu", "ke.khac@dongjin.vn")
        finally:
            history.owned_conversation = real_owned
        check("(h) dot bien bo kiem chu: nguoi khac tai duoc (test do duoc)", code == 200 and "Vat tu A" in txt)
    finally:
        database.get_db_session = real_db
        redis_cache.cache.get_last_result = real_last
        DB_STATE["db"] = None


def case_links():
    # Link "Xem du lieu" / khoi file kem user_id (ma hoa URL) de /export doi chieu chu phien.
    from urllib.parse import parse_qs, urlparse
    code, body, src, txt = ask(USER_TOK, "b54s-link")
    files = [b for b in (body.get("blocks") or []) if b.get("type") == "file"]
    url = files[0].get("url") if files else ""
    q = parse_qs(urlparse(url or "").query)
    check("(i) khoi file: url kem session_id + user_id %r" % url,
          url.startswith("/export/last-result.csv?") and q.get("session_id") == ["b54s-link"]
          and q.get("user_id") == ["nguoi@dongjin.vn"])
    check("(i) source.data_url = url export %r" % (src or {}).get("data_url"), (src or {}).get("data_url") == url)
    from app.response_blocks import export_url_for
    check("(i) thieu user_id -> khong co link", export_url_for("s1", None) is None and export_url_for("s1", " ") is None)
    check("(i) user_id dac biet duoc ma hoa", export_url_for("s 1&x", "a+b@c.d")
          == "/export/last-result.csv?session_id=s+1%26x&user_id=a%2Bb%40c.d")


# ---------------------------------------------------------------- (j) log /analyze + 502 /v1/chat/completions
class _Cap(logging.Handler):
    def __init__(self):
        super().__init__(logging.DEBUG)
        self.lines = []

    def emit(self, record):
        self.lines.append(record.getMessage())


def _analyze_error_log():
    cap = _Cap()
    appmod.logger.addHandler(cap)
    KHO_ERR["msg"] = "GET %s?mesToken=%s that bai; Authorization: Bearer %s" % (INTERNAL_URL, USER_TOK, SVC_TOK)
    try:
        code, body, src, txt = ask(USER_TOK, "b54s-log")
    finally:
        KHO_ERR["msg"] = None
        appmod.logger.removeHandler(cap)
    return code, "\n".join(cap.lines)


def case_log_502():
    code, log = _analyze_error_log()
    check("(j) log loi /analyze co ghi (HTTP %s, %d ky tu)" % (code, len(log)), code == 500 and "ERROR in /analyze" in log)
    check("(j) log loi /analyze khong co token nguoi hoi / dich vu", USER_TOK not in log and SVC_TOK not in log)
    check("(j) log: URL 172.16 khong con kem token", INTERNAL_URL + "?mesToken=" + USER_TOK not in log
          and "mesToken=***" in log)
    check("(j) log van giu traceback da che", "Traceback" in log and "RuntimeError" in log)
    # Dot bien: ghi tho nhu cu -> token lot vao log
    real = appmod._log_scrubbed_exception
    appmod._log_scrubbed_exception = lambda label, e, *a, **k: appmod.logger.error("%s: %s", label, e)
    try:
        _, log2 = _analyze_error_log()
    finally:
        appmod._log_scrubbed_exception = real
    check("(j) dot bien log tho: token lot (test do duoc)", USER_TOK in log2)

    from app.ai import llm_router
    real_route = llm_router.route_llm
    gsk = "gsk_" + "Zz9Yy8Xx7Ww6Vv5Uu4Tt3S"

    def boom(*a, **k):
        raise RuntimeError("POST %s?token=%s that bai, key %s, Bearer %s" % (INTERNAL_URL, SVC_TOK, gsk, API_KEY))

    llm_router.route_llm = boom
    cap = _Cap()
    appmod.logger.addHandler(cap)
    try:
        r = client.post("/v1/chat/completions", json={"model": "x", "messages": [{"role": "user", "content": "hi"}]},
                        headers={"Authorization": "Bearer " + API_KEY})
    finally:
        llm_router.route_llm = real_route
        appmod.logger.removeHandler(cap)
    det = str((r.json() if r.headers.get("content-type", "").startswith("application/json") else {}).get("detail"))
    check("(j) 502 (%s) detail chung kem request_id %r" % (r.status_code, det[:120]),
          r.status_code == 502 and det.startswith("Hybrid LLM error") and "request_id=" in det)
    check("(j) 502 detail khong co token / khoa Groq / API key / host noi bo",
          SVC_TOK not in r.text and gsk not in r.text and API_KEY not in r.text and "172.16." not in r.text)
    log = "\n".join(cap.lines)
    check("(j) 502: chi tiet nam o log (da che) %r" % log[-160:],
          "ERROR in /v1/chat/completions" in log and "172.16.20.7" in log and SVC_TOK not in log
          and gsk not in log and API_KEY not in log)


# ---------------------------------------------------------------- (q) userId / user_id cung nguon
def case_user_key():
    """Client gui ca userId va user_id khac nhau: chu phien (tao o _analyze_impl), link CSV va record_exchange
    phai cung mot gia tri, khong thi link luon 404."""
    from urllib.parse import parse_qs, urlparse
    convs = []
    real_goc = Ctx.get_or_create_conversation

    async def goc(self, **kw):
        convs.append(kw.get("user_id"))
        return None

    Ctx.get_or_create_conversation = goc

    def hoi(sid, ctx_extra):
        ss._token_cache.clear()
        mes_gateway._mem_cache.clear()
        RECORDS.clear()
        convs.clear()
        ctx = {"factoryCode": "TMS", "locale": "vi", "session_id": sid, "mesToken": USER_TOK}
        ctx.update(ctx_extra)
        r = goi_analyze(client, "/analyze", json={"input": "tồn kho tháng 8/2026", "context": ctx},
                        headers={"Authorization": "Bearer " + API_KEY})
        body = r.json()
        files = [b for b in (body.get("blocks") or []) if b.get("type") == "file"]
        link = parse_qs(urlparse(files[0]["url"]).query).get("user_id", [None])[0] if files else None
        rec = RECORDS[0].get("user_id") if RECORDS else None
        return r.status_code, (convs[0] if convs else None), link, rec

    try:
        for tag, extra, want in (
            ("hai khoa khac nhau", {"userId": "camel@dj.vn", "user_id": "snake@dj.vn"}, "camel@dj.vn"),
            ("chi user_id", {"user_id": "snake@dj.vn"}, "snake@dj.vn"),
            ("userId khoang trang", {"userId": "   ", "user_id": "snake@dj.vn"}, "snake@dj.vn"),
        ):
            code, conv, link, rec = hoi("b54s-uk-" + tag.replace(" ", "-"), extra)
            check("(q) %s: chu phien = link = record = %r (%s: %r %r %r)" % (tag, want, code, conv, link, rec),
                  code == 200 and conv == link == rec == want)
        code, conv, link, rec = hoi("b54s-uk-rong", {"userId": "  ", "user_id": ""})
        check("(q) ca hai rong: khong chu, khong link (%r %r %r)" % (conv, link, rec),
              conv is None and link is None and rec is None)
    finally:
        Ctx.get_or_create_conversation = real_goc


# ---------------------------------------------------------------- (r) _request_secrets du cac khoa he thong
def case_more_secrets():
    adm, k2, dpw = "adm-B54s-quan-tri-1234", "khoa-thu-hai-b54s-99", "PwDsn!b54s%4077"
    dpw_raw = "PwDsn!b54s@77"  # mat khau that; trong DSN phai ma hoa @ -> %40
    extra = {"ADMIN_API_KEY": adm, "API_KEYS": API_KEY + "," + k2,
             "DW_READ_DSN": "postgresql://sun_reader:%s@sun_dw:5432/sun_core" % dpw}
    old = {k: os.environ.get(k) for k in extra}
    os.environ.update(extra)
    try:
        sec = appmod._request_secrets(None, None, None)
        for name, v in (("DW_READER_PASSWORD", ENV["DW_READER_PASSWORD"]), ("ADMIN_API_KEY", adm),
                        ("API_KEYS[0]", API_KEY), ("API_KEYS[1]", k2), ("mat khau trong DW_READ_DSN", dpw),
                        ("mat khau DSN da giai ma", dpw_raw)):
            check("(r) _request_secrets co %s" % name, v in sec)
        # Dau-cuoi: loi mang cac khoa nay -> body va log deu khong co
        cap = _Cap()
        appmod.logger.addHandler(cap)
        KHO_ERR["msg"] = "loi %s | %s | %s | postgresql://sun_reader:%s@sun_dw | pw=%s | raw=%s" % (
            adm, k2, API_KEY, dpw, ENV["DW_READER_PASSWORD"], dpw_raw)
        try:
            code, body, src, txt = ask(USER_TOK, "b54s-khoa-he-thong")
        finally:
            KHO_ERR["msg"] = None
            appmod.logger.removeHandler(cap)
        log = "\n".join(cap.lines)
        for name, v in (("ADMIN_API_KEY", adm), ("API_KEYS[1]", k2), ("API_KEYS[0]", API_KEY),
                        ("mat khau DSN", dpw), ("mat khau DSN giai ma", dpw_raw), ("DW_READER_PASSWORD", ENV["DW_READER_PASSWORD"])):
            check("(r) %s khong o body (%s) / log" % (name, code), v not in txt and v not in log)
        check("(r) log van co dong loi da che", "ERROR in /analyze" in log and "***" in log)
    finally:
        for k, v in old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


# ---------------------------------------------------------------- (w) userId chi gom ky tu vo hinh
def case_invisible_user():
    """ZWSP/BOM/word joiner khong bi str.strip() bo -> truoc day thanh mot chu phien rieng chiem cho user_id that."""
    for v, want in (("​", True), ("​﻿ ⁠", True), (" 　", True), ("", True),
                    ("a​", False), ("nguoi@dj.vn", False)):
        check("(w) _blank_text(%r) == %s" % (v, want), appmod._blank_text(v) is want)
    for tag, extra, want in (
        ("userId ZWSP", {"userId": "​", "user_id": "snake@dj.vn"}, "snake@dj.vn"),
        ("userId BOM+NBSP", {"userId": "﻿ ", "user_id": "snake@dj.vn"}, "snake@dj.vn"),
        ("ca hai vo hinh", {"userId": "​", "user_id": "⁠ "}, None),
        ("userId co chu", {"userId": "x​", "user_id": "snake@dj.vn"}, "x​"),
    ):
        got = appmod._ctx_user_id(extra)
        check("(w) %s -> %r (%r)" % (tag, want, got), got == want)


# ---------------------------------------------------------------- (x) log canh bao khong in loi tho
def case_warn_logs():
    adm = "adm-B54s-x-quan-tri-5678"
    db_pw, rd_pw = "PwChinh%40b54sX", "RedisPwB54sX99"
    old = os.environ.get("ADMIN_API_KEY")
    os.environ["ADMIN_API_KEY"] = adm
    leak = (adm, db_pw, rd_pw, USER_TOK, API_KEY)
    old_lv = appmod.logger.level
    appmod.logger.setLevel(logging.INFO)  # install() ha root xuong ERROR -> canh bao bi nuot, khong do duoc
    try:
        # Don vi: DSN DB chinh / Redis (khong nam trong danh sach gia tri) van bi che theo mau
        e = RuntimeError("asyncpg postgresql+asyncpg://sun:%s@172.16.9.9:5432/sun; redis://:%s@sun_redis:6379/0; "
                         "admin %s; Bearer %s" % (db_pw, rd_pw, adm, API_KEY))
        s = appmod._safe_err(e)
        check("(x) _safe_err che DSN/Redis/ADMIN/Bearer %r" % s[:160], not any(v in s for v in leak)
              and "RuntimeError" in s and "172.16.9.9" in s)

        class Hong(Exception):
            def __str__(self):
                raise ValueError("str hong")

        check("(x) _safe_err: __str__ nem loi -> chi ten loai", appmod._safe_err(Hong()) == "Hong")

        # Dau-cuoi: build_blocks hong -> 'Khong dung duoc blocks' da che
        from app import response_blocks as rb
        real_bb = rb.build_blocks

        def bb_boom(*a, **k):
            raise RuntimeError("blocks hong: postgresql://u:%s@h/db admin %s tok %s" % (db_pw, adm, USER_TOK))

        cap = _Cap()
        appmod.logger.addHandler(cap)
        rb.build_blocks = bb_boom
        try:
            code, body, src, txt = ask(USER_TOK, "b54s-x-blocks")
        finally:
            rb.build_blocks = real_bb
            appmod.logger.removeHandler(cap)
        log = "\n".join(cap.lines)
        check("(x) build_blocks hong: 200, log co dong canh bao (%s)" % code,
              code == 200 and "Khong dung duoc blocks" in log)
        check("(x) build_blocks hong: log khong lo %r" % [v for v in leak if v in log], not any(v in log for v in leak))

        # Dau-cuoi: save_message hong o nhanh smalltalk -> 'Persist chat exchange failed' da che
        real_save = Ctx.save_message

        async def save_boom(self, **kw):
            raise RuntimeError("asyncpg: ket noi postgresql://sun:%s@172.16.9.9/sun that bai, admin %s" % (db_pw, adm))

        Ctx.save_message = save_boom
        cap = _Cap()
        appmod.logger.addHandler(cap)
        try:
            ss._token_cache.clear()
            r = goi_analyze(client, "/analyze", json={"input": "xin chào", "context": {
                "factoryCode": "TMS", "locale": "vi", "session_id": "b54s-x-luu", "userId": "nguoi@dongjin.vn",
                "mesToken": USER_TOK}}, headers={"Authorization": "Bearer " + API_KEY})
        finally:
            Ctx.save_message = real_save
            appmod.logger.removeHandler(cap)
        log = "\n".join(cap.lines)
        check("(x) save_message hong: log khong lo %r (%s)" % ([v for v in leak if v in log], r.status_code),
              not any(v in log for v in leak + (db_pw.replace("%40", "@"),)))
        check("(x) save_message hong: body khong lo", not any(v in r.text for v in leak))

        # Dot bien: _safe_err tra ban tho -> test phai do
        real_se = appmod._safe_err
        appmod._safe_err = lambda e, *a, **k: str(e)
        cap = _Cap()
        appmod.logger.addHandler(cap)
        rb.build_blocks = bb_boom
        try:
            ask(USER_TOK, "b54s-x-dotbien")
        finally:
            rb.build_blocks = real_bb
            appmod._safe_err = real_se
            appmod.logger.removeHandler(cap)
        check("(x) dot bien _safe_err tho: bi mat lot log (test do duoc)", adm in "\n".join(cap.lines))
    finally:
        appmod.logger.setLevel(old_lv)
        if old is None:
            os.environ.pop("ADMIN_API_KEY", None)
        else:
            os.environ["ADMIN_API_KEY"] = old


# ---------------------------------------------------------------- (y) request_id body co trong dong log loi
def case_rid_in_log():
    cap = _Cap()
    appmod.logger.addHandler(cap)
    KHO_ERR["msg"] = "GET %s?token=%s that bai" % (INTERNAL_URL, USER_TOK)
    try:
        code, body, src, txt = ask(USER_TOK, "b54s-y-rid", {"x-request-id": "mes-rid\r\nGIA DONG LOG"})
    finally:
        KHO_ERR["msg"] = None
        appmod.logger.removeHandler(cap)
    head = [ln for ln in "\n".join(cap.lines).split("\n") if "ERROR in /analyze" in ln]
    rid = body.get("request_id")
    check("(y) 500 body chi co mot request_id (%s %r)" % (code, rid), code == 500 and isinstance(rid, str) and rid)
    check("(y) request_id body nam tren dong 'ERROR in /analyze' %r" % head[:1],
          bool(head) and ("request_id=%s " % rid) in head[0])
    check("(y) dong log khong bi tach dong boi x-request-id gia", not any(ln.startswith("GIA DONG LOG") for ln in
                                                                          "\n".join(cap.lines).split("\n")))
    check("(y) _safe_rid bo xuong dong/khoang trang, cat 64", appmod._safe_rid("a\r\nb c\x00") == "abc"
          and len(appmod._safe_rid("x" * 200)) == 64 and appmod._safe_rid(None) == "-")


# ---------------------------------------------------------------- (z) B54s2: che mat khau DSN theo GIA TRI
_DSN_ENVS = ("DATABASE_URL", "REDIS_URL", "DW_READ_DSN")


def _with_dsn_env(vals, fn):
    """Chay fn voi DATABASE_URL/REDIS_URL/DW_READ_DSN gia (None = bo bien), tra lai env cu sau do."""
    old = {k: os.environ.get(k) for k in _DSN_ENVS}
    try:
        for k in _DSN_ENVS:
            v = vals.get(k)
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        return fn()
    finally:
        for k, v in old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


# (nhom, env DSN, mat khau day du [co the hien tran trong log], manh mat khau khong duoc con khi log in DSN)
_GROUPS = [
    ("user thuong", {"DATABASE_URL": "postgresql://sun_user:PwThuongB2x@h:5432/d"}, ["PwThuongB2x"], []),
    ("user email", {"DATABASE_URL": "postgresql://me@corp:PwEmailB2q@h.azure.com/d"}, ["PwEmailB2q"], []),
    ("mat khau co '@' va '#'", {"DATABASE_URL": "postgresql://u:PwHd@TailB2x7#Fr@h/d"},
     ["PwHd@TailB2x7#Fr"], ["TailB2x7", "PwHd", "Fr@"]),
    ("mat khau co ':'", {"DATABASE_URL": "postgresql://u:PwCo:LonB2:z@h/d"}, ["PwCo:LonB2:z"], ["LonB2"]),
    ("%40 ma hoa", {"DATABASE_URL": "postgresql://u:PwEnc%40B2%3Ax@h/d"}, ["PwEnc%40B2%3Ax", "PwEnc@B2:x"], []),
    ("unicode", {"DATABASE_URL": "postgresql://u:M\u1eadtKh\u1ea9uB2\u00fc@h/d"}, ["M\u1eadtKh\u1ea9uB2\u00fc"], []),
    ("unicode %xx", {"DATABASE_URL": "postgresql://u:Pw%C3%BCB2enc@h/d"}, ["Pw%C3%BCB2enc", "Pw\u00fcB2enc"], []),
    ("redis://:pw@host", {"REDIS_URL": "redis://:RedisB2Pw77@sun_redis:6379/0"}, ["RedisB2Pw77"], []),
    ("postgresql+asyncpg (kho)", {"DW_READ_DSN": "postgresql+asyncpg://r:AsyncB2Pw5@sun_dw/d"}, ["AsyncB2Pw5"], []),
    ("mat khau ngan 4 ky tu", {"DATABASE_URL": "postgresql://u:Qz7k@h/d"}, ["Qz7k"], []),
]


def case_dsn_values():
    S = appmod._scrub_log_text
    for name, env, secrets, frags in _GROUPS:
        def run(env=env, secrets=secrets):
            dsn = list(env.values())[0]
            # 1) str(e) cua thu vien in nguyen DSN; 2) mat khau tran (khong trong URL) trong thong diep loi
            e = RuntimeError("Could not parse SQLAlchemy URL from string '%s'" % dsn)
            bare = "auth that bai, pw=" + " / ".join(secrets) + " ."
            return appmod._safe_err(e), S(bare), S(dsn.encode("utf-8")), appmod._dsn_passwords()
        out1, out2, out3, pws = _with_dsn_env(env, run)
        leaked = [v for v in secrets if v in out1 or v in out2 or v in out3] + [v for v in frags if v in out1]
        check("(z) %s: khong lo %r (%r | %r)" % (name, leaked, out1[:120], out2[:80]), not leaked)
        check("(z) %s: _dsn_passwords lay duoc mat khau" % name, bool(pws))
        check("(z) %s: bytes -> chuoi" % name, isinstance(out3, str))
    # DSN khong user / khong mat khau, env rong / khong dat: khong co gi de che, khong nem loi
    for name, env in (("DSN khong user", {"DATABASE_URL": "postgresql://h:5432/d"}),
                      ("user khong mat khau", {"DATABASE_URL": "postgresql://u@h/d"}),
                      ("env rong", {"DATABASE_URL": "", "REDIS_URL": "  ", "DW_READ_DSN": ""}),
                      ("env khong dat", {}),
                      ("DSN hong", {"DATABASE_URL": "postgresql://u:pw@h:khongso/d", "REDIS_URL": "redis://["})):
        pws = _with_dsn_env(env, appmod._dsn_passwords)
        txt = "ket noi postgresql://h:5432/d that bai cho u@h"
        out = _with_dsn_env(env, lambda: S(txt))
        check("(z) %s: _dsn_passwords khong nem, khong che bua (%r, %r)" % (name, pws, out),
              isinstance(pws, list) and out == txt and (name != "DSN hong" or pws == []))
    # Mat khau <= 3 ky tu: khong che theo gia tri (tranh che bua chu thuong trong log)
    out = _with_dsn_env({"DATABASE_URL": "postgresql://u:abc@h/d"}, lambda: (appmod._dsn_passwords(),
                                                                             S("abc xyz")))
    check("(z) mat khau 3 ky tu: bo qua (%r)" % (out,), out == ([], "abc xyz"))
    # Gia tri DSN cung vao _request_secrets (body tra ve), qua nguong 8 cua secret_values
    rs = _with_dsn_env({"DATABASE_URL": "postgresql://u:PwThuongB2x@h/d"},
                       lambda: appmod._request_secrets(None, None, None))
    check("(z) _request_secrets co mat khau DATABASE_URL", "PwThuongB2x" in rs)
    # None
    check("(z) None -> chuoi", isinstance(S(None), str))


def case_dsn_pattern():
    """Du phong theo MAU (DSN khong nam trong env): che toi '@' cuoi, khong che nham, khong quet bac 2."""
    import time
    S = appmod._scrub_log_text

    def run():
        probes = [
            ("user email", "x postgresql://me@corp:PwMauEmB2@h.azure.com/d y", ["PwMauEmB2"]),
            ("'@' tran", "'postgresql://u:PwMa@TailMauB2@h/d'", ["PwMa", "TailMauB2"]),
            ("':' trong mat khau", "postgresql://u:a:TailColB2@h/d", ["TailColB2"]),
            ("redis khong user", "redis://:RedisMauB2@r:6379/0", ["RedisMauB2"]),
            ("asyncpg", "postgresql+asyncpg://u:AsMauB2@h/d", ["AsMauB2"]),
            ("'#' trong mat khau", "postgresql://u:Pw#HashMauB2@h/d", ["HashMauB2"]),
        ]
        for name, txt, secrets in probes:
            out = S(txt)
            check("(z) mau %s: %r" % (name, out), not any(v in out for v in secrets) and "***@" in out)
        for txt in ("postgresql://h:5432/d", "postgresql://u@h/d", "http://172.16.1.1:8080/api/x?a=b",
                    "mail me@corp.vn luc 10:30", "http://h:80/a@b"):
            check("(z) mau khong che nham %r -> %r" % (txt, S(txt)), S(txt) == txt)
        for name, big in (("'a://b:c' x10000", "a://b:c" * 10000),
                          ("'x://u:' + 70K '@'", "x://u:" + "@" * 70000),
                          ("70K 'a' + DSN", "a" * 70000 + " postgresql://u:DuoiMauB2@h/d"),
                          ("'p://u:p@' x7000", "p://u:p@" * 9000)):
            t = time.process_time()
            out = S(big)
            dt = time.process_time() - t
            check("(z) 70 KB %s < 0.5s (%.3fs)" % (name, dt), dt < 0.5 and "DuoiMauB2" not in out)
    _with_dsn_env({}, run)


def case_err_kind_sites():
    """Loi ket noi/cau hinh DB + Redis: log chi ten loai loi, khong str(e)."""
    import asyncio
    import types
    from contextlib import asynccontextmanager
    from app.cache import redis_cache as rc
    from app.models import database as dbm
    from app.planner import context_manager as cmm
    pw = "PwKetNoiB2Zz"
    dsn = "postgresql://sun:%s@172.16.9.9/sun" % pw
    msg = "Could not parse SQLAlchemy URL from string '%s'" % dsn

    class ConnErr(Exception):
        pass

    def boom(*a, **k):
        raise ConnErr(msg)

    @asynccontextmanager
    async def bad_session():
        raise ConnErr(msg)
        yield None  # noqa

    caps = {}
    lgs = (rc.logger, dbm.logger, cmm.logger, history.logger, appmod.logger)
    olds = [(lg, lg.level) for lg in lgs]
    for lg in lgs:
        lg.setLevel(logging.INFO)
        caps[lg.name] = _Cap()
        lg.addHandler(caps[lg.name])
    saved = (rc.redis, dbm.DATABASE_ENABLED, dbm.async_engine, cmm.get_db_session, dbm.get_db_session)
    try:
        async def from_url(*a, **k):
            raise ConnErr(msg)
        rc.redis = types.SimpleNamespace(from_url=from_url, Redis=object)
        c = rc.RedisCache()
        c.enabled = True
        asyncio.run(c.connect())
        dbm.DATABASE_ENABLED = True
        dbm.async_engine = types.SimpleNamespace(begin=boom)
        asyncio.run(dbm.init_db())
        cmm.get_db_session = bad_session
        cm = cmm.ContextManager() if hasattr(cmm, "ContextManager") else None
        if cm is not None:
            asyncio.run(cm.save_message(session_id="b54s2", role="user", content="x"))
            asyncio.run(cm.get_or_create_conversation(session_id="b54s2", user_id="u", factory_code="TMS",
                                                      locale="vi"))
        dbm.get_db_session = bad_session
        asyncio.run(REAL["record"](session_id="b54s2", user_id="u", factory_code="TMS", locale="vi",
                                            question="q", payload={"answer": "a"}, started_at=datetime.now(),
                                            request_id="r"))
        # lifespan: init_db / init_cache hong -> dong canh bao chi ten loai
        real_init = dbm.init_db

        async def init_boom():
            raise ConnErr(msg)
        dbm.init_db = init_boom
        try:
            async def life():
                async with appmod.lifespan(appmod.app):
                    pass
            asyncio.run(life())
        finally:
            dbm.init_db = real_init
    except TypeError as ex:  # chu ky ham khac mong doi -> bao do, khong nuot
        check("(z) goi ham DB/Redis that bai: %s" % ex, False)
    finally:
        rc.redis, dbm.DATABASE_ENABLED, dbm.async_engine, cmm.get_db_session, dbm.get_db_session = saved
        for lg, lv in olds:
            lg.setLevel(lv)
            lg.removeHandler(caps[lg.name])
    log = "\n".join(ln for cap in caps.values() for ln in cap.lines)
    for label in ("Redis connection failed", "Database initialization failed", "Error saving message",
                  "Error creating conversation", "Khong luu duoc lich su chat"):
        lines = [ln for ln in log.split("\n") if label in ln]
        check("(z) '%s': co dong log, chi ten loai %r" % (label, lines[:2]),
              bool(lines) and all("ConnErr" in ln and "postgresql" not in ln for ln in lines))
    check("(z) log DB/Redis khong lo mat khau / DSN", pw not in log and "172.16.9.9" not in log)


def case_b54s2_mutants():
    """Dot bien: bo che theo gia tri / mau cu cat o '@' dau / _err_kind tra str(e) -> test phai do."""
    import types
    real_pw, real_re, real_kind = appmod._dsn_passwords, appmod._DSN_PW_RE, appmod._err_kind
    env = {"DATABASE_URL": "postgresql://u:PwHd@TailB2x7#Fr@h/d"}
    try:
        appmod._dsn_passwords = lambda: []
        out = _with_dsn_env(env, lambda: appmod._safe_err(RuntimeError("pw tran PwHd@TailB2x7#Fr")))
        check("(z) dot bien bo che theo gia tri -> mat khau tran lo (%r)" % out, "TailB2x7" in out)
        appmod._dsn_passwords = real_pw
        appmod._DSN_PW_RE = re.compile(r"(\b[A-Za-z][A-Za-z0-9+.\-]*://[^:/@\s]*:)([^@\s]+)(@)")
        out = _with_dsn_env({}, lambda: appmod._scrub_log_text("postgresql://me@corp:PwMauEmB2@h/d "
                                                               "postgresql://u:PwMa@TailMauB2@h/d"))
        check("(z) dot bien mau cu ('@' dau) -> lo (%r)" % out, "PwMauEmB2" in out or "TailMauB2" in out)
        appmod._DSN_PW_RE = real_re
        appmod._err_kind = lambda e: "%s: %s" % (type(e).__name__, e)
        cap = _Cap()
        appmod.logger.addHandler(cap)
        old_lv = appmod.logger.level
        appmod.logger.setLevel(logging.INFO)
        try:
            import asyncio
            from app.models import database as dbm
            real_init = dbm.init_db

            async def init_boom():
                raise RuntimeError("Could not parse SQLAlchemy URL from string 'postgresql://u:PwKindB2x@h/d'")
            dbm.init_db = init_boom
            try:
                async def life():
                    async with appmod.lifespan(appmod.app):
                        pass
                asyncio.run(life())
            finally:
                dbm.init_db = real_init
        finally:
            appmod.logger.removeHandler(cap)
            appmod.logger.setLevel(old_lv)
        check("(z) dot bien _err_kind tra str(e) -> lifespan lo DSN", any("PwKindB2x" in ln for ln in cap.lines))
    finally:
        appmod._dsn_passwords, appmod._DSN_PW_RE, appmod._err_kind = real_pw, real_re, real_kind
    del types


try:
    install()
    case_unit()
    case_kho()
    case_api()
    case_truncated()
    case_error()
    case_mutants()
    case_export()
    case_links()
    case_log_502()
    case_user_key()
    case_more_secrets()
    case_invisible_user()
    case_warn_logs()
    case_rid_in_log()
    case_dsn_values()
    case_dsn_pattern()
    case_err_kind_sites()
    case_b54s2_mutants()
finally:
    restore()

print("%d/%d ca dung" % (total - fails, total))
print("%s — %d loi" % ("DAT" if not fails else "HONG", fails))
sys.exit(1 if fails else 0)
