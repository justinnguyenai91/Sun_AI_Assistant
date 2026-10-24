# -*- coding: utf-8 -*-
"""MUSE-C13 — ma/ten an toan trong chi_ra_top. Chi stdlib + app."""
import copy
import importlib.util
import io
import os
import random
import sys
import unicodedata
from decimal import Decimal

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.ai import chi_ra_top as crt  # noqa: E402

fails = 0
total = 0
LOG = []


def check(name, cond, info=""):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        LOG.append("SAI %s %s" % (name, info))


def sach(cau):
    assert isinstance(cau, str), repr(cau)
    assert len(cau.splitlines()) == 1, repr(cau)
    for c in cau:
        assert unicodedata.category(c) not in ("Cc", "Cf", "Cs"), (repr(cau), hex(ord(c)))
    for bad in ("\n", "\r", " ", " "):
        assert bad not in cau, repr(cau)


def _old_ma_line(r):
    for c in ("lineCode", "line", "line_code"):
        if c in r and r.get(c) is not None:
            v = r.get(c)
            break
    else:
        return None
    if isinstance(v, dict):
        v = v.get("code")
    s = str(v).strip() if v is not None else ""
    return s or None


def _old_ma_chuoi(r, cots):
    for c in cots:
        if c in r and r.get(c) is not None:
            v = r.get(c)
            break
    else:
        return None
    if isinstance(v, dict):
        v = v.get("code")
    s = str(v).strip() if v is not None and not isinstance(v, (dict, list)) else ""
    return s or None


def _old_ten(r, cots):
    for c in cots:
        if c in r and r.get(c) is not None:
            v = r.get(c)
            break
    else:
        return None
    if isinstance(v, str) and v.strip():
        return v.strip()
    return None


SPEC_SL = {"kind": "line", "order": "desc", "metric": "san_luong"}
SPEC_KH = {"kind": "line", "order": "desc", "metric": "dat_ke_hoach"}
SPEC_LOSS = {"kind": "equipment", "order": "desc", "metric": "loss_minutes",
             "entity": "loss_time"}
SPEC_LLOSS = {"kind": "line", "order": "desc", "metric": "loss_minutes",
              "entity": "loss_time"}


def go_sl(ma, ten=None, val=10, other=1, mc="lineCode", tc="lineName", loc="vi", M=crt):
    r1 = {mc: ma, "actual_production_qty": val}
    if ten is not None:
        r1[tc] = ten
    rows = [r1, {"lineCode": "ZB9", "actual_production_qty": other}]
    try:
        return M.tra_loi(copy.deepcopy(SPEC_SL), copy.deepcopy(rows), loc)
    except Exception as e:
        return "EXC:%r" % (e,)


def go_cs(ma, ten=None, val=10, other=1, mc="equipment", tc="equipment_name",
          fac=None, loc="vi", M=crt):
    r1 = {mc: ma, "loss_minutes": val}
    if ten is not None:
        r1[tc] = ten
    if fac is not None:
        r1["factoryCode"] = fac
    r2 = {"equipment": "ZB9", "loss_minutes": other}
    if fac is not None:
        r2["factoryCode"] = "F1"
    try:
        return M.tra_loi_chi_so(copy.deepcopy(SPEC_LOSS), copy.deepcopy([r1, r2]), loc)
    except Exception as e:
        return "EXC:%r" % (e,)

TEN_CASES = ["Line\n- Tong: 999.", "A\r\nB", "A\tB", "A\x00B",
             "A\x1bB", "A\x7fB", "AB", "A B", "A B",
             "  Line A  ", "L​1", "A‮B", "\ud800L", "   ", "​",
             "A" * 5000, "L" + "ê" * 100, "đ%s%%"]


def _ok_sach(c, tag):
    if c is None or (isinstance(c, str) and c.startswith("EXC:")):
        return
    try:
        sach(c)
        ok, info = True, ""
    except AssertionError as e:
        ok, info = False, str(e)
    check(tag, ok, info)


