# -*- coding: utf-8 -*-
"""MUSE-C28 tester: auth_plan.token_tu_plan / khoa_token + 8 adapter (oee, wh, supply, views, dem_serial, hoi_sau,
tra_kho, truy_vet) voi auth/token kieu la; so voi ban cu 81c166c (git show -> thu muc mktemp, chay probe rieng).
  A. token_tu_plan / khoa_token tu than (plan None/{}/thieu auth/auth long la, 60+ dau vao, hieu nang)
  B. moi adapter x moi auth la: khong van AttributeError/UnicodeError/NameError/TypeError...
  C. token HOP LE: gia tri token adapter nhan + khoa cache oee Y HET ban cu
  D. khong ro token vao log, khoa cache khong chua token tho
0 Groq / 0 MES (adapter bi vo hieu o buoc dau), token chi la chuoi gia. Chay: python tests/test_c28_tester.py (tu Backend)."""
import contextlib
import hashlib
import importlib.util
import json
import logging
import os
import subprocess
import sys
import tempfile
import shutil
import time

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
CU = "81c166c"
TA = "TOKGIA-C28-A"
TB = "TOKGIA-C28-B"
LAN = ("AttributeError", "UnicodeEncodeError", "UnicodeError", "NameError", "TypeError", "ValueError", "KeyError",
       "UnicodeDecodeError", "IndexError")

# ============================================================== probe (chay trong tien trinh con, tren cay ma tuy chon)
def _auths():
    return [
        ("hl_mes", {"mes_token": TA}), ("hl_token", {"token": TA}), ("hl_strip", {"mes_token": " " + TA + " "}),
        ("hl_bearer", {"mes_token": "Bearer " + TA}), ("hl_mes_rong_token", {"mes_token": "", "token": TB}),
        ("hl_ca_hai", {"mes_token": TA, "token": TB}), ("hl_mes_none_token", {"mes_token": None, "token": TB}),
        ("hl_mes_vohinh_giua_token", {"mes_token": "a​b", "token": TB}),
        ("hl_mes_bearer_tron_token", {"mes_token": "Bearer ", "token": TB}),
        ("la_chuoi", "chuoi"), ("la_list", []), ("la_so", 7), ("la_none", None), ("la_rong", {}),
        ("la_bool", True), ("la_bytes", b"x"), ("la_tuple", ("a",)),
        ("la_mes123", {"mes_token": 123}), ("la_tok_sur", {"token": "\ud800"}), ("la_mes_sur", {"mes_token": "\ud800"}),
        ("la_tok123", {"token": 123}), ("la_tok_true", {"token": True}), ("la_mes_bytes", {"mes_token": b"x"}),
        ("la_mes_nul", {"mes_token": "a\x00b"}), ("la_mes_nl", {"mes_token": "a\nb"}),
        ("la_mes_list", {"mes_token": [TA]}), ("la_mes_dict", {"mes_token": {"a": 1}}),
        ("la_mes_obj", {"mes_token": object()}), ("la_bearer_tron", {"mes_token": "Bearer "}),
        ("la_ba_khoang", {"mes_token": "   ", "token": "  "}), ("la_dai", {"mes_token": "x" * 200000}),
        ("la_tok_nl", {"token": "a\r\nb"}), ("la_kieu_str", {"mes_token": TA, "auth": "x"}),
    ]


