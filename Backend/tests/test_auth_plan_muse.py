# -*- coding: utf-8 -*-
"""B62x (MUSE-C28L): app/adapters/auth_plan.token_tu_plan / khoa_token + 8 adapter lay token qua mot cua.
  A. token_tu_plan / khoa_token tu than (>= 50 dau vao, khong bao gio nem, hieu nang)
  B. moi adapter x auth la: khong AttributeError / UnicodeEncodeError, token nguoi hoi = None
  C. auth hop le {"mes_token": "tok-A"}: _REQ_TOKEN / token adapter nhan == "tok-A", khoa cache oee == sha256 cu
  D. khong co token trong log
  E. dot bien (a) token_nguoi_hoi doc lai plan (b) bo strip (b2) luat mep HEP (c) dao mes_token/token (d) khoa cache oee
     tu tham so (d2) khoa cache tu token tho (e) bo tu choi token hong (B62: token gui ma hong -> TokenHong, KHONG xuong
     token dich vu) (f) bo header truoc cache
BAI 54 v4: plan["auth"] KHONG con la nguon token; test KHAI nguoi hoi (auth_plan.nguoi_hoi) tu auth kieu cu cua tung ca
(_ctx_tu_auth) nhu cua vao that, plan van mang auth de chung minh plan bi bo qua.
Gop sun/job e4f9f174 (HOA-e470fff, BAI 45 muc 1-3): them 3 ca mep RONG (U+3000, U+2028, ZWSP) va dot bien b2/d2 tren ma
hien tai; cac dot bien a/c/e cua ban job neo vao ma truoc BAI 54 v4 (token_tu_plan, _KHOA) nen giu ban cua nhanh nay.
0 Groq / 0 MES / 0 mang (adapter dung o ham gia ngay sau khi lay token). Chay: python tests/test_auth_plan_muse.py
(tu Backend). B62X_ROOT=<thu muc co app/> -> kiem cay do (dung cho dot bien)."""
import contextlib
import asyncio
import hashlib
import json
import logging
import os
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
ROOT = os.environ.get("B62X_ROOT") or BACKEND
sys.path.insert(0, ROOT)
os.environ.update({
    "EXTERNAL_API_BASE_URL": "http://mes-gia.invalid",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://mes-a.invalid", "FAC01": "http://mes-a.invalid",
                                         "DJVN": "http://mes-b.invalid", "DJVN1": "http://mes-b.invalid"}),
    "EXTERNAL_API_TOKEN": "dich-vu-gia", "OEE_API_TOKEN": "dich-vu-gia",
    "DW_READ_ENABLED": "0", "REDIS_ENABLED": "false", "TRA_KHO_CHAT": "1",
    "API_KEYS": "khoa-api-sun-b62x", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "BACKEND": "groq", "PORT": "8000", "TOOL_SCHEMA_ENABLED": "true", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://b62x:x@127.0.0.1:1/khong_co"})
for _k in [k for k in os.environ if k.startswith("MES_FACTORY_BASE_URL_")] + ["MES_FACTORY_ROUTES",
                                                                               "MES_FACTORY_API_CODES", "MES_API_TOKEN"]:
    os.environ.pop(_k, None)

TOK = "tok-A"
FAILS = []
N = [0]
LOGS = []


def check(ten, ok, chi_tiet=""):
    N[0] += 1
    if not ok:
        FAILS.append("%s %s" % (ten, chi_tiet))


class _H(logging.Handler):
    def emit(self, r):
        try:
            LOGS.append(r.getMessage())
        except Exception:  # noqa: BLE001
            LOGS.append(str(r.msg))


logging.getLogger().addHandler(_H())
logging.getLogger().setLevel(0)


class Stop(BaseException):
    """BaseException: adapter co `except Exception` (tra_kho quanh _token_ok) khong duoc nuot diem dung."""


class GiaGet:
    """Khong phai dict nhung co .get — auth kieu nay phai bi coi la khong co token."""
    def get(self, k, d=None):
        return TOK


def sha12(s):
    return hashlib.sha256(s.encode("utf-8")).hexdigest()[:12]


AUTH_LA = [("chuoi", "chuoi"), ("list", []), ("so", 7), ("none", None), ("rong", {}), ("mes123", {"mes_token": 123}),
           ("tok_sur", {"token": "\ud800"}), ("mes_sur", {"mes_token": "\ud800"}), ("gia_get", GiaGet()),
           ("mes_nul", {"mes_token": "a\x00b"}), ("mes_dict", {"mes_token": {"a": TOK}}), ("ba_khoang", {"mes_token": "   "})]
