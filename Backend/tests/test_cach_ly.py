# -*- coding: utf-8 -*-
"""CT4e — co che CACH LY cua run_all (tests/cach_ly.txt, chu SP 26/10).

A. doc_cach_ly: dong dung -> muc; han 72 gio tinh tu 00:00 VN ngay vao (71 h con, 72 h / 73 h het); ten bo dang
   test_x / test_x.py / tests/test_x.py; dong sai dinh dang (3 / 5 truong, truong rong, ngay sai dang / khong ton tai,
   ngay tuong lai, trung ten) -> LOI, khong thanh muc; ten khong khop bo nao -> CANH BAO (la), khong muc, khong LOI;
   dong trong / # bo qua; thieu file -> rong.
B. main() that tren UNIT gia (2 bo Python nho trong mkdtemp):
   B1 khong cach ly: bo do -> ma 1;
   B2 cach ly hom nay: bo do VAN CHAY (file dau vet), in o muc CACH LY, khong o bang chinh, ma 0, dong dem CACH LY;
   B3 cach ly qua 72 gio: tinh do lai (ma 1, HET HAN);
   B4 dong sai dinh dang: ma 1, in LOI cach_ly.txt — ke ca khi moi bo xanh;
   B5 bo cach ly ma xanh: nhac go khoi cach_ly.txt;
   B6 file cach_ly.txt that cua repo doc khong LOI;
   B7 dong ten bo khong co trong UNIT (vd file that khi chay UNIT gia): ma 0, CANH BAO, khong HONG.
Chay: python tests/test_cach_ly.py (tu Backend)."""
import contextlib
import io
import os
import shutil
import sys
import tempfile
from datetime import datetime, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import run_all as ra  # noqa: E402

fails = total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "->", repr(got)[:300])
    else:
        print("ok  ", name)


