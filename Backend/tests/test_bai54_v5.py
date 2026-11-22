# -*- coding: utf-8 -*-
"""BAI 54 vong 5 (CODER): loi khai bao (chua khai / tron quyen / token HONG) noi len o MOI luong phu; gia tri dan xuat
(header, khoa cache, nhanh re, kiem rong) chi lay tu token_nguoi_hoi(); tham so token chi con la KENH KIEM.

  A  hinh dang: LOI_KHAI_BAO co TokenHong; token_tu_plan / co_token_hong da xoa; token_nguoi_hoi / token_va_hong khong
     tham so; 7 ham trung gian khong con tham so token; helper header (che / doc / bo rong).
  S  noi len: lich_hom_nay (bao_loi True/False) x 3 kieu hong; _attach_real_oee TMS/DJVN/FAC01; duong kho
     (_dw_checked) token hong -> TokenHong 0 luot; nha_may_co_quyen; app._nhip_cho_bang; /analyze nhanh _kiem_ma_go.
  C  cache: _token_ok("TMS", "   ") khai A roi khai B -> khong lay ket qua cua A; _QUYEN_AM theo nguoi da khai.
  R  ratchet AST = BAO DONG SOM (v5c): bat nhanh hinh thuong gap; BAO DAM la quet dong tests/test_bai54_quet_dong.py.
     R1 hang Authorization/Bearer (ca chuoi ghep), R2 import ten token + danh tu bearer / import *, R3 danh tu
     pick_user_token, R4 except quanh loi goi TOI DUOC loi khai bao (do thi goi AST) + danh tu suppress /
     return_exceptions, R6 MOT ham anh xa loi khai bao -> phan hoi (noi khac chi re-raise; danh tu TokenHong / ham
     chung), R5 tham so token chi lam kenh kiem; helper test khong doc frame.
  E  e2e /analyze vi/en/ko x TMS/DJVN: token A -> moi luot A; token hong -> no_permission, 0 luot.
KHAI TUONG MINH (nguoi_hoi / dich_vu), khong doc frame. 0 Groq, 0 MES that, 0 DB.
Chay: cd Backend && ../.venv/bin/python tests/test_bai54_v5.py
"""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import ast
import asyncio
import copy
import inspect
import io
import json
import os
import sys
from datetime import date, datetime

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
CAY = os.environ.get("BAI54V5_CAY") or BACKEND

A = "NGUOIA-gia-b54v5-q1w2e3r4t5"
B = "NGUOIB-gia-b54v5-y6u7i8o9p0"
SVC = "DICHVU-gia-b54v5-a9s8d7f6g5"
for _k in [k for k in os.environ if k.startswith("MES_FACTORY_BASE_URL_")] + [
        "MES_FACTORY_ROUTES", "MES_FACTORY_API_CODES", "MES_API_TOKEN", "EXTERNAL_API_FEATURE_CODE",
        "EXTERNAL_API_PREFIX", "MES_MAX_CONCURRENCY"]:
    os.environ.pop(_k, None)
os.environ.update({
    "EXTERNAL_API_BASE_URL": "http://mes-gia.invalid",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://mes-a.invalid", "FAC01": "http://mes-a.invalid",
                                         "DJVN": "http://mes-b.invalid", "DJVN1": "http://mes-b.invalid"}),
    "EXTERNAL_API_TOKEN": SVC, "OEE_API_TOKEN": SVC, "DW_READ_ENABLED": "0", "REDIS_ENABLED": "false",
    "API_KEYS": "khoa-api-sun-b54v5", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "BACKEND": "groq", "PORT": "8000", "TOOL_SCHEMA_ENABLED": "true", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://b54v5:x@127.0.0.1:1/khong_co", "EXTERNAL_API_RETRIES": "1",
    "PROD_TABLE_REAL_OEE": "true",
})
sys.path.insert(0, CAY)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

import httpx  # noqa: E402

fails = 0
total = 0


def check(name, cond, info=None):
    global fails, total
    total += 1
    if cond:
        print("ok  ", name)
    else:
        fails += 1
        print("SAI ", name, "" if info is None else "| %s" % (str(info)[:1500],))


CAP = []
TRA_LOI = {"data": {"content": [{"itemCode": "X", "qty": 1}], "totalPages": 1, "totalElements": 1}}


async def _handler(req):
    CAP.append({"host": req.url.host, "path": req.url.path, "auth": req.headers.get("authorization")})
    return httpx.Response(200, json=TRA_LOI)


_Goc = httpx.AsyncClient
httpx.AsyncClient = lambda *a, **kw: _Goc(*a, **{**{k: v for k, v in kw.items() if k != "transport"},
                                                 "transport": httpx.MockTransport(_handler)})

from app.adapters import auth_plan, dw_reader, mes_gateway, mes_token, oee_service, supply_service  # noqa: E402
from app.adapters.mes_api_adapter import ApiDataAdapter  # noqa: E402

CK = auth_plan.ChuaKhaiNguoiHoi
TRON = auth_plan.TronNguoiHoi
HONG = mes_token.TokenHong
BA, BB, BS = "Bearer " + A, "Bearer " + B, "Bearer " + SVC
# Ba kieu token hong ma gan_nguoi_hoi khai "hong": khoang trang giua, ky tu vo hinh, ky tu dieu khien
HONG_DS = ("a b", "x​y", "\x00z")


def reset():
    CAP.clear()
    mes_gateway._mem_cache.clear()
    mes_gateway._flight_locks.clear()
    mes_gateway._semaphore = None
    supply_service._token_cache.clear()
    if oee_service._service is not None:
        oee_service._service._cache.clear()


def auths():
    return [c["auth"] for c in CAP]


def chay(coro_fn, khai):
    """khai: ("chua",) | ("yeu_cau", ctx) | ("dich_vu",) — TUONG MINH."""
    async def _g():
        if khai[0] == "chua":
            return await coro_fn()
        if khai[0] == "dich_vu":
            with auth_plan.dich_vu("kiem_thu: test_bai54_v5"):
                return await coro_fn()
        with auth_plan.nguoi_hoi(khai[1]):
            return await coro_fn()
    try:
        return asyncio.run(_g()), None
    except Exception as e:  # noqa: BLE001
        return None, e


# ======================================================================= A. hinh dang
# B111: + CanDangNhapMes (luot hoi khong token -> can dang nhap MES, cung duong loi khai bao, khong nuot)
check("A LOI_KHAI_BAO = (ChuaKhai, TronNguoiHoi, TokenHong, CanDangNhapMes)",
      set(auth_plan.LOI_KHAI_BAO) == {CK, TRON, HONG, auth_plan.CanDangNhapMes}, auth_plan.LOI_KHAI_BAO)
for ten in ("token_tu_plan", "co_token_hong"):
    check("A auth_plan.%s da xoa (nuot TokenHong -> lui im lang ve API)" % ten, not hasattr(auth_plan, ten))
for ten in ("token_nguoi_hoi", "token_va_hong"):
    ps = list(inspect.signature(getattr(auth_plan, ten)).parameters)
    check("A auth_plan.%s khong tham so (plan / sach khong phai nguon)" % ten, ps == [], ps)

from app import app as appmod  # noqa: E402
from app import ca_nhan  # noqa: E402
from app.adapters import dem_serial_service  # noqa: E402
from app.planner import thuc_the  # noqa: E402

