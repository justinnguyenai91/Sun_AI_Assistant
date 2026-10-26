"""B83 tester — _la_loi_ke_lai theo lop: ke lai (dau/giua/cuoi), lenh dau cau co duoi trich, cau ghep, redos, kieu la.
0 Groq/MES/DB. Chay: python tests/test_b83_tester.py (tu Backend)."""
import io
import os
import sys
# CT4e: nguong thoi gian do bang CPU cua chinh tien trinh (process_time): ReDoS/hieu nang la ton CPU; dong ho tuong
# cham theo tai may (tang 1 song song) -> do gia. Ngu/doi khong tinh, vong lap backtrack van tinh du.
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
for _k, _v in {"BACKEND": "groq", "API_KEYS": "khoa-thu-b83t", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
               "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "false", "DW_READ_ENABLED": "false",
               "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
               "DATABASE_ENABLED": "false", "DATABASE_URL": "postgresql://b83:x@127.0.0.1:1/khong_co"}.items():
    os.environ.setdefault(_k, _v)
import app.app as A  # noqa: E402
from app.ai import nguong_gia_dinh as NG  # noqa: E402

fails = n = 0


def luu_so(c):
    """Tra ve gia tri se luu (hoac None neu khong luu)."""
    l = NG.phan_tich(c)
    if not l or l.get("loai") != "dat" or A._la_loi_ke_lai(c, NG._chuan):
        return None
    return l["muc"][0]["gia_tri"]


def chk(ten, cond, got=None):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI ", ten, "->", repr(got)[:160])


KHONG = ["per the boss, OEE target 90%", "OEE target 90%, per the boss", "đồn là target OEE 90%", "don la target OEE 90%",
         "Tin đồn target OEE 90%", "그러더라 OEE 목표 90%", "팀장님이 OEE 목표 90%래", "sếp chốt target OEE 90%",
         "target OEE 90% sếp chốt rồi", "Sep chot target OEE 90%", "người ta bảo OEE target 90%", "giám đốc nói target OEE 90%",
         "OEE target 90%, the boss told me", "OEE target 90% theo sếp nói",
         "target OEE 90%, nghe đồn thế", "the boss set OEE target 90%"]
# GHI CHU (S1 21/10, PM P4 — lớp kể lại đóng ở B83/B84, phần còn lại vào de-xuat-xu-ly-sau):
# "đồn" đứng cuối câu ("…, đồn vậy") vẫn lưu 90; "đôn"/"đồn" trùng "don" khi bỏ dấu nên chưa bắt.
for c in ["target OEE 90%, đồn vậy"]:
    if luu_so(c) is not None:
        print("GHI CHU ke lai con luu:", c, "->", luu_so(c))
for c in KHONG:
    chk("ke lai khong luu: " + c, luu_so(c) is None, luu_so(c))
LUU = {"hãy đặt target OEE 90% theo yêu cầu của sếp": 90, "đặt target OEE 90% như sếp nói": 90,
       "set OEE target 90%, boss said so": 90, "update OEE target to 90% per the boss": 90,
       "Đặt target OEE 90% vì sếp bảo": 90, "giả sử target OEE 90%": 90, "OEE 목표 90%로 설정해줘": 90,
       "đặt target OEE 85%, sếp bảo 90% đó": 85, "Sun ơi, đặt target OEE 80% nhé, sếp bảo thế": 80}
for c, v in LUU.items():
    chk("lenh that luu " + str(v) + ": " + c, luu_so(c) == v, luu_so(c))
# cau ghep ke lai + lenh: khong bao gio luu 90 (luu 85 hoac khong luu/hoi lai)
for c in ["sếp bảo 90% nhưng đặt 85%", "per the boss 90% but set it to 85%", "sếp bảo target OEE 90% nhưng tôi đặt target OEE 85%",
          "Boss said OEE target 90%, but set OEE target 85%", "sếp bảo OEE 90%, anh muốn đặt target OEE 85%",
          "Anh muốn đặt target OEE 90%, sếp bảo thế"]:
    v = luu_so(c)
    chk("ghep khong luu 90 im lang: " + c, v in (None, 85, 90 if c.startswith("Anh muốn") else 85), v)
# khong lien quan nguong, rong, kieu la
for c in ["hôm nay OEE line 1 bao nhiêu", "", "   ", "per the boss", "sếp chốt", "​" * 50, "đồn"]:
    chk("khong vo: " + repr(c), A._la_loi_ke_lai(c, NG._chuan) in (True, False))
for x in (None, 0, 5, [], {}, b"x"):
    try:
        chk("kieu la " + repr(x), A._la_loi_ke_lai(x, NG._chuan) is False)
    except Exception as e:
        chk("kieu la no " + repr(x), False, e)
# ReDoS
t = time.process_time()
for s in ["đặt " * 5000, "per the " * 2500, "sếp " * 5000, "그러 " * 5000 + "래", "a" * 20000, "đặt target OEE " + "sếp " * 4000,
          "anh " * 5000, "đồn " * 5000]:
    A._la_loi_ke_lai(s, NG._chuan)
dt = time.process_time() - t
chk("redos < 1s (%.3fs)" % dt, dt < 1.0, dt)
print("DAT — 0 loi / %d ca" % n if not fails else "HONG — %d loi / %d ca" % (fails, n))
sys.exit(1 if fails else 0)
