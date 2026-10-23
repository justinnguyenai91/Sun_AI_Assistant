# -*- coding: utf-8 -*-
"""B77 tester — ca cố tình làm hỏng quanh lich_hom_nay(bao_loi) / _nhip_cho_bang / moc_noi_tai ghi chú lịch lỗi.
0 Groq, 0 MES thật. Chạy: python tests/test_b77_tester.py (từ Backend)."""
import asyncio
import datetime as dt
import logging
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
for _k, _v in {"BACKEND": "groq", "API_KEYS": "khoa-thu-b77t", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
               "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "false", "DW_READ_ENABLED": "false",
               "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
               "DATABASE_ENABLED": "false", "DATABASE_URL": "postgresql://b77:x@127.0.0.1:1/khong_co"}.items():
    os.environ.setdefault(_k, _v)
logging.disable(logging.CRITICAL)

import app.adapters.oee_service as OS  # noqa: E402
import app.app as A  # noqa: E402
from app.adapters.errors import MesAuthError  # noqa: E402
from app.adapters.mes_token import TokenHong  # noqa: E402
from app.ai import moc_noi_tai as MOC  # noqa: E402
from app.dw import gio_vn  # noqa: E402

fails = total = 0
_ORIG = gio_vn.bay_gio


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "->", repr(got)[:200])


def lich(loi, bao_loi, ngay="2026-09-10", fac="FAC01"):
    sv = OS.OeeService()

    async def _f(factory, path, params, token=None):
        raise loi
    sv._fetch_all = _f
    return asyncio.run(sv.lich_hom_nay(fac, ngay, token="TOK-GIA", bao_loi=bao_loi))


E = lambda st, d="x": MesAuthError("/work-calendar/search", d, status=st)  # noqa: E731
# 1. nhãn: biên status, chuỗi, khoảng trắng, bool, float, lỗi cấu hình 601, ngày rác / nhà máy rỗng
for ten, loi, ky in (("' 601 '", E(" 601 "), "token"), ("402", E(402), "quyen"), ("404 chuoi", E("404"), "quyen"),
                     ("True", E(True), "quyen"), ("0", E(0), "quyen"), ("500 chuoi", E("500"), "quyen"),
                     # B82 (S1 21/10): 601 do FeatureCode/cau hinh Sun (la_loi_cau_hinh) KHONG phai token het han ->
                     # "mes" (ghi chu "MES loi"); truoc B82 la "token" -> ghi chu "phien dang nhap het han" sai ly do
                     ("601+featureCode", E(601, "missing feature_code"), "mes"),
                     # BAI 54 v5 (doi ky vong, S2 duyet muc 1): TokenHong chi tu KHAI BAO, thuoc LOI_KHAI_BAO -> noi len
                     ("TokenHong subclass-kieu", TokenHong("het han"), "noi"),
                     ("TimeoutError", TimeoutError("t"), "mes"), ("OSError", OSError("x"), "mes"),
                     ("KeyError", KeyError("k"), "mes")):
    if ky == "noi":
        for bl in (True, False):
            try:
                r = lich(loi, bl)
            except TokenHong as e:
                r = e
            check("1 %s bao_loi=%s -> noi len" % (ten, bl), isinstance(r, TokenHong), r)
        continue
    check("1 %s" % ten, lich(loi, True) == {"_loi": ky}, lich(loi, True))
    check("1 %s bao_loi=False -> None" % ten, lich(loi, False) is None)
check("1 ngay rac + bao_loi -> None (khong goi MES)", lich(E(401), True, ngay="rac") is None)
check("1 ngay None -> None", lich(E(401), True, ngay=None) is None)
check("1 factory rong -> None", lich(E(401), True, fac="") is None)
# lich thanh cong khong bi gan _loi
sv = OS.OeeService()


async def _ok(factory, path, params, token=None):
    return []
sv._fetch_all = _ok
r = asyncio.run(sv.lich_hom_nay("FAC01", "2026-09-10", token="T", bao_loi=True))
check("1 MES tra rong -> khong co khoa _loi", not (isinstance(r, dict) and r.get("_loi")), r)

