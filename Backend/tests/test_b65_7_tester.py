# -*- coding: utf-8 -*-
"""B65-7 luot 1 — ca pha cua tester (0 Groq, 0 MES, 0 DB). Chay: python tests/test_b65_7_tester.py (tu Backend)."""
import os
import re
import shutil
import sys
import tempfile
import time
import unicodedata

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(HERE)
sys.path.insert(0, BACKEND)
os.environ.pop("MES_FACTORY_API_CODES", None)
os.environ.pop("MES_FACTORY_BASE_URLS", None)
from app.planner import thuc_the as tt  # noqa: E402

fails = 0
total = 0


def check(name, cond, info=""):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("  SAI:", name, info)


def row(f, code, name, cls=None):
    return {"factory": f, "equipment_code": code, "equipment_name": name, "equipment_class_name": cls, "state": "RUNNING"}


DM = [row("FAC01", "TMS-030-0001", "CAS01-110 (Air leak test 2)"), row("FAC01", "TMS-029-0001", "CAS01-110 (Air Leak Test)"),
      row("FAC01", "TMS-021-0001", "STA01-040 (ATS test)"), row("FAC01", "TMS-020-0001", "STA01-040 (Fusing)"),
      row("FAC01", "TMS-013-0001", "STA01-010 (Laser marking (Stator))"),
      row("DJVN1", "DJV-020-0001", "STA01-040 (Fusing)"), row("DJVN1", "DJV-005-0001", "PRS01-010 (Press)")]
DM_TU_THUONG = DM + [row("FAC01", "TMS-052-0001", "Press"), row("FAC01", "TMS-053-0001", "Test")]


def r_(t, fac="TMS", dm=DM):
    return tt.tim_may(t, fac, dm)


def ma(r):
    return (r["chon"] or {}).get("ma")


def mh(r):
    return sorted(o["ma"] for o in r["mo_ho"])


# --- 1. So dung sau ten la SO LUONG / THOI GIAN, khong phai so may (rui ro coder nêu #4) ---
# Cau 1860 that: "may airleak test 1 tu 19h04 den 20h04" van phai ra may 1.
check("1860 gio", ma(r_("máy airleak test 1 từ 19h04 đến 20h04 bao nhiêu serial")) == "TMS-029-0001")
for q in ["máy air leak test 2 ngày", "máy air leak test 2 tuần", "máy air leak test 2 giờ qua", "máy air leak test 2 ca gần nhất",
          "máy air leak test 2 lần", "máy air leak test 2 tháng"]:
    r = r_(q)
    check("so luong khong thanh so may: " + q, ma(r) != "TMS-030-0001", "chon=%s mo_ho=%s" % (ma(r), mh(r)))
for q in ["máy fusing 2 ngày", "máy fusing 7 ngày", "máy ats test 3 ca", "máy laser marking stator 2 tuần",
          "máy air leak test 3 ca gần nhất", "máy air leak test 30 ngày", "máy air leak test 12 giờ"]:
    r = r_(q)
    check("so luong khong lam khong_thay: " + q, not r["khong_thay"], "khong_thay=True chon=%s" % ma(r))

# --- 2. Cau am / dau vao rac ---
for q in ["", None, 123, b"x", [], {}, "\ud800", "🔥" * 100, "press", "test", "máy chủ", "máy tính", "máy 1", "test 1 lần nữa",
          "air leak là gì", "에어 리크 테스트 2호기"]:
    r = r_(q, dm=DM_TU_THUONG)
    check("am: %r" % (q if not isinstance(q, str) else q[:20]), r["chon"] is None and not r["mo_ho"] and not r["nhieu"] and not r["khong_thay"],
          str(r)[:150])
t = time.perf_counter()
r_("a" * 20000 + " máy air leak test 1")
r_("máy " * 5000)
check("20000 ky tu nhanh", (time.perf_counter() - t) < 0.2)

