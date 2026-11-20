# -*- coding: utf-8 -*-
"""B62y (BAI 45) — tester S1t doc lap cho sun/B62y-s3 @ 5cb2d8a (tang 1: 0 Groq / MES / DB that, MES GIA = httpx
MockTransport dia chi .invalid; khong dung test_b62y / _b62y_cua cua S3).

Luat duoc kiem (de BAI 45 + S1 chot): MOT luat token nguoi hoi cho moi cua = chon_token tren cac ung vien theo thu tu
(plan: mes_token roi token; context /analyze: USER_TOKEN_KEYS):
  - ung vien None / chuoi chi khoang trang (str.strip) = khong gui, xet ung vien sau;
  - ung vien lam sach duoc (cat mep: moi khoang trang Unicode + zero-width/word-joiner/BOM; bo "bearer" + khoang trang
    lap, khong phan biet hoa thuong; con lai toan ASCII 33..126) -> token tran do, thang ung vien hong dung truoc;
  - co >= 1 ung vien gui ma khong cai nao sach -> TokenHong; khong gui gi -> che do dich vu.
ORACLE o duoi viet lai luat nay bang tay (khong goi mes_token), roi so voi tung cua.

  A  Ma tran dang token TU SINH (rong, mep Unicode NEL / U+2028 / U+2029 / U+3000 / NBSP / ZWSP / BOM / \\x1c, "Bearer "
     hoa / thuong / lap / tab / U+3000, token hop le co du ky tu ASCII la, giua co cach / zero-width / NUL / surrogate,
     kieu la so / bool / list / dict / bytes, cap mes_token + token xung dot, auth khong phai dict) x 16 cua:
       plan: oee / wh / supply / views .execute, ApiDataAdapter.execute (san luong / loi), supply._dw_checked, dem_serial, hoi_sau, tra_kho, truy_vet;
       gia tri: oee._fetch_all(token=...), oee / wh / supply ._headers, mes_token.bearer, pick_user_token, khoa_token.
     Moi o == oracle. Hong: TokenHong, 0 luot MES, 0 lan cham cache (oee._cache, gateway _mem_cache, _token_cache).
     Moi o: token (dau hieu "B62YT") khong xuat hien trong log (moi muc, ke ca DEBUG) / ket qua / thong diep loi.
  K  Tro tu Han MOT nguon: 4 diem do o 3 noi (hieu_cau cum_ky "어제<p>", dau_hieu_ca "1조<p>", time_expressions
     duoi / dau since_month "라인<p>") cung nhan / cung tu choi theo danh sach doc tu ontology.yaml CUA CAY DANG CHAY.
     Ban chep ontology tam (them 대로 / 라도, bo 는) trong mkdtemp: ca 3 noi doi theo, khong sua ma.
  N  NEN BAI 45: tu so sanh cach cum so boi chuoi tu dem dai (1..400 tu, tron nhieu tu dem) -> ket qua KHONG phu thuoc
     so tu dem; nv chi la "line 2" -> bo. Do thoi gian tuyen tinh (TUAN_TU).
  E  Dot bien (ban chep app/ trong mkdtemp, chay lai file nay o tien trinh con) -> moi dot bien lam do >= 1 ca hanh vi.
Chay: cd Backend && ../.venv/bin/python tests/test_b62y_tester.py
"""
import contextlib
import asyncio
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
CAY = os.environ.get("B62YT_CAY") or BACKEND
CON = bool(os.environ.get("B62YT_CAY"))
DO_TG = (not CON) or bool(os.environ.get("B62YT_DO"))

MOC = "B62YT"  # moi token nguoi dung deu chua chuoi nay -> tim trong log / ket qua
TA, TB = "TOKGIA-B62YT-AAAA", "TOKGIA-B62YT-BBBB"
TDV = "TOKDV-SVC-0000"  # token dich vu (env), khong chua MOC
LA = MOC + "".join(chr(i) for i in range(33, 127))  # token hop le chua MOI ky tu ASCII in duoc

# ================================================================ ORACLE (viet tay, khong goi app)
_ZW = "​‌‍⁠﻿"


# BAI 54 v3 — ly do khai o file nay: chay() chay thang cac cua (4 execute, dem_serial, hoi_sau, tra_kho, truy_vet) ngoai /analyze; ca 'khong gui token' ky vong token dich vu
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


def _mep(s):
    i, j = 0, len(s)
    while i < j and (s[i].isspace() or s[i] in _ZW):
        i += 1
    while j > i and (s[j - 1].isspace() or s[j - 1] in _ZW):
        j -= 1
    return s[i:j]


def o_sach(v):
    if not isinstance(v, str):
        return None
    s = _mep(v)
    while s[:6].lower() == "bearer" and (len(s) == 6 or s[6].isspace()):
        s = _mep(s[6:])
    return s if s and all(33 <= ord(c) <= 126 for c in s) else None


def o_khong_gui(v):
    return v is None or (isinstance(v, str) and not v.strip())


def oracle(ung):
    hong = False
    for v in ung:
        if o_khong_gui(v):
            continue
        s = o_sach(v)
        if s:
            return "tok:" + s
        hong = True
    return "hong" if hong else "none"


def o_khoa(v):
    s = o_sach(v)
    return hashlib.sha256(s.encode("utf-8")).hexdigest()[:12] if s else "-"


# ================================================================ dang token tu sinh
MEP = ["", " ", "\t", "\n", "\u0085", " ", " ", "　", " ", "​", "﻿", "⁠", "\x1c",
       "　​ ", "﻿ "]
