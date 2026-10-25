# -*- coding: utf-8 -*-
"""B54a1 — tester doc lap, vong 1: block source chuan chay THAT qua POST /analyze (TestClient), khong don thuan
goi build_blocks() nhu tests/test_source_block_b54a1.py. Muc tieu: bat loi noi day (app.py ghi
response_content["data_source"] SAU khi adapter chay, middleware build_blocks doc dung tu do) ma test don vi
goi build_blocks() truc tiep khong the thay.

Vay khung voi tests/test_dw_reader_b10f.py (template ton_kho): mesToken hop le + factory TMS -> duong kho (dw);
khong token -> duong API (service token). Groq / mes_gateway / dw_reader deu la gia; 0 luot thuc.

Ca them (tester doc lap, khong co trong ke hoach B54a1):
  (1) kho thuan qua /analyze: block source co origin=kho, snapshot_date="30/09", fetched_at=None.
  (2) API thuan qua /analyze: block source co origin=mes_api, snapshot_date=None, fetched_at la chuoi ISO gio VN.
  (3) token / mesToken khong lot vao block source (ca scope, ca toan bo JSON tra ve).
  (4) 2 request song song (threading, hit /analyze THAT) — 1 kho + 1 API xen nhau nhieu lan — contextvar KHONG
      duoc tron: moi response van dung origin cua chinh no (bat ro ri contextvar giua request thuc, khac voi
      test_source_block_b54a1.py chi test asyncio.gather trong MOT request).
  (5) dot bien: neu app.py doc source tu contextvar (truoc khi middleware build_blocks chay, hoac contextvar
      da bi middleware doc truc tiep thay vi tu response_content) thi ca (1)/(2) phai hong — kiem bang cach
      xoa data_source khoi response_content truoc build_blocks (gia lap quay lai ban cu).

Chay: python tests/test_source_block_b54a1_integration.py   (tu thu muc Backend). Khong goi Groq / MES / sun_dw.
"""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import io
import json
import logging
import os
import sys
import threading
from datetime import datetime

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

PROD_TMS = "http://172.17.0.1:19083"
TEST_FAC = "http://113.test:9082"
BASES = {"TMS": PROD_TMS, "FAC01_PROD": PROD_TMS, "FAC01": TEST_FAC, "FAC01_TEST": TEST_FAC,
         "FAC01_CLOUD": TEST_FAC}
USER_TOK = "tokB54a1-Nguoi-Hoi-xyz"
SVC_TOK = "tokB54a1-DichVu-0000"
API_KEY = "khoa-thu-b54a1"

ENV = {
    "BACKEND": "groq", "API_KEYS": API_KEY, "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true",
    "DW_READ_ENABLED": "true", "DW_READ_DSN": "postgresql://sun_reader@sun_dw:5432/sun_core",
    "DW_READER_PASSWORD": "Pw!b54a1#x", "MES_FACTORY_BASE_URLS": json.dumps(BASES),
    "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
    "EXTERNAL_API_TOKEN": SVC_TOK,
    "DATABASE_ENABLED": "false", "DATABASE_URL": "postgresql://b54a1:x@127.0.0.1:1/khong_co",
}
POP = ("DW_READ_TIMEOUT_S", "MES_FACTORY_DEFAULT_PARAMS", "MES_API_TOKEN", "OEE_API_TOKEN")
SAVED = {k: os.environ.get(k) for k in list(ENV) + list(POP)}
os.environ.update(ENV)
for _k in POP:
    os.environ.pop(_k, None)

from fastapi.testclient import TestClient  # noqa: E402

from app import app as appmod  # noqa: E402
from app import history, response_blocks  # noqa: E402
from app.adapters import dw_reader, mes_gateway  # noqa: E402
from app.adapters import supply_service as ss  # noqa: E402
from app.ai import groq_keys, synthesis  # noqa: E402

fails = 0


def check(name, cond):
    global fails
    if not cond:
        fails += 1
        print("SAI ", name)


STOCK_PATH = ss.TOKEN_CHECK_PATH  # "/stock-closing-report/search"


class _FakeHttpResp:
    """Gia httpx.Response: chi can status_code + text, dung nhu mes_gateway.request thuc doi hoi."""

    def __init__(self, status_code, text):
        self.status_code = status_code
        self.text = text


