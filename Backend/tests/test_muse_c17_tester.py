# -*- coding: utf-8 -*-
"""MUSE-C17 tester S1 (0 MES/DB/Groq): so _ngay moi voi ban cu (777d962) theo LOP dau vao.

Ban cu lay bang `git show 777d962:Backend/app/ai/moc_noi_tai.py` vao thu muc tam mkdtemp.
Quy tac: dau vao co gio DUNG dang HH:MM[:SS[.f+]] (chu so ASCII) hoac chi co ngay -> moi == cu;
khac nhau chi duoc o dau vao gio thieu dau hai cham (moi -> None).
"""
import importlib.util, io, os, random, re, shutil, subprocess, sys, tempfile, time
from datetime import date, datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
from app.ai import moc_noi_tai as M
from app.dw import gio_vn

fails = n = 0


def chk(name, cond, got=None):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI", name, "->", repr(got)[:200])


def load_old():
    root = os.path.abspath(os.path.join(HERE, "..", ".."))
    src = subprocess.run(["git", "-C", root, "show", "777d962:Backend/app/ai/moc_noi_tai.py"],
                         capture_output=True, text=True, encoding="utf-8").stdout
    if not src:
        return None, None
    tmp = tempfile.mkdtemp()
    try:
        p = os.path.join(tmp, "moc_noi_tai_cu.py")
        with open(p, "w", encoding="utf-8") as f:
            f.write(src)
        spec = importlib.util.spec_from_file_location("moc_noi_tai_cu", p)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod, tmp
    except Exception:
        return None, tmp


