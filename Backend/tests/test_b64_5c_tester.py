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
# CT4e: nguong thoi gian do bang CPU cua chinh tien trinh (process_time): ReDoS/hieu nang la ton CPU; dong ho tuong
# cham theo tai may (tang 1 song song) -> do gia. Ngu/doi khong tinh, vong lap backtrack van tinh du.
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
              "13 tháng đầu năm 2026", "0 tháng đầu năm 2026", "first 13 months of 2026",
              "last 3 months of the year", "2026–5", "năm 2026–5",
              "지난 3일", "지난 5일", "지난3일 불량", "năm 2025 tháng 9 so với năm 2026 tháng 9",
              "năm 2026 tháng 1 đến năm 2026 tháng 3", "31 tháng 12 đến 2 tháng 1",
              "3 tháng 9 và 20 tháng 10 năm 2026 đến", ):
        for d in NGAY:
            if q.startswith("3 tháng 9 và"):
                continue
            check("hoi lai %r @%s" % (q, d), hoi_lai(q, d), (ft(q, d), loai(q, d)))
    # B65-8 L1 vong 2 (dieu phoi 17/10): "this year" la nam RO (tuong doi) -> tinh, khong hoi lai nua.
    # "of the year" (nam nao?) van hoi lai o tren.
    for d in NGAY:
        check("first 3 months of this year @%s" % d,
              ft("first 3 months of this year", d) == ("%d-01-01" % d.year, "%d-03-31" % d.year),
              ft("first 3 months of this year", d))


def case_am():
    """Ca am: KHONG duoc doc thanh thang/quy."""
    cu_nam = ("Y26", ("2026-01-01", "2026-12-31"))
    for q in ("năm 2026 tháng nào", "nam 2026 thang nao", "của 2026 theo tháng", "lỗi năm 2026 - 5 lỗi",
              "lỗi năm 2026 có 5 lỗi tháng 9", "in 2026 may", "năm 2026"):
        for d in NGAY:
            check("am %r @%s ra ca nam 2026" % (q, d), ft(q, d) == cu_nam[1], ft(q, d))
    # B65-8 (planner L1): "quy 5"/"quy 0" khong ton tai -> hoi lai, khong lang le lay ca nam 2026
    for q in ("năm 2026 quý 5", "năm 2026 quý 0"):
        for d in NGAY:
            check("am %r @%s hoi lai" % (q, d), ft(q, d) is None and "hoi_lai" in [x["loai"] for x in te.hieu_thoi_gian(q, d)],
                  ft(q, d))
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
                t0 = time.process_time()
                signal.setitimer(signal.ITIMER_REAL, 8)
                try:
                    te.find(form, D13)
                    te.hieu_thoi_gian(form, D13)
                    dt = time.process_time() - t0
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
        r = subprocess.run(["git", "-C", BACKEND, "diff", "--stat", "b3bcafb", "HEAD", "--", "app/columns.py"],
                           capture_output=True, text=True)
        # B65-1 (luot 2) sua app.py hop le (_tom_tat_du_phong) -> so ca file bao do gia. Kiem dung y bang diff app.py.
        r2 = subprocess.run(["git", "-C", BACKEND, "diff", "-U0", "b3bcafb", "HEAD", "--", "app/app.py"],
                            capture_output=True, text=True)
    except OSError:  # container khong co git
        return
    if r.returncode == 0 and r.stdout.strip():
        # B65-2 sua hop le THAN columns._num (dung chung chi_so.so) + import chi_so. Y goc giu: ten cot chuan
        # (ALIASES) va ham khac khong doi -> so AST sau khi bo hai nut do.
        import ast

        def _bo_num(src):
            # BAI56 v5 (tester sua): columns.py nay con la bang nhan duy nhat (them NHAN, nhan()...). Y goc: ALIASES va
            # moi ham co o ban goc (tru _num) khong doi -> chi giu cac nut do de so AST
            out = {}
            for n in ast.parse(src).body:
                if isinstance(n, ast.FunctionDef) and n.name != "_num":
                    out[n.name] = ast.dump(n)
                elif isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name) and n.target.id == "ALIASES":
                    out["ALIASES"] = ast.dump(n)
            return out
        g = subprocess.run(["git", "-C", BACKEND, "show", "b3bcafb:Backend/app/columns.py"],
                           capture_output=True, text=True)
        with open(os.path.join(BACKEND, "app", "columns.py"), encoding="utf-8") as fh:
            nay = fh.read()
        check("columns.py khong doi so voi b3bcafb ngoai than _num (B65-2)",
              g.returncode == 0 and all(_bo_num(nay).get(k) == v for k, v in _bo_num(g.stdout).items()) and "ALIASES" in _bo_num(g.stdout), r.stdout)
    elif r.returncode == 0:
        check("columns.py khong doi so voi b3bcafb", True)
    if r2.returncode == 0:
        # B65-4: app.py duoc sua vi dinh tuyen (khong phai thoi gian) -> dong regex THEM vao app.py khong duoc
        # chua tu chi thoi gian (thoi gian chi doc o thoi_gian / hieu_thoi_gian)
        them = [ln[1:] for ln in r2.stdout.splitlines() if ln.startswith("+") and not ln.startswith("+++")]
        rx = [ln for ln in them if re.search(r"""re\.(compile|search|match|fullmatch|findall|finditer|sub)\(|^\s*r["']""", ln)]
        # t1fix 21/10: ban cu bat tien to tran ("th[a" khop 'doi thanh'/'that', "quy" khop 'quyet', "주" khop
        # '해 주세요' = "lam giup") -> regex dinh tuyen lenh cua B81-B84 bi bao nham. Gio doi ca TU tron
        # (thang/nam/tuan/ngay/quy/hom, viet thuong hoac lop ky tu [aá]), van bat thoi gian that.
        tg = re.compile(r"th\[?[aá]+\]?ng|\bn\[?[aă]+\]?m\b|tu\[?[aầ]+\]?n\b|ng\[?[aà]+\]?y|\bqu\[?[yý]+\]?(?![a-z])|"
                        r"h\[?[oô]+\]?m\b|\\d\{4\}|month|year|week|"
                        r"월|년|주(?!세요|십시오)")
        check("app.py khong them regex thoi gian so voi b3bcafb", not [ln for ln in rx if tg.search(ln)],
              [ln for ln in rx if tg.search(ln)])