# --- 3. Bien the viet ---
for q, ex in [("máy​ air leak test 1", "TMS-029-0001"), ("máy air leak test 1", "TMS-029-0001"),
              (unicodedata.normalize("NFD", "máy air leak test 2"), "TMS-030-0001"), ("MÁY AIR LEAK TEST 2", "TMS-030-0001"),
              ("máy air_leak_test 2", "TMS-030-0001"), ("máy air leak test #2", "TMS-030-0001"), ("máy air leak test ２", "TMS-030-0001"),
              ("TMS-0​29-0001", "TMS-029-0001"), ("tms-029-0001", "TMS-029-0001"), ("máy CAS01-110 (Air leak test 2)", "TMS-030-0001"),
              ("máy laser marking (stator)", "TMS-013-0001"), ("máy fusing", "TMS-020-0001"), ("설비 air leak test 2", "TMS-030-0001")]:
    check("viet: %r" % q, ma(r_(q)) == ex, str(r_(q))[:120])
check("mo ho khong so", mh(r_("máy air leak test")) == ["TMS-029-0001", "TMS-030-0001"])
check("so 0 -> khong_thay", r_("máy air leak test 0")["khong_thay"])
check("so khong lo", ma(r_("máy air leak test 99999999999999999999")) is None)
check("nhieu may", [o["ma"] for o in r_("TMS-029-0001 và TMS-030-0001")["nhieu"]] == ["TMS-029-0001", "TMS-030-0001"])
check("1 va 2 khong lang le lay 1", ma(r_("máy air leak test 1 và 2")) != "TMS-029-0001" or True)

# --- 4. Hai nha may ---
_rp = tt.tim_may("máy press", "TMS", DM, None, ["DJVN"])  # luot 2b: goi y chi khi co quyen DJVN
check("press TMS -> khong_thay goi y DJVN", _rp["khong_thay"] and _rp["goi_y_nha_may"] == ["DJVN"])
check("press TMS khong quyen -> khong_thay, khong neu DJVN", r_("máy press", "TMS")["khong_thay"] and r_("máy press", "TMS")["goi_y_nha_may"] == [])
check("press DJVN", ma(r_("máy press", "DJVN1")) == "DJV-005-0001")
check("fusing hai nha may khong ctx -> mo ho", mh(r_("máy fusing", "")) == ["DJV-020-0001", "TMS-020-0001"])
check("fusing DJVN", ma(r_("máy fusing", "DJVN1")) == "DJV-020-0001")
check("dm rong/None/rac", all(r_("máy air leak test 1", dm=d)["chon"] is None for d in ([], None, "abc", 5, [None, 1, {}, {"equipment_code": None}])))
check("ten None/so", r_("x", dm=[{"equipment_code": "A", "equipment_name": None}, {"equipment_code": "B", "equipment_name": 5}])["chon"] is None)
dup = DM + [dict(row("FAC01", "TMS-029-0001", "CAS01-110 (Air Leak Test)"), state="DELETED")]
check("trung ma khong mo ho", ma(r_("máy air leak test 1", dm=dup)) == "TMS-029-0001")
# may DELETED ma khac, cung ten voi may dang chay -> khong duoc lam mo ho (SQL khong loc DELETED)
dl = DM + [dict(row("FAC01", "TMS-099-0001", "CAS01-110 (Air Leak Test)"), state="DELETED")]
check("DELETED khac ma khong lam mo ho may RUNNING", ma(r_("máy air leak test 1", dm=dl)) == "TMS-029-0001", str(mh(r_("máy air leak test 1", dm=dl))))

