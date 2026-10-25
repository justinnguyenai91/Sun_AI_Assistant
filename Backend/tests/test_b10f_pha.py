# -*- coding: utf-8 -*-
"""B10f — ca co tinh lam hong (tester): token nguoi hoi tren duong schema vs duong regex (semantic_resolver)
vs app._mes_user_token, va cach cac adapter dung token do (Bearer, cache).

Khong goi Groq / MES / DB. Chay: python tests/test_b10f_pha.py (tu thu muc Backend).
"""
import contextlib
import asyncio
import io
import json
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.adapters import mes_gateway  # noqa: E402
from app.adapters import oee_service as oee  # noqa: E402
from app.adapters import supply_service as ss  # noqa: E402
from app.adapters import wh_service as wh  # noqa: E402
from app.planner.planner import Planner  # noqa: E402
from app.planner.semantic_resolver import SemanticResolver  # noqa: E402

fails = 0
total = 0
KNOWN = []  # loi da biet (in ra, khong tinh HONG cua bo nay)


# BAI 54 v3 — ly do khai o file nay: goi thang SupplyService._stock_from_dw / _headers / execute (khong qua /analyze), token nam trong plan; khai dich vu = 'khong co yeu cau', token cua plan van thang -> KHONG doi ky vong
def _dich_vu(ly_do):
    """BAI 54 v3: goi THANG adapter / Planner (khong qua cua vao yeu cau /analyze) phai KHAI che do chay; plan khong
    token -> token dich vu TUONG MINH (truoc: lui im lang khi chua khai). Cay cu chua co auth_plan.dich_vu -> khong khai."""
    try:
        from app.adapters import auth_plan as _ap
    except ImportError:  # cay rat cu (truoc B62x) chua co auth_plan
        return contextlib.nullcontext()
    f = getattr(_ap, "dich_vu", None)
    return f("kiem_thu: " + ly_do) if f else contextlib.nullcontext()


def _chay_dich_vu(coro):
    """asyncio.run trong khai dich vu (asyncio.run chep ngu canh luc goi -> moi luot MES ben trong thay khai bao)."""
    with _dich_vu(os.path.basename(__file__) + ": goi thang adapter"):
        return asyncio.run(coro)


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


TP = {"entity": "inventory", "tool": "ton_kho", "args": {"from": "2026-08-01", "to": "2026-08-31"}}
P = Planner(SemanticResolver(), None, None)
APP_KEYS = ("mesToken", "mes_token", "externalApiToken", "external_api_token", "externalApiBearer")


# BAI 54 v4 (S2 cho doi DUNG cho ghim plan["auth"]["mes_token"]): plan khong con mang token; ky vong moi = token toi MES
# la token cua nguoi hoi LAY QUA KHAI BAO (auth_plan.nguoi_hoi(ctx) -> token_nguoi_hoi), cung luat chon / lam sach cu.
PLAN_CO_AUTH = []


def _tok_qua_khai(ctx, lap_plan):
    from app.adapters import auth_plan as _ap
    with _ap.nguoi_hoi(ctx):
        plan = lap_plan()
        PLAN_CO_AUTH.append("auth" in plan)
        # B111 (luat B1): khai "khong token" -> token_nguoi_hoi nem CanDangNhapMes (khong con None = token dich vu).
        # Bo nay do LUAT CHON token -> ghi None + co can_dang_nhap de cac ca "khong co token" van so duoc.
        try:
            return {"mes_token": _ap.token_nguoi_hoi()}
        except _ap.CanDangNhapMes:
            return {"mes_token": None, "can_dang_nhap": True}


def schema_auth(ctx):
    return _tok_qua_khai(ctx, lambda: P._semantic_phase({"_tool_plan": TP, "context": ctx,
                                                          "user_input": "tồn kho tháng 8/2026"}))


def resolver_auth(ctx):
    return _tok_qua_khai(ctx, lambda: SemanticResolver().resolve({"context": ctx, "user_input": "tồn kho tháng 8/2026"}))


def app_user_token(context):
    # vong 2: app.py goi thang mes_token.pick_user_token (kiem ma nguon o ca 0 ben duoi)
    from app.adapters.mes_token import pick_user_token
    return pick_user_token(context)


