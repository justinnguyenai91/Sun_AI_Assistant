# -*- coding: utf-8 -*-
"""MUSE-C12: bang ca bien dung chung cho _ngay/ky_truoc/ba_thang_truoc/nhan_ky (0 MES/DB)."""
import io, os, random, sys
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
from app.ai import moc_noi_tai as M
D = date
VN = timezone(timedelta(hours=7))
fails = 0
n = 0
def chk(name, cond, got=None):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI", name, "->", repr(got)[:280])
def _cuoi_cu(y, m):
    i = y * 12 + (m - 1) + 1
    y2, m2 = i // 12, i % 12 + 1
    return (date(y2, m2, 1) - timedelta(days=1)).day
def _ngay_cu(v):
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    if isinstance(v, str) and len(v.strip()) >= 10:
        try:
            return date.fromisoformat(v.strip()[:10])
        except ValueError:
            return None
    return None
def _lui_cu(y, m, k):
    i = y * 12 + (m - 1) - k
    return i // 12, i % 12 + 1
def ky_cu(a0, b0):
    a, b = _ngay_cu(a0), _ngay_cu(b0)
    if a is None or b is None or b < a:
        return None
    try:
        if a.day == 1 and b.day == _cuoi_cu(b.year, b.month):
            k = (b.year * 12 + b.month) - (a.year * 12 + a.month) + 1
            y, m = _lui_cu(a.year, a.month, k)
            y2, m2 = _lui_cu(a.year, a.month, 1)
            return date(y, m, 1), date(y2, m2, _cuoi_cu(y2, m2))
        nn = (b - a).days + 1
        tr = a - timedelta(days=1)
        return tr - timedelta(days=nn - 1), tr
    except (ValueError, OverflowError):
        return None
def bt_cu(a0):
    a = _ngay_cu(a0)
    if a is None:
        return None
    try:
        y, m = _lui_cu(a.year, a.month, 3)
        y2, m2 = _lui_cu(a.year, a.month, 1)
        return date(y, m, 1), date(y2, m2, _cuoi_cu(y2, m2))
    except (ValueError, OverflowError):
        return None
def nk_cu(ky):
    if not isinstance(ky, (tuple, list)) or len(ky) != 2:
        return None
    a, b = _ngay_cu(ky[0]), _ngay_cu(ky[1])
    if a is None or b is None:
        return None
    return "%s-%s" % (a.strftime("%d/%m/%Y"), b.strftime("%d/%m/%Y"))
T_OK = ["2026-09-15", " 2026-09-15 ", "\ufeff2026-09-15", "2026-09-15\u200b",
    "2026-09-15T00:00:00", "2026-09-15 23:59:59.123", "2026-09-15t08:00",
    "2026-09-15T08:00:00.000", "2000-02-29", "1999-12-31T23:59:59"]
for s in T_OK:
    ex = D(2000, 2, 29) if s == "2000-02-29" else (D(1999, 12, 31) if s.startswith("1999") else D(2026, 9, 15))
    chk("ngay ok %r" % s, M._ngay(s) == ex, M._ngay(s))
T_RAC = ["2026-W38-1", "2026-258", "20260915", "20260915xx", "2026/09/15",
    "15/09/2026", "2026-9-15", "\uFF12\uFF10\uFF12\uFF16-09-15", "2026-09-1\uFF15",
    "2026-02-30", "2026-13-01", "0000-01-01", "", "   ", "abc", "2026-09-15x",
    "2026-09-15Tabc", "2026-09-15T25:00", "2026_09_15", "2026.09.15", "2026-09-1"]
for s in T_RAC:
    chk("ngay rac %r" % s, M._ngay(s) is None, M._ngay(s))
for v in [None, True, False, 20260915, 2026.9, b"2026-09-15", Decimal("20260915"), ["2026-09-15"], ("2026-09-15",), {"d": 1}]:
    chk("ngay kieu %r" % (str(v)[:24],), M._ngay(v) is None, M._ngay(v))
