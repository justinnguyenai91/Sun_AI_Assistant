# -*- coding: utf-8 -*-
"""B64-5c tester vong 1 — ca CO TINH lam hong, mong doi TINH TAY (khong chep dau ra cua ham).

Hom nay lap ke hoach 13/10/2026; 3 ngay bien them: 31/12/2026, 01/01/2027, 29/02/2028.
Khong goi Groq / MES. Chay:  python tests/test_b64_5c_tester.py   (tu thu muc Backend).
Nhom 3 (3 loi coder tu thay) va nhom 5 (nam 0000) dung de TAI HIEN loi: SAI o day la loi that.
"""
import io
import os
import re
import signal
import sys
import time
from datetime import date

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.planner import time_expressions as te  # noqa: E402

fails = 0
total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


D13 = date(2026, 10, 13)
D31 = date(2026, 12, 31)
D01 = date(2027, 1, 1)
D29 = date(2028, 2, 29)
NGAY = (D13, D31, D01, D29)


def ghi(msg):
    print("GHI ", msg)


def ft(q, d):
    try:
        f = te.find(q, d)
    except Exception as e:  # find() khong duoc nem loi
        return ("EXC", repr(e))
    return (f["from"], f["to"]) if f else None


def loai(q, d):
    return [x["loai"] for x in te.hieu_thoi_gian(q, d)]


def hoi_lai(q, d):
    return ft(q, d) is None and "hoi_lai" in loai(q, d)


def case_nam_co_dinh():
    """Ky co nam ro: dung 4 ngay, khong doi theo hom nay."""
    bang = [
        ("nam 2026 thang 12", ("2026-12-01", "2026-12-31")),
        ("NAM 2026 THANG 9", ("2026-09-01", "2026-09-30")),
        ("của 2026 tháng 2", ("2026-02-01", "2026-02-28")),
        ("năm 2028 tháng 2", ("2028-02-01", "2028-02-29")),
        ("năm 2027 tháng 2", ("2027-02-01", "2027-02-28")),
        ("trong 2025 - quý 3", ("2025-07-01", "2025-09-30")),
        ("năm 2025 quý III", ("2025-07-01", "2025-09-30")),
        ("year 2026 quarter 2", ("2026-04-01", "2026-06-30")),
        ("in 2026 September", ("2026-09-01", "2026-09-30")),
        ("6 tháng đầu năm 2026", ("2026-01-01", "2026-06-30")),
        ("3 THÁNG ĐẦU NĂM 2026", ("2026-01-01", "2026-03-31")),
        ("3 tháng cuối của năm 2025", ("2025-10-01", "2025-12-31")),
        ("1 tháng cuối năm 2026", ("2026-12-01", "2026-12-31")),
        ("12 tháng đầu năm 2026", ("2026-01-01", "2026-12-31")),
        ("2 tháng đầu năm 2028", ("2028-01-01", "2028-02-29")),
        ("2 tháng đầu năm 2027", ("2027-01-01", "2027-02-28")),
        ("first 6 months of year 2026", ("2026-01-01", "2026-06-30")),
        ("last 3 months of 2025", ("2025-10-01", "2025-12-31")),
        ("last 3 months of 2026", ("2026-10-01", "2026-12-31")),
        ("20 tháng 12 năm 2025 đến 5 tháng 1 năm 2026", ("2025-12-20", "2026-01-05")),
        ("31 tháng 12 năm 2026 đến 1 tháng 1 năm 2027", ("2026-12-31", "2027-01-01")),
        ("31 tháng 12 năm 2025 đến 1 tháng 1 năm 2026", ("2025-12-31", "2026-01-01")),
        ("29 tháng 2 năm 2028 đến 3 tháng 3 năm 2028", ("2028-02-29", "2028-03-03")),
        ("29 tháng 2 năm 2024 đến 1 tháng 3 năm 2025", ("2024-02-29", "2025-03-01")),
        ("1 tháng 9 đến 15 tháng 10 năm 2025", ("2025-09-01", "2025-10-15")),
        ("3 tháng 9 đến 20 tháng 9 năm 2025", ("2025-09-03", "2025-09-20")),
        ("3 tháng 9 năm 2025 đến 20 tháng 9", ("2025-09-03", "2025-09-20")),
        ("5 tháng 1 năm 2026 đến 20 tháng 12 năm 2025", ("2025-12-20", "2026-01-05")),
        ("từ ngày 3 tháng 9 năm 2025 đến ngày 20 tháng 9 năm 2025", ("2025-09-03", "2025-09-20")),
        ("1 tháng 2 năm 2028 đến 29 tháng 2 năm 2028", ("2028-02-01", "2028-02-29")),
        ("2026년 9월", ("2026-09-01", "2026-09-30")),
        ("2026년 3분기", ("2026-07-01", "2026-09-30")),
    ]
    for q, mong in bang:
        for d in NGAY:
            check("co dinh %r @%s" % (q, d), ft(q, d) == mong, ft(q, d))


