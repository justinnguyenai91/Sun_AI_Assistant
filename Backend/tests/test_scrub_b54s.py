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
        return request

    async def extract_and_save_context(self, *a, **kw):
        return None


INTENT_ERR = {"msg": None}


async def fake_intent(query):
    if INTENT_ERR["msg"]:
        raise RuntimeError(INTENT_ERR["msg"])
    return {"intent": "statistic", "source": "b54s"}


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
    "parse": appmod.intent_parser.parse, "analysis": synthesis.generate_analysis,
    "ctx": appmod.context_manager, "record": history.record_exchange,
    "scrub": appmod._scrub_response,
}


def install():
    mes_gateway.httpx.AsyncClient = _FakeAsyncClient
    dw_reader.closed_period = Kho.closed_period
    dw_reader.stock_month = Kho.stock_month
    groq_keys.has_keys = lambda: True
    groq_keys.chat_async = Groq.chat_async
    appmod.intent_parser.parse = fake_intent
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
    appmod.intent_parser.parse = REAL["parse"]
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
    r = client.post("/analyze", json={"input": "tồn kho tháng 8/2026", "context": ctx}, headers=headers)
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
    code, body, src, txt = ask(None, "b54s-api")
    check("(c) api: HTTP 200 (%s)" % code, code == 200)
    check("(c) api: block source origin=mes_api (%s)" % (src or {}).get("origin"),
          src is not None and src.get("origin") == "mes_api")
    check("(c) api: body khong co token dich vu / API key", SVC_TOK not in txt and API_KEY not in txt)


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
    INTENT_ERR["msg"] = "GET %s?mesToken=%s that bai; Authorization: Bearer %s" % (INTERNAL_URL, USER_TOK, SVC_TOK)
    try:
        code, body, src, txt = ask(USER_TOK, "b54s-loi")
    finally:
        INTENT_ERR["msg"] = None
    check("(e) loi: HTTP 500 (%s)" % code, code == 500)
    check("(e) loi: body co error (%s)" % body.get("error"), body.get("error") == "internal_error")
    check("(e) loi: chi tiet khong mang token nguoi hoi / dich vu %r" % str(body.get("detail"))[:160],
          USER_TOK not in txt and SVC_TOK not in txt and "***" in str(body.get("detail")))


def case_mutants():
    # Go che bi mat -> token nguoi hoi phai lot lai body (chung minh case_kho bat duoc that, khong xanh gia)
    appmod._scrub_response = lambda payload, *a, **k: payload
    try:
        code, body, src, txt = ask(USER_TOK, "b54s-dotbien")
    finally:
        appmod._scrub_response = REAL["scrub"]
    check("(g) dot bien bo che: token lot lai body (test do duoc)", USER_TOK in txt)
    # Bo che o tang mes_token -> ca ban luu messages.execution_plan cung mang lai token (case_kho (f) do duoc)
    real = mt.scrub_secrets
    mt.scrub_secrets = lambda obj, secrets=None, _depth=0: obj
    try:
        ask(USER_TOK, "b54s-dotbien-db")
    finally:
        mt.scrub_secrets = real
    check("(g) dot bien bo che: execution_plan luu DB mang lai token",
          USER_TOK in json.dumps([m.get("execution_plan") for m in SAVED_MSGS], ensure_ascii=False, default=str))


try:
    install()
    case_unit()
    case_kho()
    case_api()
    case_truncated()
    case_error()
    case_mutants()
finally:
    restore()

print("%d/%d ca dung" % (total - fails, total))
print("%s — %d loi" % ("DAT" if not fails else "HONG", fails))
sys.exit(1 if fails else 0)