def case_vong2():
    """Vong 2 (tester): nhat quan khoang nguoc, 81 chuoi moi, ranh gioi 31/12-01/01."""
    # khoang nguoc cung nam: tu dao im lang la sai ky -> hoi lai (nhat quan voi 'tu 20/9 den 3/9')
    for q in ("20 tháng 9 năm 2026 đến 3 tháng 9 năm 2026", "từ 20/9/2026 đến 3/9/2026",
              "from 20 September " + "2026 to 3 September 2026", "từ ngày 20 tháng 9 năm 2025 đến ngày 3 tháng 9 năm 2025"):
        for d in NGAY:
            check("nguoc cung nam hoi lai %r @%s" % (q, d), hoi_lai(q, d), (ft(q, d), loai(q, d)))
    for d in NGAY:  # quyet dinh dieu phoi 14/10: ghi du nam hai dau, dau > cuoi -> hoi_lai ke ca khac nam
        check("nguoc du 2 nam hoi_lai (quyet dinh dieu phoi 14/10) @%s" % d,
              hoi_lai("5 tháng 1 năm 2026 đến 20 tháng 12 năm 2025", d), (ft("5 tháng 1 năm 2026 đến 20 tháng 12 năm 2025", d),))
        r = ft("năm 2026 quý 3 đến quý 4", d)
        if r and r != ("2026-07-01", "2026-12-31"):
            ghi("CO SAN: 'năm 2026 quý 3 đến quý 4' @%s -> %s (mat Q4, im lang)" % (d, r))
        r = ft("20/9/2026 - 3/9/2026", d)
        if r and r[0] == r[1]:
            ghi("CO SAN: '20/9/2026 - 3/9/2026' @%s -> 1 ngay %s (mat dau cuoi)" % (d, r[0]))
    # ranh gioi nam
    for d in NGAY:
        check("31/12-01/01 co nam @%s" % d,
              ft("31 tháng 12 năm 2025 đến 1 tháng 1 năm 2026", d) == ("2025-12-31", "2026-01-01"))
        check("31/12/2026-01/01/2027 @%s" % d, ft("từ 31/12/2026 đến 01/01/2027", d) == ("2026-12-31", "2027-01-01"))
        r = ft("từ 31/12 đến 01/01", d)
        check("31/12-01/01 thieu nam vat nam @%s" % d, r is not None and r[0][5:] == "12-31" and r[1][5:] == "01-01"
              and int(r[1][:4]) == int(r[0][:4]) + 1 and r[1] <= d.isoformat(), r)
        check("29/2/2028-1/3/2028 @%s" % d, ft("29 tháng 2 năm 2028 đến 1 tháng 3 năm 2028", d) == ("2028-02-29", "2028-03-01"))
        check("29/2/2027 khong ton tai @%s" % d, hoi_lai("29 tháng 2 năm 2027 đến 1 tháng 3 năm 2027", d))
        check("nam nhuan 2028 thang 2 @%s" % d, ft("năm 2028 tháng 2", d) == ("2028-02-01", "2028-02-29"))
        check("nam 2027 thang 2 @%s" % d, ft("năm 2027 tháng 2", d) == ("2027-02-01", "2027-02-28"))
        check("2 thang dau 2027 @%s" % d, ft("2 tháng đầu năm 2027", d) == ("2027-01-01", "2027-02-28"))
        check("3 thang cuoi 2025 @%s" % d, ft("3 tháng cuối của năm 2025", d) == ("2025-10-01", "2025-12-31"))
        check("Q3 nam 2026 @%s" % d, ft("Q3 năm 2026", d) == ("2026-07-01", "2026-09-30"))
        check("LQ3 khong phai quy @%s" % d, ft("LQ3 năm 2026", d) in (("2026-01-01", "2026-12-31"), None), ft("LQ3 năm 2026", d))
        check("nam 2026 thang 9 ngay 5 @%s" % d, ft("năm 2026 tháng 9 ngày 5", d) == ("2026-09-05", "2026-09-05"))
        for q in ("năm 2026 tháng 9 ngày 31", "năm 2026 tháng 2 ngày 29", "31 September to 5 October",
                  "từ 20/9 đến 3/9", "năm 2026 tháng 12 đến tháng 1", "năm 2025 tháng 9 đến tháng 12 năm 2026",
                  "2026—5", "năm 2026—5", "năm 2026−5", "năm 2026―5"):
            check("hoi lai %r @%s" % (q, d), hoi_lai(q, d), (ft(q, d), loai(q, d)))
        check("nam truoc khoang 2025 @%s" % d, ft("năm 2025 tháng 9 đến tháng 12", d) == ("2025-09-01", "2025-12-31"))
    # nam la: khong nem, khong im lang
    for q in ("tháng 9 năm " + Z, "tháng 9/" + Z, "T9/" + Z, "quý 3 năm " + Z, "năm " + Z + " tháng 9",
              "3 tháng 9 đến 5 tháng 9 năm " + Z, "3 tháng 9 đến 5 tháng 9 năm 1000", "3 tháng 9 đến 5 tháng 9 năm 9999"):
        for d in NGAY:
            check("nam la hoi lai %r @%s" % (q, d), hoi_lai(q, d), (ft(q, d), loai(q, d)))
    for q in ("tháng 9 năm 1000", "tháng 12/9999", "quý 3 năm 9999"):  # lech coder: doc nhu cu, khong duoc nem
        for d in NGAY:
            r = ft(q, d)
            check("nam 1000/9999 khong nem %r @%s" % (q, d), not (r and r[0] == "EXC"), r)
            if r and r[0] != "EXC" and d == D13:
                ghi("nam 1000/9999 doc nhu cu: %r -> %s" % (q, r))
    # am sau vong 2
    for q, kq in (("năm 2026 tháng nào", ("2026-01-01", "2026-12-31")), ("lỗi năm 2026 - 5 lỗi", ("2026-01-01", "2026-12-31")),
                  ("line 3 tháng 9 lỗi năm 2026 - 5 lỗi", ("2026-01-01", "2026-12-31"))):  # B65-8: bo "năm 2026 quý 5" (nay hoi lai)
        for d in NGAY:
            check("am v2 %r @%s" % (q, d), ft(q, d) == kq, ft(q, d))
    # 1 thang/ngay nho le sau 'tu': 'tu 3 thang 9 toi 20 thang 9' phai thanh khoang
    for d, y in ((D13, 2026), (D31, 2026), (D01, 2026), (D29, 2027)):
        check("khoang tren @%s" % d, ft("TỪ 3 THÁNG 9 ĐẾN 20 THÁNG 9", d) == ("%d-09-03" % y, "%d-09-20" % y))
        check("khoang zwsp @%s" % d, ft("3\u200b tháng 9\u200b đến\u200b 20 tháng\xa09", d) == ("%d-09-03" % y, "%d-09-20" % y))
    # ReDoS mau moi
    for dau in ("năm 2026 tháng 9 đến", "3 tháng 9 đến", "September", "Q3 năm", "của 2024 tháng 3 -", "2026—"):
        for dem in (" ", "\u200b", "\xa0", "\t", "9", ","):
            q = dau + dem * 20000
            t0 = time.process_time()
            try:
                te.find(q, D13)
                te.hieu_thoi_gian(q, D13)
            except Exception as e:
                check("redos2 exc %r" % dau, False, repr(e))
            check("redos2 %r x %r < 0.5s" % (dau, dem), time.process_time() - t0 < 0.5, round(time.process_time() - t0, 2))


