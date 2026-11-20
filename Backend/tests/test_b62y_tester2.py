# -*- coding: utf-8 -*-
"""B62y (BAI 45 SUA) — tester 2 doc lap cho sun/B62y-s3 @ b996acd (tang 1: 0 Groq / MES / DB that; MES GIA = httpx
MockTransport dia chi .invalid; khong dung _b62y_cua / test_b62y / test_b62y_tester).

Lan cham truoc (fb63103) HONG vi cua san luong / loi ApiDataAdapter._execute_api con luat token rieng. Bo nay kiem
MOI duong ra MES ben trong cua do (khong chi duong GET endpoint), cung cac nhanh adapter=oee/wh/supply/views di qua
ApiDataAdapter.execute, theo MOT luat token nguoi hoi (auth_plan.token_nguoi_hoi = mes_token.chon_token + clean).

ORACLE viet tay (khong goi app): ung vien = [auth.mes_token, auth.token] neu auth la dict, khong thi [];
  - None / chuoi chi khoang trang (str.strip) = khong gui -> xet ung vien sau;
  - lam sach: cat mep (moi ky tu isspace + ZWSP/ZWNJ/ZWJ/WJ/BOM), bo "bearer"+khoang trang lap (khong phan biet hoa
    thuong), con lai phai toan ASCII 33..126 -> token tran, THANG ung vien hong dung truoc;
  - co >= 1 ung vien gui ma khong cai nao sach -> TokenHong (0 luot MES, 0 lan kiem token kho); khong gui -> token
    dich vu (env EXTERNAL_API_TOKEN).

  G  Cua x dang token: 8 duong trong ApiDataAdapter.execute (GET endpoint, POST endpoint, POST base /report khong
     endpoint, action production_order_search, phan trang trang 2, ghep line cho loi (lenh PO thu hai), duong kho loi
     B09d1 va lenh SX B09d2 qua supply._dw_checked) + 4 nhanh adapter=oee/wh/supply/views. Moi o: moi header
     Authorization gui MES == oracle; hong -> TokenHong, 0 MES, 0 kiem token kho; token khong lo trong log / loi.
  S  Token dich vu bien: dich vu rong / hong / "Bearer x" x token nguoi hoi rong / hong / tot.
  T  Tinh: khong cho nao trong app/ tu doc plan["auth"]["mes_token"|"token"] ngoai auth_plan (danh sach trang ghi ro).
  E  Dot bien (ban chep app/ trong mkdtemp, chay lai file nay o tien trinh con): tra lai luat token rieng o MOT cua
     -> phai lam do >= 1 ca.
Chay: cd Backend && ../.venv/bin/python tests/test_b62y_tester2.py
"""
import contextlib
import asyncio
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
CAY = os.environ.get("B62YT2_CAY") or BACKEND
CON = bool(os.environ.get("B62YT2_CAY"))

MOC = "B62YT2"
TA, TB = "TOKGIA-B62YT2-AAAA", "TOKGIA-B62YT2-BBBB"
TDV = "TOKDV-SVC-T2-0000"  # token dich vu (env), khong chua MOC

# ================================================================ ORACLE (viet tay)
_ZW = "​‌‍⁠﻿"


# BAI 54 v3 — ly do khai o file nay: chay() goi thang ApiDataAdapter().execute; ca __KHONG__ (khong auth) ky vong token dich vu
def _dich_vu(ly_do):
    """BAI 54 v3: goi THANG adapter / Planner (khong qua cua vao yeu cau /analyze) phai KHAI che do chay; plan khong
    token -> token dich vu TUONG MINH (truoc: lui im lang khi chua khai). Cay cu chua co auth_plan.dich_vu -> khong khai."""
    try:
        from app.adapters import auth_plan as _ap
    except ImportError:  # cay rat cu (truoc B62x) chua co auth_plan
        return contextlib.nullcontext()
    f = getattr(_ap, "dich_vu", None)
    return f("kiem_thu: " + ly_do) if f else contextlib.nullcontext()


def _ctx_tu_auth(auth):
    ctx = {}
    if isinstance(auth, dict):
        if "mes_token" in auth:
            ctx["mes_token"] = auth.get("mes_token")
        if "token" in auth:
            ctx["externalApiToken"] = auth.get("token")
    return ctx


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


def oracle_auth(auth):
    if not isinstance(auth, dict):
        return "none"
    hong = False
    for v in (auth.get("mes_token"), auth.get("token")):
        if o_khong_gui(v):
            continue
        t = o_sach(v)
        if t:
            return "tok:" + t
        hong = True
    return "hong" if hong else "none"