# gui token ma hong -> adapter dat _REQ_TOKEN phai nem TokenHong (B62), khong chay voi token dich vu
HONG = {"mes123", "tok_sur", "mes_sur", "mes_nul", "mes_dict"}
AUTH_HL = [("mes", {"mes_token": TOK}), ("token", {"token": TOK}), ("strip", {"mes_token": " " + TOK + " "}),
           ("mes_rong", {"mes_token": "", "token": TOK}), ("ca_hai", {"mes_token": TOK, "token": "tok-B"}),
           ("bearer_tab", {"mes_token": "bearer\t" + TOK}), ("mes_hong_token", {"mes_token": 123, "token": TOK})]


def _ctx_tu_auth(auth):
    """BAI 54 v4: auth kieu cu cua ca -> context yeu cau ({"mes_token": a, "token": b} -> mes_token / externalApiToken,
    cung thu tu ung vien cu). Khong phai dict / khong token -> {} = khai "khong token" (che do dich vu cua yeu cau)."""
    if not isinstance(auth, dict):
        return {}
    ctx = {}
    if "mes_token" in auth:
        ctx["mes_token"] = auth.get("mes_token")
    if "token" in auth:
        ctx["externalApiToken"] = auth.get("token")
    return ctx


def _khai(auth):
    """Khai nguoi hoi nhu cua vao that (inline: dot bien chi chep file nay)."""
    from app.adapters import auth_plan as _ap
    return _ap.nguoi_hoi(_ctx_tu_auth(auth))


def phan_a():
    from app.adapters import auth_plan as ap
    kt = ap.khoa_token

    # B111 (doi ky vong): luot khong token = CanDangNhapMes (khong con che do dich vu). Bo bang duoi chi so LUAT
    # LAM SACH token -> quy CanDangNhapMes ve (None, False) = "khong token"; rieng viec NEM duoc kiem ngay duoi.
    def tva(auth, plan=None):
        with _khai(auth):
            try:
                return ap.token_va_hong()
            except ap.CanDangNhapMes:
                return None, False

    def tp(auth, plan=None):
        return tva(auth, plan)[0]

    for v in ({}, {"mes_token": "   "}, {"mes_token": ""}, None):
        with _khai(v):
            try:
                ap.token_va_hong()
                r = "khong nem"
            except ap.CanDangNhapMes:
                r = "CanDangNhapMes"
        check("A B111 khai khong token %r -> token_va_hong nem CanDangNhapMes" % (v,), r == "CanDangNhapMes", r)
    # BAI 54 v4 (doi ky vong): luat lam sach = mes_token.clean / pick_user_token (B62y, cung ham voi /analyze):
    # "Bearer X" -> X; so 0 la gia tri GUI ma hong (khong phai rong) -> hong. Ban cu ky vong "Bearer X" giu nguyen /
    # 0 = khong gui (nen da HONG truoc v4).
    for v, exp in (({"mes_token": TOK}, (TOK, False)), ({"mes_token": "Bearer " + TOK}, (TOK, False)),
                   ({"mes_token": "bearer\t" + TOK}, (TOK, False)), ({"mes_token": 123}, (None, True)),
                   ({"token": "\ud800"}, (None, True)), ({"mes_token": "   "}, (None, False)), ({}, (None, False)),
                   ("chuoi", (None, False)), ({"mes_token": 0}, (None, True)), ({"mes_token": 1, "token": TOK}, (TOK, False))):
        check("A token_va_hong(%r)" % (v,), tva(v) == exp, str(tva(v)).replace(TOK, "<tok>"))
    n0 = N[0]
    # plan KHONG con la nguon: khai khong token -> None du plan mang gi; khai TOK -> TOK du plan mang token khac / hong
    for p in (None, "x", [], {}, 0, True, ("a",), {"khac": 1}, {"auth": {"mes_token": "tok-B"}},
              {"auth": {"token": "tok-B"}}):
        check("A plan %r + khai khong token -> None" % (p,), tp({}, p) is None)
    for p in ({"auth": {"mes_token": "tok-B"}}, {"auth": {"mes_token": 123}}, {"auth": "x"}, None):
        check("A plan %r + khai TOK -> TOK" % (p,), tp({"mes_token": TOK}, p) == TOK)
    for a in (None, "abc", [], 1, {}, True, b"x", GiaGet(), ("mes_token", TOK)):
        check("A auth %s -> None" % type(a).__name__, tp(a) is None)
    # BAI 54 v4 (doi ky vong): "Bearer t1" -> "t1" (clean bo tien to), "té" -> khong phai ASCII in duoc -> hong (None)
    bang = [("t1", "t1"), (" t1 ", "t1"), ("", None), ("  ", None), (None, None), (0, None), (123, None),
            (True, None), ({}, None), ([], None), (b"x", None), ("a\x00b", None), ("a\nb", None), ("\ud800", None),
            ("Bearer t1", "t1"), ("\t t1\n", "t1"), ("a\x7fb", None), ("a\u0085b", None), (1.5, None),
            ("té", None),
            # BAI 45 muc 1: luat mep RONG (moi khoang trang Unicode + vo hinh) — token dan kem U+3000 / U+2028 / ZWSP
            ("t1\u3000", "t1"), ("\u2028t1", "t1"), ("\u200bt1\ufeff", "t1")]
    for v, exp in bang:
        for k in ("mes_token", "token"):
            try:
                r = tp({k: v})
            except BaseException as e:  # noqa: BLE001
                r = "NEM " + type(e).__name__
            check("A %s=%r" % (k, v), r == exp, "duoc %r" % (r,))
    check("A mes_token rong + token -> token", tp({"mes_token": "", "token": "b"}) == "b")
    check("A mes_token None + token -> token", tp({"mes_token": None, "token": "b"}) == "b")
    check("A ca hai -> mes_token", tp({"mes_token": "a", "token": "b"}) == "a")
    check("A ca hai (strip) -> mes_token", tp({"mes_token": " a ", "token": "b"}) == "a")
    c = {"mes_token": " a "}
    with ap.nguoi_hoi(c):
        ap.token_va_hong()[0]
    check("A khong doi context", c == {"mes_token": " a "})
    print("  A token_tu_plan: %d dau vao" % (N[0] - n0))
    for v, exp in (("t1", sha12("t1")), (TOK, sha12(TOK)), (None, "-"), ("", "-"), (123, "-"), ({}, "-"),
                   ("\ud800", "-"), ("a\nb", "-"), ([], "-")):
        try:
            r = kt(v)
        except BaseException as e:  # noqa: BLE001
            r = "NEM " + type(e).__name__
        check("A khoa_token(%r)" % (v,), r == exp, "duoc %r" % r)
    check("A khoa_token 12 hex", len(kt("t1")) == 12 and all(c in "0123456789abcdef" for c in kt("t1")))
    t0 = time.perf_counter()
    with ap.nguoi_hoi({"mes_token": "tok"}):
        for _ in range(100000):
            ap.token_va_hong()[0]
    dt = time.perf_counter() - t0
    check("A 100000 lan < 1 s", dt < 1.0, "%.2f s" % dt)