BEARER = ["Bearer ", "bearer ", "BEARER\t", "bEaReR  ", "Bearer　", "Bearer Bearer ", "Bearer bearer ",
          "Bearer  ", "　Bearer "]
KHONG_GUI = [None, "", " ", "\t\n", "\u0085", "　", "  　", " "]
HONG = ["​", "﻿", "​‌⁠", "Bearer ", "Bearer", "bearer", "BEARER  ", "Bearer Bearer",
        "　Bearer ", "Bearer​", TA[:6] + " " + TA[6:], TA[:6] + "​" + TA[6:], TA + "é", "é" + TA,
        "\x00", TA + "\x00", TA + "\x7f", TA[:3] + "\n" + TA[3:], TA[:3] + "　" + TA[3:], "\ud800", TA + "\udfff",
        "Bearer​" + TA, "Bearer:" + " " + TA[:2] + "\t" + TA[2:],
        0, False, True, 1, -1, 1.5, [], {}, [TA], {"t": TA}, b"", b"TOKGIA-B62YT", ("x",)]
TOT = []
for _e in MEP:
    TOT += [_e + TA, TA + _e, _e + TA + _e]
for _b in BEARER:
    TOT += [_b + TA, "　" + _b + TA + " ", _b + LA]
TOT += [LA, " " + LA + "　", "Bearer" + TA, "bearer-" + TA, "Bearer:" + TA, TA.lower(), "x" + MOC]
TOT = list(dict.fromkeys(TOT))
DON = [("kg%d" % i, v) for i, v in enumerate(KHONG_GUI)] + [("h%d" % i, v) for i, v in enumerate(HONG)] + \
      [("t%d" % i, v) for i, v in enumerate(TOT)]
CAP_A = [None, "", "　", "Bearer ", "​", 0, False, TA + "é", "Bearer " + TA, "　" + TA, TA]
CAP_B = [None, "", " ", TB, "bearer\t" + TB, "Bearer ", "﻿" + TB, 0]


def dang_plan():
    """(ten, plan auth, list ung vien cho oracle)."""
    out = []
    for ten, v in DON:
        out.append(("mes:" + ten, {"mes_token": v}, [v, None]))
        out.append(("tok:" + ten, {"token": v}, [None, v]))
    for i, a in enumerate(CAP_A):
        for j, b in enumerate(CAP_B):
            out.append(("cap:%d.%d" % (i, j), {"mes_token": a, "token": b}, [a, b]))
    for ten, auth in (("auth_chuoi", "Bearer " + TA), ("auth_list", [TA]), ("auth_none", None), ("auth_so", 7),
                      ("auth_rong", {})):
        out.append((ten, auth, [None, None]))
    out.append(("khong_auth", "__KHONG__", [None, None]))
    return out


# ================================================================ tien trinh con: probe tren mot cay ma
fails = total = 0
DAT_TEN, TAT_CA, LOI = [], [], []


def check(name, cond, got=None):
    global fails, total
    total += 1
    TAT_CA.append(name)
    if cond:
        DAT_TEN.append(name)
    else:
        fails += 1
        LOI.append("%s -> %s" % (name, repr(got)[:240]))


def _ctx_tu_auth(auth):
    """BAI 54 v4: auth kieu cu -> context yeu cau tuong ung {"mes_token": a, "token": b} -> {"mes_token": a,
    "externalApiToken": b} (cung thu tu ung vien oracle); khong phai dict / "__KHONG__" -> {} (khong gui)."""
    ctx = {}
    if isinstance(auth, dict):
        if "mes_token" in auth:
            ctx["mes_token"] = auth.get("mes_token")
        if "token" in auth:
            ctx["externalApiToken"] = auth.get("token")
    return ctx


def _env():
    os.environ.update({
        "EXTERNAL_API_BASE_URL": "http://mes-gia.invalid",
        "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://mes-a.invalid", "FAC01": "http://mes-a.invalid",
                                             "DJVN": "http://mes-b.invalid", "DJVN1": "http://mes-b.invalid"}),
        "EXTERNAL_API_TOKEN": TDV, "OEE_API_TOKEN": TDV,
        "DW_READ_ENABLED": "0", "REDIS_ENABLED": "false", "TRA_KHO_CHAT": "1", "MES_MAX_PAGES": "2",
        "DATABASE_ENABLED": "false", "DATABASE_URL": "postgresql://b62yt:x@127.0.0.1:1/khong_co",
        "TOOL_SCHEMA_ENABLED": "true"})
    for k in [k for k in os.environ if k.startswith("MES_FACTORY_BASE_URL_")] + [
            "MES_FACTORY_ROUTES", "MES_FACTORY_API_CODES", "MES_API_TOKEN", "MES_FACTORY_DEFAULT_PARAMS",
            "HIEU_CAU_KHUNG", "KIEM_SO_CHAN"]:
        os.environ.pop(k, None)


