# -*- coding: utf-8 -*-
"""B111 (LUAT BAO MAT B1, chu SP 25/10) - dau-cuoi: luot hoi KHONG co token MES cua nguoi hoi -> 0 request MES.

Luat: /analyze khong co mesToken (thieu / rong / chi khoang trang / moi khoa USER_TOKEN_KEYS rong / "null"):
  - KHONG goi MES, khong token dich vu, khong token mac dinh; tra "can dang nhap MES" (error mes_login_required) vi/en/ko;
  - cau chao / tro chuyen khong can so van tra loi binh thuong;
  - khoa API Sun dung (Authorization: Bearer <API_KEY>) kem token rong VAN bi chan;
  - /files/mes va /export/last-result.csv khong token -> 401, 0 luot MES;
  - du lieu MES da luu (bang vua xem lay bang token A, cache gateway cua A) khong tra cho luot khong token.
Token dich vu chi trong auth_plan.dich_vu(ly_do) voi ly_do thuoc LY_DO_DICH_VU.

MES gia = httpx.MockTransport ghi MOI request kem header Authorization. 0 Groq (route_llm / chat_async gia), 0 MES that,
DB tat, Redis tat (bang vua xem gia lap bang cache.get). In DAT=/SAI=; ma thoat 1 khi co SAI.
Chay: ../.venv/bin/python tests/test_b111_khong_token.py (tu thu muc Backend)."""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import ast
import asyncio
import io
import json
import os
import sys

SVC = "SVC-b111-token-dich-vu-khong-duoc-dung"
HOST_A = "mes-a.invalid"
HOST_B = "mes-b.invalid"
API_KEY = "khoa-api-sun-b111-khong-phai-mes"
for _k in [k for k in os.environ if k.startswith("MES_FACTORY_BASE_URL_")] + ["MES_FACTORY_ROUTES",
                                                                              "MES_FACTORY_API_CODES"]:
    os.environ.pop(_k, None)
os.environ.update({
    "EXTERNAL_API_BASE_URL": "http://mes-gia.invalid",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://" + HOST_A, "FAC01": "http://" + HOST_A,
                                         "DJVN": "http://" + HOST_B, "DJVN1": "http://" + HOST_B}),
    # Token dich vu CO san trong env (nhu prod): luot hoi nao mang no la SAI
    "EXTERNAL_API_TOKEN": SVC, "OEE_API_TOKEN": SVC, "MES_API_TOKEN": SVC,
    "DW_READ_ENABLED": "0", "REDIS_ENABLED": "false",
    "API_KEYS": API_KEY, "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "BACKEND": "groq", "PORT": "8000", "TOOL_SCHEMA_ENABLED": "true", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://b111:x@127.0.0.1:1/khong_co",
})
BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

import httpx  # noqa: E402

CAP = []


async def _handler(req: httpx.Request) -> httpx.Response:
    CAP.append({"host": req.url.host, "path": req.url.path, "auth": req.headers.get("authorization")})
    if req.url.path.endswith("/file-storage/static/download"):
        return httpx.Response(200, content=b"%PDF-1.4 b111")
    return httpx.Response(200, json={"data": {"content": [
        {"lineCode": "L1", "planQty": 100, "prodQty": 90, "factoryCode": "FAC01"}], "totalPages": 1,
        "totalElements": 1}})


_AsyncClientGoc = httpx.AsyncClient


def _client_gia(*a, **kw):
    kw.pop("transport", None)
    return _AsyncClientGoc(*a, transport=httpx.MockTransport(_handler), **kw)


httpx.AsyncClient = _client_gia

from fastapi.testclient import TestClient  # noqa: E402

from app import app as appmod  # noqa: E402
from app import history  # noqa: E402
from app.adapters import auth_plan, errors, mes_gateway, mes_token  # noqa: E402
from app.ai import groq_keys, khung_tra_loi as ktl, llm_router, synthesis  # noqa: E402
from app.cache import redis_cache  # noqa: E402
import _fake_selector as fs  # noqa: E402
import _mig_plan as mp  # noqa: E402

DAT = 0
SAI = 0