# 0. ca ba noi (planner / resolver / app) dung CUNG mot ham chon token, khong tu viet lai
_APP_SRC = open(os.path.join(os.path.dirname(__file__), "..", "app", "app.py"), encoding="utf-8").read()
# BAI 54 v5: app khong tu chon token lan hai tu context; doc lai nguoi hoi DA KHAI (gan_nguoi_hoi -> pick_user_token,
# kiem o dong "auth_plan.gan_nguoi_hoi" ben duoi) -> mot luat chon token, mot nguon.
# BAI 54 v5b: cong vao doc token_nguoi_hoi() (token hong noi len toi _tra_loi_loi_khai_bao, khong tu tra som).
# B111: cua vao doc token da khai qua token_neu_co() (khai "khong token" -> None de cau chao van tra loi; token hong /
# chua khai van nem nhu token_nguoi_hoi). Y do ca giu nguyen: app KHONG tu chon lai token tu context.
check("0 app._mes_user_token = token nguoi hoi da khai (token_neu_co)",
      "_mes_user_token = _auth_plan.token_neu_co()" in _APP_SRC)
# B111: _thieu_token (token_ctx = _mes_user_token, cho chay bang token dich vu) da thay bang cong _kiem_quyen_mes doc
# CUNG khai bao (auth_plan.token_nguoi_hoi) -> kiem cong moi dung lai khai bao, khong tu doc context / env.
check("0 app: kiem thieu token dung lai khai bao (_kiem_quyen_mes -> token_nguoi_hoi)",
      "def _kiem_quyen_mes():" in _APP_SRC and "_thieu_token(" not in _APP_SRC
      and _APP_SRC.split("def _kiem_quyen_mes():", 1)[1].split("\n\n", 1)[0].rstrip().endswith(
          "_auth_plan.token_nguoi_hoi()"))
# BAI 54 v4: planner / resolver KHONG con tu chon token (ban chep vao plan); mot ham chon = auth_plan.gan_nguoi_hoi
for _f in ("planner.py", "semantic_resolver.py"):
    _s = open(os.path.join(os.path.dirname(__file__), "..", "app", "planner", _f), encoding="utf-8").read()
    check("0 %s khong tu chon token (khong pick_user_token)" % _f, "pick_user_token(" not in _s)
_s = open(os.path.join(os.path.dirname(__file__), "..", "app", "adapters", "auth_plan.py"), encoding="utf-8").read()
check("0 auth_plan.gan_nguoi_hoi dung pick_user_token(context)", "pick_user_token(context)" in _s)


def eff(auth):
    return auth.get("mes_token") or auth.get("token")


# 1. mesToken va mes_token cung co, khac nhau -> ca ba noi phai chon mesToken
ctx = {"factoryCode": "TMS", "mesToken": "A-camel", "mes_token": "B-snake"}
check("1 schema uu tien mesToken", eff(schema_auth(ctx)) == "A-camel")
check("1 resolver uu tien mesToken", eff(resolver_auth(ctx)) == "A-camel")
check("1 app uu tien mesToken", app_user_token(ctx) == "A-camel")

# 2. khoang trang / xuong dong dau-cuoi duoc cat
ctx = {"factoryCode": "TMS", "mesToken": "  tok-x\n"}
check("2 schema strip", eff(schema_auth(ctx)) == "tok-x")
check("2 resolver strip", eff(resolver_auth(ctx)) == "tok-x")

# 3. mesToken toan khoang trang + mes_token that: schema/app lay mes_token; resolver?
ctx = {"factoryCode": "TMS", "mesToken": "   ", "mes_token": "real-tok"}
check("3 schema bo qua mesToken rong -> real-tok", eff(schema_auth(ctx)) == "real-tok")
check("3 app bo qua mesToken rong -> real-tok", app_user_token(ctx) == "real-tok")
check("3 resolver khop schema (mesToken='   ', mes_token=real) -> real-tok (duoc %r)"
      % eff(resolver_auth(ctx)), eff(resolver_auth(ctx)) == "real-tok")

# 4. mesToken khong phai chuoi (so) + mes_token that
ctx = {"factoryCode": "TMS", "mesToken": 12345, "mes_token": "real-tok"}
check("4 schema bo qua mesToken so -> real-tok", eff(schema_auth(ctx)) == "real-tok")
check("4 resolver khop schema (mesToken=12345) -> real-tok (duoc %r)" % eff(resolver_auth(ctx)),
      eff(resolver_auth(ctx)) == "real-tok")
check("4 app bo qua mesToken so -> real-tok", app_user_token(ctx) == "real-tok")

