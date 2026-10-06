# -*- coding: utf-8 -*-
"""B42b vong 4 — kiem thu doc lap (tester): bien _kg_num quanh float max, bac trung_tam phai qua _kg_num.

  X1 _kg_num: int ngay duoi/tren nguong lam tron cua float max (2**1024 - 2**970), so am doi xung, -10**400,
     bool, -0.0, chuoi "nan", None, Decimal (khong den tu json nhung khong duoc nem).
  X2 _kg_quality: 10**5000 chu so (json.loads Python >= 3.11 nem ValueError gioi han chu so) -> None, khong nem.
  X3 trung_tam: bac NaN/-Infinity/1e400/-10**400/true/null/"nan"/[] -> None; -0.0 / 7.5 / 0 / dong < 4 phan tu
     / dong rong -> nhan; mot dong hong giua cac dong tot -> None; id (phan tu 3) khong bi kiem (ngoai pham vi).
  X4 so sat float max duoc nhan -> _kg_quality_lines / kg_quality_warn khong nem (tong vuot float -> dong CANH BAO).
  X5 job.run that (python gia): bac NaN, nut -10**400, nut = nguong tran -> rc 0, khong luu, canh_bao graph:;
     jsonl cu co bac NaN bi bo qua lam moc; bao-cao.md khong co "nan" trong bang nut trung tam.
Thu muc tam bang tempfile.mkdtemp, xoa qua chinh bien do. Khong DB, khong Groq/MES.
Chay: python tests/test_b42b_tester4.py (tu Backend).
"""
import io
import json
import os
import shutil
import sys
import tempfile
from datetime import datetime
from decimal import Decimal

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import job_dem as jd  # noqa: E402

fails = 0
n = 0


def check(name, cond):
    global fails, n
    n += 1
    print(("  DAT  " if cond else "  HONG ") + name)
    if not cond:
        fails += 1


def call(fn):
    try:
        return "ok", fn()
    except Exception as e:  # noqa: BLE001 — ca nay do chinh viec nem
        return "NEM %s: %s" % (type(e).__name__, e), None


def line(raw):
    return call(lambda: jd._kg_quality("2026-10-05 INFO KG_QUALITY: " + raw))


MAXI = int(sys.float_info.max)          # 1.7976931348623157e308 dung bang int
TRAN = 2 ** 1024 - 2 ** 970             # int nho nhat ma float() lam tron len inf -> OverflowError
SAT = TRAN - 1                          # int lon nhat con lam tron ve float max

# --------------------------------------------------------------------------- X1 _kg_num
for name, v, want in (("int(float max)", MAXI, True), ("int(float max)+1", MAXI + 1, True),
                      ("2**1024-2**970-1 (sat nguong)", SAT, True), ("2**1024-2**970 (nguong tran)", TRAN, False),
                      ("2**1024", 2 ** 1024, False), ("-int(float max)", -MAXI, True), ("-(sat nguong)", -SAT, True),
                      ("-(nguong tran)", -TRAN, False), ("-10**400", -10 ** 400, False), ("10**400", 10 ** 400, False),
                      ("10**300", 10 ** 300, True), ("float max", sys.float_info.max, True),
                      ("True", True, False), ("False", False, False), ("-0.0", -0.0, True), ("0", 0, True),
                      ("-5 (am, hanh vi cu giu nguyen)", -5, True), ("nan float", float("nan"), False),
                      ("-inf", float("-inf"), False), ('chuoi "nan"', "nan", False), ('chuoi "7"', "7", False),
                      ("None", None, False), ("Decimal(1)", Decimal(1), False), ("list", [1], False)):
    st, got = call(lambda: jd._kg_num(v))
    check("X1 _kg_num(%s) = %s (%s, %s)" % (name, want, st, got), st == "ok" and got is want)