def con_token():
    """Phan A."""
    import logging
    import traceback
    LOG = []

    # bat MOI ban ghi log (moi muc, moi logger, ke ca propagate=False) — khong in ra dau ca
    def _call(self, record):
        try:
            s = record.getMessage()
        except Exception:  # noqa: BLE001
            s = repr(record.msg) + repr(record.args)
        if record.exc_info:
            s += "".join(traceback.format_exception(*record.exc_info))
        LOG.append(s)
    logging.disable(logging.NOTSET)
    logging.Logger.callHandlers = _call
    logging.Logger.isEnabledFor = lambda self, level: True

    import httpx
    from app.adapters import mes_gateway as mg, oee_service, wh_service, supply_service, views_service, dw_reader
    from app.adapters import mes_token, auth_plan
    from app.adapters import dem_serial_service as ds, hoi_sau_service as hs, tra_kho_service as tk
    from app.adapters import truy_vet_service as tv

    OPS, HTTP = [], []

    class Rec(dict):
        def get(self, k, d=None):
            OPS.append(("doc", self.ten))
            return super().get(k, d)

        def __getitem__(self, k):
            OPS.append(("doc", self.ten))
            return super().__getitem__(k)

        def __contains__(self, k):
            OPS.append(("doc", self.ten))
            return super().__contains__(k)

        def __setitem__(self, k, v):
            OPS.append(("ghi", self.ten))
            super().__setitem__(k, v)

        def pop(self, k, *d):
            OPS.append(("xoa", self.ten))
            return super().pop(k, *d)

        def setdefault(self, k, d=None):
            OPS.append(("ghi", self.ten))
            return super().setdefault(k, d)

    def rec(ten):
        r = Rec()
        r.ten = ten
        return r

    def handler(req):
        HTTP.append(req.headers.get("Authorization"))
        rows = [] if int(req.url.params.get("page") or 0) else [{
            "lineCode": "L1", "lineName": "Line 1", "processName": "P", "equipmentName": "M", "equipmentCode": "M01",
            "materialCode": "MAT", "materialName": "Mat", "partnerName": "Ptn", "itemCode": "I", "itemName": "It",
            "warehouseName": "W", "factoryCode": "FAC01", "workDate": "2026-08-03", "date": "2026-08-03", "qty": 5,
            "quantity": 5, "stockQty": 5, "planQty": 10, "actualQty": 8, "goodQty": 7, "status": "DONE",
            "serialNo": "S1", "lotNo": "LOT1"}]
        return httpx.Response(200, json={"data": rows, "content": rows, "totalPages": 1, "totalElements": len(rows)})

    goc_ac = httpx.AsyncClient

    class AC(goc_ac):
        def __init__(self, *a, **k):
            k["transport"] = httpx.MockTransport(handler)
            super().__init__(*a, **k)
    httpx.AsyncClient = AC
    mg.httpx.AsyncClient = AC
    mg._mem_cache = rec("gw")
    supply_service._token_cache = rec("tokc")
    so = oee_service.get_oee_service()
    so._cache = rec("oee")
    sup = supply_service.get_supply_service()
    goc_tok_ok = sup._token_ok

    class Dung(BaseException):  # BaseException: tra_kho boc `except Exception`
        pass

    async def tok_ok(factory, token, month):  # kiem token THAT voi MES gia, roi dung truoc khi doc kho
        await goc_tok_ok(factory, token, month)
        raise Dung()
    sup._token_ok = tok_ok

    async def gm(text, fac, token=None):
        return {"ma": "M01", "ten": "May 01", "process_id": 7, "so_may": 1}
    ds.giai_may = gm

    def xoa():
        dict.clear(so._cache)
        dict.clear(mg._mem_cache)
        dict.clear(supply_service._token_cache)
        try:
            mg._flight_locks.clear()
        except Exception:  # noqa: BLE001
            pass

    F = {"factoryCode": "TMS", "from": "2026-08-01", "to": "2026-08-05"}

    def plan(cua, auth):
        p = {
            "oee": {"filters": dict(F), "fixed_params": {"view": "oee"}, "raw_query": "oee line"},
            # E759 (GS E555/E312-A1): a gr plan without the receipt type asks
            # back (wh_hoi_loai) before any MES fetch; the direct plan carries
            # the type itself as _scope (wh_service.execute reads it from the
            # plan). Receipts are purchase.
            "wh": {"filters": dict(F), "fixed_params": {"view": "gr"}, "raw_query": "nhap kho",
                   "_scope": {"loai_nhap": "PURCHASE"}},
            "supply": {"filters": {"factoryCode": "TMS", "from": "2026-08-01"}, "fixed_params": {"view": "stock"},
                       "raw_query": "ton kho"},
            "views": {"filters": dict(F), "fixed_params": {"view": "inbound"}, "raw_query": "hang ve"},
            "dw_checked": {"filters": {"factoryCode": "TMS"}},
            "dem_serial": {"filters": {"factoryCode": "TMS"},
                           "args": {"ngay": "2026-08-01", "gio_tu": "08:00", "gio_den": "10:00"},
                           "text": "dem serial may 01 8h den 10h ngay 2026-08-01", "locale": "vi"},
            "hoi_sau": {"filters": {"factoryCode": "TMS", "chiSo": "loi", "lineCode": "LINE1", "from": "2026-08-01",
                                    "to": "2026-08-02"}, "locale": "vi"},
            "truy_vet": {"filters": {"factoryCode": "TMS"}, "args": {"chieu": "nguoc", "ten": "label_no",
                                                                    "ma": "ABC123"}},
            "tra_kho": {"filters": {"factoryCode": "TMS", "from": "2026-08-01", "to": "2026-08-02"}, "locale": "vi"},
            # cua san luong / loi (ApiDataAdapter._execute_api) — cua lon nhat, phai cung luat
            "mes_api": {"entity": "production", "endpoint": "/api/v1/report/production", "method": "GET",
                        "filters": dict(F)},
        }[cua]
        if auth != "__KHONG__":
            p["auth"] = auth
        return p

    CUA_PLAN = ("oee", "wh", "supply", "views", "mes_api", "dw_checked", "dem_serial", "hoi_sau", "tra_kho",
                "truy_vet")
    CUA_KHO = ("hoi_sau", "tra_kho", "truy_vet", "dw_checked")

    async def _goi_plan(cua, auth):
        p = plan(cua, auth)
        if cua == "oee":
            return await so.execute(p)
        if cua == "wh":
            return await wh_service.get_wh_service().execute(p)
        if cua == "supply":
            return await sup.execute(p)
        if cua == "views":
            return await views_service.ViewsService().execute(p)
        if cua == "mes_api":
            from app.adapters.mes_api_adapter import ApiDataAdapter
            return await ApiDataAdapter().execute(p)
        if cua == "dw_checked":
            return await sup._dw_checked(p, "TMS", "2026-08")
        if cua == "dem_serial":
            return await ds.chay(p)
        return await {"hoi_sau": hs, "tra_kho": tk, "truy_vet": tv}[cua].chay(p)

    def chay(coro_fn, ctx):
        """BAI 54 v4: khai bao nguoi hoi la nguon token DUY NHAT -> moi luot goi thang cua KHAI nguoi hoi tu ctx
        (plan["auth"] van gan trong ke hoach de chung minh plan khong con la nguon)."""
        xoa()
        n_ops, n_http, n_log = len(OPS), len(HTTP), len(LOG)
        lp = asyncio.new_event_loop()
        exc, kq = None, None
        try:
            with auth_plan.nguoi_hoi(ctx):
                kq = lp.run_until_complete(coro_fn())
        except BaseException as e:  # noqa: BLE001
            exc = e
        finally:
            lp.close()
        try:
            tai = json.dumps(kq, default=str, ensure_ascii=False)
        except Exception:  # noqa: BLE001
            tai = repr(kq)
        if exc is not None:
            tai += " | " + type(exc).__name__ + ": " + str(exc) + repr(getattr(exc, "args", ()))
            for a in ("vi", "en", "ly_do", "code"):
                tai += " " + str(getattr(exc, a, ""))
        return {"exc": exc, "kq": kq, "tai": tai, "ops": OPS[n_ops:], "http": HTTP[n_http:], "log": LOG[n_log:]}

    def ket_qua(cua, r):
        e = r["exc"]
        if isinstance(e, mes_token.TokenHong):
            return "hong"
        if type(e).__name__ == "CanDangNhapMes" and not r["http"]:
            return "can_dang_nhap"  # B111: luot hoi khong token -> 0 luot MES
        auths = set(r["http"])
        if auths:
            if len(auths) > 1:
                return "loi:nhieu_header:%r" % sorted(auths)
            a = auths.pop() or ""
            if a == "Bearer " + TDV:
                return "none"
            return ("tok:" + a[len("Bearer "):]) if a.startswith("Bearer ") else "loi:header:%r" % a
        ly = getattr(e, "ly_do", None) or getattr(e, "code", None)
        if cua in CUA_KHO and (ly == "khong_token" or (cua == "dw_checked" and e is None)):
            return "none"
        return "loi:%s:%s" % (type(e).__name__ if e else "-", ly)

    def kiem_chung(ten_o, r, mong):
        check("A %s: token khong lo trong log" % ten_o, not any(MOC in s for s in r["log"]),
              [s for s in r["log"] if MOC in s][:1])
        check("A %s: token khong lo trong ket qua / loi" % ten_o, MOC not in r["tai"], r["tai"][:200])
        if mong in ("hong", "can_dang_nhap"):
            check("A %s: %s -> 0 luot MES" % (ten_o, mong), not r["http"], r["http"])
            check("A %s: %s -> 0 lan cham cache" % (ten_o, mong), not r["ops"], r["ops"][:4])

    dw_goc = dw_reader.enabled
    for ten, auth, ung in dang_plan():
        mong = oracle(ung)
        if mong == "none":
            # B111 (doi ky vong, chu SP 25/10): khong gui token -> can dang nhap MES, 0 luot MES (truoc: token dich vu)
            mong = "can_dang_nhap"
        for cua in CUA_PLAN:
            dw_reader.enabled = (lambda: True) if cua in CUA_KHO else dw_goc
            r = chay(lambda: _goi_plan(cua, auth), _ctx_tu_auth(auth))
            got = ket_qua(cua, r)
            o = "%s|%s" % (cua, ten)
            if cua == "dw_checked" and mong == "hong":
                # _dw_checked la cua TRONG (moi cua ngoai da nem TokenHong truoc khi goi): token hong -> khong doc kho
                # (None = lui ve API, noi cua ngoai nem TokenHong) hoac TokenHong; 0 MES / 0 cache kiem o duoi
                check("A %s: hong -> TokenHong hoac khong doc kho" % o, got in ("hong", "none"), got)
            else:
                check("A %s == oracle %s" % (o, mong), got == mong, got)
            kiem_chung(o, r, mong)
    dw_reader.enabled = dw_goc

    # cua theo GIA TRI
    def headers_cua(ten_svc, v):
        svc = {"oee": so, "wh": wh_service.get_wh_service(), "supply": sup}[ten_svc]
        try:
            with auth_plan.nguoi_hoi({"mes_token": v}):  # BAI 54 v4: header doc khai bao; v chi la khang dinh
                h = svc._headers("/x", v)["Authorization"]
        except mes_token.TokenHong:
            return "hong"
        if h == "Bearer " + TDV:
            return "none"
        return ("tok:" + h[7:]) if h.startswith("Bearer ") else "loi:%r" % h

    def bearer_cua(v):
        try:
            h = mes_token.bearer(v)
        except mes_token.TokenHong:
            return "hong"
        if h == "Bearer ":
            return "none"
        return ("tok:" + h[7:]) if h.startswith("Bearer ") else "loi:%r" % h

    def pick_cua(ctx):
        try:
            t = mes_token.pick_user_token(ctx)
        except mes_token.TokenHong:
            return "hong"
        return "none" if t is None else ("tok:" + t if isinstance(t, str) else "loi:%r" % (t,))

    for ten, v in DON:
        mong = oracle([v])
        for cua, f in (("oee._headers", lambda: headers_cua("oee", v)), ("wh._headers", lambda: headers_cua("wh", v)),
                       ("supply._headers", lambda: headers_cua("supply", v)), ("bearer", lambda: bearer_cua(v)),
                       ("pick_user_token", lambda: pick_cua({"mesToken": v}))):
            n_log = len(LOG)
            try:
                got = f()
            except Exception as e:  # noqa: BLE001
                got = "can_dang_nhap" if type(e).__name__ == "CanDangNhapMes" else "loi:%s" % type(e).__name__
            # B111 (doi ky vong): khong token -> header cua dich vu (doc khai bao nguoi hoi) nem CanDangNhapMes
            # (truoc: header token dich vu = "none"); bearer / pick_user_token la ham thuan, van "none".
            mong_c = "can_dang_nhap" if (mong == "none" and cua.endswith("._headers")) else mong
            check("A %s|%s == oracle %s" % (cua, ten, mong_c), got == mong_c, got)
            check("A %s|%s: token khong lo trong log" % (cua, ten), not any(MOC in s for s in LOG[n_log:]))
        try:
            k = auth_plan.khoa_token(v)
        except Exception as e:  # noqa: BLE001
            k = "loi:%s" % type(e).__name__
        check("A khoa_token|%s == oracle" % ten, k == o_khoa(v), (k, o_khoa(v)))

        async def _fa():
            return await so._fetch_all("TMS", "/p/b62yt", {"k": 1}, v)
        r = chay(_fa, {"mes_token": v})
        got = ket_qua("oee._fetch_all", r)
        mong_f = "can_dang_nhap" if mong == "none" else mong  # B111: khong token -> 0 MES, khong cache
        check("A oee._fetch_all(token)|%s == oracle %s" % (ten, mong_f), got == mong_f, got)
        kiem_chung("oee._fetch_all|" + ten, r, mong_f)
    for i, a in enumerate(CAP_A):
        for j, b in enumerate(CAP_B):
            mong = oracle([a, b])
            got = pick_cua({"mesToken": a, "mes_token": b})
            check("A pick_user_token|cap:%d.%d == oracle %s" % (i, j, mong), got == mong, got)


