# -*- coding: utf-8 -*-
"""B10f — duong schema (tool_selector) khong vao kho: POST /analyze voi context.mesToken.

Loi prod (01/10, sau B10d): "tồn kho tháng 8/2026", factoryCode=TMS, mesToken hop le -> log
`[Schema] ... -> ton_kho`, roi chi co bao cao ton qua API; khong lan kiem token, khong `[DW]`.
Nguyen nhan: Planner._semantic_phase (nhanh _tool_plan) chi chep `mes_token`/`token` tu context, trong khi
frontend MES gui `mesToken` -> plan.auth rong -> _stock_from_dw tra None (khong token) va moi lan goi MES
dung token DICH VU thay vi token nguoi hoi.

Chay POST /analyze THAT qua TestClient (app.app), tool_selector THAT (ENABLED, _validate, reconcile).
Chi thay: groq_keys (LLM chon cong cu tra ton_kho), intent_parser.parse, generate_analysis, context_manager
(bo nho), mes_gateway.request (ghi URL + Authorization), dw_reader.closed_period / stock_month.
  (a) TMS + mesToken  -> di duong schema; 1 lan kiem token qua base PROD bang token nguoi hoi; doc kho FAC01;
      0 bao cao ton qua API; bang tu kho
  (b) TMS + mes_token / externalApiToken -> nhu (a)
  (c) FAC01 + mesToken -> 0 kiem token, 0 doc kho, 3 bao cao ton qua API, Authorization = token nguoi hoi
  (d) TMS khong token -> 0 kiem token, 0 doc kho, 0 luot MES, cau "can dang nhap MES" (B111: truoc la API bang token dich vu)
  (e) dot bien: tra _semantic_phase ve ban cu (chi mes_token/token) -> (a) phai hong
Chay:  python tests/test_dw_reader_b10f.py   (tu thu muc Backend). Khong goi Groq / MES / sun_dw / Redis / DB.
"""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import _ticket as tk  # noqa: E402  # E674 (a): fake selector answers with a ticket, not a legacy plan
import asyncio
import inspect
import io
import json
import logging
import os
import sys
import textwrap
from datetime import datetime

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

PROD_TMS = "http://172.17.0.1:19083"
PROD_DJVN = "http://172.17.0.1:19084"
TEST_FAC = "http://113.test:9082"
TEST_DJVN = "http://113.test:9083"
BASES = {"TMS": PROD_TMS, "FAC01_PROD": PROD_TMS, "DJVN": PROD_DJVN, "DJVN1_PROD": PROD_DJVN,
         "FAC01": TEST_FAC, "FAC01_TEST": TEST_FAC, "FAC01_CLOUD": TEST_FAC,
         "DJVN1": TEST_DJVN, "DJVN1_TEST": TEST_DJVN, "DJVN1_CLOUD": TEST_DJVN}
USER_TOK = "tokB10f-Nguoi-Hoi-91ab"
SVC_TOK = "tokB10f-DichVu-0000"
API_KEY = "khoa-thu-b10f"

# app.settings doi cac bien nay luc import; dat truoc moi import app.*. Giu gia tri cu de tra lai.
ENV = {
    "BACKEND": "groq", "API_KEYS": API_KEY, "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true",
    "DW_READ_ENABLED": "true", "DW_READ_DSN": "postgresql://sun_reader@sun_dw:5432/sun_core",
    "DW_READER_PASSWORD": "Pw!b10f#x", "MES_FACTORY_BASE_URLS": json.dumps(BASES),
    "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
    "EXTERNAL_API_TOKEN": SVC_TOK,
    # Khong cham Postgres nao: cong 1 khong co ai nghe, va lich su chat bi thay bang ham rong o duoi
    "DATABASE_ENABLED": "false", "DATABASE_URL": "postgresql://b10f:x@127.0.0.1:1/khong_co",
}
POP = ("DW_READ_TIMEOUT_S", "MES_FACTORY_DEFAULT_PARAMS", "MES_API_TOKEN", "OEE_API_TOKEN")
SAVED = {k: os.environ.get(k) for k in list(ENV) + list(POP)}
os.environ.update(ENV)
for _k in POP:
    os.environ.pop(_k, None)