def case_vong3():
    # 1) D/M/YYYY khong can 'tu'
    for d in NGAY:
        for sep in (" đến ", " - ", "-", " -> ", "->", " ~ ", "~", " tới ", " – "):
            r = ft("3/9/2026" + sep + "20/9/2026", d)
            check("dmy khong tu sep=%r @%s" % (sep, d), r == ("2026-09-03", "2026-09-20"), r)
        check("dmy 31/12-01/01 @%s" % d, ft("31/12/2026-01/01/2027", d) == ("2026-12-31", "2027-01-01"))
        check("dmy nhuan @%s" % d, ft("29/2/2028-1/3/2028", d) == ("2028-02-29", "2028-03-01"))
        check("dmy 29/2/2027 khong ton tai @%s" % d, hoi_lai("29/2/2027 - 1/3/2027", d), (ft("29/2/2027 - 1/3/2027", d),))
        for q in ("20/9/2026 - 3/9/2026", "20/9/2026 đến 3/9/2026", "20/12/2026-5/1/2026", "từ 20/12/2026 đến 5/1/2026",
                  "from 20/9/2026 to 3/9/2026", "from 20 September 2026 to 3 September 2026",
                  "20 tháng 9 năm 2026 đến 3 tháng 9 năm 2026", "5 tháng 1 năm 2026 đến 20 tháng 12 năm 2025",
                  "từ ngày 20 tháng 9 năm 2025 đến ngày 3 tháng 9 năm 2025", "20/12/2025 đến 5/1/2025"):
            check("nguoc du nam hoi_lai %r @%s" % (q, d), hoi_lai(q, d), (ft(q, d), loai(q, d)))
        # thieu nam van vat nam
        r = ft("từ 20/12 đến 5/1", d)
        check("thieu nam van vat @%s" % d, r is not None and r[0][5:] == "12-20" and r[1][5:] == "01-05"
              and int(r[1][:4]) == int(r[0][:4]) + 1, r)
        # am: so dang D/M/YYYY khong phai khoang
        for q in ("mã 3/9/2026-A", "PO 20/9/2026-001", "lô 01/01/2025-30", "3/9/2026 - 5 lỗi", "line 3/9/2026-5",
                  "3/9/2026-A", "SO 3/9/2026~7", "3/9/2026 -> 5 lỗi", "3/9/2026 - 20/9", "3/9/2026-20/13/2026",
                  "3/9/2026 đến 5 lỗi"):
            r = ft(q, d)
            check("am dmy khong thanh khoang %r @%s" % (q, d), r in (None, ("2026-09-03", "2026-09-03"), ("2026-01-01", "2026-01-01"),
                  ("2025-01-01", "2025-01-01"), ("2026-09-20", "2026-09-20")) or (r and r[0] == r[1]), r)
        check("am '3/9/2026-5' khong thanh khoang @%s" % d, (ft("3/9/2026-5", d) or ("", ""))[0] == (ft("3/9/2026-5", d) or ("", ""))[1])
        check("am 3/9/2026 - 20/9 khong khoang 2026-09-03..2026-09-20 sai nam @%s" % d,
              ft("3/9/2026 - 20/9", d) in (None, ("2026-09-03", "2026-09-20"), ("2026-09-03", "2026-09-03")), ft("3/9/2026 - 20/9", d))
    # 2) khoang quy sau nam
    for d in NGAY:
        r = ft("năm 2026 quý 3 đến quý 4", d)
        check("quy3-quy4 2026 @%s" % d, r == ("2026-07-01", "2026-12-31") or hoi_lai("năm 2026 quý 3 đến quý 4", d), r)
        check("quy3-quy4 cu the @%s" % d, r == ("2026-07-01", "2026-12-31"), r)
        check("quy1-quy2 -  @%s" % d, ft("của 2025 quý 1 - quý 2", d) == ("2025-01-01", "2025-06-30"))
        check("quy III-IV @%s" % d, ft("năm 2026 quý III đến IV", d) == ("2026-07-01", "2026-12-31"))
        for q in ("năm 2026 quý 4 đến quý 3", "năm 2026 quý 3 đến quý 4 năm 2027", "năm 2026 quý 3 đến quý 4/2025",
                  "năm 2026 quý 3 đến quý 5", "năm 2026 quý 0 đến quý 2", "năm 2026 quý 3 đến quý 3 năm 2025",
                  "năm 2026 quý 3 đến quý 9", "năm 2026 quý 3 đến"):
            r = ft(q, d)
            check("quy hoi_lai/an toan %r @%s" % (q, d), hoi_lai(q, d) or r == ("2026-07-01", "2026-09-30") or r == ("2026-01-01", "2026-12-31"),
                  (r, loai(q, d)))
        check("quy 4 den 3 hoi_lai @%s" % d, hoi_lai("năm 2026 quý 4 đến quý 3", d), (ft("năm 2026 quý 4 đến quý 3", d),))
        check("quy khac nam hoi_lai @%s" % d, hoi_lai("năm 2026 quý 3 đến quý 4 năm 2027", d) or hoi_lai("năm 2026 quý 3 đến quý 4/2025", d))
        check("quy khong lan sang 'quy 3 van mot quy' @%s" % d, ft("năm 2026 quý 3", d) == ("2026-07-01", "2026-09-30"))
        check("quy: 'lo quy 3 den quy 4 lo' am @%s" % d, ft("LQ3 đến LQ4 năm 2026", d) in (("2026-01-01", "2026-12-31"), None), ft("LQ3 đến LQ4 năm 2026", d))
    # 3) ReDoS vong 3
    for dau in ("3/9/2026 -", "3/9/2026 đến", "năm 2026 quý 3 đến", "năm 2026 quý", "của 2025 quý 1 -", "20/9/2026 - 3/"):
        for dem in (" ", "\u200b", "\xa0", "-", "9", "/", "~"):
            q = dau + dem * 20000
            t0 = time.process_time()
            try:
                te.find(q, D13)
                te.hieu_thoi_gian(q, D13)
            except Exception as e:
                check("redos3 exc %r" % dau, False, repr(e))
            check("redos3 %r x %r < 0.5s" % (dau, dem), time.process_time() - t0 < 0.5, round(time.process_time() - t0, 2))
    for q in ("3/9/2026 - " * 3000, "1/1/2025-" * 4000, "3/9/2026 đến 20/9/2026 " * 2000):
        t0 = time.process_time()
        te.find(q, D13)
        te.hieu_thoi_gian(q, D13)
        check("redos3 lap < 1.5s (tuyen tinh)", time.process_time() - t0 < 1.5, round(time.process_time() - t0, 2))