def dang(T):
    return [
        ("none", None), ("rong", ""), ("cach", "   "), ("tab_nl", "\t\r\n"), ("u3000", "　"), ("nbsp", " "),
        ("zw", "​"), ("bom", "﻿"), ("bearer_tron", "Bearer "), ("bearer_chu", "bearer"),
        ("bearer_hoa_cach", "BEARER   "), ("bearer_lap_tron", "Bearer Bearer "),
        ("so0", 0), ("false", False), ("true", True), ("list_rong", []), ("dict_rong", {}), ("list_tok", [T]),
        ("dict_tok", {"t": T}), ("float", 1.5), ("so7", 7), ("bytes", T.encode()),
        ("tok", T), ("tok_cach", "  " + T + "  "), ("bearer_tok", "Bearer " + T), ("bearer_tab_tok", "bearer\t" + T),
        ("bearer_lap_tok", "Bearer Bearer " + T), ("bearer_u3000_tok", "Bearer　" + T),
        ("u3000_tok", "　" + T + "　"), ("bom_tok", "﻿" + T), ("nel_tok", T + "\u0085"),
        ("u2028_tok", " " + T), ("cach_giua", T[:6] + " " + T[6:]), ("zw_giua", T[:6] + "​" + T[6:]),
        ("unicode", T + "é"), ("nul", "\x00" + T), ("surrogate", "\ud800"), ("del_giua", T[:6] + "\x7f" + T[6:]),
        ("bearer_tok_kem", "BearerX" + T),
    ]


CAP = ("none", "rong", "u3000", "zw", "bearer_tron", "so0", "false", "list_rong", "dict_rong", "tok", "bearer_tok",
       "zw_giua", "unicode", "u3000_tok")


def ds_auth():
    out = []
    da, db = dict(dang(TA)), dict(dang(TB))
    for ten, v in dang(TA):
        out.append(("mes=" + ten, {"mes_token": v}))
    for ten, v in dang(TB):
        out.append(("token=" + ten, {"token": v}))
    for a in CAP:
        for b in CAP:
            out.append(("mes=%s+token=%s" % (a, b), {"mes_token": da[a], "token": db[b]}))
    out += [("auth_chuoi", "Bearer " + TA), ("auth_list", [TA]), ("auth_so", 5), ("auth_none", None),
            ("auth_true", True), ("khong_auth", "__KHONG__"), ("khoa_la_mesToken", {"mesToken": TA}),
            ("khoa_la_hoa", {"MES_TOKEN": TA}), ("dict_ca_hai_rong", {"mes_token": "", "token": None})]
    return out


# ================================================================ tien trinh con
DAT_TEN, TAT_CA, LOI = [], [], []


def check(name, cond, got=None):
    TAT_CA.append(name)
    if cond:
        DAT_TEN.append(name)
    else:
        LOI.append("%s -> %s" % (name, repr(got)[:240]))


def _env():
    os.environ.update({
        "EXTERNAL_API_BASE_URL": "http://mes-gia.invalid",
        "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://mes-a.invalid", "FAC01": "http://mes-a.invalid",
                                             "DJVN": "http://mes-b.invalid", "DJVN1": "http://mes-b.invalid"}),
        "EXTERNAL_API_TOKEN": TDV, "OEE_API_TOKEN": TDV,
        "DW_READ_ENABLED": "0", "REDIS_ENABLED": "false", "TRA_KHO_CHAT": "1", "MES_MAX_PAGES": "3",
        "EXTERNAL_API_RETRIES": "1",
        "DATABASE_ENABLED": "false", "DATABASE_URL": "postgresql://b62yt2:x@127.0.0.1:1/khong_co",
        "TOOL_SCHEMA_ENABLED": "true"})
    for k in [k for k in os.environ if k.startswith("MES_FACTORY_BASE_URL_")] + [
            "MES_FACTORY_ROUTES", "MES_FACTORY_API_CODES", "MES_API_TOKEN", "MES_FACTORY_DEFAULT_PARAMS",
            "EXTERNAL_API_PREFIX", "EXTERNAL_API_FEATURE_CODE", "HIEU_CAU_KHUNG", "KIEM_SO_CHAN"]:
        os.environ.pop(k, None)


F = {"factoryCode": "TMS", "from": "2026-08-01", "to": "2026-08-05"}
FDONG = {"factoryCode": "TMS", "from": "2026-08-01", "to": "2026-08-31"}  # thang da dong (hom nay 22/10/2026)


