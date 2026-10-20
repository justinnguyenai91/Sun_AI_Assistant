# -*- coding: utf-8 -*-
"""MUSE-C17: _ngay gio phai co dau hai cham, gon ma (0 MES/DB)."""
import io, os, random, sys, time
from datetime import date, datetime, timedelta, timezone
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
from app.ai import moc_noi_tai as M
from app.dw import gio_vn
D = date
VN = gio_vn.VN
N = M._ngay
fails = 0
n = 0
def chk(name, cond, got=None):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI", name, "->", repr(got)[:200])
# --- bang None ---
for s in ["2026-09-15T2300", "2026-09-15T23", "2026-09-15T230000",
          "2026-09-15 2300", "2026-09-15T24:00", "2026-09-15T23:60",
          "2026-09-15T23:00:61", "2026-09-15T08", "2026-09-15T7:00",
          "2026-09-15T23:0", "2026-09-15T23:00:5", "2026-09-15T25:00"]:
    chk("none " + s, N(s) is None, N(s))
chk("none toan-kho", N("2026-09-15T\uff12\uff13:\uff10\uff10") is None)
chk("none arabic", N("2026-09-15T\u06623:00") is None)
chk("none phay", N("2026-09-15T23:00:05,123") is None, N("2026-09-15T23:00:05,123"))
chk("none cham-rong", N("2026-09-15T23:00:05.") is None)
chk("none cham-chu", N("2026-09-15T23:00:05.12x") is None)
chk("none 2cham", N("2026-09-15T23:00:00.1.2") is None)
chk("none rac-duoi", N("2026-09-15T08:00xyz") is None)
chk("none khoang-tz", N("2026-09-15T23:00 +00:00") is None)
chk("none khoang-Z", N("2026-09-15T23:00:00 Z") is None)
chk("none +0700", N("2026-09-15T23:00:00+0700") is None)
chk("none +07", N("2026-09-15T23:00:00+07") is None)
chk("none tz24", N("2026-09-15T23:00:00+24:00") is None)
chk("none tz60", N("2026-09-15T23:00:00+00:60") is None)
chk("T23:00Z doi ngay", N("2026-09-15T23:00Z") == D(2026, 9, 16), N("2026-09-15T23:00Z"))
chk("ngay+T23:00Z khoang-cach", N("2026-09-15 23:00Z") == D(2026, 9, 16), N("2026-09-15 23:00Z"))
# --- bang giu-nhu-cu ---
chk("ngay", N("2026-09-15") == D(2026, 9, 15), N("2026-09-15"))
chk("gio HM", N("2026-09-15T23:00") == D(2026, 9, 15), N("2026-09-15T23:00"))
chk("gio cach", N("2026-09-15 23:00") == D(2026, 9, 15), N("2026-09-15 23:00"))
chk("gio t-thuong", N("2026-09-15t23:00") == D(2026, 9, 15), N("2026-09-15t23:00"))
chk("gio HMS.f", N("2026-09-15T23:00:05.123") == D(2026, 9, 15))
chk("gio HMS.f6", N("2026-09-15T23:00:05.123456") == D(2026, 9, 15))
for _s in ["2026-09-15T23:00:05.1", "2026-09-15T23:00:05.12",
           "2026-09-15T23:00:05.1234", "2026-09-15T23:00:05.12345",
           "2026-09-15T23:00:05.1234567", "2026-09-15T23:00:05." + "1" * 20,
           "2026-09-15T23:00:05.123456789"]:
    chk("none frac " + str(len(_s.rsplit(".", 1)[-1])), N(_s) is None, N(_s))