# --------------------------------------------------------------------------- X2 so qua nhieu chu so
st, q = line('{"nut": {"FAC01": {"m": 1%s}}}' % ("0" * 5000))
check("X2 nut 10**5000 -> khong nem, None (%s)" % st[:90], st == "ok" and q is None)
st, q = line('{"nut": {"FAC01": {"m": %d}}}' % SAT)
check("X2 nut = sat nguong (json) -> nhan (%s)" % st[:60], st == "ok" and q == {"nut": {"FAC01": {"m": SAT}}})
st, q = line('{"nut": {"FAC01": {"m": %d}}}' % TRAN)
check("X2 nut = nguong tran (json) -> None (%s)" % st[:60], st == "ok" and q is None)
st, q = line('{"nut": {"FAC01": {"m": -%s}}}' % ("1" + "0" * 400))
check("X2 nut = -10**400 (json) -> None (%s)" % st[:60], st == "ok" and q is None)

# --------------------------------------------------------------------------- X3 trung_tam
TT = '{"nut": {"FAC01": {"m": 1}}, "trung_tam": [%s]}'
for tok in ("NaN", "-Infinity", "1e400", "-1e400", "-1" + "0" * 400, str(TRAN), "true", "false", "null",
            '"nan"', "[]", "{}"):
    st, q = line(TT % ('["FAC01", "m", 1, %s, "X"]' % tok))
    check("X3 bac = %s -> None (%s)" % (tok[:20], st[:60]), st == "ok" and q is None)
for tok in ("-0.0", "7.5", "0", "-3", str(SAT)):
    st, q = line(TT % ('["FAC01", "m", 1, %s, "X"]' % tok))
    check("X3 bac = %s -> nhan (%s)" % (tok[:20], st[:60]), st == "ok" and q is not None)
for name, rows in (("dong 3 phan tu", '["FAC01", "m", 1]'), ("dong rong", "[]"),
                   ("dong dung 4 phan tu", '["FAC01", "m", 1, 9]'), ("trung_tam rong", "")):
    st, q = line(TT % rows)
    check("X3 %s -> nhan (%s)" % (name, st[:60]), st == "ok" and q is not None)
st, q = line(TT % '["FAC01", "m", 1, 9, "A"], ["FAC01", "m", 2, NaN, "B"], ["FAC01", "m", 3, 7, "C"]')
check("X3 mot dong bac NaN giua 2 dong tot -> None (%s)" % st[:60], st == "ok" and q is None)
st, q = line(TT % '["FAC01", "m", 1, 9, "A"], ["FAC01", "m", 2, "8", "B"]')
check("X3 dong sau bac chuoi '8' -> None (%s)" % st[:60], st == "ok" and q is None)
check("X3 _kg_shape_ok dong tuple bac huu han -> True", jd._kg_shape_ok({"trung_tam": [("FAC01", "m", 1, 9, "A")]}))
check("X3 _kg_shape_ok dong tuple bac nan -> False",
      jd._kg_shape_ok({"trung_tam": [("FAC01", "m", 1, float("nan"), "A")]}) is False)
check("X3 _kg_shape_ok trung_tam chuoi (hanh vi cu) -> False", jd._kg_shape_ok({"trung_tam": "abc"}) is False)
# pham vi: phan tu 1-3 va 5 khong bi kiem (duyet chi phan tu 4)
st, q = line(TT % '["FAC01", "m", NaN, 9, null]')
check("X3 id NaN / ma null (ngoai pham vi vong 4) -> van nhan nhu truoc (%s)" % st[:60], st == "ok" and q is not None)
st, ls = call(lambda: jd._kg_quality_lines(jd._kg_quality("KG_QUALITY: " + TT % '["FAC01", "m", 1, -0.0, "X"]'),
                                           None))
check("X3 bac -0.0 -> lines khong nem (%s)" % st[:60], st == "ok" and ls)
st, ls = call(lambda: jd._kg_quality_lines(jd._kg_quality("KG_QUALITY: " + TT % ('["FAC01", "m", 1, %d, "X"]' % SAT)),
                                           None))