from fastapi.testclient import TestClient  # noqa: E402

from app import app as appmod  # noqa: E402
from app import history  # noqa: E402
from app.adapters import dw_reader, mes_gateway  # noqa: E402
from app.adapters import supply_service as ss  # noqa: E402
from app.ai import groq_keys, synthesis  # noqa: E402
from app.planner import planner as planner_mod  # noqa: E402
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


STOCK_PATHS = ("/stock-closing-report/search", "/line-stock-report/search", "/supplier-stock-report/search")


class Mes:
    def __init__(self):
        self.reset()

    def reset(self):
        self.checks = []   # (url, Authorization) cua lan kiem token
        self.fetches = []  # (url, Authorization) cac lan goi khac

    async def request(self, method, url, *, params=None, headers=None, timeout=60, retries=3, cacheable=True, **kw):
        auth = (headers or {}).get("Authorization") or ""
        if url.endswith(ss.TOKEN_CHECK_PATH) and (params or {}).get("size") == 1:
            self.checks.append((url, auth))
            return mes_gateway.CachedResponse(200, json.dumps(
                {"data": [{"material": {"code": "M1", "name": "m1"}, "currentQty": 1}]}))
        self.fetches.append((url, auth))
        return mes_gateway.CachedResponse(200, json.dumps(
            {"data": [{"material": {"code": "API1", "name": "tu api"}, "currentQty": 5}]}))


class Kho:
    asked = []

    @staticmethod
    async def closed_period(factory, month):
        Kho.asked.append(("ky", factory, month))
        return {"start_vn": datetime(2026, 7, 31, 16, 3), "end_vn": datetime(2026, 8, 31, 16, 5)}

    @staticmethod
    async def stock_month(factory, month):
        Kho.asked.append(("ton", factory, month))
        return {"rows": [{"material_code": "A", "material_name": "Vat tu A", "scope": "warehouse", "unit": "PCS",
                          "closing_qty": 10.0}], "snapshot": "30/09"}


class Groq:
    """LLM chon cong cu: chi tra loi lot tool_select (ton_kho, nha may lay tu ngu canh). Lot khac -> loi."""
    calls = 0

    @staticmethod
    async def chat_async(payload, timeout):
        Groq.calls += 1
        text = json.dumps(payload.get("messages") or [], ensure_ascii=False)
        if "ton_kho" not in text:
            raise RuntimeError("b10f: chi gia lap lot chon cong cu")
        # E674 (a): the question carries 'thang 8/2026', so a real selector
        # fills khung.thoi_gian with it; the ticket runs the real path
        # (ticket_adapter.to_legacy_obj -> hieu_cau.kiem_khung).
        obj = tk.ticket("ton_kho", tf=tk.named_day("tháng 8/2026", month="tháng 8", year="2026"))
        return {"choices": [{"message": {"content": json.dumps(obj, ensure_ascii=False)}}]}


class Ctx:
    """context_manager trong bo nho: khong Postgres / Redis."""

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
    return "nhan xet gia"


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
    "request": mes_gateway.request, "closed_period": dw_reader.closed_period, "stock_month": dw_reader.stock_month,
    "has_keys": groq_keys.has_keys, "chat_async": groq_keys.chat_async, "ENABLED": tool_selector.ENABLED,
    "analysis": synthesis.generate_analysis,
    "ctx": appmod.context_manager, "record": history.record_exchange,
}


def install():
    mes_gateway.request = MES.request
    dw_reader.closed_period = Kho.closed_period
    dw_reader.stock_month = Kho.stock_month
    groq_keys.has_keys = lambda: True
    groq_keys.chat_async = Groq.chat_async
    tool_selector.ENABLED = True
    synthesis.generate_analysis = fake_analysis
    appmod.context_manager = Ctx()
    history.record_exchange = fake_record
    logging.getLogger().addHandler(CAP)
    logging.getLogger().setLevel(logging.INFO)