# BAI 54 v3 — ly do khai o file nay: chay() chay thang execute / _fetch_all / chay() cua adapter ngoai /analyze; auth la = khong token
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


def chay(coro, auth):
    """BAI 54 v4: khai nguoi hoi tu auth cua ca (khong con dich_vu + token trong plan)."""
    lp = asyncio.new_event_loop()
    try:
        with _khai(auth):
            return lp.run_until_complete(coro)
    finally:
        lp.close()


def thu(fn, rec, auth):
    """-> ("tok", gia tri bat duoc) | ("EXC", ten loi) | ("xong", None)"""
    rec.clear()
    try:
        chay(fn(), auth)
        return ("xong", None)
    except Stop:
        return ("tok", rec.get("tok"))
    except BaseException as e:  # noqa: BLE001
        return ("EXC", type(e).__name__)


def danh_gia(ad, lab, kq, mong):
    loai, v = kq
    check("B %s/%s khong van" % (ad, lab), not (loai == "EXC" and v in ("AttributeError", "UnicodeEncodeError",
                                                                        "UnicodeError", "TypeError", "NameError")),
          str(kq))
    if mong is None:
        check("B %s/%s token None" % (ad, lab), loai != "tok" or v is None, str(kq)[:60])
    else:
        check("C %s/%s token == %s" % (ad, lab, mong), kq == ("tok", mong), str(kq)[:60])


def _ai_hoi_v5():
    """BAI 54 v5: dem_serial.giai_may bo tham so token (ai hoi = khai bao) -> gia ghi token nguoi hoi DA KHAI thay cho
    tham so. Cay cu (con tham so) van ghi tham so; chua khai / hong / cay chua co auth_plan -> None."""
    try:
        from app.adapters import auth_plan as _a
        return _a.token_nguoi_hoi()
    except Exception:  # noqa: BLE001 — ca chi can biet token nao giai_may se dung, khong phai loai loi
        return None