def check(name, cond, info=""):
    global DAT, SAI
    if cond:
        DAT += 1
        print("DAT  " + name)
    else:
        SAI += 1
        print("SAI  " + name + (("  | " + str(info)[:300]) if info != "" else ""))


def _xoa_cache():
    mes_gateway._mem_cache.clear()
    mes_gateway._flight_locks.clear()
    mes_gateway._semaphore = None


# ---------------------------------------------------------------- gia lap (khong Groq / DB / Redis that)
class _Ctx:
    async def get_or_create_conversation(self, **kw):
        return None

    async def save_message(self, **kw):
        return None

    async def get_context(self, session_id):
        return dict(NGU_CANH.get(session_id) or {})

    async def update_context(self, *a, **kw):
        return None

    async def merge_context_with_request(self, session_id, request):
        return request

    async def extract_and_save_context(self, *a, **kw):
        return None

    async def recent_messages(self, *a, **kw):
        return []


async def _groq_cam(*a, **kw):
    raise RuntimeError("b111: khong duoc goi Groq")


async def _intent_gia(query):
    return {"intent": "statistic", "source": "b111"}


async def _rong_async(**kw):
    return None


async def _phan_tich_gia(**kw):
    return "nhan xet gia"


TRA_LOI_CHAT = "SUN-CHAT-GIA-B111"


# 1B gate F: the plan a correct LLM returns per question (verbatim words of the question). A data question over an
# absolute range -> tool plan; a greeting -> chat; a follow-up about the table already on screen -> about_result.
def _range(tu, den):
    return {"kieu": "khoang", "nguyen_van": "từ %s đến %s" % (tu, den),
            "tu": fs.named(tu, day=tu), "den": fs.named(den, day=den)}


def _range_en(tu, den):
    return {"kieu": "khoang", "nguyen_van": "from %s to %s" % (tu, den),
            "tu": fs.named(tu, day=tu), "den": fs.named(den, day=den)}


_PLANS = {
    "sản lượng theo line TMS từ 01/10/2026 đến 05/10/2026": mp.plan("san_luong", "TMS", _range("01/10/2026", "05/10/2026"), gb="line", nm="TMS"),
    "show me the production output by line for TMS from 01/10/2026 to 05/10/2026": mp.plan("san_luong", "TMS", _range_en("01/10/2026", "05/10/2026"), gb="line", nm="TMS"),
    "TMS 라인별 생산량 2026-10-01 부터 2026-10-05 까지 통계": mp.plan("san_luong", "TMS", {"kieu": "khoang", "nguyen_van": "2026-10-01 부터 2026-10-05 까지", "tu": fs.named("2026-10-01", day="2026-10-01"), "den": fs.named("2026-10-05", day="2026-10-05")}, gb="line", nm="TMS"),
    "xin chào": mp.chat(), "hello": mp.chat(), "안녕하세요": mp.chat(),
    "line nao tot nhat": mp.about(), "sắp xếp theo sản lượng giảm dần": mp.about(),
    "which line is best": mp.about(), "가장 좋은 라인은": mp.about(),
    "vẽ biểu đồ cột": mp.about(hien_thi={"bieu_do": "bar"}),
    "ẩn cột Mã công đoạn": mp.about(hien_thi={"an_cot": ["process_code"]}),
}
groq_keys.has_keys = lambda: True
groq_keys.chat_async = _groq_cam
fs.install(lambda q: _PLANS.get(q))  # after the Groq stub: it wraps chat_async
appmod.intent_parser.parse = _intent_gia
synthesis.generate_analysis = _phan_tich_gia
appmod.context_manager = _Ctx()
history.record_exchange = _rong_async
llm_router.route_llm = lambda *a, **k: TRA_LOI_CHAT

# Bang vua xem (last_result) gia: Redis tat -> get_last_result doc qua cache.get (SAU chot auth_plan)
BANG = {}
NGU_CANH = {}
_get_goc = redis_cache.cache.get


async def _get_gia(key):
    for sid, rows in BANG.items():
        if key == "session:%s:last_result" % sid:
            return rows
    return None


redis_cache.cache.get = _get_gia
# E45AF round 4: the existence probe for the same fake store. Production
# answers "is a table stored" through co_last_result (redis exists);
# app.py no longer reads the raw session key, so the fake store must
# answer through that probe too (same pattern as test_b68_tester).
_co_goc = redis_cache.cache.co_last_result