def plan_cua(cua):
    return {
        "get": {"entity": "production", "endpoint": "/api/v1/b62yt2/get", "method": "GET", "filters": dict(F)},
        "post": {"entity": "production", "endpoint": "/api/v1/b62yt2/post", "method": "POST", "filters": dict(F)},
        "post_base": {"entity": "production", "filters": dict(F)},
        "po_action": {"entity": "production", "action": "production_order_search", "filters": dict(F)},
        "trang": {"entity": "production", "endpoint": "/api/v1/b62yt2/trang", "method": "GET", "filters": dict(F)},
        "ghep_line": {"entity": "quality", "endpoint": "/api/v1/process-defect/search-v2", "method": "GET",
                      "filters": dict(F), "group_by": ["line"]},
        "kho_loi": {"entity": "quality", "endpoint": "/api/v1/b62yt2/loi", "method": "GET", "filters": dict(FDONG),
                    "template_id": "quality.defect.symptom.line", "action": "statistic", "group_by": ["line"]},
        "kho_po": {"entity": "production", "endpoint": "/api/v1/b62yt2/po", "method": "GET", "filters": dict(FDONG),
                   "template_id": "prod.stat.line", "action": "statistic", "group_by": ["line"]},
        "r_oee": {"adapter": "oee", "filters": dict(F), "fixed_params": {"view": "oee"}, "raw_query": "oee line"},
        # E759 (GS E555/E312-A1): a gr plan without the receipt type asks back
        # (wh_hoi_loai) before any MES fetch; the direct plan carries the type
        # itself as _scope (ApiDataAdapter routes adapter=wh straight to
        # wh_service.execute, which reads _scope from the plan). Receipts are
        # purchase.
        "r_wh": {"adapter": "wh", "filters": dict(F), "fixed_params": {"view": "gr"}, "raw_query": "nhap kho",
                 "_scope": {"loai_nhap": "PURCHASE"}},
        "r_supply": {"adapter": "supply", "filters": {"factoryCode": "TMS", "from": "2026-08-01"},
                     "fixed_params": {"view": "stock"}, "raw_query": "ton kho"},
        "r_views": {"adapter": "views", "filters": dict(F), "fixed_params": {"view": "inbound"},
                    "raw_query": "hang ve"},
    }[cua]


# so luot MES toi thieu khi co token (de chac duong do THAT su chay toi MES)
MIN_HTTP = {"get": 1, "post": 1, "post_base": 1, "po_action": 1, "trang": 2, "ghep_line": 2, "kho_loi": 1,
            "kho_po": 1, "r_oee": 1, "r_wh": 1, "r_supply": 1, "r_views": 1}
CUA = tuple(MIN_HTTP)
CUA_KHO = ("kho_loi", "kho_po")
# duong that phai di qua (path MES) — kiem moc khong lech
# BAI 55: post_base khong con di qua /report (0 luot MES) -> bo khoi PATH_CAN
PATH_CAN = {"po_action": "/productionOrder/search", "trang": "/api/v1/b62yt2/trang",
            "ghep_line": "/productionOrder/search"}