TRUNG_GIAN = (("app._nha_may_co_quyen", appmod._nha_may_co_quyen), ("app._kiem_ma_go", appmod._kiem_ma_go),
              ("app._phep_tinh_cho_bang", appmod._phep_tinh_cho_bang), ("app._nhip_cho_bang", appmod._nhip_cho_bang),
              ("dem_serial.giai_may", dem_serial_service.giai_may), ("ca_nhan.xu_ly_khai_bao", ca_nhan.xu_ly_khai_bao),
              ("thuc_the.nha_may_co_quyen", thuc_the.nha_may_co_quyen))
for ten, fn in TRUNG_GIAN:
    ps = list(inspect.signature(fn).parameters)
    check("A %s khong con tham so token (ai hoi = khai bao)" % ten, "token" not in ps, ps)

ch = getattr(auth_plan, "che_header", None)
dh = getattr(auth_plan, "doc_header", None)
br = getattr(auth_plan, "bo_header_rong", None)
check("A auth_plan co che_header / doc_header / bo_header_rong", all(callable(x) for x in (ch, dh, br)))
if all(callable(x) for x in (ch, dh, br)):
    check("A che_header che Authorization (moi kieu chu), giu khoa khac",
          ch({"Authorization": BA, "Accept": "x"}) == {"Authorization": "Bearer ***", "Accept": "x"}
          and ch({"authorization": BA}) == {"authorization": "Bearer ***"} and ch({"Authorization": ""}) == {"Authorization": ""}
          and ch(None) == {})
    check("A doc_header doc ca 'Authorization' lan 'authorization'; khong co -> ''",
          dh({"Authorization": BA}) == BA and dh({"authorization": BB}) == BB and dh({}) == "" and dh(None) == "")
    h1, h2 = {"Authorization": "Bearer ", "Accept": "x"}, {"Authorization": BA}
    check("A bo_header_rong: 'Bearer ' -> xoa + True; co token -> giu + False",
          br(h1) is True and h1 == {"Accept": "x"} and br(h2) is False and h2 == {"Authorization": BA})

# ======================================================================= S. noi len
from app.planner.decision_engine import DecisionEngine  # noqa: E402
from app.planner.planner import Planner  # noqa: E402

sv_oee = oee_service.get_oee_service()
for hong in HONG_DS:
    for bl in (True, False):
        reset()
        r, e = chay(lambda bl=bl: sv_oee.lich_hom_nay("TMS", date(2026, 10, 5), bao_loi=bl), ("yeu_cau", {"mesToken": hong}))
        check("S lich_hom_nay bao_loi=%s khai hong %r -> TokenHong, 0 luot (khong doi thanh {'_loi': 'token'})"
              % (bl, hong[:3]), isinstance(e, HONG) and not CAP, (r, repr(e)))

P = Planner(None, DecisionEngine(), ApiDataAdapter())
TU, DEN = "2026-10-01", "2026-10-05"
for fc in ("TMS", "DJVN", "FAC01"):
    reset()
    r, e = chay(lambda fc=fc: P._attach_real_oee({"data": [{"line": "L01", "actual": 5}]},
                                                 {"entity": "production", "raw_query": "san luong",
                                                  "filters": {"factoryCode": fc, "from": TU, "to": DEN}}),
                ("yeu_cau", {"mesToken": "a b"}))
    check("S _attach_real_oee %s khai hong -> TokenHong noi len, 0 luot (LOI-1 cua tester v4)" % fc,
          isinstance(e, HONG) and not CAP, (type(r).__name__, repr(e)))

# Duong kho: dw bat, token hong -> TokenHong, 0 luot (truoc v5: token_tu_plan nuot -> lui ve API im lang)
s_sup = supply_service.get_supply_service()
_en_goc = dw_reader.enabled
dw_reader.enabled = lambda: True
try:
    for hong in HONG_DS:
        reset()
        r, e = chay(lambda: s_sup._dw_checked({}, "TMS", "2026-09"), ("yeu_cau", {"mesToken": hong}))
        check("S duong kho _dw_checked khai hong %r -> TokenHong, 0 luot API" % hong[:3],
              isinstance(e, HONG) and not CAP, (r, repr(e), auths()))
    reset()
    r, e = chay(lambda: s_sup._dw_checked({}, "TMS", "2026-09"), ("chua",))
    check("S duong kho _dw_checked chua khai -> ChuaKhai, 0 luot", isinstance(e, CK) and not CAP, (r, repr(e)))
    reset()
    r, e = chay(lambda: s_sup._dw_checked({}, "TMS", "2026-09"), ("yeu_cau", {}))
    # B111: khong token -> CanDangNhapMes noi len (truoc B111: None = ve duong API bang token dich vu)
    check("S duong kho _dw_checked khai khong token -> CanDangNhapMes, 0 luot (B111)",
          r is None and isinstance(e, auth_plan.CanDangNhapMes) and not CAP, (r, repr(e)))
finally:
    dw_reader.enabled = _en_goc

# nha_may_co_quyen: ai hoi = khai bao (khong tham so token)
_tok_goc = supply_service.SupplyService._token_ok
GOI_TOK = []


async def _tok_ghi(self, factory, token, month):
    GOI_TOK.append((factory, token))
    return False


supply_service.SupplyService._token_ok = _tok_ghi
try:
    thuc_the._QUYEN_AM.clear()
    GOI_TOK.clear()
    r, e = chay(lambda: thuc_the.nha_may_co_quyen("TMS", {}), ("yeu_cau", {"mesToken": A}))
    check("S nha_may_co_quyen khai A -> kiem bang A (moi luot)", e is None and GOI_TOK and all(t == A for _, t in GOI_TOK),
          (repr(e), GOI_TOK))
    for khai, ky in ((("chua",), CK), (("yeu_cau", {"mesToken": "a b"}), HONG)):
        GOI_TOK.clear()
        r, e = chay(lambda: thuc_the.nha_may_co_quyen("TMS", {}), khai)
        check("S nha_may_co_quyen khai %s -> %s noi len, 0 lan kiem" % (khai[0], ky.__name__),
              isinstance(e, ky) and not GOI_TOK, (r, repr(e), GOI_TOK))
    for khai in (("yeu_cau", {}), ("dich_vu",)):
        GOI_TOK.clear()
        r, e = chay(lambda: thuc_the.nha_may_co_quyen("TMS", {}), khai)
        check("S nha_may_co_quyen khai %s (khong token nguoi hoi) -> [] , 0 lan kiem" % khai[0],
              r == [] and e is None and not GOI_TOK, (r, repr(e)))
    # C: _QUYEN_AM nho ket qua am cua A; khai B phai kiem lai bang B (khoa = nguoi da khai)
    thuc_the._QUYEN_AM.clear()
    GOI_TOK.clear()
    chay(lambda: thuc_the.nha_may_co_quyen("TMS", {}), ("yeu_cau", {"mesToken": A}))
    GOI_TOK.clear()
    r, e = chay(lambda: thuc_the.nha_may_co_quyen("TMS", {}), ("yeu_cau", {"mesToken": B}))
    check("C _QUYEN_AM: am cua A khong chan B (B duoc kiem bang B)", e is None and GOI_TOK
          and all(t == B for _, t in GOI_TOK), (repr(e), GOI_TOK))
finally:
    supply_service.SupplyService._token_ok = _tok_goc
    thuc_the._QUYEN_AM.clear()

# app._nhip_cho_bang: lich ca nem loi khai bao -> noi len (truoc v5 `except Exception` doi thanh "bo nhip")
from app.dw import gio_vn  # noqa: E402