def _ctx_tu_auth(auth):
    """BAI 54 v4: auth kieu cu -> context yeu cau ({"mes_token": a, "token": b} -> mes_token / externalApiToken, cung thu
    tu ung vien cu); khong phai dict -> {} = khai "khong token"."""
    if not isinstance(auth, dict):
        return {}
    ctx = {}
    if "mes_token" in auth:
        ctx["mes_token"] = auth.get("mes_token")
    if "token" in auth:
        ctx["externalApiToken"] = auth.get("token")
    return ctx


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
    os.environ.update({
        "EXTERNAL_API_BASE_URL": "http://mes-gia.invalid",
        "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://mes-a.invalid", "FAC01": "http://mes-a.invalid",
                                             "DJVN": "http://mes-b.invalid", "DJVN1": "http://mes-b.invalid"}),
        "EXTERNAL_API_TOKEN": "TOKGIA-DICHVU", "OEE_API_TOKEN": "TOKGIA-DICHVU",
        "DW_READ_ENABLED": "0", "REDIS_ENABLED": "false", "TRA_KHO_CHAT": "1",
        "API_KEYS": "khoa-api-sun-c28t", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
        "BACKEND": "groq", "PORT": "8000", "TOOL_SCHEMA_ENABLED": "true", "DATABASE_ENABLED": "false",
        "DATABASE_URL": "postgresql://c28:x@127.0.0.1:1/khong_co"})
    for k in [k for k in os.environ if k.startswith("MES_FACTORY_BASE_URL_")] + ["MES_FACTORY_ROUTES",
                                                                                  "MES_FACTORY_API_CODES", "MES_API_TOKEN"]:
        os.environ.pop(k, None)
    import asyncio
    logs = []

    class H(logging.Handler):
        def emit(self, r):
            try:
                logs.append(r.getMessage() + " " + str(r.args))
            except Exception:
                logs.append("?")
    logging.getLogger().addHandler(H())
    logging.getLogger().setLevel(0)
    from app.adapters import (oee_service, wh_service, supply_service, views_service, dem_serial_service as ds,
                              hoi_sau_service as hs, tra_kho_service as tk, truy_vet_service as tv, dw_reader)
    from app.planner import factory_registry as fr

    class Stop(Exception):
        pass

    def mo_ta(v):
        return v.encode("unicode_escape").decode("ascii") if isinstance(v, str) and len(v) < 100 else "<%s>" % type(v).__name__

    ket = {}
    rec = {}

    try:
        from app.adapters import auth_plan as _ap
    except ImportError:  # cay rat cu (truoc B62x) chua co auth_plan
        _ap = None
    # BAI 54 v4: token nguoi hoi CHI tu khai bao (plan["auth"] khong con la nguon) -> probe khai nguoi hoi tu auth cua
    # ca nhu cua vao that; cay cu (81c166c) van doc plan / _REQ_TOKEN nhu truoc
    V4 = hasattr(_ap, "authorization")

    def chay(coro, auth=None):
        lp = asyncio.new_event_loop()
        try:
            if V4:
                with _ap.nguoi_hoi(_ctx_tu_auth(auth)):
                    return lp.run_until_complete(coro)
            # BAI 54 v3: probe goi thang adapter (ngoai /analyze) -> khai dich vu; cay cu khong co -> khong khai
            _dv = getattr(_ap, "dich_vu", None)
            with _dv("kiem_thu: test_c28_tester probe: goi thang adapter") if _dv else contextlib.nullcontext():
                return lp.run_until_complete(coro)
        finally:
            lp.close()

    def ghi(ad, lab, fn, auth=None):
        rec.clear()
        try:
            chay(fn(), auth)
            r = "hoanthanh"
        except Stop:
            r = "tok:" + mo_ta(rec.get("tok", "?"))
        except BaseException as e:  # noqa: BLE001
            r = "EXC:" + type(e).__name__
            if "tok" in rec:
                r += "|tok:" + mo_ta(rec["tok"])
        ket.setdefault(ad, {})[lab] = r

    def plan_exec(auth):
        return {"filters": {"factoryCode": "TMS"}, "auth": auth}

    # execute-type: bat _REQ_TOKEN tai routing_key_bat_buoc (ngay sau khi dat)
    goc_rk = fr.routing_key_bat_buoc
    for ad, mod, svc in (("oee", oee_service, oee_service.get_oee_service()),
                         ("wh", wh_service, wh_service.get_wh_service() if hasattr(wh_service, "get_wh_service") else None),
                         ("supply", supply_service, supply_service.get_supply_service()),
                         ("views", supply_service, views_service.ViewsService())):
        if svc is None:
            svc = wh_service.WhService()
        for lab, auth in _auths():
            def rk(*a, _mod=mod):
                rec["tok"] = _ap.token_nguoi_hoi() if V4 else _mod._REQ_TOKEN.get()
                raise Stop()
            fr.routing_key_bat_buoc = rk
            ghi(ad, lab, lambda s=svc, a=auth: s.execute(plan_exec(a)), auth)
    fr.routing_key_bat_buoc = goc_rk

    # khoa cache oee
    svc = oee_service.get_oee_service()
    for lab, auth in _auths():
        tok = None

        class C(dict):
            def get(self, key, *a):
                rec["key"] = repr(key)
                raise Stop()
        svc._cache = C()
        if not V4:
            oee_service._REQ_TOKEN.set(None)

        async def f(a=auth):
            from app.adapters import auth_plan as _ap  # co o ban moi, khong co o ban cu
            raise ImportError

        async def g(a=auth):
            if V4:  # token tu khai bao (chay() khai tu auth), khong tham so
                return await svc._fetch_all("TMS", "/x", {"a": 1})
            try:
                from app.adapters import auth_plan as ap
                oee_service._REQ_TOKEN.set(ap.token_tu_plan({"auth": a}))  # cay truoc v4 (con token_tu_plan)
            except ImportError:
                x = a if isinstance(a, dict) else {}
                oee_service._REQ_TOKEN.set(x.get("mes_token") or x.get("token"))
            return await svc._fetch_all("TMS", "/x", {"a": 1})
        ghi("oee_key", lab, lambda: g(), auth)
        r = rec.get("key")
        ket["oee_key"][lab] = (r if r else ket["oee_key"][lab])
    # khoa cache voi token truc tiep (tham so token=)
    for lab, tokv in (("k_hl", TA), ("k_strip", " " + TA + " "), ("k_none", None), ("k_rong", ""), ("k_so", 123),
                      ("k_dict", {"a": 1}), ("k_sur", "\ud800"), ("k_nl", "a\nb"), ("k_bytes", b"x"), ("k_dai", "x" * 100000)):
        svc._cache = C()
        if not V4:
            oee_service._REQ_TOKEN.set(None)
        rec.clear()
        # v4: tham so token phai trung khai bao -> khai cung gia tri
        ghi("oee_key", lab, lambda t=tokv: svc._fetch_all("TMS", "/x", {"a": 1}, t), {"mes_token": tokv})
        ket["oee_key"][lab] = rec.get("key") or ket["oee_key"][lab]

    # dich vu dung kho: _token_ok ghi token roi Stop
    class Svc:
        async def _token_ok(self, routing, token, thang):
            rec["tok"] = token
            raise Stop()

        async def _dw_checked(self, *a, **k):
            return None
    sg, en = supply_service.get_supply_service, dw_reader.enabled
    supply_service.get_supply_service = lambda: Svc()
    dw_reader.enabled = lambda: True
    plans = {
        "hoi_sau": lambda a: {"filters": {"factoryCode": "TMS", "chiSo": "loi", "lineCode": "LINE1",
                                          "from": "2026-08-01", "to": "2026-08-02"}, "auth": a, "locale": "vi"},
        "truy_vet": lambda a: {"filters": {"factoryCode": "TMS"}, "args": {"chieu": "nguoc", "ten": "label_no",
                                                                           "ma": "ABC123"}, "auth": a, "locale": "vi"},
        "tra_kho": lambda a: {"filters": {"factoryCode": "TMS", "from": "2026-08-01", "to": "2026-08-02"}, "auth": a,
                              "locale": "vi", "sql": "select 1"},
    }
    mods = {"hoi_sau": hs, "truy_vet": tv, "tra_kho": tk}
    for ad, pf in plans.items():
        for lab, auth in _auths():
            ghi(ad, lab, lambda a=auth, m=mods[ad], p=pf: m.chay(p(a)), auth)
    supply_service.get_supply_service, dw_reader.enabled = sg, en

    # supply._dw_checked (dong ~630): token vao _token_ok
    s = supply_service.get_supply_service()
    dw_reader.enabled = lambda: True
    for lab, auth in _auths():
        async def tok_ok(factory, token, month):
            rec["tok"] = token
            raise Stop()
        s._token_ok = tok_ok
        ghi("supply_dw", lab, lambda a=auth: s._dw_checked({"auth": a}, "TMS", "2026-08", lambda *x: None, None), auth)
    del s._token_ok
    dw_reader.enabled = en

    # dem_serial: giai_may nhan token
    goc_gm = ds.giai_may
    for lab, auth in _auths():
        async def gm(text, fac, token=None):
            rec["tok"] = token if token is not None else _ai_hoi_v5()
            raise Stop()
        ds.giai_may = gm
        ghi("dem_serial", lab, lambda a=auth: ds.chay({"filters": {"factoryCode": "TMS"},
                                                       "args": {"ngay": "2026-08-01", "gio_tu": "08:00", "gio_den": "10:00"},
                                                       "text": "dem serial 8h den 10h ngay 2026-08-01", "auth": a,
                                                       "locale": "vi"}), auth)
    ds.giai_may = goc_gm
    sys.stdout.write("@@@" + json.dumps({"ket": ket, "logs": [l for l in logs if "TOKGIA" in l or "xxxxxxxx" in l][:5],
                                         "nlog": len(logs)}, ensure_ascii=True) + "\n")