# ---------------------------------------------------------------- K. tro tu Han
def _tach_duoc(p, ds):
    """p ghep duoc tu >= 1 phan tu cua ds (oracle viet tay)."""
    ok = [True] + [False] * len(p)
    for i in range(1, len(p) + 1):
        ok[i] = any(ok[i - len(t)] for t in ds if t and len(t) <= i and p[i - len(t):i] == t)
    return bool(p) and ok[len(p)]


def con_tro_tu():
    import logging
    import yaml
    logging.disable(logging.CRITICAL)
    from app.planner import hieu_cau as hc, dau_hieu_ca as dh, time_expressions as te
    with open(os.path.join(CAY, "app", "config", "ontology.yaml"), encoding="utf-8") as fh:
        ds = [str(x) for x in (yaml.safe_load(fh).get("khung") or {}).get("tro_tu_han") or []]
    check("K ontology co tro_tu_han", len(ds) >= 10, ds)

    def p_hc(p):
        try:
            r = hc.kiem_yeu_cau({"kind": "data", "tool": "san_luong", "args": {}, "cum_ky_nguyen_van": "어제"},
                                "어제%s 생산량" % p) or {}
        except Exception as e:  # noqa: BLE001
            return "LOI " + repr(e)
        return r.get("cum_ky_nguyen_van") == "어제"

    def p_ca(p):
        return dh.loai_ca("1조%s 생산량" % p) == dh.CA_CU_THE

    def _since(c):
        return [(x["key"], x["loai"]) for x in te.hieu_thoi_gian(c) if x["key"] == "since_month"]

    def p_te_duoi(p):
        return _since("9월 초부터 지금 라인%s" % p) == [("since_month", "moc")]

    def p_te_dau(p):
        return _since("라인%s 9월 초부터 지금" % p) == [("since_month", "moc")]

    NOI = (("hieu_cau", p_hc), ("dau_hieu_ca", p_ca), ("time_duoi", p_te_duoi), ("time_dau", p_te_dau))
    # doi chung: khong tro tu thi ca 4 diem do deu nhan (cau goc dung) / mot am tiet la thi ca 4 tu choi
    for ten, f in NOI:
        check("K %s: khong duoi -> nhan" % ten, f("") is True, f(""))
    ung = list(ds) + [a + b for a in ds[:8] for b in ("도", "는", "만", "부터")] + \
        ["대로", "라도", "께서", "는", "은", "다", "량", "는다", "에서다", "부", "까", "이다", "고"]
    for p in dict.fromkeys(ung):
        mong = _tach_duoc(p, ds)
        kq = {ten: f(p) for ten, f in NOI}
        for ten, v in kq.items():
            check("K %s '%s' -> %s" % (ten, p, "nhan" if mong else "tu choi"), v is mong, v)
        check("K ba noi cung ket qua '%s'" % p, len(set(map(repr, kq.values()))) == 1, kq)
    print("@@K=" + json.dumps({"ds": ds}, ensure_ascii=False))