_bg = gio_vn.bay_gio
_moc = datetime(2026, 9, 10, 10, 0, tzinfo=gio_vn.VN)
gio_vn.bay_gio = lambda now=None: _bg(now if now is not None else _moc)
try:
    rows = [{"lineCode": "SA01", "totalPlanQty": 2000, "totalActualQty": 500}]
    nguon = {"factory": "FAC01", "from": "2026-09-10", "to": "2026-09-10", "entity": "production"}
    for loi in (CK(), TRON("x"), HONG()):
        sv = oee_service.OeeService()

        async def _f(factory, path, params, token=None, loi=loi):
            raise loi
        sv._fetch_all = _f
        _g_goc = oee_service.get_oee_service
        oee_service.get_oee_service = lambda sv=sv: sv
        try:
            r, e = chay(lambda: appmod._nhip_cho_bang(rows, nguon), ("yeu_cau", {"mesToken": A}))
        finally:
            oee_service.get_oee_service = _g_goc
        check("S app._nhip_cho_bang lich nem %s -> noi len (khong 'bo nhip')" % type(loi).__name__,
              isinstance(e, type(loi)), (r, repr(e)))
finally:
    gio_vn.bay_gio = _bg

# _token_ok: khoa cache theo NGUOI DA KHAI, khong theo tham so (tham so "   " rong -> bo qua o authorization)
reset()
chay(lambda: s_sup._token_ok("TMS", "   ", "2026-09"), ("yeu_cau", {"mesToken": A}))
n_a = list(auths())
CAP.clear()
r, e = chay(lambda: s_sup._token_ok("TMS", "   ", "2026-09"), ("yeu_cau", {"mesToken": B}))
check("C _token_ok('   ') khai A roi khai B -> B goi MES bang B (khong an cache cua A)",
      n_a == [BA] and auths() == [BB] and e is None, (n_a, auths(), r, repr(e)))
reset()
r, e = chay(lambda: s_sup._token_ok("TMS", "   ", "2026-09"), ("yeu_cau", {}))
# B111: khong token -> CanDangNhapMes noi len (truoc B111: False) - van 0 luot, khong chung minh quyen
check("C _token_ok khai khong token -> CanDangNhapMes, 0 luot (B111)",
      r is None and isinstance(e, auth_plan.CanDangNhapMes) and not CAP, (r, repr(e), auths()))
reset()
chay(lambda: s_sup._token_ok("TMS", A, "2026-09"), ("yeu_cau", {"mesToken": A}))
CAP.clear()
r, e = chay(lambda: s_sup._token_ok("TMS", A, "2026-09"), ("yeu_cau", {"mesToken": A}))
check("C _token_ok khai A lan 2 -> cache hit cua A (0 luot)", r is True and not CAP, (r, repr(e), auths()))

# ======================================================================= R. ratchet AST
APNAMES = {"auth_plan", "_ap", "_auth_plan", "_auth_plan_nh"}


def _ten(f):
    return f.attr if isinstance(f, ast.Attribute) else (f.id if isinstance(f, ast.Name) else None)


# BAI 54 v5c: R1-R6 la BAO DONG SOM (bat nhanh hinh thuong gap), KHONG phai bao dam. Bao dam "loi khai bao -> MOT ham
# chung" la QUET DONG (tests/test_bai54_quet_dong.py: boc tai chinh ham doc khai bao, tiem loi vao tung lan doc tren
# /analyze that). Luat chu khong the du: cung mot hanh vi viet duoc bang vo so hinh. Vi vay o day chi chan theo DANH TU
# (thu khong co ly do xuat hien trong app/), khong them luat theo hinh goi gian tiep.
def _chuoi(n):
    """Gap chuoi hang: 'a'+'b', f'..{x}..', 'a%s' % x. Phan khong biet -> '\\x00'. Khong phai chuoi -> None."""
    if isinstance(n, ast.Constant):
        return n.value if isinstance(n.value, str) else None
    if isinstance(n, ast.JoinedStr):
        return "".join(v.value if isinstance(v, ast.Constant) and isinstance(v.value, str) else "\x00"
                       for v in n.values)
    if isinstance(n, ast.BinOp) and isinstance(n.op, ast.Add):
        a, b = _chuoi(n.left), _chuoi(n.right)
        if a is None and b is None:
            return None
        return (a if a is not None else "\x00") + (b if b is not None else "\x00")
    if isinstance(n, ast.BinOp) and isinstance(n.op, ast.Mod):
        a = _chuoi(n.left)
        return None if a is None else a + "\x00"
    return None


def _chuoi_ghep(tree):
    """(node, chuoi) cho moi chuoi GHEP (BinOp / f-string) co phan hang: ghep chuoi la cach lach ten / hang."""
    for n in ast.walk(tree):
        if isinstance(n, (ast.BinOp, ast.JoinedStr)):
            s = _chuoi(n)
            if s is not None and s.strip("\x00"):
                yield n, s


def _danh_tu(tree):
    """(node, ten) cho moi lan NHAC ten trong ma: Name, Attribute (tru self./cls. - thuoc tinh rieng cua lop), alias
    import (ten goc va ten moi), hang chuoi lam doi so loi goi (getattr(m, 'x')), chuoi ghep gap duoc."""
    for n in ast.walk(tree):
        if isinstance(n, ast.Name):
            yield n, n.id
        elif isinstance(n, ast.Attribute) and not (isinstance(n.value, ast.Name) and n.value.id in ("self", "cls")):
            yield n, n.attr
        elif isinstance(n, ast.alias):
            yield n, n.name.rsplit(".", 1)[-1]
            if n.asname:
                yield n, n.asname
        elif isinstance(n, ast.Call):
            for a in list(n.args) + [k.value for k in n.keywords]:
                if isinstance(a, ast.Constant) and isinstance(a.value, str):
                    yield a, a.value
    for n, s in _chuoi_ghep(tree):
        yield n, s


def _ham_cua(tree):
    """id(node) -> ten ham / lop trong cung (ast.walk di ngoai truoc nen ghi de dan vao trong)."""
    out = {}
    for fn in ast.walk(tree):
        if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            for n in ast.walk(fn):
                out[id(n)] = fn.name
    return out


def doc_cay(cay):
    out = {}
    for dp, _, fs in os.walk(os.path.join(cay, "app")):
        for f in fs:
            if f.endswith(".py"):
                p = os.path.join(dp, f)
                out[os.path.relpath(p, cay).replace(os.sep, "/")] = open(p, encoding="utf-8").read()
    return out


# R1: hang "Authorization" / "Bearer ..." ngoai auth_plan.py. Hinh duy nhat duoc phep: khoa dict / dich gan "Authorization"
# ma gia tri la loi goi thang auth_plan.authorization(...). Ngoai le CO TEN (khong phai header MES cua yeu cau / la
# chinh luat lam token): xem tung dong.
NGOAI_LE_R1 = {
    ("app/adapters/mes_token.py", "bearer"),          # ham dung chuoi "Bearer x" duy nhat (auth_plan goi)
    ("app/adapters/mes_token.py", "<module>"),        # _SECRET_KEYS: ten khoa can che trong log
    ("app/ai/groq_keys.py", "_headers"),              # khoa Groq (LLM), khong phai MES
    ("app/dw/chup_api.py", "config"),                 # CLI chup kho, token dich vu env, khong chay trong backend
    ("app/app.py", "mes_file"),                       # /files/mes: luat rieng B62 H72=b (X-Mes-Token)
    ("app/security.py", "require_bearer"),            # khoa API cua Sun (cong vao), khong phai MES
    ("app/admin_api.py", "_require_admin"),           # khoa admin cua Sun
    ("app/admin_api.py", "_job_secrets"),             # che bi mat job admin
}