if len(sys.argv) > 2 and sys.argv[1] == "--probe":
    probe(sys.argv[2])
    sys.exit(0)

# ============================================================== phan chay chinh
FAILS = []
N = [0]


def check(ten, ok, chi_tiet=""):
    N[0] += 1
    if not ok:
        FAILS.append("%s %s" % (ten, chi_tiet))


def chay_probe(root):
    env = dict(os.environ)
    p = subprocess.run([sys.executable, os.path.abspath(__file__), "--probe", root], capture_output=True, text=True,
                       timeout=300, cwd=root, env=env)
    for ln in p.stdout.splitlines():
        if ln.startswith("@@@"):
            return json.loads(ln[3:])
    return {"loi_probe": (p.stderr or p.stdout)[-600:].replace(TA, "<tok>")}


# B62y SUA (S1 08:57 22/10): ky vong theo luat token da chot (mes_token.clean + chon_token). Chuoi khong co trong
# bang -> None (rong / hong). Viet tay, khong goi clean (khong tu chung minh bang chinh ma dang kiem).
MONG_A = {"t1": "t1", " t1 ": "t1", "Bearer t1": "t1", "\r\nA": "A", "x" * 100000: "x" * 100000}
# Gia tri token 4 execute nhan (C): "Bearer <tok>" -> token tran; ung vien hong dung truoc + token that -> token that
MONG_C = {"hl_bearer": "tok:" + TA, "hl_mes_bearer_tron_token": "tok:" + TB, "hl_mes_vohinh_giua_token": "tok:" + TB}