def con():
    sys.path.insert(0, CAY)
    _env()
    import logging
    import traceback
    import httpx
    LOG = []

    def _call(self, record):
        try:
            s = record.getMessage()
        except Exception:  # noqa: BLE001
            s = repr(record.msg) + repr(record.args)
        if record.exc_info:
            s += "".join(traceback.format_exception(*record.exc_info))
        LOG.append((record.levelno, s))
    logging.disable(logging.NOTSET)
    logging.Logger.callHandlers = _call
    logging.Logger.isEnabledFor = lambda self, level: True

    from app.adapters import mes_gateway as mg, mes_api_adapter as ma, dw_reader, supply_service, oee_service
    from app.adapters import mes_token

    HTTP = []
    GHI = {"debug_lo": set(), "body_lo": set()}  # ngoai pham vi B62y: chi in ghi chu, khong tinh loi
    ROW = {"lineCode": "L1", "lineName": "Line 1", "processName": "P", "equipmentName": "M", "equipmentCode": "M01",
           "materialCode": "MAT", "materialName": "Mat", "partnerName": "Ptn", "itemCode": "I", "itemName": "It",
           "warehouseName": "W", "factoryCode": "FAC01", "workDate": "2026-08-03", "date": "2026-08-03", "qty": 5,
           "quantity": 5, "stockQty": 5, "planQty": 10, "actualQty": 8, "goodQty": 7, "status": "DONE",
           "serialNo": "S1", "lotNo": "LOT1"}

    def handler(req):
        path = req.url.path
        HTTP.append((path, req.headers.get("Authorization")))
        if MOC.encode() in (req.content or b""):
            GHI["body_lo"].add(path)
        page = int(req.url.params.get("page") or 0)
        if path.endswith("/b62yt2/trang"):
            return httpx.Response(200, json={"data": {"content": [dict(ROW, lineCode="L%d" % page)],
                                                      "totalPages": 2}})
        if "process-defect" in path:
            return httpx.Response(200, json=[{"poCode": "PO1", "defectQty": 2}, {"poCode": "PO2", "defectQty": 1}])
        if path.endswith("/productionOrder/search"):
            return httpx.Response(200, json={"data": [{"code": "PO1", "line": {"code": "L1", "name": "Line 1"}}]})
        rows = [] if page else [dict(ROW)]
        return httpx.Response(200, json={"data": rows, "content": rows, "totalPages": 1, "totalElements": len(rows)})

    goc_ac = httpx.AsyncClient

    class AC(goc_ac):
        def __init__(self, *a, **k):
            k["transport"] = httpx.MockTransport(handler)
            super().__init__(*a, **k)
    httpx.AsyncClient = AC

    DWCHK = []
    sup = supply_service.get_supply_service()

    async def tok_ok(factory, token, month):
        DWCHK.append(token)
        return False  # khong chung minh duoc quyen -> duong API (de cung kiem header API)

    async def read_dw(*a, **k):
        return None
    sup._token_ok = tok_ok
    sup._read_dw = read_dw
    so = oee_service.get_oee_service()
    dw_goc = dw_reader.enabled

    def xoa():
        mg._mem_cache.clear()
        mg._flight_locks.clear()
        mg._semaphore = None
        so._cache.clear()
        supply_service._token_cache.clear()
        DWCHK.clear()

    def chay(cua, auth, svc="__ENV__", dv=False):
        xoa()
        n_http, n_log = len(HTTP), len(LOG)
        p = plan_cua(cua)
        if auth != "__KHONG__":
            p["auth"] = auth
        a = ma.ApiDataAdapter()
        if svc != "__ENV__":
            a.bearer = svc
        dw_reader.enabled = (lambda: True) if cua in CUA_KHO else dw_goc
        exc = None
        try:
            # BAI 54 v4: khai bao nguoi hoi la nguon token DUY NHAT -> khai tu auth cua ca ({"mes_token": a, "token":
            # b} -> {"mes_token": a, "externalApiToken": b}; khong phai dict / "__KHONG__" -> khong token); plan["auth"]
            # van gan de chung minh plan khong con la nguon
            # B111: dv=True = job noi bo khai dich_vu (noi duy nhat con token dich vu); luot hoi khong token ->
            # CanDangNhapMes, 0 luot MES.
            from app.adapters import auth_plan
            with (auth_plan.dich_vu("kiem_thu: b62y_tester2 S token dich vu bien") if dv
                  else auth_plan.nguoi_hoi(_ctx_tu_auth(auth))):
                asyncio.run(a.execute(p))
        except BaseException as e:  # noqa: BLE001
            exc = e
        finally:
            dw_reader.enabled = dw_goc
        http = HTTP[n_http:]
        if isinstance(exc, mes_token.TokenHong):
            kq = "hong"
        elif not http and type(exc).__name__ == "CanDangNhapMes":
            kq = "can_dang_nhap"  # B111
        elif not http and type(exc).__name__ == "MesChuaCoApi":
            kq = "chua_co_api"  # BAI 55: ke hoach khong endpoint -> khong goi MES (khong con POST /report)
        elif not http:
            kq = "loi:khong_goi_MES:%s:%s" % (type(exc).__name__ if exc else "-", str(exc)[:80])
        else:
            hs = {h for _, h in http}
            if len(hs) > 1:
                kq = "loi:nhieu_header:%r" % sorted(str(h) for h in hs)
            else:
                h = hs.pop() or ""
                if h == "Bearer " + TDV:
                    kq = "none"
                elif h.startswith("Bearer "):
                    kq = "tok:" + h[len("Bearer "):]
                else:
                    kq = "loi:header:%r" % h
        tai = (type(exc).__name__ + str(exc) + repr(getattr(exc, "args", ()))) if exc else ""
        return {"kq": kq, "exc": exc, "http": http, "dw": list(DWCHK), "log": LOG[n_log:], "tai": tai}

    def kiem(o, r, mong, cua):
        if cua == "post_base" and mong not in ("hong", "can_dang_nhap"):
            # BAI 55 (co chu y, B105): MES khong co /report -> ke hoach khong endpoint nem MesChuaCoApi, 0 luot MES;
            # luat token van chay TRUOC (hong -> TokenHong nhu moi cua) nen nhanh "hong" giu nguyen ky vong.
            mong = "chua_co_api"
        check("G %s == %s" % (o, mong), r["kq"] == mong, (r["kq"], [x[0] for x in r["http"]][:4]))
        if mong == "hong":
            check("G %s: hong -> 0 MES" % o, not r["http"], r["http"][:3])
            check("G %s: hong -> 0 kiem token kho" % o, not r["dw"], r["dw"])
        elif mong == "chua_co_api":
            check("G %s: chua co API -> 0 MES" % o, not r["http"], r["http"][:3])
        elif mong == "can_dang_nhap":
            check("G %s: khong token -> 0 MES (B111)" % o, not r["http"], r["http"][:3])
            check("G %s: khong token -> 0 kiem token kho (B111)" % o, not r["dw"], r["dw"])
        else:
            check("G %s: >= %d luot MES" % (o, MIN_HTTP[cua]), len(r["http"]) >= MIN_HTTP[cua],
                  (len(r["http"]), type(r["exc"]).__name__ if r["exc"] else "-", str(r["exc"])[:120]))
            if cua in PATH_CAN:
                check("G %s: di qua %s" % (o, PATH_CAN[cua]), any(x[0].endswith(PATH_CAN[cua]) for x in r["http"]),
                      [x[0] for x in r["http"]])
            if cua in CUA_KHO:
                want = [mong[4:]] if mong.startswith("tok:") else []
                check("G %s: kiem token kho dung token nguoi hoi %s" % (o, want), r["dw"] == want, r["dw"])
        # muc INFO tro len (app.py basicConfig INFO = muc prod); DEBUG lo -> ghi chu rieng (ngoai pham vi B62y)
        check("G %s: token khong lo trong log >= INFO" % o, not any(MOC in s for lv, s in r["log"] if lv >= 20),
              [s[:120] for lv, s in r["log"] if lv >= 20 and MOC in s][:1])
        for lv, s in r["log"]:
            if lv < 20 and MOC in s:
                GHI["debug_lo"].add("%s: %s" % (cua, s[:90]))
        check("G %s: token khong lo trong loi" % o, MOC not in r["tai"], r["tai"][:120])

    t0 = time.time()
    for ten, auth in ds_auth():
        mong = oracle_auth(auth if auth != "__KHONG__" else None)
        if mong == "none":
            # B111 (doi ky vong, chu SP 25/10): khong gui token -> can dang nhap MES, 0 luot MES (truoc: token dich vu)
            mong = "can_dang_nhap"
        for cua in CUA:
            kiem("%s|%s" % (cua, ten), chay(cua, auth), mong, cua)
    sys.stdout.write("DO  phan G: %.1f s\n" % (time.time() - t0))

    # ---------------- S: token dich vu bien (duong GET endpoint + POST endpoint)
    # BAI 55 (co chu y): POST base /report da bo (G ghim MesChuaCoApi) -> cua POST con goi MES la template POST
    HONG_DV = "TOKDV-é-hong"
    for cua in ("get", "post"):
        for tdv_ten, tdv in (("dv_rong", ""), ("dv_none", None), ("dv_hong", HONG_DV), ("dv_bearer", "Bearer " + TDV),
                             ("dv_lap", "Bearer Bearer " + TDV), ("dv_u3000", "　" + TDV)):
            for u_ten, u in (("u_none", None), ("u_rong", "  "), ("u_hong", "​"), ("u_zw_giua", TA[:3] + "​"
                                                                                        + TA[3:]),
                             ("u_tok", TA), ("u_bearer", "Bearer " + TA), ("u_so0", 0)):
                o = "S %s|%s|%s" % (cua, tdv_ten, u_ten)
                r = chay(cua, {"mes_token": u}, svc=tdv)
                mu = oracle_auth({"mes_token": u})
                if mu == "hong":
                    check(o + ": nguoi hoi hong -> TokenHong, 0 MES (khong xuong token dich vu)",
                          r["kq"] == "hong" and not r["http"], (r["kq"], r["http"][:2]))
                elif mu.startswith("tok:"):
                    check(o + ": token nguoi hoi thang moi token dich vu", r["kq"] == mu, r["kq"])
                else:
                    # B111: luot hoi khong token -> can dang nhap, 0 MES du token dich vu the nao; luat lam sach token
                    # dich vu chi con o job noi bo -> chay lai trong dich_vu va giu cac ky vong cu.
                    check(o + ": luot hoi khong token -> can dang nhap, 0 MES (B111)",
                          r["kq"] == "can_dang_nhap" and not r["http"], (r["kq"], r["http"][:2]))
                    r = chay(cua, {"mes_token": u}, svc=tdv, dv=True)
                    dv = o_sach(tdv)
                    if dv:
                        hs = {h for _, h in r["http"]}
                        check(o + ": khong token nguoi hoi -> 'Bearer <dich vu sach>'",
                              hs == {"Bearer " + dv}, (r["kq"], sorted(str(h) for h in hs)))
                    else:
                        # dich vu rong / hong + khong token nguoi hoi: KHONG duoc bao 'token cua ban hong' (B62b) va
                        # khong gui header khong phai ASCII
                        check(o + ": dich vu rong/hong -> khong TokenHong", r["kq"] != "hong", r["kq"])
                        check(o + ": khong gui header la", all(h is None or h.isascii() for _, h in r["http"]),
                              r["http"][:2])
                check(o + ": token khong lo trong log >= INFO", not any(MOC in s for lv, s in r["log"] if lv >= 20))

    for x in sorted(GHI["debug_lo"]):
        sys.stdout.write("GHI CHU (ngoai pham vi) token lo o log DEBUG — %s\n" % x)
    for x in sorted(GHI["body_lo"]):
        sys.stdout.write("GHI CHU (ngoai pham vi) token nguoi hoi nam trong BODY gui MES — %s\n" % x)
    sys.stdout.write("@@@" + json.dumps({"dat": DAT_TEN, "tat_ca": TAT_CA, "loi": LOI[:40]}, ensure_ascii=True)
                     + "\n")


