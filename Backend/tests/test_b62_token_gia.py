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
  - Khong co token / token rong / chi khoang trang / token hong (ky tu ngoai ASCII in duoc o GIUA, xuong dong
    o giua, khong phai chuoi) -> CHE DO DICH VU theo thiet ke (B10f vong 3, mes_token.clean): coi nhu khong
    co token, gui token dich vu. Ghi ro de chu SP thay; khong phai ro token.
  - Hai request song song, hai token -> moi luot mang dung token cua request minh (ContextVar khong ro).
  - Request khong token chay ngay sau request co token (cung task) -> token dich vu, khong mang token cu.

Khong goi Groq / MES / DB that. Chay: python tests/test_b62_token_gia.py (tu thu muc Backend).
"""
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
})

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

import httpx  # noqa: E402

# ---------------------------------------------------------------- bat header
CAP = []


async def _handler(req: httpx.Request) -> httpx.Response:
    # Nhuong vong lap de hai request song song xen ke nhau that (khong thi gather chay tuan tu -> test ro gia)
    await asyncio.sleep(0.002)
    CAP.append({"host": req.url.host, "path": req.url.path, "auth": req.headers.get("authorization")})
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
from app.planner.semantic_resolver import SemanticResolver  # noqa: E402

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


P = Planner(SemanticResolver(), DecisionEngine(), ApiDataAdapter())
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
    return {"entity": ent, "tool": tool, "kind": "data", "args": {"from": TU, "to": DEN, "factoryCode": fc}}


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


async def _truc_tiep(tool, ent, fc, auth=KHONG):
    try:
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
    # --- che do dich vu THEO THIET KE: khong dung duoc = khong co token (mes_token.clean)
    ("rong", "", DV),
    ("chi khoang trang", " \t\r\n ", DV),
    ("chi ky tu vo hinh", " ​﻿", DV),
    ("chi tien to 'Bearer   '", "Bearer   ", DV),
    ("khong ASCII o giua", "GIA-ábc", DV),
    ("ZWJ o giua (Cf)", "GIA‍abc", DV),
    ("RLO o giua (Cf)", "GIA‮abc", DV),
    ("surrogate le", "GIA\ud800abc", DV),
    ("xuong dong o giua", "GIA\nabc", DV),
    ("NUL o giua", "GIA\x00abc", DV),
    ("DEL o giua", "GIA\x7fabc", DV),
    ("khoang trang o giua", "GIA abc", DV),
    ("khong phai chuoi (so)", 12345, DV),
    ("khong phai chuoi (dict)", {"token": "GIA"}, DV),
    ("None", None, DV),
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

# "Bearer Bearer xyz" (FE ghep hai lan): hien thanh token hong -> dich vu. Ghi nhan nhu test_b10f_pha3, khong chan.
err, cap = _chay(_qua_planner("san_luong", "production", "TMS", "Bearer Bearer GIA-b62"))
check("1 'Bearer Bearer GIA' -> 'Bearer GIA-b62' (duoc %r)" % sorted({str(c["auth"]) for c in cap}),
      bool(cap) and all(c["auth"] == "Bearer GIA-b62" for c in cap), known=True)


# ---------------------------------------------------------------- 2. khong token = che do dich vu (T09)
# Thiet ke: MES goi Sun khong kem token -> Sun chay bang token dich vu (EXTERNAL_API_TOKEN / OEE_API_TOKEN).
for tool, ent, duong in DUONG:
    err, cap = _chay(_qua_planner(tool, ent, "TMS"))
    _kiem_mot("2 planner [khong khoa token] (che do dich vu)", duong, err, cap, DV)
    err, cap = _chay(_truc_tiep(tool, ent, "TMS"))
    _kiem_mot("2 adapter [khong auth] (che do dich vu)", duong, err, cap, DV)
    # BIET (B62, de xuat sua sau): oee/wh execute goi `(plan.get("auth") or {}).get` -> auth la chuoi nem
    # AttributeError truoc HTTP (supply da sua o B09c2b3). Planner khong bao gio dat auth la chuoi.
    err, cap = _chay(_truc_tiep(tool, ent, "TMS", "chuoi-khong-phai-dict"))
    _kiem_mot("2 adapter [auth khong phai dict] (che do dich vu)", duong, err, cap, DV,
              known=duong in ("oee", "wh"))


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
    _kiem_song_song("3 planner co token // khong token %s" % duong, cap, "GIA-A-song-song", SVC)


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
        _kiem_mot("4 %s [khong token ngay sau co token]" % loi, duong, err2, sau, DV)

# Goi _headers() (khong qua execute) sau mot execute co token trong CUNG task: ContextVar con giu token cu.
# Ca 3 dich vu dat lai _REQ_TOKEN o dau moi execute nen duong that khong dinh; o day chi ghi nhan hanh vi.


async def _headers_sau_execute():
    await ADAPTER.execute(_plan_truc_tiep("oee", "oee", "TMS", {"mes_token": "GIA-truoc"}))
    return oee_service.get_oee_service()._headers("/x").get("Authorization")


_xoa_cache()
_h = asyncio.run(_headers_sau_execute())
print("GHI NHAN 4b oee._headers() sau execute co token, cung task -> %r (ContextVar khong reset sau execute;"
      " execute ke tiep dat lai)" % ("Bearer GIA-truoc" if _h == "Bearer GIA-truoc" else "khac"))


# ---------------------------------------------------------------- 5. dot bien: bo test phai do khi ma sai
# 5a. Uu tien token dich vu truoc token nguoi hoi -> phan 1 phai bat
_bearer_goc = mes_token.bearer
mes_token.bearer = lambda *c: _bearer_goc(*(tuple(c[-1:]) + tuple(c[:-1])))
try:
    _, cap = _chay(_qua_planner("san_luong", "production", "TMS", "GIA-dot-bien"))
    check("5a dot bien 'dich vu truoc' bi phat hien (san_luong)",
          bool(cap) and any(c["auth"] != "Bearer GIA-dot-bien" for c in cap))
    _, cap = _chay(_truc_tiep("oee", "oee", "TMS", {"mes_token": "GIA-dot-bien"}))
    check("5a dot bien 'dich vu truoc' bi phat hien (oee)",
          bool(cap) and any(c["auth"] != "Bearer GIA-dot-bien" for c in cap))
finally:
    mes_token.bearer = _bearer_goc


# 5b. Thay ContextVar bang bien chung toan module -> phan 3 phai bat ro token giua hai request
class _BienChung:
    def __init__(self):
        self.v = None

    def set(self, v):
        self.v = v

    def get(self):
        return self.v

    def reset(self, _t):
        pass


_REQ_GOC = (oee_service._REQ_TOKEN, wh_service._REQ_TOKEN, supply_service._REQ_TOKEN)
oee_service._REQ_TOKEN, wh_service._REQ_TOKEN, supply_service._REQ_TOKEN = _BienChung(), _BienChung(), _BienChung()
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
    oee_service._REQ_TOKEN, wh_service._REQ_TOKEN, supply_service._REQ_TOKEN = _REQ_GOC

httpx.AsyncClient = _AsyncClientGoc

if KNOWN:
    print("Loi da biet (khong tinh): %d" % len(KNOWN))
print("KET LUAN: Sun gui dung token gia -> MES khong kiem token o endpoint nay" if fails == 0 else
      "KET LUAN: co luot roi ve token dich vu / ro token — xem dong SAI")
print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
sys.exit(1 if fails else 0)