def phan_bc():
    from app.adapters import (oee_service, wh_service, supply_service, views_service, dem_serial_service as ds,
                              hoi_sau_service as hs, tra_kho_service as tk, truy_vet_service as tv, dw_reader)
    from app.planner import factory_registry as fr
    rec = {}
    tat_ca = [(lab, a, None) for lab, a in AUTH_LA] + [(lab, a, TOK) for lab, a in AUTH_HL]

    from app.adapters import auth_plan as ap
    # execute: bat token nguoi hoi (cua chung token_nguoi_hoi ma header dung) o routing_key_bat_buoc
    goc_rk = fr.routing_key_bat_buoc
    wh = wh_service.get_wh_service() if hasattr(wh_service, "get_wh_service") else wh_service.WhService()
    try:
        for ad, mod, svc in (("oee", oee_service, oee_service.get_oee_service()), ("wh", wh_service, wh),
                             ("supply", supply_service, supply_service.get_supply_service()),
                             ("views", supply_service, views_service.ViewsService())):
            def rk(*a, _m=mod):
                rec["tok"] = ap.token_nguoi_hoi()
                raise Stop()
            fr.routing_key_bat_buoc = rk
            for lab, auth, mong in tat_ca:
                kq = thu(lambda s=svc, a=auth: s.execute({"filters": {"factoryCode": "TMS"}, "auth": a}), rec, auth)
                danh_gia(ad, lab, kq, mong)
                if lab in HONG:
                    check("B %s/%s token hong -> TokenHong" % (ad, lab), kq == ("EXC", "TokenHong"), str(kq)[:60])
                elif mong is None:
                    # B111 (doi ky vong): khong token KHONG con chay tiep bang token dich vu -> CanDangNhapMes truoc
                    # moi luot MES (truoc day ky vong ("tok", None) = chay voi token dich vu).
                    check("B %s/%s khong token -> CanDangNhapMes (B111)" % (ad, lab),
                          kq == ("EXC", "CanDangNhapMes"), str(kq))
    finally:
        fr.routing_key_bat_buoc = goc_rk

    # khoa cache oee._fetch_all
    svc = oee_service.get_oee_service()
    goc_cache = svc._cache

    class C(dict):
        def get(self, key, *a):
            rec["key"] = key
            raise Stop()
    try:
        # B111 (doi ky vong): none / rong truoc day doc cache khoa "-" (token dich vu) -> nay CanDangNhapMes, KHONG
        # cham cache (cache cua luot co token khong tra cho luot khong token).
        for lab, tokv, mong in (("hl", TOK, sha12(TOK)), ("strip", " " + TOK + " ", sha12(TOK)), ("none", None, 0),
                                ("rong", "", 0), ("bearer_tab", "Bearer\t" + TOK, sha12(TOK)),
                                # BAI 41 SUA (S1 chot): token CO gui ma hong -> TokenHong, KHONG doc cache khoa "-"
                                ("so", 123, None), ("dict", {"a": 1}, None), ("sur", "\ud800", None),
                                ("nl", "a\nb", None), ("bearer_tron", "Bearer ", None)):
            svc._cache = C()
            rec.clear()
            kq = thu(lambda t=tokv: svc._fetch_all("TMS", "/x", {"a": 1}, t), rec, {"mes_token": tokv})
            key = rec.get("key")
            if mong == 0:
                check("B oee_key/%s -> CanDangNhapMes (B111)" % lab, kq == ("EXC", "CanDangNhapMes"), str(kq))
                check("C oee_key/%s khong cham cache (B111)" % lab, key is None, str(key)[:80])
                continue
            if mong is None:
                check("B oee_key/%s -> TokenHong" % lab, kq[0] == "EXC" and kq[1] == "TokenHong", str(kq))
                check("C oee_key/%s khong cham cache" % lab, key is None, str(key)[:80])
                continue
            check("B oee_key/%s khong van" % lab, kq[0] != "EXC", str(kq))
            check("C oee_key/%s khoa == %s" % (lab, mong), bool(key) and key[-1] == mong, str(key)[:80])
        # BAI 54 v4: token CHI tu khai bao (khong tham so) -> cung khoa voi ban cu sha256(tok)[:12]
        svc._cache = C()
        rec.clear()
        thu(lambda: svc._fetch_all("TMS", "/x", {"a": 1}), rec, {"mes_token": TOK})
        check("C oee_key qua khai bao == sha256 cu", (rec.get("key") or ("",))[-1] == sha12(TOK), str(rec.get("key")))
        # tham so token khac khai bao -> TronNguoiHoi, khong cham cache (header dung TRUOC cache)
        svc._cache = C()
        rec.clear()
        kq = thu(lambda: svc._fetch_all("TMS", "/x", {"a": 1}, "tok-B"), rec, {"mes_token": TOK})
        check("B oee_key tham so khac khai bao -> TronNguoiHoi", kq == ("EXC", "TronNguoiHoi"), str(kq))
        check("C oee_key tham so khac khai bao khong cham cache", rec.get("key") is None, str(rec.get("key"))[:80])
    finally:
        svc._cache = goc_cache

    # dich vu doc kho: token kiem quyen vao _token_ok
    class Svc:
        async def _token_ok(self, routing, token, thang):
            rec["tok"] = token
            raise Stop()

        async def _dw_checked(self, *a, **k):
            return None
    sg, en = supply_service.get_supply_service, dw_reader.enabled
    supply_service.get_supply_service = lambda: Svc()
    dw_reader.enabled = lambda: True
    try:
        plans = {
            "hoi_sau": (hs, lambda a: {"filters": {"factoryCode": "TMS", "chiSo": "loi", "lineCode": "LINE1",
                                                   "from": "2026-08-01", "to": "2026-08-02"}, "auth": a, "locale": "vi"}),
            "truy_vet": (tv, lambda a: {"filters": {"factoryCode": "TMS"}, "args": {"chieu": "nguoc", "ten": "label_no",
                                                                                    "ma": "ABC123"}, "auth": a,
                                        "locale": "vi"}),
            "tra_kho": (tk, lambda a: {"filters": {"factoryCode": "TMS", "from": "2026-08-01", "to": "2026-08-02"},
                                       "auth": a, "locale": "vi", "sql": "select 1"}),
        }
        for ad, (m, pf) in plans.items():
            for lab, auth, mong in tat_ca:
                danh_gia(ad, lab, thu(lambda a=auth, m=m, p=pf: m.chay(p(a)), rec, auth), mong)
    finally:
        supply_service.get_supply_service, dw_reader.enabled = sg, en

    # supply._dw_checked
    s = supply_service.get_supply_service()
    dw_reader.enabled = lambda: True
    try:
        async def tok_ok(factory, token, month):
            rec["tok"] = token
            raise Stop()
        s._token_ok = tok_ok
        for lab, auth, mong in tat_ca:
            kq = thu(lambda a=auth: s._dw_checked({"auth": a}, "TMS", "2026-08", lambda *x: None, None), rec, auth)
            if mong is None and kq == ("xong", None):
                kq = ("tok", None)  # khong co token -> khong doc kho, khong goi _token_ok
            danh_gia("supply_dw", lab, kq, mong)
    finally:
        del s._token_ok
        dw_reader.enabled = en

    # dem_serial: giai_may nhan token
    goc_gm = ds.giai_may
    try:
        async def gm(text, fac, token=None):
            rec["tok"] = token if token is not None else _ai_hoi_v5()
            raise Stop()
        ds.giai_may = gm
        for lab, auth, mong in tat_ca:
            kq = thu(lambda a=auth: ds.chay({"filters": {"factoryCode": "TMS"},
                                             "args": {"ngay": "2026-08-01", "gio_tu": "08:00", "gio_den": "10:00"},
                                             "text": "dem serial 8h den 10h ngay 2026-08-01", "auth": a,
                                             "locale": "vi"}), rec, auth)
            danh_gia("dem_serial", lab, kq, mong)
    finally:
        ds.giai_may = goc_gm