T_TZ = [("2026-09-15T23:00:00Z", D(2026, 9, 16)), ("2026-09-15T16:59:59Z", D(2026, 9, 15)),
    ("2026-09-15T17:00:00+00:00", D(2026, 9, 16)), ("2026-09-15T01:00:00+07:00", D(2026, 9, 15)),
    ("2026-09-15T23:30:00-05:00", D(2026, 9, 16)), ("2026-09-15T23:00:00z", D(2026, 9, 16)),
    ("2026-09-15t23:00:00Z", D(2026, 9, 16)), ("2026-09-16T00:30:00+07:00", D(2026, 9, 16))]
for s, ex in T_TZ:
    chk("tz %s" % s, M._ngay(s) == ex, M._ngay(s))
for s in ["2026-09-15T00:00:00+0700", "2026-09-15T00:00:00+07", "2026-09-15T00:00:00-0500", "9999-12-31T23:00:00Z", "2026-09-15 x",
    "2026-09-15T23:00:00+00:60", "2026-09-15T23:00:00+24:00",
    "2026-09-15Tabc2", "2026-09-15Tabc", "2026-09-15T08:00xyz", "2026-09-15Txyz"]:
    chk("tz rac %s" % s, M._ngay(s) is None, M._ngay(s))
chk("tz utc", M._ngay(datetime(2026, 9, 15, 23, 0, tzinfo=timezone.utc)) == D(2026, 9, 16))
chk("tz +7", M._ngay(datetime(2026, 9, 15, 23, 0, tzinfo=VN)) == D(2026, 9, 15))
chk("tz naive", M._ngay(datetime(2026, 9, 15, 23, 0)) == D(2026, 9, 15))
chk("tz -5", M._ngay(datetime(2026, 9, 15, 23, 30, tzinfo=timezone(timedelta(hours=-5)))) == D(2026, 9, 16))
chk("date giu", M._ngay(D(2026, 9, 15)) == D(2026, 9, 15))
class DateLa(date):
    def __gt__(self, o):
        raise RuntimeError("x")
    def __lt__(self, o):
        raise RuntimeError("x")
chk("date la", M.nhan_ky((DateLa(2026, 9, 1), D(2026, 9, 2))) is None)
chk("kt date+chuoi", M.ky_truoc(D(2026, 9, 1), "2026-09-30") == (D(2026, 8, 1), D(2026, 8, 31)))
chk("kt tz", M.ky_truoc("2026-09-15T23:00:00Z", "2026-09-16") == M.ky_truoc("2026-09-16", "2026-09-16"))
chk("kt 1ngay T2 nhuan", M.ky_truoc("2028-02-29", "2028-02-29") == (D(2028, 2, 28), D(2028, 2, 28)))
chk("kt from==to", M.ky_truoc("2026-09-30", "2026-09-30") == (D(2026, 9, 29), D(2026, 9, 29)))
chk("kt dao", M.ky_truoc("2026-09-30", "2026-09-01") is None)
chk("kt W38", M.ky_truoc("2026-W38-1", "2026-09-30") is None)
chk("kt tron", M.ky_truoc("2026-09-01", "2026-09-30") == (D(2026, 8, 1), D(2026, 8, 31)))
chk("kt khong tron", M.ky_truoc("2026-09-02", "2026-09-30") == (D(2026, 8, 4), D(2026, 9, 1)))
chk("kt quy", M.ky_truoc("2026-01-01", "2026-03-31") == (D(2025, 10, 1), D(2025, 12, 31)))
chk("kt kieu", M.ky_truoc(5, 6) is None and M.ky_truoc(None, None) is None)
chk("kt nam1", M.ky_truoc("0001-01-01", "0001-01-31") is None)
chk("kt dt", M.ky_truoc(datetime(2026, 9, 1, 5), datetime(2026, 9, 30, 23)) == (D(2026, 8, 1), D(2026, 8, 31)))
for s, ex in [("2026-01-15", (D(2025, 10, 1), D(2025, 12, 31))), ("2026-02-01", (D(2025, 11, 1), D(2026, 1, 31))), ("2026-03-31", (D(2025, 12, 1), D(2026, 2, 28))), ("2026-09-10", (D(2026, 6, 1), D(2026, 8, 31))), ("2028-03-01", (D(2027, 12, 1), D(2028, 2, 29)))]:
    chk("3t " + s, M.ba_thang_truoc(s) == ex, M.ba_thang_truoc(s))