# ================================================================ T: tinh (chay o tien trinh chinh, tren cay CAY)
# Cho DUOC PHEP doc khoa ten mes_token / token (khong phai doc token nguoi hoi tu plan de goi MES):
TRANG = [
    # BAI 54 v4: planner.py `auth["mes_token"] = tok` / semantic_resolver.py `auth["mes_token"] = token` (ban chep token
    # vao plan) da BO — khai bao la nguon duy nhat -> bo khoi danh sach trang (khong con dong do de mien tru).
    ("app/app.py", 'body_ctx.get("token")'),                            # gom bi mat de che, khong goi MES
    ("app/dw/load_raw.py", '_HELD["token"]'),                           # token khoa giu kho, khong phai plan
    # BAI 55 (co chu y): app/data/mes_source.py (nguon du lieu cu, khong ai goi) da xoa -> bo khoi danh sach
]
_DOC_RE = re.compile(r"""(?:\.get\(\s*|\[\s*)(["'])(mes_token|token)\1""")


def quet_tinh(cay):
    """Moi dong trong app/ doc khoa 'mes_token' / 'token' (get / subscript) ngoai auth_plan.py va danh sach trang."""
    out = []
    goc = os.path.join(cay, "app")
    for d, _, fs in os.walk(goc):
        for f in fs:
            if not f.endswith(".py"):
                continue
            p = os.path.join(d, f)
            rel = os.path.relpath(p, cay).replace(os.sep, "/")
            if rel == "app/adapters/auth_plan.py":
                continue
            with open(p, encoding="utf-8") as fh:
                for i, dong in enumerate(fh, 1):
                    s = dong.split("#", 1)[0]
                    if not _DOC_RE.search(s):
                        continue
                    if any(rel == r and m in s for r, m in TRANG):
                        continue
                    out.append("%s:%d: %s" % (rel, i, dong.strip()[:100]))
    return out