chk("gio HMS", N("2026-09-15T00:00:00") == D(2026, 9, 15))
chk("gio 00:00", N("2026-09-15T00:00") == D(2026, 9, 15))
chk("Z doi ngay", N("2026-09-15T23:00:00Z") == D(2026, 9, 16), N("2026-09-15T23:00:00Z"))
chk("z thuong", N("2026-09-15T23:00:00z") == D(2026, 9, 16))
chk("t+Z", N("2026-09-15t23:00:00Z") == D(2026, 9, 16))
chk("+00 doi ngay", N("2026-09-15T17:00:00+00:00") == D(2026, 9, 16))
chk("+07 giu ngay", N("2026-09-15T23:00+07:00") == D(2026, 9, 15))
chk("+0700 none", N("2026-09-15T23:00+0700") is None)
chk("truoc 17Z", N("2026-09-15T16:59:59Z") == D(2026, 9, 15))
chk("cuoi nam", N("2026-12-31T17:00:00Z") == D(2027, 1, 1))
chk("date", N(D(2026, 9, 15)) == D(2026, 9, 15))
chk("dt naive", N(datetime(2026, 9, 15, 23, 59)) == D(2026, 9, 15))
chk("dt utc", N(datetime(2026, 9, 15, 17, 0, tzinfo=timezone.utc)) == D(2026, 9, 16))
chk("dt +7", N(datetime(2026, 9, 15, 23, 0, tzinfo=VN)) == D(2026, 9, 15))
chk("dt -5", N(datetime(2026, 9, 15, 23, 30, tzinfo=timezone(timedelta(hours=-5)))) == D(2026, 9, 16))
for v in [None, "", "   ", 123, 12.5, True, False, b"2026-09-15", ["2026-09-15"], {"d": 1}]:
    try:
        g = N(v)
    except Exception as e:
        g = "VAN " + repr(e)
    chk("kieu %r" % (str(v)[:20],), g is None, g)
chk("strip", N("  2026-09-15  ") == D(2026, 9, 15))
chk("ngay sai", N("2026-02-30") is None and N("2026-13-01") is None and N("2026-09-15Tabc") is None)
# --- doi chieu cu/moi ---
_AN2 = M._AN
_SO2 = "0123456789"
def _ngay_cu(v):
    _VN = gio_vn.VN
    if isinstance(v, bool):
        return None
    if isinstance(v, datetime):
        try:
            return v.date() if v.tzinfo is None else v.astimezone(_VN).date()
        except Exception:
            return None
    if isinstance(v, date):
        try:
            date(v.year, v.month, v.day)
            return v
        except Exception:
            return None
    if not isinstance(v, str):
        return None
    try:
        s = v.translate(_AN2).strip()
    except Exception:
        return None
    if len(s) < 10 or s[4] != "-" or s[7] != "-":
        return None
    p = s[:10]
    for i in (0, 1, 2, 3, 5, 6, 8, 9):
        if p[i] not in _SO2:
            return None
    try:
        base = date(int(p[0:4]), int(p[5:7]), int(p[8:10]))
    except Exception:
        return None
    rest = s[10:]
    if not rest:
        return base
    if rest[0] not in ("T", "t", " "):
        return None
    tail = rest[1:]
    if not tail or tail[0] in " \t\n\r\x0b\x0c" or tail[0] in "Zz+-":
        return None
    tz_s, body = None, tail
    if body[-1] in "Zz":
        tz_s, body = "+00:00", body[:-1]
    else:
        k = max(body.rfind("+"), body.rfind("-"))
        if k >= 0:
            cand = body[k:]
            ok = (len(cand) == 6 and cand[3] == ":" and cand[1] in _SO2 and cand[2] in _SO2
                  and cand[4] in _SO2 and cand[5] in _SO2 and int(cand[1:3]) <= 23 and int(cand[4:6]) <= 59)
            if not ok:
                return None
            tz_s, body = cand, body[:k]
    if tz_s is not None and (not body or body[-1] in " \t"):
        return None
    try:
        dt = datetime.fromisoformat(p + "T" + body if body else p)
    except Exception:
        return None
    if tz_s is not None:
        if dt.tzinfo is not None:
            return None
        try:
            dt = datetime.fromisoformat(p + "T" + body + tz_s)
        except Exception:
            return None
        try:
            return dt.astimezone(_VN).date()
        except Exception:
            return None
    if dt.tzinfo is not None:
        try:
            return dt.astimezone(_VN).date()
        except Exception:
            return None
    try:
        dd = dt.date()
    except Exception:
        return None
    return dd if dd == base else None
