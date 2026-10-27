"""B84 v2 tester (VIEC 37) — ca pha theo LOP: cau ghep ket qua + lenh (vi co/khong dau, HOA, en, ko, dao thu tu),
ten rieng trung dong tu ke. PHAI SUA chi khi LUU SO SAI im lang (so ket qua / so cua nguoi khac). 0 Groq / MES / DB.
Chay: python tests/test_b84v2_tester.py (tu Backend)."""
import io
import os
import sys
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
ENV = {"BACKEND": "groq", "API_KEYS": "khoa-thu-b84v2", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
       "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "false", "DW_READ_ENABLED": "false",
       "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
       "DATABASE_ENABLED": "false", "DATABASE_URL": "postgresql://b84v2:x@127.0.0.1:1/khong_co"}
for _k, _v in ENV.items():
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


def luu_so(c):
    """Tap so se bi LUU (rong neu khong luu)."""
    r = NG.phan_tich(c)
    if not r or r.get("loai") != "dat" or A._la_loi_ke_lai(c, NG._chuan):
        return set()
    return {m.get("gia_tri") for m in r.get("muc", [])}


# 1. cau ghep ket qua + lenh: KHONG BAO GIO luu 90 (so ket qua); neu luu thi phai la 95
GHEP = ["line 2 đã đạt OEE 90%, đặt target OEE 95%", "line 2 da dat OEE 90%, dat target OEE 95%",
        "LINE 2 ĐÃ ĐẠT OEE 90%, ĐẶT TARGET OEE 95%", "line 2 reached OEE 90%, set OEE target to 95%",
        "line 2 hit OEE 90% so set OEE target 95%", "line 2 OEE 90% 달성, OEE 목표 95%로 설정해",
        "đặt target OEE 95%, line 2 đã đạt 90%", "set OEE target 95%, line 2 reached 90%",
        "OEE target 95% 설정해, line 2는 90% 달성", "line 2 đạt 90%; đặt target OEE 95%",
        "đặt target OEE 95% vì line 2 vừa đạt 90%", "line 2 OEE 90% 달성했으니 목표 95%로 설정해",
        "line 2 đã đạt OEE 90%, đặt target 95% nhé",
        # noi vo dau phay (tu noi: roi/thi/nen/vay/va/nhung) — LOI da biet
        "line 2 đã đạt OEE 90% rồi đặt target 95% nhé", "line 2 đạt OEE 90% rồi đặt target 95%",
        "line 2 da dat OEE 90% roi dat target 95%", "line 2 đã đạt OEE 90% thì đặt target 95%",
        "line 2 đã đạt OEE 90% nên đặt target 95%", "line 2 đã đạt OEE 90% vậy đặt target 95% đi",
        "line 2 đã đạt OEE 90% và đặt target 95%", "line 2 đã đạt OEE 90% nhưng đặt target 95% nhé",
        # dong tu ket qua khac
        "line 2 đã vượt OEE 90%, đặt target 95%", "line 2 đã vượt OEE 90%, nâng target lên 95%"]
for c in GHEP:
    s = luu_so(c)
    check("ghep khong luu so ket qua 90: %r" % c, 90.0 not in s, s)

# 2. ket qua don: khong luu
for c in ["line 2 đã đạt OEE 90%", "line 2 reached OEE 90%", "surpassed 90%", "line 2 OEE 90% 달성", "thời tiết hôm nay đẹp"]:
    check("ket qua don khong luu: %r" % c, not luu_so(c), luu_so(c))

# 3. ten rieng + dong tu ke/chot: khong luu 90 cua nguoi khac
for c in ["anh Bảo chốt target OEE 90%", "Anh Nói chốt target OEE 90%", "anh Kêu chốt target OEE 90%", "chị Dặn đặt target OEE 90%",
          "Em Bảo quyết định target OEE 90%", "bạn Bảo đã chốt target OEE 90%"]:
    check("ten rieng khong luu: %r" % c, 90.0 not in luu_so(c), luu_so(c))
# 3b. so cua nguoi dung o ve sau van duoc phep: 'anh Bao chot 95%, toi dat 90%' -> khong luu 95
check("so nguoi khac 95 khong luu", 95.0 not in luu_so("anh Bảo chốt 95%, tôi đặt target OEE 90%"),
      luu_so("anh Bảo chốt 95%, tôi đặt target OEE 90%"))
check("so nguoi khac 95 khong luu (dao)", 95.0 not in luu_so("anh Bảo chốt target OEE 95%, đặt target OEE 90%"))
# 3c. lenh that van luu
for c in ["anh bảo đặt target OEE 90%", "Bảo, đặt target OEE 90%", "anh Bảo, đặt target OEE 90%", "đặt target OEE 90%"]:
    check("lenh that luu 90: %r" % c, 90.0 in luu_so(c), luu_so(c))

t = time.process_time()
for c in ["line 2 đã đạt " + "OEE 90% " * 3000 + "đặt target 95%", "anh Bảo" + " " * 20000 + "chốt target 90%",
          "đã đạt 90%, " * 2000 + "đặt target 95%", "reached " * 3000 + "set target 95%"]:
    luu_so(c)
check("ReDoS < 1 s", time.process_time() - t < 1.0, time.process_time() - t)

print("DAT — 0 loi / %d ca" % n_ca if not fails else "HONG — %d loi / %d ca" % (fails, n_ca))
sys.exit(1 if fails else 0)