# ---------------------------------------------------------------- N. tu dem dai
def con_tu_dem():
    import logging
    logging.disable(logging.CRITICAL)
    from app.planner import hieu_cau as hc

    def ng(cau, nv, lenh=None):
        try:
            r = hc.kiem_khung({"kind": "data", "tool": "oee", "args": {}, "khung": {
                "loai_cau": "lenh_nguong", "lenh_nguong": {"che_do": "ra_lenh", "nguyen_van": lenh or cau,
                                                           "nguong": [{"nguyen_van": nv, "gia_tri": 999}]}}},
                cau, {}) or {}
        except Exception as e:  # noqa: BLE001
            return "LOI " + repr(e)
        return [x.get("gia_tri") for x in (r.get("lenh_nguong") or {}).get("nguong") or []]

    CHUOI = {"muc": " mức", "tron": " mức the of là", "khong_dau": " muc nguong la", "en": " the of a"}
    for ten, d in CHUOI.items():
        for k in (1, 2, 5, 14, 16, 40, 120, 400):
            dem = d * k
            for so_sanh in ("dưới", "trên", "below"):
                cau = "line 2 %s%s 80%%" % (so_sanh, dem)
                check("N %s x%d %s: nv '80%%' -> [80]" % (ten, k, so_sanh), ng(cau, "80%", "80%") == [80.0],
                      ng(cau, "80%", "80%"))
                check("N %s x%d %s: nv 'line 2' -> []" % (ten, k, so_sanh), ng(cau, "line 2", "line 2") == [],
                      ng(cau, "line 2", "line 2"))
            # khong co tu so sanh truoc chuoi tu dem: ket qua bang dung khi chi co 1 tu dem (khong phu thuoc do dai)
            c1, ck_ = "line 2 xem%s 80%%" % d, "line 2 xem%s 80%%" % dem
            check("N %s x%d khong tu so sanh: bang ban 1 tu dem" % (ten, k),
                  ng(ck_, "80%", "80%") == ng(c1, "80%", "80%"), (ng(ck_, "80%", "80%"), ng(c1, "80%", "80%")))
    # tu dem dinh tu khac khong phai tu dem ("kiemmức") -> cat chuoi, giong ban khong co tu so sanh
    a = ng("line 2 dưới mức kiemmức 80%", "80%", "80%")
    b = ng("line 2 xem kiemmức 80%", "80%", "80%")
    check("N tu dem dinh tu khac: khong lui qua", a == b, (a, b))

    if not DO_TG:
        return

    def xoa():
        for f in ("_cum_cau", "_tu_chuan", "_don_vi_nhan", "_tro_tu_han"):
            c = getattr(getattr(hc, f, None), "cache_clear", None)
            if c:
                c()

    def do(f, n):
        best = None
        for _ in range(1 if CON else 3):
            xoa()
            t = time.perf_counter()
            f(n)
            s = time.perf_counter() - t
            best = s if best is None else min(best, s)
        return best

    DANG = [
        ("mot chuoi tu dem dai", lambda n: ng("line 2 dưới" + " mức" * (n // 5) + " 80%", "80%", "80%")),
        ("nhieu cum, moi cum 20 tu dem", lambda n: ng(("dưới" + " mức" * 20 + " 80%, ") * (n // 110), "80%", "80%")),
        ("nhieu cum so sau tu dem, khong so sanh", lambda n: ng(("mức " * 5 + "1 ") * (n // 32), "1", "1")),
        ("tu dem tron dai", lambda n: ng("below" + " the of a" * (n // 9) + " 80%", "80%", "80%")),
    ]
    ng("dưới 80%", "dưới 80%")
    for ten, f in DANG:
        t = []
        for n in (30000, 60000, 120000):
            t.append(do(f, n))
            if t[-1] > 5:
                t += [t[-1] * 16] * (3 - len(t))
                break
        tl = t[2] / max(t[0], 0.005)
        check("N thoi gian %s: t(120k)/t(30k) < 8 va t(120k) < 2 s" % ten, tl < 8 and t[2] < 2,
              "30k/60k/120k = %.3f/%.3f/%.3f s" % tuple(t))
        if True:  # tien trinh con in, cha chep lai dong "DO"
            print("DO  %s: 30k/60k/120k = %.3f/%.3f/%.3f s, ty le %.1f" % (ten, t[0], t[1], t[2], tl))


def con_main():
    sys.path.insert(0, CAY)
    _env()
    phan = os.environ.get("B62YT_PHAN", "AKN")
    if "A" in phan:
        con_token()
    if "K" in phan:
        con_tro_tu()
    if "N" in phan:
        con_tu_dem()
    sys.stdout.write("@@@" + json.dumps({"dat": DAT_TEN, "tat_ca": TAT_CA, "loi": LOI[:40]}, ensure_ascii=True)
                     + "\n")


# ================================================================ phan chinh
AD = "app/adapters/"
DOT_BIEN = [
    # BAI 54 v5: token_tu_plan da xoa -> dot bien "nuot hong" viet bang auth_plan.token_va_hong()[0] (cung hanh vi)
    # (ten, file, [(cu, moi)]) — moi chuoi cu phai xuat hien DUNG 1 lan
    # BAI 54 v4: token_nguoi_hoi(plan) / token_va_hong(plan) / _REQ_TOKEN da bo (khai bao la nguon duy nhat, header
    # MES o MOT ham auth_plan.authorization) -> neo doi sang code moi; y nghia moi dot bien giu nguyen.
    ("hoi_sau dung luat rieng (token hong -> khong_token)", AD + "hoi_sau_service.py",
     [("token = auth_plan.token_nguoi_hoi()", "token = auth_plan.token_va_hong()[0]")]),
    ("truy_vet dung luat rieng (token hong -> khong_token)", AD + "truy_vet_service.py",
     [("token = auth_plan.token_nguoi_hoi()", "token = auth_plan.token_va_hong()[0]")]),
    ("dem_serial tu lam sach (clean(mes_token) or clean(token), kieu cu)", AD + "dem_serial_service.py",
     [("token = auth_plan.token_nguoi_hoi()",
       "token = mes_token.clean((plan.get(\"auth\") or {}).get(\"mes_token\")) or "
       "mes_token.clean((plan.get(\"auth\") or {}).get(\"token\"))")]),
    ("wh tu dung header (bo khai bao, luat rieng)", AD + "wh_service.py",
     [("auth_plan.authorization(self._token, token)", "mes_token.bearer(token, self._token)")]),
    ("supply bo TokenHong (xuong token dich vu)", AD + "supply_service.py",
     [("auth_plan.authorization(self._token, token)", "mes_token.bearer(auth_plan.token_va_hong()[0], self._token)")]),
    ("mep: _EDGE ve ban cu (khong cat NEL / U+2028 / U+3000)", AD + "mes_token.py",
     [("_EDGE = \"\".join(chr(i) for i in range(0x3001) if chr(i).isspace()) + \"\\u200b\\u200c\\u200d\\u2060\\ufeff\"",
       "_EDGE = \" \\t\\r\\n\\v\\f\\u00a0\\u200b\\u200c\\u200d\\u2060\\ufeff\"")]),
    ("khoa_token dung str.strip rieng", AD + "auth_plan.py",
     [("s = mes_token.clean(token)", "s = token.strip() if isinstance(token, str) else None")]),
    ("bearer() tu lam sach rieng (khong bo 'Bearer ')", AD + "mes_token.py",
     [("    for c in candidates:\n        if rong(c):\n            continue\n        t = clean(c)",
       "    for c in candidates:\n        if rong(c):\n            continue\n"
       "        t = c.strip() if isinstance(c, str) and c.strip().isascii() and c.strip().isprintable() else None")]),
    ("pick_user_token luat rieng (hong -> None)", AD + "mes_token.py",
     [("    return chon_token(gia_tri_token_ctx(ctx))",
       "    return clean(ctx.get(\"mesToken\")) or clean(ctx.get(\"mes_token\"))")]),
    ("log ghi token khi khong phai ASCII", AD + "mes_token.py",
     [("(dai %d) -> bo qua\", len(s))", "(%r) -> bo qua\", s)")]),
    ("time_expressions tu khai tro tu (danh sach cu)", "app/planner/time_expressions.py",
     [("    g = tro_tu_han_nhom()\n", "    g = \"(?:\" + \"|\".join(\"은 는 이 가 을 를 의 도 만 요 에서 에\".split()) + \")*\"\n")]),
    ("dau_hieu_ca tu khai tro tu (danh sach cu)", "app/planner/dau_hieu_ca.py",
     [("    return r\"(?:별)?\" + tro_tu_han_nhom()",
       "    return r\"(?:별)?(?:에서|에|의|는|은|가|이|별|만|로|와|과|랑|도|부터|까지)\"")]),
    ("tro_tu_han_nhom ghim danh sach luc viet (khong doc ontology)", "app/planner/hieu_cau.py",
     [("    return _tro_tu_han(tuple(_chuoi_list(_khung_ontology().get(\"tro_tu_han\"))))",
       "    return _tro_tu_han(tuple(\"은 는 이 가 을 를 의 에 에서 에게 한테 께 도 만 로 으로 와 과 랑 이랑 하고 부터 까지 "
       "보다 처럼 마다 밖에 조차 마저 뿐 이나 나 요\".split()))")]),
    ("NEN: cua so co dinh 64 truoc cum so", "app/planner/hieu_cau.py",
     [("    j = _lui_tu_dem(n, m.start(), dem)\n", "    j = max(_lui_tu_dem(n, m.start(), dem), m.start() - 64)\n")]),
    ("NEN: lui tu dem quet ca tien to (bac hai)", "app/planner/hieu_cau.py",
     [("        while j > 0 and n[j - 1].isspace():",
       "        while j > 0 and n[j - 1].isspace() and n[:j].split() is not None:")]),
    ("NEN: lui toi da 1 tu dem", "app/planner/hieu_cau.py",
     [("            return j\n        j -= len(w)", "            return j\n        return j - len(w)")]),
]
DOT_BIEN_DO = {"NEN: lui tu dem quet ca tien to (bac hai)"}
# dot bien tro tu: chay THEM phan K tren ban chep co ontology tam — noi ghim danh sach luc viet chi lo ra khi ontology
# doi (tren ontology goc danh sach ghim trung het)
DOT_BIEN_ONT = {"time_expressions tu khai tro tu (danh sach cu)", "dau_hieu_ca tu khai tro tu (danh sach cu)",
                "tro_tu_han_nhom ghim danh sach luc viet (khong doc ontology)"}
# ontology tam (ban chep): them 2 tro tu moi, bo 1 tro tu dang co -> 3 noi phai doi theo, khong sua ma
ONT_CU = "tro_tu_han: [은, 는, "
ONT_MOI = "tro_tu_han: [대로, 라도, 은, "


def chay_con(cay, phan="AKN", do_tg=False):
    env = dict(os.environ, B62YT_CAY=cay, B62YT_PHAN=phan)
    env.pop("B62YT_DO", None)
    if do_tg:
        env["B62YT_DO"] = "1"
    try:
        r = subprocess.run([sys.executable, os.path.join(HERE, "test_b62y_tester.py")], cwd=cay, capture_output=True,
                           text=True, timeout=900, env=env)
        out, err = r.stdout, r.stderr
    except subprocess.TimeoutExpired:
        return None, "", "TIMEOUT 900 s"
    dong = [x for x in out.splitlines() if x.startswith("@@@")]
    k = [x for x in out.splitlines() if x.startswith("@@K=")]
    if not dong:
        return None, out, err[-600:]
    kq = json.loads(dong[-1][3:])
    if k:
        kq["K"] = json.loads(k[-1][4:])
    return kq, out, err


def chep(tmp, ten):
    d = os.path.join(tmp, ten)
    shutil.rmtree(d, ignore_errors=True)
    shutil.copytree(os.path.join(BACKEND, "app"), os.path.join(d, "app"), ignore=shutil.ignore_patterns("__pycache__"))
    return d


def sua(d, rel, cap):
    f = os.path.join(d, rel)
    with open(f, encoding="utf-8") as fh:
        s = fh.read()
    for cu, moi in cap:
        if s.count(cu) != 1:
            return "moc '%s' xuat hien %d lan" % (cu[:60], s.count(cu))
        s = s.replace(cu, moi, 1)
    with open(f, "w", encoding="utf-8") as fh:
        fh.write(s)
    return None


def main():
    t0 = time.time()
    tong = {"loi": 0, "ca": 0}

    def ck(name, cond, got=None):
        tong["ca"] += 1
        if not cond:
            tong["loi"] += 1
            print("SAI ", name, "->", repr(got)[:300])

    goc, out, err = chay_con(BACKEND, do_tg=True)
    if goc is None:
        print("HONG — tien trinh con vo tren cay hien tai:", err)
        sys.exit(1)
    for x in out.splitlines():
        if x.startswith("DO  "):
            print(x)
    for x in goc["loi"]:
        print("SAI ", x)
    tong["ca"] += len(goc["tat_ca"])
    tong["loi"] += len(goc["tat_ca"]) - len(goc["dat"])
    print("A/K/N tren cay hien tai: %d/%d ca dat" % (len(goc["dat"]), len(goc["tat_ca"])))
    GOC = set(goc["dat"])
    GOC_ONT = set()
    ds_goc = (goc.get("K") or {}).get("ds") or []

    tmp = tempfile.mkdtemp(prefix="sun_b62yt_")
    try:
        # ---- K: ontology tam (ban chep), ma giu nguyen
        d = chep(tmp, "ont")
        loi = sua(d, "app/config/ontology.yaml", [(ONT_CU, ONT_MOI)])
        ck("K ontology tam: sua duoc ban chep", loi is None, loi)
        if loi is None:
            kq, _, err = chay_con(d, phan="K")
            ck("K ontology tam: tien trinh con chay", kq is not None, err)
            if kq is not None:
                GOC_ONT = set(kq["dat"])
                ds = kq["K"]["ds"]
                ck("K ontology tam: danh sach doc tu ban chep (them 대로/라도, bo 는)",
                   "대로" in ds and "라도" in ds and "는" not in ds and "는" in ds_goc, ds[:5])
                ck("K ontology tam: moi ca dat (3 noi theo ontology moi)", len(kq["dat"]) == len(kq["tat_ca"]),
                   kq["loi"][:3])
                for p, mong in (("대로", "nhan"), ("라도", "nhan"), ("는", "tu choi"), ("대로는", "tu choi"),
                                ("은", "nhan")):
                    for noi in ("hieu_cau", "dau_hieu_ca", "time_duoi", "time_dau"):
                        ten = "K %s '%s' -> %s" % (noi, p, mong)
                        ck(ten + " (ontology tam)", ten in kq["dat"], ten in kq["tat_ca"])
                # tren cay goc cac ca nay nguoc lai
                for p, mong in (("대로", "tu choi"), ("라도", "tu choi"), ("는", "nhan")):
                    for noi in ("hieu_cau", "dau_hieu_ca", "time_duoi", "time_dau"):
                        ten = "K %s '%s' -> %s" % (noi, p, mong)
                        ck(ten + " (ontology goc)", ten in GOC, ten)

        # ---- E: dot bien
        bat = 0
        for ten, rel, cap in DOT_BIEN:
            d = chep(tmp, "db")
            loi = sua(d, rel, cap)
            ck("E dot bien '%s' ap duoc" % ten, loi is None, loi)
            if loi:
                continue
            kq, _, err = chay_con(d, do_tg=ten in DOT_BIEN_DO)
            if kq is None:
                do_ = ["(tien trinh con vo / qua gio: %s)" % err.strip()[-120:]]
            else:
                do_ = sorted((GOC & set(kq["tat_ca"])) - set(kq["dat"]))
            if ten in DOT_BIEN_ONT:
                loi2 = sua(d, "app/config/ontology.yaml", [(ONT_CU, ONT_MOI)])
                kq2, _, err2 = chay_con(d, phan="K") if loi2 is None else (None, "", loi2)
                if kq2 is None:
                    do_ = do_ + ["(ontology tam: tien trinh con vo: %s)" % str(err2).strip()[-120:]]
                else:
                    do_ = do_ + ["[ontology tam] " + x for x in sorted((GOC_ONT & set(kq2["tat_ca"])) - set(kq2["dat"]))]
            bat += bool(do_)
            print("DB  %-62s do %4d ca%s" % (ten, len(do_), (" — vd: " + do_[0][:90]) if do_ else ""))
            ck("E dot bien '%s' bi bat" % ten, len(do_) >= 1, err[-300:] if kq is None else "")
        print("GHI CHU  dot bien bi bat %d/%d" % (bat, len(DOT_BIEN)))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("thoi gian %.0f s" % (time.time() - t0))
    print("%s — %d loi / %d ca" % ("DAT" if tong["loi"] == 0 else "HONG", tong["loi"], tong["ca"]))
    sys.exit(1 if tong["loi"] else 0)


if __name__ == "__main__":
    if CON:
        con_main()
    else:
        main()