def phan_d():
    lo = [l for l in LOGS if TOK in l]
    check("D khong co token trong log (%d dong log)" % len(LOGS), not lo, str(lo[:2]).replace(TOK, "<tok>"))


# BAI 54 v4: moc cu (_KHOA / _ung_vien / isinstance(auth) / strip trong auth_plan / _eff o oee) da bo cung duong doc
# plan -> doi sang diem tuong ung cua MOT nguon (khai bao) giu y dot bien. (a) cu "bo isinstance(auth, dict)" thanh
# tuong duong (khong con doc auth) -> thay bang "token_nguoi_hoi doc lai plan" = dung loi goc vong 3.
DOT_BIEN = [
    # BAI 54 v5: token_nguoi_hoi bo tham so plan -> "doc lai plan" khong con viet duoc o day; loi goc tuong duong
    # (nguon thu hai thang khai bao) nay la tham so token cua cua phu thang khai bao trong authorization.
    ("a nguon thu hai (tham so token) thang khai bao", "app/adapters/auth_plan.py",
     "    tok = token_nguoi_hoi()\n    if not mes_token.rong(token)",
     "    tok = mes_token.clean(token) or token_nguoi_hoi()\n    if not mes_token.rong(token)"),
    # b: bo MOT dong strip la tuong duong (vong Bearer cung strip(_EDGE)) -> bo khoang trang khoi tap ky tu cat mep
    ("b bo strip", "app/adapters/mes_token.py", "for i in range(0x3001) if chr(i).isspace())",
     "for i in range(0x3001) if chr(i).isspace() and False)"),
    # Gop sun/job e4f9f174 (HOA-e470fff): luat mep HEP (chi ASCII) thay luat RONG -> 3 ca U+3000/U+2028/ZWSP do
    ("b2 luat mep HEP (chi ASCII) thay luat RONG", "app/adapters/mes_token.py",
     '_EDGE = "".join(chr(i) for i in range(0x3001) if chr(i).isspace()) + "\\u200b\\u200c\\u200d\\u2060\\ufeff"',
     '_EDGE = " \\t\\r\\n"'),
    ("c dao mes_token/token", "app/adapters/mes_token.py",
     'USER_TOKEN_KEYS = ("mesToken", "mes_token", "externalApiToken"',
     'USER_TOKEN_KEYS = ("mesToken", "externalApiToken", "mes_token"'),
    ("d khoa cache tu tham so token (khong tu khai bao nhu header)", "app/adapters/oee_service.py",
     "        _tok = auth_plan.khoa_token(auth_plan.token_nguoi_hoi())",
     "        _tok = auth_plan.khoa_token(token)"),
    # Gop sun/job e4f9f174 (HOA-e470fff d): diem lam sach cua khoa cache o auth_plan.khoa_token
    ("d2 khoa cache tu token tho (khong chuan hoa nhu header)", "app/adapters/auth_plan.py",
     "        s = mes_token.clean(token)  # B62y: cung luat lam sach voi token_nguoi_hoi\n",
     "        s = token if isinstance(token, str) else None\n"),
    ("f tra cache truoc khi dung header", "app/adapters/oee_service.py",
     "        headers = self._headers(path, token)\n", ""),
    # BAI 54 v7: TokenHong ghi tren khai bao (_ghi) -> neo theo dong moi; dot bien van la bo han nhanh tu choi
    ("e bo tu choi token hong", "app/adapters/auth_plan.py",
     "    if k.hong:\n        raise _ghi(k, mes_token.TokenHong())\n", ""),
]


