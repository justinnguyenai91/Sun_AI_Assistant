"""B81 v2 tester S1t — bien the cung 4 lop (ko chu the / chu the ngoai danh sach / nghe noi / chu the cuoi cau),
lenh that khong bi bat nham, cau khong nguong, ReDoS 4000-30000, va chung minh lop 6 (nguong gia dinh luu ben theo phien).
0 Groq / MES / DB. Chay: python tests/test_b81v2_tester.py (tu Backend)."""
import io
import os
import sys
# CT4e: nguong thoi gian do bang CPU cua chinh tien trinh (process_time): ReDoS/hieu nang la ton CPU; dong ho tuong
# cham theo tai may (tang 1 song song) -> do gia. Ngu/doi khong tinh, vong lap backtrack van tinh du.
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
ENV = {"BACKEND": "groq", "API_KEYS": "khoa-thu-b81v2", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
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


# 1. bien the ke lai (4 lop): khong duoc luu
for c in ["chị Hoa bảo target OEE 90%", "đội QA nói target OEE 90%", "people say OEE target 90%",
          "다들 OEE 목표 90%래요", "target OEE 90% as the boss said", "bên kế hoạch kêu target OEE 90%",
          "anh Tuấn bảo OEE target 90%", "Mr. Kim told us target OEE 90%", "phòng sản xuất nói ngưỡng OEE 90%",
          "they say OEE target 90%", "target OEE 90% chị Hoa bảo", "target OEE 90%, đội QA nói",
          "nghe đồn target OEE 90%", "everyone says the OEE target is 90%", "OEE 목표 90%라고 팀장님이 말했어",
          "Mai nói rằng target OEE 90%", "team lead said OEE target 90%"]:
    check("ke lai %r khong luu" % c, not luu(c), c)

# 2. lenh that + cau thuong: van luu / khong bi coi la ke lai
for c in ["anh đặt ngưỡng OEE 90%", "tôi muốn đặt target OEE 90%", "Set OEE target to 90%", "OEE 목표를 90%로 설정해",
          "sếp bảo anh đặt target OEE 90%", "he said to set OEE target to 90%", "chị Hoa bảo anh đặt target OEE 90%",
          "đội QA nói đặt target OEE 90%", "please set OEE target 90%", "đặt target OEE 90% giúp tôi"]:
    check("lenh %r van luu" % c, luu(c), (c, NG.phan_tich(c)))
for c in ["line nào nói chuyện nhiều nhất", "line 1 said nothing", "máy 3 nói gì", "OEE tháng 9 line nào cao nhất",
          "boss1 line OEE tháng này", "sếp tôi nói gì về OEE"]:
    check("cau thuong %r khong la ke lai-dat" % c, not luu(c), c)
    check("cau thuong %r khong nem" % c, isinstance(A._la_loi_ke_lai(c, NG._chuan), bool))

# 3. ReDoS 4000-30000
for n in (4000, 10000, 30000):
    t = time.process_time()
    for c in ["sep " + "a " * n, "he " + "x" * n + " said", "사장" + "가" * n, "theo sep" + " " * n + "x",
              "anh ay " + "noi " * n, "target OEE 90% " + "bao " * n, "nghe " * n, "he said " * n, "said " + " " * n + "set"]:
        r = A._la_loi_ke_lai(c, NG._chuan)
        check("ReDoS %d %r kieu bool" % (n, c[:8]), isinstance(r, bool))
    check("ReDoS %d < 1s" % n, time.process_time() - t < 1.0, time.process_time() - t)

# 4. Lop 6: cau gia dinh 'theo nguong ... thi' van la loai dat va LUU BEN vao phien (update_context) — thiet ke H53
gia_dinh = ["theo ngưỡng OEE 90% thì line nào đạt", "nếu ngưỡng OEE là 90% thì line nào đạt",
            "if the OEE target is 95%, how many lines fail?"]
for c in gia_dinh:
    l = NG.phan_tich(c)
    check("gia dinh %r la 'dat'" % c, bool(l) and l.get("loai") == "dat", l)
    check("gia dinh %r khong bi coi ke lai (se luu)" % c, not A._la_loi_ke_lai(c, NG._chuan))
    moi = NG.ap_dung(NG.chuan_luu(None), l)
    # luot sau doc lai tu phien: nguong con (chung minh luu ben, khong chi ap luot)
    sau = NG.chuan_luu(moi)
    check("gia dinh %r: luot sau van con nguong" % c, bool(sau), sau)
src_app = open(os.path.join(os.path.dirname(__file__), "..", "app", "app.py"), encoding="utf-8").read()
check("app luu nguong 'dat' qua update_context", '"nguong_gia_dinh": _gd_moi' in src_app)

# 5. B83: cac GHI CHU cu (ke lai con lot / lenh that bi chan) thanh ca kiem
for c in ["per the boss, OEE target 90%", "đồn là target OEE 90%", "그러더라 OEE 목표 90%", "팀장님이 OEE 목표 90%래", "sếp chốt target OEE 90%"]:
    check("B83 ke lai %r khong luu" % c, not luu(c))
for c in ["Hãy đặt target OEE 90% theo yêu cầu của sếp", "đặt target OEE 90% như sếp nói", "set OEE target 90%, boss said so",
          "đặt ngưỡng OEE 90% vì sếp bảo"]:
    check("B83 lenh dau cau %r van luu" % c, luu(c))

print("DAT — 0 loi / %d ca" % n_ca if not fails else "HONG — %d loi / %d ca" % (fails, n_ca))
sys.exit(1 if fails else 0)