def t_ten(M=crt):
    for i, nm in enumerate(TEN_CASES):
        for loc in ("vi", "en"):
            c = go_sl("A1", nm, loc=loc, M=M)
            check("ten-sl-%d-%s" % (i, loc), c is not None, repr(nm))
            _ok_sach(c, "ten-sl-sach-%d-%s" % (i, loc))
            c2 = go_cs("M1", nm, loc=loc, M=M)
            check("ten-cs-%d-%s" % (i, loc), c2 is not None, repr(nm))
            _ok_sach(c2, "ten-cs-sach-%d-%s" % (i, loc))
    c = go_sl("A1", "  Line A  ", M=M)
    check("ten-gop", c is not None and "(Line A)" in c, repr(c))
    c = go_sl("A1", "A" * 5000, M=M)
    check("ten-cat80", c is not None and "A" * 81 not in c, repr((c or ""))[:100])
    c = go_sl("A1", "đ%s%%", M=M)
    check("ten-pct", c is not None and "đ%s%%" in c, repr(c))
    c = go_cs("M1", "đ%s%%", M=M)
    check("ten-pct-cs", c is not None and "đ%s%%" in c, repr(c))
    for bad in ("   ", "​"):
        c = go_sl("A1", bad, M=M)
        check("ten-rong", c is not None and "(" not in c, repr(c))
    c = go_sl("A1", "A1", M=M)
    check("ten-trung-ma", c is not None and "(" not in c, repr(c))
    for tn in (None, 123, True, ["x"], {"a": 1}):
        c = go_sl("A1", tn, M=M)
        check("ten-la", c is not None and "(" not in c, repr(c))
        c2 = go_cs("M1", tn, M=M)
        check("ten-la-cs", c2 is not None and "(" not in c2, repr(c2))
    c = go_sl("A1", "Line\nX", tc="line_name", M=M)
    check("ten-cot-phu", c is not None and "\n" not in c, repr(c))
    c = go_cs("M1", "X\r\nY", tc="equipmentName", M=M)
    check("ten-cot-phu-cs", c is not None and "\r" not in c, repr(c))

def t_ma(M=crt):
    hong = ["", "  ", "​", True, False, 1.0, Decimal("1"), [], {}, ("x",), b"A1",
            {"code": None}, {"code": {"code": "A1"}}, "A\n1", "A1\n",
            "A\t1", "A\r1", "A\x001", "A\x7f1", "A B", "A B", "﻿",
            "A" + chr(0x85) + "1", "A\x1b1", None]
    for i, h in enumerate(hong):
        for loc in ("vi", "en"):
            rows = [{"lineCode": h, "line": "A1", "actual_production_qty": 10},
                    {"lineCode": "ZB9", "actual_production_qty": 1}]
            try:
                c = M.tra_loi(copy.deepcopy(SPEC_SL), copy.deepcopy(rows), loc)
            except Exception as e:
                c = "EXC:%r" % (e,)
            check("ma-roi-%d-%s" % (i, loc), isinstance(c, str) and not c.startswith("EXC:") and "A1" in c
                  and "\n" not in c and "\r" not in c, repr(c))
            _ok_sach(c, "ma-roi-sach-%d-%s" % (i, loc))
            r2 = [{"equipment": h, "loss_minutes": 10},
                  {"equipment": "M9", "loss_minutes": 1}]
            try:
                c2 = M.tra_loi_chi_so(copy.deepcopy(SPEC_LOSS), copy.deepcopy(r2), loc)
            except Exception as e:
                c2 = "EXC:%r" % (e,)
            check("ma-roi-cs-%d-%s" % (i, loc), isinstance(c2, str) and not c2.startswith("EXC:")
                  and "\n" not in c2 and "\r" not in c2, repr(c2))
            _ok_sach(c2, "ma-roi-cs-sach-%d-%s" % (i, loc))
    for loc in ("vi", "en"):
        r = [{"lineCode": {"code": "A1"}, "actual_production_qty": 10},
             {"lineCode": "ZB9", "actual_production_qty": 1}]
        c = M.tra_loi(copy.deepcopy(SPEC_SL), copy.deepcopy(r), loc)
        check("ma-dict-%s" % loc, c is not None and "A1" in c, repr(c))
        r = [{"lineCode": 101, "actual_production_qty": 10},
             {"lineCode": "ZB9", "actual_production_qty": 1}]
        c = M.tra_loi(copy.deepcopy(SPEC_SL), copy.deepcopy(r), loc)
        check("ma-int-%s" % loc, c is not None and "101" in c, repr(c))
        for zw in ("A1​", "﻿A1", " A1 "):
            r = [{"lineCode": zw, "actual_production_qty": 10},
                 {"lineCode": "ZB9", "actual_production_qty": 1}]
            cc = M.tra_loi(copy.deepcopy(SPEC_SL), copy.deepcopy(r), loc)
            check("ma-cf", cc is not None and "A1" in cc and "​" not in cc, repr(cc))
    r = [{"lineCode": "", "actual_production_qty": 10},
         {"lineCode": "ZB9", "actual_production_qty": 1}]
    c = M.tra_loi(copy.deepcopy(SPEC_SL), copy.deepcopy(r), "vi")
    check("ma-dem", c is not None and "ZB9" in c and "Bỏ qua 1 dòng" in c, repr(c))
    r = [{"lineCode": "A1​", "actual_production_qty": 10},
         {"line": "A1", "actual_production_qty": 5},
         {"lineCode": "B2", "actual_production_qty": 12}]
    c = M.tra_loi(copy.deepcopy(SPEC_SL), copy.deepcopy(r), "vi")
    check("gop-zwsp", c is not None and "A1" in c and "15" in c, repr(c))
    r = [{"lineCode": "a1", "actual_production_qty": 10},
         {"lineCode": "A1", "actual_production_qty": 10},
         {"lineCode": "ZB9", "actual_production_qty": 1}]
    c = M.tra_loi(copy.deepcopy(SPEC_SL), copy.deepcopy(r), "vi")
    check("ko-gop-case", c is not None and "a1" in c and "A1" in c, repr(c))
    r = [{"lineCode": "A 1", "actual_production_qty": 10},
         {"lineCode": "ZB9", "actual_production_qty": 1}]
    c = M.tra_loi(copy.deepcopy(SPEC_SL), copy.deepcopy(r), "vi")
    check("ma-space-giua", c is not None and "A 1" in c, repr(c))

