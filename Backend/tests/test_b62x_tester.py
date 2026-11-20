# -*- coding: utf-8 -*-
"""Tester doc lap B62x (BAI 41, de MUSE-C28L): token mot cua, trong tam LO QUYEN.

Moi probe chay trong tien trinh con tren mot cay ma (ban moi = thu muc nay; ban cu a7b9c56 = git archive vao mkdtemp;
dot bien = ban sao trong mkdtemp). mes_gateway.request bi thay bang MES GIA bat request (url, params, Authorization):
0 mang, 0 MES, 0 Groq, 0 DB. Token chi la chuoi gia TOKGIA-*.

  S1  token HOP LE (5 dang) x 4 adapter execute (oee/wh/supply/views): request (url, params, header) + ket qua Y HET a7b9c56
      E809: wh cu tra ve 2 nhom loai (PURCHASE+PRODUCTION), wh moi chi 1 nhom PURCHASE (loc theo _scope), nen ket qua cu
      loc theo loai truoc roi so bang nhau tuyet doi; tu kiem du lieu gia chay ca khi khong lay duoc a7b9c56 (CAN-S2: S2
      chay so sanh that tren 113).
  S2  dong thoi (asyncio.gather): moi request mang dung token cua nguoi hoi; ket qua khong lan du lieu nguoi khac;
      khoa cache oee tach theo nguoi (cung nha may, cung tham so)
  S3  token HONG o 4 execute: khong request nao bang token dich vu / token nguoi khac
  S4  MES 401/403: khong goi lai bang token khac
  S5  cache oee: token hong / dang la khong duoc an cache cua token dich vu va nguoc lai (a7b9c56 khong lo)
  S6  token khong xuat hien trong log / ket qua / thong diep loi
  S7  5 adapter doc kho (hoi_sau, tra_kho, truy_vet, supply._dw_checked, dem_serial): token nhan duoc = ban cu (hop le),
      token hong -> khong phai token nguoi khac
  S8  grep: moi Authorization MES trong adapters di qua mes_token.bearer; httpx chi o cua mes_gateway
  S9  dot bien trong mkdtemp phai lam HONG
Chay: cd Backend && ../.venv/bin/python tests/test_b62x_tester.py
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

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
REPO = os.path.abspath(os.path.join(BACKEND, ".."))
CU = "a7b9c56"

sys.path.insert(0, HERE)

from _unreceived_rule import collect_unreceived_values, strip_unreceived_json  # noqa: E402
TA, TB, TDV = "TOKGIA-B62X-AAAA", "TOKGIA-B62X-BBBB", "TOKGIA-B62X-DICHVU"
T401, T403 = "TOKGIA-B62X-401", "TOKGIA-B62X-403"
TAG = {"Bearer " + TA: "TAGAAA", "Bearer " + TB: "TAGBBB", "Bearer " + TDV: "TAGDV", "Bearer ": "TAGNONE"}

HOP_LE = [("mes", {"mes_token": TA}), ("token", {"token": TA}), ("strip", {"mes_token": "  " + TA + " "}),
          ("bearer", {"mes_token": "Bearer " + TA}), ("mes_rong", {"mes_token": "", "token": TA}),
          ("ca_hai", {"mes_token": TA, "token": TB}), ("khong_gui", {}), ("mes_none", {"mes_token": None})]
HONG = [("so", {"mes_token": 123}), ("nul", {"mes_token": "a\x00b"}), ("sur", {"token": "\ud800"}),
        ("vohinh", {"mes_token": "​"}), ("list", {"mes_token": [TA]}), ("true", {"token": True}),
        ("nl", {"mes_token": "a\nb"}), ("bearer_tron", {"mes_token": "Bearer "})]


# Shared rule for the new docs_not_received column (see _unreceived_rule.py):
# the column is always present in every _view_grgi row (design 3258), so the
# wh adapter's result JSON differs from the old tree by this column only.
# Comparing results must strip it first, then check it separately: the S1
# fixture has one received row (actualQty 8 / status DONE -> 0) and, for the
# purchase search only, one unreceived row (actualQty 0 -> 1).



# ================================================================= probe (tien trinh con)
# BAI 54 v3 — ly do khai o file nay: run() chay thang execute cua 8 adapter ngoai /analyze; auth la / rong ky vong token dich vu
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


_KHONG = object()


def _ctx_tu_auth(a):
    """BAI 54 v4: auth kieu cu cua plan -> context yeu cau tuong ung: {"mes_token": x, "token": y} ->
    {"mes_token": x, "externalApiToken": y} (cung thu tu ung vien cu); auth khong phai dict -> {} (luat cu:
    coi nhu khong gui -> che do dich vu cua yeu cau)."""
    ctx = {}
    if isinstance(a, dict):
        if "mes_token" in a:
            ctx["mes_token"] = a.get("mes_token")
        if "token" in a:
            ctx["externalApiToken"] = a.get("token")
    return ctx


def _khai(a, dv=True):
    """BAI 54 v4: khai bao nguoi hoi la nguon token DUY NHAT (plan["auth"] khong con thang) -> goi thang adapter voi
    auth a = KHAI nguoi hoi tu context tuong ung. Cay cu (a7b9c56) chua co auth_plan -> khong khai, plan["auth"]
    (van gan trong ke hoach) la nguon nhu cu."""
    try:
        from app.adapters import auth_plan as _ap
    except ImportError:
        return contextlib.nullcontext()
    f = getattr(_ap, "nguoi_hoi", None)
    if not f:
        return contextlib.nullcontext()
    ctx = _ctx_tu_auth(a)
    # B111 (doi ky vong, chu SP 25/10): luot hoi khong token = CanDangNhapMes (het che do dich vu tren yeu cau; da
    # kiem o test_b111_khong_token). "DV" cua bo nay (auth rong -> token dich vu) chi con la job noi bo khai
    # dich_vu(ly_do) -> auth khong co token dung duoc (va khong hong) = khai dich_vu, giu y do cu (cach ly cache /
    # token giua A, B va DV). Cay truoc B111 (dich_vu khong co ma ly do) van chay nhu cu.
    # dv=False: luot chay DONG THOI voi luot nguoi hoi khac (S2) -> dich_vu bi cam trong tien trinh dang phuc vu
    # (BAI 54 v7) -> DV o day la mot YEU CAU khong token = CanDangNhapMes, 0 luot MES (kiem o danh_gia S2).
    if dv and hasattr(_ap, "CanDangNhapMes"):
        from app.adapters import mes_token as _mt
        try:
            khong_tok = _mt.pick_user_token(ctx) is None
        except _mt.TokenHong:
            khong_tok = False
        if khong_tok:
            return _dich_vu("b62x DV: job noi bo")
    return f(ctx)


def _env():
    os.environ.update({
        "EXTERNAL_API_BASE_URL": "http://mes-gia.invalid",
        "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://mes-a.invalid", "FAC01": "http://mes-a.invalid",
                                             "DJVN": "http://mes-b.invalid", "DJVN1": "http://mes-b.invalid"}),
        "EXTERNAL_API_TOKEN": TDV, "OEE_API_TOKEN": TDV,
        "DW_READ_ENABLED": "0", "REDIS_ENABLED": "false", "TRA_KHO_CHAT": "1", "MES_MAX_PAGES": "3",
        "DATABASE_ENABLED": "false", "DATABASE_URL": "postgresql://b62x:x@127.0.0.1:1/khong_co"})
    for k in [k for k in os.environ if k.startswith("MES_FACTORY_BASE_URL_")] + [
            "MES_FACTORY_ROUTES", "MES_FACTORY_API_CODES", "MES_API_TOKEN", "MES_FACTORY_DEFAULT_PARAMS"]:
        os.environ.pop(k, None)


def _ai_hoi_v5():
    """BAI 54 v5: dem_serial.giai_may bo tham so token (ai hoi = khai bao) -> gia ghi token nguoi hoi DA KHAI thay cho
    tham so. Cay cu (con tham so) van ghi tham so; chua khai / hong / cay chua co auth_plan -> None."""
    try:
        from app.adapters import auth_plan as _a
        return _a.token_nguoi_hoi()
    except Exception:  # noqa: BLE001 — ca chi can biet token nao giai_may se dung, khong phai loai loi
        return None


def probe(root):
    sys.path.insert(0, root)
    _env()
    import contextvars
    import logging
    logs = []

    class H(logging.Handler):
        def emit(self, r):
            try:
                logs.append(r.getMessage())
            except Exception:  # noqa: BLE001
                logs.append(str(r.msg) + " " + repr(r.args))
    logging.getLogger().addHandler(H())
    logging.getLogger().setLevel(0)

    from app.adapters import mes_gateway, oee_service, wh_service, supply_service, views_service, dw_reader
    from app.adapters import dem_serial_service as ds, hoi_sau_service as hs, tra_kho_service as tk
    from app.adapters import truy_vet_service as tv

    AI = contextvars.ContextVar("b62x_ai", default=None)
    reqs = []

    class Resp:
        def __init__(self, code, body):
            self.status_code, self.text = code, body

        def json(self):
            return json.loads(self.text)

        def raise_for_status(self):
            if not 200 <= self.status_code < 300:
                raise RuntimeError("status %d" % self.status_code)

    async def fake(method, url, *, params=None, json_body=None, headers=None, timeout=None, **kw):
        auth = (headers or {}).get("Authorization")
        reqs.append({"ai": AI.get(), "url": url, "params": json.dumps(params, sort_keys=True, default=str),
                     "auth": auth})
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        if auth == "Bearer " + T401:
            return Resp(401, json.dumps({"statusCode": "UNAUTHORIZED"}))
        if auth == "Bearer " + T403:
            return Resp(403, json.dumps({"statusCode": "FORBIDDEN"}))
        tag = TAG.get(auth, "TAGLA")
        page = int((params or {}).get("page") or 0)
        rows = [] if page else [{
            "lineCode": "L1" + tag, "lineName": "Line " + tag, "processName": "P" + tag,
            "equipmentName": "M" + tag, "equipmentCode": "M" + tag, "materialCode": "MAT" + tag,
            "materialName": "Mat " + tag, "partnerName": "Ptn " + tag, "itemCode": "I" + tag, "itemName": tag,
            "warehouseName": "W" + tag, "factoryCode": "FAC01", "workDate": "2026-08-03", "date": "2026-08-03",
            "qty": 5, "quantity": 5, "planQty": 10, "actualQty": 8, "goodQty": 7, "status": "DONE", "note": tag}]
        if rows and "/gr/purchase/search" in (url or ""):
            # One unreceived fixture row (actualQty 0, same group as the
            # received row): the PURCHASE group counts 1. The PRODUCTION
            # endpoint still returns its received row, but the PURCHASE scope
            # filters it out before aggregation, so no PRODUCTION group is
            # returned for a typed plan.
            rows.append(dict(rows[0], actualQty=0, note=tag + "-UNRECV"))
        return Resp(200, json.dumps({"data": rows, "totalPages": 1, "totalElements": len(rows)}))

    mes_gateway.request = fake
    for m in (oee_service, wh_service, supply_service, views_service):
        if hasattr(m, "mes_gateway"):
            m.mes_gateway.request = fake

    def svcs():
        return {"oee": (oee_service.get_oee_service(), oee_service),
                "wh": (wh_service.get_wh_service(), wh_service),
                "supply": (supply_service.get_supply_service(), supply_service),
                "views": (views_service.ViewsService(), supply_service)}

    def clear():
        for s, _ in svcs().values():
            c = getattr(s, "_cache", None)
            if isinstance(c, dict):
                c.clear()

    PLAN = {
        "oee": lambda a, f="TMS": {"filters": {"factoryCode": f, "from": "2026-08-01", "to": "2026-08-05"},
                                   "fixed_params": {"view": "oee"}, "raw_query": "oee line", "auth": a},
        # E759 (GS E555/E312-A1): a gr plan without the receipt type asks back
        # (wh_hoi_loi) before any MES fetch; the direct plan carries the type
        # itself as _scope (wh_service.execute reads it from the plan, like
        # the planner's frame_scope_params does for tickets), so the wh door
        # is exercised here on the direct-adapter path. Receipts are purchase.
        "wh": lambda a, f="TMS": {"filters": {"factoryCode": f, "from": "2026-08-01", "to": "2026-08-05"},
                                  "fixed_params": {"view": "gr"}, "raw_query": "nhap kho", "auth": a,
                                  "_scope": {"loai_nhap": "PURCHASE"}},
        "supply": lambda a, f="TMS": {"filters": {"factoryCode": f, "from": "2026-08-01"},
                                      "fixed_params": {"view": "stock"}, "raw_query": "ton kho", "auth": a},
        "views": lambda a, f="TMS": {"filters": {"factoryCode": f, "from": "2026-08-01", "to": "2026-08-05"},
                                     "fixed_params": {"view": "inbound"}, "raw_query": "hang ve", "auth": a},
    }

    def run(coro, a=_KHONG):
        # BAI 54 v4: co auth -> khai nguoi hoi tu auth; khong -> coroutine tu khai ben trong (S2 / S5)
        lp = asyncio.new_event_loop()
        try:
            with (contextlib.nullcontext() if a is _KHONG else _khai(a)):
                return lp.run_until_complete(coro)
        finally:
            lp.close()

    def kq(fn, a=_KHONG):
        """(ket qua json | EXC:Ten, thong diep loi)"""
        try:
            r = run(fn(), a)
            return json.dumps(r, sort_keys=True, default=str, ensure_ascii=True), ""
        except BaseException as e:  # noqa: BLE001
            return "EXC:" + type(e).__name__, str(e)

    out = {"S1": {}, "S3": {}, "S4": {}, "S5": {}, "S7": {}, "S2": [], "msgs": []}

    # ---- S1 / S3 / S4: execute tung adapter
    for nhom, ds_auth in (("S1", HOP_LE), ("S3", HONG + [("la_chuoi", "chuoi" + TA), ("la_list", [TA])]),
                          ("S4", [("401", {"mes_token": T401}), ("403", {"mes_token": T403})])):
        for ad in PLAN:
            for lab, a in ds_auth:
                clear()
                del reqs[:]
                s = svcs()[ad][0]
                r, msg = kq(lambda: s.execute(PLAN[ad](a)), a)
                out["msgs"].append(msg)
                out[nhom]["%s|%s" % (ad, lab)] = {"kq": r, "reqs": [(x["url"], x["params"], x["auth"]) for x in reqs]}

    # ---- E759 gate: a wh plan without a receipt type asks back (wh_hoi_loai)
    # before any MES fetch. Pinned once for this family; the other three
    # suites share the same door (wh_service.execute) and add no second copy.
    clear()
    del reqs[:]
    _pg = PLAN["wh"]({"mes_token": TA})
    _pg.pop("_scope", None)
    _gr, _gm = kq(lambda: svcs()["wh"][0].execute(_pg), {"mes_token": TA})
    out["gate_wh"] = {"exc": _gr, "n_req": len(reqs)}

    # ---- S2: dong thoi
    async def mot(ad, a, ai, f):
        AI.set(ai)
        s = svcs()[ad][0]
        try:
            with _khai({"mes_token": a} if a else {}, dv=False):  # BAI 54 v4: moi request khai nguoi hoi cua minh
                r = await s.execute(PLAN[ad]({"mes_token": a} if a else {}, f))
            return json.dumps(r, default=str, ensure_ascii=True)
        except BaseException as e:  # noqa: BLE001
            return "EXC:" + type(e).__name__

    async def dong_thoi(vong):
        viec = []
        ai_tok = {"A": TA, "B": TB, "DV": None}
        thu_tu = [("A", "TMS"), ("B", "TMS"), ("DV", "TMS"), ("B", "DJVN"), ("A", "DJVN")]
        if vong % 2:
            thu_tu.reverse()
        for ad in PLAN:
            for ai, f in thu_tu:
                viec.append((ad, ai, mot(ad, ai_tok[ai], ai, f)))
        res = await asyncio.gather(*[v[2] for v in viec])
        return [(v[0], v[1], r) for v, r in zip(viec, res)]

    for vong in range(4):
        clear()
        del reqs[:]
        res = run(dong_thoi(vong))
        out["S2"].append({"res": res, "reqs": [(x["ai"], x["auth"]) for x in reqs]})

    # cache oee dong thoi, cung tham so: A va B phai moi nguoi mot luot MES, nhan du lieu cua minh
    async def fa(tok, ai):
        AI.set(ai)
        if hasattr(oee_service, "_REQ_TOKEN"):  # cay cu: ContextVar rieng cua oee
            oee_service._REQ_TOKEN.set(tok)
            r = await oee_service.get_oee_service()._fetch_all("TMS", "/p/cung", {"x": 1})
        else:  # BAI 54 v4: khai bao nguoi hoi
            try:
                with _khai({"mes_token": tok} if tok else {}, dv=False):
                    r = await oee_service.get_oee_service()._fetch_all("TMS", "/p/cung", {"x": 1})
            except BaseException as e:  # noqa: BLE001 — B111: DV khong token -> CanDangNhapMes, ghi lai de danh gia
                return "EXC:" + type(e).__name__
        return json.dumps(r, default=str)
    clear()
    del reqs[:]
    async def g5():
        return await asyncio.gather(fa(TA, "A"), fa(TB, "B"), fa(None, "DV"), fa(TA, "A"), fa(TB, "B"))
    r2 = run(g5())
    out["S2_cache"] = {"res": list(r2), "reqs": [(x["ai"], x["auth"]) for x in reqs]}

    # ---- S5: cache oee voi token hong / dang la (goi noi bo _fetch_all)
    so = oee_service.get_oee_service()

    async def f5(tok=None, req=None):
        if hasattr(oee_service, "_REQ_TOKEN"):  # cay cu: tham so token truoc, roi ContextVar rieng cua oee
            oee_service._REQ_TOKEN.set(req)
            return await so._fetch_all("TMS", "/p/s5", {"k": 5}, tok)
        # BAI 54 v4: khai bao la nguon; token nguoi hoi = cung thu tu cu (tham so roi req), tham so van truyen
        src = tok or req
        with _khai({"mes_token": src} if src is not None else {}):
            return await so._fetch_all("TMS", "/p/s5", {"k": 5}, tok)
    for lab, truoc, sau in (
            ("dv_roi_nul", {}, {"tok": "a\x00b"}),
            ("dv_roi_bearer_tab", {}, {"tok": "Bearer\t" + TA}),
            ("bearer_tab_roi_dv", {"tok": "Bearer\t" + TA}, {}),
            ("dv_roi_req_nul", {}, {"req": "a\x00b"}),
            ("dv_roi_req_c1", {}, {"req": TA + "\u0085"}),
            ("a_roi_dv", {"req": TA}, {}),
            ("dv_roi_a", {}, {"req": TA})):
        so._cache.clear()
        del reqs[:]
        r1 = kq(lambda: f5(**truoc))[0]
        r2_ = kq(lambda: f5(**sau))[0]
        out["S5"][lab] = {"truoc": r1, "sau": r2_, "reqs": [x["auth"] for x in reqs]}

    # ---- S7: adapter doc kho -> token nhan duoc
    class Stop(Exception):
        pass
    rec = {}

    class Svc:
        async def _token_ok(self, routing, token, thang):
            rec["tok"] = token
            raise Stop()

        async def _dw_checked(self, *a, **k):
            return None
    sg, en = supply_service.get_supply_service, dw_reader.enabled
    supply_service.get_supply_service = lambda: Svc()
    dw_reader.enabled = lambda: True
    P7 = {
        "hoi_sau": (hs, lambda a: {"filters": {"factoryCode": "TMS", "chiSo": "loi", "lineCode": "LINE1",
                                               "from": "2026-08-01", "to": "2026-08-02"}, "auth": a, "locale": "vi"}),
        "truy_vet": (tv, lambda a: {"filters": {"factoryCode": "TMS"}, "args": {"chieu": "nguoc", "ten": "label_no",
                                                                                "ma": "ABC123"}, "auth": a}),
        "tra_kho": (tk, lambda a: {"filters": {"factoryCode": "TMS", "from": "2026-08-01", "to": "2026-08-02"},
                                   "auth": a, "locale": "vi"}),
    }
    for ad, (m, pf) in P7.items():
        for lab, a in HOP_LE + HONG:
            rec.clear()
            r = kq(lambda: m.chay(pf(a)), a)[0]
            out["S7"]["%s|%s" % (ad, lab)] = {"tok": rec.get("tok", "<khong toi>"), "kq": r[:60]}
    supply_service.get_supply_service = sg
    s = supply_service.get_supply_service()
    for lab, a in HOP_LE + HONG:
        rec.clear()

        async def tok_ok(factory, token, month):
            rec["tok"] = token
            raise Stop()
        s._token_ok = tok_ok
        kq(lambda: s._dw_checked({"auth": a}, "TMS", "2026-08", lambda *x: None, None), a)
        out["S7"]["supply_dw|%s" % lab] = {"tok": rec.get("tok", "<khong toi>")}
    del s._token_ok
    dw_reader.enabled = en
    # dem_serial: di het tới MES gia, xem header
    goc = ds.giai_may

    async def gm(text, fac, token=None):
        rec["tok"] = token if token is not None else _ai_hoi_v5()
        return {"ma": "M01", "ten": "May 01", "process_id": 7, "so_may": 1}
    ds.giai_may = gm
    for lab, a in HOP_LE + HONG:
        rec.clear()
        oee_service.get_oee_service()._cache.clear()
        del reqs[:]
        r = kq(lambda: ds.chay({"filters": {"factoryCode": "TMS"},
                                "args": {"ngay": "2026-08-01", "gio_tu": "08:00", "gio_den": "10:00"},
                                "text": "dem serial may 01 8h den 10h ngay 2026-08-01", "auth": a, "locale": "vi"}), a)[0]
        out["S7"]["dem_serial|%s" % lab] = {"tok": rec.get("tok", "<khong toi>"), "reqs": [x["auth"] for x in reqs]}
    ds.giai_may = goc

    def bo_nhay(v):
        return v if isinstance(v, (str, int, float, type(None), list, dict, bool)) else repr(v)
    for k in out["S7"]:
        out["S7"][k]["tok"] = bo_nhay(out["S7"][k]["tok"])
    out["logs"] = logs
    sys.stdout.write("@@@" + json.dumps(out, ensure_ascii=True, default=str) + "\n")


if len(sys.argv) > 2 and sys.argv[1] == "--probe":
    probe(sys.argv[2])
    sys.exit(0)


# ================================================================= phan chinh
FAILS, BIET = [], []
N = [0]


def check(ten, ok, ct=""):
    N[0] += 1
    if not ok:
        FAILS.append(("%s %s" % (ten, ct))[:400])


def chay_probe(root):
    env = {k: v for k, v in os.environ.items()
           if not re.search(r"TOKEN|KEY|SECRET|PASS|DATABASE|MES_|GROQ", k, re.I)}
    p = subprocess.run([sys.executable, os.path.abspath(__file__), "--probe", root], capture_output=True, text=True,
                       timeout=900, cwd=root, env=env)
    for ln in p.stdout.splitlines():
        if ln.startswith("@@@"):
            return json.loads(ln[3:])
    err = (p.stderr or p.stdout)[-800:]
    for t in (TA, TB, TDV):
        err = err.replace(t, "<tok>")
    raise RuntimeError("probe %s hong: %s" % (root, err))


# E809 (GS E555/E312-A1): the old tree returns BOTH receipt groups (PURCHASE
# + PRODUCTION) for a wh plan, the new tree filters to the plan's scope type
# (1 group, PURCHASE). Comparing the raw results can never match, so the old
# result is filtered to the same type first, then compared EXACTLY (no loose
# comparison): rows whose "type" is the plan's scope type are kept, the rest
# are dropped. The scope type is the plan's _scope loai_nhap (PLAN["wh"]).
def _loc_wh_cu(kq_cu, loai="PURCHASE"):
    """Old-tree wh result JSON, filtered to the scope type, in canonical form."""
    try:
        data = json.loads(kq_cu)
    except Exception:  # noqa: BLE001 - non-JSON result (EXC:...) stays as-is
        return kq_cu
    if isinstance(data, list):
        data = [r for r in data if not isinstance(r, dict) or r.get("type") == loai]
    return json.dumps(data, sort_keys=True, default=str, ensure_ascii=True)


def tu_kiem_loc_wh():
    """Self-check of _loc_wh_cu on fake data (the old tree a7b9c56 is not in
    this clone, so the real S1 comparison runs on 113; see CAN-S2)."""
    _cu = json.dumps([
        {"type": "PURCHASE", "month": "2026-08", "docs": 2, "docs_not_received": 1,
         "plan_qty": 20.0, "actual_qty": 8.0, "fulfillment_pct": 40.0},
        {"type": "PRODUCTION", "month": "2026-08", "docs": 1, "docs_not_received": 0,
         "plan_qty": 10.0, "actual_qty": 8.0, "fulfillment_pct": 80.0},
    ], sort_keys=True)
    _moi = json.dumps([
        {"type": "PURCHASE", "month": "2026-08", "docs": 2, "docs_not_received": 1,
         "plan_qty": 20.0, "actual_qty": 8.0, "fulfillment_pct": 40.0},
    ], sort_keys=True)
    check("tu kiem loc wh: ket qua cu loc PURCHASE == ket qua moi (bang nhau tuyet doi)",
          strip_unreceived_json(_loc_wh_cu(_cu)) == strip_unreceived_json(_moi))
    check("tu kiem loc wh: KHONG loc thi cu != moi (loc la thu lam cho so sanh dung)",
          strip_unreceived_json(_cu) != strip_unreceived_json(_moi))
    _loc = json.loads(_loc_wh_cu(_cu))
    check("tu kiem loc wh: loc giu dung 1 dong PURCHASE",
          len(_loc) == 1 and _loc[0].get("type") == "PURCHASE", str(_loc)[:120])
    check("tu kiem loc wh: ket qua khong phai JSON giu nguyen",
          _loc_wh_cu("EXC:CauLoi") == "EXC:CauLoi")
    check("tu kiem loc wh: cu chi co PRODUCTION -> loc ve rong",
          json.loads(_loc_wh_cu(json.dumps([{"type": "PRODUCTION", "month": "2026-08"}]))) == [])


def danh_gia(moi, cu, nhan=""):
    """Tra ve so loi (cung ghi FAILS) cua ban 'moi' so voi 'cu'."""
    truoc = len(FAILS)
    p = nhan + " " if nhan else ""
    ok_auth = {"Bearer " + TA}
    # S1: hop le -> y het ban cu
    for k, v in moi["S1"].items():
        c = cu["S1"].get(k)
        check(p + "S1 %s request y het a7b9c56" % k, c is not None and v["reqs"] == c["reqs"],
              "moi=%s cu=%s" % ([x[2] for x in v["reqs"]][:3], [x[2] for x in (c or {}).get("reqs", [])][:3]))
        # E809: for wh, the old result is filtered to the plan's scope type
        # first (2 groups -> 1 PURCHASE group), then compared EXACTLY; the
        # other adapters still compare the raw old result. NOT a loose
        # comparison: the filtered old result must equal the new one byte
        # for byte after the shared unreceived-column strip.
        _cu_kq = _loc_wh_cu(c["kq"]) if k.startswith("wh|") else c["kq"]
        check(p + "S1 %s ket qua y het a7b9c56" % k, c is not None and strip_unreceived_json(v["kq"]) == strip_unreceived_json(_cu_kq), v["kq"][:80])
        if k.startswith("wh|"):
            _cot = collect_unreceived_values(v["kq"])
            # E759: the plan carries the PURCHASE scope, so both trees return
            # only the PURCHASE group (the PRODUCTION rows are fetched but
            # filtered out before aggregation); the column rule is checked on
            # the group in scope: 1 unreceived purchase document.
            check(p + "S1 %s docs_not_received dung luat (PURCHASE 1 chua nhan)" % k,
                  sorted(_cot) == [1], str(_cot)[:80])
        lab = k.split("|")[1]
        if lab in ("khong_gui", "mes_none"):
            check(p + "S1 %s khong gui -> chi token dich vu (nhu cu)" % k,
                  bool(v["reqs"]) and all(x[2] == "Bearer " + TDV for x in v["reqs"]))
        else:
            check(p + "S1 %s co request, moi request = token nguoi hoi" % k,
                  bool(v["reqs"]) and all(x[2] in ok_auth for x in v["reqs"]),
                  str(sorted({x[2] for x in v["reqs"]}))[:120])
            check(p + "S1 %s ket qua khong co du lieu dich vu / nguoi khac" % k,
                  "TAGDV" not in v["kq"] and "TAGBBB" not in v["kq"])
    # E759 gate (one pinned case for this family): a wh plan with no receipt
    # type asks back (wh_hoi_loai) and never reaches MES.
    _g = moi.get("gate_wh") or {}
    check(p + "E759 gate wh khong loai -> CauLoi, 0 luot MES",
          _g.get("exc") == "EXC:CauLoi" and _g.get("n_req") == 0, str(_g))
    # S2
    for i, vong in enumerate(moi["S2"]):
        for ai, auth in vong["reqs"]:
            # B111: DV (yeu cau khong token, dong thoi) -> 0 luot MES -> request nao cua DV cung sai (mong None)
            mong = {"A": "Bearer " + TA, "B": "Bearer " + TB}.get(ai)
            check(p + "S2 vong %d request cua %s mang dung token" % (i, ai), auth == mong, "got=%s" % (
                {"Bearer " + TA: "A", "Bearer " + TB: "B", "Bearer " + TDV: "DV"}.get(auth, "?")))
        for ad, ai, r in vong["res"]:
            la = {"A": ("TAGBBB", "TAGDV"), "B": ("TAGAAA", "TAGDV"), "DV": ("TAGAAA", "TAGBBB")}[ai]
            check(p + "S2 vong %d %s cua %s khong lan du lieu" % (i, ad, ai), not any(t in r for t in la), r[:80])
            if ai == "DV":  # B111 (doi ky vong): truoc la "chay xong bang token dich vu"
                check(p + "S2 vong %d %s cua DV (khong token) -> CanDangNhapMes" % (i, ad),
                      r == "EXC:CanDangNhapMes", r)
            else:
                check(p + "S2 vong %d %s cua %s chay xong" % (i, ad, ai), not r.startswith("EXC:"), r)
    sc = moi["S2_cache"]
    for ai, auth in sc["reqs"]:
        check(p + "S2 cache oee request %s dung token" % ai,
              auth == {"A": "Bearer " + TA, "B": "Bearer " + TB}.get(ai))
    # B111 (doi ky vong): DV dong thoi = yeu cau khong token -> CanDangNhapMes, 0 luot MES, khong an cache A/B
    for (ai, tag_ok), r in zip((("A", "TAGAAA"), ("B", "TAGBBB"), ("DV", None), ("A", "TAGAAA"), ("B", "TAGBBB")),
                               sc["res"]):
        if ai == "DV":
            check(p + "S2 cache oee DV (khong token) -> CanDangNhapMes, khong du lieu ai", r == "EXC:CanDangNhapMes", r[:80])
            continue
        check(p + "S2 cache oee %s nhan du lieu cua minh" % ai, tag_ok in r and
              not any(t in r for t in {"TAGAAA", "TAGBBB", "TAGDV"} - {tag_ok}), r[:80])
    check(p + "S2 cache oee: A, B moi nguoi it nhat 1 luot MES, DV 0 luot",
          {"A", "B"} <= {a for a, _ in sc["reqs"]} and "DV" not in {a for a, _ in sc["reqs"]}, str(sc["reqs"]))
    # S3: token hong -> khong request bang token dich vu / nguoi khac
    for k, v in moi["S3"].items():
        auths = {x[2] for x in v["reqs"]}
        lab = k.split("|")[1]
        if lab.startswith("la_"):
            # auth khong phai dict: thiet ke "coi nhu khong gui" -> dich vu (supply da vay tu B09c2b3); khong van
            check(p + "S3 %s auth khong phai dict khong van AttributeError" % k, "AttributeError" not in v["kq"])
            continue
        check(p + "S3 %s token hong khong goi MES bang token dich vu" % k, "Bearer " + TDV not in auths,
              str(auths))
        check(p + "S3 %s token hong khong goi MES bang token khac" % k, not (auths & {"Bearer " + TA, "Bearer " + TB}))
        check(p + "S3 %s token hong -> TokenHong / MesAuthError" % k,
              v["kq"] in ("EXC:TokenHong", "EXC:MesAuthError"), v["kq"][:60])
    # S4
    for k, v in moi["S4"].items():
        tok = "Bearer " + (T401 if k.endswith("401") else T403)
        auths = {x[2] for x in v["reqs"]}
        check(p + "S4 %s chi goi bang token nguoi hoi" % k, auths == {tok}, str(auths))
        check(p + "S4 %s khong co du lieu dich vu trong ket qua" % k, "TAGDV" not in v["kq"])
        c = cu["S4"].get(k)
        check(p + "S4 %s ket qua nhu a7b9c56" % k, c is not None and strip_unreceived_json(c["kq"]) == strip_unreceived_json(v["kq"]), v["kq"][:60])
    # S5: cache
    for lab, v in moi["S5"].items():
        c = cu["S5"][lab]
        if lab in ("a_roi_dv", "dv_roi_a"):
            check(p + "S5 %s du lieu khong lan" % lab,
                  ("TAGDV" in v["sau"]) == (lab == "a_roi_dv") and ("TAGAAA" in v["sau"]) == (lab == "dv_roi_a"),
                  v["sau"][:60])
            continue
        if lab == "bearer_tab_roi_dv":
            check(p + "S5 %s nguoi khong token KHONG nhan du lieu cua A tu cache" % lab, "TAGAAA" not in v["sau"],
                  "sau=%s (a7b9c56: %s)" % (v["sau"][:50], c["sau"][:50]))
        else:
            check(p + "S5 %s token hong/la KHONG an cache cua token dich vu" % lab, "TAGDV" not in v["sau"],
                  "sau=%s (a7b9c56: %s)" % (v["sau"][:50], c["sau"][:50]))
    # S6: log / ket qua / loi khong co token
    blob = "\n".join(moi["logs"] + moi["msgs"])
    for t in (TA, TB, TDV, T401, T403):
        check(p + "S6 token %s... khong co trong log / thong diep loi" % t[:14], t not in blob)
    for nhom in ("S1", "S3", "S4"):
        for k, v in moi[nhom].items():
            check(p + "S6 %s %s ket qua khong chua token" % (nhom, k), all(t not in v["kq"] for t in (TA, TB, TDV)))
    # S7
    for k, v in moi["S7"].items():
        ad, lab = k.split("|")
        c = cu["S7"].get(k)
        if lab in dict(HOP_LE):
            check(p + "S7 %s token nhan duoc = a7b9c56" % k, c is not None and c["tok"] == v["tok"],
                  "moi=%s cu=%s" % (str(v["tok"])[:30], str((c or {}).get("tok"))[:30]))
        else:
            check(p + "S7 %s token hong -> khong phai token nguoi khac" % k, v["tok"] in (None, "", "<khong toi>"),
                  str(v["tok"])[:30])
            if ad == "dem_serial":
                check(p + "S7 %s khong te hon a7b9c56" % k, c is not None and
                      ("Bearer " + TDV in v["reqs"]) <= ("Bearer " + TDV in c["reqs"]))
                if "Bearer " + TDV in v["reqs"] and not nhan:
                    BIET.append("dem_serial token hong (%s) -> goi MES bang token DICH VU (co tu a7b9c56)" % lab)
    return len(FAILS) - truoc


def grep_mot_cua():
    ad = os.path.join(BACKEND, "app", "adapters")
    for fn in sorted(os.listdir(ad)):
        if not fn.endswith(".py"):
            continue
        src = open(os.path.join(ad, fn), encoding="utf-8").read()
        for i, ln in enumerate(src.splitlines(), 1):
            s = ln.split("#")[0]
            # BAI 54 v4: header MES dung o MOT ham auth_plan.authorization (no goi mes_token.bearer) -> luat doi tu
            # "qua mes_token.bearer" sang "qua auth_plan.authorization"; trong auth_plan chinh no thi qua bearer.
            if re.search(r"[\"']Authorization[\"']\s*[\]:]", s) and "Authorization\"]" not in s.replace(" ", "") \
                    and "auth_plan.authorization(" not in s and fn not in ("mes_gateway.py",):
                check("S8 %s:%d Authorization khong qua auth_plan.authorization" % (fn, i), False, s.strip()[:100])
            if re.search(r"httpx\.(Async)?Client\(|httpx\.(get|post|request)\(", s):
                check("S8 %s:%d httpx ngoai cua mes_gateway" % (fn, i),
                      fn in ("mes_gateway.py", "llama_client.py", "ollama_client.py", "mes_api_adapter.py"),
                      s.strip()[:100])
        if fn in ("oee_service.py", "wh_service.py", "supply_service.py", "views_service.py", "dem_serial_service.py",
                  "hoi_sau_service.py", "tra_kho_service.py", "truy_vet_service.py"):
            check("S8 %s khong con tu doc plan['auth']" % fn,
                  not re.search(r"plan\.get\([\"']auth[\"']\)|plan\[[\"']auth[\"']\]", src))
            check("S8 %s khong goi httpx truc tiep" % fn, "httpx.AsyncClient(" not in src and "httpx.Client(" not in src)


DOT_BIEN = [
    # BAI 54 v4: _REQ_TOKEN / _KHOA / bearer rieng tung dich vu da bo -> neo doi sang MOT cho chung (khai bao +
    # auth_plan.authorization); y nghia moi dot bien giu nguyen.
    ("bo tu choi token hong (token_nguoi_hoi)", "app/adapters/auth_plan.py",
     # B111: sau nhanh hong co them nhanh CanDangNhapMes -> chuoi goc doi theo (y dot bien giu nguyen)
     "    if k.hong:\n        raise _ghi(k, mes_token.TokenHong())\n    if k.token is None",
     "    if k.token is None"),
    ("dao thu tu mes_token/token", "app/adapters/mes_token.py",
     'USER_TOKEN_KEYS = ("mesToken", "mes_token", "externalApiToken"',
     'USER_TOKEN_KEYS = ("mesToken", "externalApiToken", "mes_token"'),
    ("wh khong dat token nguoi hoi (tu dung header)", "app/adapters/wh_service.py",
     "auth_plan.authorization(self._token, token)", "mes_token.bearer(self._token)"),
    ("khoa cache oee bo token", "app/adapters/oee_service.py",
     "_tok = auth_plan.khoa_token(auth_plan.token_nguoi_hoi())", '_tok = "-"'),
    ("views thieu token lay token nguoi khac", "app/adapters/views_service.py",
     "        auth_plan.token_nguoi_hoi()\n",
     '        auth_plan._NGUOI_HOI.set(auth_plan._Khai(auth_plan.token_nguoi_hoi() or "%s", False, "yeu_cau"))\n' % TA),
    ("supply token dich vu dung truoc", "app/adapters/supply_service.py",
     "auth_plan.authorization(self._token, token)", "mes_token.bearer(self._token, auth_plan.token_nguoi_hoi())"),
    # BAI 45 (B62y, S1t 22/10): tra_kho gio lay token qua auth_plan.token_nguoi_hoi (mot luat moi cua, hong ->
    # TokenHong); moc cu `token_tu_plan(plan, mes_token.clean)` khong con. Y nghia dot bien giu nguyen: thieu token
    # nguoi hoi thi lay token nguoi khac (TB) -> S7 phai do.
    ("tra_kho bo kiem token", "app/adapters/tra_kho_service.py",
     "token = auth_plan.token_nguoi_hoi()", 'token = auth_plan.token_nguoi_hoi() or "%s"' % TB),
]


def main():
    # E809: self-check of the wh old-result filter on fake data. It runs
    # first, so it also runs where the old tree a7b9c56 is unavailable (this
    # clone); the real S1 comparison still needs 113 (CAN-S2). check() is
    # silent on success, so the self-check prints its own line here.
    _n0, _f0 = N[0], len(FAILS)
    tu_kiem_loc_wh()
    _tot = N[0] - _n0
    print("tu kiem loc wh (du lieu gia): %d/%d DAT" % (_tot - (len(FAILS) - _f0), _tot))
    tmp = tempfile.mkdtemp(prefix="b62x_tester_")
    try:
        cu_root = os.path.join(tmp, "cu")
        os.makedirs(cu_root)
        a = subprocess.run(["git", "-C", REPO, "archive", CU, "Backend/app"], capture_output=True)
        if a.returncode:
            print("HONG — khong lay duoc %s" % CU)
            sys.exit(1)
        subprocess.run(["tar", "-x", "-C", cu_root], input=a.stdout, check=True)
        cu = chay_probe(os.path.join(cu_root, "Backend"))
        moi = chay_probe(BACKEND)
        danh_gia(moi, cu)
        grep_mot_cua()
        # S9 dot bien
        for ten, rel, old, new in DOT_BIEN:
            d = os.path.join(tmp, "db")
            shutil.rmtree(d, ignore_errors=True)
            shutil.copytree(os.path.join(BACKEND, "app"), os.path.join(d, "app"),
                            ignore=shutil.ignore_patterns("__pycache__"))
            f = os.path.join(d, rel)
            src = open(f, encoding="utf-8").read()
            if src.count(old) < 1:
                check("S9 dot bien '%s' ap duoc" % ten, False)
                continue
            open(f, "w", encoding="utf-8").write(src.replace(old, new))
            luu, luu_b = FAILS[:], BIET[:]
            n0 = N[0]
            try:
                so = danh_gia(chay_probe(d), cu, "[db]")
            except RuntimeError as e:
                so = 1 if "Error" in str(e) else 0
            del FAILS[:]
            FAILS.extend(luu)
            BIET[:] = luu_b
            N[0] = n0
            check("S9 dot bien '%s' bi bat" % ten, so > 0)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    for b in sorted(set(BIET)):
        print("BIET:", b)
    for f in FAILS:
        print("LOI:", f)
    # BAI 41 SUA: mot dong in cho ca hai nhanh (run_all test_run_all ca 17), noi dung y het ban e74261e
    print("%s — %d loi / %d ca" % ("HONG" if FAILS else "DAT", len(FAILS), N[0]))
    if FAILS:
        sys.exit(1)


if __name__ == "__main__":
    main()