async def _co_gia(session_id):
    return session_id in BANG


redis_cache.cache.co_last_result = _co_gia
client = TestClient(appmod.app, raise_server_exceptions=False)

CAU_SO = {
    "vi": "sản lượng theo line TMS từ 01/10/2026 đến 05/10/2026",
    "en": "show me the production output by line for TMS from 01/10/2026 to 05/10/2026",
    "ko": "TMS 라인별 생산량 2026-10-01 부터 2026-10-05 까지 통계",
}
CAU_CHAO = {"vi": "xin chào", "en": "hello", "ko": "안녕하세요"}
CAN_DN = {l: ktl.cau_theo_ma(errors.MES_CAN_DANG_NHAP, l) for l in ("vi", "en", "ko")}

# Lop dau vao "khong token": (nhan, context them)
KHONG_TOKEN = [
    ("thieu khoa", {}),
    ("mesToken=None", {"mesToken": None}),
    ("mesToken=''", {"mesToken": ""}),
    ("mesToken='   '", {"mesToken": "   "}),
    ("mesToken=U+3000", {"mesToken": "　"}),
    ("mesToken='null'", {"mesToken": "null"}),
    ("mesToken='undefined'", {"mesToken": "undefined"}),
] + [("%s=''" % k, {k: ""}) for k in mes_token.USER_TOKEN_KEYS] + [
    ("moi khoa rong", {k: " " for k in mes_token.USER_TOKEN_KEYS}),
]
# Co gia tri ma hong / khong phai token: chan bang no_permission (B62 H72=b) - van 0 luot MES, khong token dich vu
HONG = [("mesToken='Bearer '", {"mesToken": "Bearer "}), ("mesToken=0", {"mesToken": 0}),
        ("mesToken=False", {"mesToken": False}), ("mesToken='Bearer null'", {"mesToken": "Bearer null"})]


def hoi(cau, ctx_them=None, loc="vi", khoa=API_KEY, sid=None, x_mes=None):
    _xoa_cache()
    CAP.clear()
    ctx = {"locale": loc, "factoryCode": "TMS", "userId": "b111@x.invalid"}
    if sid:
        ctx["session_id"] = sid
    ctx.update(ctx_them or {})
    h = {}
    if khoa is not None:
        h["Authorization"] = "Bearer " + khoa
    if x_mes is not None:
        h["X-Mes-Token"] = x_mes
    # B111-t1: token do noi goi dat trong ctx_them / x_mes; ctx_them rong = co y khong token
    r = goi_analyze(client, "/analyze", khong_token=True, json={"input": cau, "context": ctx}, headers=h)
    try:
        b = r.json()
    except Exception:  # noqa: BLE001
        b = {}
    return r.status_code, b, list(CAP), r.text


def khong_svc(cap, text):
    return all(SVC not in str(c.get("auth")) for c in cap) and SVC not in text


# ---------------------------------------------------------------- 1. cau so lieu x khong token x vi/en/ko x khoa API
for loc, cau in CAU_SO.items():
    for nhan, ctx in KHONG_TOKEN:
        code, b, cap, text = hoi(cau, ctx, loc)
        n = "1 [%s][%s] cau so lieu" % (loc, nhan)
        check(n + ": 0 luot MES", not cap, cap)
        check(n + ": error=mes_login_required, cau can dang nhap dung ngon ngu",
              code == 200 and b.get("error") == errors.MES_CAN_DANG_NHAP and b.get("chat_text") == CAN_DN[loc],
              (code, b.get("error"), b.get("chat_text")))
        check(n + ": khong co dong du lieu", not ((b.get("planner_result") or {}).get("data")), b.get("planner_result"))
        check(n + ": khong token dich vu (request + body)", khong_svc(cap, text))
    # khoa API sai / thieu: chan o cong API (401/403), 0 luot MES
    for kn, kv, ma in (("khoa sai", "khoa-sai", 403), ("khong khoa", None, 401)):
        code, b, cap, text = hoi(cau, {}, loc, khoa=kv)
        check("1 [%s][%s] cau so lieu: HTTP %d, 0 luot MES" % (loc, kn, ma), code == ma and not cap, (code, cap))
    # X-Mes-Token header rong (khong phai kenh token cua /analyze) + khoa API dung: van chan
    code, b, cap, text = hoi(cau, {"mesToken": ""}, loc, x_mes="")
    check("1 [%s][X-Mes-Token rong + mesToken rong + khoa API dung]: 0 luot MES, can dang nhap" % loc,
          not cap and b.get("error") == errors.MES_CAN_DANG_NHAP, (cap, b.get("error")))

