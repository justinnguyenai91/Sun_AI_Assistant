# -*- coding: utf-8 -*-
"""B62e — la_loi_token nhan status dang chuoi ("401"/" 601 ") nhu so; 403 / None / bool / chuoi la -> KHONG (giu
"quyen"). app.py _cfg_err dung chung errors.la_loi_cau_hinh, khong con chu thich neo cho test doc ma nguon.
0 Groq, 0 MES, 0 file. Chay: python tests/test_b62e.py (tu Backend).
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))

from app.adapters.errors import MesAuthError, la_loi_cau_hinh, la_loi_token  # noqa: E402
from app.adapters.mes_token import TokenHong  # noqa: E402

fails = total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


for s in (401, 601, "401", "601", " 401 ", "601\n"):
    check("la_loi_token status %r -> token" % (s,), la_loi_token(MesAuthError("/x", "d", status=s)))
for s in (403, "403", None, "", "abc", "4o1", True, False, [401], {"s": 401}, 401.5, b"401", 500, "500"):
    check("la_loi_token status %r -> KHONG (quyen)" % (s,), not la_loi_token(MesAuthError("/x", "d", status=s)))
check("la_loi_token TokenHong -> token", la_loi_token(TokenHong("hong")))
check("la_loi_token Exception thuong -> KHONG", not la_loi_token(ValueError("x")))

for d, ky in (("unauthorized_missing_feature_code", True), ("UNAUTHORIZED_MISSING_FEATURE_CODE", True),
              ("unauthorized_invalid_token", False), ("", False), ("601", False)):
    check("la_loi_cau_hinh %r -> %s" % (d, ky), la_loi_cau_hinh(MesAuthError("/x", d, status=601)) is ky)

src = open(os.path.join(HERE, "..", "app", "app.py"), encoding="utf-8").read()
check("app.py _cfg_err dung chung errors.la_loi_cau_hinh", "_cfg_err = la_loi_cau_hinh(e)" in src)
check("app.py khong con chu thich neo cho test doc ma nguon",
      "doc ma nguon tu moc chuoi nay" not in src)

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