# 5. chi co context.token: schema dua vao auth.token (thanh Bearer), resolver/app thi khong
ctx = {"factoryCode": "TMS", "token": "chi-token"}
s5, r5, a5 = eff(schema_auth(ctx)), eff(resolver_auth(ctx)), app_user_token(ctx)
# Vong 2: chon cach chung = bo khoa `token` tron o ca ba noi (frontend chi gui mesToken)
check("5 context.token: schema(%r) == resolver(%r)" % (s5, r5), s5 == r5)
check("5 context.token: neu schema goi MES bang token nay thi app phai coi la token nguoi dung (app=%r)" % a5,
      not s5 or bool(a5))
check("5 context.token: ca ba noi deu khong coi la token nguoi dung", s5 is None and r5 is None and a5 is None)
# B111: khong co token nguoi dung -> luot MES phai nem CanDangNhapMes (khong xuong token dich vu)
check("5 context.token: khai khong token -> CanDangNhapMes",
      schema_auth(ctx).get("can_dang_nhap") is True and resolver_auth(ctx).get("can_dang_nhap") is True)

# 6. context khong phai dict (Planner goi truc tiep, khong qua app.py)
for bad in (["mesToken", "x"], "mesToken=x", 7):
    try:
        a = schema_auth(bad)
        ok = True
    except Exception as e:  # noqa: BLE001
        ok = False
        a = type(e).__name__
    check("6 schema context=%r khong vang (%s)" % (bad, a), ok)
    check("6 schema context=%r -> khong co token" % (bad,), ok and not eff(a))
    try:
        resolver_auth(bad)
        ok = True
    except Exception as e:  # noqa: BLE001
        ok = False
    check("6 resolver context=%r khong vang" % (bad,), ok)

# 7. externalApiBearer dang "Bearer xxx": header Authorization cua cac adapter
ctx = {"factoryCode": "TMS", "externalApiBearer": "Bearer xyz"}
a7 = eff(schema_auth(ctx))
# Vong 2: tien to "Bearer " bi bo ngay luc dua vao auth (mes_token.clean) -> moi noi sau nhan token tran
check("7 schema chep externalApiBearer, bo tien to Bearer (%r)" % a7, a7 == "xyz")
check("7 resolver giong schema (%r)" % eff(resolver_auth(ctx)), eff(resolver_auth(ctx)) == "xyz")
check("7 app giong schema", app_user_token(ctx) == "xyz")
for raw in ("  bearer   xyz ", "BEARER xyz", "Bearer\txyz"):
    check("7 schema %r -> 'xyz'" % raw, eff(schema_auth({"mesToken": raw})) == "xyz")
check("7 'Bearer   ' (chi co tien to) = khong token -> lay mes_token",
      eff(schema_auth({"mesToken": "Bearer   ", "mes_token": "real-tok"})) == "real-tok")


async def headers_of(_mod_req_cu, make, val):
    # BAI 54 v4: khong con _REQ_TOKEN cua service -> khai nguoi hoi bang token val (nhu cua vao that)
    from _khai_auth import khai_token
    with khai_token(val):
        return make()


# Header cung phai lam sach: token goi noi bo / token dich vu khong di qua pick_user_token
for val in ("Bearer xyz", a7, " bearer xyz\n"):
    h_sup = asyncio.run(headers_of(None,
                                   lambda: ss.SupplyService()._headers("/stock-closing-report/search"), val))
    h_wh = asyncio.run(headers_of(None, lambda: wh.WhService()._headers("/stock-closing-report/search"), val))
    h_oee = asyncio.run(headers_of(None, lambda: oee.OeeService()._headers("/x"), val))
    for name, h in (("supply", h_sup), ("wh", h_wh), ("oee", h_oee)):
        check("7 %s %r: 'Bearer xyz' khong thanh 'Bearer Bearer xyz' (%r)" % (name, val, h.get("Authorization")),
              h.get("Authorization") == "Bearer xyz")
# _REQ_TOKEN rong / khoang trang -> roi xuong token dich vu, khong gui "Bearer    "
# B111 (luat B1): token yeu cau rong / khoang trang = khong token -> CanDangNhapMes, KHONG xuong token dich vu (luat cu
# "roi xuong token dich vu" chinh la che do dich vu da bo). Y do "khong gui 'Bearer    '" van giu: khong co header nao.
from app.adapters import auth_plan as _ap_b111  # noqa: E402

