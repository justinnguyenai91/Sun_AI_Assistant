# -*- coding: utf-8 -*-
"""B82 tester — ca hong theo LOP: ma/kieu MesAuthError (status chuoi/None/bool, detail None/hoa/le), thu tu
la_loi_cau_hinh truoc la_loi_token, loi khong phai MesAuthError, locale rong/None/bool/so/EN/ko-KR/tab.
0 Groq, 0 MES, 0 DB. Chay: python tests/test_b82_tester.py (tu Backend)."""
import asyncio
import logging
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
for _k, _v in {"BACKEND": "groq", "API_KEYS": "khoa-thu-b82t", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
               "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "false", "DW_READ_ENABLED": "false",
               "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
               "DATABASE_ENABLED": "false", "DATABASE_URL": "postgresql://b82:x@127.0.0.1:1/khong_co"}.items():
    os.environ.setdefault(_k, _v)
logging.disable(logging.CRITICAL)

import app.adapters.oee_service as OS  # noqa: E402
from app.adapters.errors import MesAuthError  # noqa: E402
from app.adapters.mes_token import TokenHong  # noqa: E402
from app.planner import ten_goi_map as TGM  # noqa: E402
from app.planner import thuc_the as TT  # noqa: E402

fails = total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "->", repr(got)[:200])


def lich(loi, bao_loi=True, factory="FAC01"):
    sv = OS.OeeService()

    async def _f(f, path, params, token=None):
        raise loi
    sv._fetch_all = _f
    try:
        return asyncio.run(sv.lich_hom_nay(factory, "2026-12-31", token="TOK-GIA", bao_loi=bao_loi))
    except TokenHong:
        # BAI 54 v5 (S2 muc 1): TokenHong chi sinh tu khai bao hong -> loi khai bao noi len, khong doi thanh _loi token
        return "noi"


def E(st, d="x"):
    return MesAuthError("/work-calendar/search", d, status=st)


CA = [
    ("601 chuoi + featureCode", E("601", "missing featureCode"), "mes"),
    ("601 chuoi khoang trang + feature_code", E(" 601 ", "MISSING_FEATURE_CODE"), "mes"),
    ("status None + featurecode", E(None, "featurecode invalid"), "mes"),
    ("403 + featurecode (cau hinh uu tien)", E(403, "featurecode"), "mes"),
    ("TokenHong detail featurecode", None, None),  # dat sau (can detail)
    ("401 detail rong", E(401, ""), "token"),
    ("601 detail None", E(601, None), "token"),
    ("401 chuoi", E("401", "expired"), "token"),
    ("601 float-chuoi la '601.0'", E("601.0", "expired"), "quyen"),
    ("status bool True", E(True, "expired"), "quyen"),
    ("status None khong featurecode", E(None, "denied"), "quyen"),
    ("403", E(403, "forbidden"), "quyen"),
    ("404", E(404, "nf"), "quyen"),
    ("500", E(500, "boom"), "quyen"),
    ("detail chua 'feature' roi 'code' tach roi", E(601, "feature code"), "token"),
    ("detail chua 'features'", E(601, "features list"), "token"),
    ("TokenHong", TokenHong(), "noi"),
    ("RuntimeError", RuntimeError("featurecode"), "mes"),
    ("KeyError", KeyError("x"), "mes"),
    ("TimeoutError", asyncio.TimeoutError(), "mes"),
]
for ten, loi, ky in CA:
    if loi is None:
        continue
    if ky == "noi":  # BAI 54 v5: TokenHong noi len ca hai che do bao_loi
        for fac in ("FAC01", "DJVN1"):
            check("1 %s [%s] noi len" % (ten, fac), lich(loi, True, fac) == "noi" and lich(loi, False, fac) == "noi",
                  (lich(loi, True, fac), lich(loi, False, fac)))
        continue
    for fac in ("FAC01", "DJVN1"):
        r = lich(loi, True, fac)
        check("1 %s [%s] -> %r" % (ten, fac, ky), r == {"_loi": ky}, r)
    check("1 bao_loi=False %s -> None" % ten, lich(loi, False) is None, lich(loi, False))
# TokenHong mang detail featurecode: TokenHong khong phai MesAuthError? neu la thi cau hinh thang; neu khong -> token/mes nhat quan
th = TokenHong()
r = lich(th, True)
check("1 TokenHong noi len (BAI 54 v5), khong doi thanh nhan", r == "noi", r)
# bao_loi mac dinh khong truyen: khong duoc tra dict
sv = OS.OeeService()


async def _boom(*a, **k):
    raise E(601, "featurecode")
sv._fetch_all = _boom
r = asyncio.run(sv.lich_hom_nay("FAC01", "2027-01-01", token="T"))
check("1 bao_loi mac dinh -> None", r is None, r)

# 2. locale
for loai in ("vật tư", "máy", "công đoạn", "line", "model"):
    vi = TT.ten_loai(loai, "vi")
    en = TT.ten_loai(loai, "en")
    ko = TT.ten_loai(loai, "ko")
    for rong in ("", " ", "  ", "\t", "\n", "\t \n"):
        check("2 %r ten_loai(%r) == vi" % (loai, rong), TT.ten_loai(loai, rong) == vi, TT.ten_loai(loai, rong))
        check("2 %r nhan_loai(%r) == vi" % (loai, rong), TGM.nhan_loai(loai, rong) == vi, TGM.nhan_loai(loai, rong))
    check("2 %r nhan_loai(None) == vi (mac dinh)" % loai, TGM.nhan_loai(loai, None) == vi, TGM.nhan_loai(loai, None))
    for lg, mong in (("EN", en), (" en-US ", en), ("VI-vn", vi), (" ko-KR ", ko), ("KO", ko), ("xx", en), ("fr", en),
                     ("e", en), ("v", en), ("k", en)):
        check("2 %r ten_loai(%r)" % (loai, lg), TT.ten_loai(loai, lg) == mong, TT.ten_loai(loai, lg))
    check("2 %r bool True=vi False=en" % loai, TT.ten_loai(loai, True) == vi and TT.ten_loai(loai, False) == en)
    # BAI56 C24L: gia tri khong phai chuoi (so) -> vi; chi bool False -> en (truoc do 0 -> en theo truthy)
    check("2 %r so 1 -> vi, 0 -> vi (C24L)" % loai, TT.ten_loai(loai, 1) == vi and TT.ten_loai(loai, 0) == vi)
for bad in (None, 5, "", "khong-co-loai"):
    try:
        TT.ten_loai(bad, "  ")
        TGM.nhan_loai(bad, "  ")
        check("2 loai la %r khong no" % (bad,), True)
    except Exception as e:  # noqa: BLE001
        check("2 loai la %r khong no" % (bad,), False, e)
# loai la khong doi voi locale rong: tra lai chinh no
check("2 loai la tra nguyen", TT.ten_loai("khong-co-loai", "  ") == TT.ten_loai("khong-co-loai", "vi"))

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