def _la_auth_call(v):
    return (isinstance(v, ast.Call) and isinstance(v.func, ast.Attribute) and v.func.attr == "authorization"
            and isinstance(v.func.value, ast.Name) and v.func.value.id in APNAMES)


def r1(nguon):
    sai = []
    for rel, src in nguon.items():
        if rel == "app/adapters/auth_plan.py":
            continue
        t = ast.parse(src)
        hc = _ham_cua(t)
        cho = set()
        for n in ast.walk(t):
            if isinstance(n, ast.Dict):
                for k, v in zip(n.keys, n.values):
                    if isinstance(k, ast.Constant) and k.value == "Authorization" and _la_auth_call(v):
                        cho.add(id(k))
            if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Subscript):
                s = n.targets[0].slice
                if isinstance(s, ast.Constant) and s.value == "Authorization" and _la_auth_call(n.value):
                    cho.add(id(s))
        for n in ast.walk(t):
            if (rel, hc.get(id(n), "<module>")) in NGOAI_LE_R1:
                continue
            if isinstance(n, ast.Constant) and isinstance(n.value, (str, bytes)) and id(n) not in cho:
                v = (n.value.decode("latin-1") if isinstance(n.value, bytes) else n.value).casefold()
                if v == "authorization" or v.startswith("bearer "):
                    sai.append("%s:%d %r" % (rel, n.lineno, n.value[:20]))
            if isinstance(n, ast.keyword) and n.arg and n.arg.casefold() == "authorization":
                sai.append("%s:%d kw authorization" % (rel, n.value.lineno))
        # v5c: chuoi GHEP ('Auth' + 'orization', 'Bearer' + ' ' + t) cung la hang do - khong co hinh ghep nao duoc phep
        for n, s in _chuoi_ghep(t):
            if (rel, hc.get(id(n), "<module>")) in NGOAI_LE_R1:
                continue
            v = s.casefold()
            if v == "authorization" or v.startswith("bearer "):
                sai.append("%s:%d chuoi ghep %r" % (rel, n.lineno, s[:20]))
    return sai


# R2: khong import ten dung / chon token (bearer, authorization, pick_user_token, chon_token) — ke ca doi ten (as)
CAM_IMPORT = {"bearer", "authorization", "pick_user_token", "chon_token"}


def r2(nguon):
    # v5c: them DANH TU - `import *` o moi file app/ (keo moi ten vao ma khong nhin thay duoc); ten `bearer` duoi moi
    # dang (mt.bearer, mes_token.bearer, getattr(m, 'bear' + 'er'), bien bearer) ngoai mes_token / auth_plan /
    # app.mes_file. Thuoc tinh rieng self.bearer (mes_api_adapter: token dich vu) khong phai ham dung header.
    sai = []
    for rel, src in nguon.items():
        t = ast.parse(src)
        for n in ast.walk(t):
            if isinstance(n, ast.ImportFrom) and any(a.name == "*" for a in n.names):
                sai.append("%s:%d from %s import *" % (rel, n.lineno, n.module))
        if rel in ("app/adapters/auth_plan.py", "app/adapters/mes_token.py"):
            continue
        for n in ast.walk(t):
            if isinstance(n, ast.ImportFrom):
                for a in n.names:
                    if a.name in CAM_IMPORT and not (rel == "app/app.py" and a.name == "pick_user_token"
                                                     and _trong_mes_file(src, n)):
                        sai.append("%s:%d from %s import %s" % (rel, n.lineno, n.module, a.name))
        hc = _ham_cua(t)
        for n, ten in _danh_tu(t):
            if ten == "bearer" and (rel, hc.get(id(n))) != ("app/app.py", "mes_file"):
                sai.append("%s:%d ten bearer" % (rel, getattr(n, "lineno", 0)))
    return sai


def _trong_mes_file(src, node):
    t = ast.parse(src)
    for fn in ast.walk(t):
        if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)) and fn.name == "mes_file":
            if fn.lineno <= node.lineno <= (fn.end_lineno or fn.lineno):
                return True
    return False


# R3: pick_user_token / chon_token chi duoc goi o auth_plan.py, mes_token.py, app.py::mes_file
# B111: + app.py::export_last_result (/export/last-result.csv: endpoint khac /analyze, token tu header X-Mes-Token nhu
# /files/mes, hop dong 401 khong token / 403 token hong; khai nguoi_hoi roi doc qua get_last_result -> auth_plan quyet)
CUA_HEADER_MES = {("app/app.py", "mes_file"), ("app/app.py", "export_last_result")}


def r3(nguon):
    sai = []
    for rel, src in nguon.items():
        if rel in ("app/adapters/auth_plan.py", "app/adapters/mes_token.py"):
            continue
        t = ast.parse(src)
        hc = _ham_cua(t)
        # v5c: DANH TU, khong chi loi goi - nhac ten (getattr(m, 'pick_user_token'), bien, alias) cung la dung luat chon
        for n, ten in _danh_tu(t):
            if ten in ("pick_user_token", "chon_token", "_pick_user_token"):
                if (rel, hc.get(id(n))) not in CUA_HEADER_MES:
                    sai.append("%s:%d %s %s" % (rel, getattr(n, "lineno", 0), hc.get(id(n)), ten))
    return sai


# R4 (MOT luat, KHONG theo ten - BAI 54 v5b): moi except bat duoc lop cha cua loi khai bao (Exception / BaseException /
# tran / RuntimeError / ValueError / MesAuthError) ma than try GOI TOI DUOC ham nem loi khai bao phai: co `except
# LOI_KHAI_BAO` dung TRUOC, hoac re-raise tran, hoac lenh re dau tien la `isinstance(e, LOI_KHAI_BAO)`.
# "Goi toi duoc" = do thi goi AST tren toan app/: hat giong = ham `raise` ChuaKhaiNguoiHoi / TronNguoiHoi / TokenHong;
# canh = loi goi giai duoc (ten trong module, import ke ca tuong doi / trong ham, self./cls., module.f, lop -> __init__,
# ham truyen lam doi so). Loi goi tren doi tuong KHONG biet kieu (x.f()) noi toi MOI method ten f trong app/ (xap xi
# TREN: thua chu khong sot). Vong 5 lan truyen theo ten "moi dinh nghia cung ten deu goi" -> `execute` (ten chung)
# khong lan -> sot planner.py:1454 / app.py:4198.
# Ngoai le CO TEN duy nhat: planner._warm (tac vu nen, khong co nguoi nhan loi) - cat khoi do thi (create_task(_warm())
# khong chay _warm tai cho).
LOP_KHAI = {"ChuaKhaiNguoiHoi", "TronNguoiHoi", "TokenHong", "CanDangNhapMes"}  # B111: + CanDangNhapMes
RONG = {"Exception", "BaseException", "RuntimeError", "ValueError", "MesAuthError", "_MAE", "<bare>"}
NGOAI_LE_R4 = {("app/planner/planner.py", "_warm")}


def _mod(rel):
    m = rel[:-3].replace("/", ".")
    return m[:-9] if m.endswith(".__init__") else m