check("X3 bac sat nguong -> lines in so nguyen du chu so (%s)" % st[:60],
      st == "ok" and any(jd._vn_int(SAT) in x for x in ls))

# --------------------------------------------------------------------------- X4 so sat float max duoc nhan
NEAR = {"nut": {"FAC01": {"a": SAT, "b": SAT}}, "canh": {"FAC01": {"r": [SAT, SAT], "s": [SAT, 1]}},
        "mo_coi": {"FAC01": {"a": [SAT, SAT], "b": [SAT, 1]}}, "bom": {"FAC01": [SAT, MAXI]},
        "trung_tam": [["FAC01", "a", 1, SAT, "X"]]}
st, q = line(json.dumps(NEAR))
check("X4 so sat nguong o moi truong -> _kg_quality nhan (%s)" % st[:60], st == "ok" and q == NEAR)
st, ls = call(lambda: jd._kg_quality_lines(NEAR, NEAR))
check("X4 tong vuot float -> _kg_quality_lines khong nem (%s)" % st[:90], st == "ok" and ls)
st, w = call(lambda: jd.kg_quality_warn(NEAR, NEAR))
check("X4 tong vuot float -> kg_quality_warn khong nem, tra list (%s)" % st[:90], st == "ok" and isinstance(w, list))

# --------------------------------------------------------------------------- X5 job.run that
FAKE = r'''import json, os, sys
cfg = json.loads(os.environ["B42B_T4_GIA"])
mod = sys.argv[2].rsplit(".", 1)[-1]
if mod == "build_sun_core" and "--check" in sys.argv:
    if cfg.get("raw") is not None:
        print("2026-10-05 INFO KG_QUALITY: " + cfg["raw"])
    print("2026-10-05 INFO KIEM: DAT")
else:
    print("2026-10-05 INFO KET QUA: gia")
'''
BASE = {"nut": {"FAC01": {"material": 1000}}, "canh": {"FAC01": {"chua": [2000, 100]}},
        "mo_coi": {"FAC01": {"material": [1000, 300]}}, "bom": {"FAC01": [1000, 70]},
        "trung_tam": [["FAC01", "material", 5, 42, "MAT-A"]]}
