"""B81 tester S1t — ca pha cho _la_loi_ke_lai theo lop. 0 Groq / MES / DB. Chay: python tests/test_b81_tester.py (tu Backend)."""
import io
import os
import sys
# CT4e: nguong thoi gian do bang CPU cua chinh tien trinh (process_time): ReDoS/hieu nang la ton CPU; dong ho tuong
# cham theo tai may (tang 1 song song) -> do gia. Ngu/doi khong tinh, vong lap backtrack van tinh du.
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
ENV = {"BACKEND": "groq", "API_KEYS": "khoa-thu-b81t", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
       "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "false", "DW_READ_ENABLED": "false",
       "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
       "DATABASE_ENABLED": "false", "DATABASE_URL": "postgresql://b81:x@127.0.0.1:1/khong_co"}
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


def luu(cau):
    l = NG.phan_tich(cau)
    return bool(l and l.get("loai") == "dat" and not A._la_loi_ke_lai(cau, NG._chuan))


# 1. ke lai: chu the o dau cau (da dung)
for c in ["according to my boss, OEE target is 90%", "the customer requires OEE target 90%", "he told me OEE target 90%",
          "he said target OEE 90%", "khách hàng bảo target OEE 90%", "sếp tôi nói target OEE 90%", "sếp của anh bảo target OEE 90%",
          "giám đốc nhà máy nói target OEE 90%", "quản lý line 1 bảo target OEE 90%", "사장님이 OEE 목표 90%라고 했어",
          "khách hàng yêu cầu OEE target 90%"]:
    check("ke lai %r khong luu" % c, not luu(c), c)
# 2. cau hoi ke lai: khong luu
for c in ["sếp bảo target 90% đúng không?", "sếp nói target OEE là 90% đúng không", "does my boss want target 90%?",
          "the boss said target OEE 90% is that right?", "khách hàng yêu cầu OEE 90%"]:
    check("cau hoi %r khong luu" % c, not luu(c), c)
# 3. lenh that + khong bat nham
for c in ["anh đặt ngưỡng OEE 90%", "Set OEE target to 90%", "OEE 목표를 90%로 설정해", "sếp bảo anh đặt target OEE 90%",
          "đặt target OEE 90%", "line HE01 target OEE 90%", "máy boss1 đặt target OEE 90%", "line HE01 OEE target 90%",
          "the boss1 line OEE target 90%", "저는 OEE 목표 90%로 하고 싶어요"]:
    check("lenh %r van luu" % c, luu(c), c)
# 4. LOI: chu the khong o dau cau / chu the ngoai danh sach / nghe noi  (de nghi: khong chac -> khong luu)
for c in ["OEE 목표 90%라고 사장님이 했어", "CEO said OEE target 90%", "the CEO wants OEE target 90%", "ông chủ nói target OEE 90%",
          "anh Nam nói target OEE 90%", "Nam said OEE target 90%", "trưởng ca nói target OEE 90%",
          "nghe nói target OEE 90%", "hình như target OEE 90%", "I heard OEE target is 90%", "tôi nghe nói target OEE 90%",
          "target OEE 90% theo sếp", "OEE target 90% he said"]:
    check("LOI ke lai/nghe noi %r khong duoc luu" % c, not luu(c), c)
# 5. ReDoS / doi chung
t = time.process_time()
for c in ["sep " + "a " * 2000, "he " + "x" * 4000 + " said", "사장" + "가" * 4000, "theo sep" + " " * 4000 + "x",
          "my boss " + "a " * 2000, "anh ay " + "noi " * 1000, "", None, "\x00" * 50]:
    check("doi chung %r khong vo" % str(c)[:12], isinstance(A._la_loi_ke_lai(c, NG._chuan), bool))
check("ReDoS < 1s", time.process_time() - t < 1.0, time.process_time() - t)

print("DAT — 0 loi / %d ca" % n_ca if not fails else "HONG — %d loi / %d ca" % (fails, n_ca))
sys.exit(1 if fails else 0)
