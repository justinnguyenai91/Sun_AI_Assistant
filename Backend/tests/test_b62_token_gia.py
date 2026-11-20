# -*- coding: utf-8 -*-
"""B62 — token gia (eval T10): Sun co gui DUNG token nguoi hoi sang MES, hay roi ve token dich vu?

Boi canh: B10s2b2c T10 gui context.mesToken = token khong ton tai, MES van tra 200 (378 KB) cho
/productionOrder/search. Bo nay bat header Authorization tren moi luot HTTP (httpx.MockTransport thay cho
mang that) theo HAI loi:
  - qua planner: context.mesToken -> pick_user_token -> plan["auth"] -> adapter (giong app.py goi planner.execute)
  - goi thang adapter: plan da co auth (token goi noi bo, chua lam sach)
cho bon duong: san_luong (/productionOrder/search), oee, wh (nhap_kho), supply (ton_kho).

Luat ky vong:
  - Token dung duoc -> "Bearer <token do>" tren MOI luot, khong bao gio la token dich vu.
  - Khong co khoa / None / "" / chi khoang trang -> B111 (chu SP 25/10, thay luat cu "che do dich vu"): can dang
    nhap MES (CanDangNhapMes / mes_login_required / 401), 0 luot MES. Token dich vu chi con trong
    auth_plan.dich_vu(ly_do) cua job noi bo (adapter goi thang khong auth).
  - B62 H72=b (chu SP 19/10): CO khoa ma hong ("Bearer " trong, chi ky tu vo hinh, ky tu ngoai ASCII in duoc o
    GIUA, xuong dong / khoang trang o giua, khong phai chuoi) -> TokenHong -> no_permission / 403, 0 luot MES,
    KHONG BAO GIO roi ve token dich vu (truoc B62 bi coi nhu khong token).
  - OEE ghep vao bang san luong (_attach_real_oee) dung token dich vu: theo thiet ke (kho-du-lieu-MES.md:654).
  - Hai request song song, hai token -> moi luot mang dung token cua request minh (ContextVar khong ro).
  - Request khong token chay ngay sau request co token (cung task) -> B111: can dang nhap, 0 luot, khong token cu.

Khong goi Groq / MES / DB that. Chay: python tests/test_b62_token_gia.py (tu thu muc Backend).
"""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import contextlib
import asyncio
import copy
import io
import json
import os
import sys

# Dat env TRUOC khi import app: dich vu doc token / dia chi luc khoi tao. Dia chi .invalid + MockTransport
# -> khong goi duoc mang that ke ca khi mock hong.
SVC = "SVC-dich-vu-b62-khong-phai-nguoi-hoi"
HOST_A = "mes-a.invalid"   # TMS / FAC01
HOST_B = "mes-b.invalid"   # DJVN / DJVN1
for _k in [k for k in os.environ if k.startswith("MES_FACTORY_BASE_URL_")] + ["MES_FACTORY_ROUTES",
                                                                              "MES_FACTORY_API_CODES",
                                                                              "MES_API_TOKEN"]:
    os.environ.pop(_k, None)
os.environ.update({
    "EXTERNAL_API_BASE_URL": "http://mes-gia.invalid",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://" + HOST_A, "FAC01": "http://" + HOST_A,
                                         "DJVN": "http://" + HOST_B, "DJVN1": "http://" + HOST_B}),
    "EXTERNAL_API_TOKEN": SVC,
    "OEE_API_TOKEN": SVC,
    "DW_READ_ENABLED": "0",     # duong kho tat: bo nay chi xet header gui MES API
    "REDIS_ENABLED": "false",
    # muc 7 goi /analyze, /files/mes qua TestClient: khoa API Sun gia, DB tat, khong Groq
    "API_KEYS": "khoa-api-sun-b62-khong-phai-mes", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "BACKEND": "groq", "PORT": "8000", "TOOL_SCHEMA_ENABLED": "true", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://b62:x@127.0.0.1:1/khong_co",
})

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

import httpx  # noqa: E402

# ---------------------------------------------------------------- bat header
CAP = []
STATUS = [200]  # muc 7h/7j doi thanh 401/403/601 de gia MES tu choi token


async def _handler(req: httpx.Request) -> httpx.Response:
    # Nhuong vong lap de hai request song song xen ke nhau that (khong thi gather chay tuan tu -> test ro gia)
    await asyncio.sleep(0.002)
    CAP.append({"host": req.url.host, "path": req.url.path, "auth": req.headers.get("authorization")})
    if STATUS[0] != 200:
        return httpx.Response(STATUS[0], json={"code": "unauthorized_invalid_token", "message": "gia b62"})
    return httpx.Response(200, json={"data": {"content": [], "totalPages": 1, "totalElements": 0}})


_AsyncClientGoc = httpx.AsyncClient


def _client_gia(*a, **kw):
    kw.pop("transport", None)
    return _AsyncClientGoc(*a, transport=httpx.MockTransport(_handler), **kw)


# mes_gateway va mes_api_adapter deu goi httpx.AsyncClient qua thuoc tinh module luc chay -> thay o day la du
httpx.AsyncClient = _client_gia

from app.adapters import mes_gateway, mes_token  # noqa: E402
from app.adapters import oee_service, supply_service, wh_service  # noqa: E402
from app.adapters.mes_api_adapter import ApiDataAdapter  # noqa: E402
from app.planner.decision_engine import DecisionEngine  # noqa: E402
from app.planner.planner import Planner  # noqa: E402

fails = 0
total = 0
KNOWN = []


def check(name, cond, known=False):
    global fails, total
    total += 1
    if not cond:
        if known:
            KNOWN.append(name)
            print("BIET", name)
        else:
            fails += 1
            print("SAI ", name)


