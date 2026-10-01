# -*- coding: utf-8 -*-
"""B10f — ca co tinh lam hong (tester): token nguoi hoi tren duong schema vs duong regex (semantic_resolver)
vs app._mes_user_token, va cach cac adapter dung token do (Bearer, cache).

Khong goi Groq / MES / DB. Chay: python tests/test_b10f_pha.py (tu thu muc Backend).
"""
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


def schema_auth(ctx):
    plan = P._semantic_phase({"_tool_plan": TP, "context": ctx, "user_input": "tồn kho tháng 8/2026"})
    return plan.get("auth") or {}


def resolver_auth(ctx):
    plan = SemanticResolver().resolve({"context": ctx, "user_input": "tồn kho tháng 8/2026"})
    return plan.get("auth") or {}


def app_user_token(context):
    # chep nguyen bieu thuc app.py (_mes_user_token)
    return next((str(context.get(k)).strip() for k in APP_KEYS
                 if isinstance(context.get(k), str) and str(context.get(k)).strip()), None)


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
      % eff(resolver_auth(ctx)), eff(resolver_auth(ctx)) == "real-tok", known=True)

# 4. mesToken khong phai chuoi (so) + mes_token that
ctx = {"factoryCode": "TMS", "mesToken": 12345, "mes_token": "real-tok"}
check("4 schema bo qua mesToken so -> real-tok", eff(schema_auth(ctx)) == "real-tok")
check("4 resolver khop schema (mesToken=12345) -> real-tok (duoc %r)" % eff(resolver_auth(ctx)),
      eff(resolver_auth(ctx)) == "real-tok", known=True)

# 5. chi co context.token: schema dua vao auth.token (thanh Bearer), resolver/app thi khong
ctx = {"factoryCode": "TMS", "token": "chi-token"}
s5, r5, a5 = eff(schema_auth(ctx)), eff(resolver_auth(ctx)), app_user_token(ctx)
check("5 context.token: schema(%r) == resolver(%r)" % (s5, r5), s5 == r5, known=True)
check("5 context.token: neu schema goi MES bang token nay thi app phai coi la token nguoi dung (app=%r)" % a5,
      not s5 or bool(a5), known=True)

# 6. context khong phai dict (Planner goi truc tiep, khong qua app.py)
for bad in (["mesToken", "x"], "mesToken=x", 7):
    try:
        a = schema_auth(bad)
        ok = True
    except Exception as e:  # noqa: BLE001
        ok = False
        a = type(e).__name__
    check("6 schema context=%r khong vang (%s)" % (bad, a), ok, known=True)
    try:
        resolver_auth(bad)
        ok = True
    except Exception as e:  # noqa: BLE001
        ok = False
    check("6 resolver context=%r khong vang" % (bad,), ok)

# 7. externalApiBearer dang "Bearer xxx": header Authorization cua cac adapter
ctx = {"factoryCode": "TMS", "externalApiBearer": "Bearer xyz"}
a7 = eff(schema_auth(ctx))
check("7 schema chep externalApiBearer (%r)" % a7, a7 == "Bearer xyz")


async def headers_of(mod_req, make):
    tok = mod_req.set(a7)
    try:
        return make()
    finally:
        mod_req.reset(tok)


h_sup = asyncio.run(headers_of(ss._REQ_TOKEN, lambda: ss.SupplyService()._headers("/stock-closing-report/search")))
h_wh = asyncio.run(headers_of(wh._REQ_TOKEN, lambda: wh.WhService()._headers("/stock-closing-report/search")
                              if hasattr(wh, "WhService") else {"Authorization": "?"}))
h_oee = asyncio.run(headers_of(oee._REQ_TOKEN, lambda: oee.OeeService()._headers("/x")))
for name, h in (("supply", h_sup), ("wh", h_wh), ("oee", h_oee)):
    check("7 %s: 'Bearer xyz' khong thanh 'Bearer Bearer xyz' (%r)" % (name, h.get("Authorization")),
          h.get("Authorization") == "Bearer xyz", known=True)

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
        t = oee._REQ_TOKEN.set("A")
        try:
            got_a = await svc._fetch_all("TMS", "/x", {"m": 1})
        finally:
            oee._REQ_TOKEN.reset(t)
        t = oee._REQ_TOKEN.set("B")
        try:
            try:
                got_b = await svc._fetch_all("TMS", "/x", {"m": 1})
            except Exception as e:  # noqa: BLE001
                got_b = type(e).__name__
        finally:
            oee._REQ_TOKEN.reset(t)
        return got_a, got_b

    ga, gb = asyncio.run(run9())
    check("9 oee: A lay duoc 1 dong", len(ga) == 1)
    check("9 oee: B khong nhan cache cua A (%r)" % (gb,), gb == "MesAuthError")
    check("9 oee: B thuc su goi MES (%s)" % fm.calls, fm.calls == ["Bearer A", "Bearer B"])
finally:
    mes_gateway.request = real_req

# 10. token co xuong dong O GIUA: duoc chuyen nguyen vao header (httpx se tu choi header) — ghi nhan
ctx = {"factoryCode": "TMS", "mesToken": "ab\ncd"}
a10 = eff(schema_auth(ctx))
check("10 schema: token xuong dong o giua giong resolver (%r vs %r)" % (a10, eff(resolver_auth(ctx))),
      a10 == eff(resolver_auth(ctx)))

if KNOWN:
    print("Loi da biet (khong tinh): %d" % len(KNOWN))
print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
sys.exit(1 if fails else 0)