# 1h. co gia tri ma hong -> no_permission (khong doi luat B62), 0 luot MES
for nhan, ctx in HONG:
    code, b, cap, text = hoi(CAU_SO["vi"], ctx)
    check("1h [%s]: no_permission, 0 luot MES, khong token dich vu" % nhan,
          b.get("error") == errors.NO_PERMISSION and not cap and khong_svc(cap, text), (b.get("error"), cap))

# ---------------------------------------------------------------- 2. doi chung: co token -> MES nhan dung token nguoi hoi
for loc in ("vi", "en"):
    code, b, cap, text = hoi(CAU_SO[loc], {"mesToken": "TOK-A-b111"}, loc)
    check("2 [%s] co token: co luot MES, moi luot 'Bearer TOK-A-b111' (bo test nhay)" % loc,
          bool(cap) and all(c["auth"] == "Bearer TOK-A-b111" for c in cap), (code, b.get("error"), cap[:3]))

# ---------------------------------------------------------------- 3. cau chao: khong token van tra loi binh thuong
for loc, cau in CAU_CHAO.items():
    for nhan, ctx in (("thieu khoa", {}), ("mesToken=''", {"mesToken": ""}), ("mesToken='   '", {"mesToken": "   "})):
        code, b, cap, text = hoi(cau, ctx, loc)
        n = "3 [%s][%s] cau chao" % (loc, nhan)
        check(n + ": tra loi binh thuong (khong error, chat_text tro chuyen)",
              code == 200 and not b.get("error") and b.get("chat_text") == TRA_LOI_CHAT,
              (code, b.get("error"), b.get("chat_text")))
        check(n + ": 0 luot MES", not cap, cap)

# ---------------------------------------------------------------- 4. cache: du lieu cua token A khong tra cho luot khong token
code, b, cap_a, _ = hoi(CAU_SO["vi"], {"mesToken": "TOK-A-b111"})
CAP.clear()
# KHONG xoa cache gateway: luot khong token ngay sau A
_s = {"locale": "vi", "factoryCode": "TMS", "userId": "b111@x.invalid"}
# B111-t1: token do noi goi dat trong _s; _s = co y khong token
r = goi_analyze(client, "/analyze", khong_token=True, json={"input": CAU_SO["vi"], "context": _s}, headers={"Authorization": "Bearer " + API_KEY})
b = r.json()
check("4a khong token ngay sau token A (giu cache gateway): 0 luot MES, can dang nhap, khong dong du lieu",
      not CAP and b.get("error") == errors.MES_CAN_DANG_NHAP and not ((b.get("planner_result") or {}).get("data")),
      (CAP, b.get("error")))
check("4a doi chung: luot A co goi MES", bool(cap_a), cap_a)

# 4b. phien da co bang (lay bang token A) -> cau noi tiep khong token
SID = "b111-phien-co-bang"
BANG[SID] = [{"lineCode": "L1", "prodQty": 90}, {"lineCode": "L2", "prodQty": 70}]
NGU_CANH[SID] = {"factory_code": "FAC01", "last_entity": "production", "last_time_from": "2026-10-01",
                 "last_time_to": "2026-10-05"}
NOI_TIEP = [("line nao tot nhat", "vi"), ("sắp xếp theo sản lượng giảm dần", "vi"), ("vẽ biểu đồ cột", "vi"),
            ("which line is best", "en"), ("가장 좋은 라인은", "ko")]