def restore():
    mes_gateway.request = REAL["request"]
    dw_reader.closed_period = REAL["closed_period"]
    dw_reader.stock_month = REAL["stock_month"]
    groq_keys.has_keys = REAL["has_keys"]
    groq_keys.chat_async = REAL["chat_async"]
    tool_selector.ENABLED = REAL["ENABLED"]
    synthesis.generate_analysis = REAL["analysis"]
    appmod.context_manager = REAL["ctx"]
    history.record_exchange = REAL["record"]
    logging.getLogger().removeHandler(CAP)
    for k, v in SAVED.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


client = TestClient(appmod.app, raise_server_exceptions=False)


LAST_BODY = [{}]


def ask(factory, tok_key=None, tok=USER_TOK, sid="b10f"):
    ss._token_cache.clear()
    MES.reset()
    Kho.asked = []
    Groq.calls = 0
    CAP.lines = []
    ctx = {"factoryCode": factory, "locale": "vi", "session_id": sid}
    if tok_key:
        ctx[tok_key] = tok
    r = goi_analyze(client, "/analyze", khong_token=not tok_key, json={"input": "tồn kho tháng 8/2026", "context": ctx},
                    headers={"Authorization": "Bearer " + API_KEY})
    try:
        body = r.json()
    except Exception:
        body = {}
    LAST_BODY[0] = body if isinstance(body, dict) else {}  # B111: ca (d) can doc error / chat_text
    rows = ((body.get("planner_result") or {}).get("data")) or []
    return r.status_code, rows


def schema_used():
    return Groq.calls >= 1 and any("dung ke hoach tu schema" in ln for ln in CAP.lines)


def stock_api(fetches):
    return [u for u, _ in fetches if any(u.endswith(p) for p in STOCK_PATHS)]


def case_prod_token(tag, factory, tok_key, base, src="FAC01"):
    code, rows = ask(factory, tok_key)
    check("%s%s+%s: HTTP 200 (duoc %s)" % (tag, factory, tok_key, code), code == 200)
    check("%s%s+%s: di duong schema (tool_selector)" % (tag, factory, tok_key), schema_used())
    check("%s%s+%s: 1 lan kiem token (%d)" % (tag, factory, tok_key, len(MES.checks)), len(MES.checks) == 1)
    url, auth = MES.checks[0] if MES.checks else ("", "")
    check("%s%s+%s: kiem token qua base PROD (%s)" % (tag, factory, tok_key, url),
          url == base + "/api/rest/v1" + ss.TOKEN_CHECK_PATH)
    check("%s%s+%s: kiem bang token NGUOI HOI" % (tag, factory, tok_key), auth == "Bearer " + USER_TOK)
    check("%s%s+%s: doc kho bang ma goc %s thang 2026-08 (%s)" % (tag, factory, tok_key, src, Kho.asked),
          ("ton", src, "2026-08") in Kho.asked)
    check("%s%s+%s: 0 bao cao ton qua API (%s)" % (tag, factory, tok_key, stock_api(MES.fetches)),
          not stock_api(MES.fetches))
    check("%s%s+%s: bang tu kho (ma A, closing 10)" % (tag, factory, tok_key),
          any(str(r.get("material_code") or r.get("materialCode") or "") == "A" for r in rows))
    check("%s%s+%s: co log [DW]" % (tag, factory, tok_key), any("[DW] ton chot ky" in ln for ln in CAP.lines))


def main_cases(tag=""):
    case_prod_token(tag, "TMS", "mesToken", PROD_TMS)