def nap_auth_plan(path):
    # B62y SUA: auth_plan (B62y) import tre app.adapters.mes_token -> can BACKEND tren sys.path (truoc day loi
    # "No module named 'app'" khi chay tu Backend)
    if BACKEND not in sys.path:
        sys.path.insert(0, BACKEND)
    sp =importlib.util.spec_from_file_location("auth_plan_c28", path)
    m = importlib.util.module_from_spec(sp)
    sp.loader.exec_module(m)
    return m


def main():
    ap = nap_auth_plan(os.path.join(BACKEND, "app", "adapters", "auth_plan.py"))
    kt = ap.khoa_token
    # BAI 54 v4: plan KHONG con la nguon token -> phan A khai nguoi hoi tu auth cua plan (nhu context yeu cau) roi doc
    # qua token_tu_plan; luat lam sach / thu tu ung vien giu nguyen ky vong. Khong boc dich_vu ngoai (token long dich vu
    # = TronNguoiHoi).
    V4 = hasattr(ap, "authorization")

    def _ctx_plan(p):
        return _ctx_tu_auth(p.get("auth") if isinstance(p, dict) else None)

    # BAI 54 v5: token_tu_plan / co_token_hong da xoa (khong con cho goi trong app/; token_tu_plan nuot TokenHong ->
    # lui im lang ve API). Cung luat (hong -> None / co gui ma hong) doc qua token_va_hong() -> giu nguyen ky vong.
    # B111 (luat B1): khai "khong token" -> token_nguoi_hoi nem CanDangNhapMes (truoc: None = xuong token dich vu).
    # Phan A do LUAT LAM SACH / CHON token -> "khong co token nguoi hoi" van la None; KHONG_TOKEN dem so lan nem dung
    # CanDangNhapMes de kiem rieng (khong nuot im: loi khac van noi len).
    _CanDN = getattr(ap, "CanDangNhapMes", None)
    KHONG_TOKEN = [0]

    def tp(p):
        if not V4:
            return ap.token_tu_plan(p)
        with ap.nguoi_hoi(_ctx_plan(p)):
            try:
                return ap.token_va_hong()[0]
            except Exception as e:  # noqa: BLE001
                if _CanDN is not None and isinstance(e, _CanDN):
                    KHONG_TOKEN[0] += 1
                    return None
                raise

    def co_hong(p):
        if not V4:
            return ap.co_token_hong(p)
        with ap.nguoi_hoi(_ctx_plan(p)):
            return ap.token_va_hong()[1]
    if not V4:
        # BAI 54 v3: phan A goi thang luat token NGOAI cua vao -> khai dich vu cua chinh module do
        _dv = getattr(ap, "dich_vu", None)
        _khai = _dv("kiem_thu: test_c28_tester: don vi auth_plan ngoai yeu cau") if _dv else contextlib.nullcontext()
        _khai.__enter__()
    sha = lambda s: hashlib.sha256(s.encode("utf-8")).hexdigest()[:12]
    # ---------------- A
    plans = [None, "x", [], {}, 0, 7, True, b"x", ("a",), object()]
    auths = [None, "abc", [], 1, {}, True, b"x", object(), 1.5]
    gt = ["t1", " t1 ", "", "  ", None, 0, 123, True, {}, [], b"x", "a\x00b", "a\nb", "\ud800", "Bearer t1", "\t", "a​b",
          "x" * 100000, "\x7f", "a\u0085b", 1.5, object(), ("a",), "té", "\u0000", "\r\nA"]
    n = 0
    for p in plans:
        check("A plan %r khong None" % type(p).__name__, tp(p) is None)
        n += 1
    # B111: plan khong co auth = khai "khong token" -> moi lan phai la CanDangNhapMes (khong None im lang)
    if _CanDN is not None:
        check("A plan khong token -> CanDangNhapMes (%d/%d)" % (KHONG_TOKEN[0], len(plans)), KHONG_TOKEN[0] == len(plans))
    for a in auths:
        check("A auth %s" % type(a).__name__, tp({"auth": a}) is None)
    for v in gt:
        for k in ("mes_token", "token"):
            try:
                r = tp({"auth": {k: v}})
            except BaseException as e:  # noqa: BLE001
                check("A khong van %s=%r" % (k, type(v).__name__), False, type(e).__name__)
                continue
            # B62y SUA (S1 08:57 22/10, luat da chot): token TRAN — bo mep + tien to "Bearer ", chi ASCII in duoc
            # (33..126); ky tu vo hinh / unicode o giua = hong -> None (truoc: ghim luat cu giu "Bearer t1", "té", "a\u200bb")
            mong = MONG_A.get(v) if isinstance(v, str) else None
            check("A %s=%r" % (k, v if isinstance(v, str) and len(v) < 20 else type(v).__name__),
                  r == mong, "duoc %r" % (r if r is None or len(r) < 20 else "dai"))
    check("A thu tu mes_token>token", tp({"auth": {"mes_token": "a", "token": "b"}}) == "a")
    check("A mes rong -> token", tp({"auth": {"mes_token": "  ", "token": "b"}}) == "b")
    check("A mes None -> token", tp({"auth": {"mes_token": None, "token": "b"}}) == "b")
    check("A mes sai kieu (123) + token that -> ?", tp({"auth": {"mes_token": 123, "token": "b"}}) in (None, "b"))
    check("A Bearer bo tien to (B62y)", tp({"auth": {"mes_token": "Bearer t1"}}) == "t1")
    # B62y SUA: vi du cua S1 — ung vien sach thang ung vien hong dung truoc; chi co ung vien hong -> khong co token
    check("A mes U+3000 + token that -> token", tp({"auth": {"mes_token": "\u3000", "token": "b"}}) == "b")
    check("A mes 'Bearer ' tron + token that -> token", tp({"auth": {"mes_token": "Bearer ", "token": "b"}}) == "b")
    for v in (0, False, [], {}):
        check("A mes=%r -> khong token (hong)" % (v,), tp({"auth": {"mes_token": v}}) is None)
        check("A co_token_hong mes=%r" % (v,), co_hong({"auth": {"mes_token": v}}) is True)
    check("A khong doi plan", (lambda p: (tp(p), p)[1] == {"auth": {"mes_token": " a "}})({"auth": {"mes_token": " a "}}))
    for v, exp in (("t1", sha("t1")), (" t1 ", sha("t1")), ("é", "-"), ("Bearer t1", sha("t1")), (None, "-"), ("", "-"), (123, "-"),
                   ({}, "-"), ("\ud800", "-"), ("a\nb", "-"), ("  ", "-"), (b"x", "-"), (True, "-"), ([], "-"),
                   (object(), "-")):
        try:
            r = kt(v)
        except BaseException as e:  # noqa: BLE001
            r = "THROW " + type(e).__name__
        check("A khoa_token(%s)" % (v if isinstance(v, str) else type(v).__name__), r == exp, "duoc %r" % r)
    check("A khoa 12 hex", len(kt("t1")) == 12 and all(c in "0123456789abcdef" for c in kt("t1")))
    t0 = time.perf_counter()
    with (ap.nguoi_hoi({"mes_token": "tok"}) if V4 else contextlib.nullcontext()):
        for _ in range(100000):
            ap.token_va_hong()[0]
    check("A 100000 lan < 1 s", time.perf_counter() - t0 < 1.0, "%.2f s" % (time.perf_counter() - t0))

    # ---------------- B,C,D
    tmp = tempfile.mkdtemp(prefix="c28t_")
    try:
        sp = subprocess.run(["git", "-C", BACKEND, "archive", CU, "app"], capture_output=True, timeout=120)
        check("B lay ban cu %s" % CU, sp.returncode == 0, sp.stderr.decode()[:200])
        if sp.returncode == 0:
            tp_ = subprocess.run(["tar", "-x", "-C", tmp], input=sp.stdout, capture_output=True, timeout=120)
            check("B giai nen ban cu", tp_.returncode == 0)
            cu = chay_probe(tmp)
            moi = chay_probe(BACKEND)
        else:
            cu = moi = {"loi_probe": "khong co ban cu"}
        check("B probe ban moi chay", "ket" in moi, str(moi.get("loi_probe")))
        check("B probe ban cu chay", "ket" in cu, str(cu.get("loi_probe")))
        if "ket" in moi and "ket" in cu:
            km, kc = moi["ket"], cu["ket"]
            for ad in sorted(km):
                for lab, r in sorted(km[ad].items()):
                    if lab.startswith("la_") or lab.startswith("k_"):
                        ten_loi = r.split("|")[0][4:] if r.startswith("EXC:") else ""
                        check("B %s/%s khong van %s" % (ad, lab, ten_loi), ten_loi not in LAN,
                              "moi=%s cu=%s" % (r[:60], kc.get(ad, {}).get(lab, "?")[:60]))
                    if lab.startswith("la_") and ad not in ("oee_key",) and lab not in ("la_dai", "la_kieu_str", "la_bearer_tron"):
                        tv_ = r.split("tok:", 1)[1] if "tok:" in r else "<NoneType>"
                        check("B %s/%s khong cho token sai kieu/ky tu cam lot vao" % (ad, lab), tv_ in ("<NoneType>",) or ad in ("hoi_sau", "tra_kho", "truy_vet", "dem_serial") and False,
                              "nhan %s" % tv_[:30])
                    if lab.startswith("hl_"):
                        cu_r = kc.get(ad, {}).get(lab, "?")
                        if ad == "oee_key":
                            continue
                        if ad in ("oee", "wh", "supply", "views") and cu_r.startswith("tok:"):
                            cu_r = "tok:" + cu_r[4:].strip()  # de bai: token_tu_plan strip, ban cu giu tho
                        if ad in ("oee", "wh", "supply", "views") and lab in MONG_C:
                            cu_r = MONG_C[lab]  # B62y SUA: luat moi da chot, ban cu 81c166c giu luat cu
                        check("C %s/%s moi == cu" % (ad, lab), r == cu_r, "moi=%s cu=%s" % (r[:70], cu_r[:70]))
                        ten_loi = r.split("|")[0][4:] if r.startswith("EXC:") else ""
                        check("C %s/%s duong HOP LE khong van %s" % (ad, lab, ten_loi), ten_loi not in LAN,
                              "moi=%s" % r[:60])
            # khoa cache: hop le giong cu; khong chua token tho
            for lab, r in km.get("oee_key", {}).items():
                check("D oee_key/%s khong chua token tho" % lab, TA not in r and TB not in r and "x" * 30 not in r)
            check("C oee_key strip: ' tok ' cung khoa voi 'tok' (de bai)", km["oee_key"].get("hl_strip") == km["oee_key"].get("hl_mes"))
            for lab in ("k_hl", "hl_mes", "hl_token", "hl_ca_hai"):
                check("C oee_key/%s == cu" % lab, km["oee_key"].get(lab) == kc["oee_key"].get(lab),
                      "moi=%s cu=%s" % (km["oee_key"].get(lab), kc["oee_key"].get(lab)))
            # B111 (luat B1): luot hoi KHONG token (None / rong) -> CanDangNhapMes, khong tao / doc khoa cache "-" cua
            # token dich vu nhu ban cu 81c166c (che do dich vu tren luot hoi da bo). Ban cu van phai ra khoa "-" (moc).
            for lab in ("k_none", "k_rong"):
                check("C oee_key/%s: ban moi CanDangNhapMes, khong khoa '-' dich vu" % lab,
                      km["oee_key"].get(lab, "").startswith("EXC:CanDangNhapMes"), "moi=%s" % km["oee_key"].get(lab))
                check("C oee_key/%s: ban cu (moc) la khoa '-'" % lab, str(kc["oee_key"].get(lab, "")).endswith("'-')"),
                      "cu=%s" % kc["oee_key"].get(lab))
            check("C khoa k_hl = sha256 12 ky tu", sha(TA) in km["oee_key"].get("k_hl", ""))
            # BAI 41 SUA (S1 chot 21/10, tester e74261e S5): token CO gui ma hong -> TokenHong, KHONG BAO GIO doc / ghi
            # cache khoa "-" (khoa "-" chi cua token dich vu khi nguoi hoi khong gui) — thay ca cu "co khoa '-'"
            for lab in ("k_so", "k_dict", "k_sur", "k_nl"):
                check("B oee_key/%s TokenHong, khong cham cache" % lab,
                      km["oee_key"].get(lab, "").startswith("EXC:TokenHong"), km["oee_key"].get(lab, "")[:80])
            check("D log ban moi khong chua token", not moi.get("logs"), str(moi.get("logs")).replace(TA, "<tok>")[:200])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print("%s — %d loi / %d ca" % ("DAT" if not FAILS else "HONG", len(FAILS), N[0]))
    return FAILS


if __name__ == "__main__":
    f = main()
    for x in f[:400]:
        print("  SAI:", x.replace(TA, "<tok>").replace(TB, "<tok2>")[:260])
    sys.exit(1 if f else 0)