def case_vong4():
    H2 = ("2026-07-01", "2026-12-31")
    for d in NGAY:
        # 1) dang quy bat buoc
        for q in ("năm 2026 quý 3 đến q4", "năm 2026 quý 3 đến Q4", "Q3 đến Q4 năm 2026", "quý 3 đến quý 4 năm 2026",
                  "năm 2026 Q3 đến Q4", "Q3-Q4 2026", "quý 3 đến quý 4/2026", "Q3 to Q4 2026", "from Q3 to Q4 2026",
                  "Q3 through Q4 2026", "Q1 until Q2 2026".replace("Q1", "Q3").replace("Q2", "Q4"),
                  "QUY 3 DEN QUY 4 NAM 2026", "quy 3 den quy 4 nam 2026", "Q3 DEN Q4 NAM 2026"):
            check("quy khoang %r @%s" % (q, d), ft(q, d) == H2, (ft(q, d), loai(q, d)))
        for q in ("quý 4 đến quý 3 năm 2026", "Q4 đến Q3 năm 2026", "năm 2026 quý 4 đến q3", "Q4 to Q3 2026",
                  "from Q4 to Q3 2026", "QUY 4 DEN QUY 3 NAM 2026", "Q4-Q3 2026"):
            check("quy dao chieu hoi_lai %r @%s" % (q, d), hoi_lai(q, d), (ft(q, d), loai(q, d)))
        # 2) khong nam / quy khong ton tai: khong duoc ra ky im lang
        for q in ("Q3 đến Q4", "quý 3 đến quý 4", "Q3-Q4", "Q3 to Q4", "quy 3 den quy 4"):
            check("quy khoang khong nam hoi_lai %r @%s" % (q, d), hoi_lai(q, d), (ft(q, d), loai(q, d)))
        for q in ("năm 2026 quý 3 đến quý 5", "quý 3 đến quý 5 năm 2026", "năm 2026 quý 5 đến quý 6", "Q0 đến Q2 năm 2026",
                  "Q0 đến Q4 năm 2026", "năm 2026 Q0 đến Q2", "Q3 đến Q5 2026"):
            check("quy khong ton tai hoi_lai %r @%s" % (q, d), hoi_lai(q, d), (ft(q, d), loai(q, d)))
        check("Q5 to Q6 2026 khong ra ky @%s" % d, ft("Q5 to Q6 2026", d) is None, ft("Q5 to Q6 2026", d))
        # 3) bien the: khong duoc ra mot quy / ca nam im lang
        for q in ("2026년 3분기~4분기", "2026년 3분기 ~ 4분기", "2026년 3분기부터 4분기까지", "3rd quarter to 4th quarter 2026",
                  "third quarter to fourth quarter 2026", "from the 3rd quarter to the 4th quarter of 2026"):
            r = ft(q, d)
            check("bien the ngoai ngu khong im lang sai %r @%s" % (q, d), r in (H2, None), (r, loai(q, d)))
            ghi("vong4 %r @%s -> %s %s" % (q, d, r, loai(q, d))) if d == D13 else None
        for q in ("2026년 4분기~3분기", "Q4 2026 to Q3 2026", "Q4 2026 đến Q3 2026", "Q3 2026 đến Q4 2025"):
            check("vat nam dao/nguoc hoi_lai %r @%s" % (q, d), ft(q, d) is None, (ft(q, d), loai(q, d)))
        check("vat nam Q4 2025 den Q1 2026 @%s" % d, ft("Q4 2025 đến Q1 2026", d) == ("2025-10-01", "2026-03-31"), ft("Q4 2025 đến Q1 2026", d))
        check("vat nam en @%s" % d, ft("from Q4 2025 to Q1 2026", d) == ("2025-10-01", "2026-03-31"), ft("from Q4 2025 to Q1 2026", d))
        check("vat nam quy viet ra @%s" % d, ft("quý 4 năm 2025 đến quý 1 năm 2026", d) == ("2025-10-01", "2026-03-31"), ft("quý 4 năm 2025 đến quý 1 năm 2026", d))
        check("vat nam khong dau @%s" % d, ft("quy 4 nam 2025 den quy 1 nam 2026", d) == ("2025-10-01", "2026-03-31"), ft("quy 4 nam 2025 den quy 1 nam 2026", d))
        # 4) am: mot quy don, ma/line chua Q3
        for q, mong in (("mã Q3 lỗi", ("2026-07-01", "2026-09-30")), ("line Q3 năm 2026", ("2026-07-01", "2026-09-30")),
                        ("Q3 năm 2026", ("2026-07-01", "2026-09-30")), ("năm 2026 quý 3", ("2026-07-01", "2026-09-30"))):
            r = ft(q, d)
            check("am mot quy %r @%s" % (q, d), r is None or (r[0][5:] == "07-01" and r[1][5:] == "09-30"), r)
        for q in ("line Q3 đến line Q4", "LQ3-LQ4 2026", "lô Q3-Q4", "mã A-Q3-Q4", "line Q3-Q4 năm 2026"):
            r = ft(q, d)
            check("am ma/line khong thanh khoang quy %r @%s" % (q, d), r != H2 or q == "line Q3-Q4 năm 2026", r)
        if d == D13:
            for q in ("quý 3 và quý 4", "Q3 và Q4 năm 2026", "quý 3 và quý 4 năm 2026", "Q3, Q4 2026", "lô Q3-Q4",
                      "line Q3 đến line Q4", "line Q3-Q4 năm 2026", "Q0 năm 2026", "quý 5 năm 2026"):
                ghi("vong4 am %r -> %s %s" % (q, ft(q, d), loai(q, d)))
    # 5) ReDoS mau moi
    for dau in ("Q3 đến Q4 năm", "năm 2026 quý 3 đến", "quý 3 đến quý", "Q3 to Q", "Q4 2025 đến Q", "2026년 3분기~", "from Q3 through"):
        for dem in (" ", "\u200b", "\xa0", "Q", "3", "-", "ừ"):
            q = dau + dem * 20000
            t0 = time.process_time()
            try:
                te.find(q, D13)
                te.hieu_thoi_gian(q, D13)
            except Exception as e:
                check("redos4 exc %r" % dau, False, repr(e))
            check("redos4 %r x %r < 0.5s" % (dau, dem), time.process_time() - t0 < 0.5, round(time.process_time() - t0, 2))
    for q in ("Q3 đến Q4 " * 4000, "quý 3 - quý " * 4000, "Q3-Q4 2026 " * 3000):
        t0 = time.process_time()
        te.find(q, D13)
        te.hieu_thoi_gian(q, D13)
        check("redos4 lap < 1.5s", time.process_time() - t0 < 1.5, round(time.process_time() - t0, 2))