for s in ["0001-01-15", "0001-02-01", "0001-03-31", "x", "", "2026-W38-1", "2026/09/15"]:
    chk("3t rac %r" % s, M.ba_thang_truoc(s) is None, M.ba_thang_truoc(s))
chk("3t tz", M.ba_thang_truoc("2026-09-15T23:00:00Z") == M.ba_thang_truoc("2026-09-16"))
chk("nhan thuong", M.nhan_ky((D(2026, 8, 1), D(2026, 8, 31))) == "01/08/2026\u201331/08/2026")
chk("nhan ==", M.nhan_ky((D(2026, 9, 15), D(2026, 9, 15))) == "15/09/2026\u201315/09/2026")
chk("nhan dao", M.nhan_ky((D(2026, 9, 30), D(2026, 9, 1))) is None)
chk("nhan n5", M.nhan_ky((D(5, 1, 2), D(5, 1, 2))) == "02/01/0005\u201302/01/0005")
chk("nhan n999", M.nhan_ky((D(999, 12, 1), D(999, 12, 3))) == "01/12/0999\u201303/12/0999")
chk("nhan n1000", M.nhan_ky((D(1000, 1, 1), D(1000, 1, 2))) == "01/01/1000\u201302/01/1000")
chk("nhan n9999", M.nhan_ky((D(9999, 12, 30), D(9999, 12, 31))) == "30/12/9999\u201331/12/9999")
chk("nhan dau", M.nhan_ky((D(2026, 8, 1), D(2026, 8, 31)))[10] == "\u2013")
chk("nhan list2", M.nhan_ky(["2026-08-01", "2026-08-31"]) == "01/08/2026\u201331/08/2026")
for bad in [(D(2026, 1, 1),), (D(2026, 1, 1), D(2026, 1, 2), D(2026, 1, 3)), "ab", ["x", "y"], None, 5, (None, None), ([D(2026, 8, 1)],)]:
    chk("nhan rac %r" % (str(bad)[:30],), M.nhan_ky(bad) is None, M.nhan_ky(bad))
rng = random.Random(20260915)
for _ in range(600):
    y = rng.randint(1900, 2100)
    m = rng.randint(1, 12)
    leap = (y % 4 == 0 and (y % 100 != 0 or y % 400 == 0))
    last = [31, 29 if leap else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][m - 1]
    d = rng.randint(1, last)
    s = "%04d-%02d-%02d" % (y, m, d)
    k = rng.randint(0, 3)
    v = s if k == 0 else (s + "T%02d:%02d:%02d" % (rng.randint(0, 23), rng.randint(0, 59), rng.randint(0, 59)) if k == 1 else (date(y, m, d) if k == 2 else datetime(y, m, d, rng.randint(0, 23), rng.randint(0, 59))))
    chk("cu-moi %r" % (v,), M._ngay(v) == _ngay_cu(v), (M._ngay(v), _ngay_cu(v)))
    if rng.random() < 0.3:
        d2 = min(d + rng.randint(0, 60), last)
        a, b = date(y, m, d), date(y, m, d2)
        chk("cu-moi ky %s" % s, M.ky_truoc(a, b) == ky_cu(a, b))
        chk("cu-moi 3t %s" % s, M.ba_thang_truoc(a) == bt_cu(a))
        chk("cu-moi nhan %s" % s, M.nhan_ky((a, b)).replace("\u2013", "-") == nk_cu((a, b)).replace("\u2013", "-"))
print("%s \u2014 %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, n))
sys.exit(1 if fails else 0)