class _Mod:
    def __init__(self, rel, tree):
        self.rel, self.tree, self.ten = rel, tree, _mod(rel)
        self.tren, self.lop, self.long, self.nhap = {}, {}, {}, {}
        self.gan = {t.id for n in tree.body if isinstance(n, (ast.Assign, ast.AnnAssign))
                    for t in (n.targets if isinstance(n, ast.Assign) else [n.target]) if isinstance(t, ast.Name)}
        for n in tree.body:
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                self.tren[n.name] = n
            elif isinstance(n, ast.ClassDef):
                self.lop[n.name] = {b.name: b for b in n.body if isinstance(b, (ast.FunctionDef, ast.AsyncFunctionDef))}
        for fn in ast.walk(tree):
            if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                for c in ast.walk(fn):
                    if c is not fn and isinstance(c, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        self.long.setdefault(c.name, []).append(c)
        goi = self.ten if rel.endswith("__init__.py") else self.ten.rpartition(".")[0]
        for n in ast.walk(tree):
            if isinstance(n, ast.Import):
                for a in n.names:
                    self.nhap[a.asname or a.name.split(".")[0]] = ("mod", a.name if a.asname else a.name.split(".")[0])
            elif isinstance(n, ast.ImportFrom):
                base = n.module or ""
                if n.level:
                    p = goi.split(".")
                    p = p[:len(p) - (n.level - 1)] if n.level > 1 else p
                    base = ".".join(p + ([n.module] if n.module else []))
                for a in n.names:
                    self.nhap[a.asname or a.name] = ("sym", base, a.name)


def do_thi_khai(nguon):
    """-> (mods, dich(m, lop, node) -> [ham dich], tap id ham toi duoc loi khai bao, lop chua cua moi ham)."""
    mods = {}
    for rel, src in nguon.items():
        if rel.startswith("app/") and rel.endswith(".py"):
            mods[_mod(rel)] = _Mod(rel, ast.parse(src))
    moi_method, chu, tat_ca = {}, {}, {}
    for m in mods.values():
        for lop in m.lop.values():
            for k, v in lop.items():
                moi_method.setdefault(k, []).append(v)
        for n in m.tree.body:
            if isinstance(n, ast.ClassDef):
                for c in ast.walk(n):
                    if isinstance(c, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        chu.setdefault(id(c), (m, n.name))
        for c in ast.walk(m.tree):
            if isinstance(c, (ast.FunctionDef, ast.AsyncFunctionDef)):
                chu.setdefault(id(c), (m, None))
                tat_ca[id(c)] = c

    def sym(modname, ten, seen=()):
        m = mods.get(modname)
        if m is None or modname in seen:
            return []
        if ten in m.tren:
            return [m.tren[ten]]
        if ten in m.lop:
            return [v for k, v in m.lop[ten].items() if k in ("__init__", "__call__")]
        x = m.nhap.get(ten)
        if x and x[0] == "sym":
            return sym(x[1], x[2], seen + (modname,))
        return []

    def la_mod(m, ten):
        x = m.nhap.get(ten)
        if not x or ten in m.gan:  # bien cap module trung ten alias (planner = PlannerClass(...)) -> khong phai module
            return None
        full = x[1] if x[0] == "mod" else x[1] + "." + x[2]
        return full if full in mods else None

    def giai(m, lop, f, chinh_xac=False):
        if isinstance(f, ast.Name):
            if f.id in m.long:
                return list(m.long[f.id])
            if f.id in m.tren:
                return [m.tren[f.id]]
            if f.id in m.lop:
                return [v for k, v in m.lop[f.id].items() if k in ("__init__", "__call__")]
            x = m.nhap.get(f.id)
            return sym(x[1], x[2]) if x and x[0] == "sym" else []
        if isinstance(f, ast.Attribute):
            v = f.value
            if isinstance(v, ast.Name):
                if v.id in ("self", "cls") and lop and f.attr in m.lop.get(lop, {}):
                    return [m.lop[lop][f.attr]]
                mm = la_mod(m, v.id)
                if mm and sym(mm, f.attr):
                    return sym(mm, f.attr)
                if v.id in m.lop and f.attr in m.lop[v.id]:
                    return [m.lop[v.id][f.attr]]
            if chinh_xac:
                return []
            return list(moi_method.get(f.attr, []))
        return []

    def dich(m, lop, node):
        out = []
        for c in ast.walk(node):
            if isinstance(c, ast.Call):
                out += giai(m, lop, c.func)
                for a in list(c.args) + [k.value for k in c.keywords]:
                    if isinstance(a, (ast.Name, ast.Attribute)):
                        out += giai(m, lop, a, chinh_xac=True)
        return out
    cat = {k for k, c in tat_ca.items() if (chu[k][0].rel, c.name) in NGOAI_LE_R4}
    canh = {k: {id(x) for x in dich(chu[k][0], chu[k][1], c)} - cat for k, c in tat_ca.items() if k not in cat}
    toi = set()
    for k in canh:
        for r in ast.walk(tat_ca[k]):
            if isinstance(r, ast.Raise) and r.exc is not None:
                e = r.exc.func if isinstance(r.exc, ast.Call) else r.exc
                if _ten(e) in LOP_KHAI:
                    toi.add(k)
    while True:
        moi = {k for k, v in canh.items() if k not in toi and v & toi}
        if not moi:
            break
        toi |= moi
    return mods, dich, toi, chu


def _loai(h):
    if h.type is None:
        return {"<bare>"}
    ts = h.type.elts if isinstance(h.type, ast.Tuple) else [h.type]
    return {_ten(x) for x in ts}


def _re_raise(h):
    return any(isinstance(s, ast.Raise) and s.exc is None for s in h.body)


def r4(nguon):
    mods, dich, toi, chu = do_thi_khai(nguon)

    def hop_le(h):
        if _nhanh_khai_sai(h):  # v5c: nhanh isinstance(e, LOI_KHAI_BAO) tra loi khac = chu thu hai, du cuoi co raise
            return False
        if _re_raise(h):
            return True
        # lam truoc (lay ma yeu cau) roi `if isinstance(e, LOI_KHAI_BAO): raise` (hoac `return <ham chung>(...)`) TRUOC
        # moi lenh tra / nem khac. v5c: `return <gi khac>` KHONG hop le - do chinh la chu thu hai ma R6 cam (v5b chap
        # nhan -> hai luat mau thuan).
        for st in h.body:
            if (isinstance(st, ast.If) and "LOI_KHAI_BAO" in {_ten(x) for x in ast.walk(st.test)}
                    and (isinstance(st.body[-1], ast.Raise) or _tra_ham_chung(st.body[-1]))):
                return True
            if any(isinstance(x, (ast.Return, ast.Raise)) for x in ast.walk(st)):
                break
        return False
    sai = []
    for m in mods.values():
        if m.rel == "app/adapters/auth_plan.py":
            continue
        ham, lopn = {}, {}
        for fn in ast.walk(m.tree):
            if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                for n in ast.walk(fn):
                    ham[id(n)] = fn.name
                    lopn[id(n)] = chu[id(fn)][1]
        for n in ast.walk(m.tree):
            if not isinstance(n, ast.Try) or (m.rel, ham.get(id(n))) in NGOAI_LE_R4:
                continue
            g = sorted({x.name for b in n.body for x in dich(m, lopn.get(id(n)), b) if id(x) in toi})
            if not g:
                continue
            da = False
            for h in n.handlers:
                ts = _loai(h)
                if ts & ({"LOI_KHAI_BAO"} | LOP_KHAI):
                    da = True
                    continue
                if ts & RONG and not da and not hop_le(h):
                    sai.append("%s:%d %s except %s <- %s" % (m.rel, h.lineno, ham.get(id(n)),
                                                             ",".join(sorted(map(str, ts))), ",".join(g[:4])))
        # v5c: DANH TU nuot loi khong qua except - khong co ly do dung trong app/ (gather dung trong app deu de loi noi len)
        for n in ast.walk(m.tree):
            if isinstance(n, (ast.Name, ast.Attribute)) and _ten(n) == "suppress":
                sai.append("%s:%d %s suppress" % (m.rel, n.lineno, ham.get(id(n))))
            if isinstance(n, ast.keyword) and n.arg == "return_exceptions":
                sai.append("%s:%d %s return_exceptions" % (m.rel, n.value.lineno, ham.get(id(n))))
    return sai


def _nhanh_khai_sai(h):
    """Handler co nhanh `if isinstance(e, <loi khai bao>)` ma nhanh khong ket bang raise / return ham chung."""
    for st in ast.walk(h):
        if isinstance(st, ast.If) and {_ten(x) for x in ast.walk(st.test)} & ({"LOI_KHAI_BAO"} | LOP_KHAI):
            if not (isinstance(st.body[-1], ast.Raise) or _tra_ham_chung(st.body[-1])):
                return True
    return False


def _tra_ham_chung(st):
    v = st.value if isinstance(st, ast.Return) else None
    v = v.value if isinstance(v, ast.Await) else v
    return isinstance(v, ast.Call) and _ten(v.func) == HAM_CHUNG


# R6 (BAI 54 v5b, LOI-1): MOT chu anh xa loi khai bao -> phan hoi: app._tra_loi_loi_khai_bao. (a) ten TokenHong chi o
# mes_token / auth_plan / errors.la_loi_token (bo phan loai, moi cho goi dung sau except LOI_KHAI_BAO - R4 ep) / ham
# chung; (b) handler bat LOI_KHAI_BAO / ChuaKhai / Tron / TokenHong chi re-raise tran; (c) ham chung chi duoc goi o
# handler ngoai cung cua _analyze_impl. Ngoai le CO TEN: app.mes_file (/files/mes: endpoint khac, token tu header
# X-Mes-Token rieng, hop dong 403 - khong phai khai bao nguoi hoi cua /analyze); B111: app.export_last_result (CSV).
HAM_CHUNG = "_tra_loi_loi_khai_bao"
CHO_TEN_TOKENHONG = {("app/adapters/mes_token.py", None), ("app/adapters/auth_plan.py", None),
                     ("app/adapters/errors.py", "la_loi_token"), ("app/app.py", HAM_CHUNG)} | CUA_HEADER_MES
CHO_BAT_KHAI = {("app/adapters/auth_plan.py", None)} | CUA_HEADER_MES  # B111: + export_last_result (xem R3)
# BAI 54 v7: _analyze_chinh (vo cua /analyze, trong `with nguoi_hoi`) goi ham chung khi loi khai bao da ghi tren khai
# bao ma bi nuot o tang duoi (auth_plan.loi_khai_bao_bi_nuot) - van MOT chu anh xa, them MOT cho goi co ten
# KHOAN-E982 V2 (E904 521d2360, GS E988): E904 tach _analyze_chinh thanh vo + _analyze_chinh_body; loi goi
# ham chung chuyen vao _analyze_chinh_body (app.py:8366), vo chi goi than + _reset_turn_day_start -> bo
# _analyze_chinh khoi danh sach, them _analyze_chinh_body.
CHO_GOI_HAM_CHUNG = {("app/app.py", "_analyze_impl"), ("app/app.py", "_analyze_chinh_body")}


def r6(nguon):
    sai = []
    for rel, src in nguon.items():
        if not rel.startswith("app/"):
            continue
        t = ast.parse(src)
        ngoai = {}  # id(node) -> ten ham ngoai cung (ham cap module / method)
        for top in t.body:
            ds = [top] if isinstance(top, (ast.FunctionDef, ast.AsyncFunctionDef)) else (
                [b for b in top.body if isinstance(b, (ast.FunctionDef, ast.AsyncFunctionDef))]
                if isinstance(top, ast.ClassDef) else [])
            for fn in ds:
                for n in ast.walk(fn):
                    ngoai[id(n)] = fn.name
        for n in ast.walk(t):
            h = ngoai.get(id(n))
            # import ... as _X / getattr(m, "TokenHong") cung la dung ten: khong cho doi ten de lach (a)
            ten_n = _ten(n) if isinstance(n, (ast.Name, ast.Attribute)) else (
                n.name.rsplit(".", 1)[-1] if isinstance(n, ast.alias) else (
                    n.value if isinstance(n, ast.Constant) and isinstance(n.value, str) else None))
            if ten_n == "TokenHong" \
                    and (rel, None) not in CHO_TEN_TOKENHONG and (rel, h) not in CHO_TEN_TOKENHONG:
                sai.append("%s:%d %s ten TokenHong" % (rel, n.lineno, h))
            if isinstance(n, ast.ExceptHandler) and n.type is not None and _loai(n) & ({"LOI_KHAI_BAO"} | LOP_KHAI) \
                    and (rel, None) not in CHO_BAT_KHAI and (rel, h) not in CHO_BAT_KHAI \
                    and not (len(n.body) == 1 and isinstance(n.body[0], ast.Raise) and n.body[0].exc is None):
                sai.append("%s:%d %s bat loi khai bao ma khong chi re-raise" % (rel, n.lineno, h))
            # v5c: except rong + `if isinstance(e, <loi khai bao>): <tra loi>` = bat loi khai bao duoi ten khac
            if isinstance(n, ast.ExceptHandler) and _nhanh_khai_sai(n) \
                    and (rel, None) not in CHO_BAT_KHAI and (rel, h) not in CHO_BAT_KHAI:
                sai.append("%s:%d %s nhanh isinstance loi khai bao khong re-raise" % (rel, n.lineno, h))
        # v5c: DANH TU - ten TokenHong qua chuoi ghep ('Token' + 'Hong'); ten ham chung duoi moi dang (getattr(m,
        # '_tra_loi_loi_khai_bao'), bien, alias) chi o handler ngoai cung cua _analyze_impl
        for n, ten in _danh_tu(t):
            h = ngoai.get(id(n))
            if ten == "TokenHong" and not isinstance(n, (ast.Name, ast.Attribute, ast.alias, ast.Constant)) \
                    and (rel, None) not in CHO_TEN_TOKENHONG and (rel, h) not in CHO_TEN_TOKENHONG:
                sai.append("%s:%d %s chuoi ghep TokenHong" % (rel, n.lineno, h))
            if ten == HAM_CHUNG and (rel, h) not in CHO_GOI_HAM_CHUNG:
                sai.append("%s:%d %s nhac %s" % (rel, getattr(n, "lineno", 0), h, HAM_CHUNG))
    return sai


# R5: trong ham co tham so `token`, ten token CHI lam doi so cua auth_plan.authorization hoac cua loi goi kiem lech
# (ham tang thap cung luat: _headers, _fetch_all, _fetch, lich_hom_nay, _token_ok). Khong khoa cache / nhanh / kiem rong
# / header tu tham so. Ngoai le: tool_selector.bo_an_tra_kho (token cua contextvars, khong phai token MES).
def _pham_vi(rel):
    return rel.startswith(("app/adapters/", "app/planner/")) or rel in ("app/app.py", "app/ca_nhan.py")


# factory_start_hour / factory_day_start (3.2-S): pass-through helpers under the same rule (both have a
# `token` parameter, so R5 scans their bodies too; they only hand it on to _fetch_all / factory_start_hour).
KIEM_LECH = {"authorization", "_headers", "_fetch_all", "_fetch", "lich_hom_nay", "_token_ok",
             "factory_start_hour", "factory_day_start"}
NGOAI_LE_R5 = {("app/planner/tool_selector.py", "bo_an_tra_kho")}


def r5(nguon):
    sai = []
    for rel, src in nguon.items():
        if not _pham_vi(rel) or rel == "app/adapters/auth_plan.py":
            continue
        for fn in ast.walk(ast.parse(src)):
            if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)) or (rel, fn.name) in NGOAI_LE_R5:
                continue
            a = fn.args
            if "token" not in [x.arg for x in a.posonlyargs + a.args + a.kwonlyargs]:
                continue
            hop = set()
            for c in ast.walk(fn):
                if isinstance(c, ast.Call) and _ten(c.func) in KIEM_LECH:
                    for x in list(c.args) + [k.value for k in c.keywords]:
                        if isinstance(x, ast.Name) and x.id == "token":
                            hop.add(id(x))
            for n in ast.walk(fn):
                if isinstance(n, ast.Name) and n.id == "token" and id(n) not in hop:
                    sai.append("%s:%d %s" % (rel, n.lineno, fn.name))
    return sai