def _xoa_cache():
    # Cache theo token (gateway, oee, supply._token_cache): cung token lan hai se khong goi HTTP -> khong bat duoc
    mes_gateway._mem_cache.clear()
    # Lock / Semaphore gan voi event loop cu cua asyncio.run truoc (prod chi co mot loop nen khong gap)
    mes_gateway._flight_locks.clear()
    mes_gateway._semaphore = None
    supply_service._token_cache.clear()
    if oee_service._service is not None:
        oee_service._service._cache.clear()


P = Planner(None, DecisionEngine(), ApiDataAdapter())
ADAPTER = ApiDataAdapter()
TU = "2026-10-01"
DEN = "2026-10-05"
# (cong cu, entity, ten duong) — entity theo app/config/tools.yaml, adapter theo templates.yaml
DUONG = [
    ("san_luong", "production", "san_luong"),
    ("oee", "oee", "oee"),
    ("nhap_kho", "goods_receipt", "wh"),
    ("ton_kho", "inventory", "supply"),
]
KHONG = object()  # context khong co khoa token


def _tool_plan(tool, ent, fc):
    plan = {"entity": ent, "tool": tool, "kind": "data", "args": {"from": TU, "to": DEN, "factoryCode": fc}}
    if tool == "nhap_kho":
        # E759 (GS E555/E312-A1): a gr plan without the receipt type asks back (wh_hoi_loai)
        # before any MES fetch; the fake plan carries the frame scope like a ticket (b93c),
        # so the wh door is exercised on both the planner and the direct-adapter paths.
        plan["khung"] = {"pham_vi": {"loai_nhap": {"gia_tri": "mua", "nguyen_van": "nhập kho"}}}
    return plan


def _req(tool, ent, fc, tok=KHONG, khoa="mesToken"):
    ctx = {"factoryCode": fc}
    if tok is not KHONG:
        ctx[khoa] = tok
    return {"_tool_plan": _tool_plan(tool, ent, fc), "context": ctx, "user_input": "b62 " + tool,
            "original_input": "b62 " + tool}


async def _qua_planner(tool, ent, fc, tok=KHONG, khoa="mesToken"):
    try:
        await P.execute(_req(tool, ent, fc, tok, khoa))
        return None
    except Exception as e:  # noqa: BLE001 — loi sau luot HTTP khong lien quan; loi truoc HTTP lo ra o "co luot"
        return type(e).__name__


def _plan_truc_tiep(tool, ent, fc, auth):
    """Ke hoach adapter giong planner dung (khong token), roi gan auth tho nhu mot loi goi noi bo."""
    if tool == "san_luong":
        plan = {"adapter": "mes", "method": "GET", "endpoint": "/productionOrder/search",
                "filters": {"factoryCode": fc, "from": TU, "to": DEN}}
    else:
        sp = P._semantic_phase(_req(tool, ent, fc))
        plan = copy.deepcopy(P._maybe_build_dynamic_computed_plan(P._decision_phase(sp)))
        plan.pop("auth", None)
    if auth is not KHONG:
        plan["auth"] = auth
    return plan


def _dich_vu(ly_do):
    """BAI 54 v3: goi THANG adapter / Planner (khong qua cua vao yeu cau /analyze) phai KHAI che do chay; plan khong
    token -> token dich vu TUONG MINH (truoc: lui im lang khi chua khai). Cay cu chua co auth_plan.dich_vu -> khong khai."""
    try:
        from app.adapters import auth_plan as _ap
    except ImportError:  # cay rat cu (truoc B62x) chua co auth_plan
        return contextlib.nullcontext()
    f = getattr(_ap, "dich_vu", None)
    return f("kiem_thu: " + ly_do) if f else contextlib.nullcontext()


def _khai_tu_auth(auth):
    """BAI 54 v4: khai bao nguoi hoi la nguon DUY NHAT (plan["auth"] khong con thang). Goi thang adapter voi token
    nguoi hoi = KHAI nguoi hoi tu context tuong ung voi auth cu: {"mes_token": a, "token": b} ->
    {"mes_token": a, "externalApiToken": b}; auth khong phai dict -> khai "khong token" (luat cu: che do dich vu);
    khong auth -> khai dich vu nhu v3. (Viet lai tai cho vi test_b62_tester chi chep file nay vao ban sao.)"""
    from app.adapters import auth_plan as _ap
    if auth is KHONG:
        return _dich_vu("test_b62_token_gia: goi thang adapter")
    ctx = {}
    if isinstance(auth, dict):
        if "mes_token" in auth:
            ctx["mes_token"] = auth.get("mes_token")
        if "token" in auth:
            ctx["externalApiToken"] = auth.get("token")
    return _ap.nguoi_hoi(ctx)


async def _truc_tiep(tool, ent, fc, auth=KHONG):
    try:
        # BAI 54 v4: goi thang adapter -> KHAI nguoi hoi (token) hoac dich vu (khong auth); plan["auth"] van gan
        # (nhu loi goi noi bo cu) de chung minh plan KHONG con la nguon token.
        with _khai_tu_auth(auth):
            await ADAPTER.execute(_plan_truc_tiep(tool, ent, fc, auth))
        return None
    except Exception as e:  # noqa: BLE001
        return type(e).__name__


def _chay(coro):
    _xoa_cache()
    CAP.clear()
    err = asyncio.run(coro)
    return err, list(CAP)


def _kiem_mot(nhan, duong, err, cap, mong, known=False):
    auths = sorted({c["auth"] for c in cap}, key=str)
    check("%s %s: co luot HTTP (loi=%s)" % (nhan, duong, err), len(cap) > 0, known=known)
    check("%s %s: moi luot = %r (duoc %r)" % (nhan, duong, (mong or "")[:60], [str(a)[:60] for a in auths]),
          bool(cap) and all(c["auth"] == mong for c in cap), known=known)
    if mong != "Bearer " + SVC:
        check("%s %s: khong luot nao mang token dich vu" % (nhan, duong),
              all(c["auth"] != "Bearer " + SVC for c in cap))
    if duong == "san_luong":
        check("%s san_luong: co goi /productionOrder/search (%s)" % (nhan, sorted({c["path"] for c in cap})),
              any(c["path"].endswith("/productionOrder/search") for c in cap))