class Mes:
    """Gia tang httpx.AsyncClient (KHONG gia tang mes_gateway.request) de mes_gateway.request THAT van chay —
    mark_fetch/mark_origin/cache nam trong do phai duoc thi hanh thuc, khong bi mock nuot mat."""

    def __init__(self):
        self.reset()

    def reset(self):
        self.checks = []  # lenh kiem token (size=1)
        self.fetches = []  # bao cao lay thuc qua API

    def handle(self, url, params, headers):
        auth = (headers or {}).get("Authorization") or ""
        if url.endswith(STOCK_PATH) and (params or {}).get("size") == 1:
            self.checks.append((url, auth))
            return _FakeHttpResp(200, json.dumps(
                {"data": [{"material": {"code": "M1", "name": "m1"}, "currentQty": 1}]}))
        self.fetches.append((url, auth))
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
    @staticmethod
    async def closed_period(factory, month):
        return {"start_vn": datetime(2026, 7, 31, 16, 3), "end_vn": datetime(2026, 8, 31, 16, 5)}

    @staticmethod
    async def stock_month(factory, month):
        return {"rows": [{"material_code": "A", "material_name": "Vat tu A", "scope": "warehouse", "unit": "PCS",
                          "closing_qty": 10.0}], "snapshot": "30/09"}


class Groq:
    @staticmethod
    async def chat_async(payload, timeout):
        text = json.dumps(payload.get("messages") or [], ensure_ascii=False)
        if "ton_kho" not in text:
            raise RuntimeError("b54a1: chi gia lap lot chon cong cu")
        return {"choices": [{"message": {"content": json.dumps(
            {"kind": "data", "tool": "ton_kho", "args": {"from": "2026-08-01", "to": "2026-08-31"}})}}]}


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
    return {"intent": "statistic", "source": "b54a1"}


async def fake_record(**kw):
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
}


def install():
    # Gia tang o lop httpx, giu nguyen mes_gateway.request THAT: mark_fetch/mark_origin/cache phai chay thuc.
    mes_gateway.httpx.AsyncClient = _FakeAsyncClient
    dw_reader.closed_period = Kho.closed_period
    dw_reader.stock_month = Kho.stock_month
    groq_keys.has_keys = lambda: True
    groq_keys.chat_async = Groq.chat_async
    appmod.intent_parser.parse = fake_intent
    synthesis.generate_analysis = fake_analysis
    appmod.context_manager = Ctx()
    history.record_exchange = fake_record
    logging.getLogger().setLevel(logging.ERROR)  # bot ron log khi chay nhieu luong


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
    for k, v in SAVED.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


client = TestClient(appmod.app, raise_server_exceptions=False)


def ask(factory, tok_key, sid):
    ss._token_cache.clear()
    mes_gateway._mem_cache.clear()
    ctx = {"factoryCode": factory, "locale": "vi", "session_id": sid}
    if tok_key:
        ctx[tok_key] = USER_TOK
    r = goi_analyze(client, "/analyze", khong_token=not tok_key, json={"input": "tồn kho tháng 8/2026", "context": ctx},
                    headers={"Authorization": "Bearer " + API_KEY})
    try:
        body = r.json()
    except Exception:
        body = {}
    blocks = body.get("blocks") or []
    src = next((b for b in blocks if b.get("type") == "source"), None)
    return r.status_code, body, src


def blocks_of(body):
    return body.get("blocks") or []


