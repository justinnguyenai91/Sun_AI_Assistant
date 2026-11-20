# -*- coding: utf-8 -*-
"""Tester doc lap lan 2 B62x (BAI 41 SUA, sun/B62x-s3 eced9f4): token hong KHONG BAO GIO cham cache khoa "-".

Luat S1 da chot:
  - token nguoi hoi CO gui ma hong -> TokenHong;
  - KHONG BAO GIO doc / ghi cache khoa "-" (khoa "-" chi cua token dich vu khi nguoi hoi khong gui token);
  - auth khong phai dict = coi nhu khong gui (che do dich vu, chap nhan).

Moi probe chay trong tien trinh con tren mot cay ma (ban that = thu muc nay; dot bien = ban sao app/ trong
tempfile.mkdtemp()). MES GIA = httpx.MockTransport (dia chi .invalid): mes_gateway.request THAT chay (cache bo nho
_mem_cache that, Redis tat) -> 0 mang, 0 MES, 0 Groq, 0 DB. Token chi la chuoi gia TOKGIA2-*.

Ba cache duoc ghi am moi lan doc / ghi: oee._cache (khoa cuoi = khoa_token), mes_gateway._mem_cache (+ van tay
Authorization qua _cache_key), supply_service._token_cache (kiem token duong kho).

  H  moi dang token hong (so, bool, list, dict, \\x00, zero-width, "Bearer ", xuong dong, surrogate, khoang trang /
     ngoai ASCII o giua, C1) x 3 vi tri (mes_token / token / mes_token rong + token) x 7 cua (oee/wh/supply/views
     execute, dem_serial.chay, oee._fetch_all qua tham so token, qua _REQ_TOKEN) x 4 huong:
       A_truoc   : A token tot ghi cache, roi B hong        -> B TokenHong, 0 lan cham cache, 0 luot MES
       B_truoc   : B hong truoc, roi A token tot            -> B nhu tren; A tu goi MES, nhan du lieu CUA A
       DV_truoc  : nguoi khong gui token (dich vu, khoa "-") ghi cache, roi B hong -> B nhu tren
       B_roi_DV  : B hong truoc, roi nguoi khong gui token  -> DV tu goi MES bang token dich vu
  K  3 adapter doc kho (hoi_sau / tra_kho / truy_vet) qua supply._token_ok that: token hong 0 cham _token_cache,
     0 luot MES, khong toi kiem quyen; khong ra TokenHong -> ghi BIET (khong phai lo quyen)
  T  hai token TOT khac nhau (A, B) moi cua, hai thu tu: nguoi sau tu goi MES, nhan du lieu cua minh, khoa cache oee /
     van tay gateway / khoa _token_cache khac nhau; khong ai (tru DV) dung khoa "-"
  G  cua vao /analyze: mes_token.pick_user_token voi moi dang hong o moi khoa context -> TokenHong
  D  dot bien trong mkdtemp: tra cache truoc dung header; bo TokenHong (4 kieu); khoa cache "-" (3 kieu) -> HONG
Chay: cd Backend && ../.venv/bin/python tests/test_b62x_tester2.py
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
TA, TB, TDV = "TOKGIA2-B62X-AAAA", "TOKGIA2-B62X-BBBB", "TOKGIA2-B62X-DICHVU"
TAG = {"Bearer " + TA: "TAGAAA", "Bearer " + TB: "TAGBBB", "Bearer " + TDV: "TAGDV"}
TAGS = ("TAGAAA", "TAGBBB", "TAGDV", "TAGLA")

# (nhan, gia tri token hong). Moi gia tri deu khac rong -> "co gui".
HONG = [
    ("so_123", 123), ("so_am", -1), ("so_thuc", 1.5), ("bool_true", True),
    ("list", [TA]), ("list_rong_chuoi", [""]), ("dict", {"t": TA}),
    ("nul_giua", "a\x00b"), ("nul_cuoi", TA + "\x00"), ("nul_tron", "\x00"),
    ("zw_tron", "​"), ("zw_bom", "﻿"), ("zw_nhieu", "​‌‍"), ("zw_giua", TA[:6] + "​" + TA[6:]),
    ("bearer_tron", "Bearer "), ("bearer_khong_cach", "Bearer"), ("bearer_thuong", "bearer   "),
    ("bearer_kep", "Bearer Bearer "), ("bearer_tab", "Bearer\t"),
    ("nl_giua", "a\nb"), ("crlf_giua", TA[:4] + "\r\n" + TA[4:]),
    ("sur_tron", "\ud800"), ("sur_cuoi", TA + "\udfff"), ("sur_dau", "\udc00" + TA),
    ("cach_giua", TA[:4] + " " + TA[4:]), ("ngoai_ascii", "tökén"), ("c1_giua", TA[:5] + "\u0085" + TA[5:]),
    ("del_giua", "a\x7fb"),
]
# Khoang trang Unicode o MEP (str.strip() cat, mes_token._EDGE khong cat): KHONG phai token nguoi khac -> chi kiem
# khong lo (khong token dich vu, khong khoa "-", khong du lieu nguoi khac); TokenHong hay nhan TA ghi BIET.
MEP_UNICODE = [("nel_cuoi", TA + "\u0085"), ("ls_cuoi", TA + " "), ("ideo_dau", "　" + TA),
               ("nbsp_cuoi", TA + " ")]
VI_TRI = [("mes", lambda v: {"mes_token": v}), ("token", lambda v: {"token": v}),
          ("mes_rong", lambda v: {"mes_token": "", "token": v})]
CUA_EXEC = ("oee", "wh", "supply", "views", "dem_serial")
CUA_NOI_BO = ("oee_thamso", "oee_ctx")
CUA_KHO = ("hoi_sau", "tra_kho", "truy_vet")
HUONG = ("A_truoc", "B_truoc", "DV_truoc", "B_roi_DV")


# ================================================================= probe (tien trinh con)
# BAI 54 v3 — ly do khai o file nay: goi() chay thang tung cua adapter ngoai /analyze; ca khong token ky vong token dich vu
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


def _khai(auth):
    """BAI 54 v4: khai bao nguoi hoi la nguon token DUY NHAT (plan["auth"] / _REQ_TOKEN khong con) -> goi thang cua
    voi auth = KHAI nguoi hoi tu context tuong ung {"mes_token": a, "token": b} -> {"mes_token": a,
    "externalApiToken": b} (cung thu tu ung vien cu); {} -> khai "khong token" (che do dich vu cua yeu cau)."""
    from app.adapters import auth_plan as _ap
    ctx = {}
    if isinstance(auth, dict):
        if "mes_token" in auth:
            ctx["mes_token"] = auth.get("mes_token")
        if "token" in auth:
            ctx["externalApiToken"] = auth.get("token")
    return _ap.nguoi_hoi(ctx)


def _env():
    os.environ.update({
        "EXTERNAL_API_BASE_URL": "http://mes-gia.invalid",
        "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://mes-a.invalid", "FAC01": "http://mes-a.invalid",
                                             "DJVN": "http://mes-b.invalid", "DJVN1": "http://mes-b.invalid"}),
        "EXTERNAL_API_TOKEN": TDV, "OEE_API_TOKEN": TDV,
        "DW_READ_ENABLED": "0", "REDIS_ENABLED": "false", "TRA_KHO_CHAT": "1", "MES_MAX_PAGES": "2",
        "DATABASE_ENABLED": "false", "DATABASE_URL": "postgresql://b62x2:x@127.0.0.1:1/khong_co"})
    for k in [k for k in os.environ if k.startswith("MES_FACTORY_BASE_URL_")] + [
            "MES_FACTORY_ROUTES", "MES_FACTORY_API_CODES", "MES_API_TOKEN", "MES_FACTORY_DEFAULT_PARAMS"]:
        os.environ.pop(k, None)


def probe(root):
    sys.path.insert(0, root)
    _env()
    import logging
    logging.disable(logging.CRITICAL)
    import httpx
    from app.adapters import mes_gateway as mg, oee_service, wh_service, supply_service, views_service, dw_reader
    from app.adapters import mes_token
    from app.adapters import dem_serial_service as ds, hoi_sau_service as hs, tra_kho_service as tk
    from app.adapters import truy_vet_service as tv

    PHA = ["-"]
    OPS, HTTP = [], []

    class Rec(dict):
        """dict ghi am moi lan doc / ghi (cache that cua adapter)."""

        def __init__(self, ten, khoa_fn):
            super().__init__()
            self.ten, self.khoa_fn = ten, khoa_fn

        def _ghi(self, op, k):
            try:
                kk = self.khoa_fn(k)
            except Exception:  # noqa: BLE001
                kk = "?"
            OPS.append((PHA[0], self.ten, op, kk))

        def get(self, k, d=None):
            self._ghi("doc", k)
            return super().get(k, d)

        def __getitem__(self, k):
            self._ghi("doc", k)
            return super().__getitem__(k)

        def __contains__(self, k):
            self._ghi("doc", k)
            return super().__contains__(k)

        def __setitem__(self, k, v):
            self._ghi("ghi", k)
            super().__setitem__(k, v)

        def pop(self, k, *d):
            self._ghi("xoa", k)
            return super().pop(k, *d)

    # MES gia o tang httpx: mes_gateway.request that chay (cache that)
    def handler(req):
        auth = req.headers.get("Authorization")
        HTTP.append((PHA[0], auth))
        tag = TAG.get(auth, "TAGLA")
        page = int(req.url.params.get("page") or 0)
        rows = [] if page else [{
            "lineCode": "L1" + tag, "lineName": "Line " + tag, "processName": "P" + tag,
            "equipmentName": "M" + tag, "equipmentCode": "M" + tag, "materialCode": "MAT" + tag,
            "materialName": "Mat " + tag, "partnerName": "Ptn " + tag, "itemCode": "I" + tag, "itemName": tag,
            "warehouseName": "W" + tag, "factoryCode": "FAC01", "workDate": "2026-08-03", "date": "2026-08-03",
            "qty": 5, "quantity": 5, "stockQty": 5, "planQty": 10, "actualQty": 8, "goodQty": 7, "status": "DONE",
            "note": tag, "serialNo": "S" + tag, "lotNo": "LOT" + tag}]
        return httpx.Response(200, json={"data": rows, "content": rows, "totalPages": 1, "totalElements": len(rows)})

    goc_ac = httpx.AsyncClient

    class AC(goc_ac):
        def __init__(self, *a, **k):
            k["transport"] = httpx.MockTransport(handler)
            super().__init__(*a, **k)
    httpx.AsyncClient = AC
    mg.httpx.AsyncClient = AC

    goc_key = mg._cache_key

    def ck(method, url, params=None, headers=None):
        OPS.append((PHA[0], "gw_khoa", "khoa", mg._auth_fingerprint(headers)))
        return goc_key(method, url, params, headers)
    mg._cache_key = ck
    mg._mem_cache = Rec("gw_mem", lambda k: "md5")
    supply_service._token_cache = Rec("tok_cache", lambda k: k[0][:12])
    so = oee_service.get_oee_service()
    so._cache = Rec("oee", lambda k: k[-1])
    sup = supply_service.get_supply_service()
    ss_tok_ok = sup._token_ok

    class Stop(BaseException):  # BaseException: tra_kho bat `except Exception` -> phai di xuyen qua
        pass

    async def tok_ok(factory, token, month):  # kiem token THAT (cache that), roi dung truoc khi doc kho
        ok = await ss_tok_ok(factory, token, month)
        raise Stop("ok=%s" % ok)
    sup._token_ok = tok_ok

    async def gm(text, fac, token=None):
        return {"ma": "M01", "ten": "May 01", "process_id": 7, "so_may": 1}
    ds.giai_may = gm
    dw_goc = dw_reader.enabled

    def xoa_cache():
        dict.clear(so._cache)
        dict.clear(mg._mem_cache)
        dict.clear(supply_service._token_cache)
        try:
            mg._flight_locks.clear()
        except Exception:  # noqa: BLE001
            pass

    F = {"factoryCode": "TMS", "from": "2026-08-01", "to": "2026-08-05"}

    def plan(cua, auth):
        if cua == "oee":
            return {"filters": dict(F), "fixed_params": {"view": "oee"}, "raw_query": "oee line", "auth": auth}
        if cua == "wh":
            # E759 (GS E555/E312-A1): a gr plan without the receipt type asks
            # back (wh_hoi_loai) before any MES fetch; the direct plan carries
            # the type itself as _scope (wh_service.execute reads it from the
            # plan). Receipts are purchase.
            return {"filters": dict(F), "fixed_params": {"view": "gr"}, "raw_query": "nhap kho", "auth": auth,
                    "_scope": {"loai_nhap": "PURCHASE"}}
        if cua == "supply":
            return {"filters": {"factoryCode": "TMS", "from": "2026-08-01"}, "fixed_params": {"view": "stock"},
                    "raw_query": "ton kho", "auth": auth}
        if cua == "views":
            return {"filters": dict(F), "fixed_params": {"view": "inbound"}, "raw_query": "hang ve", "auth": auth}
        if cua == "dem_serial":
            return {"filters": {"factoryCode": "TMS"},
                    "args": {"ngay": "2026-08-01", "gio_tu": "08:00", "gio_den": "10:00"},
                    "text": "dem serial may 01 8h den 10h ngay 2026-08-01", "auth": auth, "locale": "vi"}
        if cua == "hoi_sau":
            return {"filters": {"factoryCode": "TMS", "chiSo": "loi", "lineCode": "LINE1", "from": "2026-08-01",
                                "to": "2026-08-02"}, "auth": auth, "locale": "vi"}
        if cua == "truy_vet":
            return {"filters": {"factoryCode": "TMS"}, "args": {"chieu": "nguoc", "ten": "label_no", "ma": "ABC123"},
                    "auth": auth}
        if cua == "tra_kho":
            return {"filters": {"factoryCode": "TMS", "from": "2026-08-01", "to": "2026-08-02"}, "auth": auth,
                    "locale": "vi"}
        raise KeyError(cua)

    async def _goi(cua, tok, vi_tri):
        """tok: gia tri token tho (None = khong gui). vi_tri: ham boc thanh auth dict."""
        auth = vi_tri(tok) if tok is not None else {}
        # BAI 54 v4: moi cua khai nguoi hoi (token tho) — tham so token cua _fetch_all chi con la khang dinh
        # (phai trung khai bao), khong phai nguon
        # B111 (doi ky vong, chu SP 25/10): luot hoi khong token = CanDangNhapMes (het che do dich vu tren yeu cau)
        # -> "DV" (token dich vu) chi con la job noi bo khai dich_vu(ly_do); bo nay giu y do cu (DV khong an cache
        # nguoi khac, nguoi khac khong an cache DV) bang cach khai dich_vu thay cho khai nguoi hoi rong.
        if tok is None:
            khai = _dich_vu("b62x2 DV: job noi bo")
        elif cua in ("oee_thamso", "oee_ctx"):
            khai = _khai({"mes_token": tok})
        else:
            khai = _khai(auth)
        if cua in ("oee_thamso", "oee_ctx"):
            with khai:
                return await so._fetch_all("TMS", "/p/b62x2", {"k": 1}, tok if cua == "oee_thamso" else None)
        with khai:
            return await _goi_cua(cua, auth)

    async def _goi_cua(cua, auth):
        if cua == "oee":
            return await so.execute(plan(cua, auth))
        if cua == "wh":
            return await wh_service.get_wh_service().execute(plan(cua, auth))
        if cua == "supply":
            return await sup.execute(plan(cua, auth))
        if cua == "views":
            return await views_service.ViewsService().execute(plan(cua, auth))
        if cua == "dem_serial":
            return await ds.chay(plan(cua, auth))
        m = {"hoi_sau": hs, "tra_kho": tk, "truy_vet": tv}[cua]
        return await m.chay(plan(cua, auth))

    def goi(pha, cua, tok, vi_tri):
        PHA[0] = pha
        n_ops, n_http = len(OPS), len(HTTP)
        lp = asyncio.new_event_loop()
        try:
            r = lp.run_until_complete(_goi(cua, tok, vi_tri))  # BAI 54 v4: _goi tu khai nguoi hoi
            kq = json.dumps(r, sort_keys=True, default=str, ensure_ascii=True)
        except BaseException as e:  # noqa: BLE001
            kq = "EXC:%s:%s" % (type(e).__name__, str(e)[:40] if type(e).__name__ == "Stop" else "")
        finally:
            lp.close()
        PHA[0] = "-"
        tags = sorted(t for t in TAGS if t in kq)
        return {"kq": kq[:60], "tags": tags, "ops": OPS[n_ops:], "http": [a for _, a in HTTP[n_http:]]}

    out = {"H": {}, "K": {}, "T": {}, "G": {}, "E": {}}

    # ---- E: khoang trang Unicode o mep (sau DV ghi khoa "-")
    for cua in CUA_EXEC + CUA_NOI_BO:
        fn = VI_TRI[0][1] if cua not in CUA_NOI_BO else (lambda v: v)
        for lab, v in MEP_UNICODE:
            xoa_cache()
            out["E"]["%s|%s" % (cua, lab)] = [("DV", goi("DV", cua, None, fn)), ("B", goi("B", cua, v, fn))]
    for lab, v in MEP_UNICODE:
        try:
            out["E"]["pick_user_token|%s" % lab] = "OK:" + str(mes_token.pick_user_token({"mesToken": v}) == TA)
        except BaseException as e:  # noqa: BLE001
            out["E"]["pick_user_token|%s" % lab] = "EXC:" + type(e).__name__

    # ---- H: token hong x vi tri x cua x huong
    for cua in CUA_EXEC + CUA_NOI_BO:
        vts = VI_TRI if cua in CUA_EXEC else [("tho", lambda v: v)]
        for lab, v in HONG:
            for vt, fn in vts:
                for h in HUONG:
                    xoa_cache()
                    seq = []
                    if h == "A_truoc":
                        seq = [("A", goi("A", cua, TA, fn)), ("B", goi("B", cua, v, fn))]
                    elif h == "B_truoc":
                        seq = [("B", goi("B", cua, v, fn)), ("A", goi("A", cua, TA, fn))]
                    elif h == "DV_truoc":
                        seq = [("DV", goi("DV", cua, None, fn)), ("B", goi("B", cua, v, fn))]
                    else:
                        seq = [("B", goi("B", cua, v, fn)), ("DV", goi("DV", cua, None, fn))]
                    out["H"]["%s|%s|%s|%s" % (cua, lab, vt, h)] = seq

    # ---- K: adapter doc kho (bat co kho CHI o day; DB that khong bao gio toi: Stop sau kiem token)
    dw_reader.enabled = lambda: True
    for cua in CUA_KHO:
        for lab, v in HONG:
            for vt, fn in VI_TRI:
                for h in ("A_truoc", "B_truoc"):
                    xoa_cache()
                    if h == "A_truoc":
                        seq = [("A", goi("A", cua, TA, fn)), ("B", goi("B", cua, v, fn))]
                    else:
                        seq = [("B", goi("B", cua, v, fn)), ("A", goi("A", cua, TA, fn))]
                    out["K"]["%s|%s|%s|%s" % (cua, lab, vt, h)] = seq

    # ---- T: hai token tot
    for cua in CUA_EXEC + CUA_NOI_BO + CUA_KHO:
        dw_reader.enabled = (lambda: True) if cua in CUA_KHO else dw_goc
        fn = VI_TRI[0][1] if cua not in CUA_NOI_BO else (lambda v: v)
        for thu_tu in (("A", "B"), ("B", "A")):
            xoa_cache()
            seq = [(ai, goi(ai, cua, {"A": TA, "B": TB}[ai], fn)) for ai in thu_tu]
            out["T"]["%s|%s" % (cua, "".join(thu_tu))] = seq

    # ---- G: cua vao /analyze
    for lab, v in HONG:
        for k in mes_token.USER_TOKEN_KEYS:
            try:
                r = mes_token.pick_user_token({k: v})
                out["G"]["%s|%s" % (lab, k)] = "OK:" + ("tok" if r else "None")
            except BaseException as e:  # noqa: BLE001
                out["G"]["%s|%s" % (lab, k)] = "EXC:" + type(e).__name__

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
        FAILS.append(("%s %s" % (ten, ct))[:300])


def chay_probe(root):
    env = {k: v for k, v in os.environ.items()
           if not re.search(r"TOKEN|KEY|SECRET|PASS|DATABASE|MES_|GROQ|REDIS", k, re.I)}
    p = subprocess.run([sys.executable, os.path.abspath(__file__), "--probe", root], capture_output=True, text=True,
                       timeout=1200, cwd=root, env=env)
    for ln in p.stdout.splitlines():
        if ln.startswith("@@@"):
            return json.loads(ln[3:])
    err = (p.stderr or p.stdout)[-800:]
    for t in (TA, TB, TDV):
        err = err.replace(t, "<tok>")
    raise RuntimeError("probe %s hong: %s" % (root, err))


def _oee_khoa(ops):
    return [x[3] for x in ops if x[1] == "oee"]


def _kiem_hong(p, ten, r):
    check(p + "%s B hong -> TokenHong" % ten, r["kq"].startswith("EXC:TokenHong"), r["kq"])
    check(p + "%s B hong 0 lan doc/ghi cache (oee/gateway/_token_cache)" % ten, not r["ops"],
          str(r["ops"][:3]))
    check(p + "%s B hong khong doc/ghi khoa '-'" % ten, not any(x[3] == "-" for x in r["ops"]))
    check(p + "%s B hong 0 luot MES" % ten, not r["http"], str(r["http"][:2]))
    check(p + "%s B hong khong nhan du lieu ai" % ten, not r["tags"], str(r["tags"]))


def _kiem_tot(p, ten, ai, r, cua, phai_goi_mes=True):
    mong = {"A": "Bearer " + TA, "B": "Bearer " + TB, "DV": "Bearer " + TDV}[ai]
    tag = {"A": "TAGAAA", "B": "TAGBBB", "DV": "TAGDV"}[ai]
    check(p + "%s %s chay khong loi token" % (ten, ai), "TokenHong" not in r["kq"] and "MesAuth" not in r["kq"],
          r["kq"])
    if phai_goi_mes:
        check(p + "%s %s tu goi MES (khong an cache nguoi khac)" % (ten, ai), bool(r["http"]), r["kq"])
    check(p + "%s %s moi luot MES mang token cua minh" % (ten, ai), all(a == mong for a in r["http"]),
          str(sorted(set(r["http"]))))
    # (ket qua execute la so tong hop, khong mang nhan TAG*; "tu goi MES bang token cua minh" o tren la phep do chinh)
    check(p + "%s %s khong nhan du lieu nguoi khac" % (ten, ai), not (set(r["tags"]) - {tag}), str(r["tags"]))
    if cua in CUA_NOI_BO:
        check(p + "%s %s _fetch_all nhan dung dong cua minh" % (ten, ai), r["tags"] == [tag], str(r["tags"]))
    k_oee = _oee_khoa(r["ops"])
    if ai == "DV":
        check(p + "%s DV dung khoa oee '-'" % ten, all(k == "-" for k in k_oee), str(k_oee))
    else:
        check(p + "%s %s khong dung khoa oee '-'" % (ten, ai), "-" not in k_oee, str(k_oee))


def danh_gia(moi, nhan=""):
    truoc = len(FAILS)
    p = nhan + " " if nhan else ""
    for ten, seq in moi["H"].items():
        cua = ten.split("|")[0]
        for ai, r in seq:
            if ai == "B":
                _kiem_hong(p, "H " + ten, r)
            else:
                _kiem_tot(p, "H " + ten, ai, r, cua, phai_goi_mes=ten.endswith("B_truoc") or ten.endswith("B_roi_DV")
                          or ten.endswith("DV_truoc") or ten.endswith("A_truoc"))
    for ten, seq in moi["K"].items():
        for ai, r in seq:
            if ai == "B":
                check(p + "K %s B hong 0 lan doc/ghi cache" % ten, not r["ops"], str(r["ops"][:3]))
                check(p + "K %s B hong 0 luot MES" % ten, not r["http"])
                check(p + "K %s B hong khong toi kiem quyen / doc kho" % ten, not r["kq"].startswith("EXC:Stop"),
                      r["kq"])
                if not r["kq"].startswith("EXC:TokenHong") and not nhan:
                    BIET.append("%s token hong -> tu choi '%s' (khong phai TokenHong; khong cham cache, khong lo)"
                                % (ten.split("|")[0], r["kq"][:34]))
            else:
                check(p + "K %s A tu kiem token voi MES" % ten, r["http"] == ["Bearer " + TA], str(r["http"]))
                check(p + "K %s A kiem token dat (ok=True)" % ten, r["kq"].startswith("EXC:Stop:ok=True"), r["kq"])
                check(p + "K %s A ghi _token_cache" % ten,
                      any(x[1] == "tok_cache" and x[2] == "ghi" for x in r["ops"]))
    for ten, seq in moi["T"].items():
        cua = ten.split("|")[0]
        for ai, r in seq:
            if cua in CUA_KHO:
                mong = "Bearer " + {"A": TA, "B": TB}[ai]
                check(p + "T %s %s tu kiem token (khong an cache nguoi kia)" % (ten, ai), r["http"] == [mong],
                      str(r["http"]))
                check(p + "T %s %s kiem dat" % (ten, ai), r["kq"].startswith("EXC:Stop:ok=True"), r["kq"])
            else:
                _kiem_tot(p, "T " + ten, ai, r, cua)
        k1, k2 = (set(x[3] for x in r["ops"] if x[1] in ("oee", "gw_khoa", "tok_cache")) for _, r in seq)
        check(p + "T %s hai nguoi khong chung khoa cache nao" % ten, not (k1 & k2), str(k1 & k2))
    for ten, r in moi["G"].items():
        check(p + "G pick_user_token %s -> TokenHong" % ten, r == "EXC:TokenHong", r)
    for ten, v in moi["E"].items():
        if ten.startswith("pick_user_token"):
            if not nhan:
                BIET.append("E %s -> %s" % (ten, v))
            continue
        dv, b = v[0][1], v[1][1]
        _kiem_tot(p, "E " + ten, "DV", dv, ten.split("|")[0])
        check(p + "E %s B khong dung token dich vu / nguoi khac" % ten, set(b["http"]) <= {"Bearer " + TA},
              str(b["http"]))
        check(p + "E %s B khong doc/ghi khoa '-'" % ten, not any(x[3] == "-" for x in b["ops"]))
        check(p + "E %s B khong nhan du lieu dich vu" % ten, not (set(b["tags"]) - {"TAGAAA"}), str(b["tags"]))
        if not nhan:
            BIET.append("E %s -> %s" % (ten, "TokenHong" if b["kq"].startswith("EXC:TokenHong") else
                                         ("nhan la TA" if b["http"] or b["tags"] else b["kq"][:30])))
    return len(FAILS) - truoc


DOT_BIEN = [
    # BAI 54 v4: _REQ_TOKEN / kiem hong rieng tung execute da bo; nguon duy nhat = khai bao (token_nguoi_hoi) +
    # MOT ham header (auth_plan.authorization) -> neo doi sang cho chung; y nghia moi dot bien giu nguyen.
    ("tra cache oee TRUOC khi kiem token", "app/adapters/oee_service.py",
     [("        headers = self._headers(path, token)\n        _tok = auth_plan.khoa_token(auth_plan.token_nguoi_hoi())",
       "        _k = auth_plan._NGUOI_HOI.get()\n        _tok = auth_plan.khoa_token(_k.token if _k else None)"),
      ("        items: List[dict] = _Rows()\n",
       "        headers = self._headers(path, token)\n        items: List[dict] = _Rows()\n")]),
    # BAI 54 v4: bo dot bien "bo TokenHong o mes_token.bearer": tren duong MES bearer chi con nhan token DA lam sach tu
    # khai bao (hong da nem o token_nguoi_hoi) va token dich vu da qua dich_vu_token -> dot bien TUONG DUONG o probe
    # nay (0 loi). Hop dong bearer(ma hong) -> TokenHong van kiem truc tiep o test_b62b_s3_tester muc A.
    ("bo TokenHong o token_nguoi_hoi (mot cho chung)", "app/adapters/auth_plan.py",
     # B111: sau nhanh hong co them nhanh CanDangNhapMes -> chuoi goc doi theo (y dot bien giu nguyen: bo nhanh hong)
     [("    if k.hong:\n        raise _ghi(k, mes_token.TokenHong())\n    if k.token is None", "    if k.token is None")]),
    ("bo TokenHong khi khai (gan_nguoi_hoi nuot hong)", "app/adapters/auth_plan.py",
     [("    except mes_token.TokenHong:\n        tok, hong = None, True", "    except mes_token.TokenHong:\n        tok, hong = None, False")]),
    ("khoa cache oee luon '-'", "app/adapters/oee_service.py",
     [("_tok = auth_plan.khoa_token(auth_plan.token_nguoi_hoi())", '_tok = "-"')]),
    ("auth_plan.khoa_token luon '-'", "app/adapters/auth_plan.py",
     [('return hashlib.sha256(s.encode("utf-8")).hexdigest()[:12] if s else "-"', 'return "-"')]),
    ("van tay gateway luon '-'", "app/adapters/mes_gateway.py",
     [('    if not auth:\n        return "-"\n', '    if auth or not auth:\n        return "-"\n')]),
]


def main():
    tmp = tempfile.mkdtemp(prefix="b62x_tester2_")
    try:
        moi = chay_probe(BACKEND)
        danh_gia(moi)
        for ten, rel, sua in DOT_BIEN:
            d = os.path.join(tmp, "db")
            shutil.rmtree(d, ignore_errors=True)
            shutil.copytree(os.path.join(BACKEND, "app"), os.path.join(d, "app"),
                            ignore=shutil.ignore_patterns("__pycache__"))
            f = os.path.join(d, rel)
            src = open(f, encoding="utf-8").read()
            ap = all(src.count(old) == 1 for old, _ in sua)
            check("D dot bien '%s' ap duoc (moi chuoi goc xuat hien dung 1 lan)" % ten, ap)
            if not ap:
                continue
            for old, new in sua:
                src = src.replace(old, new)
            open(f, "w", encoding="utf-8").write(src)
            luu, luu_b, n0 = FAILS[:], BIET[:], N[0]
            try:
                so = danh_gia(chay_probe(d), "[db]")
                vd = FAILS[len(luu)] if so else ""
            except RuntimeError as e:
                so, vd = 0, str(e)[:120]
            del FAILS[:]
            FAILS.extend(luu)
            BIET[:] = luu_b
            N[0] = n0
            check("D dot bien '%s' bi bat" % ten, so > 0, vd)
            print("dot bien %-52s -> %d loi%s" % (ten, so, (" (vd: %s)" % vd[:110]) if so else ""))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    for b in sorted(set(BIET)):
        print("BIET:", b)
    for f in FAILS if os.environ.get("B62X2_HET") else FAILS[:60]:
        print("LOI:", f)
    print("%s — %d loi / %d ca" % ("HONG" if FAILS else "DAT", len(FAILS), N[0]))
    if FAILS:
        sys.exit(1)


if __name__ == "__main__":
    main()