try:
    install()

    # (a) dung kich ban prod
    main_cases()

    # (b) cac khoa token khac ma frontend / goi noi bo co the gui
    case_prod_token("", "TMS", "mes_token", PROD_TMS)
    case_prod_token("", "TMS", "externalApiToken", PROD_TMS)
    case_prod_token("", "DJVN", "mesToken", PROD_DJVN, "DJVN1")

    # (c) FAC01 = MES test -> API, khong kiem token, nhung goi MES bang token nguoi hoi
    code, rows = ask("FAC01", "mesToken")
    check("(c) FAC01: HTTP 200 (%s)" % code, code == 200)
    check("(c) FAC01: di duong schema", schema_used())
    check("(c) FAC01: 0 kiem token (%d)" % len(MES.checks), not MES.checks)
    check("(c) FAC01: 0 doc kho (%s)" % Kho.asked, not Kho.asked)
    check("(c) FAC01: 3 bao cao ton qua API (%s)" % stock_api(MES.fetches), len(stock_api(MES.fetches)) == 3)
    check("(c) FAC01: bang tu API", any(str(r.get("material_code") or "") == "API1" for r in rows))
    auths = {a for u, a in MES.fetches if any(u.endswith(p) for p in STOCK_PATHS)}
    check("(c) FAC01: goi MES bang token NGUOI HOI, khong phai token dich vu (%s)"
          % ["user" if a == "Bearer " + USER_TOK else ("svc" if a == "Bearer " + SVC_TOK else a) for a in auths],
          auths == {"Bearer " + USER_TOK})

    # (d) TMS khong token -> API bang token dich vu (giu nhu cu)
    # B111 (luat B1, chu SP 25/10): bo che do dich vu tren /analyze. Khong token -> cau "can dang nhap MES"
    # (error mes_login_required), 0 luot MES (ke ca token dich vu), 0 doc kho, khong bang. Ca cu ghim dung hanh vi da
    # bo (API bang token dich vu) -> doi sang kiem luat moi.
    code, rows = ask("TMS", None)
    _b = LAST_BODY[0]
    check("(d) TMS khong token: HTTP 200 (%s)" % code, code == 200)
    check("(d) TMS khong token: mes_login_required + cau can dang nhap MES (%s)" % _b.get("error"),
          _b.get("error") == "mes_login_required" and "đăng nhập MES" in str(_b.get("chat_text") or ""))
    check("(d) TMS khong token: 0 kiem token (%d)" % len(MES.checks), not MES.checks)
    check("(d) TMS khong token: 0 doc kho (%s)" % Kho.asked, not Kho.asked)
    check("(d) TMS khong token: 0 luot MES, khong token dich vu (%s)" % MES.fetches, not MES.fetches)
    check("(d) TMS khong token: khong bang", not rows)

    # mesToken toan khoang trang = khong token
    code, rows = ask("TMS", "mesToken", tok="   ")
    check("(d) mesToken khoang trang: 0 kiem token, 0 doc kho", not MES.checks and not Kho.asked)
    # B111: khoang trang = khong token -> cung luat (d)
    check("(d) mesToken khoang trang: mes_login_required, 0 luot MES (%s)" % LAST_BODY[0].get("error"),
          LAST_BODY[0].get("error") == "mes_login_required" and not MES.fetches)

    # (e) dot bien: cua vao yeu cau (app._analyze_chinh) khong gan ngu canh nguoi hoi -> (a) phai hong
    # (BAI 54: token nguoi hoi khong con chep vao plan o _semantic_phase; mot nguon la context yeu cau)
    from app.adapters import auth_plan as _ap
    real_gan = _ap.gan_nguoi_hoi
    _ap.gan_nguoi_hoi = lambda ctx: _ap._NGUOI_HOI.set(None)
    f0, t0 = fails, total
    QUIET = True
    try:
        main_cases("[dot bien] ")
        caught = fails > f0
    finally:
        _ap.gan_nguoi_hoi = real_gan
        fails, total, QUIET = f0, t0, False
    check("(e) dot bien 'cua vao khong gan ngu canh nguoi hoi' bi bat", caught)
finally:
    restore()

print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
if fails == 0:
    print("DAT — 0 loi")
sys.exit(1 if fails else 0)