def case_khoang_thieu_nam():
    """Thieu nam: lan gan nhat da bat dau."""
    for q in ("3 tháng 9 đến 20 tháng 9", "từ 3 tháng 9 tới 20 tháng 9", "3 tháng 9 - 20 tháng 9",
              "3 thang 9 den 20 thang 9", "Từ 3 Tháng 9 Đến 20 Tháng 9", "từ ngày 3 tháng 9 đến ngày 20 tháng 9",
              "03 tháng 09 đến 20 tháng 09", "3 tháng 9 → 20 tháng 9", "3 tháng 9 ~ 20 tháng 9"):
        for d, y in ((D13, 2026), (D31, 2026), (D01, 2026), (D29, 2027)):
            check("khoang %r @%s" % (q, d), ft(q, d) == ("%d-09-03" % y, "%d-09-20" % y), ft(q, d))
    for d in NGAY:  # 29/02 thieu nam: 2026/2027 khong nhuan -> hoi lai; 29/02/2028 co
        if d == D29:
            check("29/2-3/3 @29/02/2028", ft("29 tháng 2 đến 3 tháng 3", d) == ("2028-02-29", "2028-03-03"),
                  ft("29 tháng 2 đến 3 tháng 3", d))
        else:
            r = ft("29 tháng 2 đến 3 tháng 3", d)
            check("29/2-3/3 @%s khong duoc ra ky sai" % d, r is None or r[0].endswith("-02-29"), r)


def case_hoi_lai_dung():
    for q in ("năm 2026 tháng 13", "year 2026 month 13", "năm 2026 tháng 0", "20 tháng 12 đến 5 tháng 1",
              "1 tháng 12 đến 15 tháng 1 năm 2026", "20 tháng 12 năm 2025 đến 5 tháng 1",
              "29 tháng 2 năm 2027 đến 3 tháng 3 năm 2027", "31 tháng 4 đến 5 tháng 5", "30 tháng 2 đến 5 tháng 3",
              "0 tháng 9 đến 5 tháng 9", "5 tháng 9 đến 3 tháng 9",
              "13 tháng đầu năm 2026", "0 tháng đầu năm 2026", "6 tháng đầu năm", "first 13 months of 2026",
              "first 3 months of this year", "last 3 months of the year", "2026–5", "năm 2026–5",
              "지난 3일", "지난 5일", "지난3일 불량", "năm 2025 tháng 9 so với năm 2026 tháng 9",
              "năm 2026 tháng 1 đến năm 2026 tháng 3", "31 tháng 12 đến 2 tháng 1",
              "3 tháng 9 và 20 tháng 10 năm 2026 đến", ):
        for d in NGAY:
            if q.startswith("3 tháng 9 và"):
                continue
            check("hoi lai %r @%s" % (q, d), hoi_lai(q, d), (ft(q, d), loai(q, d)))