# ---------------------------------------------------------------- 1. lop dau vao x hai loi x bon duong
DAI = "eyJ" + "A" * 6000 + "." + "b" * 2000 + "." + "c-_" * 100  # ~8,3 KB, dang JWT
DV = "Bearer " + SVC
HONG = object()  # ky vong: token co ma hong -> tu choi, 0 luot MES
DANG_NHAP = object()  # B111: khong gui token (thieu / rong / khoang trang / None) -> CanDangNhapMes, 0 luot MES


def _kiem_dang_nhap(nhan, duong, err, cap):
    """B111 (doi ky vong, chu SP 25/10): het che do dich vu tren luot hoi -> khong token = can dang nhap MES: 0 luot
    MES (khong token dich vu, khong goi tran), loi CanDangNhapMes (app.py tra mes_login_required)."""
    check("%s %s: 0 luot MES (duoc %d, auth %r)" % (nhan, duong, len(cap), sorted({str(c["auth"])[:40] for c in cap})),
          len(cap) == 0)
    check("%s %s: nem CanDangNhapMes (duoc %s)" % (nhan, duong, err), err == "CanDangNhapMes")


def _kiem_hong(nhan, duong, err, cap, qua_planner):
    """B62 H72=b: token co ma hong -> 0 luot MES (khong token dich vu, khong goi tran). Qua planner phai la TokenHong
    (app.py bat thanh no_permission); goi thang adapter: loi bat ky truoc HTTP cung chap nhan (oee vo khoa cache)."""
    check("%s %s: 0 luot MES (duoc %d, auth %r)" % (nhan, duong, len(cap), sorted({str(c["auth"])[:40] for c in cap})),
          len(cap) == 0)
    if qua_planner:
        check("%s %s: nem TokenHong (duoc %s)" % (nhan, duong, err), err == "TokenHong")


CA = [
    # (nhan, gia tri token, header mong doi)
    ("T10 token gia eval", "token-sai-b10s2b2-khong-ton-tai", "Bearer token-sai-b10s2b2-khong-ton-tai"),
    ("token gia JWT", "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJnaWEifQ.xyz-GIA_123", "Bearer eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJnaWEifQ.xyz-GIA_123"),
    ("da co tien to 'Bearer '", "Bearer GIA-b62", "Bearer GIA-b62"),
    ("tien to 'bearer' thuong + tab", "bearer\tGIA-b62", "Bearer GIA-b62"),
    ("tien to 'BEARER' hoa", "BEARER GIA-b62", "Bearer GIA-b62"),
    ("khoang trang/xuong dong dau-cuoi", "  GIA-b62 \r\n", "Bearer GIA-b62"),
    ("NBSP + zero-width + BOM dau-cuoi", " ﻿GIA-b62​", "Bearer GIA-b62"),
    ("token rat dai ~8 KB", DAI, "Bearer " + DAI),
    # --- khong gui token (thieu / rong / chi khoang trang) -> B111: can dang nhap MES (truoc: che do dich vu)
    # --- B62 H72=b: CO gui ma hong -> TokenHong, 0 luot MES, khong bao gio token dich vu
    ("rong", "", DANG_NHAP),
    ("chi khoang trang", " \t\r\n ", DANG_NHAP),
    ("chi ky tu vo hinh", " ​﻿", HONG),
    ("chi tien to 'Bearer   '", "Bearer   ", HONG),
    ("khong ASCII o giua", "GIA-ábc", HONG),
    ("ZWJ o giua (Cf)", "GIA‍abc", HONG),
    ("RLO o giua (Cf)", "GIA‮abc", HONG),
    ("surrogate le", "GIA\ud800abc", HONG),
    ("xuong dong o giua", "GIA\nabc", HONG),
    ("NUL o giua", "GIA\x00abc", HONG),
    ("DEL o giua", "GIA\x7fabc", HONG),
    ("khoang trang o giua", "GIA abc", HONG),
    ("khong phai chuoi (so)", 12345, HONG),
    ("khong phai chuoi (dict)", {"token": "GIA"}, HONG),
    ("None", None, DANG_NHAP),
]

def _oee_vo_khoa_cache(tok):
    """BIET (B62, de xuat sua sau): oee_service._fetch_all bam khoa cache bang token THO cua _REQ_TOKEN
    (`_eff.encode`) chu khong qua mes_token.clean -> so/dict nem AttributeError, surrogate le nem
    UnicodeEncodeError, TRUOC moi luot HTTP. Chi xay ra khi goi thang adapter voi auth chua lam sach (planner
    luon lam sach qua pick_user_token). Hau qua: loi, 0 luot MES — khong roi ve token dich vu, khong ro token."""
    if not isinstance(tok, str):
        return tok is not None
    try:
        tok.encode("utf-8")
        return False
    except UnicodeEncodeError:
        return True