try:
    install()

    # (1) kho thuan: TMS + mesToken -> duong dw (B10f), block source phai noi "kho"
    code, body, src = ask("TMS", "mesToken", "b54a1-kho")
    check("kho: HTTP 200 (%s)" % code, code == 200)
    check("kho: co block source", src is not None)
    if src:
        check("kho: origin=kho (%s)" % src.get("origin"), src.get("origin") == "kho")
        check("kho: snapshot_date=30/09 (%s)" % src.get("snapshot_date"), src.get("snapshot_date") == "30/09")
        check("kho: khong fetched_at (%s)" % src.get("fetched_at"), src.get("fetched_at") is None)
        check("kho: coverage co row_count", isinstance(src.get("coverage"), dict)
              and src["coverage"].get("row_count") == 1)
    # Token chi khong duoc lot vao cac khoi hien thi moi (blocks) — day la pham vi B54a1. Truong cu `decision`
    # (giu tuong thich, FE moi khong dung — xem huong-dan-FE-tich-hop-Sun.md muc Trường cũ) van echo
    # decision.auth.mes_token nguyen van: pre-existing, NGOAI pham vi B54a1, ghi rieng trong bao cao tester.
    check("kho: mesToken khong lot vao blocks (pham vi B54a1)",
          USER_TOK not in json.dumps(blocks_of(body), ensure_ascii=False))

    # (2) API thuan: TMS khong token -> API bang token dich vu, block source phai noi "mes_api"
    # B111: khong token nay -> "can dang nhap MES", 0 luot MES (luat B1, khong con che do dich vu). Muc dich ca
    # (block source origin=mes_api qua /analyze that) giu nguyen bang duong API CO token: FAC01 + mesToken -> API
    # (B10f: chi TMS doc kho), MES gia nhan Bearer token nguoi hoi.
    code, body, src = ask("FAC01", "mesToken", "b54a1-api")
    check("api: HTTP 200 (%s)" % code, code == 200)
    check("api: co block source", src is not None)
    if src:
        check("api: origin=mes_api (%s)" % src.get("origin"), src.get("origin") == "mes_api")
        check("api: khong snapshot_date (%s)" % src.get("snapshot_date"), src.get("snapshot_date") is None)
        check("api: fetched_at la chuoi ISO gio VN (%s)" % src.get("fetched_at"),
              isinstance(src.get("fetched_at"), str) and "+07:00" in src["fetched_at"])
    check("api: service token khong lot vao blocks (pham vi B54a1)",
          SVC_TOK not in json.dumps(blocks_of(body), ensure_ascii=False))
    # B111: nhanh API nay nay mang token nguoi hoi -> token do cung khong duoc lot vao blocks
    check("api: mesToken khong lot vao blocks (pham vi B54a1)",
          USER_TOK not in json.dumps(blocks_of(body), ensure_ascii=False))
    # B111: luot API phai di bang token NGUOI HOI, khong bao gio token dich vu
    check("api: MES nhan Bearer token nguoi hoi, khong token dich vu (%s)" % MES.fetches[-1:],
          bool(MES.fetches) and all(a == "Bearer " + USER_TOK for _, a in MES.fetches))

    # (3) 2 request song song xen nhau (threading, /analyze THAT) — contextvar khong duoc tron giua request
    results = {}
    errors = []

    def worker(tag, factory, tok_key, sid):
        try:
            for i in range(6):
                code, _, src = ask(factory, tok_key, "%s-%d" % (sid, i))
                results.setdefault(tag, []).append(src.get("origin") if src else None)
        except Exception as e:
            errors.append((tag, repr(e)))

    t1 = threading.Thread(target=worker, args=("kho", "TMS", "mesToken", "b54a1-par-kho"))
    # B111: nhanh API co token (FAC01 + mesToken), xem (2)
    t2 = threading.Thread(target=worker, args=("api", "FAC01", "mesToken", "b54a1-par-api"))
    t1.start()
    t2.start()
    t1.join(60)
    t2.join(60)
    check("song song: khong loi (%s)" % errors, not errors)
    check("song song: moi lan kho van la kho (%s)" % results.get("kho"),
          results.get("kho") == ["kho"] * 6)
    check("song song: moi lan api van la mes_api (%s)" % results.get("api"),
          results.get("api") == ["mes_api"] * 6)

    # (4) dot bien: app.py khong ghi response_content["data_source"] (vd neu B54a1 bi go lui ve ban truoc) ->
    # middleware build_blocks phai roi ve block source cu (khong co origin), khong duoc doc nham contextvar
    # (vi contextvar da het song sau khi endpoint tra ve). Gia lap bang cach vo hieu _source_block tam thoi.
    real_source_block = response_blocks._source_block

    def fake_source_block_khong_co_data_source(resp, decision, filters, entity, rows):
        resp2 = dict(resp)
        resp2.pop("data_source", None)
        return real_source_block(resp2, decision, filters, entity, rows)

    response_blocks._source_block = fake_source_block_khong_co_data_source
    try:
        code, body, src = ask("TMS", "mesToken", "b54a1-dotbien")
        check("dot bien (xoa data_source): van co block nhung khong bia origin (%s)" % (src or {}).get("origin"),
              src is not None and src.get("origin") is None and src.get("snapshot_date") is None)
    finally:
        response_blocks._source_block = real_source_block
finally:
    restore()

print("%s — %d loi" % ("DAT" if not fails else "CO LOI", fails))
sys.exit(1 if fails else 0)