for cau, loc in NOI_TIEP:
    for nhan, ctx in (("thieu khoa", {}), ("mesToken=''", {"mesToken": ""})):
        code, b, cap, text = hoi(cau, ctx, loc, sid=SID)
        rows = (b.get("planner_result") or {}).get("data") or []
        n = "4b [%s][%s] noi tiep %r" % (loc, nhan, cau)
        check(n + ": 0 luot MES, khong dong du lieu bang cu", not cap and not rows and "L2" not in str(b.get("blocks")),
              (cap, rows))
        check(n + ": tra cau can dang nhap (khong tra so bang cu)",
              b.get("error") == errors.MES_CAN_DANG_NHAP and "90" not in str(b.get("chat_text")),
              (b.get("error"), b.get("chat_text")))
# doi chung: co token -> bang cu doc duoc (bo test nhay voi duong bang cu)
code, b, cap, text = hoi("vẽ biểu đồ cột", {"mesToken": "TOK-A-b111"}, "vi", sid=SID)
check("4b doi chung co token: 've bieu do cot' doc bang cu (co L2 trong phan hoi), khong can dang nhap, 0 luot MES",
      b.get("error") != errors.MES_CAN_DANG_NHAP and "L2" in text and not cap, (b.get("error"), text[:200]))
# "an cot" = lenh giao dien (khong du lieu, khong MES): khong token van duoc, nhung khong tra dong nao
code, b, cap, text = hoi("ẩn cột Mã công đoạn", {}, "vi", sid=SID)
check("4c 'an cot' khong token: 0 luot MES, khong dong du lieu",
      not cap and not ((b.get("planner_result") or {}).get("data")), (cap, b.get("error")))

# ---------------------------------------------------------------- 5. /files/mes khong token
def tai_file(h):
    _xoa_cache()
    CAP.clear()
    r = client.get("/files/mes", params={"factory": "TMS", "path": "uploads/b111/x.pdf"}, headers=h)
    return r.status_code, list(CAP), r.text


for nhan, h in (("khong X-Mes-Token", {}), ("X-Mes-Token rong", {"X-Mes-Token": ""}),
                ("X-Mes-Token khoang trang", {"X-Mes-Token": "   "}), ("X-Mes-Token null", {"X-Mes-Token": "null"})):
    code, cap, text = tai_file(dict(h, Authorization="Bearer " + API_KEY))
    check("5 /files/mes [%s] + khoa API dung: 401, 0 luot MES, khong token dich vu" % nhan,
          code == 401 and not cap and khong_svc(cap, text), (code, cap))
code, cap, text = tai_file({"Authorization": "Bearer " + API_KEY, "X-Mes-Token": "TOK-F-b111"})
check("5 doi chung /files/mes co token: 200, moi luot 'Bearer TOK-F-b111'",
      code == 200 and cap and all(c["auth"] == "Bearer TOK-F-b111" for c in cap), (code, cap))

# ---------------------------------------------------------------- 6. /export/last-result.csv khong token
from contextlib import asynccontextmanager  # noqa: E402

import app.models.database as _dbm  # noqa: E402
import app.history as _hist  # noqa: E402


@asynccontextmanager
async def _db_gia():
    yield object()


async def _so_huu_gia(db, sid, uid):
    return None


_dbg, _owg = _dbm.get_db_session, _hist.owned_conversation
_dbm.get_db_session = _db_gia
_hist.owned_conversation = _so_huu_gia
try:
    for nhan, h in (("khong X-Mes-Token", {}), ("X-Mes-Token rong", {"X-Mes-Token": ""})):
        r = client.get("/export/last-result.csv", params={"session_id": SID, "user_id": "b111@x.invalid"},
                       headers=dict(h, Authorization="Bearer " + API_KEY))
        check("6 /export [%s] + khoa API dung: 401, khong co dong bang (L1/L2)" % nhan,
              r.status_code == 401 and "L2" not in r.text, (r.status_code, r.text[:120]))
    r = client.get("/export/last-result.csv", params={"session_id": SID, "user_id": "b111@x.invalid"},
                   headers={"Authorization": "Bearer " + API_KEY, "X-Mes-Token": "TOK-A-b111"})
    check("6 doi chung /export co token: 200 co dong L2", r.status_code == 200 and "L2" in r.text, r.status_code)
finally:
    _dbm.get_db_session, _hist.owned_conversation = _dbg, _owg