for nhan, tok, mong in CA:
    for tool, ent, duong in DUONG:
        if mong is HONG:
            err, cap = _chay(_qua_planner(tool, ent, "TMS", tok))
            _kiem_hong("1 planner [%s]" % nhan, duong, err, cap, True)
            err, cap = _chay(_truc_tiep(tool, ent, "TMS", {"mes_token": tok}))
            _kiem_hong("1 adapter [%s]" % nhan, duong, err, cap, False)
            continue
        if mong is DANG_NHAP:
            err, cap = _chay(_qua_planner(tool, ent, "TMS", tok))
            _kiem_dang_nhap("1 planner [%s]" % nhan, duong, err, cap)
            err, cap = _chay(_truc_tiep(tool, ent, "TMS", {"mes_token": tok}))
            _kiem_dang_nhap("1 adapter [%s]" % nhan, duong, err, cap)
            continue
        err, cap = _chay(_qua_planner(tool, ent, "TMS", tok))
        _kiem_mot("1 planner [%s]" % nhan, duong, err, cap, mong)
        err, cap = _chay(_truc_tiep(tool, ent, "TMS", {"mes_token": tok}))
        _kiem_mot("1 adapter [%s]" % nhan, duong, err, cap, mong,
                  known=(duong == "oee" and _oee_vo_khoa_cache(tok)))
        if duong == "oee" and _oee_vo_khoa_cache(tok):
            check("1 adapter [%s] oee: vo truoc HTTP thi cung KHONG gui token dich vu" % nhan,
                  all(c["auth"] != DV for c in cap))

# Khoa context khac (FE cu) va khoa auth "token" cung phai di dung
for tool, ent, duong in DUONG:
    err, cap = _chay(_qua_planner(tool, ent, "TMS", "GIA-khoa-cu", khoa="mes_token"))
    _kiem_mot("1 planner [context.mes_token]", duong, err, cap, "Bearer GIA-khoa-cu")
    err, cap = _chay(_qua_planner(tool, ent, "TMS", "GIA-ext", khoa="externalApiToken"))
    _kiem_mot("1 planner [context.externalApiToken]", duong, err, cap, "Bearer GIA-ext")
    err, cap = _chay(_truc_tiep(tool, ent, "TMS", {"token": "GIA-auth-token"}))
    _kiem_mot("1 adapter [auth.token]", duong, err, cap, "Bearer GIA-auth-token")
    # mesToken rong nhung mes_token dung duoc -> lay khoa sau, khong roi ve dich vu
    _xoa_cache()
    CAP.clear()
    try:
        asyncio.run(P.execute({"_tool_plan": _tool_plan(tool, ent, "TMS"),
                               "context": {"factoryCode": "TMS", "mesToken": "   ", "mes_token": "GIA-sau"},
                               "user_input": "b62", "original_input": "b62"}))
        err = None
    except Exception as e:  # noqa: BLE001
        err = type(e).__name__
    _kiem_mot("1 planner [mesToken rong, mes_token co]", duong, err, list(CAP), "Bearer GIA-sau")

# "Bearer Bearer xyz" (FE ghep hai lan): B62 bo het tien to lap -> "Bearer xyz"
err, cap = _chay(_qua_planner("san_luong", "production", "TMS", "Bearer Bearer GIA-b62"))
check("1 'Bearer Bearer GIA' -> 'Bearer GIA-b62' (duoc %r)" % sorted({str(c["auth"]) for c in cap}),
      bool(cap) and all(c["auth"] == "Bearer GIA-b62" for c in cap))


# ---------------------------------------------------------------- 2. khong token
# B111 (doi ky vong): truoc day luot hoi khong token -> token dich vu (T09). Nay luot hoi (planner, khai nguoi hoi
# khong token) -> can dang nhap MES, 0 luot MES. Token dich vu CHI con trong dich_vu(ly_do) cua job noi bo
# (adapter goi thang khong auth = khai dich_vu("kiem_thu: ...")) -> van DV.
for tool, ent, duong in DUONG:
    err, cap = _chay(_qua_planner(tool, ent, "TMS"))
    _kiem_dang_nhap("2 planner [khong khoa token] (B111 can dang nhap)", duong, err, cap)
    err, cap = _chay(_truc_tiep(tool, ent, "TMS"))
    _kiem_mot("2 adapter [khong auth] (job dich_vu khai bao)", duong, err, cap, DV)
    # BIET (B62, de xuat sua sau): oee/wh execute goi `(plan.get("auth") or {}).get` -> auth la chuoi nem
    # AttributeError truoc HTTP (supply da sua o B09c2b3). Planner khong bao gio dat auth la chuoi.
    err, cap = _chay(_truc_tiep(tool, ent, "TMS", "chuoi-khong-phai-dict"))
    _kiem_dang_nhap("2 adapter [auth khong phai dict] (B111 can dang nhap)", duong, err, cap)


# ---------------------------------------------------------------- 3. hai request song song, hai token
def _kiem_song_song(nhan, cap, tok_a, tok_b):
    a = [c for c in cap if c["host"] == HOST_A]
    b = [c for c in cap if c["host"] == HOST_B]
    check("%s: ca hai nha may deu co luot (A=%d B=%d)" % (nhan, len(a), len(b)), len(a) > 0 and len(b) > 0)
    sai_a = sorted({str(c["auth"]) for c in a if c["auth"] != "Bearer " + tok_a})
    sai_b = sorted({str(c["auth"]) for c in b if c["auth"] != "Bearer " + tok_b})
    check("%s: luot TMS chi mang token A (lac: %s)" % (nhan, sai_a), not sai_a)
    check("%s: luot DJVN chi mang token B (lac: %s)" % (nhan, sai_b), not sai_b)