# ================================================================ phan chinh
AD = "app/adapters/"
MA = AD + "mes_api_adapter.py"
# BAI 54 v4: _execute_api khong con tu lay token (token_nguoi_hoi(plan)); header dung o MOT ham auth_plan.authorization
# (nguon = khai bao). Neo doi sang dong header moi; y nghia moi dot bien giu nguyen (cua tu doc plan / nuot hong / dao
# thu tu / dich vu truoc).
EA = '        headers["Authorization"] = auth_plan.authorization(self.bearer)\n'
_A = '        _a = execution_plan.get("auth") if isinstance(execution_plan.get("auth"), dict) else {}\n'
DV_HDR = '{**headers, "Authorization": "Bearer " + str(self.bearer)}'
DOT_BIEN = [
    # (ten, file, [(cu, moi)]) — moi chuoi cu phai xuat hien DUNG 1 lan
    ("_execute_api: tra lai `mes_token or token` (ban fb63103)", MA,
     [(EA, _A + '        headers["Authorization"] = mes_token.bearer(_a.get("mes_token") or _a.get("token"), '
                'self.bearer)\n')]),
    ("_execute_api: token_tu_plan (nuot token hong -> token dich vu)", MA,
     [(EA, '        headers["Authorization"] = mes_token.bearer(auth_plan.token_va_hong()[0], self.bearer)\n')]),
    ("_execute_api: bat TokenHong -> None", MA,
     [(EA, "        try:\n    " + EA + "        except mes_token.TokenHong:\n"
           '            headers["Authorization"] = mes_token.bearer(None, self.bearer)\n')]),
    ("_execute_api: token dich vu dung truoc token nguoi hoi", MA,
     [(EA, '        headers["Authorization"] = mes_token.bearer(self.bearer, auth_plan.token_nguoi_hoi())\n')]),
    ("_execute_api: chi doc mes_token (bo khoa token)", MA,
     [(EA, _A + '        headers["Authorization"] = mes_token.bearer(mes_token.chon_token([_a.get("mes_token")]), '
                'self.bearer)\n')]),
    ("_execute_api: dao thu tu token > mes_token", MA,
     [(EA, _A + '        headers["Authorization"] = mes_token.bearer(mes_token.chon_token([_a.get("token"), '
                '_a.get("mes_token")]), self.bearer)\n')]),
    # BAI 53 (8e6c3a79): nhanh POST /report bo httpx thang, di qua mes_gateway.request -> moc cu
    # "r = await client.post(self.base_url, json=payload, headers=headers)" khong con. Hanh vi duoc ghim KHONG doi
    # (header Authorization cua nhanh /report == oracle) -> chi doi moc sang dong goi gateway cua chinh nhanh nay.
    # BAI 55 (co chu y): nhanh POST /report da bo -> khong con dong de dot bien; dot bien tuong duong o cua goi MES
    # thay the la dong gateway cua template GET/POST. production_order_search nay qua mes_gateway -> moc dong do.
    ("template GET/POST: header token dich vu rieng", MA,
     [('                    json_body=(payload if method == "POST" else None),\n                    headers=headers,\n',
       '                    json_body=(payload if method == "POST" else None),\n                    headers=%s,\n' % DV_HDR)]),
    ("production_order_search: header token dich vu rieng", MA,
     [('r = await mes_gateway.request("GET", url, params=params, headers=headers, timeout=self.timeout,',
       'r = await mes_gateway.request("GET", url, params=params, headers=%s, timeout=self.timeout,' % DV_HDR)]),
    ("phan trang trang 2+: header token dich vu rieng", MA,
     [("                method, url, params=p, json_body=payload, headers=headers,",
       "                method, url, params=p, json_body=payload, headers=%s," % DV_HDR)]),
    ("ghep line cho loi (PO): header token dich vu rieng", MA,
     [("await self._enrich_defect_with_line_info(execution_plan, data, headers)",
       "await self._enrich_defect_with_line_info(execution_plan, data, %s)" % DV_HDR)]),
    ("supply._dw_checked: tu doc mes_token", AD + "supply_service.py",
     [('        token = auth_plan.token_nguoi_hoi() or ""',
       '        _a = plan.get("auth") if isinstance(plan.get("auth"), dict) else {}\n'
       '        token = mes_token.clean(_a.get("mes_token")) or ""')]),
    # BAI 54 v4: oee khong con MOT cho lay token rieng — execute (bao som), khoa cache va header deu doc khai bao qua
    # BAI 54 v5: token_tu_plan da xoa -> dot bien "nuot hong" viet bang token_va_hong()[0] (cung hanh vi nuot cu);
    # moc _dw_checked doi theo dong moi (token_nguoi_hoi, S2 muc 1).
    # token_nguoi_hoi; nuot hong o MOT cho la dot bien tuong duong (cho khac van nem). "oee nuot hong" = ca ba cho.
    ("oee: token_tu_plan (nuot hong) o execute + khoa cache + header", AD + "oee_service.py",
     [("        auth_plan.token_nguoi_hoi()\n", "        auth_plan.token_va_hong()[0]\n"),
      ("_tok = auth_plan.khoa_token(auth_plan.token_nguoi_hoi())", "_tok = auth_plan.khoa_token(auth_plan.token_va_hong()[0])"),
      ("auth_plan.authorization(self._token, token)", "mes_token.bearer(auth_plan.token_va_hong()[0], self._token)")]),
    ("views.execute: tu doc mes_token tho (de khai bao)", AD + "views_service.py",
     [("        auth_plan.token_nguoi_hoi()\n        f = plan.get(\"filters\") or {}\n",
       '        auth_plan._NGUOI_HOI.set(auth_plan._Khai((plan.get("auth") or {}).get("mes_token") '
       'if isinstance(plan.get("auth"), dict) else None, False, "yeu_cau"))\n        f = plan.get("filters") or {}\n')]),
    ("dao thu tu khoa (token truoc mes_token)", AD + "mes_token.py",
     [('USER_TOKEN_KEYS = ("mesToken", "mes_token", "externalApiToken"',
       'USER_TOKEN_KEYS = ("mesToken", "externalApiToken", "mes_token"')]),
]
# BAI 54 v7: dot bien "nuot hong roi tu dung header" tuong duong khi chot o gateway (xem vong E)
TUONG_DUONG_V7 = {"oee: token_tu_plan (nuot hong) o execute + khoa cache + header"}


