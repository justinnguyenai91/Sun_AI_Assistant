# -*- coding: utf-8 -*-
"""MUSE-C18 (moi)."""
import io
import math
import os
import random
import re
import sys
# CT4e: nguong thoi gian do bang CPU cua chinh tien trinh (process_time): ReDoS/hieu nang la ton CPU; dong ho tuong
# cham theo tai may (tang 1 song song) -> do gia. Ngu/doi khong tinh, vong lap backtrack van tinh du.
import time
from datetime import date, datetime, timedelta, timezone

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.adapters import dem_serial_service as D  # noqa: E402

fails = 0
total = 0
bang = 0

def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


def check_b(name, cond, got=None):
    global bang
    bang += 1
    check(name, cond, got)


N = date(2026, 10, 19)
G = "2026-10-19T12:30:00Z"
OUT = "2026-10-19T14:30:00Z"


def row(t, qty=1, **kw):
    r = {"productionTime": t, "serialQty": qty}
    r.update(kw)
    return r


def dem19(rows):
    return D.dem(rows, N, "19:00", "20:00")
for _q in (0, -1, "abc", None, float("nan")):
    check_b("ngoai khung qty hong -> bo 0", dem19([row(OUT, qty=_q)])["bo_dong"] == 0)
for _q in (0, -1, "abc", None, float("nan")):
    check_b("trong khung qty hong -> bo 1", dem19([row(G, qty=_q)])["bo_dong"] == 1)
check_b("gio hong -> bo 1", dem19([row("hong")])["bo_dong"] == 1)
_d = dem19([row(OUT, qty=_q) for _q in (0, -1, "abc", None, float("nan"))]
           + [row(G, qty=0), row("hong"), row(G, serialNo="A"), row(G, serialNo="B")])
check_b("tron 5+1+1+2 -> bo 2 serial 2", _d["bo_dong"] == 2 and _d["so_serial"] == 2, _d)
check_b("khong dict -> bo 0", dem19([None, 1, "x"])["bo_dong"] == 0)
for _t in ["2026-10-19", "2026-10-19T1230Z", "2026-10-19 1230",
           "2026-10-19T24:00:00Z", "2026-10-19T12:60:00Z", "2026-10-19T12:30:61Z",
           "2026-10-19T12:30:00Zabc", "2026-10-19T12:30:00+24:00",
           "2026-10-19T12:30:00+07:60", " ", 1790000000, True,
           "2026-10-19T7:05:00Z", "2026/10/19 12:30:00",
           "2026-02-29T05:00:00Z", "2026-10-19T12:30:00+07"]:
    check_b("gio hong -> None+bo", D._gio_vn(_t) is None and dem19([row(_t)])["bo_dong"] == 1)
check_b("toan kho -> None", D._gio_vn("2026-10-19T\uff112\uff1a\uff13\uff10:00Z") is None)
check_b("so A-rap -> None", D._gio_vn("2026-10-19T\u0661\u0662:30:00Z") is None)
check_b("z thuong -> None", D._gio_vn("2026-10-19T12:30:00z") is None)
for _t in ["2026-10-19T12:30:00Z", "2026-10-19T12:30Z", "2026-10-19T12:30:00.1234567Z",
           "2026-10-19 12:30:00", "2026-10-19T19:30:00+07:00", "2026-10-19T19:30:00+0700",
           "2026-10-19T12:30:00", "  2026-10-19T12:30:00Z  ", "2026-10-18T23:30:00Z",
           "2026-10-19 12:30:00Z", "2026-10-19T12:30"]:
    _w = ("06:00", "07:00") if _t == "2026-10-18T23:30:00Z" else ("19:00", "20:00")
    check_b("gio giu ok", D.dem([row(_t)], N, _w[0], _w[1])["so_serial"] == 1, _t)
_g = D._gio_vn("2026-10-19T12:30:00Z")
check_b("12:30Z -> 19:30 VN", _g is not None and (_g.hour, _g.minute) == (19, 30), _g)
check_b("chi ngay khong dem 07-08",
        D.dem([row("2026-10-19")], N, "07:00", "08:00")["so_serial"] == 0)
check_b("bien trai tinh phai khong",
        dem19([row("2026-10-19T12:00:00Z")])["so_serial"] == 1
        and dem19([row("2026-10-19T13:00:00Z")])["so_serial"] == 0)

check_b("dict rong -> bo 1", dem19([{}])["bo_dong"] == 1)
_d = dem19([row(G, serialNo=True), row(G, serialNo="True")])
check_b("True+True-str -> 2 luot 1 nhan", _d["so_serial"] == 2 and _d["khong_nhan"] == 1, _d)
check_b("True rieng -> khong nhan", dem19([row(G, serialNo=True)])["co_nhan"] is False)
check_b("vo hinh Cf -> 1", dem19([row(G, serialNo="S1\u200b"), row(G, serialNo="S1")])["so_serial"] == 1)
check_b("newline Cc -> 1", dem19([row(G, serialNo="S1\n"), row(G, serialNo="S1")])["so_serial"] == 1)
check_b("BOM Cf -> 1", dem19([row(G, serialNo="﻿S1"),
                               row(G, serialNo="S1")])["so_serial"] == 1)
