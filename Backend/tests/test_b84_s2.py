"""B84 s2 — cau ghep ket qua + lenh chi luu so SAU lenh (khong bao gio so ket qua); "anh Bảo chốt" = ten rieng.
Chay: python tests/test_b84_s2.py (tu Backend). 0 Groq / MES / DB."""
import io
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
for _k, _v in {"BACKEND": "groq", "API_KEYS": "khoa-thu-b84s2", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
               "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "false", "DW_READ_ENABLED": "false",
               "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
               "DATABASE_ENABLED": "false", "DATABASE_URL": "postgresql://b84s2:x@127.0.0.1:1/khong_co"}.items():
    os.environ.setdefault(_k, _v)

import app.app as A  # noqa: E402
from app.ai import nguong_gia_dinh as NG  # noqa: E402

fails = 0
n_ca = 0


def check(ten, cond, got=None):
    global fails, n_ca
    n_ca += 1
    if not cond:
        fails += 1
        print("SAI ", ten, "->", repr(got)[:200])


def gia_tri(c):
    r = NG.phan_tich(c)
    if r and r.get("loai") == "dat":
        return [m["gia_tri"] for m in r["muc"]]
    return None


# 1. cau ghep: luu dung 95, khong bao gio 90
for c in ["line 2 reached OEE target 90%, set it to 95%", "we met the 90% OEE target, now set it to 95%",
          "line 2 met OEE target 90%, now set 95%", "OEE 90% 달성했으니 목표 95%로 설정해줘",
          "Line 2 ĐẠT target OEE 90% rồi, GIỜ ĐẶT 95%"]:
    check("ghep luu 95: %r" % c, gia_tri(c) == [95.0], NG.phan_tich(c))
# 2. chi ket qua (hit / beat / surpassed): khong luu
for c in ["we hit the OEE target 90%", "line 2 hit the OEE target 90%", "we beat the OEE target 90%",
          "line 2 surpassed the OEE target 90%", "đã đạt 90% rồi, chốt target 95%"]:
    check("ket qua khong luu: %r" % c, gia_tri(c) is None, NG.phan_tich(c))
# 3. lenh that co ten chi so rieng, ket qua o menh khac: luu so lenh
check("lenh truoc, ket qua sau", gia_tri("set OEE target to 95%, we met 90%") == [95.0])
check("lenh that giu nguyen", gia_tri("set OEE target to 90%") == [90.0])
# 4. ten rieng Bao (viet hoa sau danh xung) + chot / quyet / ra lenh = nguoi khac dat; "anh bảo đặt" van la lenh
for c in ["anh Bảo chốt target OEE 90%", "chị Bảo chốt target OEE 90%", "anh Bảo đã chốt target OEE 90%",
          "ông Bảo quyết target OEE 90%", "anh Bảo ra lệnh target OEE 90%"]:
    check("ten rieng ke lai: %r" % c, A._la_loi_ke_lai(c, NG._chuan), None)
for c in ["anh bảo đặt target OEE 90%", "ANH BẢO ĐẶT TARGET OEE 90%", "Anh bảo đặt target OEE 90%", "anh Bảo, đặt target OEE 90%"]:
    check("anh bao dat van lenh: %r" % c, not A._la_loi_ke_lai(c, NG._chuan), None)

print("DAT — 0 loi / %d ca" % n_ca if not fails else "HONG — %d loi / %d ca" % (fails, n_ca))
sys.exit(1 if fails else 0)