def chay_con(cay):
    env = dict(os.environ, B62YT2_CAY=cay)
    try:
        r = subprocess.run([sys.executable, os.path.join(HERE, "test_b62y_tester2.py")], cwd=cay, capture_output=True,
                           text=True, timeout=1200, env=env)
        out, err = r.stdout, r.stderr
    except subprocess.TimeoutExpired:
        return None, "", "TIMEOUT 1200 s"
    dong = [x for x in out.splitlines() if x.startswith("@@@")]
    if not dong:
        return None, out, err[-800:]
    return json.loads(dong[-1][3:]), out, err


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

    # ---- T: tinh
    con_lai = quet_tinh(BACKEND)
    for x in con_lai:
        print("    doc token ngoai auth_plan:", x)
    ck("T khong cho nao trong app/ tu doc plan auth mes_token/token ngoai auth_plan", not con_lai, con_lai[:3])
    for rel, m in TRANG:
        with open(os.path.join(BACKEND, rel), encoding="utf-8") as fh:
            ck("T danh sach trang con dung: %s chua %s" % (rel, m), m in fh.read())

    # ---- G + S tren cay hien tai
    goc, out, err = chay_con(BACKEND)
    if goc is None:
        print("HONG — tien trinh con vo tren cay hien tai:", err)
        sys.exit(1)
    for x in out.splitlines():
        if x.startswith("DO  ") or x.startswith("GHI CHU"):
            print(x)
    for x in goc["loi"]:
        print("SAI ", x)
    tong["ca"] += len(goc["tat_ca"])
    tong["loi"] += len(goc["tat_ca"]) - len(goc["dat"])
    print("G/S tren cay hien tai: %d/%d ca dat" % (len(goc["dat"]), len(goc["tat_ca"])))
    GOC = set(goc["dat"])

    # ---- E: dot bien
    tmp = tempfile.mkdtemp(prefix="sun_b62yt2_")
    try:
        bat = 0
        for ten, rel, cap in DOT_BIEN:
            d = chep(tmp, "db")
            loi = sua(d, rel, cap)
            ck("E dot bien '%s' ap duoc" % ten, loi is None, loi)
            if loi:
                continue
            kq, _, err = chay_con(d)
            if kq is None:
                do_ = ["(tien trinh con vo / qua gio: %s)" % err.strip()[-160:]]
            else:
                do_ = sorted((GOC & set(kq["tat_ca"])) - set(kq["dat"]))
            tinh = quet_tinh(d)
            bat += bool(do_)
            print("DB  %-58s do %5d ca dong%s%s" % (ten, len(do_), " | T bat" if tinh else "",
                                                     (" — vd: " + do_[0][:100]) if do_ else ""))
            if ten in TUONG_DUONG_V7:
                # BAI 54 v7: chot mes_gateway (kiem_luot_mes) nem TokenHong cho MOI luot duoi khai hong du ma goi nuot
                # hong o tang tren -> dot bien nay khong con doi hanh vi /analyze (tuong duong); ratchet o test_bai54_v7
                ck("E dot bien '%s' tuong duong sau chot gateway v7 (0 ca dong doi)" % ten, not do_, do_[:3])
                continue
            ck("E dot bien '%s' bi bat (dong)" % ten, len(do_) >= 1, err[-300:] if kq is None else "")
        print("GHI CHU  dot bien bi bat %d/%d" % (bat, len(DOT_BIEN)))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("thoi gian %.0f s" % (time.time() - t0))
    print("%s — %d loi / %d ca" % ("DAT" if tong["loi"] == 0 else "HONG", tong["loi"], tong["ca"]))
    sys.exit(1 if tong["loi"] else 0)


if __name__ == "__main__":
    if CON:
        con()
    else:
        main()