VN = ra._VN
tmp = tempfile.mkdtemp(prefix="ct4e_cly_")
try:
    UNIT_GIA = [("Bo A", ["tests/test_cly_a.py"], ""), ("Bo B", ["tests/test_cly_b.py", "--x"], "docker")]
    f = os.path.join(tmp, "cach_ly.txt")

    def doc(noi_dung, now):
        with open(f, "w", encoding="utf-8") as fh:
            fh.write(noi_dung)
        muc, loi, la = ra.doc_cach_ly(f, UNIT_GIA, now)
        LA[:] = la
        return muc, loi

    LA = []

    vao = datetime(2026, 10, 26, tzinfo=VN)
    # ---------------------------------------------------------------- A
    for ten in ("test_cly_a", "test_cly_a.py", "tests/test_cly_a.py", "  test_cly_a.py  "):
        muc, loi = doc("%s | do san nen | CT4e-x | 2026-10-26\n" % ten, vao + timedelta(hours=71))
        check("A dong dung (%r) -> 1 muc, 0 loi, chua het han o 71 h" % ten,
              list(muc) == ["test_cly_a"] and not loi and muc["test_cly_a"]["het"] is False, (muc, loi))
    for h in (72, 73, 24 * 30):
        muc, loi = doc("test_cly_a | x | CT4e | 2026-10-26\n", vao + timedelta(hours=h))
        check("A %d h sau 00:00 ngay vao -> het han" % h, muc.get("test_cly_a", {}).get("het") is True, muc)
    muc, _ = doc("test_cly_a | x | CT4e | 2026-10-26\n", vao + timedelta(hours=71, minutes=59))
    check("A han = 00:00 ngay vao + 72 h dung 2026-10-29 00:00 VN",
          muc["test_cly_a"]["het_han"] == datetime(2026, 10, 29, tzinfo=VN), muc["test_cly_a"]["het_han"])
    # gio UTC truyen vao van so dung (cung thoi diem)
    from datetime import timezone
    muc, _ = doc("test_cly_a | x | CT4e | 2026-10-26\n", datetime(2026, 10, 28, 16, 59, tzinfo=timezone.utc))
    check("A now UTC 28/10 16:59 (= 23:59 VN) -> chua het", muc["test_cly_a"]["het"] is False, muc)
    muc, _ = doc("test_cly_a | x | CT4e | 2026-10-26\n", datetime(2026, 10, 28, 17, 0, tzinfo=timezone.utc))
    check("A now UTC 28/10 17:00 (= 00:00 VN 29/10) -> het", muc["test_cly_a"]["het"] is True, muc)

    SAI_DONG = [
        ("3 truong", "test_cly_a | x | 2026-10-26"),
        ("5 truong", "test_cly_a | x | CT4e | 2026-10-26 | them"),
        ("truong ly do rong", "test_cly_a |  | CT4e | 2026-10-26"),
        ("truong ma rong", "test_cly_a | x | | 2026-10-26"),
        ("ten rong", " | x | CT4e | 2026-10-26"),
        ("ngay dang /", "test_cly_a | x | CT4e | 2026/10/26"),
        ("ngay dd-mm-yyyy", "test_cly_a | x | CT4e | 26-10-2026"),
        ("thang 13", "test_cly_a | x | CT4e | 2026-13-01"),
        ("30/02", "test_cly_a | x | CT4e | 2026-02-30"),
        ("ngay co gio", "test_cly_a | x | CT4e | 2026-10-26 08:00"),
        ("ngay tuong lai", "test_cly_a | x | CT4e | 2026-10-27"),
        ("chi mot dong chu", "test_cly_a"),
    ]
    for ten, d in SAI_DONG:
        muc, loi = doc(d + "\n", vao + timedelta(hours=1))
        check("A dong sai (%s) -> 1 LOI, 0 muc" % ten, len(loi) == 1 and not muc and loi[0].startswith("dong 1:"),
              (muc, loi))
    for ten, d in (("ten khong khop bo nao", "test_khong_co | x | CT4e | 2026-10-26"),
                   ("ten la tieu de bo, khong phai file", "Bo A | x | CT4e | 2026-10-26")):
        muc, loi = doc(d + "\n", vao + timedelta(hours=1))
        check("A %s -> 0 muc, 0 LOI, 1 CANH BAO dong 1" % ten,
              not muc and not loi and len(LA) == 1 and LA[0].startswith("dong 1:"), (muc, loi, LA))
    muc, loi = doc("test_cly_a | x | CT4e | 2026-10-26\ntest_cly_a.py | y | CT4e | 2026-10-25\n", vao)
    check("A trung ten -> LOI dong 2, giu muc dong 1", len(loi) == 1 and "dong 2" in loi[0]
          and muc["test_cly_a"]["ngay"] == "2026-10-26", (muc, loi))
    muc, loi = doc("# chu thich | a | b | c\n\n   \n  # thut le\ntest_cly_b | x | CT4e | 2026-10-25\n", vao)
    check("A dong trong / # bo qua; bo co doi so (--x) van khop theo file", list(muc) == ["test_cly_b"] and not loi,
          (muc, loi))
    muc, loi, la = ra.doc_cach_ly(os.path.join(tmp, "khong_co.txt"), UNIT_GIA, vao)
    check("A thieu file -> khong cach ly, khong loi", muc == {} and loi == [] and la == [], (muc, loi, la))

    # ---------------------------------------------------------------- B
    vet = os.path.join(tmp, "vet_b_da_chay")
    a_py = os.path.join(tmp, "test_cly_a.py")
    b_py = os.path.join(tmp, "test_cly_b.py")
    with open(a_py, "w", encoding="utf-8") as fh:
        fh.write('print("DAT — 0 loi")\n')

    def viet_b(xanh):
        with open(b_py, "w", encoding="utf-8") as fh:
            fh.write("open(%r, 'w').write('x')\n" % vet
                     + ('print("DAT — 0 loi")\n' if xanh else 'print("SAI  ca gia")\nprint("HONG — 1 loi")\n'
                                                             'raise SystemExit(1)\n'))

    def chay(noi_dung_cl, xanh_b=False):
        viet_b(xanh_b)
        if os.path.exists(vet):
            os.remove(vet)
        if noi_dung_cl is None:
            if os.path.exists(f):
                os.remove(f)
        else:
            with open(f, "w", encoding="utf-8") as fh:
                fh.write(noi_dung_cl)
        old = (ra.UNIT, ra._sun_test_containers, ra._don_container_cu, ra.CACH_LY_FILE, sys.argv)
        buf = io.StringIO()
        try:
            ra.UNIT = [("Bo A", [a_py], ""), ("Bo B", [b_py], "")]
            ra._sun_test_containers = lambda: None
            ra._don_container_cu = lambda: []
            ra.CACH_LY_FILE = f
            sys.argv = ["run_all.py", "--song-song-thuan", "1"]
            with contextlib.redirect_stdout(buf):
                rc = ra.main()
        finally:
            ra.UNIT, ra._sun_test_containers, ra._don_container_cu, ra.CACH_LY_FILE, sys.argv = old
        out = buf.getvalue()
        bang = out.split("TONG HOP", 1)[-1].split("\nCACH LY:", 1)[0]
        muc_cl = out.split("\nCACH LY:", 1)[-1] if "\nCACH LY:" in out else ""
        return rc, out, bang, muc_cl

    hom_nay = datetime.now(VN).strftime("%Y-%m-%d")
    rc, out, bang, cl = chay(None)
    check("B1 khong cach ly: bo do -> ma 1, 'HONG  Bo B' o bang chinh", rc == 1 and "HONG  Bo B" in bang, out[-600:])
    check("B1 dong dem CACH LY: 0 bo luon in", "CACH LY: 0 bo" in out, out[-400:])

    rc, out, bang, cl = chay("test_cly_b | do san nen | CT4e-b | %s\n" % hom_nay)
    check("B2 cach ly hom nay: ma 0, TAT CA DAT", rc == 0 and out.rstrip().endswith("TAT CA DAT"), out[-600:])
    check("B2 bo cach ly VAN CHAY (file dau vet co)", os.path.exists(vet))
    check("B2 bo cach ly khong o bang chinh", "Bo B" not in bang, bang)
    check("B2 bo cach ly in o muc CACH LY: HONG + ly do + ma + ngay vao",
          "CACH LY: 1 bo" in out and "HONG  Bo B" in cl and "do san nen" in cl and "CT4e-b" in cl
          and ("vao " + hom_nay) in cl, cl)
    check("B2 dong SAI cua bo cach ly van in (khong giau loi)", "SAI  ca gia" in out, out[-800:])

    cu = (datetime.now(VN) - timedelta(days=4)).strftime("%Y-%m-%d")
    rc, out, bang, cl = chay("test_cly_b | do san nen | CT4e-b | %s\n" % cu)
    check("B3 qua 72 gio: ma 1, bo do lai o bang chinh", rc == 1 and "HONG  Bo B" in bang, out[-600:])
    check("B3 muc CACH LY ghi HET HAN, TINH DO", "HET HAN, TINH DO" in cl and "1 het han" in out, cl)
    check("B3 bo het han van chay", os.path.exists(vet))

    rc, out, bang, cl = chay("test_cly_b | do san nen | 2026-10-26\n", xanh_b=True)
    check("B4 dong sai dinh dang: ma 1 du moi bo xanh", rc == 1, out[-600:])
    check("B4 in LOI cach_ly.txt kem so dong", "LOI cach_ly.txt dong 1:" in out, out[-600:])

    rc, out, bang, cl = chay("test_cly_b | do san nen | CT4e-b | %s\n" % hom_nay, xanh_b=True)
    check("B5 bo cach ly xanh: ma 0, nhac go khoi cach_ly.txt", rc == 0 and "go khoi cach_ly.txt" in cl, cl)

    muc, loi, la = ra.doc_cach_ly()
    # Muc het han da tinh do ngay trong run_all (B3) -> khong kiem lai o day (mot loi, mot cho do)
    check("B6 tests/cach_ly.txt that doc khong LOI, moi dong khop mot bo dang ky", not loi and not la, (loi, la))

    rc, out, bang, cl = chay("test_that_khong_trong_unit_gia | do | CT4e | %s\n" % hom_nay, xanh_b=True)
    check("B7 ten khong co trong UNIT: ma 0, TAT CA DAT, in CANH BAO (khong LOI)",
          rc == 0 and out.rstrip().endswith("TAT CA DAT") and "CANH BAO cach_ly.txt dong 1:" in out
          and "LOI cach_ly.txt" not in out, out[-600:])
    rc, out, bang, cl = chay("test_that_khong_trong_unit_gia | do | CT4e | %s\n" % hom_nay)
    check("B7 ... va bo do van tinh do (dong la khong cach ly gi)", rc == 1 and "HONG  Bo B" in bang, out[-600:])
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
sys.exit(1 if fails else 0)