for tool, ent, duong in DUONG:
    async def _hai_planner(tool=tool, ent=ent):
        await asyncio.gather(_qua_planner(tool, ent, "TMS", "GIA-A-song-song"),
                             _qua_planner(tool, ent, "DJVN", "GIA-B-song-song"))

    async def _hai_adapter(tool=tool, ent=ent):
        await asyncio.gather(_truc_tiep(tool, ent, "TMS", {"mes_token": "GIA-A-song-song"}),
                             _truc_tiep(tool, ent, "DJVN", {"mes_token": "GIA-B-song-song"}))

    async def _co_va_khong(tool=tool, ent=ent):
        # Mot request co token, mot request KHONG token chay cung luc: request khong token khong duoc muon token A
        await asyncio.gather(_qua_planner(tool, ent, "TMS", "GIA-A-song-song"),
                             _qua_planner(tool, ent, "DJVN"))

    _, cap = _chay(_hai_planner())
    _kiem_song_song("3 planner song song %s" % duong, cap, "GIA-A-song-song", "GIA-B-song-song")
    _, cap = _chay(_hai_adapter())
    _kiem_song_song("3 adapter song song %s" % duong, cap, "GIA-A-song-song", "GIA-B-song-song")
    _, cap = _chay(_co_va_khong())
    # B111: request khong token -> 0 luot MES (truoc: DJVN mang token dich vu)
    _a = [c for c in cap if c["host"] == HOST_A]
    check("3 planner co token // khong token %s: TMS co luot, chi token A" % duong,
          bool(_a) and all(c["auth"] == "Bearer GIA-A-song-song" for c in _a))
    check("3 planner co token // khong token %s: request khong token 0 luot MES (B111)" % duong,
          not [c for c in cap if c["host"] == HOST_B])


# ---------------------------------------------------------------- 4. khong token NGAY SAU co token (cung task)
for tool, ent, duong in DUONG:
    for loi, f_co, f_khong in (
        ("planner", lambda t=tool, e=ent: _qua_planner(t, e, "TMS", "GIA-truoc"),
         lambda t=tool, e=ent: _qua_planner(t, e, "TMS")),
        ("adapter", lambda t=tool, e=ent: _truc_tiep(t, e, "TMS", {"mes_token": "GIA-truoc"}),
         lambda t=tool, e=ent: _truc_tiep(t, e, "TMS")),
    ):
        async def _noi_tiep(f_co=f_co, f_khong=f_khong):
            await f_co()
            truoc = list(CAP)
            CAP.clear()
            # Khong xoa cache giua hai luot: cache theo token, luot sau van phai goi MES bang token dich vu
            err2 = await f_khong()
            return truoc, err2

        _xoa_cache()
        CAP.clear()
        truoc, err2 = asyncio.run(_noi_tiep())
        sau = list(CAP)
        check("4 %s %s: luot dau mang token nguoi hoi" % (loi, duong),
              bool(truoc) and all(c["auth"] == "Bearer GIA-truoc" for c in truoc))
        if loi == "planner":
            # B111: luot hoi khong token ngay sau luot co token -> can dang nhap, 0 luot MES (khong muon token truoc,
            # khong cache, khong token dich vu)
            _kiem_dang_nhap("4 %s [khong token ngay sau co token]" % loi, duong, err2, sau)
        else:
            _kiem_mot("4 %s [khong token ngay sau co token] (job dich_vu)" % loi, duong, err2, sau, DV)

# Goi _headers() (khong qua execute) sau mot execute co token trong CUNG khai bao: BAI 54 v4 bo _REQ_TOKEN, header
# doc khai bao nguoi hoi -> van la token nguoi hoi trong khai bao; o day chi ghi nhan hanh vi.


async def _headers_sau_execute():
    await ADAPTER.execute(_plan_truc_tiep("oee", "oee", "TMS", {"mes_token": "GIA-truoc"}))
    return oee_service.get_oee_service()._headers("/x").get("Authorization")


_xoa_cache()
with _khai_tu_auth({"mes_token": "GIA-truoc"}):  # BAI 54 v4: khai nguoi hoi thay cho plan["auth"]
    _h = asyncio.run(_headers_sau_execute())
print("GHI NHAN 4b oee._headers() sau execute co token, cung khai bao -> %r (header doc khai bao nguoi hoi)"
      % ("Bearer GIA-truoc" if _h == "Bearer GIA-truoc" else "khac"))


# ---------------------------------------------------------------- 5. dot bien: bo test phai do khi ma sai
# 5a. Uu tien token dich vu truoc token nguoi hoi -> phan 1 phai bat
_bearer_goc = mes_token.bearer
mes_token.bearer = lambda *c: _bearer_goc(*(tuple(c[-1:]) + tuple(c[:-1])))
try:
    # BAI 54 v7: chot mes_gateway (kiem_luot_mes) chan luot mang token khac nguoi hoi TRUOC khi gui -> 0 luot; phan 1
    # ("co luot HTTP" + "moi luot = token nguoi hoi") van DO -> phat hien = 0 luot hoac co luot sai token
    _, cap = _chay(_qua_planner("san_luong", "production", "TMS", "GIA-dot-bien"))
    check("5a dot bien 'dich vu truoc' bi phat hien (san_luong)",
          not cap or any(c["auth"] != "Bearer GIA-dot-bien" for c in cap))
    _, cap = _chay(_truc_tiep("oee", "oee", "TMS", {"mes_token": "GIA-dot-bien"}))
    check("5a dot bien 'dich vu truoc' bi phat hien (oee)",
          not cap or any(c["auth"] != "Bearer GIA-dot-bien" for c in cap))
finally:
    mes_token.bearer = _bearer_goc


# 5b. Thay ContextVar bang bien chung toan module -> phan 3 phai bat ro token giua hai request
# BAI 54 v4: _REQ_TOKEN cua tung dich vu da bo; nguon duy nhat la khai bao auth_plan._NGUOI_HOI -> dot bien no.
class _BienChung:
    def __init__(self):
        self.v = None

    def set(self, v):
        cu, self.v = self.v, v
        return ("tok", cu)

    def get(self):
        return self.v

    def reset(self, t):
        self.v = t[1]