NGUON = doc_cay(CAY)
for ten, fn in (("R1 hang Authorization/Bearer chi o auth_plan (+ ngoai le co ten)", r1),
                ("R2 khong import bearer/authorization/pick_user_token/chon_token (ke ca as)", r2),
                ("R3 pick_user_token/chon_token chi goi o auth_plan, mes_token, app.mes_file", r3),
                ("R4 except quanh luot MES de LOI_KHAI_BAO noi len truoc (ngoai le duy nhat: _warm)", r4),
                ("R5 tham so token chi lam kenh kiem (khong khoa cache / nhanh / kiem rong)", r5),
                ("R6 loi khai bao chi anh xa o MOT ham (app._tra_loi_loi_khai_bao); noi khac chi re-raise", r6)):
    s = fn(NGUON)
    check(ten, not s, s)

# Tu kiem: moi luat bat duoc doan ma xau. R4 / R6 chay tren CAY THAT + mot module gia (do thi goi can auth_plan that),
# chi dem vi pham cua module gia.
def _them_x(fn):
    def g(src):
        return [s for s in fn(dict(NGUON, **{"app/adapters/x.py": src})) if s.startswith("app/adapters/x.py")]
    return g


r4x, r6x = _them_x(r4), _them_x(r6)
XAU = {
    "R1 dict(Authorization=...)": (r1, {"app/adapters/x.py": "h = dict(Authorization='Bearer ' + t)\n"}),
    "R1 mat na 'Bearer ***'": (r1, {"app/adapters/x.py": "def f(h):\n    return {k: 'Bearer ***' for k in h}\n"}),
    "R1 'authorization' thuong": (r1, {"app/adapters/x.py": "def f(h):\n    return h.get('authorization')\n"}),
    "R1 gan Authorization bang chuoi": (r1, {"app/adapters/x.py": "def f(h, t):\n    h['Authorization'] = t\n"}),
    "R2 bearer as b": (r2, {"app/adapters/x.py": "from app.adapters.mes_token import bearer as b\n"}),
    "R2 pick_user_token as p": (r2, {"app/app.py": "from app.adapters.mes_token import pick_user_token as p\n"}),
    "R3 goi pick_user_token": (r3, {"app/app.py": "def g(c):\n    return mes_token.pick_user_token(c)\n"}),
    "R4 except Exception nuot": (r4x, (
        "from app.adapters import auth_plan\n"
        "def doc():\n    return auth_plan.token_nguoi_hoi()\n"
        "def f():\n    try:\n        doc()\n    except Exception:\n        return None\n")),
    "R4 MesAuthError truoc LOI_KHAI_BAO": (r4x, (
        "from app.adapters import auth_plan\n"
        "def f():\n    try:\n        auth_plan.authorization('s')\n    except MesAuthError:\n        return None\n"
        "    except auth_plan.LOI_KHAI_BAO:\n        raise\n")),
    "R4 ten chung execute (doi tuong khong biet kieu)": (r4x, (
        "class P:\n    async def f(self, x):\n        try:\n            await x.execute({})\n"
        "        except Exception:\n            pass\n")),
    "R4 self.data_adapter.execute": (r4x, (
        "class P:\n    async def f(self):\n        try:\n            await self.data_adapter.execute({})\n"
        "        except Exception as e:\n            log(e)\n")),
    "R4 bat tran quanh ham truyen lam doi so": (r4x, (
        "import asyncio\nfrom app.adapters import auth_plan\n"
        "def f():\n    try:\n        asyncio.run(g(auth_plan.token_nguoi_hoi))\n    except:\n        pass\n")),
    "R4 MesAuthError + la_loi_token (loi thoat cu da bo)": (r4x, (
        "from app.adapters import auth_plan\n"
        "def f():\n    try:\n        auth_plan.token_nguoi_hoi()\n    except MesAuthError as e:\n"
        "        if la_loi_token(e):\n            raise\n        return None\n")),
    "R6 tu map TokenHong ngoai ham chung": (r6x, (
        "def f(e):\n    if isinstance(e, TokenHong):\n        return {'error': 'no_permission'}\n")),
    "R6 doi ten TokenHong khi import de lach": (r6x, (
        "def f(e):\n    from app.adapters.mes_token import TokenHong as _TH\n    if isinstance(e, _TH):\n"
        "        return {'error': 'internal_error'}\n")),
    "R6 lay TokenHong bang getattr chuoi": (r6x, (
        "def f(e, m):\n    if isinstance(e, getattr(m, 'TokenHong')):\n        return {'error': 'x'}\n")),
    "R6 bat LOI_KHAI_BAO roi tra loi": (r6x, (
        "def f():\n    try:\n        g()\n    except auth_plan.LOI_KHAI_BAO:\n        return {'error': 'x'}\n")),
    "R6 goi ham chung ngoai handler ngoai cung": (r6x, (
        "async def f(e):\n    return await _tra_loi_loi_khai_bao(e)\n")),
    # v5c: danh tu
    "R1 chuoi ghep 'Auth'+'orization'": (r1, {"app/adapters/x.py": "def f(t):\n    return {'Auth' + 'orization': t}\n"}),
    "R1 chuoi ghep 'Bearer'+' '+t": (r1, {"app/adapters/x.py": "def f(t):\n    return 'Bearer' + ' ' + t\n"}),
    "R2 import *": (r2, {"app/adapters/x.py": "from app.adapters.auth_plan import *\n"}),
    "R2 mt.bearer(...)": (r2, {"app/adapters/x.py": "import app.adapters.mes_token as mt\ndef f(a):\n    return mt.bearer(a)\n"}),
    "R2 getattr(m, 'bear'+'er')": (r2, {"app/adapters/x.py": "def f(m, a):\n    return getattr(m, 'bear' + 'er')(a)\n"}),
    "R3 getattr(m, 'pick_user_token')": (r3, {"app/adapters/x.py": "def f(m, c):\n    return getattr(m, 'pick_user_token')(c)\n"}),
    "R4 contextlib.suppress": (r4x, "import contextlib\ndef f(g):\n    with contextlib.suppress(Exception):\n        g()\n"),
    "R4 gather return_exceptions": (r4x, "import asyncio\nasync def f(a):\n    return await asyncio.gather(a, return_exceptions=True)\n"),
    "R4 isinstance(e, LOI_KHAI_BAO) -> return khac ham chung": (r4x, (
        "from app.adapters import auth_plan\n"
        "def f():\n    try:\n        auth_plan.token_nguoi_hoi()\n    except Exception as e:\n"
        "        if isinstance(e, auth_plan.LOI_KHAI_BAO):\n            return None\n        raise\n")),
    "R6 getattr(m, 'Token'+'Hong')": (r6x, "def f(e, m):\n    return isinstance(e, getattr(m, 'Token' + 'Hong'))\n"),
    "R6 ham chung qua getattr": (r6x, "async def f(m, e):\n    return await getattr(m, '_tra_loi_loi_khai_bao')(e)\n"),
    "R5 khoa cache tu tham so": (r5, {"app/adapters/x.py": (
        "def f(self, token):\n    h = self._headers('/p', token)\n    k = sha(token)\n")}),
    "R5 kiem rong tham so": (r5, {"app/planner/x.py": "def f(token):\n    if not token:\n        return []\n"}),
}
for ten, (fn, src) in XAU.items():
    check("R tu kiem: %s -> bi bat" % ten, bool(fn(src)), src)