root = tempfile.mkdtemp(prefix="sun_test_b42b_tester4_job_")
saved = os.environ.get("B42B_T4_GIA")
try:
    dest = os.path.join(root, "backups")
    logs_dir = os.path.join(root, "job_dem")
    os.makedirs(dest)
    os.makedirs(logs_dir)
    fake = os.path.join(root, "gia.py")
    with open(fake, "w", encoding="utf-8") as f:
        f.write(FAKE)
    py = os.path.join(root, "python_gia")
    with open(py, "w", encoding="utf-8") as f:
        f.write("#!/bin/sh\nexec %s %s \"$@\"\n" % (sys.executable, fake))
    os.chmod(py, 0o755)
    steps = (jd.Buoc("build_core", "build_core", ()), jd.Buoc("build_sun_core --check", "build_sun_core", ("--check",)))

    def job(day, raw):
        os.environ["B42B_T4_GIA"] = json.dumps({"raw": raw})
        try:
            return jd.run(logs_dir, dest, False, os.path.join(root, "khong_co_reader"), python=py, steps=steps,
                          out=lambda s: None, now=datetime(2026, 10, day, 1, 30, tzinfo=jd.VN))
        except Exception as e:  # noqa: BLE001
            return "NEM %s: %s" % (type(e).__name__, e)

    def recs(day):
        p = os.path.join(logs_dir, "2026-10-%02d.jsonl" % day)
        if not os.path.exists(p):
            return []
        with open(p, encoding="utf-8") as f:
            return [json.loads(x) for x in f if x.strip()]

    def pick(day, buoc):
        t = [r for r in recs(day) if r.get("buoc") == buoc]
        return t[0] if t else {}

    def graph_warn(day):
        return [x for x in (pick(day, "(tong)").get("canh_bao") or []) if x.startswith("graph:")]

    rc = job(1, json.dumps(BASE))
    check("X5 dem 01 dung dang -> rc 0, luu (%s)" % (rc,), rc == 0 and "kg_quality" in pick(1, "build_sun_core --check"))
    for day, name, raw in ((2, "bac NaN", json.dumps(dict(BASE, trung_tam=[["FAC01", "m", 1, float("nan"), "X"]]))),
                           (3, "nut -10**400", '{"nut": {"FAC01": {"material": -%s}}}' % ("1" + "0" * 400)),
                           (4, "nut = nguong tran", '{"nut": {"FAC01": {"material": %d}}}' % TRAN),
                           (5, "bac 10**400", json.dumps(dict(BASE, trung_tam=[["FAC01", "m", 1, 10 ** 400, "X"]])))):
        rc = job(day, raw)
        cb = graph_warn(day)
        check("X5 dem %02d %s -> rc 0, khong luu, 1 canh_bao graph: (%s %s)" % (day, name, str(rc)[:60], cb),
              rc == 0 and "kg_quality" not in pick(day, "build_sun_core --check") and len(cb) == 1)
    # jsonl cu (job truoc vong 4) da luu bac NaN -> khong duoc lam moc
    # run id cua job lay gio that (dt.datetime.now), nen ban ghi NaN phai MOI hon dem 01 thi moi thu duoc
    # viec bo qua; moc so sanh cung khong duoc la ngay co dinh (06/10 test tu hong khi gio that qua 01:30)
    with open(os.path.join(logs_dir, "2026-10-05.jsonl"), "ab") as f:
        f.write(b'{"run": "9999-01-01T00:00", "buoc": "build_sun_core --check", "kg_quality": '
                b'{"nut": {"FAC01": {"material": 5000}}, "trung_tam": [["FAC01", "m", 1, NaN, "X"]]}}\n')
    st, got = call(lambda: jd._prev_kg_quality(logs_dir, "9999-12-31T00:00"))
    check("X5 moc cu bac NaN bi bo qua -> moc la dem 01 (%s)" % st[:60], st == "ok" and got == BASE)
    rc = job(6, json.dumps(dict(BASE, nut={"FAC01": {"material": 400}})))
    cb = graph_warn(6)
    check("X5 dem 06 so voi dem 01 (khong phai moc NaN 5000): 1000 -> 400 (%s %s)" % (rc, cb),
          rc == 0 and any("1000 -> 400" in x for x in cb))
    st, path = call(lambda: jd.write_report(logs_dir))
    txt = ""
    if st == "ok":
        with open(path if isinstance(path, str) and os.path.isfile(path) else os.path.join(logs_dir, "bao-cao.md"),
                  encoding="utf-8") as f:
            txt = f.read()
    # ban ghi jsonl cu chen tay (run 05T23:00, dong "m:1") van in "nan": write_report khong loc dang (ngoai pham vi
    # vong 4, producer that luon in int(bac)) -> chi kiem cac dem do job vong 4 ghi
    tt_rows = [x for x in txt.splitlines() if x.startswith("| 1 | FAC01 |") and "| m:1 |" not in x]
    check("X5 write_report khong chet, bang nut trung tam cac dem job ghi khong co nan/inf (%s, %d dong)"
          % (st[:60], len(tt_rows)),
          st == "ok" and tt_rows and not any(("nan" in x.lower() or "inf" in x.lower()) for x in tt_rows))
finally:
    if saved is None:
        os.environ.pop("B42B_T4_GIA", None)
    else:
        os.environ["B42B_T4_GIA"] = saved
    shutil.rmtree(root, ignore_errors=True)

print("\n%s — %d loi (%d ca)" % ("DAT" if not fails else "CO LOI", fails, n))
sys.exit(1 if fails else 0)