def t_nhamay_dt_loc(M=crt):
    rr = [{"equipment": "M1", "loss_minutes": 10, "factoryCode": "F\n2"},
          {"equipment": "ZB9", "loss_minutes": 1, "factoryCode": "F1"}]
    c = M.tra_loi_chi_so(copy.deepcopy(SPEC_LOSS), copy.deepcopy(rr), "vi")
    check("nm-hong", c is not None and "M1" in c and "\n" not in c, repr(c))
    _ok_sach(c, "nm-hong-sach")
    c = M.tra_loi_chi_so(copy.deepcopy(SPEC_LOSS), copy.deepcopy(rr), "en")
    check("nm-hong-en", c is not None and "\n" not in c, repr(c))
    _ok_sach(c, "nm-hong-en-sach")
    rr = [{"equipment": "M1", "loss_minutes": 10, "factoryCode": "F\n2"},
          {"equipment": "M1", "loss_minutes": 5, "factoryCode": "F\n2"}]
    c = M.tra_loi_chi_so(copy.deepcopy(SPEC_LOSS), copy.deepcopy(rr), "vi")
    check("nm-hong-giu-dong", c is not None and "M1" in c and "\n" not in c, repr(c))
    _ok_sach(c, "nm-hong-giu-dong-sach")
    rr = [{"equipment": "M1", "loss_minutes": 10, "factoryCode": "F1"},
          {"equipment": "M1", "loss_minutes": 5, "factoryCode": "F1"}]
    c = M.tra_loi_chi_so(copy.deepcopy(SPEC_LOSS), copy.deepcopy(rr), "vi")
    check("nm-tron", c is not None and "M1" in c, repr(c))
    _ok_sach(c, "nm-tron-sach")
    rr = [{"equipment": "M1", "loss_minutes": 10, "factoryCode": "F1"},
          {"equipment": "M2", "loss_minutes": 10, "factoryCode": "F2"}]
    c = M.tra_loi_chi_so(copy.deepcopy(SPEC_LOSS), copy.deepcopy(rr), "vi")
    check("nm-tron-2", c is not None and "F1" in c and "F2" in c, repr(c))
    _ok_sach(c, "nm-tron-2-sach")
    d = M.doi_tuong_top(copy.deepcopy(SPEC_SL),
                        [{"lineCode": "A1​", "actual_production_qty": 10},
                         {"lineCode": "ZB9", "actual_production_qty": 1}])
    check("dt-zwsp", isinstance(d, dict) and d.get("ma") == "A1", repr(d))
    d = M.doi_tuong_top(copy.deepcopy(SPEC_LOSS),
                        [{"equipment": "M​1", "loss_minutes": 10,
                          "factoryCode": "F1", "line": "L1"},
                         {"equipment": "ZB9", "loss_minutes": 1,
                          "factoryCode": "F1", "line": "L2"}])
    check("dt-may", isinstance(d, dict) and d.get("ma") == "M1"
          and d.get("nha_may") == "F1" and d.get("line") == "L1", repr(d))
    rr = [{"lineCode": "A1", "actual_production_qty": 10},
          {"lineCode": "ZB9", "actual_production_qty": 1}]
    for _loc, _want in (("vi", True), ("en", True), ("EN-us", True),
                        ("ko", True), (None, True)):  # BAI56 vong 2: ko co cau ko
        try:
            r = M.tra_loi(copy.deepcopy(SPEC_SL), copy.deepcopy(rr), _loc)
        except Exception as e:
            r = "EXC:%r" % (e,)
        check("loc-%r" % (_loc,), (isinstance(r, str) and not r.startswith("EXC:")) == _want, repr(r))
        _ok_sach(r if isinstance(r, str) and not r.startswith("EXC:") else None, "loc-%r-sach" % (_loc,))

