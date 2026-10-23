# -*- coding: utf-8 -*-
"""B77 — lich ca (oee_service.lich_hom_nay, bao_loi=True) gop token HET HAN / HONG (401/601 token nguoi hoi, TokenHong)
vao {"_loi": "quyen"} -> moc nhip ghi "thieu quyen" sai ly do. Nay: errors.la_loi_token (B62e) -> {"_loi": "token"};
403 -> "quyen"; loi khac -> "mes"; bao_loi=False giu None nhu cu. app._nhip_cho_bang cho "token" di qua; moc_noi_tai ghi
"phiên đăng nhập MES hết hạn — chưa lấy được lịch ca" (vi) / "MES login session expired ..." (en).
0 Groq, 0 MES that, 0 DB. Chay: python tests/test_b77.py (tu Backend).
"""
import asyncio
import datetime as dt
import logging
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
ENV = {"BACKEND": "groq", "API_KEYS": "khoa-thu-b77", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
       "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "false", "DW_READ_ENABLED": "false",
       "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
       "DATABASE_ENABLED": "false", "DATABASE_URL": "postgresql://b77:x@127.0.0.1:1/khong_co"}
for _k, _v in ENV.items():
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
NGAY = "2026-09-10"


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "->", repr(got)[:200])


LOI = (("401", MesAuthError("/work-calendar/search", "unauthorized_invalid_token", status=401), "token"),
       ("601", MesAuthError("/work-calendar/search", "token expired", status=601), "token"),
       ("'401' chuoi", MesAuthError("/work-calendar/search", "u", status="401"), "token"),
       # BAI 54 v5 (doi ky vong, S2 duyet muc 1): TokenHong chi sinh tu KHAI BAO (MES that khong nem) va thuoc
       # LOI_KHAI_BAO -> noi len o moi cua, khong doi thanh {"_loi": "token"}.
       ("TokenHong", TokenHong(), "noi"),
       ("403", MesAuthError("/work-calendar/search", "forbidden", status=403), "quyen"),
       ("status None", MesAuthError("/work-calendar/search", "khong ro"), "quyen"),
       ("ConnectError", ConnectionError("mat mang"), "mes"),
       ("ValueError", ValueError("rac"), "mes"))


def lich_that(loi, bao_loi):
    sv = OS.OeeService()

    async def _f(factory, path, params, token=None):
        raise loi
    sv._fetch_all = _f
    return asyncio.run(sv.lich_hom_nay("FAC01", NGAY, token="TOK-GIA-b77", bao_loi=bao_loi))


# 1. lich_hom_nay: bao_loi=True phan dung ly do; bao_loi=False giu None
def _hoac_loi(f, *a):
    try:
        return f(*a)
    except Exception as e:  # noqa: BLE001
        return e


for ten, loi, ky in LOI:
    if ky == "noi":
        for bl in (True, False):
            r = _hoac_loi(lich_that, loi, bl)
            check("1 bao_loi=%s %s -> noi len (LOI_KHAI_BAO) (%r)" % (bl, ten, r), isinstance(r, TokenHong), r)
        continue
    r = lich_that(loi, True)
    check("1 bao_loi %s -> {'_loi': %r} (%s)" % (ten, ky, r), r == {"_loi": ky}, r)
    r = lich_that(loi, False)
    check("1 bao_loi=False %s -> None (hanh vi cu) (%s)" % (ten, r), r is None, r)

# 2. app._nhip_cho_bang: TMS ky mo 1 ngay, lich loi token -> dau token di tiep vao nhip (khong ep ve quyen/mes)
moc = dt.datetime(2026, 9, 10, 10, 0, tzinfo=gio_vn.VN)
gio_vn.bay_gio = lambda now=None: _ORIG(now if now is not None else moc)
try:
    rows = [{"lineCode": "SA01", "totalPlanQty": 2000, "totalActualQty": 500},
            {"lineCode": "RA01", "totalPlanQty": 1000, "totalActualQty": 700}]
    nguon = {"factory": "FAC01", "from": NGAY, "to": NGAY, "entity": "production"}
    for ten, loi, ky in LOI:
        sv = OS.OeeService()

        async def _f(factory, path, params, token=None, loi=loi):
            raise loi
        sv._fetch_all = _f
        goc = OS.get_oee_service
        OS.get_oee_service = lambda sv=sv: sv
        try:
            r = _hoac_loi(asyncio.run, A._nhip_cho_bang(rows, nguon))
        finally:
            OS.get_oee_service = goc
        if ky == "noi":
            check("2 _nhip_cho_bang %s -> noi len (LOI_KHAI_BAO) (%r)" % (ten, r), isinstance(r, TokenHong), r)
            continue
        check("2 _nhip_cho_bang %s -> {'_loi': %r} (%s)" % (ten, ky, r), r == {"_loi": ky}, r)
finally:
    gio_vn.bay_gio = _ORIG

# 3. moc_noi_tai: ghi chu dung ly do, vi va en
ds = [{"lineCode": "L1", "totalPlanQty": 1000, "totalActualQty": 400},
      {"lineCode": "L2", "totalPlanQty": 800, "totalActualQty": 500}]
for ld, vi_chu, en_chu, cam in (("token", "phiên đăng nhập MES hết hạn", "login session expired", "thiếu quyền"),
                                 ("quyen", "thiếu quyền", "no permission", "hết hạn"),
                                 ("mes", "MES lỗi", "MES error", "hết hạn")):
    out = MOC.nhip(ds, {"_loi": ld}, "TMS", ky=("2026-10-20", "2026-10-20"))
    g = " | ".join(out.get("ghi_chu") or [])
    check("3 %s: ghi chu vi '%s' (%s)" % (ld, vi_chu, g), vi_chu in g and cam not in g, g)
    vb_vi = MOC._van_ban_moc({"nhip": out}, True)
    vb_en = MOC._van_ban_moc({"nhip": out}, False)
    check("3 %s: van ban vi co '%s'" % (ld, vi_chu), vi_chu in vb_vi, vb_vi)
    check("3 %s: van ban en co '%s', khong con tieng Viet cua ghi chu" % (ld, en_chu),
          en_chu in vb_en and vi_chu not in vb_en, vb_en)

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