# 2. _nhip_cho_bang: _LICH_LUOT khong chua dict _loi, DJVN, bang rong
moc = dt.datetime(2026, 9, 10, 10, 0, tzinfo=gio_vn.VN)
gio_vn.bay_gio = lambda now=None: _ORIG(now if now is not None else moc)
try:
    rows = [{"lineCode": "SA01", "totalPlanQty": 2000, "totalActualQty": 500}]
    for fac, ent, ky in (("FAC01", "production", "token"), ("DJVN1", "production", "token")):
        for ten, loi in (("401", E(401)), ("TokenHong", TokenHong()), ("403", E(403))):
            sv = OS.OeeService()

            async def _f(factory, path, params, token=None, loi=loi):
                raise loi
            sv._fetch_all = _f
            goc = OS.get_oee_service
            OS.get_oee_service = lambda sv=sv: sv
            try:
                A._LICH_LUOT.set(None)
                nguon = {"factory": fac, "from": "2026-09-10", "to": "2026-09-10", "entity": ent}
                async def _chay():
                    return (await A._nhip_cho_bang(rows, nguon)), A._LICH_LUOT.get()
                try:
                    r, l = asyncio.run(_chay())
                except TokenHong as e:
                    r, l = e, None
            finally:
                OS.get_oee_service = goc
            if ten == "TokenHong":
                # BAI 54 v5 (doi ky vong, S2 duyet muc 1): TokenHong (chi tu khai bao) noi len, khong thanh _loi token
                check("2 %s %s -> TokenHong noi len" % (fac, ten), isinstance(r, TokenHong) or (fac == "DJVN1" and r is None), r)
                continue
            mong = {"_loi": "quyen" if ten == "403" else "token"}
            if fac == "DJVN1" and r is None:
                check("2 %s %s: nha may ngoai du bao -> None, khong goi lich" % (fac, ten), l is None, l)
                continue
            check("2 %s %s -> %s" % (fac, ten, mong), r == mong, r)
            check("2 %s %s: _LICH_LUOT.doan la None (khong dict _loi)" % (fac, ten),
                  isinstance(l, dict) and l.get("doan") is None, l)
    # bang rong / ky nhieu ngay: khong nem
    for rr, ng in (([], {"factory": "FAC01", "from": "2026-09-10", "to": "2026-09-10", "entity": "production"}),
                   (rows, {"factory": "FAC01", "from": "2026-09-01", "to": "2026-09-10", "entity": "production"}),
                   (rows, {})):
        try:
            r = asyncio.run(A._nhip_cho_bang(rr, ng))
            check("2 bien (rong/nhieu ngay/khong nguon) khong _loi token", not (isinstance(r, dict) and r.get("_loi") == "token"), r)
        except Exception as e:  # noqa: BLE001
            check("2 bien khong nem %s" % type(e).__name__, False)
finally:
    gio_vn.bay_gio = _ORIG

# 3. moc_noi_tai: _loi la gia tri la / rong / None; khong so trong ghi chu; en khong con tieng Viet
ds = [{"lineCode": "L1", "totalPlanQty": 1000, "totalActualQty": 400}]
for ld in ("token", "quyen", "mes", "khac", "", None, 5, "TOKEN"):
    out = MOC.nhip(ds, {"_loi": ld}, "TMS", ky=("2026-10-20", "2026-10-20"))
    check("3 _loi=%r khong nem, co ghi_chu list" % (ld,), isinstance(out.get("ghi_chu"), list), out)
    for vi in (True, False):
        vb = MOC._van_ban_moc({"nhip": out}, vi)
        check("3 _loi=%r vi=%s: van ban str" % (ld, vi), isinstance(vb, str), vb)
out = MOC.nhip(ds, {"_loi": "token"}, "TMS", ky=("2026-10-20", "2026-10-20"))
g = " ".join(out["ghi_chu"])
check("3 token: ghi chu khong chua chu so", not any(c.isdigit() for c in g), g)
check("3 token: out.co False", out.get("co") is False, out)
en = MOC._van_ban_moc({"nhip": out}, False)
check("3 token en: khong con 'phiên'/'hết hạn'/'lịch ca'", not any(w in en for w in ("phiên", "hết hạn", "lịch ca")), en)
# ghi chu la khong nam trong bang dich -> giu nguyen
vb = MOC._van_ban_moc({"nhip": {"ghi_chu": ["ghi chu la"]}}, False)
check("3 ghi chu ngoai bang dich giu nguyen", "ghi chu la" in vb, vb)
vb = MOC._van_ban_moc({"nhip": {"ghi_chu": [None, 5, {"a": 1}]}}, False)
check("3 ghi chu khong phai str bi bo", isinstance(vb, str), vb)

# 4. du bao cuoi ca coi nhu khong lich khi _loi (khong lot dict _loi vao phut_lam)
src = open(os.path.join(os.path.dirname(__file__), "..", "app", "app.py"), encoding="utf-8").read()
check("4 _nhip_cho_bang dat doan None khi _loi", '"doan": None})' in src and 'doan.get("_loi") in ("quyen", "token")' in src)

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