_svc = ss.SupplyService()
_svc._token = "Bearer svc-tok"
try:
    h = asyncio.run(headers_of(None, lambda: _svc._headers("/x"), "   "))
    _kq7 = "header %r" % h.get("Authorization")
except _ap_b111.CanDangNhapMes:
    _kq7 = "CanDangNhapMes"
check("7 supply token request rong -> CanDangNhapMes, khong token dich vu, khong 'Bearer    ' (%s)" % _kq7,
      _kq7 == "CanDangNhapMes")

# 8. cache gateway tach theo token
k1 = mes_gateway._cache_key("GET", "http://u/a", {"m": 1}, {"Authorization": "Bearer A"})
k2 = mes_gateway._cache_key("GET", "http://u/a", {"m": 1}, {"Authorization": "Bearer B"})
k0 = mes_gateway._cache_key("GET", "http://u/a", {"m": 1}, {})
check("8 gateway: token A != token B", k1 != k2)
check("8 gateway: co token != khong token", k1 != k0 and k2 != k0)
check("8 gateway: cung token -> cung khoa",
      k1 == mes_gateway._cache_key("GET", "http://u/a", {"m": 1}, {"authorization": "Bearer A"}))


# 9. cache trong OeeService tach theo token: A lay du lieu, B (bi tu choi) khong duoc nhan cache cua A
class FakeMes:
    def __init__(self):
        self.calls = []

    async def request(self, method, url, *, params=None, headers=None, **kw):
        a = (headers or {}).get("Authorization")
        self.calls.append(a)
        if a == "Bearer A":
            return mes_gateway.CachedResponse(200, json.dumps({"data": [{"v": 1}]}))
        return mes_gateway.CachedResponse(403, json.dumps({"statusCode": "FORBIDDEN"}))


real_req = mes_gateway.request
fm = FakeMes()
mes_gateway.request = fm.request
os.environ.setdefault("EXTERNAL_API_BASE_URL", "http://khong-dung:1")
try:
    svc = oee.OeeService()

    async def run9():
        from _khai_auth import khai_token  # BAI 54 v4: khai nguoi hoi thay _REQ_TOKEN
        with khai_token("A"):
            got_a = await svc._fetch_all("TMS", "/x", {"m": 1})
        with khai_token("B"):
            try:
                got_b = await svc._fetch_all("TMS", "/x", {"m": 1})
            except Exception as e:  # noqa: BLE001
                got_b = type(e).__name__
        return got_a, got_b

    ga, gb = asyncio.run(run9())
    check("9 oee: A lay duoc 1 dong", len(ga) == 1)
    check("9 oee: B khong nhan cache cua A (%r)" % (gb,), gb == "MesAuthError")
    check("9 oee: B thuc su goi MES (%s)" % fm.calls, fm.calls == ["Bearer A", "Bearer B"])
finally:
    mes_gateway.request = real_req

# 10. token co xuong dong O GIUA: duoc chuyen nguyen vao header (httpx se tu choi header) — ghi nhan
# B62 H72=b (chu SP 19/10): token co ma hong -> ca schema lan resolver nem TokenHong (app tra no_permission),
# khong con coi nhu khong token roi chay bang token dich vu.
from app.adapters.mes_token import TokenHong  # noqa: E402

ctx = {"factoryCode": "TMS", "mesToken": "ab\ncd"}
for _ten, _f in (("schema", schema_auth), ("resolver", resolver_auth)):
    try:
        _f(ctx)
        _kq = "khong nem"
    except TokenHong:
        _kq = "TokenHong"
    check("10 %s: token xuong dong o giua -> TokenHong (duoc %s)" % (_ten, _kq), _kq == "TokenHong")


# 11. buoc kiem token doc kho (_stock_from_dw -> _token_ok) nhan token da lam sach, cung ham voi header
from app.adapters import dw_reader  # noqa: E402

_real_enabled = dw_reader.enabled
dw_reader.enabled = lambda: True
try:
    for raw, want in (("Bearer xyz", "xyz"), ("  xyz \n", "xyz"), ("Bearer   ", None), (12345, None)):
        seen = []
        svc = ss.SupplyService()

        async def _tok_ok(factory, token, month, _seen=seen):
            _seen.append(token)
            return False

        async def _read(code, month, read=None, period=None):
            return None

        svc._token_ok = _tok_ok
        svc._read_dw = _read
        from _khai_auth import khai_auth  # BAI 54 v4: token = khai bao, khong doc plan
        with khai_auth({"mes_token": raw}):
            try:
                asyncio.run(svc._stock_from_dw({}, "TMS", "2026-08", ""))
            except TokenHong:
                pass  # 12345: khai hong -> khong kiem token (seen rong), luot MES sau se TokenHong
        check("11 _stock_from_dw mes_token=%r -> kiem token bang %r (duoc %r)" % (raw, want, seen),
              seen == ([want] if want else []))