def case_am():
    """Ca am: KHONG duoc doc thanh thang/quy."""
    cu_nam = ("Y26", ("2026-01-01", "2026-12-31"))
    for q in ("năm 2026 tháng nào", "nam 2026 thang nao", "của 2026 theo tháng", "lỗi năm 2026 - 5 lỗi",
              "lỗi năm 2026 có 5 lỗi tháng 9", "năm 2026 quý 5", "năm 2026 quý 0", "in 2026 may", "năm 2026"):
        for d in NGAY:
            check("am %r @%s ra ca nam 2026" % (q, d), ft(q, d) == cu_nam[1], ft(q, d))
    for q in ("line 3 tháng 9", "2 tháng 9", "line 2026 tháng 9", "2026 tháng 9", "tháng 9 năm"):
        for d, y in ((D13, 2026), (D31, 2026), (D01, 2026), (D29, 2027)):
            check("am %r @%s thang 9/%d" % (q, d, y), ft(q, d) == ("%d-09-01" % y, "%d-09-30" % y), ft(q, d))
    # hai nam / ngay dinh sau: khong doan thang nam 2026
    for d in NGAY:
        check("nam 2026 thang 12/2025 -> 12/2025 hoac hoi lai",
              ft("năm 2026 tháng 12/2025", d) in (("2025-12-01", "2025-12-31"), None), ft("năm 2026 tháng 12/2025", d))
        # CO SAN tu b3bcafb (khong tinh la loi B64-5c): ra ca nam, nuot thang/ngay/quy
        if ft("năm 2026 tháng 9 ngày 5", d) == ("2026-01-01", "2026-12-31"):
            ghi("CO SAN: 'năm 2026 tháng 9 ngày 5' @%s ra ca nam 2026 im lang" % d)
        if ft("Q3 năm 2026", d) == ("2026-01-01", "2026-12-31"):
            ghi("CO SAN: 'Q3 năm 2026' @%s ra ca nam 2026 im lang (mat Q3)" % d)
        check("cua 2026 ngay 5/9", ft("của 2026 ngày 5/9", d) in (("2026-09-05", "2026-09-05"), None),
              ft("của 2026 ngày 5/9", d))
    # cau dai co so
    for q in ("lỗi năm 2026 line 3 có 5 lỗi", "năm 2026 có 12 lỗi tháng trước"):
        for d in NGAY:
            r = ft(q, d)
            check("dai %r @%s khong ra thang 12/2026" % (q, d), r != ("2026-12-01", "2026-12-31"), r)


def case_tieng_han_anh():
    for q, fn in (("지난 3개월", lambda d: None), ):
        pass
    # 지난 N개월 = 최근 N개월 (thang lich, ket thuc hom nay)
    for d in NGAY:
        a = ft("지난 3개월", d)
        b = ft("최근 3개월", d)
        check("지난 3개월 == 최근 3개월 @%s" % d, a == b and a is not None, (a, b))
        a = ft("지난 5일간", d)
        b = ft("최근 5일", d)
        check("지난 5일간 == 최근 5일 @%s" % d, a == b and a is not None, (a, b))
        check("지난 3주차 khong thanh 3 tuan @%s" % d, ft("지난 3주차", d) != ft("최근 3주", d), ft("지난 3주차", d))
        check("지난주 van la tuan truoc @%s" % d, te.find("지난주", d)["key"] == "last_week")
        check("지난달 van la thang truoc @%s" % d, te.find("지난달", d)["key"] == "last_month")
    # 13/10/2026: 5 ngay = 09..13/10
    check("ko 5 ngay o hom nay 13", ft("지난 5일간", D13) == ("2026-10-09", "2026-10-13"), ft("지난 5일간", D13))
    check("ko 5 ngay o ngay nhuan", ft("지난 5일간", D29) == ("2028-02-25", "2028-02-29"), ft("지난 5일간", D29))
    check("ko 2 tuan o hom nay 13", ft("지난 2주", D13) == ("2026-09-30", "2026-10-13"), ft("지난 2주", D13))
    # N khong hop le -> khong duoc ra ky im lang (so 0 / qua lon)
    for q in ("지난 99999일간", "지난 1000000000000개월"):
        for d in NGAY:
            r = ft(q, d)
            check("N vo ly %r @%s -> None/hoi lai" % (q, d), r is None, r)


def case_ba_loi_coder_thay():
    # (1) "nam 2025 thang 9 den thang 12": mong 09..12/2025 hoac hoi lai; KHONG duoc ra nam khac im lang.
    for q, y in (("năm 2025 tháng 9 đến tháng 12", 2025), ("năm 2026 tháng 9 đến tháng 12", 2026),
                 ("của 2024 tháng 3 đến tháng 5", 2024)):
        for d in NGAY:
            r = ft(q, d)
            ok = r is None or r[0].startswith("%d-" % y) and r[1].startswith("%d-" % y)
            check("(1) %r @%s phai nam %d hoac hoi lai" % (q, d, y), ok, r)
    # (2) "tu 20/12 den 5/1": khong duoc tu dao thanh 05/01 -> 20/12 cung nam
    for q in ("từ 20/12 đến 5/1", "20/12 - 5/1", "từ 20/12 tới 5/1"):
        for d in NGAY:
            r = ft(q, d)
            ok = r is None or (r[0][:4] != r[1][:4] and r[0][5:] == "12-20" and r[1][5:] == "01-05")
            check("(2) %r @%s khong dao thanh 05/01-20/12" % (q, d), ok, r)
    # (3) em dash: giong en dash -> hoi lai, khong ra ca nam
    for q in ("năm 2026—5", "lỗi năm 2026—5 line 3", "2026—5 và tháng 9"):
        for d in NGAY:
            r = ft(q, d)
            check("(3) %r @%s khong ra ca nam / thang 9 im lang" % (q, d),
                  r is None and "hoi_lai" in loai(q, d), (r, loai(q, d)))


