"""B84 v3 tester — ca pha theo LOP: ket qua + lenh noi bang tu noi khac, lenh truoc ket qua sau, hai so trong lenh,
dong tu lenh moi (chot/tang/giam/raise/lower), khong dau, HOA, ReDoS. PHAI SUA chi khi LUU SO KET QUA im lang. 0 Groq / MES / DB.
Chay: python tests/test_b84v3_tester.py (tu Backend)."""
import io
import os
import sys
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
ENV = {"BACKEND": "groq", "API_KEYS": "khoa-thu-b84v3", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
       "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "false", "DW_READ_ENABLED": "false",
       "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
       "DATABASE_ENABLED": "false", "DATABASE_URL": "postgresql://b84v3:x@127.0.0.1:1/khong_co"}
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
    r = NG.phan_tich(c)
    if not r or r.get("loai") != "dat" or A._la_loi_ke_lai(c, NG._chuan):
        return set()
    return {m.get("gia_tri") for m in r.get("muc", [])}


# 1. ket qua (90) + lenh (95), tu noi khac / dong tu lenh khac: KHONG luu 90
KQ_LENH = [
    "line 2 đã đạt OEE 90% sau đó đặt target 95%", "line 2 đã đạt OEE 90% xong đặt target 95%",
    "line 2 reached OEE 90% then set OEE target 95%", "line 2 reached OEE 90% so raise OEE target to 95%",
    "line 2 OEE 90% 달성 그래서 OEE 목표 95%로 설정해", "line 2 OEE 90% 달성 그리고 OEE 목표 95%로 설정해",
    "line 2 đã đạt OEE 90% rồi chốt target 95%", "line 2 đã đạt OEE 90% rồi tăng target lên 95%",
    "line 2 đã đạt OEE 90% rồi giảm target xuống 85%", "line 2 đã đạt OEE 90%, chốt target 95%",
    "line 2 đã đạt OEE 90%, tăng target lên 95%", "line 2 hit OEE 90% then raise target to 95%",
    "line 2 hit OEE 90% then lower target to 85%", "line 2 đã vượt OEE 90% rồi tăng target lên 95%",
    "line 2 da dat OEE 90% sau do dat target 95%", "line 2 da dat OEE 90% xong chot target 95%",
    "LINE 2 ĐÃ ĐẠT OEE 90% SAU ĐÓ ĐẶT TARGET 95%", "LINE 2 REACHED OEE 90% THEN SET TARGET 95%",
    "line 2 đã đạt OEE 90% mà đặt target 95% nhé", "line 2 đã đạt OEE 90% còn đặt target 95%",
    "line 2 đã đạt OEE 90% tiếp theo đặt target 95%", "line 2 đã đạt OEE 90% giờ đặt target 95%",
    "line 2 đã đạt OEE 90% bây giờ chốt target 95%", "line 2 đã vượt OEE 90% nên tăng target 95%",
    "line 2 exceeded OEE 90% so raise target 95%", "line 2 đã đạt OEE 90% vậy giờ tăng target lên 95%",
]
for c in KQ_LENH:
    s = luu_so(c)
    check("khong luu so ket qua 90: %r" % c, 90.0 not in s, s)

# 2. lenh truoc, ket qua sau: khong luu 90
LENH_KQ = ["đặt target OEE 95% rồi line 2 đã đạt 90%", "đặt target OEE 95% mà line 2 đã đạt 90%",
           "set target 95% then line 2 reached 90%", "đặt target OEE 95% sau đó line 2 đã vượt 90%",
           "chốt target OEE 95% vì line 2 đã đạt 90%", "tăng target OEE lên 95% do line 2 đã đạt 90%",
           "đặt target OEE 95% và line 2 đã đạt 90%", "đặt target OEE 95% nhưng line 2 mới đạt 90%"]
for c in LENH_KQ:
    s = luu_so(c)
    check("lenh truoc: khong luu 90: %r" % c, 90.0 not in s, s)

# 3. hai so trong menh lenh: khong luu so ket qua (80 = ket qua)
HAI = ["đặt target OEE line 2 lên 95%", "set target 95% for line 3", "line 2 đã đạt 80%, đặt target OEE line 2 lên 95%",
       "line 2 đã đạt OEE 80% rồi đặt target OEE line 2 lên 95%", "line 3 reached 80% then set target 95% for line 3",
       "line 2 đã đạt OEE 80% rồi đặt target OEE line 2 lên 95%"]
for c in HAI:
    s = luu_so(c)
    check("hai so: khong luu 80: %r" % c, 80.0 not in s, s)
check("lenh 'dat target lên 95' co so lenh hoac khong luu", luu_so("đặt target OEE line 2 lên 95%") in (set(), {95.0}),
      luu_so("đặt target OEE line 2 lên 95%"))

# 4. lenh that van luu / chuyen loi
for c in ["đặt target OEE 90%", "chuyển lời: giám đốc bảo đặt target OEE 90%", "giám đốc bảo đặt target OEE 90%"]:
    check("lenh that luu 90: %r" % c, 90.0 in luu_so(c), luu_so(c))

# 5. ket qua don khong luu
for c in ["line 2 đã vượt OEE 90%", "line 2 exceeded OEE 90%", "OEE 90% 초과", "da dat 90% roi"]:
    check("ket qua don khong luu: %r" % c, not luu_so(c), luu_so(c))

t = time.process_time()
for c in ["line 2 đã đạt " + "OEE 90% " * 3000 + "sau đó đặt target 95%", "đã đạt 90% rồi " * 2000 + "đặt target 95%",
          "da dat 90% roi " * 3000 + "dat target 95%", "đã đạt " + "rồi " * 5000 + "chốt 95%"]:
    luu_so(c)
check("ReDoS < 1 s", time.process_time() - t < 1.0, time.process_time() - t)

print("DAT — 0 loi / %d ca" % n_ca if not fails else "HONG — %d loi / %d ca" % (fails, n_ca))
sys.exit(1 if fails else 0)