# ---------------------------------------------------------------- 7. don vi auth_plan: diem chan duy nhat + danh sach dich_vu
with auth_plan.nguoi_hoi({"mesToken": "  "}):
    try:
        auth_plan.token_nguoi_hoi()
        ok = False
    except auth_plan.CanDangNhapMes:
        ok = True
    check("7a khai khong token: token_nguoi_hoi -> CanDangNhapMes (khong None = token dich vu)", ok)
    try:
        auth_plan.authorization(SVC)
        ok = False
    except auth_plan.CanDangNhapMes:
        ok = True
    check("7b khai khong token: authorization(token dich vu) -> CanDangNhapMes", ok)
    check("7c token_neu_co -> None (buoc khong goi MES)", auth_plan.token_neu_co() is None)
check("7d CanDangNhapMes thuoc LOI_KHAI_BAO, khong phai MesAuthError",
      issubclass(auth_plan.CanDangNhapMes, auth_plan.LOI_KHAI_BAO)
      and not issubclass(auth_plan.CanDangNhapMes, errors.MesAuthError))
for ly_do, mong in (("chup_api", True), ("doi_chieu_ky: thang 9", True), ("kiem_thu: b111", True),
                    ("eval", False), ("job tu dat", False), ("analyze", False)):
    try:
        with auth_plan.dich_vu(ly_do):
            ok = True
    except ValueError:
        ok = False
    check("7e dich_vu(%r) %s" % (ly_do, "duoc" if mong else "bi tu choi (ngoai LY_DO_DICH_VU)"), ok is mong)
check("7f moi phan tu LY_DO_DICH_VU ghi job nao dung",
      all(isinstance(v, str) and len(v) > 20 for v in auth_plan.LY_DO_DICH_VU.values()))

# ---------------------------------------------------------------- 8. quet tinh: doc token dich vu trong ma lop HTTP
# Ten env token dich vu chi duoc doc o cac file khai bao duoi day (ngoai le co ly do). app.py (moi cua HTTP) KHONG duoc.
CHO_PHEP = {
    "app/adapters/auth_plan.py": "nhan dien token dich vu o chot mang (khong gui)",
    "app/adapters/mes_token.py": "DICH_VU_TOKEN_ENV cho bo che bi mat",
    "app/adapters/mes_api_adapter.py": "token dich vu cua adapter, chi dung qua auth_plan.authorization (dich_vu)",
    "app/adapters/oee_service.py": "nhu tren",
    "app/adapters/wh_service.py": "nhu tren",
    "app/adapters/supply_service.py": "nhu tren",
    "app/admin_api.py": "_job_secrets: chi de CHE log job",
    "app/config.py": "nap cau hinh",
    "app/main.py": "nap cau hinh",
    "app/dw/chup_api.py": "job dem (dich_vu chup_api)",
    "app/dw/job_dem.py": "job dem",
}
TEN = set(mes_token.DICH_VU_TOKEN_ENV)
gap = []
for goc, _, files in os.walk(os.path.join(BACKEND, "app")):
    for f in files:
        if not f.endswith(".py"):
            continue
        p = os.path.join(goc, f)
        rel = os.path.relpath(p, BACKEND).replace(os.sep, "/")
        try:
            cay = ast.parse(open(p, encoding="utf-8").read())
        except SyntaxError:
            continue
        for nd in ast.walk(cay):
            if isinstance(nd, ast.Constant) and nd.value in TEN and rel not in CHO_PHEP:
                gap.append("%s:%d" % (rel, nd.lineno))
check("8 quet: ten env token dich vu chi o file khai bao (app.py / cua HTTP khong doc)", not gap, gap)

httpx.AsyncClient = _AsyncClientGoc
redis_cache.cache.get = _get_goc
redis_cache.cache.co_last_result = _co_goc
print("DAT=%d SAI=%d" % (DAT, SAI))
# B111-t1: run_all (_SCORE_RES) va test_run_all ca 17 chi doc dong ket qua chuan "DAT/HONG — n loi" -> dong
# "DAT=..SAI=.." o tren khong duoc nhan, bo bi tinh HONG du ma thoat 0 (tang 1 6a903c6c).
print("%s — %d loi / %d ca" % ("DAT" if not SAI else "HONG", SAI, DAT + SAI))
sys.exit(1 if SAI else 0)