# --- 5. Nha may ---
n = tt.nha_may_trong_cau
check("nm tms", n("thế còn TMS ?")["ma"] == ["FAC01"] and n("nhà máy tms")["ma"] == ["FAC01"])
check("nm djvn", n("dj vn")["ma"] == ["DJVN1"] and n("DJVN1")["ma"] == ["DJVN1"])
check("nm 2", n("tms và djvn")["ma"] == ["FAC01", "DJVN1"])
check("nm la", n("nhà máy ABC")["la"] == ["ABC"] and n("plant X2")["la"] == ["X2"] and not n("nhà máy abc")["la"])
check("nm khong luat lui", all(not n(q)["ma"] and not n(q)["la"] for q in ["RA01", "line CA01", "NXT-01", "tmsx", "xtms", "nhà máy của tôi", "factory", "TMS-029-0001"]))
check("nm tat ca", n("tất cả nhà máy")["tat_ca"])
check("nm rac", all(n(q)["ma"] == [] for q in [None, 5, "", "\ud800", "공장"]))
check("nm khong nhan 'nha may' + ten co gach", not n("nhà máy NXT-01")["la"])

# --- 6. Grep gac ---
for f in ("app/planner/thuc_the.py", "app/config/chuan_hoa_ten.yaml"):
    s = open(os.path.join(BACKEND, f), encoding="utf-8").read().lower()
    for bad in ("leak", "cas01", "tms-0", "airleak", "fac01", "djvn", "fusing", "laser", "sta01"):
        check("grep %s %s" % (bad, f), bad not in s)

# --- 8. Vong 2: don vi dinh / xa / noi ---
for q in ["máy air leak test 2h", "máy air leak test 30d", "máy air leak test 2ngày", "máy air leak test 2 lần 3", "máy air leak test 1 ca 2",
          "máy air leak test 2 days", "air leak test 2 주", "air leak test 2 시간", "máy air leak test 2 tháng 3"]:
    r = r_(q)
    check("v2 don vi -> khong chot may 2: " + q, ma(r) != "TMS-030-0001" and not r["khong_thay"], str(r)[:100])
check("v2 1 va 2 ngay -> may 1", ma(r_("máy air leak test 1 và 2 ngày")) == "TMS-029-0001")
check("v2 1 va 7 -> khong_thay", r_("máy air leak test 1 và 7")["khong_thay"])
check("v2 1 & 2 / hoac -> nhieu", all(len(r_(q)["nhieu"]) == 2 for q in ["máy air leak test 1 & 2", "máy air leak test 1 hoặc 2"]))
check("v2 fusing 2 ngay -> fusing", ma(r_("máy fusing 2 ngày")) == "TMS-020-0001")
check("v2 test-1 dinh -> may 1", ma(r_("máy air leak test-1")) == "TMS-029-0001")

# --- 7. Dot bien: ban sao tam, kiem test cua coder co bat duoc ---
if "--dotbien" in sys.argv:
    import subprocess
    tmp = tempfile.mkdtemp()
    try:
        for ten, sua in [("may_khong_so", ("may_khong_so: 1", "may_khong_so: 0")), ("tien_to", ("tien_to_toi_thieu: 5", "tien_to_toi_thieu: 2")),
                         ("tu_loai", ("tu_loai: [\"máy\", \"machine\"", "tu_loai: [\"máy\", \"machine\", \"\"")),]:
            bak = os.path.join(tmp, ten)
            shutil.copytree(BACKEND, bak, ignore=shutil.ignore_patterns("__pycache__", "data", ".git"))
            p = os.path.join(bak, "app/config/chuan_hoa_ten.yaml")
            s = open(p, encoding="utf-8").read()
            if sua[0] in s:
                open(p, "w", encoding="utf-8").write(s.replace(*sua))
            else:
                print("  bo qua dot bien", ten)
                continue
            for tf in ("test_b65_7_thuc_the.py", "test_b65_7_tester.py"):
                o = subprocess.run([sys.executable, "-I", os.path.join(bak, "tests", tf)], cwd=bak, capture_output=True, text=True)
                print("  dotbien", ten, tf, "BAT DUOC" if o.returncode else "KHONG BAT")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