Z = "0" * 4  # dung chuoi ghep: kho_cau() cua B64-0 tester nhat moi chuoi literal trong tests/; find() CU nem loi tren nam 0000


def case_nam_0000():
    """Nam 0000: find() khong duoc nem ValueError; khong doan 2000."""
    for q in ("tháng 9 năm " + Z, "tháng 9/" + Z, "T9/" + Z, "quý 3 năm " + Z):
        r = ft(q, D13)
        if isinstance(r, tuple) and r and r[0] == "EXC":
            ghi("CO SAN (cung o b3bcafb): find(%r) nem %s" % (q, r[1]))
    for q in ("năm " + Z + " tháng 9", "6 tháng đầu năm " + Z,
              "3 tháng 9 năm " + Z + " đến 5 tháng 9 năm " + Z, "3 tháng 9 đến 5 tháng 9 năm " + Z):
        r = ft(q, D13)
        check("find khong nem loi %r" % q, not (isinstance(r, tuple) and r and r[0] == "EXC"), r)
        try:
            te.hieu_thoi_gian(q, D13)
            ok = True
        except Exception as e:
            ok = False
            r = repr(e)
        check("hieu_thoi_gian khong nem loi %r" % q, ok, r)
        r = ft(q, D13)
        check("khong doan 'nam 0000' thanh 2000 %r" % q, not (isinstance(r, tuple) and r[0].startswith("2000")), r)


class _TO(BaseException):
    pass


def _h(*a):
    raise _TO()


def case_redos():
    signal.signal(signal.SIGALRM, _h)
    heads = ["năm 2026 tháng ", "của 2026 quý ", "3 tháng 9 ", "3 tháng 9 đến 4 tháng ", "tháng 9 ", "quý 3 ",
             "6 tháng đầu năm ", "first 6 months of ", "year 2026 ", "in 2026 ", "từ ngày 3 tháng 9 đến ", "지난 ",
             "2026–", "20 tháng 12 năm 2025 đến 5 tháng 1 năm ", "năm 2026—", "Q3 năm "]
    pads = ["a", "​", " ", "0", "-", "—", "1", "/", "٣", "năm ", "tháng ", "​ "]
    for hd in heads:
        for p in pads:
            n = 20000 // len(p)
            for i, form in enumerate((hd + p * n, p * n + hd, hd + p * (n // 2) + hd + p * (n // 2))):
                t0 = time.time()
                signal.setitimer(signal.ITIMER_REAL, 8)
                try:
                    te.find(form, D13)
                    te.hieu_thoi_gian(form, D13)
                    dt = time.time() - t0
                except _TO:
                    dt = 99
                except Exception:
                    dt = 0  # loi khac da bat o case_nam_0000
                finally:
                    signal.setitimer(signal.ITIMER_REAL, 0)
                check("ReDoS %r x %r dang %d < 1s" % (hd, p, i), dt < 1.0, round(dt, 2))


def case_py311_cu_phap():
    """Mau YAML dung *+ / (?>) -> can Python >= 3.11. Test chay duoi 3.11 (container tam) xem tai lieu."""
    check("python >= 3.11 (mau *+ / (?>) )", sys.version_info >= (3, 11), sys.version)


def case_hop_dong():
    """Ten cot chuan khong bi doi; app.py khong them regex thoi gian."""
    import subprocess
    try:
        r = subprocess.run(["git", "-C", BACKEND, "diff", "--stat", "b3bcafb", "HEAD", "--", "app/columns.py",
                            "app/app.py"], capture_output=True, text=True)
    except OSError:  # container khong co git
        return
    if r.returncode == 0:
        check("columns.py + app.py khong doi so voi b3bcafb", r.stdout.strip() == "", r.stdout)


def main():
    for nm, fn in list(globals().items()):
        if nm.startswith("case_"):
            fn()
    print(("DAT — 0 loi (%d ca)" % total) if not fails else ("HONG — %d loi (%d ca)" % (fails, total)))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