check_b("giu hoa thuong -> 2", dem19([row(G, serialNo="s1"),
                                      row(G, serialNo="S1")])["so_serial"] == 2)
check_b("123.0+123+str -> 1", dem19([row(G, serialNo=123.0), row(G, serialNo=123),
                                     row(G, serialNo="123")])["so_serial"] == 1)
check_b("12.5 -> '12.5'", D._nhan(12.5) == "12.5"
        and dem19([row(G, serialNo=12.5), row(G, serialNo="12.5")])["so_serial"] == 1)
check_b("nan -> khong nhan", dem19([row(G, serialNo=float("nan"))])["co_nhan"] is False)
check_b("inf -> khong nhan", dem19([row(G, serialNo=float("inf"))])["co_nhan"] is False)
for _v in ({"a": 1}, [1], b"S1", (1,), {1}, False):
    check_b("nhan la -> khong nhan", dem19([row(G, serialNo=_v)])["co_nhan"] is False)
check_b("True+L1 -> L1", dem19([row(G, serialNo=True, serialLabelNo="L1"),
                                row(G, serialNo="L1")])["so_serial"] == 1)
check_b("chi vo hinh -> khong nhan", dem19([row(G, serialNo="\u200b")])["co_nhan"] is False)
check_b("serial_no dung", dem19([row(G, serial_no="K1"),
                                 row(G, serial_no="K1")])["so_serial"] == 1)
check_b("serialNumber dung", dem19([row(G, serialNumber="K2"),
                                    row(G, serialNumber="K2")])["so_serial"] == 1)
check_b("uu tien truong dau", dem19([row(G, serialNo="A", serialLabelNo="L9"),
                                     row(G, serialNo="A")])["so_serial"] == 1)
_rs = [row(G, serialNo="A"), row(G, serialNo="A")]
_bak = [dict(r) for r in _rs]
dem19(_rs)
check_b("khong sua dict", _rs == _bak, _rs)
check_b("generator ok", dem19(iter([row(G)]))["so_serial"] == 1)
for _bad in (None, [], [None, 1, "x"]):
    check_b("dau vao la -> 0", dem19(_bad)["so_serial"] == 0)
check_b("qty str 1 -> serial", dem19([row(G, qty="1")])["so_serial"] == 1)
def _dem_cu(rows, ngay, gio_tu, gio_den):
    import re as _re
    from datetime import datetime as _dt, timezone as _tz
    import math as _m
    _VN = D.gio_vn.VN

    def _gv(v):
        if not isinstance(v, str) or not v.strip():
            return None
        s = v.strip().replace("Z", "+00:00")
        s = _re.sub(r"(\.\d{6})\d+", r"\1", s)
        try:
            dd = _dt.fromisoformat(s)
        except ValueError:
            return None
        if dd.tzinfo is None:
            dd = dd.replace(tzinfo=_tz.utc)
        return dd.astimezone(_VN)

    def _so(v):
        try:
            x = float(v)
        except (TypeError, ValueError, OverflowError):
            return None
        return x if _m.isfinite(x) else None

    def _mdt(g):
        return _dt(ngay.year, ngay.month, ngay.day, int(g[:2]), int(g[3:5]), tzinfo=_VN)
    _t0, _t1 = _mdt(gio_tu), _mdt(gio_den)
    _nh, _kn, _sl, _md, _mq, _bo = set(), 0, 0, 0, 0.0, 0
    for _r in rows or []:
        if not isinstance(_r, dict):
            continue
        _t = _gv(_r.get("productionTime"))
        _q = _so(_r.get("serialQty"))
        if _t is None or _q is None or _q <= 0:
            _bo += 1
            continue
        if not (_t0 <= _t < _t1):
            continue
        if _q == 1:
            _sl += 1
            _ma = next((str(_r[k]).strip() for k in D.TRUONG_NHAN
                        if _r.get(k) not in (None, "") and str(_r[k]).strip()), "")
            if _ma:
                _nh.add(_ma)
            else:
                _kn += 1
        else:
            _md += 1
            _mq += _q
    _co = bool(_nh)
    return {"so_serial": len(_nh) + _kn if _co else _sl, "so_luot": _sl, "co_nhan": _co,
            "trung": (_sl - _kn - len(_nh)) if _co else 0,
            "khong_nhan": _kn if _co else 0,
            "manual_dong": _md, "manual_qty": int(_mq) if _mq == int(_mq) else _mq,
            "bo_dong": _bo}