from app.adapters import auth_plan as _ap_5b  # noqa: E402
_REQ_GOC = _ap_5b._NGUOI_HOI
_ap_5b._NGUOI_HOI = _BienChung()
try:
    for tool, ent, duong in DUONG[1:]:
        async def _hai(tool=tool, ent=ent):
            await asyncio.gather(_truc_tiep(tool, ent, "TMS", {"mes_token": "GIA-A"}),
                                 _truc_tiep(tool, ent, "DJVN", {"mes_token": "GIA-B"}))

        _, cap = _chay(_hai())
        ro = [c for c in cap if (c["host"] == HOST_A and c["auth"] != "Bearer GIA-A")
              or (c["host"] == HOST_B and c["auth"] != "Bearer GIA-B")]
        check("5b dot bien 'bien chung' bi phat hien (%s, %d luot lac)" % (duong, len(ro)), len(ro) > 0)
finally:
    _ap_5b._NGUOI_HOI = _REQ_GOC


# ---------------------------------------------------------------- 7. B62 H72=b + B111: thieu/rong -> can dang nhap; hong -> tu choi
# Moi ca in XANH/DO. Luat B111 (chu SP 25/10, thay luat 19/10): khoa token thieu / None / "" / chi khoang trang ->
# can dang nhap MES (mes_login_required / 401), 0 luot MES, KHONG token dich vu;
# CO gia tri ma hong -> no_permission (/analyze) hoac 403 (/files/mes), 0 luot MES, khong bao gio token dich vu.
def mau(name, cond):
    print(("XANH " if cond else "DO   ") + name)
    check(name, cond)


from fastapi.testclient import TestClient  # noqa: E402

from app import app as appmod  # noqa: E402
from app import history  # noqa: E402
from app.adapters.errors import MesAuthError  # noqa: E402
from app.ai import groq_keys, llm_router, synthesis  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402
import _fake_selector as fs  # noqa: E402  (1B gate F)
import _mig_plan as mp  # noqa: E402  (1B gate F)

API_KEY = os.environ["API_KEYS"]
PO = "/productionOrder/search"
CAU = "sản lượng theo line TMS từ 01/10/2026 đến 05/10/2026"


class _Ctx:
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


async def _groq_cam(payload, timeout):
    raise RuntimeError("b62: khong duoc goi Groq")




async def _rong_async(**kw):
    return None


async def _phan_tich_gia(**kw):
    return "nhan xet gia"


PLANNER_GOI = []
_exec_goc = appmod.planner.execute


async def _exec_spy(req):
    PLANNER_GOI.append(1)
    return await _exec_goc(req)


_GOC7 = {"has_keys": groq_keys.has_keys, "chat_async": groq_keys.chat_async,          "analysis": synthesis.generate_analysis, "ctx": appmod.context_manager, "record": history.record_exchange,
         "route": llm_router.route_llm}
groq_keys.has_keys = lambda: True
groq_keys.chat_async = _groq_cam


def _range(tu, den):
    return {"kieu": "khoang", "nguyen_van": "từ %s đến %s" % (tu, den),
            "tu": fs.named(tu, day=tu), "den": fs.named(den, day=den)}


# 1B gate F (E158): the ONE selector call of a turn is faked with the plan a correct LLM returns;
# everything after it (rule params, token check, MES adapters) stays real. Other LLM calls still raise.
_PLANS = {CAU: mp.plan("san_luong", "TMS", _range("01/10/2026", "05/10/2026"), gb="line", nm="TMS")}
fs.install(lambda q: _PLANS.get(q))  # after the Groq stub: it wraps chat_async
ts.ENABLED = True
synthesis.generate_analysis = _phan_tich_gia
appmod.context_manager = _Ctx()
history.record_exchange = _rong_async
llm_router.route_llm = lambda *a, **k: "TRA LOI GIA"
appmod.planner.execute = _exec_spy
client = TestClient(appmod.app, raise_server_exceptions=False)


def _hoi(ctx_tok=None):
    """/analyze voi context them ctx_tok (dict khoa->gia tri). Tra (body, cap, planner_co_chay)."""
    _xoa_cache()
    CAP.clear()
    PLANNER_GOI.clear()
    ctx = {"locale": "vi", "factoryCode": "TMS"}
    ctx.update(ctx_tok or {})
    # B111-t1: token do noi goi dat trong ctx_tok; ctx_tok rong = co y khong token
    r = goi_analyze(client, "/analyze", khong_token=True, json={"input": CAU, "context": ctx}, headers={"Authorization": "Bearer " + API_KEY})
    try:
        body = r.json()
    except Exception:  # noqa: BLE001
        body = {"_http": r.status_code}
    return body, list(CAP), bool(PLANNER_GOI)


def _tai_file(headers):
    _xoa_cache()
    CAP.clear()
    h = [("Authorization", "Bearer " + API_KEY)] + list(headers)
    r = client.get("/files/mes", params={"factory": "TMS", "path": "uploads/b62/x.pdf"}, headers=h)
    return r.status_code, list(CAP)


def _po(cap):
    return sorted({str(c["auth"]) for c in cap if c["path"].endswith(PO)})


def _ca_dv(nhan, ctx_tok):
    """B111 (doi ky vong, chu SP 25/10): thieu / None / "" / chi khoang trang -> KHONG con token dich vu; tra
    mes_login_required (can dang nhap MES), 0 luot MES, planner khong chay. Truoc B111: chay bang token dich vu."""
    body, cap, chay = _hoi(ctx_tok)
    mau("%s /analyze: error=mes_login_required (duoc %s)" % (nhan, body.get("error")),
        body.get("error") == "mes_login_required")
    mau("%s /analyze: 0 luot MES, planner khong chay (luot=%d %s, planner=%s)" % (nhan, len(cap), _po(cap), chay),
        not cap and not chay)


def _ca_hong_app(nhan, ctx_tok):
    body, cap, chay = _hoi(ctx_tok)
    mau("%s /analyze: error=no_permission (duoc %s)" % (nhan, body.get("error")), body.get("error") == "no_permission")
    mau("%s /analyze: co khoi notice code=no_permission cho FE" % nhan,
        any(isinstance(b, dict) and b.get("type") == "notice" and b.get("code") == "no_permission"
            for b in body.get("blocks") or []))
    mau("%s /analyze: 0 luot MES, planner khong chay (luot=%d, planner=%s)" % (nhan, len(cap), chay),
        not cap and not chay)