TOT = {
    "R1 hinh duoc phep": (r1, {"app/adapters/x.py": "def f(h):\n    h['Authorization'] = auth_plan.authorization(s)\n"}),
    "R4 LOI_KHAI_BAO truoc": (r4x, (
        "from app.adapters import auth_plan\n"
        "def f():\n    try:\n        auth_plan.authorization('s')\n    except auth_plan.LOI_KHAI_BAO:\n        raise\n"
        "    except Exception:\n        return None\n")),
    "R4 try khong toi duoc khai bao (json)": (r4x, (
        "import json\ndef f(s):\n    try:\n        return json.loads(s)\n    except Exception:\n        return None\n")),
    "R6 re-raise tran": (r6x, (
        "def f():\n    try:\n        g()\n    except auth_plan.LOI_KHAI_BAO:\n        raise\n")),
    "R5 tham so chi di vao _headers": (r5, {"app/adapters/x.py": "def f(self, token):\n    return self._headers('/p', token)\n"}),
    # v5c: danh tu khong bat nham hinh hop le co that trong app/
    "R2 thuoc tinh rieng self.bearer + chuoi 'bearer' lam gia tri dict": (r2, {"app/adapters/x.py": (
        "class A:\n    def f(self):\n        return {'auth': 'bearer', 'h': auth_plan.authorization(self.bearer)}\n")}),
    "R4 contextlib.nullcontext / asynccontextmanager": (r4x, (
        "import contextlib\n@contextlib.asynccontextmanager\nasync def f():\n    yield\n"
        "def g(c):\n    with contextlib.nullcontext():\n        return c\n")),
    "R4 isinstance(e, LOI_KHAI_BAO) -> return ham chung": (r4x, (
        "from app.adapters import auth_plan\n"
        "async def f():\n    try:\n        auth_plan.token_nguoi_hoi()\n    except Exception as e:\n"
        "        if isinstance(e, auth_plan.LOI_KHAI_BAO):\n            return await _tra_loi_loi_khai_bao(e)\n"
        "        raise\n")),
}
for ten, (fn, src) in TOT.items():
    check("R tu kiem: %s -> khong bat" % ten, not fn(src), fn(src))