finally:
    dw_reader.enabled = _real_enabled


# 12. mes_api_adapter: token bi tu choi -> MesAuthError (app tra no_permission), khong phai mes_unreachable / 500;
#     trang sau loi -> khong im lang
from app.adapters import data_notes  # noqa: E402
from app.adapters.errors import MesAuthError  # noqa: E402
from app.adapters.mes_api_adapter import ApiDataAdapter  # noqa: E402
import httpx  # noqa: E402


class PageMes:
    def __init__(self, first, second=200):
        self.first, self.second = first, second
        self.auth = []

    async def request(self, method, url, *, params=None, headers=None, **kw):
        self.auth.append((headers or {}).get("Authorization"))
        page = int((params or {}).get("page") or 0)
        code = self.first if page == 0 else self.second
        if code != 200:
            return mes_gateway.CachedResponse(code, json.dumps({"statusCode": "unauthorized_invalid_token"}))
        return mes_gateway.CachedResponse(200, json.dumps(
            {"data": {"content": [{"lineCode": "L%d" % page, "qty": 1}], "totalPages": 2}}))


def run_adapter(first, second=200):
    fm2 = PageMes(first, second)
    mes_gateway.request = fm2.request
    plan = {"endpoint": "/production/search-v2", "method": "GET", "entity": "production", "action": "statistic",
            "filters": {"factoryCode": "TMS", "from": "2026-08-01", "to": "2026-08-31"},
            "auth": {"mes_token": "Bearer U-tok"}}

    async def go():
        data_notes.begin()
        try:
            out = await ApiDataAdapter().execute(plan)
        except BaseException as e:  # noqa: BLE001
            out = e
        return out, data_notes.snapshot()
    try:
        from _khai_auth import khai_auth  # BAI 54 v4: token = khai bao
        with khai_auth(plan.pop("auth")):
            out, snap = asyncio.run(go())
    finally:
        mes_gateway.request = real_req
    return out, snap, fm2


for code in (601, 401, 403):
    out, snap, fm2 = run_adapter(code)
    check("12 trang dau %s -> MesAuthError (duoc %s)" % (code, type(out).__name__), isinstance(out, MesAuthError))
out, snap, fm2 = run_adapter(502)
# B93b (de bai 43 muc 1): MES 5xx khong phai loi ket noi -> HTTPStatusError co ma (app.py tra cau B93)
check("12 trang dau 502 -> HTTPStatusError ma 502 (duoc %s)" % type(out).__name__,
      isinstance(out, httpx.HTTPStatusError) and out.response.status_code == 502)
check("12 header Authorization tu auth 'Bearer U-tok' (%s)" % fm2.auth[:1], fm2.auth[:1] == ["Bearer U-tok"])
out, snap, fm2 = run_adapter(200, 601)
check("12 trang 2 bi 601 -> MesAuthError, khong tra thieu im lang (duoc %s)" % type(out).__name__,
      isinstance(out, MesAuthError))
out, snap, fm2 = run_adapter(200, 500)
check("12 trang 2 bi 500 -> giu trang 1 (duoc %s)" % (type(out).__name__ if not isinstance(out, list) else len(out)),
      isinstance(out, list) and len(out) >= 1)
check("12 trang 2 bi 500 -> danh dau du lieu bi cat (%s)" % snap.get("truncated"),
      any(t.get("pages") == 1 and t.get("total_pages") == 2 for t in (snap.get("truncated") or [])))
out, snap, fm2 = run_adapter(200, 200)
check("12 du 2 trang -> khong danh dau cat (%s)" % snap.get("truncated"), not snap.get("truncated"))

if KNOWN:
    print("Loi da biet (khong tinh): %d" % len(KNOWN))
check("BAI54v4 plan schema / resolver khong mang 'auth' (%d plan)" % len(PLAN_CO_AUTH),
      PLAN_CO_AUTH and not any(PLAN_CO_AUTH))
print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
sys.exit(1 if fails else 0)