def phan_e():
    for ten, f, a, b in DOT_BIEN:
        tmp = tempfile.mkdtemp(prefix="b62x_db_")
        try:
            shutil.copytree(os.path.join(BACKEND, "app"), os.path.join(tmp, "app"),
                            ignore=shutil.ignore_patterns("__pycache__"))
            p = os.path.join(tmp, f)
            s = open(p, encoding="utf-8").read()
            if s.count(a) != 1:
                check("E %s: moc" % ten, False, "moc xuat hien %d lan" % s.count(a))
                continue
            open(p, "w", encoding="utf-8").write(s.replace(a, b))
            env = dict(os.environ, B62X_ROOT=tmp, B62X_KHONG_DOT_BIEN="1")
            r = subprocess.run([sys.executable, os.path.abspath(__file__)], capture_output=True, text=True,
                               timeout=300, cwd=tmp, env=env)
            cuoi = (r.stdout.strip().splitlines() or [""])[-1]
            check("E %s -> HONG" % ten, r.returncode == 1 and "HONG" in r.stdout, "rc=%s %s" % (r.returncode, cuoi[:80]))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


def main():
    # BAI 54 v4: moi ca tu KHAI nguoi hoi (_khai) nhu cua vao that; khong boc dich_vu ngoai (token long dich vu = tron)
    phan_a()
    phan_bc()
    phan_d()
    if not os.environ.get("B62X_KHONG_DOT_BIEN"):
        phan_e()
    for x in FAILS[:200]:
        print("  SAI:", x.replace(TOK, "<tok>")[:240])
    print("%s — %d loi / %d ca" % ("DAT" if not FAILS else "HONG", len(FAILS), N[0]))
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