# Helper test khong doc frame; khong con helper _khai_theo_loi_goi trong tests/
src_ka = open(os.path.join(BACKEND, "tests", "_khai_auth.py"), encoding="utf-8").read()
check("R tests/_khai_auth.py khong doc frame (cr_frame / f_locals / f_back / sys._getframe)",
      not any(x in src_ka for x in ("cr_frame", "f_locals", "f_back", "_getframe", "inspect.stack")))
dinh_nghia = []
for f in os.listdir(os.path.join(BACKEND, "tests")):
    if f.endswith(".py"):
        for n in ast.walk(ast.parse(open(os.path.join(BACKEND, "tests", f), encoding="utf-8").read())):
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == "_khai_theo_loi_goi":
                dinh_nghia.append(f)
check("R khong file test nao dinh nghia _khai_theo_loi_goi (doan nguoi hoi tu tham so)", not dinh_nghia, dinh_nghia)

# ======================================================================= E. e2e /analyze
from fastapi.testclient import TestClient  # noqa: E402

from app import history  # noqa: E402
from app.ai import groq_keys, llm_router, synthesis  # noqa: E402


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


async def _cam(payload, timeout):
    raise RuntimeError("b54v5: khong Groq")




async def _none(**kw):
    return None


async def _pt(**kw):
    return "nhan xet gia"


groq_keys.has_keys = lambda: True
groq_keys.chat_async = _cam
# E158: phieu dung dang prod cho cac cau du lieu cua bo (bo chon gia dung chung _ticket.selector_reply).
import _fake_selector as _fs54v5  # noqa: E402
import _ticket as _tk54v5  # noqa: E402
_fs54v5.install(_tk54v5.selector_reply)
synthesis.generate_analysis = _pt
appmod.context_manager = _Ctx()
history.record_exchange = _none
llm_router.route_llm = lambda *a, **k: "TRA LOI GIA"

client = TestClient(appmod.app, raise_server_exceptions=False)
HDR = {"Authorization": "Bearer " + os.environ["API_KEYS"]}
HOST = {"TMS": "mes-a.invalid", "DJVN": "mes-b.invalid"}


def hoi(cau, locale, fc, them):
    ctx = {"locale": locale, "factoryCode": fc}
    ctx.update(them)
    # B111-t1: token do noi goi dat trong them; them rong = co y khong token
    r = goi_analyze(client, "/analyze", khong_token=True, json={"input": cau, "context": ctx}, headers=HDR)
    try:
        return r.status_code, r.json()
    except Exception:  # noqa: BLE001
        return r.status_code, {}


for fc in ("TMS", "DJVN"):
    for cau, loc in (("OEE theo line %s hôm qua" % fc, "vi"), ("OEE by line yesterday", "en"), ("어제 OEE 라인별", "ko"),
                     ("tồn kho hiện tại", "vi")):
        reset()
        code, _ = hoi(cau, loc, fc, {"mesToken": A})
        check("E %s %s %s: token A -> moi luot A, dung host" % (fc, loc, cau[:18]),
              code == 200 and CAP and all(c["auth"] == BA and c["host"] == HOST[fc] for c in CAP),
              (code, set(auths()), len(CAP)))
        for hong in HONG_DS:
            reset()
            code, b = hoi(cau, loc, fc, {"mesToken": hong})
            check("E %s %s %s: token hong %r -> no_permission, 0 luot" % (fc, loc, cau[:18], hong[:3]),
                  code == 200 and b.get("error") == "no_permission" and not CAP, (code, b.get("error"), auths()))

# /analyze: loi khai bao o nhanh kiem ma go (app.py, truoc day `except Exception` bo qua) -> khong ra cau tra loi
# binh thuong (500 internal_error, khong luot MES nao chay tiep bang quyen khac)
_kmg = appmod._kiem_ma_go


async def _kmg_loi(*a, **k):
    raise TRON("b54v5 gia")
appmod._kiem_ma_go = _kmg_loi
_en2 = dw_reader.enabled
dw_reader.enabled = lambda: True
try:
    reset()
    code, b = hoi("sản lượng line SA01 hôm qua", "vi", "TMS", {"mesToken": A})
    check("E /analyze _kiem_ma_go nem TronNguoiHoi -> 500 internal_error (khong nuot)",
          code == 500 and b.get("error") == "internal_error", (code, str(b)[:200]))
finally:
    appmod._kiem_ma_go = _kmg
    dw_reader.enabled = _en2

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