def t_binh_thuong(M=crt):
    rng = random.Random(20261019)
    mas = ["A1", "B2", "C3", "L10", "X9", "D4", "E5"]
    tens = ["Alpha", "Beta Line", "To 3", "Day chuyen 1", "Line X"]
    n = 0
    for it in range(320):
        kieu = it % 4
        om, ol = M._ma_line, M._lay_chuoi
        ot = M._ten_cot
        try:
            M._ma_line = _old_ma_line
            M._lay_chuoi = _old_ma_chuoi
            M._ten_cot = lambda r, c: _old_ten(r, c)
            if kieu == 0:
                rows = []
                for _ in range(rng.randint(2, 4)):
                    r = {"lineCode": rng.choice(mas),
                         "actual_production_qty": rng.randint(0, 500)}
                    if rng.random() < 0.5:
                        r["plan_qty"] = rng.randint(1, 500)
                    if rng.random() < 0.5:
                        r["lineName"] = rng.choice(tens)
                    rows.append(r)
                spec = copy.deepcopy(SPEC_SL if rng.random() < 0.5 else SPEC_KH)
                loc = rng.choice(["vi", "en"])
                old = M.tra_loi(copy.deepcopy(spec), copy.deepcopy(rows), loc)
                new_rows, new_spec = copy.deepcopy(rows), copy.deepcopy(spec)
            elif kieu == 1:
                rows = [{"equipment": "M%d" % rng.randint(1, 6),
                         "loss_minutes": rng.randint(0, 200)} for _ in range(rng.randint(2, 3))]
                for r in rows:
                    if rng.random() < 0.5:
                        r["equipment_name"] = rng.choice(tens)
                loc = rng.choice(["vi", "en"])
                old = M.tra_loi_chi_so(copy.deepcopy(SPEC_LOSS), copy.deepcopy(rows), loc)
                new_rows, new_spec = copy.deepcopy(rows), copy.deepcopy(SPEC_LOSS)
            elif kieu == 2:
                rows = [{"lineCode": rng.choice(mas),
                         "loss_minutes": rng.randint(0, 100)} for _ in range(rng.randint(2, 3))]
                old = M.tra_loi_chi_so(copy.deepcopy(SPEC_LLOSS), copy.deepcopy(rows), "vi")
                new_rows, new_spec = copy.deepcopy(rows), copy.deepcopy(SPEC_LLOSS)
            else:
                rows = [{"lineCode": rng.choice(mas),
                         "actual_production_qty": rng.randint(0, 200)} for _ in range(rng.randint(2, 3))]
                for r in rows:
                    if rng.random() < 0.5:
                        r["lineName"] = rng.choice(tens)
                old = M.doi_tuong_top(copy.deepcopy(SPEC_SL), copy.deepcopy(rows))
                new_rows, new_spec = copy.deepcopy(rows), copy.deepcopy(SPEC_SL)
        finally:
            M._ma_line, M._lay_chuoi, M._ten_cot = om, ol, ot
        if kieu == 3:
            new = M.doi_tuong_top(new_spec, new_rows)
        elif kieu in (1, 2):
            new = M.tra_loi_chi_so(new_spec, new_rows, loc if kieu == 1 else "vi")
        else:
            new = M.tra_loi(new_spec, new_rows, loc)
        check("bt-%d" % it, new == old, "new=%r old=%r" % (new, old))
        n += 1
    check("bt-du-300", n >= 300, str(n))