def case_vong5():
    H2 = ("2026-07-01", "2026-12-31")
    for d in NGAY:
        # luat lop: hai dau la quy + noi khoang -> chi khoang dung hoac hoi_lai
        for q in ("quý III đến quý IV năm 2026", "Q3→Q4 2026", "quarter 3 to quarter 4 2026", "Q3~Q4 2026"):
            check("v5 khoang dung %r @%s" % (q, d), ft(q, d) == H2, (ft(q, d), loai(q, d)))
        check("v5 first..third @%s" % d, ft("first quarter to third quarter 2026", d) == ("2026-01-01", "2026-09-30"),
              ft("first quarter to third quarter 2026", d))
        # quyet dinh dieu phoi 14/10 (PM P1): 5 chuoi (B) san co, sua o B64-5d; chi in hanh vi hien tai, khong assert
        GIOI_HAN_B64_5D = ("từ quý 3 tới hết quý 4 năm nay", "quý 3 đến hết quý 4 2026", "3~4분기",
                           "2026년 1분기에서 3분기까지", "quý I đến quý V 2026")
        if d == D13:
            for q in GIOI_HAN_B64_5D:
                ghi("GIOI_HAN_B64_5D %r -> %s %s" % (q, ft(q, d), loai(q, d)))
        r = ft("2026 Q1–Q3", d)
        check("v5 2026 Q1–Q3 khong ra mot quy @%s" % d, r is None or int(r[1][5:7]) - int(r[0][5:7]) + 1 >= 6, r)
        # am
        for q in ("3분기 실적", "2026년 3분기", "Q3 2026"):
            r = ft(q, d)
            check("v5 am mot quy %r @%s" % (q, d), r is not None and r[0][5:] == "07-01" and r[1][5:] == "09-30", r)
        r = ft("quý 3 và quý 4", d)
        # B65-8 (H34 chu SP 14/10): "quy 3 va quy 4" = mot khoang Q3..Q4 (truoc: chi Q3, mat Q4)
        check("v5 am quy 3 va quy 4 = Q3..Q4 @%s" % d, r is not None and r[0][5:] == "07-01" and r[1][5:] == "12-31", r)
        for q in ("model Q5-Q6", "mã Q0-12"):
            check("v5 am ma khong ra ky %r @%s" % (q, d), ft(q, d) is None, ft(q, d))
    # ReDoS: chuoi so dai
    for dau in ("Q3 đến Q", "2026년 3분기~", "2026년 ", "3rd quarter to ", "quarter ", "first quarter to ", "Q", "분기", "quý ", "từ quý 3 tới hết quý "):
        for dem in ("0", "1", "3", "9", "٣", "-", " ", "\u200b", "Q3-"):
            for q in (dau + dem * (20000 // len(dem)), dem * (20000 // len(dem)) + dau,
                      dau + dem * (10000 // len(dem)) + dau + dem * (10000 // len(dem))):
                t0 = time.process_time()
                try:
                    te.find(q, D13)
                    te.hieu_thoi_gian(q, D13)
                except Exception as e:
                    check("redos5 exc %r" % dau, False, repr(e))
                dt = time.process_time() - t0
                check("redos5 %r x %r < 0.5s" % (dau, dem), dt < 0.5, round(dt, 2))


def main():
    for nm, fn in list(globals().items()):
        if nm.startswith("case_"):
            fn()
    print(("DAT — 0 loi (%d ca)" % total) if not fails else ("HONG — %d loi (%d ca)" % (fails, total)))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