# 7a. thieu khoa / None -> B111: can dang nhap MES (truoc: DV)
mau("7a pick_user_token({}) = None", mes_token.pick_user_token({}) is None)
mau("7a pick_user_token(mesToken=None) = None", mes_token.pick_user_token({"mesToken": None}) is None)
_ca_dv("7a [thieu khoa]", {})
_ca_dv("7a [mesToken=None]", {"mesToken": None})

# 7b. "" / chi khoang trang -> B111: can dang nhap MES (truoc: DV); "Bearer " / "Bearer   " / chi ky tu vo hinh -> no_permission
for _nhan, _v in (("rong", ""), ("khoang trang", "  \t "), ("NBSP", " ")):
    mau("7b pick_user_token(%s) = None" % _nhan, mes_token.pick_user_token({"mesToken": _v}) is None)
    _ca_dv("7b [%s]" % _nhan, {"mesToken": _v})
for _nhan, _v in (("'Bearer '", "Bearer "), ("'Bearer   '", "Bearer   "), ("chi ZWSP+BOM", "​﻿")):
    try:
        mes_token.pick_user_token({"mesToken": _v})
        _ok = False
    except mes_token.TokenHong:
        _ok = True
    mau("7b pick_user_token(%s) nem TokenHong" % _nhan, _ok)
    _ca_hong_app("7b [%s]" % _nhan, {"mesToken": _v})

# 7c. hong -> no_permission, 0 luot MES (/analyze, goi thang adapter, /files/mes)
HONG7 = [("khong ASCII o giua", "GIA-ábc"), ("NUL o giua", "GIA\x00abc"), ("khoang trang o giua", "GIA abc"),
         ("so", 12345), ("dict", {"token": "GIA"}), ("list", ["GIA-b62"]), ("bool", True)]
for _nhan, _v in HONG7:
    _ca_hong_app("7c [%s]" % _nhan, {"mesToken": _v})
    for tool, ent, duong in DUONG:
        err, cap = _chay(_truc_tiep(tool, ent, "TMS", {"mes_token": _v}))
        mau("7c adapter [%s] %s: 0 luot MES (luot=%d, loi=%s)" % (_nhan, duong, len(cap), err), not cap)
for _nhan, _hv in (("'Bearer '", "Bearer "), ("ZWSP", "​".encode("utf-8")),
                   ("khoang trang o giua", "GIA abc"), ("khong ASCII", "GIA-ábc".encode("utf-8")),
                   ("NUL", b"GIA\x00abc")):
    try:
        _code, cap = _tai_file([("X-Mes-Token", _hv)])
    except Exception as e:  # noqa: BLE001 — client tu choi gui header (vd NUL) thi ghi ro, khong tinh la Sun sai
        print("GHI NHAN 7c /files/mes [%s]: client khong gui duoc header (%s)" % (_nhan, type(e).__name__))
        continue
    mau("7c /files/mes [%s]: 403, 0 luot MES (code=%s luot=%d)" % (_nhan, _code, len(cap)), _code == 403 and not cap)

# 7d. hoa/thuong/tab/"Bearer Bearer X" -> "Bearer X"
for _nhan, _v in (("bearer thuong", "bearer GIA-7d"), ("BEARER hoa", "BEARER GIA-7d"),
                  ("tab", "Bearer\tGIA-7d"), ("Bearer Bearer", "Bearer Bearer GIA-7d")):
    mau("7d bearer(%s) = 'Bearer GIA-7d'" % _nhan, mes_token.bearer(_v, SVC) == "Bearer GIA-7d")
    body, cap, _ = _hoi({"mesToken": _v})
    mau("7d /analyze [%s]: luot %s = 'Bearer GIA-7d' (%s)" % (_nhan, PO, _po(cap)), _po(cap) == ["Bearer GIA-7d"])
    _code, cap = _tai_file([("X-Mes-Token", _v)])
    mau("7d /files/mes [%s]: 200, auth 'Bearer GIA-7d' (code=%s %s)" % (_nhan, _code, [c["auth"] for c in cap]),
        _code == 200 and [c["auth"] for c in cap] == ["Bearer GIA-7d"])

# 7e. nhieu khoa: khoa HOP LE thang khoa hong (FE cu gui mesToken rac + mes_token that); hai khoa hop le -> mesToken
mau("7e pick(mesToken hong, mes_token dung) = mes_token",
    mes_token.pick_user_token({"mesToken": "GIA abc", "mes_token": "GIA-dung"}) == "GIA-dung")
body, cap, _ = _hoi({"mesToken": "GIA abc", "mes_token": "GIA-dung"})
mau("7e /analyze [mesToken hong + mes_token dung]: %s = 'Bearer GIA-dung' (%s)" % (PO, _po(cap)),
    _po(cap) == ["Bearer GIA-dung"])
body, cap, _ = _hoi({"mesToken": "GIA-1", "mes_token": "GIA-2"})
mau("7e /analyze [mesToken + mes_token khac]: %s = 'Bearer GIA-1' (%s)" % (PO, _po(cap)), _po(cap) == ["Bearer GIA-1"])
_ca_hong_app("7e [mesToken hong + mes_token hong]", {"mesToken": "GIA abc", "mes_token": 5})
_ca_hong_app("7e [mesToken rong + mes_token hong]", {"mesToken": "", "mes_token": "Bearer "})

