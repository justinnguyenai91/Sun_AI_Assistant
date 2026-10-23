# -*- coding: utf-8 -*-
"""B82 — gop NEN nho: (1) B77: oee_service.lich_hom_nay(bao_loi=True) — MesAuthError 601 do FeatureCode / cau hinh Sun
(errors.la_loi_cau_hinh) -> {"_loi": "mes"} (truoc: "token" -> ghi chu "phien dang nhap MES het han" sai ly do); token
that (401/601 khac, TokenHong) van "token", 403 van "quyen", bao_loi=False van None. (2) B65-7c: locale RONG ("",
khoang trang) -> thuc_the.ten_loai va ten_goi_map.nhan_loai cung ra tieng Viet (mac dinh app); locale co gia tri khong doi.
0 Groq, 0 MES that, 0 DB. Chay: python tests/test_b82.py (tu Backend).
"""
import asyncio
import logging
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
ENV = {"BACKEND": "groq", "API_KEYS": "khoa-thu-b82", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
       "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "false", "DW_READ_ENABLED": "false",
       "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
       "DATABASE_ENABLED": "false", "DATABASE_URL": "postgresql://b82:x@127.0.0.1:1/khong_co"}
for _k, _v in ENV.items():
    os.environ.setdefault(_k, _v)
logging.disable(logging.CRITICAL)

import app.adapters.oee_service as OS  # noqa: E402
from app.adapters.errors import MesAuthError  # noqa: E402
from app.adapters.mes_token import TokenHong  # noqa: E402
from app.ai import moc_noi_tai as MOC  # noqa: E402
from app.planner import ten_goi_map as TGM  # noqa: E402
from app.planner import thuc_the as TT  # noqa: E402

fails = total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "->", repr(got)[:200])


def lich(loi, bao_loi):
    sv = OS.OeeService()

    async def _f(factory, path, params, token=None):
        raise loi
    sv._fetch_all = _f
    try:
        return asyncio.run(sv.lich_hom_nay("FAC01", "2026-09-10", token="TOK-GIA-b82", bao_loi=bao_loi))
    except TokenHong:
        # BAI 54 v5 (S2 muc 1): TokenHong chi sinh tu khai bao hong -> loi khai bao noi len, khong doi thanh _loi token
        return "noi"


E = lambda st, d="x": MesAuthError("/work-calendar/search", d, status=st)  # noqa: E731
# 1. ly do lich loi
for ten, loi, ky in (("601 missing feature_code", E(601, "unauthorized_missing_feature_code"), "mes"),
                     ("601 FEATURECODE hoa", E(601, "UNAUTHORIZED_MISSING_FEATURECODE"), "mes"),
                     ("401 featureCode", E(401, "featureCode sai"), "mes"),
                     ("601 token het han", E(601, "unauthorized_invalid_token"), "token"),
                     ("401 token", E(401, "unauthorized"), "token"),
                     ("TokenHong", TokenHong(), "noi"),
                     ("403", E(403, "forbidden"), "quyen"),
                     ("ValueError", ValueError("x"), "mes")):
    if ky == "noi":  # BAI 54 v5: TokenHong noi len ca hai che do bao_loi
        check("1 %s noi len (bao_loi True/False)" % ten, lich(loi, True) == "noi" and lich(loi, False) == "noi",
              (lich(loi, True), lich(loi, False)))
        continue
    check("1 bao_loi %s -> %r" % (ten, ky), lich(loi, True) == {"_loi": ky}, lich(loi, True))
    check("1 bao_loi=False %s -> None" % ten, lich(loi, False) is None, lich(loi, False))
# ghi chu theo ly do: cau hinh -> "MES lỗi", khong "hết hạn"
out = MOC.nhip([{"lineCode": "L1", "totalPlanQty": 10, "totalActualQty": 5}], {"_loi": "mes"}, "TMS",
               ky=("2026-10-20", "2026-10-20"))
g = " | ".join(out.get("ghi_chu") or [])
check("1 ghi chu cau hinh -> 'MES lỗi', khong 'hết hạn' (%s)" % g, "MES lỗi" in g and "hết hạn" not in g, g)

# 2. locale rong -> vi o ca hai ham; locale co gia tri khong doi
for loai in ("line", "model", "vật tư", "máy", "công đoạn"):
    vi = TT.ten_loai(loai, "vi")
    for rong in ("", "  ", None):
        a = TT.ten_loai(loai, rong) if rong is not None else TT.ten_loai(loai, "")
        b = TGM.nhan_loai(loai, rong)
        check("2 %r locale %r: ten_loai == vi (%s / %s)" % (loai, rong, a, vi), a == vi, a)
        check("2 %r locale %r: nhan_loai == ten_loai (%s / %s)" % (loai, rong, b, a), b == a, (a, b))
    check("2 %r 'en' khong doi" % loai, TT.ten_loai(loai, "en") == TT.ten_loai(loai, False), TT.ten_loai(loai, "en"))
    check("2 %r 'ko-KR' == 'ko'" % loai, TT.ten_loai(loai, "ko-KR") == TT.ten_loai(loai, "ko"), TT.ten_loai(loai, "ko-KR"))
    check("2 %r 'fr' -> en (khong doi)" % loai, TT.ten_loai(loai, "fr") == TT.ten_loai(loai, "en"), TT.ten_loai(loai, "fr"))
    check("2 %r bool True/False khong doi" % loai,
          TT.ten_loai(loai, True) == vi and TT.ten_loai(loai, False) == TT.ten_loai(loai, "en"))

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