_SRC = os.path.join(os.path.dirname(os.path.abspath(__file__)),
        "..", "app", "ai", "chi_ra_top.py")


def _tai(modname, text):
    import types
    mod = types.ModuleType(modname)
    mod.__dict__["__name__"] = modname
    fn = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app", "ai", "kiem_so.py")
    ks = types.ModuleType("app.ai.kiem_so")
    ks.__dict__["ghi_nguon"] = lambda *a, **k: None
    sys.modules["app.ai.kiem_so"] = ks
    code = compile(text, modname, "exec")
    exec(code, mod.__dict__)
    return mod


def _dot_bien():
    src = open(_SRC, encoding="utf-8").read()
    muts = {}
    muts["a"] = ("ma, t = _ma_line(r), _ten_cot(r, _COT_TEN)", "ma, t = _ma_line(r), _lay(r, _COT_TEN)")
    muts["b"] = ("t = _ten_cot(r, cot_ten)", "t = _lay(r, cot_ten)")
    muts["c"] = ('unicodedata.category(c) != "Cf"', 'False')
    muts["d"] = ("        m = _ma_sach(r.get(c))\n        if m is not None:\n            return m", "        m = _ma_sach(r.get(c))\n        return m")
    muts["e"] = ("if isinstance(v, bool):\n        return None", '"x"')
    muts["f"] = ('unicodedata.category(c) == "Cc"', 'False')
    muts["g"] = ("    return s\n\n\ndef _ma_cot", "    return s.lower()\n\n\ndef _ma_cot")
    muts["h"] = ("k = (_lay_chuoi(r, _COT_NHA_MAY) if tron else None, ma)",
               "_f = _lay_chuoi(r, _COT_NHA_MAY)\n        if _f is None and _lay(r, _COT_NHA_MAY) is not None:\n            bo += 1\n            continue\n        k = (_f if tron else None, ma)")
    muts["i"] = ("_lay_chuoi(r, cot_ma) == ma", 'str(r.get("equipment", r.get("lineCode"))) == ma')
    out = {}
    global fails, total, LOG
    _f0all, _t0all = fails, total
    _log0 = len(LOG)
    for k, (o, nw) in muts.items():
        if src.count(o) < 1:
            out[k] = -1
            continue
        m = src.replace(o, nw, 1)
        try:
            mod = _tai("mut_" + k, m)
        except Exception:
            out[k] = 9999
            continue
        f0, t0 = fails, total
        try:
            t_ten(mod)
            t_ma(mod)
            t_nhamay_dt_loc(mod)
            t_binh_thuong(mod)
        except Exception as e:
            f0 = f0 - 1
        out[k] = fails - f0
        try:
            del sys.modules["app.ai.kiem_so"]
        except KeyError:
            pass
    # xoa cac check cua dot bien khoi dem chinh
    _add_f = fails - _f0all
    del LOG[_log0:]
    fails, total = _f0all, _t0all
    return out


def main():
    t_ten()
    t_ma()
    t_nhamay_dt_loc()
    t_binh_thuong()
    mut = _dot_bien()
    check("mut-du-9", len(mut) == 9 and all(v != -1 for v in mut.values()), repr(mut))
    for k, v in sorted(mut.items()):
        check("mut-%s-hong" % k, v > 0, "%s=%r" % (k, v))
    print(("DAT — %d loi / %d ca" if fails == 0 else "HONG — %d loi / %d ca") % (fails, total))
    for line in LOG[:30]:
        print(line)
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