_ASC = [chr(c) for c in range(33, 127)]
_rng = random.Random(20261019)
_ng = 0
for _i in range(2000):
    _n = _rng.randint(1, 6)
    _rs = []
    for _j in range(_n):
        _h = _rng.randint(12, 12)
        _mi = _rng.randint(0, 59)
        _ss = _rng.randint(0, 59)
        _fr = ""
        if _rng.random() < 0.3:
            _fr = "." + "".join(_rng.choice("0123456789") for _k in range(_rng.randint(1, 7)))
        _tzs = "Z" if _rng.random() < 0.7 else "+00:00"
        _t = "2026-10-19T%02d:%02d:%02d%s%s" % (_h, _mi, _ss, _fr, _tzs)
        _q = _rng.choice([1, 2, 40, 1.5, 0.5])
        _lab = _rng.choice([None, "", "A", "B7", 7, 123])
        _rr = {"productionTime": _t, "serialQty": _q}
        if _lab is not None:
            _rr["serialNo"] = _lab
        if _rng.random() < 0.2:
            _rr["serialQty"] = 1
            _rr["serialNo"] = "".join(_rng.choice(_ASC) for _k in range(_rng.randint(1, 4)))
        _rs.append(_rr)
    _a = D.dem(_rs, N, "19:00", "20:00")
    _b = _dem_cu(_rs, N, "19:00", "20:00")
    _ng += 1
    check("ngau nhien %d == cu" % _i, _a == _b, (_a, _b, _rs))
check("2000 bo ngau nhien", _ng == 2000, _ng)

check_b('qty 1.5 -> MANUAL', dem19([row(G, qty=1.5)])['manual_dong'] == 1)
check_b('qty 0.5 -> MANUAL', dem19([row(G, qty=0.5)])['manual_dong'] == 1)
check_b('du 70 ca bang', bang >= 70, bang)
_big = [row("2026-10-19T12:30:%02dZ" % (_i % 60), serialNo="S%d" % (_i % 997)) for _i in range(100000)]
_t0 = time.process_time()
_db = D.dem(_big, N, "19:00", "20:00")
_dt = time.process_time() - _t0
check("100k dong < 1s", _dt < 1.0, _dt)
_rubb = "x" * 100000
_t1 = time.process_time()
D._gio_vn(_rubb)
_dt2 = time.process_time() - _t1
check("100k rac < 0.1s/dong", _dt2 < 0.1, _dt2)

def _mut(name, cond_hong, got=None):
    check("dot bien %s -> HONG" % name, cond_hong, got)


def _c_bo_ngoai(rows):
    t0, t1 = D._mo_cua_so(N, "19:00", "20:00")
    bo = 0
    for r in rows:
        t = D._gio_vn(r.get("productionTime"))
        q = D._so(r.get("serialQty"))
        if t is None or q is None or q <= 0:
            bo += 1
    return bo


def _c_ngay0(v):
    import re as _re
    from datetime import datetime as _dt, timezone as _tz
    s = v.strip().replace("Z", "+00:00")
    try:
        dd = _dt.fromisoformat(s)
    except ValueError:
        return None
    if dd.tzinfo is None:
        try:
            dd = _dt.fromisoformat(s + "T00:00:00+00:00" if "T" not in s else s)
        except ValueError:
            dd = dd.replace(tzinfo=_tz.utc)
    return dd


def _c_1230(v):
    return "nhan" if "1230" in v else None


def _c_bool(v):
    return str(v).strip() if v is not None else ""


def _c_cf(v):
    return v.strip() if isinstance(v, str) else ""


def _c_flo(v):
    return str(v) if isinstance(v, float) else ""


def _c_up(v):
    import unicodedata as _u
    if isinstance(v, str):
        return "".join(c for c in v if _u.category(c) not in ("Cc", "Cf")).strip().upper()
    return ""


_mut("a", _c_bo_ngoai([row(OUT, qty=0)]) == 1, "a khong HONG")
_mut("b", _c_ngay0("2026-10-19") is not None, "b khong HONG")
_mut("c", _c_1230("2026-10-19T1230Z") is not None, "c khong HONG")
_mut("d", _c_bool(True) == "True", "d khong HONG")
_mut("e", _c_cf("S1\u200b") != "S1", "e khong HONG")
_mut("f", _c_flo(123.0) == "123.0", "f khong HONG")
_mut("g", _c_up("s1") == "S1", "g khong HONG")
_src = open(os.path.join(os.path.dirname(__file__), "..", "app", "adapters",
                         "dem_serial_service.py"), encoding="utf-8").read()
_HH = "hours" + chr(61) + "7"
_mut("h", _HH not in _src, "h khong HONG")
print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