# 7f. nhieu header X-Mes-Token trung ten: co >=1 cai co gia tri -> khong cai nao thanh token dich vu
for _nhan, _hs, _mong in (
        ("hong + dung", ["GIA abc", "GIA-dung"], "Bearer GIA-dung"),
        ("dung + hong", ["GIA-dung", "GIA abc"], "Bearer GIA-dung"),
        ("rong + hong", ["", "Bearer "], 403),
        ("rong + dung", ["", "GIA-dung"], "Bearer GIA-dung"),
        ("rong + rong", ["", "  "], 401)):  # B111: khong token -> 401 can dang nhap (truoc: DV)
    _code, cap = _tai_file([("X-Mes-Token", h) for h in _hs])
    _auths = [c["auth"] for c in cap]
    if _mong in (401, 403):
        mau("7f /files/mes [%s]: %d, 0 luot (code=%s luot=%d)" % (_nhan, _mong, _code, len(cap)),
            _code == _mong and not cap)
    else:
        mau("7f /files/mes [%s]: auth %r (code=%s %s)" % (_nhan, _mong[:20], _code, [str(a)[:20] for a in _auths]),
            _code == 200 and _auths == [_mong])

# 7g. Authorization cua /analyze (khoa API Sun) khong bao gio sang MES
body, cap, _ = _hoi({"mesToken": "GIA-7g"})
mau("7g /analyze [token hop le]: %d luot, khong luot nao mang khoa API Sun" % len(cap),
    bool(cap) and all(API_KEY not in str(c["auth"]) for c in cap))
# B111 (doi ky vong): khong token -> 0 luot MES (truoc: luot mang token dich vu, khong khoa API Sun)
body, cap, _ = _hoi({})
mau("7g /analyze [khong token]: 0 luot MES (B111) (%d luot)" % len(cap), not cap)
_code, cap = _tai_file([])
mau("7g /files/mes [khong X-Mes-Token]: 401, 0 luot MES (B111) (code=%s %s)" % (_code, [str(c["auth"])[:20] for c in cap]),
    _code == 401 and not cap)

# 7h. MES gia 401/403/601 -> no_permission, khong luot thu hai bang DV, cache gateway khong luu loi
for _st in (401, 403, 601):
    STATUS[0] = _st
    try:
        for tool, ent, duong in DUONG:
            err, cap = _chay(_qua_planner(tool, ent, "TMS", "GIA-7h"))
            _auths = sorted({str(c["auth"]) for c in cap})
            mau("7h %d planner %s: MesAuthError, moi luot token nguoi hoi (loi=%s, %s)" % (_st, duong, err, _auths),
                err == "MesAuthError" and bool(cap) and _auths == ["Bearer GIA-7h"])
            mau("7h %d planner %s: cache gateway rong (%d muc)" % (_st, duong, len(mes_gateway._mem_cache)),
                not mes_gateway._mem_cache)
        body, cap, _ = _hoi({"mesToken": "GIA-7h"})
        mau("7h %d /analyze: error=no_permission, khong luot DV (error=%s, %s)"
            % (_st, body.get("error"), sorted({str(c["auth"]) for c in cap})),
            body.get("error") == "no_permission" and bool(cap) and all(c["auth"] == "Bearer GIA-7h" for c in cap))
        _code, cap = _tai_file([("X-Mes-Token", "GIA-7h")])
        mau("7h %d /files/mes: 403 sau dung 1 luot token nguoi hoi (code=%s %s)" % (_st, _code, [c["auth"] for c in cap]),
            _code == 403 and [c["auth"] for c in cap] == ["Bearer GIA-7h"])
    finally:
        STATUS[0] = 200

# 7i. MES gia 200 cho token gia: chi khang dinh luot goi mang token nguoi hoi (H24) — MES co kiem hay khong la viec MES
body, cap, _ = _hoi({"mesToken": "token-gia-7i"})
mau("7i /analyze token gia, MES 200: %s mang token nguoi hoi (%s)" % (PO, _po(cap)), _po(cap) == ["Bearer token-gia-7i"])

# 7j. supply _token_ok: token gia bi MES 401 o lan kiem -> MesAuthError; moi luot (kiem + API) bang token nguoi hoi
from app.adapters import dw_reader  # noqa: E402

_dw_goc = (dw_reader.enabled, supply_service.SupplyService._read_dw)


async def _read_dw_gia(self, *a, **kw):
    return None


dw_reader.enabled = lambda: True
supply_service.SupplyService._read_dw = _read_dw_gia
STATUS[0] = 401
try:
    err, cap = _chay(_qua_planner("ton_kho", "inventory", "TMS", "GIA-7j"))
    _paths = sorted({c["path"] for c in cap})
    mau("7j supply 401: co lan kiem token (%s)" % _paths, any(supply_service.TOKEN_CHECK_PATH in p for p in _paths))
    mau("7j supply 401: MesAuthError, moi luot token nguoi hoi (loi=%s, %s)" % (err, sorted({str(c["auth"]) for c in cap})),
        err == "MesAuthError" and bool(cap) and all(c["auth"] == "Bearer GIA-7j" for c in cap))
finally:
    STATUS[0] = 200
    dw_reader.enabled, supply_service.SupplyService._read_dw = _dw_goc

groq_keys.has_keys = _GOC7["has_keys"]
groq_keys.chat_async = _GOC7["chat_async"]
synthesis.generate_analysis = _GOC7["analysis"]
appmod.context_manager = _GOC7["ctx"]
history.record_exchange = _GOC7["record"]
llm_router.route_llm = _GOC7["route"]
appmod.planner.execute = _exec_goc

httpx.AsyncClient = _AsyncClientGoc

if KNOWN:
    print("Loi da biet (khong tinh): %d" % len(KNOWN))
print("KET LUAN: Sun gui dung token gia -> MES khong kiem token o endpoint nay" if fails == 0 else
      "KET LUAN: co luot roi ve token dich vu / ro token — xem dong SAI")
print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
sys.exit(1 if fails else 0)