def _thieu_cot(s):
    if not isinstance(s, str) or len(s) < 11:
        return True
    if s[10] not in ("T", "t", " "):
        return False
    tail = s[11:] if len(s) > 11 else ""
    if not tail:
        return False
    b = tail[:-1] if tail[-1] in "Zz" else tail
    k = max(b.rfind("+"), b.rfind("-"))
    if k >= 0 and len(b[k:]) == 6 and b[k + 3:k + 4] == ":":
        b = b[:k]
    if ":" not in b or "," in b:
        return True
    if "." in b:
        fr = b.rsplit(".", 1)[-1]
        if len(fr) not in (3, 6) or not fr or any(c not in "0123456789" for c in fr):
            return True
    return False
rng = random.Random(777962)
dem_ss = 0
for _ in range(2400):
    y = rng.randint(1995, 2030)
    m = rng.randint(1, 13)
    dd = rng.randint(1, 32)
    s = "%04d-%02d-%02d" % (y, m, dd)
    k = rng.randint(0, 9)
    sep = rng.choice(["T", "t", " "])
    if k == 0:
        v = s
    elif k == 1:
        v = s + sep + "%02d:%02d" % (rng.randint(0, 23), rng.randint(0, 59))
    elif k == 2:
        v = s + sep + "%02d:%02d:%02d" % (rng.randint(0, 23), rng.randint(0, 59), rng.randint(0, 59))
    elif k == 3:
        v = s + sep + "%02d:%02d:%02d.%03d" % (rng.randint(0, 23), rng.randint(0, 59), rng.randint(0, 59), rng.randint(0, 999))
    elif k == 4:
        v = s + sep + rng.choice(["%02d" % rng.randint(0, 29), "%02d%02d" % (rng.randint(0, 23), rng.randint(0, 59)), "%02d%02d%02d" % (rng.randint(0, 23), rng.randint(0, 59), rng.randint(0, 59)), "%d:%02d" % (rng.randint(0, 9), rng.randint(0, 59))])
    elif k == 5:
        tz = rng.choice(["Z", "z", "+00:00", "-05:00", "+07:00", "+14:00", "-12:00", "+05:30", "+0700", "+07", "+24:00", "+00:60", "ZZ"])
        v = s + sep + "%02d:%02d:%02d" % (rng.randint(0, 23), rng.randint(0, 59), rng.randint(0, 59)) + tz
    elif k == 6:
        v = s + sep + "%02d:%02d" % (rng.randint(0, 29), rng.randint(0, 79))
    elif k == 7:
        v = s + sep + rng.choice(["abc", "08:00xyz", "23:00:05,123", "23:00:05.", "23:00:05.12x", "\uFF12\uFF13:\uFF10\uFF10", "23:00:61", "24:00"])
    elif k == 8:
        v = rng.choice([None, 0, 1.5, True, b"2026-09-15", [], {}, "2026/09/15", "15/09/2026", s + "x", "20260915"])
    else:
        v = s + sep + "%02d:%02d:%02d" % (rng.randint(0, 23), rng.randint(0, 59), rng.randint(0, 59)) + rng.choice(["+00:00", "-05:00", "+09:00"])
    try:
        a = N(v)
    except Exception as e:
        a = "VAN " + repr(e)
    try:
        b = _ngay_cu(v)
    except Exception as e:
        b = "VAN " + repr(e)
    if a == b:
        if isinstance(v, str) and (len(v.strip()) == 10 or not _thieu_cot(v)):
            dem_ss += 1
        chk("ss %r" % (v,), True)
    else:
        chk("ss-lech %r" % (v,), isinstance(v, str) and _thieu_cot(v) and a is None, (a, b))
chk("ss du lieu dung dang", dem_ss >= 900, dem_ss)
rac = ("2026-09-15T\uFF12\uFF13:\uFF10\uFF10+zz\x00" * 4000)[:100000]
t0 = time.perf_counter()
try:
    g = N(rac)
except Exception as e:
    g = "VAN " + repr(e)
dt_rac = time.perf_counter() - t0
chk("rac 100k", g is None and dt_rac < 0.5, (g, round(dt_rac, 3)))
src = open(M.__file__, encoding="utf-8").read()
chk("mb hai cham", "_gio_ok" in src and '":"' in src, None)
chk("mb gioi han 24", "> 23" in src or ">= 24" in src, None)
chk("mb khong tu tao +7", "timedelta(hours=7)" not in src, None)
chk("mb import dau", any(l.startswith("from app.dw import gio_vn") for l in src.splitlines()), None)
print("%s \u2014 %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, n))
sys.exit(1 if fails else 0)