old, tmpdir = load_old()
N = M._ngay
try:
    if old is None:
        print("BO QUA so ban cu (khong co git/777d962)")
    O = old._ngay if old else None

    # 1. bang co dinh
    VN = gio_vn.VN
    bang = [
        ("2026-09-15", date(2026, 9, 15)),
        ("2026-09-15T23:00", date(2026, 9, 15)),
        ("2026-09-15t23:00", date(2026, 9, 15)),
        ("2026-09-15 23:00:59", date(2026, 9, 15)),
        ("2026-09-15T23:00:05.123456", date(2026, 9, 15)),
        ("2026-09-15T23:00Z", date(2026, 9, 16)),
        ("2026-09-15T17:00:00+00:00", date(2026, 9, 16)),
        ("2026-09-15T16:59:59+00:00", date(2026, 9, 15)),
        ("2026-09-15T23:00:00+07:00", date(2026, 9, 15)),
        ("2026-09-15T00:00:00+07:00", date(2026, 9, 15)),
        ("2026-09-15T00:00:00-05:00", date(2026, 9, 15)),
        ("2026-09-15T13:00:00-05:00", date(2026, 9, 16)),
        ("2026-12-31T20:00:00Z", date(2027, 1, 1)),
        ("2026-12-31T16:59:59Z", date(2026, 12, 31)),
        ("2028-02-28T18:00:00Z", date(2028, 2, 29)),
        ("2026-02-28T18:00:00Z", date(2026, 3, 1)),
        ("2026-09-15T23:59:59", date(2026, 9, 15)),
        ("2026-09-15T00:00", date(2026, 9, 15)),
    ]
    for s, k in bang:
        chk("hop le " + s, N(s) == k, N(s))
    none = ["2026-09-15T2300", "2026-09-15T23", "2026-09-15T230000", "2026-09-15 2300",
            "2026-09-15T23:00,123", "2026-09-15T23:00:00,5", "2026-09-15T24:00", "2026-09-15T23:60",
            "2026-09-15T23:00:60", "2026-09-15T23:00:", "2026-09-15T23:00.5", "2026-09-15T:00",
            "2026-09-15T23:00:00.", "2026-09-15T23:00:00.abc", "2026-09-15T23:00:00.١٢٣",
            "2026-09-15T２３:００", "2026-09-15T٢٣:٠٠", "2026-09-15T23：00",
            "2026-09-15T 23:00", "2026-09-15TT23:00", "2026-09-15T23:00Z+07:00", "2026-09-15T23:00ZZ",
            "2026-09-31", "2026-13-01", "2026-9-15", "15/09/2026", "2026-09-15X23:00",
            "2026-09-15T-1:00", "2026-09-15T+7:00", "2026-09-15T23:00:00+7", "2026-09-15T23:00+24:00",
            "2026-09-15T23:00+07:60", "T23:00", "", " ", "\x00", "2026-09-15\x00T23:00",
            "2026-09-15\nT23:00", "2026-09-15T23:00:00.1234567890123"[:0] or "x"]
    for s in none:
        chk("none " + repr(s), N(s) is None, N(s))
    for v in [None, 123, 12.5, b"2026-09-15", [], {}, object(), True, False, float("nan")]:
        try:
            r = N(v)
        except Exception as ex:
            chk("khong van " + repr(v), False, ex)
            continue
        chk("kieu la " + repr(v), r is None, r)
    # date/datetime
    chk("date", N(date(2026, 9, 15)) == date(2026, 9, 15))
    chk("datetime naive", N(datetime(2026, 9, 15, 23, 59)) == date(2026, 9, 15))
    chk("datetime utc 17h", N(datetime(2026, 9, 15, 17, 0, tzinfo=timezone.utc)) == date(2026, 9, 16))
    chk("datetime utc 16h59", N(datetime(2026, 9, 15, 16, 59, tzinfo=timezone.utc)) == date(2026, 9, 15))
    chk("datetime VN 00h", N(datetime(2026, 9, 15, 0, 0, tzinfo=VN)) == date(2026, 9, 15))
    chk("datetime -05", N(datetime(2026, 12, 31, 20, 0, tzinfo=timezone(timedelta(hours=-5)))) == date(2027, 1, 1))
    chk("date min", N(date.min) == date.min)
    chk("date max", N(date.max) == date.max)
    # bien gioi 9999 / 0001 voi mui gio (astimezone tran) -> khong van
    for s in ["9999-12-31T23:00:00Z", "9999-12-31T23:00Z", "0001-01-01T00:00:00+07:00", "0001-01-01T00:00:00Z",
              "0000-01-01", "9999-12-31T23:59:59-23:59"]:
        try:
            N(s)
            chk("khong van " + s, True)
        except Exception as ex:
            chk("khong van " + s, False, ex)

    # 2. so voi ban cu theo lop (seed co dinh)
    if O is not None:
        rnd = random.Random(20261020)
        dates = ["2026-09-15", "2026-12-31", "2027-01-01", "2028-02-29", "2026-02-29", "2026-02-28",
                 "0001-01-01", "9999-12-31", "2026-13-01", "2026-00-10", "2026-09-31", "202６-09-15", "2026/09/15"]
        gios_ok = ["00:00", "23:59", "12:30", "08:05", "17:00", "00:00:00", "23:59:59", "08:00:01",
                   "10:00:00.123", "10:00:00.123456"]
        gios_xau = ["24:00", "23:60", "23:00:60", "7:00", "07:0", "07:00:5", "07:00:", "07:00:00.", "07:00:00.x",
                    "٠٧:٠٠", "０７:００", "07：00", "07.00", "07:00:00,5", "07:00 ", " 07:00", "", "07", "0700", "070000",
                    "7", "07:", ":00", "07:00:00:00", "07:00.5", "2300", "23", "230000", "23h", "23:00pm"]
        tzs = ["", "Z", "z", "+00:00", "+07:00", "-05:00", "+14:00", "-23:59", "+23:59", "+0700", "+07", "+7:00",
               "+07:0", "+24:00", "+07:60", "-00:00", " +07:00", "+07:00 ", "ZZ", "+07:00Z", "UTC"]
        seps = ["T", "t", " ", "  ", "\t", "_", "X", "Z"]
        zw = ["", "", "", "​", "﻿", " "]
        d_ok = d_new_none = 0
        khac = []
        for _ in range(12000):
            d = rnd.choice(dates)
            sep = rnd.choice(seps)
            g_ok = rnd.random() < 0.6
            g = rnd.choice(gios_ok if g_ok else gios_xau)
            tz = rnd.choice(tzs)
            pre, post = rnd.choice(zw), rnd.choice(zw)
            kind = rnd.random()
            s = pre + d + (sep + g + tz if kind < 0.9 else "") + post
            try:
                a, b = N(s), O(s)
            except Exception as ex:
                chk("khong van " + repr(s), False, ex)
                continue
            if a == b:
                chk("giong", True)
                continue
            # khac: chi duoc khi gio thieu dau ':' dung dang -> moi None
            body = re.sub(r"(?:Z|z|[+-]\d\d:\d\d)$", "", g + tz)
            dung_dang = re.fullmatch(r"\d\d:\d\d(:\d\d(\.\d+)?)?", g) is not None
            chk("khac chi o gio xau " + repr(s), a is None and not dung_dang, (a, b))
        # lop rieng: moi dau vao gio dung dang + moi tz, moi ngay hop le -> giong ban cu
        for d in ["2026-09-15", "2026-12-31", "2028-02-29", "2026-03-01"]:
            for g in gios_ok:
                for tz in tzs:
                    for sep in ("T", " ", "t"):
                        s = d + sep + g + tz
                        chk("luoi " + repr(s), N(s) == O(s), (N(s), O(s)))
        # date/datetime giong ban cu
        for v in [date(2026, 9, 15), datetime(2026, 9, 15, 1), datetime(2026, 9, 15, 23, tzinfo=timezone.utc),
                  datetime(2026, 12, 31, 20, tzinfo=timezone.utc), None, 5, b"x", True]:
            chk("kieu giong cu " + repr(v), N(v) == O(v))

    # 3. hieu nang & ky tu rac
    for s in ["2026-09-15T" + "1:" * 50000, "2026-09-15T" + "9" * 100000, "x" * 100000,
              "2026-09-15T23:00:" + "0" * 100000, "2026-09-15T23:00:00." + "1" * 100000,
              "2026-09-15T23:00" + "+" * 50000, "2026-09-15T23:00" + "-" * 50000, "2026-09-15 " * 10000]:
        t = time.time()
        try:
            r = N(s)
        except Exception as ex:
            chk("rac khong van", False, ex)
            continue
        chk("rac nhanh " + s[:20], time.time() - t < 0.5, (time.time() - t, r))

    # 3b. phan thap phan: de bai noi ".ffffff"; 3.10 chi nhan 3 hoac 6 chu so, 3.11+ nhan moi so
    #     chu so -> ket qua phu thuoc phien ban Python (lop loi C17 muon bo). Ky vong: chi 3 hoac 6 chu so.
    for k in (1, 2, 4, 5, 7, 9, 20):
        s = "2026-09-15T23:00:05." + "1" * k
        chk("frac %d chu so khong phu thuoc phien ban" % k, N(s) is None, N(s))
    for k in (3, 6):
        chk("frac %d chu so hop le" % k, N("2026-09-15T23:00:05." + "1" * k) == date(2026, 9, 15))

    # 4. nguon: khong tu tao mui +7, import gio_vn dau module
    src = open(os.path.join(HERE, "..", "app", "ai", "moc_noi_tai.py"), encoding="utf-8").read()
    chk("khong timedelta(hours=7)", "timedelta(hours=7)" not in src and "hours=7" not in src)
    head = src.split("\ndef ", 1)[0]
    chk("import gio_vn dau module", "from app.dw import gio_vn" in head)
    chk("khong import gio_vn trong ham", "import gio_vn as _gvn" not in src)

    # 5. vong import: nap rieng tung module trong tien trinh sach
    for mod in ["app.ai.moc_noi_tai", "app.dw.gio_vn", "app.ai.phep_tinh", "app.planner.chi_so"]:
        r = subprocess.run([sys.executable, "-I", "-c", "import sys; sys.path.insert(0, %r); import %s" % (
            os.path.abspath(os.path.join(HERE, "..")), mod)], capture_output=True, text=True)
        chk("import sach " + mod, r.returncode == 0, r.stderr[-200:])
finally:
    if tmpdir:
        shutil.rmtree(tmpdir, ignore_errors=True)

print(("HONG — %d loi / %d ca" if fails else "DAT — %d loi / %d ca") % (fails, n))
sys.exit(1 if fails else 0)
